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
import signal
import subprocess
import tempfile

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .backend_install_api import _verify_promoted_installation


_MAX_OUTPUT_BYTES = 1024 * 1024
_TIMEOUT_SECONDS = 8


class BackendCapabilityApproval(BaseModel):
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
        "batch_size": "--batch-size" in help_text or "-b " in help_text,
        "ubatch_size": "--ubatch-size" in help_text,
    }
    return options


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
