"""End-to-end model deployment proposal, managed launch, and active chat binding."""
from __future__ import annotations

import hashlib
import json
import socket
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from evo_experiments.gguf import inspect_gguf_set
from evo_experiments.intelligence import compute_placement_estimates, save_profile
from evo_experiments.model_runtime_fitting import build_auto_runtime_profile
from evo_experiments.monitor import sample_nvidia_smi
from evo_experiments.resource_measurements import attribute_gpu_processes_to_group
from evo_experiments.runtime_lifecycle import (
    _verify_runtime_process, _verify_guardian,
)
from .provider import OpenAICompatibleProvider


class ModelDeploymentFitRequest(BaseModel):
    model_acquisition_job_id: str = Field(min_length=1, max_length=64)
    backend_install_job_id: str = Field(min_length=1, max_length=64)

    class Config:
        extra = "forbid"


class ModelDeploymentLaunchRequest(BaseModel):
    approved: bool
    fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")

    class Config:
        extra = "forbid"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _verify_model_artifacts(manifest, destination):
    if not isinstance(manifest, dict) or not isinstance(manifest.get("artifacts"), list):
        raise ValueError("The model acquisition manifest is malformed")
    root = Path(destination).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The model acquisition destination is not a directory")
    verified = []
    for artifact in manifest["artifacts"]:
        if not isinstance(artifact, dict):
            raise ValueError("The model manifest contains an invalid artifact")
        relative = PurePosixPath(str(artifact.get("path") or ""))
        if relative.is_absolute() or not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
            raise ValueError("The model manifest contains an unsafe artifact path")
        candidate = root.joinpath(*relative.parts)
        if candidate.is_symlink() or any(parent.is_symlink() for parent in candidate.parents if parent != root.parent):
            raise ValueError("A model artifact path traverses a symbolic link")
        path = candidate.resolve(strict=True)
        if root not in path.parents or not path.is_file():
            raise ValueError("A model artifact escaped its approved destination")
        expected_size = artifact.get("size_bytes")
        expected_hash = artifact.get("sha256")
        if not isinstance(expected_size, int) or path.stat().st_size != expected_size:
            raise ValueError("A model artifact size changed after acquisition")
        if not isinstance(expected_hash, str) or _sha256(path) != expected_hash:
            raise ValueError("A model artifact checksum changed after acquisition")
        verified.append({"path": str(path), "sha256": expected_hash, "size_bytes": expected_size})
    gguf_files = [item["path"] for item in verified if item["path"].lower().endswith(".gguf")]
    if not gguf_files:
        raise ValueError("The acquired model contains no GGUF file")
    return verified, sorted(gguf_files)[0]


def _reserve_loopback_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _stop_unverified_runtime(runtime_service, runtime_id):
    """Release resources when a launched server cannot pass model/inference checks."""
    try:
        runtime_service.stop(runtime_id)
        return True
    except Exception:
        return False


def _live_model_path_from_proc(pid, proc_root="/proc"):
    """Read the live /proc/<pid>/cmdline and return the canonical --model path.

    This is the actual live process command line, not launch intent persisted
    in argv_json. Returns None when /proc is unreadable or --model is absent,
    which callers treat as fail-closed.
    """
    try:
        cmdline = (Path(proc_root) / str(int(pid)) / "cmdline").read_bytes()
    except OSError:
        return None
    args = cmdline.decode("utf-8", errors="replace").split("\x00")
    args = [a for a in args if a]
    for i, arg in enumerate(args):
        if arg == "--model" and i + 1 < len(args):
            try:
                return str(Path(args[i + 1]).expanduser().resolve(strict=True))
            except OSError:
                return str(Path(args[i + 1]).expanduser())
    return None


