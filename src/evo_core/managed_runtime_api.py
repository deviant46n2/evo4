"""Loopback API for explicitly approved Evo-managed inference runtimes."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import threading
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from evo_experiments.intelligence import kv_cache_estimate_for_profile, compute_placement_estimates
from evo_experiments.monitor import sample_nvidia_smi
from evo_experiments.runtime_lifecycle import (
    ManagedRuntimeLifecycle, _safe_argv, _validate_readiness_probe, initialize_runtime_lifecycle,
)
from evo_experiments.scheduler import (
    reserve_runtime_resources, release_runtime_resources, list_runtime_reservations,
    reconcile_runtime_reservations,
)

MAX_PENDING_PROPOSALS = 100

def _profile_fingerprint(profile):
    encoded = json.dumps(
        profile, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()




class RuntimeLaunchProposal(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    working_directory: str = Field(min_length=1, max_length=4096)
    profile_id: str = Field(min_length=1, max_length=128)

    class Config:
        extra = "forbid"


class RuntimeLaunchConfirmation(BaseModel):
    proposal_id: str = Field(min_length=1, max_length=64)
    approved: bool


def build_managed_runtime_router(connection, lock):
    router = APIRouter()
    initialize_runtime_lifecycle(connection)
    def reserve(runtime_id, estimates, profile_id):
        try:
            sample = sample_nvidia_smi()
        except Exception:
            sample = {}
        with lock:
            return reserve_runtime_resources(
                connection, runtime_id, estimates, sample,
                source_profile_id=profile_id,
            )

    def release(runtime_id, verified_stopped=False):
        with lock:
            return release_runtime_resources(
                connection, runtime_id, verified_stopped=verified_stopped,
            )

    service = ManagedRuntimeLifecycle(
        connection, lock=lock, reserve_resources=reserve,
        release_resources=release,
    )
    # Resolve interrupted startup rows before reconciling reservations.
    # This runs during router construction, before launch requests are served.
    with lock:
        service.recover(include_starting=True)
        reservation_reconciliation = reconcile_runtime_reservations(connection)

    # Drain read-only health observers before the application closes the shared
    # lab database. Managed child processes and their durable guardians survive.
    router.add_event_handler("shutdown", service.close_health_monitors)

    proposal_lock = threading.RLock()
    proposals = {}

    def prune_expired_proposals(now=None):
        instant = now or datetime.now(timezone.utc)
        expired_ids = [
            proposal_id for proposal_id, proposal in proposals.items()
            if instant >= proposal["expires_at"]
        ]
        for proposal_id in expired_ids:
            proposals.pop(proposal_id, None)

    @router.get("/api/v1/hardware/managed-runtimes")
    def managed_runtime_list():
        with lock:
            return {
                "items": service.list(),
                "resource_reservations": list_runtime_reservations(connection),
                "reservation_reconciliation": reservation_reconciliation,
                "ownership_model": "Evo-created process groups only",
            }

    @router.post("/api/v1/hardware/managed-runtimes/proposals")
    def managed_runtime_propose(payload: RuntimeLaunchProposal):
        directory = Path(payload.working_directory).expanduser()
        if not directory.is_absolute() or not directory.is_dir():
            raise HTTPException(status_code=422, detail="Working directory must be an existing absolute directory")
        with lock:
            row = connection.execute(
                "SELECT * FROM runtime_profiles WHERE id=?", (payload.profile_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Runtime profile not found")
        profile = dict(row)
        try:
            allowed_arguments = json.loads(profile.get("allowed_arguments_json") or "[]")
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=422,
                detail="The selected profile has an invalid executable argument policy",
            ) from exc
        if not isinstance(allowed_arguments, list):
            raise HTTPException(
                status_code=422,
                detail="The selected profile has an invalid executable argument policy",
            )
        try:
            argv = _safe_argv([profile.get("executable_path", ""), *allowed_arguments])
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=422,
                detail="Configure a valid absolute executable and exact allowed arguments in this runtime profile: " + str(exc),
            ) from exc
        placement = profile.get("kv_cache_placement", "gpu")
        if placement not in ("gpu", "host"):
            raise HTTPException(
                status_code=422,
                detail="Profile KV-cache placement must be 'gpu' or 'host'",
            )
        runtime = str(profile.get("runtime", "")).strip()
        has_exact_no_kv_offload = any(
            argument == "--no-kv-offload"
            for argument in allowed_arguments)
        has_any_no_kv_offload_form = any(
            argument == "--no-kv-offload" or argument.startswith("--no-kv-offload=")
            for argument in allowed_arguments)
        if placement == "host":
            if runtime != "llama.cpp":
                raise HTTPException(
                    status_code=422,
                    detail="host KV-cache placement is supported only for llama.cpp runtimes",
                )
            if not has_exact_no_kv_offload:
                raise HTTPException(
                    status_code=422,
                    detail="host KV-cache placement requires --no-kv-offload in allowed_arguments",
                )
        elif has_any_no_kv_offload_form:
            raise HTTPException(
                status_code=422,
                detail="GPU KV-cache placement must not include --no-kv-offload",
            )
        placement_estimates = compute_placement_estimates(profile)
        if (placement_estimates["estimated_vram_mib"] is None
                or placement_estimates["estimated_ram_mib"] is None):
            raise HTTPException(
                status_code=422,
                detail="The selected profile needs a complete resident VRAM estimate, RAM estimate, and valid KV-cache architecture.",
            )
        kv_mib, kv_method = kv_cache_estimate_for_profile(profile)
        estimates = {
            "estimated_vram_mib": placement_estimates["estimated_vram_mib"],
            "estimated_ram_mib": placement_estimates["estimated_ram_mib"],
            "estimated_cpu_cores": profile.get("estimated_cpu_cores"),
        }
        readiness_probe = (
            {"type": "llama_cpp_http", "port": profile["readiness_probe_port"]}
            if profile.get("readiness_probe_port") is not None else None
        )
        try:
            readiness_probe = _validate_readiness_probe(argv, readiness_probe)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        fingerprint_payload = {
            "name": payload.name.strip(), "argv": argv,
            "working_directory": str(directory.resolve()),
            "profile_id": payload.profile_id,
            "profile_updated_at": profile.get("updated_at"),
            "profile_fingerprint": _profile_fingerprint(profile),
            "resource_estimates": estimates,
            "readiness_probe": readiness_probe,
            "kv_cache_placement": placement,
        }
        fingerprint = hashlib.sha256(
            json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        proposal_id = uuid4().hex
        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=2)
        with proposal_lock:
            prune_expired_proposals(now)
            if len(proposals) >= MAX_PENDING_PROPOSALS:
                raise HTTPException(
                    status_code=429,
                    detail="Too many pending runtime proposals; confirm or decline an existing proposal before creating another.",
                )
            proposals[proposal_id] = {
                "payload": fingerprint_payload, "fingerprint": fingerprint,
                "created_at": now, "expires_at": expires,
            }
        return {
            "proposal_id": proposal_id,
            "expires_at": expires.isoformat(),
            "approval_required": True,
            "name": payload.name.strip(),
            "command": Path(argv[0]).name,
            "executable_path": argv[0],
            "arguments": argv[1:],
            "working_directory": str(directory.resolve()),
            "profile": {"id": profile["id"], "name": profile["name"],
                        "model": profile["model"], "runtime": profile["runtime"],
                        "kv_cache_placement": placement,
                        "updated_at": profile.get("updated_at")},
            "resource_estimates": estimates,
            "kv_cache_estimate_mib": kv_mib,
            "kv_cache_method": kv_method,
            "readiness_probe": readiness_probe,
            "fingerprint": fingerprint,
            "limitations": [
                "No process is started by creating a proposal.",
                "Admission is rechecked against fresh telemetry when approval is confirmed.",
                "Process survival is not an application readiness check.",
            ],
        }

    @router.post("/api/v1/hardware/managed-runtimes/confirm")
    def managed_runtime_confirm(payload: RuntimeLaunchConfirmation):
        with proposal_lock:
            proposal = proposals.pop(payload.proposal_id, None)
            prune_expired_proposals()
        if proposal is None:
            raise HTTPException(status_code=404, detail="Runtime proposal not found or already consumed")
        if not payload.approved:
            return {"approved": False, "status": "declined"}
        if datetime.now(timezone.utc) >= proposal["expires_at"]:
            raise HTTPException(status_code=409, detail="Runtime proposal expired; create a new proposal")
        spec = proposal["payload"]
        fingerprint = hashlib.sha256(
            json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        if fingerprint != proposal["fingerprint"]:
            raise HTTPException(status_code=409, detail="Runtime proposal integrity check failed")
        try:
            # Keep the profile lock through the durable launch transition. Profile
            # updates use this same lock; otherwise an edit could land after the
            # freshness check but before service.create reserves resources and
            # records the approved launch.
            with lock:
                row = connection.execute(
                    "SELECT * FROM runtime_profiles WHERE id=?", (spec["profile_id"],)
                ).fetchone()
                if (row is None or row["updated_at"] != spec["profile_updated_at"]
                        or _profile_fingerprint(dict(row)) != spec["profile_fingerprint"]):
                    raise HTTPException(
                        status_code=409,
                        detail="Runtime profile changed after proposal; review a new proposal",
                    )
                approval_evidence = {
                    "proposal_id": payload.proposal_id,
                    "fingerprint": fingerprint,
                    "approved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "provenance": {
                        "channel": "loopback_ui_proposal_confirmation",
                        "method": "single_use_confirmation",
                        "csrf_guard": "x-evo-request",
                        "origin_policy": "approved_local_ui_origin_if_present",
                        "proposal_created_at": proposal["created_at"].isoformat(timespec="seconds"),
                    },
                }
                record = service.create(
                    spec["name"], spec["argv"], spec["working_directory"],
                    authorized=True, resource_estimates=spec["resource_estimates"],
                    source_profile_id=spec["profile_id"],
                    approval_evidence=approval_evidence,
                    readiness_probe=spec.get("readiness_probe"),
                )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"approved": True, "runtime": record}

    @router.post("/api/v1/hardware/managed-runtimes/{runtime_id}/stop")
    def managed_runtime_stop(runtime_id: str):
        try:
            return service.stop(runtime_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/v1/hardware/managed-runtimes/recover")
    def managed_runtime_recover():
        with lock:
            # Recover previously uncertain runtimes first; only then reconcile
            # reservations from the resulting durable terminal evidence.
            recovery_results = service.recover()
            current_reconciliation = reconcile_runtime_reservations(connection)
            return {
                "results": recovery_results, "items": service.list(),
                "reservation_reconciliation": current_reconciliation,
            }

    return router
