"""Loopback API for explicitly approved Evo-managed inference runtimes."""
from datetime import datetime, timedelta, timezone
from functools import wraps
import hashlib
import json
import platform
from pathlib import Path
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from evo_experiments.intelligence import kv_cache_estimate_for_profile, compute_placement_estimates
from evo_experiments.monitor import sample_nvidia_smi, ResourceMonitor
from evo_experiments.client import stream_chat_completion
from evo_experiments.runtime_lifecycle import (
    ManagedRuntimeLifecycle, sample_runtime_resources, _safe_argv,
    _validate_readiness_probe, initialize_runtime_lifecycle,
)
from evo_experiments.scheduler import (
    reserve_runtime_resources, release_runtime_resources, list_runtime_reservations,
    reconcile_runtime_reservations,
)

MAX_PENDING_PROPOSALS = 100


def _serialize_runtime_benchmark(*, lock):
    """Build a decorator that rejects overlapping host-wide benchmarks."""
    def decorate(endpoint):
        @wraps(endpoint)
        def guarded(runtime_id, payload):
            if not lock.acquire(blocking=False):
                raise HTTPException(
                    status_code=409,
                    detail="Another managed-runtime benchmark is already running on this Evo host",
                )
            try:
                return endpoint(runtime_id, payload)
            finally:
                lock.release()
        return guarded
    return decorate