def _load_completed_jobs(acquisition_connection, acquisition_lock, connection, lock, model_job_id, backend_job_id):
    try:
        with acquisition_lock:
            model_row = acquisition_connection.execute(
                "SELECT * FROM model_acquisition_jobs WHERE id=?", (model_job_id,)
            ).fetchone()
        with lock:
            backend_row = connection.execute(
                "SELECT * FROM backend_install_jobs WHERE id=?", (backend_job_id,)
            ).fetchone()
            try:
                probe_row = connection.execute(
                    """SELECT evidence_json FROM backend_capability_probes
                       WHERE installation_id=? ORDER BY id DESC LIMIT 1""",
                    (backend_job_id,),
                ).fetchone()
            except sqlite3.OperationalError:
                probe_row = None
    except sqlite3.OperationalError as exc:
        raise ValueError("The model acquisition or backend installation store is unavailable") from exc
    if model_row is None or model_row["status"] != "completed" or not model_row["result_json"]:
        raise ValueError("The selected model has not completed checksum-verified acquisition")
    if backend_row is None or backend_row["status"] != "completed" or not backend_row["result_json"]:
        raise ValueError("The recommended backend has not completed installation")
    if probe_row is None:
        raise ValueError("The installed backend has not passed its bounded capability probe")
    model_manifest = json.loads(model_row["manifest_json"])
    model_result = json.loads(model_row["result_json"])
    backend_manifest = json.loads(backend_row["manifest_json"])
    backend_result = json.loads(backend_row["result_json"])
    backend_evidence = json.loads(probe_row["evidence_json"])
    if (model_manifest.get("manifest_sha256") != model_row["manifest_sha256"]
            or model_result.get("manifest_sha256") != model_row["manifest_sha256"]):
        raise ValueError("The acquired model manifest identity does not match its durable job record")
    if model_result.get("status") != "acquired_and_verified":
        raise ValueError("The model acquisition record is not fully verified")
    if backend_evidence.get("status") != "verified" or backend_evidence.get("installation_id") != backend_job_id:
        raise ValueError("The backend probe evidence does not match the selected installation")
    executable_path = backend_result.get("executable_path")
    if not isinstance(executable_path, str) or not executable_path:
        raise ValueError("The installed backend executable path is missing")
    executable = Path(executable_path).resolve(strict=True)
    if not executable.is_file() or not executable.stat().st_mode & 0o111:
        raise ValueError("The installed backend executable is unavailable")
    executable_sha256 = _sha256(executable)
    if executable_sha256 != backend_evidence.get("executable_sha256"):
        raise ValueError("The installed backend changed after its capability probe")
    if str(executable) != backend_evidence.get("executable_path"):
        raise ValueError("The probed backend path does not match the installed executable")
    verified_artifacts, model_file = _verify_model_artifacts(
        model_manifest, model_result.get("destination") or model_row["destination"]
    )
    return {
        "model_row": dict(model_row), "model_manifest": model_manifest,
        "model_result": model_result, "model_artifacts": verified_artifacts,
        "model_file": model_file, "backend_row": dict(backend_row),
        "backend_manifest": backend_manifest, "backend_result": backend_result,
        "backend_evidence": backend_evidence, "executable_path": str(executable),
        "executable_sha256": executable_sha256,
    }


def _reconcile_interrupted_deployments(connection, lock, runtime_service):
    """Stop incomplete deployment runtimes; never infer activation from process liveness."""
    list_runtimes = getattr(runtime_service, "list", None)
    stop_runtime = getattr(runtime_service, "stop", None)
    recovery_scan_ok = callable(list_runtimes)
    try:
        recovered_runtimes = list_runtimes() if recovery_scan_ok else []
    except Exception:
        recovered_runtimes = []
        recovery_scan_ok = False
    with lock:
        interrupted = connection.execute(
            """SELECT id,status FROM model_deployment_proposals
               WHERE status IN ('launching','recovery_required')"""
        ).fetchall()
    unresolved = []
    for interrupted_row in interrupted:
        interrupted_id = interrupted_row["id"]
        matching = next(
            (item for item in recovered_runtimes
             if item.get("approval_proposal_id") == interrupted_id),
            None,
        )
        runtime_id = matching.get("id") if matching else None
        stopped = recovery_scan_ok and (
            matching is None or matching.get("status") in ("stopped", "failed")
        )
        if matching is not None and not stopped:
            try:
                if not callable(stop_runtime):
                    raise RuntimeError("managed runtime stop operation is unavailable")
                stop_result = stop_runtime(runtime_id)
                stopped = isinstance(stop_result, dict) and stop_result.get("status") in ("stopped", "failed")
            except Exception:
                stopped = False
        stamp = datetime.now(timezone.utc).isoformat()
        state = "failed" if stopped else "recovery_required"
        reason = (
            "Deployment was interrupted before its activation evidence was committed. "
            + ("The incomplete runtime was stopped; prepare a fresh deployment."
               if matching is not None else
               "No matching managed runtime remains; prepare a fresh deployment.")
        )
        if not stopped:
            reason = "Deployment was interrupted and Evo could not verify that its managed runtime stopped. Open Advanced runtime tools and resolve the runtime before retrying."
            unresolved.append(interrupted_id)
        with lock:
            connection.execute(
                """UPDATE model_deployment_proposals
                   SET status=?,runtime_id=?,error=?
                   WHERE id=? AND status IN ('launching','recovery_required')""",
                (state, runtime_id, reason, interrupted_id),
            )
            connection.commit()
    return unresolved


