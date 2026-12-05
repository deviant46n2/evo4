"""Approval-gated runtime capability and dependency probe for installed backends.

The probe executes only an integrity-verified, Evo-installed llama-server after
an explicit per-probe approval. It uses a minimal environment, isolated working
directory, strict time/output/resource bounds, and records observed capabilities
as evidence rather than assuming support from release metadata.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import stat
import signal
import subprocess
import tempfile

from fastapi import APIRouter, HTTPException
from evo_experiments.model_discovery import inspect_backend_executables
from pydantic import BaseModel, Field

from .backend_install_api import _verify_promoted_installation


_MAX_OUTPUT_BYTES = 1024 * 1024
_TIMEOUT_SECONDS = 8


class BackendCapabilityApproval(BaseModel):
    approved: bool

    class Config:
        extra = "forbid"

class BackendCandidateProbeRequest(BaseModel):
    executable_path: str = Field(min_length=1, max_length=4096)
    executable_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    approved: bool

    class Config:
        extra = "forbid"


def _bounded_child_limits():
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    resource.setrlimit(resource.RLIMIT_FSIZE, (_MAX_OUTPUT_BYTES, _MAX_OUTPUT_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _run_probe(executable: Path, arguments: list[str], workdir: Path):
    """Run one bounded probe and kill its entire process group on timeout."""
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        environment = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": "C",
            "LC_ALL": "C",
            "HOME": str(workdir),
        }
        process = subprocess.Popen(
            [str(executable), *arguments],
            cwd=str(workdir),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            close_fds=True,
            start_new_session=True,
            preexec_fn=_bounded_child_limits,
        )
        timed_out = False
        try:
            returncode = process.wait(timeout=_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
            # A backend executable is third-party code. Do not leave descendants
            # running if the approved probe exceeds its strict time budget.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                returncode = process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                returncode = process.wait(timeout=2)
        stdout.seek(0)
        stderr.seek(0)
        out = stdout.read(_MAX_OUTPUT_BYTES + 1)
        err = stderr.read(_MAX_OUTPUT_BYTES + 1)
        if len(out) > _MAX_OUTPUT_BYTES or len(err) > _MAX_OUTPUT_BYTES:
            return {
                "status": "output_limit_exceeded", "returncode": None,
                "stdout": "", "stderr": "", "timed_out": timed_out,
            }
        return {
            "status": "timeout" if timed_out else (
                "completed" if returncode in (0, 1) else "nonzero_exit"
            ),
            "returncode": returncode,
            "stdout": out.decode("utf-8", errors="replace")[:_MAX_OUTPUT_BYTES],
            "stderr": err.decode("utf-8", errors="replace")[:_MAX_OUTPUT_BYTES],
            "timed_out": timed_out,
        }


def _capabilities(help_text: str):
    options = {
        "cpu_moe_all": ("--cpu-moe" in help_text),
        "cpu_moe_layers": ("--n-cpu-moe" in help_text or "-ncmoe" in help_text),
        "kv_cache_type_k": "--cache-type-k" in help_text,
        "kv_cache_type_v": "--cache-type-v" in help_text,
        "host_kv_cache": "--no-kv-offload" in help_text,
        "gpu_layer_offload": "--n-gpu-layers" in help_text or "-ngl" in help_text,
        "context_size": "--ctx-size" in help_text or "-c " in help_text,
        "model_path": "--model" in help_text,
        "host": "--host" in help_text,
        "port": "--port" in help_text,
        "batch_size": "--batch-size" in help_text or "-b " in help_text,
        "ubatch_size": "--ubatch-size" in help_text,
        "lazy_mode": "--lazy-mode" in help_text,
        "moe_cache": "--moe-cache" in help_text,
        "moe_cache_type": "--moe-cache-type" in help_text,
        "expert_offload": "--cpu-moe" in help_text or "--n-cpu-moe" in help_text,
    }
    return options


def probe_backend_candidate(executable_path: str, expected_sha256: str):
    """Run bounded identity probes against one exact local executable selected by the user."""
    candidate = Path(executable_path).expanduser()
    if not candidate.is_absolute():
        raise ValueError("Backend candidate path must be absolute")
    if any(parent.is_symlink() for parent in (candidate, *candidate.parents)):
        raise ValueError("Backend candidate path must not traverse symbolic links")
    executable = candidate.resolve(strict=True)
    before = executable.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size <= 0 or before.st_size > 256 * 1024 ** 2:
        raise ValueError("Backend candidate must be a regular file no larger than 256 MiB")
    if not os.access(executable, os.X_OK):
        raise ValueError("Backend candidate is not executable")
    if os.name != "posix":
        raise ValueError("Bounded backend capability probing is supported only on POSIX hosts")
    digest_before = _sha256(executable)
    if digest_before != expected_sha256:
        raise ValueError("Backend candidate changed after discovery; refresh discovery before probing")
    with tempfile.TemporaryDirectory(prefix="evo-backend-candidate-probe-") as work:
        working = Path(work)
        version = _run_probe(executable, ["--version"], working)
        help_result = _run_probe(executable, ["--help"], working)
    after = executable.stat()
    digest_after = _sha256(executable)
    identity_before = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
    identity_after = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    if identity_before != identity_after or digest_before != digest_after:
        raise ValueError("Backend candidate changed while it was being probed")
    help_text = help_result["stdout"] + "\n" + help_result["stderr"]
    version_text = version["stdout"] + "\n" + version["stderr"]
    static_records = inspect_backend_executables((str(executable),))
    static_evidence = static_records[0]["capabilities"] if static_records else {}
    return {
        "schema_version": 1,
        "status": "verified" if version["status"] == "completed" and help_result["status"] == "completed" else "incomplete",
        "executable_path": str(executable),
        "executable_sha256": digest_after,
        "file_size_bytes": after.st_size,
        "version_probe": version,
        "help_probe": help_result,
        "version_text": version_text[:4096],
        "capabilities": _capabilities(help_text),
        "static_evidence": static_evidence,
        "limitations": [
            "A bounded --version/--help probe does not prove model architecture support.",
            "Reported flags do not prove CUDA execution, model loading, PLE/MoE placement, or successful inference.",
            "The executable is user-managed; Evo did not install, replace, or modify it.",
        ],
    }


def probe_backend_installation(connection, lock, job_id: str):
    with lock:
        row = connection.execute(
            """SELECT id,manifest_json,manifest_sha256,result_json,promotion_marker_sha256,status
               FROM backend_install_jobs WHERE id=?""",
            (job_id,),
        ).fetchone()
    if row is None:
        raise KeyError("Backend installation not found")
    if row["status"] != "completed" or not row["result_json"]:
        raise ValueError("Only a completed Evo-managed backend installation can be probed")
    manifest = json.loads(row["manifest_json"])
    result = json.loads(row["result_json"])
    destination = Path(manifest["destination"])
    verified = _verify_promoted_installation(
        destination, row["manifest_sha256"], row["promotion_marker_sha256"],
    )
    if verified is None:
        raise ValueError("Backend installation failed exact promotion-marker integrity verification")
    executable = Path(verified["executable_path"])
    if str(executable) != str(Path(result.get("executable_path", ""))):
        raise ValueError("Installed executable identity does not match the durable installation result")
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("Installed backend executable is unavailable or not executable")
    if os.name != "posix":
        raise ValueError("Bounded backend capability probing is supported only on POSIX hosts")

    with tempfile.TemporaryDirectory(prefix="evo-backend-probe-") as work:
        working = Path(work)
        version = _run_probe(executable, ["--version"], working)
        help_result = _run_probe(executable, ["--help"], working)
    help_text = help_result["stdout"] + "\n" + help_result["stderr"]
    version_text = version["stdout"] + "\n" + version["stderr"]
    observed = _capabilities(help_text)
    status = (
        "verified" if version["status"] == "completed"
        and help_result["status"] == "completed" else "incomplete"
    )
    static_records = inspect_backend_executables((str(executable),))
    static_evidence = static_records[0]["capabilities"] if static_records else {}
    evidence = {
        "schema_version": 1,
        "installation_id": job_id,
        "probed_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "executable_path": str(executable),
        "executable_sha256": _sha256(executable),
        "version_probe": {key: value for key, value in version.items()},
        "help_probe": {key: value for key, value in help_result.items()},
        "version_text": version_text[:4096],
        "capabilities": observed,
        "static_evidence": static_evidence,
        "dependency_status": (
            "dynamic_loader_resolved" if version["status"] == "completed"
            else "unverified"
        ),
        "scope": "approved_local_executable_version_and_help_probe",
        "limitations": [
            "A successful version probe demonstrates that the dynamic loader resolved dependencies for this invocation; it does not prove every optional CUDA, GPU, or model feature works.",
            "Help-text flags are capability hints, not proof that a Qwen4 model loads or that a feature behaves correctly.",
            "The probe is not a network sandbox; it relies on explicit user approval and the curated, integrity-verified release artifact.",
        ],
    }
    encoded = json.dumps(evidence, sort_keys=True)
    with lock:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS backend_capability_probes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                installation_id TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            "INSERT INTO backend_capability_probes(installation_id,evidence_json,created_at) VALUES(?,?,?)",
            (job_id, encoded, evidence["probed_at"]),
        )
        connection.commit()
    return evidence


def build_backend_capability_router(connection, lock):
    router = APIRouter()

    with lock:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS backend_candidate_probes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                executable_path TEXT NOT NULL,
                executable_sha256 TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        connection.commit()

    @router.post("/api/v1/hardware/backend-candidate-probes")
    def run_backend_candidate_probe(request: BackendCandidateProbeRequest):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required before executing a local backend candidate")
        try:
            evidence = probe_backend_candidate(request.executable_path, request.executable_sha256)
        except (OSError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        with lock:
            connection.execute(
                """INSERT INTO backend_candidate_probes
                   (executable_path,executable_sha256,evidence_json,created_at)
                   VALUES(?,?,?,?)""",
                (evidence["executable_path"], evidence["executable_sha256"],
                 json.dumps(evidence, sort_keys=True), datetime.now(timezone.utc).isoformat()),
            )
            connection.commit()
        return evidence

    @router.get("/api/v1/hardware/backend-candidate-probes")
    def list_backend_candidate_probes():
        with lock:
            rows = connection.execute(
                "SELECT evidence_json FROM backend_candidate_probes ORDER BY id DESC LIMIT 50"
            ).fetchall()
        return {"items": [json.loads(row["evidence_json"]) for row in rows]}

    @router.post("/api/v1/hardware/backend-installations/{job_id}/capability-probe")
    def run_capability_probe(job_id: str, request: BackendCapabilityApproval):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required before executing an installed backend")
        try:
            return probe_backend_installation(connection, lock, job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/api/v1/hardware/backend-installations/{job_id}/capability-probes")
    def list_capability_probes(job_id: str):
        with lock:
            exists = connection.execute(
                "SELECT 1 FROM backend_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
            if exists is None:
                raise HTTPException(status_code=404, detail="Backend installation not found")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS backend_capability_probes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    installation_id TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )"""
            )
            rows = connection.execute(
                """SELECT evidence_json FROM backend_capability_probes
                   WHERE installation_id=? ORDER BY id DESC LIMIT 20""",
                (job_id,),
            ).fetchall()
        return {"items": [json.loads(item["evidence_json"]) for item in rows]}

    return router


def _sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