def _profile_fingerprint(profile):
    encoded = json.dumps(
        profile, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class _RejectModelApiRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _discover_model_api_ids(port):
    """Read model identifiers from the verified local OpenAI-compatible endpoint."""
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("A valid loopback readiness port is required")
    url = "http://127.0.0.1:" + str(port) + "/v1/models"
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "Evo-Model-Identity/1.0"},
    )
    opener = urllib.request.build_opener(_RejectModelApiRedirect)
    try:
        with opener.open(request, timeout=3) as response:
            if response.getcode() != 200:
                raise ValueError("The local model identity endpoint did not return HTTP 200")
            body = response.read(65537)
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        raise ValueError("Unable to read model identifiers from the verified loopback endpoint") from exc
    if len(body) > 65536:
        raise ValueError("The local model identity response exceeded the 64 KiB limit")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise ValueError("The local model identity endpoint returned invalid JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("The local model identity response has an unsupported shape")
    identifiers = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        value = item.get("id")
        if isinstance(value, str) and value.strip() and len(value) <= 256 and value not in identifiers:
            identifiers.append(value)
        if len(identifiers) >= 32:
            break
    if not identifiers:
        raise ValueError("The local model identity endpoint returned no usable model IDs")
    return identifiers


def _deployment_environment_evidence():
    """Capture a bounded, read-only environment fingerprint for reproducibility."""
    evidence = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python_version": platform.python_version(),
        "gpu_name": None,
        "driver_version": None,
        "driver_version_evidence": "unknown",
    }
    try:
        sample = sample_nvidia_smi()
        evidence["gpu_name"] = sample.get("gpu_name")
        evidence["gpu_sampled_at"] = sample.get("sampled_at")
    except Exception:
        evidence["gpu_sampled_at"] = None
    binary = shutil.which("nvidia-smi")
    if binary:
        try:
            result = subprocess.run(
                [binary, "--query-gpu=driver_version", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=3, check=False,
            )
            if result.returncode == 0:
                versions = [line.strip() for line in result.stdout.splitlines() if line.strip()]
                if versions and len(set(versions)) == 1:
                    evidence["driver_version"] = versions[0]
                    evidence["driver_version_evidence"] = "nvidia-smi_query"
                elif versions:
                    evidence["driver_version_evidence"] = "multiple_gpu_driver_values"
            else:
                evidence["driver_version_evidence"] = "nvidia_smi_query_failed"
        except (OSError, subprocess.TimeoutExpired):
            evidence["driver_version_evidence"] = "nvidia_smi_query_unavailable"
    return evidence


def _deployment_artifact_evidence(connection, lock, profile):
    """Capture file identity and any matching verified model-acquisition provenance."""
    evidence = {"model_file": None, "model_acquisition": None, "backend_executable": None}
    model_value = str(profile.get("model_file") or "").strip()
    if model_value:
        try:
            model_path = Path(model_value).expanduser().resolve(strict=True)
            if model_path.is_file():
                info = model_path.stat()
                evidence["model_file"] = {
                    "path": str(model_path), "size_bytes": info.st_size,
                    "mtime_ns": info.st_mtime_ns,
                }
                with lock:
                    rows = connection.execute(
                        """SELECT manifest_json,result_json FROM model_acquisition_jobs
                           WHERE status='completed' AND result_json IS NOT NULL"""
                    ).fetchall()
                for row in rows:
                    try:
                        manifest = json.loads(row["manifest_json"])
                        result = json.loads(row["result_json"])
                        root = Path(result["destination"]).resolve(strict=True)
                        relative = model_path.relative_to(root).as_posix()
                    except (KeyError, OSError, ValueError, TypeError):
                        continue
                    artifact = next((item for item in result.get("artifacts", [])
                                     if item.get("path") == relative), None)
                    if artifact:
                        evidence["model_acquisition"] = {
                            "repository": manifest.get("repository"),
                            "revision": manifest.get("revision"),
                            "quantization": manifest.get("quantization"),
                            "manifest_sha256": manifest.get("manifest_sha256"),
                            "artifact_path": relative,
                            "artifact_sha256": artifact.get("sha256"),
                        }
                        break
        except OSError:
            evidence["model_file"] = {"path": model_value, "status": "unavailable"}
    executable_value = str(profile.get("executable_path") or "").strip()
    if executable_value:
        try:
            executable = Path(executable_value).expanduser().resolve(strict=True)
            info = executable.stat()
            item = {"path": str(executable), "size_bytes": info.st_size, "mtime_ns": info.st_mtime_ns}
            if executable.is_file() and info.st_size <= 256 * 1024 ** 2:
                digest = hashlib.sha256()
                with executable.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                item["sha256"] = digest.hexdigest()
            else:
                item["sha256"] = None
                item["hash_status"] = "size_limit_or_not_regular_file"
            evidence["backend_executable"] = item
        except OSError:
            evidence["backend_executable"] = {"path": executable_value, "status": "unavailable"}
    return evidence




class RuntimeLaunchProposal(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    working_directory: str = Field(min_length=1, max_length=4096)
    profile_id: str = Field(min_length=1, max_length=128)

    class Config:
        extra = "forbid"


class RuntimeLaunchConfirmation(BaseModel):
    proposal_id: str = Field(min_length=1, max_length=64)
    approved: bool


class RuntimeBenchmarkRequest(BaseModel):
    profile_id: str = Field(min_length=1, max_length=128)
    profile_fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    approved: bool
    prompt: str = Field(min_length=1, max_length=20000)
    repetitions: int = Field(default=1, ge=1, le=3)
    max_tokens: int = Field(default=128, ge=1, le=512)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    timeout_seconds: int = Field(default=120, ge=1, le=180)

    class Config:
        extra = "forbid"




def initialize_deployment_profile_store(connection, lock):
    with lock:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS deployment_profile_snapshots (
                id TEXT PRIMARY KEY,
                source_profile_id TEXT NOT NULL,
                source_profile_fingerprint TEXT NOT NULL,
                runtime_id TEXT NOT NULL,
                model_api_id TEXT NOT NULL,
                status TEXT NOT NULL,
                config_json TEXT NOT NULL,
                measurements_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        # Deployment evidence snapshots are immutable by contract: the
        # benchmark and context-sweep writers only insert. Enforce that at
        # the database level (same pattern as runtime_invocation_snapshots)
        # so a future code path cannot silently rewrite recorded evidence.
        # Triggers are idempotent and also apply when an existing database
        # is upgraded by this initializer.
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS deployment_snapshot_no_update
               BEFORE UPDATE ON deployment_profile_snapshots
               BEGIN
                 SELECT RAISE(ABORT, 'deployment profile snapshots are immutable');
               END"""
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS deployment_snapshot_no_delete
               BEFORE DELETE ON deployment_profile_snapshots
               BEGIN
                 SELECT RAISE(ABORT, 'deployment profile snapshots cannot be deleted');
               END"""
        )
        connection.commit()


_MEASUREMENT_AGGREGATE_FIELDS = (
    "tokens_per_second",
    "time_to_first_token_seconds",
    "elapsed_seconds",
)


def _measurement_aggregates(measurements):
    """Deterministic aggregates over completed runs; None when none exist."""
    completed = [item for item in measurements
                 if isinstance(item, dict) and item.get("status") == "completed"]
    if not completed:
        return None
    aggregates = {"completed_runs": len(completed)}
    for field in _MEASUREMENT_AGGREGATE_FIELDS:
        values = [item[field] for item in completed
                  if isinstance(item.get(field), (int, float))
                  and not isinstance(item.get(field), bool)]
        if values:
            aggregates[field] = {
                "min": min(values), "max": max(values),
                "avg": sum(values) / len(values),
            }
    return aggregates


def _compare_snapshot_rows(left, right):
    """Read-only deterministic comparison of two deployment snapshots.

    Compares top-level configuration keys (sorted, stable) and aggregate
    measurement statistics. Nested evidence blobs are intentionally not
    diffed field-by-field; callers needing full detail use the two
    per-snapshot detail endpoints.
    """
    left_config = left.get("config") or {}
    right_config = right.get("config") or {}
    config_changes = []
    for key in sorted(set(left_config) | set(right_config)):
        left_value = left_config.get(key)
        right_value = right_config.get(key)
        if left_value != right_value:
            config_changes.append({
                "field": key, "left": left_value, "right": right_value,
            })
    left_aggregates = _measurement_aggregates(left.get("measurements") or [])
    right_aggregates = _measurement_aggregates(right.get("measurements") or [])
    aggregate_changes = []
    aggregate_fields = sorted(set(left_aggregates or {}) | set(right_aggregates or {}))
    for field in aggregate_fields:
        left_value = (left_aggregates or {}).get(field)
        right_value = (right_aggregates or {}).get(field)
        if left_value != right_value:
            aggregate_changes.append({
                "field": field, "left": left_value, "right": right_value,
            })
    return {
        "schema_version": 1,
        "left": {
            "id": left.get("id"),
            "source_profile_id": left.get("source_profile_id"),
            "source_profile_fingerprint": left.get("source_profile_fingerprint"),
            "runtime_id": left.get("runtime_id"),
            "status": left.get("status"),
            "created_at": left.get("created_at"),
        },
        "right": {
            "id": right.get("id"),
            "source_profile_id": right.get("source_profile_id"),
            "source_profile_fingerprint": right.get("source_profile_fingerprint"),
            "runtime_id": right.get("runtime_id"),
            "status": right.get("status"),
            "created_at": right.get("created_at"),
        },
        "identical": not config_changes and not aggregate_changes,
        "config_changes": config_changes,
        "measurement_aggregates": {"left": left_aggregates, "right": right_aggregates},
        "aggregate_changes": aggregate_changes,
    }


def build_managed_runtime_router(connection, lock):
    router = APIRouter()
    initialize_runtime_lifecycle(connection)
    initialize_deployment_profile_store(connection, lock)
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

    @router.get("/api/v1/hardware/managed-runtimes/{runtime_id}/models")
    def managed_runtime_models(runtime_id: str, profile_id: str):
        with lock:
            profile_row = connection.execute(
                "SELECT * FROM runtime_profiles WHERE id=?", (profile_id,)
            ).fetchone()
            reservation = connection.execute(
                """SELECT source_profile_id,status FROM managed_runtime_reservations
                   WHERE runtime_id=?""", (runtime_id,)
            ).fetchone()
        if profile_row is None:
            raise HTTPException(status_code=404, detail="Runtime profile not found")
        if (reservation is None or reservation["status"] != "active"
                or reservation["source_profile_id"] != profile_id):
            raise HTTPException(status_code=409, detail="Runtime is not actively reserved by the selected profile")
        profile = dict(profile_row)
        try:
            allowed = json.loads(profile.get("allowed_arguments_json") or "[]")
            expected_argv = _safe_argv([profile.get("executable_path", ""), *allowed])
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail="Runtime profile executable policy is invalid") from exc
        service.check_runtime_health(runtime_id)
        runtime = service.get(runtime_id)
        if runtime is None:
            raise HTTPException(status_code=404, detail="Managed runtime not found")
        if runtime.get("status") != "running":
            raise HTTPException(status_code=409, detail="Managed runtime is not running")
        try:
            runtime_argv = json.loads(runtime.get("argv_json") or "[]")
            readiness = json.loads(runtime.get("readiness_probe_json") or "{}")
        except (TypeError, ValueError):
            raise HTTPException(status_code=409, detail="Managed runtime launch evidence is malformed")
        port = profile.get("readiness_probe_port")
        if (runtime_argv != expected_argv or readiness.get("type") != "llama_cpp_http"
                or readiness.get("port") != port or runtime.get("readiness_status") != "ready"
                or isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535):
            raise HTTPException(
                status_code=409,
                detail="Model identity discovery requires the selected profile's verified ready loopback runtime",
            )
        try:
            identifiers = _discover_model_api_ids(port)
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {
            "runtime_id": runtime_id, "profile_id": profile_id,
            "endpoint": "http://127.0.0.1:" + str(port) + "/v1/models",
            "discovery": "verified_loopback_openai_compatible_models_endpoint",
            "model_ids": identifiers, "provider_identity_guessed": False,
            "profile_modified": False, "runtime_configuration_modified": False,
            "runtime_process_control_used": False,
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

    benchmark_lock = threading.Lock()

    @router.post("/api/v1/hardware/managed-runtimes/{runtime_id}/benchmark")
    @_serialize_runtime_benchmark(lock=benchmark_lock)
    def managed_runtime_benchmark(runtime_id: str, payload: RuntimeBenchmarkRequest):
        """Run an explicitly approved, measured smoke benchmark against an Evo-owned runtime."""
        if payload.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit benchmark approval is required")
        with lock:
            profile_row = connection.execute(
                "SELECT * FROM runtime_profiles WHERE id=?", (payload.profile_id,)
            ).fetchone()
        if profile_row is None:
            raise HTTPException(status_code=404, detail="Runtime profile not found")
        profile = dict(profile_row)
        with lock:
            reservation = connection.execute(
                """SELECT source_profile_id,status FROM managed_runtime_reservations
                   WHERE runtime_id=?""", (runtime_id,)
            ).fetchone()
        if (reservation is None or reservation["status"] != "active"
                or reservation["source_profile_id"] != payload.profile_id):
            raise HTTPException(status_code=409, detail="Managed runtime is not actively reserved by the selected profile")
        if _profile_fingerprint(profile) != payload.profile_fingerprint:
            raise HTTPException(status_code=409, detail="Runtime profile changed; refresh and review the benchmark")
        try:
            allowed = json.loads(profile.get("allowed_arguments_json") or "[]")
            expected_argv = _safe_argv([profile.get("executable_path", ""), *allowed])
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail="Runtime profile executable policy is invalid") from exc
        service.check_runtime_health(runtime_id)
        runtime = service.get(runtime_id)
        if runtime is None:
            raise HTTPException(status_code=404, detail="Managed runtime not found")
        if runtime.get("status") != "running":
            raise HTTPException(status_code=409, detail="Managed runtime is not running")
        try:
            runtime_argv = json.loads(runtime.get("argv_json") or "[]")
            readiness = json.loads(runtime.get("readiness_probe_json") or "{}")
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=409, detail="Managed runtime launch evidence is malformed") from exc
        port = profile.get("readiness_probe_port")
        if (runtime_argv != expected_argv or readiness.get("type") != "llama_cpp_http"
                or readiness.get("port") != port or runtime.get("readiness_status") != "ready"
                or isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535):
            raise HTTPException(
                status_code=409,
                detail="The running Evo-owned runtime does not match this profile or has no verified HTTP readiness probe",
            )
        model = str(profile.get("model") or "").strip()
        if not model:
            raise HTTPException(status_code=422, detail="The selected runtime profile has no model API identifier")
        base_url = "http://127.0.0.1:" + str(port)
        run_ids = []
        measurements = []
        config = {
            "benchmark_kind": "managed_runtime_smoke_benchmark_v1",
            "runtime_id": runtime_id,
            "profile_id": payload.profile_id,
            "profile_fingerprint": payload.profile_fingerprint,
            "profile_snapshot": profile,
            "artifact_evidence": _deployment_artifact_evidence(connection, lock, profile),
            "environment_evidence": _deployment_environment_evidence(),
            "runtime_name": runtime.get("name"),
            "runtime_argv": runtime_argv,
            "readiness_probe": readiness,
            "model_api_id": model,
            "system_prompt": "You are a helpful assistant.",
            "max_tokens": payload.max_tokens,
            "temperature": payload.temperature,
            "timeout_seconds": payload.timeout_seconds,
            "repetitions": payload.repetitions,
            "resource_sample_scope": "system_wide_and_verified_owned_process_group_attributed",
        }
        for repetition in range(1, payload.repetitions + 1):
            started_at = datetime.now(timezone.utc).isoformat()
            with lock:
                cursor = connection.execute(
                    """INSERT INTO experiments
                       (started_at,task_id,category,repetition,model,run_label,base_url,
                        config_json,prompt,status)
                       VALUES(?,?,?,?,?,?,?,?,?,'running')""",
                    (started_at, "phase6-runtime-smoke", "runtime_smoke", repetition,
                     model, "Phase 6 · " + str(profile.get("name") or model),
                     base_url, json.dumps(config, sort_keys=True), payload.prompt),
                )
                experiment_id = int(cursor.lastrowid)
                connection.commit()
            run_ids.append(experiment_id)

            def record_sample(sample, eid=experiment_id):
                row = {"experiment_id": eid, **sample}
                if "gpu_processes" in row:
                    row["gpu_processes_json"] = json.dumps(row.pop("gpu_processes"), ensure_ascii=False)
                if "gpu_available" in row:
                    row["gpu_available"] = int(bool(row["gpu_available"]))
                with lock:
                    columns = {item[1] for item in connection.execute("PRAGMA table_info(resource_samples)")}
                    row = {key: value for key, value in row.items() if key in columns}
                    keys = list(row)
                    connection.execute(
                        "INSERT INTO resource_samples (" + ",".join(keys) + ") VALUES (" +
                        ",".join("?" for _ in keys) + ")",
                        [row[key] for key in keys],
                    )
                    connection.commit()

            monitor = ResourceMonitor(
                1.0, record_sample,
                sampler=lambda: sample_runtime_resources(connection, lock, runtime_id),
            )
            result = None
            error = None
            try:
                monitor.start()
                result = stream_chat_completion(
                    base_url=base_url, api_key="no-key", model=model,
                    system_prompt="You are a helpful assistant.", prompt=payload.prompt,
                    max_tokens=payload.max_tokens, temperature=payload.temperature,
                    timeout=payload.timeout_seconds,
                )
                finish_reason = result.get("finish_reason")
                status = "completed" if finish_reason == "stop" else (
                    "truncated" if finish_reason == "length" else "incomplete"
                )
                measurements.append({
                    "experiment_id": experiment_id, "status": status,
                    "finish_reason": finish_reason,
                    "elapsed_seconds": result.get("elapsed_seconds"),
                    "time_to_first_token_seconds": result.get("time_to_first_token_seconds"),
                    "prompt_tokens": result.get("prompt_tokens"),
                    "completion_tokens": result.get("completion_tokens"),
                    "tokens_per_second": result.get("tokens_per_second"),
                })
                with lock:
                    connection.execute(
                        """UPDATE experiments SET finished_at=?,response=?,status=?,
                           finish_reason=?,elapsed_seconds=?,time_to_first_token_seconds=?,
                           prompt_tokens=?,completion_tokens=?,tokens_per_second=?,
                           evaluation_status='not_run_benchmark' WHERE id=? AND status='running'""",
                        (datetime.now(timezone.utc).isoformat(), result.get("response",""),
                         status, finish_reason, result.get("elapsed_seconds"),
                         result.get("time_to_first_token_seconds"), result.get("prompt_tokens"),
                         result.get("completion_tokens"), result.get("tokens_per_second"), experiment_id),
                    )
                    connection.commit()
            except Exception as exc:
                error = type(exc).__name__ + ": " + str(exc)[:1000]
                with lock:
                    connection.execute(
                        "UPDATE experiments SET finished_at=?,status='failed',error=? WHERE id=? AND status='running'",
                        (datetime.now(timezone.utc).isoformat(), error, experiment_id),
                    )
                    connection.commit()
                measurements.append({"experiment_id":experiment_id,"status":"failed","error":error})
            finally:
                try:
                    monitor.stop()
                except Exception:
                    # Telemetry collection is supplementary; benchmark outcome remains authoritative.
                    pass
            with lock:
                peaks = connection.execute(
                    """SELECT MAX(gpu_memory_used_mib) AS peak_vram_mib,
                              MAX(ram_used_mib) AS peak_ram_mib,
                              MAX(execution_gpu_memory_used_mib) AS peak_runtime_gpu_mib,
                              MAX(execution_process_memory_used_mib) AS peak_runtime_pss_mib
                       FROM resource_samples WHERE experiment_id=?""",
                    (experiment_id,),
                ).fetchone()
            measurements[-1]["peak_system_vram_mib"] = peaks["peak_vram_mib"]
            measurements[-1]["peak_system_ram_mib"] = peaks["peak_ram_mib"]
            measurements[-1]["peak_owned_process_gpu_mib"] = peaks["peak_runtime_gpu_mib"]
            measurements[-1]["peak_owned_process_pss_mib"] = peaks["peak_runtime_pss_mib"]
            if error:
                break
        benchmark_status = "completed" if measurements and all(item["status"] == "completed" for item in measurements) else "partial_or_failed"
        deployment_profile_id = uuid4().hex
        with lock:
            connection.execute(
                """INSERT INTO deployment_profile_snapshots
                   (id,source_profile_id,source_profile_fingerprint,runtime_id,model_api_id,
                    status,config_json,measurements_json,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (deployment_profile_id, payload.profile_id, payload.profile_fingerprint,
                 runtime_id, model, benchmark_status,
                 json.dumps(config, sort_keys=True),
                 json.dumps(measurements, sort_keys=True),
                 datetime.now(timezone.utc).isoformat()),
            )
            connection.commit()
        return {
            "status": benchmark_status,
            "runtime_id": runtime_id, "profile_id": payload.profile_id,
            "deployment_profile_id": deployment_profile_id,
            "experiment_ids": run_ids, "measurements": measurements,
            "resource_sample_scope": "system_wide_and_verified_owned_process_group_attributed",
            "runtime_activated": False, "runtime_profile_modified": False,
            "note": "An immutable deployment evidence snapshot was saved. Benchmark prompts were sent only to the verified loopback endpoint of this Evo-owned managed runtime.",
        }

    @router.get("/api/v1/hardware/deployment-profiles")
    def deployment_profile_list(limit: int = 50):
        bounded = min(max(limit, 1), 100)
        with lock:
            rows = connection.execute(
                """SELECT id,source_profile_id,source_profile_fingerprint,runtime_id,
                          model_api_id,status,created_at
                   FROM deployment_profile_snapshots ORDER BY created_at DESC LIMIT ?""",
                (bounded,),
            ).fetchall()
        return {"items":[dict(row) for row in rows]}

    @router.get("/api/v1/hardware/deployment-profiles/compare")
    def deployment_profile_compare(left_id: str, right_id: str):
        # Registered before the {profile_id} detail route so the literal
        # "compare" path is never shadowed by snapshot-id matching.
        with lock:
            left_row = connection.execute(
                "SELECT * FROM deployment_profile_snapshots WHERE id=?",
                (left_id,),
            ).fetchone()
            right_row = connection.execute(
                "SELECT * FROM deployment_profile_snapshots WHERE id=?",
                (right_id,),
            ).fetchone()
        if left_row is None:
            raise HTTPException(status_code=404,
                                detail="Left snapshot not found: %s" % left_id)
        if right_row is None:
            raise HTTPException(status_code=404,
                                detail="Right snapshot not found: %s" % right_id)
        left = dict(left_row)
        left["config"] = json.loads(left.pop("config_json"))
        left["measurements"] = json.loads(left.pop("measurements_json"))
        right = dict(right_row)
        right["config"] = json.loads(right.pop("config_json"))
        right["measurements"] = json.loads(right.pop("measurements_json"))
        return _compare_snapshot_rows(left, right)

    @router.get("/api/v1/hardware/deployment-profiles/{profile_id}")
    def deployment_profile_detail(profile_id: str):
        with lock:
            row = connection.execute(
                "SELECT * FROM deployment_profile_snapshots WHERE id=?", (profile_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Deployment profile snapshot not found")
        item = dict(row)
        item["config"] = json.loads(item.pop("config_json"))
        item["measurements"] = json.loads(item.pop("measurements_json"))
        return item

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

    from .runtime_sweep_api import build_runtime_sweep_router
    router.include_router(build_runtime_sweep_router(connection, lock, service, benchmark_lock))

    return router