def build_model_deployment_router(acquisition_connection, acquisition_lock, connection, lock, runtime_service):
    router = APIRouter()
    with lock:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS model_deployment_proposals (
                id TEXT PRIMARY KEY,
                fingerprint TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                runtime_id TEXT,
                profile_id TEXT,
                model_id TEXT,
                smoke_test_json TEXT,
                error TEXT NOT NULL DEFAULT ''
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS active_model_runtime (
                singleton_id INTEGER PRIMARY KEY CHECK(singleton_id=1),
                runtime_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                model_id TEXT NOT NULL,
                base_url TEXT NOT NULL,
                activated_at TEXT NOT NULL,
                smoke_test_json TEXT NOT NULL DEFAULT '{}',
                approval_proposal_id TEXT NOT NULL DEFAULT ''
            )"""
        )
        active_columns = {row[1] for row in connection.execute("PRAGMA table_info(active_model_runtime)")}
        if "smoke_test_json" not in active_columns:
            connection.execute("ALTER TABLE active_model_runtime ADD COLUMN smoke_test_json TEXT NOT NULL DEFAULT '{}'")
        if "approval_proposal_id" not in active_columns:
            connection.execute("ALTER TABLE active_model_runtime ADD COLUMN approval_proposal_id TEXT NOT NULL DEFAULT ''")
        proposal_columns = {row[1] for row in connection.execute("PRAGMA table_info(model_deployment_proposals)")}
        if "smoke_test_json" not in proposal_columns:
            connection.execute("ALTER TABLE model_deployment_proposals ADD COLUMN smoke_test_json TEXT")
        connection.commit()

    # Reconcile durable claims before accepting any new deployment request.
    _reconcile_interrupted_deployments(connection, lock, runtime_service)

    @router.post("/api/v1/hardware/model-deployments/fit-preview")
    def model_deployment_fit_preview(request: ModelDeploymentFitRequest):
        unresolved = _reconcile_interrupted_deployments(connection, lock, runtime_service)
        if unresolved:
            raise HTTPException(
                status_code=409,
                detail="A previous managed model runtime still requires recovery. Stop it in Advanced runtime tools before preparing another deployment.",
            )
        try:
            jobs = _load_completed_jobs(
                acquisition_connection, acquisition_lock, connection, lock,
                request.model_acquisition_job_id, request.backend_install_job_id,
            )
            gguf_info = inspect_gguf_set([
                item["path"] for item in jobs["model_artifacts"]
                if item["path"].lower().endswith(".gguf")
            ])
            jobs["model_file"] = gguf_info["shard_files"][0]
            try:
                hardware = sample_nvidia_smi()
            except Exception:
                hardware = {}
            port = _reserve_loopback_port()
            model_name = (
                jobs["model_manifest"]["repository"].rsplit("/", 1)[-1]
                + " · " + jobs["model_manifest"]["quantization"]
            )
            fit = build_auto_runtime_profile(
                gguf_info, jobs["backend_evidence"], hardware,
                model_file=jobs["model_file"], executable_path=jobs["executable_path"],
                model_name=model_name, port=port,
            )
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if fit.get("status") != "candidate_ready":
            return {
                "status": "blocked", "reason": fit.get("reason", "No safe runtime candidate was found"),
                "hardware_budget": fit.get("hardware_budget"),
                "limitations": fit.get("limitations", []),
                "model": model_name,
                "backend": jobs["backend_manifest"].get("tag"),
            }
        profile = fit["profile"]
        profile["notes"] = (
            profile.get("notes", "") + " "
            + "Source: " + jobs["model_manifest"]["repository"]
            + "@" + jobs["model_manifest"]["revision"]
            + " (" + jobs["model_manifest"]["quantization"] + "). "
            + "Backend: " + jobs["backend_manifest"]["repository"]
            + "@" + jobs["backend_manifest"]["tag"] + "."
        )[:4000]
        model_file_path = Path(jobs["model_file"])
        try:
            canonical_model_path = model_file_path.expanduser().resolve(strict=True)
            model_stat = canonical_model_path.stat()
        except OSError:
            canonical_model_path = model_file_path
            model_stat = None
        identity_evidence = {
            "model_file_canonical": str(canonical_model_path),
            "model_file": str(model_file_path),
        }
        if model_stat is not None:
            identity_evidence["model_file_size"] = model_stat.st_size
            identity_evidence["model_file_mtime_ns"] = model_stat.st_mtime_ns
        expected_model_identity = {
            "identity_evidence": identity_evidence,
            "descriptive_metadata": {
                "repository": jobs["model_manifest"].get("repository"),
                "revision": jobs["model_manifest"].get("revision"),
                "quantization": jobs["model_manifest"].get("quantization"),
            },
            "artifact_sha256": jobs["model_artifacts"][0]["sha256"] if jobs["model_artifacts"] else None,
        }
        payload = {
            "model_job_id": request.model_acquisition_job_id,
            "model_manifest_sha256": jobs["model_row"]["manifest_sha256"],
            "model_manifest": jobs["model_manifest"],
            "model_result": jobs["model_result"],
            "model_artifacts": jobs["model_artifacts"],
            "model_file": jobs["model_file"],
            "expected_model_identity": expected_model_identity,
            "backend_job_id": request.backend_install_job_id,
            "backend_manifest_sha256": jobs["backend_row"]["manifest_sha256"],
            "backend_manifest": jobs["backend_manifest"],
            "backend_executable_path": jobs["executable_path"],
            "backend_executable_sha256": jobs["executable_sha256"],
            "backend_evidence": jobs["backend_evidence"],
            "gguf_info": gguf_info,
            "profile": profile,
            "fit": {key: value for key, value in fit.items() if key != "profile"},
        }
        fingerprint = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        proposal_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=5)
        with lock:
            connection.execute(
                """INSERT INTO model_deployment_proposals
                   (id,fingerprint,payload_json,status,created_at,expires_at)
                   VALUES(?,?,?,?,?,?)""",
                (proposal_id, fingerprint, json.dumps(payload, sort_keys=True, separators=(",", ":")),
                 "previewed", now.isoformat(), expires.isoformat()),
            )
            connection.commit()
        return {
            "status": "candidate_ready", "proposal_id": proposal_id,
            "fingerprint": fingerprint, "expires_at": expires.isoformat(),
            "model": model_name,
            "backend": jobs["backend_manifest"]["repository"] + " · " + jobs["backend_manifest"]["tag"],
            "selected": fit["selected"], "estimates": fit["estimates"],
            "hardware_budget": fit["hardware_budget"],
            "limitations": fit["limitations"],
            "advanced": {
                "profile": profile,
                "model_artifacts": jobs["model_artifacts"],
                "backend_executable_path": jobs["executable_path"],
                "backend_executable_sha256": jobs["executable_sha256"],
                "expected_model_identity": expected_model_identity,
            },
        }

    @router.get("/api/v1/hardware/model-deployments/proposals/{proposal_id}")
    def model_deployment_proposal_status(proposal_id: str):
        with lock:
            row = connection.execute(
                """SELECT id,status,runtime_id,profile_id,model_id,error,created_at,expires_at
                   FROM model_deployment_proposals WHERE id=?""",
                (proposal_id,),
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Model deployment proposal not found")
        return dict(row)

    @router.post("/api/v1/hardware/model-deployments/{proposal_id}/launch")
    def model_deployment_launch(proposal_id: str, request: ModelDeploymentLaunchRequest):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required before launching the model")
        with lock:
            row = connection.execute(
                "SELECT * FROM model_deployment_proposals WHERE id=?", (proposal_id,)
            ).fetchone()
        if row is None or row["status"] != "previewed":
            raise HTTPException(status_code=404, detail="A current model deployment proposal was not found")
        if datetime.now(timezone.utc) >= datetime.fromisoformat(row["expires_at"]):
            with lock:
                connection.execute(
                    "UPDATE model_deployment_proposals SET status='expired' WHERE id=? AND status='previewed'",
                    (proposal_id,),
                )
                connection.commit()
            raise HTTPException(status_code=409, detail="The fit preview expired; prepare the deployment again")
        if request.fingerprint != row["fingerprint"]:
            raise HTTPException(status_code=409, detail="The deployment preview changed; review a fresh preview")
        claim_time = datetime.now(timezone.utc)
        with lock:
            claimed = connection.execute(
                """UPDATE model_deployment_proposals SET status='launching',error=''
                   WHERE id=? AND status='previewed' AND fingerprint=? AND expires_at>?""",
                (proposal_id, request.fingerprint, claim_time.isoformat()),
            )
            connection.commit()
            if claimed.rowcount != 1:
                raise HTTPException(status_code=409, detail="This deployment is already being launched, expired, or is no longer available")
        try:
            payload = json.loads(row["payload_json"])
            if not isinstance(payload, dict) or not isinstance(payload.get("profile"), dict):
                raise ValueError("The deployment proposal payload is malformed")
            jobs = _load_completed_jobs(
                acquisition_connection, acquisition_lock, connection, lock,
                payload["model_job_id"], payload["backend_job_id"],
            )
            if (jobs["model_row"]["manifest_sha256"] != payload["model_manifest_sha256"]
                    or jobs["backend_row"]["manifest_sha256"] != payload["backend_manifest_sha256"]
                    or jobs["executable_sha256"] != payload["backend_executable_sha256"]
                    or jobs["model_file"] != payload["model_file"]):
                raise ValueError("Model or backend identity changed after fit preview")
            try:
                hardware = sample_nvidia_smi()
            except Exception:
                hardware = {}
            fresh_fit = build_auto_runtime_profile(
                payload["gguf_info"], jobs["backend_evidence"], hardware,
                model_file=jobs["model_file"], executable_path=jobs["executable_path"],
                model_name=payload["profile"]["model"],
                port=payload["profile"]["readiness_probe_port"],
            )
            if fresh_fit.get("status") != "candidate_ready" or fresh_fit.get("profile") != {
                key: value for key, value in payload["profile"].items() if key != "notes"
            }:
                # The stored notes include provenance appended after the fit function.
                expected = dict(fresh_fit.get("profile") or {})
                expected["notes"] = payload["profile"].get("notes", "")
                if fresh_fit.get("status") != "candidate_ready" or expected != payload["profile"]:
                    raise ValueError("Hardware or compatibility evidence changed; prepare a fresh fit preview")
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            with lock:
                connection.execute(
                    "UPDATE model_deployment_proposals SET status='failed',error=? WHERE id=? AND status='launching'",
                    (str(exc)[:500], proposal_id),
                )
                connection.commit()
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        profile = dict(payload["profile"])
        try:
            gpu_layers_count = int(profile.get("gpu_layers") or 0)
            if not 0 <= gpu_layers_count <= int(profile["layers"]):
                raise ValueError("generated GPU layer count is outside the model layer range")
        except (KeyError, TypeError, ValueError) as exc:
            with lock:
                connection.execute(
                    "UPDATE model_deployment_proposals SET status='failed',error=? WHERE id=? AND status='launching'",
                    (("invalid generated GPU placement: " + str(exc))[:500], proposal_id),
                )
                connection.commit()
            raise HTTPException(status_code=422, detail="Evo generated an invalid GPU placement: " + str(exc)) from exc
        profile_id = uuid.uuid4().hex
        profile["id"] = profile_id
        profile["name"] = (str(profile.get("name") or "Evo automatic model")[:86] + " · " + profile_id[:6])
        with lock:
            try:
                saved_profile = save_profile(connection, profile)
                connection.commit()
            except (ValueError, sqlite3.IntegrityError) as exc:
                connection.rollback()
                connection.execute(
                    "UPDATE model_deployment_proposals SET status='failed',error=? WHERE id=? AND status='launching'",
                    (("profile save failed: " + str(exc))[:500], proposal_id),
                )
                connection.commit()
                raise HTTPException(status_code=422, detail="Evo could not save the generated runtime profile: " + str(exc)) from exc
        try:
            estimates = compute_placement_estimates(profile)
            resource_estimates = {
                "estimated_vram_mib": estimates["estimated_vram_mib"],
                "estimated_ram_mib": estimates["estimated_ram_mib"],
                "estimated_cpu_cores": profile.get("estimated_cpu_cores"),
            }
        except (KeyError, TypeError, ValueError) as exc:
            with lock:
                connection.execute(
                    "UPDATE model_deployment_proposals SET status='failed',error=? WHERE id=? AND status='launching'",
                    (("resource estimate failed: " + str(exc))[:500], proposal_id),
                )
                connection.commit()
            raise HTTPException(status_code=422, detail="Evo could not calculate launch resource estimates: " + str(exc)) from exc
        now = datetime.now(timezone.utc)
        try:
            runtime = runtime_service.create(
                name=profile["name"],
                argv=[profile["executable_path"], *profile["allowed_arguments"]],
                working_directory=str(Path(profile["model_file"]).parent),
                authorized=True,
                resource_estimates=resource_estimates,
                source_profile_id=profile_id,
                approval_evidence={
                    "proposal_id": proposal_id, "fingerprint": row["fingerprint"],
                    "approved_at": now.isoformat(),
                    "provenance": {
                        "channel": "evo_desktop",
                        "method": "explicit_model_deployment_approval",
                        "scope": "pinned_model_backend_and_runtime_profile",
                    },
                },
                readiness_probe={"type": "llama_cpp_http", "port": profile["readiness_probe_port"]},
            )
        except Exception as exc:
            with lock:
                connection.execute(
                    "UPDATE model_deployment_proposals SET status='failed',profile_id=?,error=? WHERE id=?",
                    (profile_id, str(exc)[:500], proposal_id),
                )
                connection.commit()
            raise HTTPException(status_code=409, detail="The managed runtime did not start safely: " + str(exc)[:300]) from exc

        base_url = "http://127.0.0.1:" + str(profile["readiness_probe_port"])
        # /v1/models reports model identifiers, not cryptographic attestation of
        # loaded weights. Treat it as API availability only; do not use it for
        # identity verification. Identity is established by live process-level
        # evidence: verify the workload is still running under the verified
        # guardian session (defeats PID reuse via start_ticks), then confirm
        # the live /proc cmdline --model points to the exact approved artifact.
        pid = runtime.get("pid")
        process_start_ticks = runtime.get("process_start_ticks")
        process_group_id = runtime.get("process_group_id")
        guardian_pid = runtime.get("guardian_pid")

        live_record = {
            "pid": pid,
            "process_start_ticks": process_start_ticks,
            "process_group_id": process_group_id,
            "guardian_pid": guardian_pid,
            # _verify_guardian compares all persisted guardian identity fields;
            # omitting any of them makes every otherwise-valid launch fail closed.
            "guardian_start_ticks": runtime.get("guardian_start_ticks"),
            "guardian_exe_device": runtime.get("guardian_exe_device"),
            "guardian_exe_inode": runtime.get("guardian_exe_inode"),
        }

        # Verify the live workload process through /proc. The persisted argv_json
        # is launch intent, not proof of the live process. _verify_runtime_process
        # checks that the workload PID is alive (not zombie), its process group
        # matches the approved group, its session matches the guardian, and its
        # start ticks match (PID reuse changes start_ticks).
        process_verified = False
        guardian_verified = False
        if (isinstance(pid, int) and pid > 0
                and isinstance(process_start_ticks, int) and process_start_ticks >= 0
                and isinstance(process_group_id, int) and process_group_id > 0
                and isinstance(guardian_pid, int) and guardian_pid > 0):
            try:
                process_verified = _verify_runtime_process(live_record)
            except Exception:
                process_verified = False
            if process_verified:
                try:
                    guardian_verified = _verify_guardian(live_record)
                except Exception:
                    guardian_verified = False

        expected_identity = payload.get("expected_model_identity") or {}
        identity_evidence = expected_identity.get("identity_evidence") or {}
        expected_model_file = identity_evidence.get("model_file_canonical")

        # Read the live /proc/<pid>/cmdline to extract --model. This is the
        # actual live command line, defeating any post-launch argv replacement.
        live_model_path = None
        if isinstance(pid, int) and pid > 0:
            live_model_path = _live_model_path_from_proc(pid)

        argv_model_match = False
        if expected_model_file and live_model_path is not None:
            argv_model_match = (live_model_path == expected_model_file)

        if not process_verified or not guardian_verified or not argv_model_match:
            stopped = _stop_unverified_runtime(runtime_service, runtime["id"])
            parts = []
            if not process_verified:
                parts.append(
                    "The live workload process could not be verified through /proc: "
                    "it may have exited, its PID may have been reused, or its "
                    "process group/session may not match the approved launch."
                )
            if not guardian_verified and isinstance(guardian_pid, int) and guardian_pid > 0:
                parts.append(
                    "The guardian process identity could not be re-verified through /proc."
                )
            if not argv_model_match:
                parts.append(
                    "The live process command line does not specify the approved model path "
                    + repr(expected_model_file)
                    + "; /proc cmdline reported: " + repr(live_model_path)
                )
            base_reason = " ".join(parts)
            reason = base_reason + (
                " The unverified runtime was stopped." if stopped
                else " Evo could not confirm that the runtime stopped."
            )
            with lock:
                connection.execute(
                    """UPDATE model_deployment_proposals SET status='running_not_activated',
                       runtime_id=?,profile_id=?,error=? WHERE id=?""",
                    (runtime["id"], profile_id,
                     reason, proposal_id),
                )
                connection.commit()
            return {
                "status": "running_not_activated", "runtime": runtime,
                "profile_id": profile_id, "active_in_chat": False,
                "runtime_stopped": stopped, "reason": reason,
                "expected_model_identity": expected_identity,
                "process_verified": process_verified,
                "guardian_verified": guardian_verified,
                "argv_model_match": argv_model_match,
                "live_model_path": live_model_path,
            }
        model_id = expected_model_file or profile.get("model") or ""
        smoke_provider = OpenAICompatibleProvider(base_url, "no-key", model_id, timeout=45)
        try:
            smoke_result = smoke_provider.chat(
                [{"role": "user", "content": "Reply with exactly EVO_READY."}],
                max_tokens=16, temperature=0.0, timeout_seconds=45,
            )
            smoke_content = str(smoke_result.get("content") or "").strip()
            smoke_finish = smoke_result.get("finish_reason")
            if not smoke_content or smoke_finish not in ("stop", "length"):
                raise ValueError("The model returned no completed text response")
            smoke_evidence = {
                "status": "passed",
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "response_sha256": hashlib.sha256(smoke_content.encode("utf-8")).hexdigest(),
                "elapsed_seconds": smoke_result.get("elapsed_seconds"),
                "ttft_seconds": smoke_result.get("ttft_seconds"),
                "prompt_tokens": smoke_result.get("prompt_tokens"),
                "completion_tokens": smoke_result.get("completion_tokens"),
                "finish_reason": smoke_finish,
                "response_content_recorded": False,
            }
        except Exception as exc:
            reason = "The bounded inference smoke test failed: " + str(exc)[:300]
            stopped = _stop_unverified_runtime(runtime_service, runtime["id"])
            with lock:
                connection.execute(
                    """UPDATE model_deployment_proposals SET status='running_not_activated',
                       runtime_id=?,profile_id=?,model_id=?,error=? WHERE id=?""",
                    (runtime["id"], profile_id, model_id,
                     reason + (" The unverified runtime was stopped." if stopped else " Evo could not confirm that the runtime stopped."),
                     proposal_id),
                )
                connection.commit()
            return {
                "status": "running_not_activated", "runtime": runtime,
                "profile_id": profile_id, "model_id": model_id,
                "active_in_chat": False, "runtime_stopped": stopped, "reason": reason,
            }
        gpu_layers = gpu_layers_count
        if gpu_layers > 0:
            try:
                gpu_sample = sample_nvidia_smi()
            except Exception:
                gpu_sample = {}
            try:
                gpu_attribution = attribute_gpu_processes_to_group(
                    gpu_sample.get("gpu_processes", []),
                    runtime.get("process_group_id"),
                    probe_available=gpu_sample.get("gpu_processes_available") is True,
                )
            except Exception as exc:
                gpu_attribution = {"status": "gpu_process_attribution_failed", "error": str(exc)[:200],
                                   "process_count": None, "memory_used_mib": None}
            if (gpu_attribution.get("status") != "attributed"
                    or not isinstance(gpu_attribution.get("memory_used_mib"), (int, float))
                    or gpu_attribution["memory_used_mib"] <= 0):
                reason = (
                    "The runtime produced text, but Evo could not verify GPU memory use "
                    "belonging to this managed process group. It will not claim GPU offload."
                )
                stopped = _stop_unverified_runtime(runtime_service, runtime["id"])
                with lock:
                    connection.execute(
                        """UPDATE model_deployment_proposals SET status='running_not_activated',
                           runtime_id=?,profile_id=?,model_id=?,error=? WHERE id=?""",
                        (runtime["id"], profile_id, model_id,
                         reason + (" The unverified runtime was stopped." if stopped else " Evo could not confirm that the runtime stopped."),
                         proposal_id),
                    )
                    connection.commit()
                return {
                    "status": "running_not_activated", "runtime": runtime,
                    "profile_id": profile_id, "model_id": model_id,
                    "active_in_chat": False, "runtime_stopped": stopped,
                    "reason": reason, "gpu_execution": gpu_attribution,
                }
            smoke_evidence["gpu_execution"] = {
                "status": "managed_process_vram_attributed",
                "process_count": gpu_attribution["process_count"],
                "memory_used_mib": gpu_attribution["memory_used_mib"],
                "expected_weight_vram_mib": profile.get("resident_vram_mib"),
                "note": "VRAM use is attributed to the managed process group; this is not a sustained GPU-utilization benchmark.",
            }
        else:
            smoke_evidence["gpu_execution"] = {"status": "not_requested", "process_count": 0}
        # The process may exit or be replaced while the inference smoke test
        # and GPU attribution are running. Re-check the same live identities
        # immediately before committing the active-provider binding.
        final_process_verified = False
        final_guardian_verified = False
        final_live_model_path = None
        try:
            final_process_verified = _verify_runtime_process(live_record)
            final_guardian_verified = _verify_guardian(live_record)
            if final_process_verified and final_guardian_verified:
                final_live_model_path = _live_model_path_from_proc(pid)
        except Exception:
            pass
        if (not final_process_verified or not final_guardian_verified
                or final_live_model_path != expected_model_file):
            stopped = _stop_unverified_runtime(runtime_service, runtime["id"])
            reason = (
                "The managed runtime identity changed or became unverifiable "
                "after inference verification and before provider activation."
            )
            with lock:
                connection.execute(
                    """UPDATE model_deployment_proposals SET status='running_not_activated',
                       runtime_id=?,profile_id=?,model_id=?,error=? WHERE id=?""",
                    (runtime["id"], profile_id, model_id,
                     reason + (" The unverified runtime was stopped." if stopped
                               else " Evo could not confirm that the runtime stopped."),
                     proposal_id),
                )
                connection.commit()
            return {
                "status": "running_not_activated", "runtime": runtime,
                "profile_id": profile_id, "model_id": model_id,
                "active_in_chat": False, "runtime_stopped": stopped,
                "reason": reason, "process_verified": final_process_verified,
                "guardian_verified": final_guardian_verified,
                "live_model_path": final_live_model_path,
            }

        activated_at = datetime.now(timezone.utc).isoformat()
        try:
            with lock:
                connection.execute(
                    """INSERT INTO active_model_runtime
                       (singleton_id,runtime_id,profile_id,model_id,base_url,activated_at,smoke_test_json,approval_proposal_id)
                       VALUES(1,?,?,?,?,?,?,?)
                       ON CONFLICT(singleton_id) DO UPDATE SET
                         runtime_id=excluded.runtime_id,profile_id=excluded.profile_id,
                         model_id=excluded.model_id,base_url=excluded.base_url,
                         activated_at=excluded.activated_at,smoke_test_json=excluded.smoke_test_json,
                         approval_proposal_id=excluded.approval_proposal_id""",
                    (runtime["id"], profile_id, model_id, base_url, activated_at,
                     json.dumps(smoke_evidence, sort_keys=True), proposal_id),
                )
                connection.execute(
                    """UPDATE model_deployment_proposals SET status='running',
                       runtime_id=?,profile_id=?,model_id=?,smoke_test_json=?,error='' WHERE id=?""",
                    (runtime["id"], profile_id, model_id,
                     json.dumps(smoke_evidence, sort_keys=True), proposal_id),
                )
                connection.commit()
        except Exception as exc:
            with lock:
                connection.rollback()
                connection.execute(
                    "UPDATE model_deployment_proposals SET status='failed',error=? WHERE id=?",
                    (("active model persistence failed: " + str(exc))[:500], proposal_id),
                )
                connection.commit()
            stopped = _stop_unverified_runtime(runtime_service, runtime["id"])
            raise HTTPException(
                status_code=409,
                detail="The model passed inference checks but Evo could not safely persist its active state. "
                       + ("The new runtime was stopped." if stopped else "Evo could not confirm that the new runtime stopped."),
            ) from exc
        return {
            "status": "running", "runtime": runtime, "profile_id": profile_id,
            "model_id": model_id, "base_url": base_url, "active_in_chat": True,
            "proposal_id": proposal_id, "smoke_test": smoke_evidence,
            "process_verified": process_verified,
            "guardian_verified": guardian_verified,
            "argv_model_match": argv_model_match,
            "live_model_path": live_model_path,
        }

    @router.get("/api/v1/hardware/model-deployments/active")
    def model_deployment_active():
        with lock:
            active = connection.execute(
                "SELECT * FROM active_model_runtime WHERE singleton_id=1"
            ).fetchone()
            if active is None:
                return {"active": False}
            runtime = connection.execute(
                "SELECT status,readiness_status,error FROM managed_runtimes WHERE id=?",
                (active["runtime_id"],),
            ).fetchone()
        return {
            "active": True, "runtime_id": active["runtime_id"],
            "profile_id": active["profile_id"], "model_id": active["model_id"],
            "proposal_id": active["approval_proposal_id"],
            "base_url": active["base_url"], "activated_at": active["activated_at"],
            "runtime_status": runtime["status"] if runtime else "unknown",
            "readiness_status": runtime["readiness_status"] if runtime else "unknown",
            "smoke_test": json.loads(active["smoke_test_json"] or "{}"),
            "error": runtime["error"] if runtime else "Runtime record is unavailable",
        }

    @router.delete("/api/v1/hardware/model-deployments/active")
    def model_deployment_clear_active():
        with lock:
            connection.execute("DELETE FROM active_model_runtime WHERE singleton_id=1")
            connection.commit()
        return {"active": False, "runtime_stopped": False}

    return router
