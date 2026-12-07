"""Approval-gated native Basalt/Qwen4 acquisition and managed deployment.

The model pack is deliberately separate from GGUF acquisition. Preview is read-only;
downloads and runtime launch require approval bound to immutable digests.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import Executor
from datetime import datetime, timezone, timedelta
from pathlib import Path, PurePosixPath
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from evo_experiments.artifact_acquisition import manifest_digest, validate_manifest
from evo_experiments.acquisition_workflow import (
    create_acquisition_preview, begin_acquisition, run_acquisition,
    get_acquisition_job,
)
from evo_experiments.monitor import sample_nvidia_smi
from evo_experiments.resource_measurements import attribute_gpu_processes_to_group
from evo_experiments.runtime_lifecycle import verify_runtime_process_identity, verify_guardian_identity
from .provider import OpenAICompatibleProvider

_REPO = "jesdga/Qwen4-35B-A3B-Basalt"
_MODEL_FILE = "Qwen4-35B-A3B-NVFP4.basalt"
_MODEL_REVISION = "6c7102b3"
_MODEL_SIZE = 34_384_266_479
_MODEL_SHA256 = "bf3508be2b110236fe6142182821ef774a7dce3fa18f0c5dc94cd7c49d2531fb"
_BACKEND_VERSION = "0.7.0"
_BACKEND_URL = "https://github.com/jesdga95/basalt/releases/download/v0.7.0/basalt-v0.7.0-linux-x64.tar.gz"
_BACKEND_SIZE = 115_873_872
_BACKEND_SHA256 = "a07e227d5be05c4e0e59750330c953efa47d6c3b12efec49c21762f5fed00c80"
_DOWNLOAD_HOSTS = {
    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.huggingface.co",
    "cdn-lfs-eu-1.huggingface.co", "cdn-lfs-ap-1.huggingface.co",
    "us.aws.cdn.hf.co", "eu.aws.cdn.hf.co", "ap.aws.cdn.hf.co",
    "cas-bridge.xethub.hf.co", "cas-server.xethub.hf.co",
}
_BACKEND_ROOT = Path("/mnt/evo-ssd/evo/backends/basalt")
_MODEL_ROOT = Path("/mnt/evo-ssd/evo/models")
_CHUNK = 1024 * 1024
_CANCEL = {}
_CANCEL_LOCK = threading.RLock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_url(url, *, github=False):
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("download URL has an invalid port") from None
    if (parsed.scheme != "https" or host not in _DOWNLOAD_HOSTS
            or parsed.username or parsed.password or port not in (None, 443)
            or parsed.fragment or "\\" in parsed.path or "\x00" in parsed.path):
        raise ValueError("download URL escaped the approved HTTPS host allowlist")
    if github and not parsed.path.startswith("/jesdga95/basalt/releases/download/v0.7.0/"):
        raise ValueError("Basalt archive URL is outside the pinned release path")
    return parsed


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _safe_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(url, target, expected_size, expected_sha, *, cancelled=None, progress=None):
    _safe_url(url, github=url.startswith("https://github.com/"))
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        raise ValueError("refusing to overwrite an existing download target")
    digest = hashlib.sha256()
    count = 0
    opener = urllib.request.build_opener(_Redirects())
    request = urllib.request.Request(url, headers={
        "Accept": "application/octet-stream", "User-Agent": "Evo-Basalt-Installer/1.0",
    })
    try:
        with opener.open(request, timeout=60) as response, target.open("xb") as output:
            _safe_url(response.geturl())
            declared = response.headers.get("Content-Length")
            if declared and int(declared) != expected_size:
                raise ValueError("download Content-Length differs from the pinned size")
            while True:
                if cancelled and cancelled():
                    raise ValueError("download cancelled")
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                count += len(chunk)
                if count > expected_size:
                    raise ValueError("download exceeded its pinned size")
                digest.update(chunk)
                output.write(chunk)
                if progress:
                    progress(count)
            output.flush()
            os.fsync(output.fileno())
    except Exception:
        target.unlink(missing_ok=True)
        raise
    if count != expected_size or digest.hexdigest() != expected_sha:
        target.unlink(missing_ok=True)
        raise ValueError("download size or SHA-256 does not match the approved package")
    return {"size_bytes": count, "sha256": digest.hexdigest()}


def _safe_extract(archive_path, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    seen = set()
    total = 0
    with tarfile.open(archive_path, "r:gz") as archive:
        for index, member in enumerate(archive):
            if index >= 100_000:
                raise ValueError("Basalt archive contains too many entries")
            name = member.name.rstrip("/")
            if not name:
                continue
            if name.startswith("/") or "\\" in name or "\x00" in name:
                raise ValueError("Basalt archive contains an invalid path")
            parts = PurePosixPath(name).parts
            if any(part in ("", ".", "..") for part in parts):
                raise ValueError("Basalt archive contains a traversing path")
            normalized = PurePosixPath(*parts).as_posix()
            if normalized in seen:
                raise ValueError("Basalt archive contains duplicate paths")
            seen.add(normalized)
            if not (member.isdir() or member.isfile()):
                raise ValueError("Basalt archive contains a link or special file")
            if member.isfile():
                total += member.size
                if member.size < 0 or total > 8 * 1024 ** 3:
                    raise ValueError("Basalt archive expanded beyond its safety limit")
            target = destination.joinpath(*parts)
            if destination not in target.resolve().parents and target.resolve() != destination:
                raise ValueError("Basalt archive path escaped staging")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise ValueError("Basalt archive member could not be read")
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with source, os.fdopen(fd, "wb") as output:
                remaining = member.size
                while remaining:
                    chunk = source.read(min(_CHUNK, remaining))
                    if not chunk:
                        raise ValueError("Basalt archive member was truncated")
                    output.write(chunk)
                    remaining -= len(chunk)
            os.chmod(target, (member.mode & 0o755) or 0o644)
    # The pinned upstream release may place the payload directly at the
    # archive root or beneath one common top-level wrapper directory. Accept
    # only those two layouts; do not recursively select arbitrary nested files.
    layouts = []
    for wrapper in (destination, *(
        child for child in destination.iterdir() if child.is_dir() and not child.is_symlink()
    )):
        binary = wrapper / "bin" / "basalt"
        profile = wrapper / "data" / "profiles" / "qwen4exp-40x256.prof"
        requirements = wrapper / "requirements.txt"
        if binary.is_file() and profile.is_file() and requirements.is_file():
            layouts.append((wrapper, binary, profile, requirements))
    if len(layouts) != 1:
        raise ValueError(
            "Pinned Basalt archive must contain exactly one complete payload at its root "
            "or beneath one top-level directory"
        )
    wrapper, binary, profile, requirements = layouts[0]
    os.chmod(binary, binary.stat().st_mode | 0o111)
    return {"binary": str(binary), "expert_profile": str(profile), "requirements": str(requirements),
            "expanded_bytes": total, "file_count": len(seen)}


def _install_worker(connection, lock, job_id, manifest, cancel_event):
    stage = None
    try:
        root = Path(manifest["destination_root"])
        root.mkdir(parents=True, exist_ok=True)
        if root.is_symlink():
            raise ValueError("Basalt backend root cannot be a symbolic link")
        final = root / manifest["version"]
        if final.exists() or final.is_symlink():
            raise ValueError("Basalt version is already installed; refusing overwrite")
        stage = root / (".stage-" + uuid4().hex)
        stage.mkdir(mode=0o700)
        archive = stage / "basalt.tar.gz"
        def progress(value):
            with lock:
                connection.execute(
                    "UPDATE basalt_install_jobs SET progress_bytes=?,stage='downloading',updated_at=? WHERE id=?",
                    (value, _now(), job_id),
                )
                connection.commit()
        downloaded = _download(
            manifest["url"], archive, manifest["size_bytes"], manifest["sha256"],
            cancelled=cancel_event.is_set, progress=progress,
        )
        payload = stage / "payload"
        extracted = _safe_extract(archive, payload)
        venv = payload / ".venv"
        py = shutil.which("python3")
        if not py:
            raise ValueError("python3 is required to create Basalt's isolated server environment")
        with lock:
            connection.execute("UPDATE basalt_install_jobs SET stage='creating_venv',updated_at=? WHERE id=?",
                               (_now(), job_id))
            connection.commit()
        subprocess.run([py, "-m", "venv", str(venv)], check=True, timeout=180)
        pip = venv / "bin" / "pip"
        subprocess.run([str(pip), "install", "--disable-pip-version-check", "--no-input",
                        "-r", extracted["requirements"]],
                       check=True, timeout=1800, capture_output=True, text=True)
        if cancel_event.is_set():
            raise ValueError("Basalt installation cancelled before promotion")
        marker = {
            "schema_version": 1, "backend": "basalt", "version": manifest["version"],
            "archive_sha256": downloaded["sha256"], "archive_size_bytes": downloaded["size_bytes"],
            "binary": extracted["binary"].replace(str(payload), str(final)),
            "expert_profile": extracted["expert_profile"].replace(str(payload), str(final)),
            "installed_at": _now(), "binary_executed": False, "runtime_activated": False,
        }
        (payload / ".evo-basalt-install.json").write_text(_canonical(marker), encoding="utf-8")
        os.replace(payload, final)
        result = {**marker, "destination": str(final), "venv_python": str(final / ".venv" / "bin" / "python"),
                  "status": "installed_unactivated"}
        with lock:
            connection.execute(
                "UPDATE basalt_install_jobs SET status='completed',stage='completed',result_json=?,updated_at=? WHERE id=?",
                (_canonical(result), _now(), job_id),
            )
            connection.commit()
    except Exception as exc:
        with lock:
            connection.execute(
                "UPDATE basalt_install_jobs SET status=?,stage='failed',error=?,updated_at=? WHERE id=?",
                ("cancelled" if cancel_event.is_set() else "failed", str(exc)[:1000], _now(), job_id),
            )
            connection.commit()
    finally:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)
        with _CANCEL_LOCK:
            _CANCEL.pop(job_id, None)


def _hf_model_manifest():
    # Resolve the short, known-good published-pack revision to its full immutable SHA.
    url = f"https://huggingface.co/api/models/{_REPO}/revision/{_MODEL_REVISION}?blobs=true"
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Evo-Basalt/1.0"})
    opener = urllib.request.build_opener(_Redirects())
    with opener.open(request, timeout=20) as response:
        _safe_url(response.geturl())
        payload = json.loads(response.read(2 * 1024 * 1024).decode("utf-8"))
    revision = payload.get("sha")
    if not isinstance(revision, str) or len(revision) != 40:
        raise ValueError("Hugging Face did not resolve the model revision to a full commit SHA")
    siblings = payload.get("siblings")
    matches = [item for item in siblings or [] if item.get("rfilename") == _MODEL_FILE]
    if len(matches) != 1:
        raise ValueError("Pinned Hugging Face revision does not contain exactly one Qwen4 Basalt pack")
    item = matches[0]
    size = item.get("size")
    lfs = item.get("lfs") or {}
    oid = lfs.get("oid")
    digest = oid.split(":", 1)[-1].lower() if isinstance(oid, str) else None
    # Hugging Face may omit lfs.oid for Xet-backed files. blobId is a Git
    # object ID, not the downloaded file's SHA-256, so never use it as a
    # content digest. The immutable revision, exact path and size bind the
    # preview; the pinned SHA-256 is then enforced against every downloaded
    # byte by the acquisition worker before the artifact is promoted.
    if size != _MODEL_SIZE or (digest is not None and digest != _MODEL_SHA256):
        raise ValueError("Pinned Hugging Face pack metadata differs from the reviewed 34.4 GB artifact")
    artifact = {
        "path": _MODEL_FILE, "size_bytes": _MODEL_SIZE, "sha256": _MODEL_SHA256,
        "url": f"https://huggingface.co/{_REPO}/resolve/{revision}/{_MODEL_FILE}?download=true",
        "source": ("huggingface_revision_lfs_sha256" if digest is not None
                   else "pinned_sha256_verified_after_download"),
    }
    manifest = {
        "schema_version": 1, "repository": _REPO, "revision": revision,
        # Do not include preview-generation time in the approval identity.
        # Approval re-fetches this manifest; only immutable model identity and
        # acquisition parameters may contribute to its digest.
        "quantization": "NVFP4-Basalt", "artifact_count": 1,
        "total_size_bytes": _MODEL_SIZE, "disk_reserve_bytes": 2 * 1024 ** 3,
        "completeness": "single_artifact_verified", "artifacts": [artifact],
        "authorization_required": True, "activation_performed": False,
    }
    manifest["manifest_sha256"] = manifest_digest(manifest)
    validate_manifest(manifest)
    return manifest


def _host_preflight():
    evidence = {"platform": platform.system(), "machine": platform.machine(),
                "python": platform.python_version(), "gpu": None, "driver": None,
                "vram_total_mib": None, "vram_used_mib": None, "vram_free_mib": None,
                "ram_available_mib": None, "glibc": None, "avx2": False,
                "libstdcxx_3_4_32": False, "cuda_runtime": None}
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        return {"eligible": False, "evidence": evidence, "reasons": ["Basalt Qwen4 requires Linux x86-64"]}
    libc_name, libc_version = platform.libc_ver()
    evidence["glibc"] = libc_version if libc_name == "glibc" else None
    try:
        with open("/proc/cpuinfo", "r", encoding="ascii", errors="ignore") as stream:
            evidence["avx2"] = any(" avx2 " in (" " + line.split(":", 1)[1].strip() + " ")
                                   for line in stream if line.lower().startswith("flags"))
    except OSError:
        pass
    gxx = shutil.which("g++")
    strings = shutil.which("strings")
    if gxx and strings:
        try:
            lib = subprocess.run([gxx, "-print-file-name=libstdc++.so.6"],
                                 capture_output=True, text=True, timeout=3, check=True).stdout.strip()
            if lib and Path(lib).is_file():
                symbols = subprocess.run([strings, lib], capture_output=True, text=True,
                                         timeout=5, check=True).stdout
                evidence["libstdcxx_3_4_32"] = "GLIBCXX_3.4.32" in symbols
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        with open("/proc/meminfo", "r", encoding="ascii") as stream:
            values = {line.split(":", 1)[0]: int(line.split()[1]) for line in stream if ":" in line}
        evidence["ram_available_mib"] = values.get("MemAvailable", 0) // 1024
    except (OSError, ValueError):
        pass
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            result = subprocess.run(
                [smi, "--query-gpu=name,driver_version,memory.total,memory.used,compute_cap",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=4, check=True,
            )
            row = result.stdout.splitlines()[0].split(",")
            if len(row) >= 5:
                evidence.update({"gpu": row[0].strip(), "driver": row[1].strip(),
                                 "vram_total_mib": int(row[2].strip()),
                                 "vram_used_mib": int(row[3].strip()),
                                 "compute_capability": row[4].strip()})
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            pass
    reasons = []
    if not isinstance(evidence.get("glibc"), str):
        reasons.append("glibc could not be identified")
    else:
        try:
            if tuple(int(part) for part in evidence["glibc"].split(".")[:2]) < (2, 38):
                reasons.append("glibc 2.38 or newer is required by the pinned Basalt archive")
        except ValueError:
            reasons.append("glibc version could not be parsed")
    if not evidence["avx2"]:
        reasons.append("CPU AVX2 support could not be confirmed")
    if not evidence["libstdcxx_3_4_32"]:
        reasons.append("libstdc++ GLIBCXX_3.4.32 is required by the pinned Basalt archive")
    try:
        if tuple(int(part) for part in evidence["python"].split(".")[:2]) < (3, 12):
            reasons.append("Python 3.12 or newer is required for Basalt's server")
    except ValueError:
        reasons.append("Python version could not be parsed")
    if evidence.get("compute_capability") != "12.0":
        reasons.append("NVIDIA compute capability 12.0 (sm_120) could not be confirmed")
    if not isinstance(evidence.get("vram_total_mib"), int) or evidence["vram_total_mib"] < 15000:
        reasons.append("A 16 GB-class Blackwell GPU could not be confirmed")
    else:
        evidence["vram_free_mib"] = evidence["vram_total_mib"] - evidence["vram_used_mib"]
        if evidence["vram_free_mib"] < 13_000:
            reasons.append("Less than 13,000 MiB of free VRAM remains for the conservative Qwen4 launch")
    if not isinstance(evidence.get("ram_available_mib"), int) or evidence["ram_available_mib"] < 18_500:
        reasons.append("Available physical RAM is below the conservative 18.5 GiB first-launch floor")
    try:
        disk_free = shutil.disk_usage("/mnt/evo-ssd").free
        evidence["model_volume_free_bytes"] = disk_free
        if disk_free < _MODEL_SIZE + 4 * 1024 ** 3:
            reasons.append("The model volume lacks space for the pinned pack and safety reserve")
    except OSError:
        reasons.append("The dedicated /mnt/evo-ssd model volume is unavailable")
    cuda = Path("/opt/cuda/lib64/libcudart.so.13")
    if not cuda.exists():
        reasons.append("CUDA 13 runtime library was not found at the validated host path")
    evidence["cuda_runtime"] = str(cuda) if cuda.exists() else None
    return {"eligible": not reasons, "evidence": evidence, "reasons": reasons}


class BasaltApproval(BaseModel):
    approved: bool = False
    manifest_sha256: str = Field(min_length=64, max_length=64)


class BasaltModelApproval(BaseModel):
    approved: bool = False
    manifest_sha256: str = Field(min_length=64, max_length=64)


class BasaltLaunchApproval(BaseModel):
    approved: bool = False
    fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


def build_basalt_deployment_router(acquisition_connection, acquisition_lock, connection, lock,
                                   executor: Executor, runtime_service):
    router = APIRouter()
    with lock:
        connection.execute("""CREATE TABLE IF NOT EXISTS basalt_install_jobs (
            id TEXT PRIMARY KEY, manifest_json TEXT NOT NULL, manifest_sha256 TEXT NOT NULL,
            status TEXT NOT NULL, stage TEXT NOT NULL, progress_bytes INTEGER NOT NULL DEFAULT 0,
            result_json TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        connection.execute("""CREATE TABLE IF NOT EXISTS basalt_deployment_proposals (
            id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, payload_json TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
            runtime_id TEXT, smoke_test_json TEXT, error TEXT NOT NULL DEFAULT '')""")
        connection.execute("""CREATE TABLE IF NOT EXISTS basalt_active_runtime (
            singleton_id INTEGER PRIMARY KEY CHECK(singleton_id=1), runtime_id TEXT NOT NULL,
            model_id TEXT NOT NULL, base_url TEXT NOT NULL, proposal_id TEXT NOT NULL,
            activated_at TEXT NOT NULL, evidence_json TEXT NOT NULL)""")
        connection.execute("""UPDATE basalt_install_jobs SET status='interrupted',stage='interrupted',
            error='Evo restarted during installation; inspect the versioned destination before retrying',
            updated_at=? WHERE status='installing'""", (_now(),))
        connection.commit()

    @router.get("/api/v1/hardware/basalt/preflight")
    def basalt_preflight():
        return {"backend": "basalt", "backend_version": _BACKEND_VERSION,
                "model": _REPO, "model_revision": _MODEL_REVISION,
                "host": _host_preflight(), "downloads_started": False}

    @router.post("/api/v1/hardware/backend-installations/basalt/preview")
    def basalt_install_preview():
        host = _host_preflight()
        if not host["eligible"]:
            raise HTTPException(status_code=409, detail={"message": "Basalt host requirements are not met", "host": host})
        manifest = {"schema_version": 1, "backend": "basalt", "version": _BACKEND_VERSION,
                    "url": _BACKEND_URL, "size_bytes": _BACKEND_SIZE, "sha256": _BACKEND_SHA256,
                    "destination_root": str(_BACKEND_ROOT), "host": host["evidence"]}
        digest = hashlib.sha256(_canonical(manifest).encode()).hexdigest()
        job_id = uuid4().hex
        now = _now()
        with lock:
            connection.execute("""INSERT INTO basalt_install_jobs
                (id,manifest_json,manifest_sha256,status,stage,created_at,updated_at)
                VALUES(?,?,?,'previewed','previewed',?,?)""",
                (job_id, _canonical(manifest), digest, now, now))
            connection.commit()
        return {"id": job_id, "status": "previewed", "manifest": manifest,
                "manifest_sha256": digest, "installation_authorized": False,
                "execution_authorized": False, "runtime_activation_authorized": False}

    @router.post("/api/v1/hardware/backend-installations/basalt/{job_id}/approve", status_code=202)
    def basalt_install_approve(job_id: str, request: BasaltApproval):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required")
        with lock:
            row = connection.execute("SELECT * FROM basalt_install_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Basalt install preview not found")
        if row["status"] != "previewed" or row["manifest_sha256"] != request.manifest_sha256:
            raise HTTPException(status_code=409, detail="Basalt install preview is stale or approval digest differs")
        manifest = json.loads(row["manifest_json"])
        if not _host_preflight()["eligible"]:
            raise HTTPException(status_code=409, detail="Host compatibility changed; prepare a new preview")
        with lock:
            changed = connection.execute(
                "UPDATE basalt_install_jobs SET status='installing',stage='queued',updated_at=? WHERE id=? AND status='previewed' AND manifest_sha256=?",
                (_now(), job_id, request.manifest_sha256)).rowcount
            connection.commit()
        if changed != 1:
            raise HTTPException(status_code=409, detail="Basalt install job was already claimed")
        event = threading.Event()
        with _CANCEL_LOCK:
            _CANCEL[job_id] = event
        try:
            executor.submit(_install_worker, connection, lock, job_id, manifest, event)
        except Exception as exc:
            with lock:
                connection.execute("UPDATE basalt_install_jobs SET status='failed',stage='failed',error=?,updated_at=? WHERE id=?",
                                   ("Unable to queue Basalt installer", _now(), job_id))
                connection.commit()
            raise HTTPException(status_code=503, detail="Unable to queue Basalt installer") from exc
        return {"id": job_id, "status": "installing", "stage": "queued"}

    @router.get("/api/v1/hardware/basalt/installations")
    def basalt_installations():
        """List completed Basalt installs so the dedicated UI can recover durable state."""
        with lock:
            rows = connection.execute(
                """SELECT * FROM basalt_install_jobs
                   WHERE status='completed' ORDER BY updated_at DESC LIMIT 100"""
            ).fetchall()
        return {"items": [
            {
                "id": row["id"], "status": row["status"], "stage": row["stage"],
                "manifest": json.loads(row["manifest_json"]),
                "manifest_sha256": row["manifest_sha256"],
                "progress_bytes": row["progress_bytes"],
                "result": json.loads(row["result_json"]) if row["result_json"] else None,
                "error": row["error"], "updated_at": row["updated_at"],
            }
            for row in rows
        ]}

    @router.get("/api/v1/hardware/basalt/model-acquisitions")
    def basalt_model_installations():
        """List durable acquisition jobs for the exact pinned Qwen4 Basalt pack."""
        with acquisition_lock:
            rows = acquisition_connection.execute(
                """SELECT * FROM model_acquisition_jobs
                   ORDER BY updated_at DESC LIMIT 100"""
            ).fetchall()
        items = []
        for row in rows:
            manifest = json.loads(row["manifest_json"])
            artifacts = manifest.get("artifacts", [])
            if manifest.get("repository") != _REPO or not any(
                isinstance(item, dict)
                and item.get("path") == _MODEL_FILE
                and item.get("sha256") == _MODEL_SHA256
                and item.get("size_bytes") == _MODEL_SIZE
                for item in artifacts
            ):
                continue
            items.append({
                "id": row["id"], "status": row["status"],
                "manifest": manifest, "manifest_sha256": row["manifest_sha256"],
                "destination": row["destination"],
                "progress_bytes": row["progress_bytes"],
                "total_bytes": row["total_bytes"],
                "result": json.loads(row["result_json"]) if row["result_json"] else None,
                "error": row["error"], "updated_at": row["updated_at"],
            })
        return {"items": items}

    @router.get("/api/v1/hardware/backend-installations/basalt/{job_id}")
    def basalt_install_status(job_id: str):
        with lock:
            row = connection.execute("SELECT * FROM basalt_install_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Basalt install job not found")
        return {"id": row["id"], "status": row["status"], "stage": row["stage"],
                "manifest": json.loads(row["manifest_json"]),
                "manifest_sha256": row["manifest_sha256"],
                "progress_bytes": row["progress_bytes"],
                "result": json.loads(row["result_json"]) if row["result_json"] else None,
                "error": row["error"]}

    @router.post("/api/v1/hardware/model-acquisitions/basalt/preview")
    def basalt_model_preview():
        try:
            manifest = _hf_model_manifest()
            preview = create_acquisition_preview(
                acquisition_connection, acquisition_lock, manifest, str(_MODEL_ROOT))
        except Exception as exc:
            raise HTTPException(status_code=409, detail="Unable to verify the pinned Qwen4 Basalt model package: " + str(exc)[:400]) from exc
        return {**preview, "model_format": "basalt", "quantization": "NVFP4",
                "model_size_bytes": _MODEL_SIZE, "model_sha256": _MODEL_SHA256,
                "destination_root": str(_MODEL_ROOT), "download_authorized": False}

    @router.post("/api/v1/hardware/model-acquisitions/basalt/{job_id}/approve", status_code=202)
    def basalt_model_approve(job_id: str, request: BasaltModelApproval):
        try:
            job = get_acquisition_job(acquisition_connection, acquisition_lock, job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if job["status"] not in {"previewed", "failed", "interrupted", "cancelled"}:
            raise HTTPException(status_code=409, detail="Qwen4 acquisition is not awaiting approval")
        try:
            fresh = _hf_model_manifest()
            if fresh["manifest_sha256"] != request.manifest_sha256:
                raise ValueError("Hugging Face metadata changed; create a fresh preview")
            manifest, destination = begin_acquisition(
                acquisition_connection, acquisition_lock, job_id, approved=request.approved,
                manifest_sha256=request.manifest_sha256, destination=str(_MODEL_ROOT))
            executor.submit(run_acquisition, acquisition_connection, acquisition_lock,
                            job_id, manifest, destination)
        except Exception as exc:
            raise HTTPException(status_code=409, detail=str(exc)[:500]) from exc
        return {"id": job_id, "status": "acquiring", "destination": destination}

    @router.get("/api/v1/hardware/model-acquisitions/basalt/{job_id}")
    def basalt_model_status(job_id: str):
        try:
            job = get_acquisition_job(acquisition_connection, acquisition_lock, job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {key: job.get(key) for key in (
            "id", "status", "progress_bytes", "total_bytes", "current_artifact",
            "error", "result", "manifest", "manifest_sha256", "destination",
        )}

    @router.post("/api/v1/hardware/basalt/deployment/preview")
    def basalt_deployment_preview(model_acquisition_job_id: str, backend_install_job_id: str):
        host = _host_preflight()
        if not host["eligible"]:
            raise HTTPException(status_code=409, detail={"message": "Host resource gate failed", "host": host})
        try:
            model_job = get_acquisition_job(acquisition_connection, acquisition_lock, model_acquisition_job_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if model_job["status"] != "completed" or not model_job.get("result"):
            raise HTTPException(status_code=409, detail="The pinned Qwen4 model package is not acquired and verified")
        with lock:
            backend_row = connection.execute("SELECT * FROM basalt_install_jobs WHERE id=?",
                                             (backend_install_job_id,)).fetchone()
        if backend_row is None or backend_row["status"] != "completed" or not backend_row["result_json"]:
            raise HTTPException(status_code=409, detail="The pinned Basalt backend is not installed")
        backend = json.loads(backend_row["result_json"])
        result = model_job["result"]
        model_path = Path(result["destination"]) / _MODEL_FILE
        binary = Path(backend["binary"])
        expert_profile = Path(backend["expert_profile"])
        if not model_path.is_file() or model_path.stat().st_size != _MODEL_SIZE or _sha256(model_path) != _MODEL_SHA256:
            raise HTTPException(status_code=409, detail="The local .basalt model file failed exact identity verification")
        if not binary.is_file() or not os.access(binary, os.X_OK) or not expert_profile.is_file():
            raise HTTPException(status_code=409, detail="Installed Basalt executable or Qwen4 expert profile is missing")
        with model_path.open("rb") as stream:
            header = stream.read(16)
        if header[:8] != b"BASALTMF" or int.from_bytes(header[8:12], "little") != 2:
            raise HTTPException(status_code=409, detail="Model file is not a supported Basalt format v2 pack")
        try:
            gpu = sample_nvidia_smi()
        except Exception:
            gpu = {}
        free_ram = host["evidence"].get("ram_available_mib")
        port_sock = __import__("socket").socket()
        port_sock.bind(("127.0.0.1", 0))
        port = port_sock.getsockname()[1]
        port_sock.close()
        argv = [str(binary), "serve", str(model_path), "--host", "127.0.0.1",
                "--port", str(port), "--max-context", "8192", "--max-running", "1",
                "--kv", "int8", "--ple-io", "direct", "--vision", "dynamic",
                "--expert-profile", str(expert_profile), "--ram-reserve-mib", "2048"]
        payload = {
            "model_path": str(model_path.resolve()), "model_sha256": _MODEL_SHA256,
            "model_revision": model_job["manifest"]["revision"],
            "model_manifest_sha256": model_job["manifest_sha256"],
            "backend_binary": str(binary.resolve()), "backend_sha256": _sha256(binary),
            "backend_version": _BACKEND_VERSION, "expert_profile": str(expert_profile.resolve()),
            "port": port, "argv": argv, "host": host["evidence"],
            "configuration": {"max_context": 8192, "max_running": 1, "kv": "int8",
                              "ple_io": "direct", "vision": "dynamic", "ram_reserve_mib": 2048},
            "resource_gate": {"available_ram_mib": free_ram, "minimum_ram_mib": 18_500,
                              "free_vram_mib": (gpu.get("gpu_memory_total_mib", 0) or 0)
                                               - (gpu.get("gpu_memory_used_mib", 0) or 0)},
        }
        fingerprint = hashlib.sha256(_canonical(payload).encode()).hexdigest()
        proposal_id = uuid4().hex
        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=5)
        with lock:
            connection.execute("""INSERT INTO basalt_deployment_proposals
                (id,fingerprint,payload_json,status,created_at,expires_at)
                VALUES(?,?,?,'previewed',?,?)""",
                (proposal_id, fingerprint, _canonical(payload), now.isoformat(), expires.isoformat()))
            connection.commit()
        return {"status": "candidate_ready", "proposal_id": proposal_id,
                "fingerprint": fingerprint, "expires_at": expires.isoformat(),
                "model": _REPO, "model_sha256": _MODEL_SHA256,
                "backend": "Basalt 0.7.0", "configuration": payload["configuration"],
                "host": host["evidence"], "resource_gate": payload["resource_gate"],
                "runtime_launch_authorized": False, "provider_activation_authorized": False}

    @router.post("/api/v1/hardware/basalt/deployment/{proposal_id}/launch")
    def basalt_deployment_launch(proposal_id: str, request: BasaltLaunchApproval):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit launch approval is required")
        with lock:
            row = connection.execute("SELECT * FROM basalt_deployment_proposals WHERE id=?",
                                     (proposal_id,)).fetchone()
        if row is None or row["status"] != "previewed":
            raise HTTPException(status_code=404, detail="Current Basalt deployment preview not found")
        if row["fingerprint"] != request.fingerprint or datetime.now(timezone.utc) >= datetime.fromisoformat(row["expires_at"]):
            raise HTTPException(status_code=409, detail="Deployment preview expired or fingerprint changed")
        with lock:
            changed = connection.execute(
                "UPDATE basalt_deployment_proposals SET status='launching' WHERE id=? AND status='previewed' AND fingerprint=?",
                (proposal_id, request.fingerprint)).rowcount
            connection.commit()
        if changed != 1:
            raise HTTPException(status_code=409, detail="Deployment proposal was already claimed")
        payload = json.loads(row["payload_json"])
        try:
            host = _host_preflight()
            if not host["eligible"] or host["evidence"].get("ram_available_mib", 0) < 18_500:
                raise ValueError("Host memory or compatibility gate changed after approval")
            if _sha256(payload["model_path"]) != payload["model_sha256"] or _sha256(payload["backend_binary"]) != payload["backend_sha256"]:
                raise ValueError("Model or backend identity changed after preview")
            runtime = runtime_service.create(
                name="Evo · Qwen4 35B A3B · Basalt",
                argv=payload["argv"], working_directory=str(Path(payload["backend_binary"]).parent.parent),
                authorized=True,
                resource_estimates={"estimated_vram_mib": 13_700, "estimated_ram_mib": 16_700,
                                    "estimated_cpu_cores": None},
                approval_evidence={"proposal_id": proposal_id, "fingerprint": row["fingerprint"],
                    "approved_at": _now(), "provenance": {"channel": "evo_desktop",
                    "method": "explicit_basalt_qwen4_deployment_approval",
                    "scope": "pinned_basalt_backend_and_qwen4_model"}},
            )
            pid = runtime.get("pid")
            live = {"pid": pid, "process_start_ticks": runtime.get("process_start_ticks"),
                    "process_group_id": runtime.get("process_group_id"),
                    "guardian_pid": runtime.get("guardian_pid"),
                    "guardian_start_ticks": runtime.get("guardian_start_ticks"),
                    "guardian_exe_device": runtime.get("guardian_exe_device"),
                    "guardian_exe_inode": runtime.get("guardian_exe_inode")}
            if not verify_runtime_process_identity(live) or not verify_guardian_identity(live):
                raise ValueError("Basalt managed process identity could not be verified")
            raw = Path("/proc") / str(pid) / "cmdline"
            live_argv = raw.read_bytes().split(b"\x00")
            if os.fsencode(payload["model_path"]) not in live_argv:
                raise ValueError("Live Basalt process does not contain the approved model path")
            base_url = "http://127.0.0.1:" + str(payload["port"])
            deadline = time.monotonic() + 240
            models = None
            while time.monotonic() < deadline:
                if not verify_runtime_process_identity(live) or not verify_guardian_identity(live):
                    raise ValueError("Basalt process exited during startup")
                try:
                    req = urllib.request.Request(base_url + "/v1/models", headers={"Accept": "application/json"})
                    with urllib.request.urlopen(req, timeout=2) as response:
                        models = json.loads(response.read(65537).decode("utf-8"))
                    break
                except (OSError, urllib.error.URLError, TimeoutError, ValueError):
                    time.sleep(1)
            if not isinstance(models, dict) or not isinstance(models.get("data"), list) or not models["data"]:
                raise ValueError("Basalt did not expose a model through its OpenAI-compatible API")
            model_id = models["data"][0].get("id") or _REPO
            provider = OpenAICompatibleProvider(base_url, "no-key", model_id, timeout=120)
            smoke = provider.chat([{"role": "user", "content": "Reply with exactly EVO_READY."}],
                                  max_tokens=16, temperature=0.0, timeout_seconds=120)
            text = str(smoke.get("content") or "").strip()
            if "EVO_READY" not in text:
                raise ValueError("Basalt did not pass the bounded inference smoke test")
            # A >3K-token prompt catches the known old-form Qwen4 tail regression.
            rows_text = "\n".join(f"Record {i}: marker {i:04d} value {i * 17}." for i in range(600))
            tail_prompt = rows_text + "\nThe final record is TAIL-MARK-777. Reply with exactly TAIL-MARK-777."
            tail = provider.chat([{"role": "user", "content": tail_prompt}],
                                 max_tokens=32, temperature=0.0, timeout_seconds=180)
            tail_text = str(tail.get("content") or "").strip()
            if "TAIL-MARK-777" not in tail_text:
                raise ValueError("Basalt Qwen4 failed the long-prompt tail-integrity test")
            if not verify_runtime_process_identity(live) or not verify_guardian_identity(live):
                raise ValueError("Basalt process identity changed after inference verification")
            try:
                gpu_sample = sample_nvidia_smi()
                gpu_evidence = attribute_gpu_processes_to_group(
                    gpu_sample.get("gpu_processes", []), runtime.get("process_group_id"),
                    probe_available=gpu_sample.get("gpu_processes_available") is True)
            except Exception as exc:
                gpu_evidence = {"status": "unavailable", "error": str(exc)[:200]}
            if not verify_runtime_process_identity(live) or not verify_guardian_identity(live):
                raise ValueError("Basalt process identity changed before final activation")
            if (gpu_evidence.get("status") != "attributed"
                    or not isinstance(gpu_evidence.get("memory_used_mib"), (int, float))
                    or gpu_evidence["memory_used_mib"] <= 0):
                raise ValueError("Inference succeeded but GPU memory use could not be attributed to the managed Basalt process")
            evidence = {"status": "passed", "model_sha256": payload["model_sha256"],
                        "backend_sha256": payload["backend_sha256"], "model_id": model_id,
                        "smoke_test": {"status": "passed", "response_sha256": hashlib.sha256(text.encode()).hexdigest()},
                        "tail_test": {"status": "passed", "response_sha256": hashlib.sha256(tail_text.encode()).hexdigest(),
                                      "prompt_characters": len(tail_prompt)},
                        "gpu": gpu_evidence, "verified_at": _now()}
            with lock:
                connection.execute("""CREATE TABLE IF NOT EXISTS active_model_runtime (
                    singleton_id INTEGER PRIMARY KEY CHECK(singleton_id=1), runtime_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL DEFAULT '', model_id TEXT NOT NULL, base_url TEXT NOT NULL,
                    activated_at TEXT NOT NULL, smoke_test_json TEXT NOT NULL DEFAULT '{}',
                    approval_proposal_id TEXT NOT NULL DEFAULT '')""")
                columns = {item[1] for item in connection.execute("PRAGMA table_info(active_model_runtime)")}
                if "smoke_test_json" not in columns:
                    connection.execute("ALTER TABLE active_model_runtime ADD COLUMN smoke_test_json TEXT NOT NULL DEFAULT '{}'")
                if "approval_proposal_id" not in columns:
                    connection.execute("ALTER TABLE active_model_runtime ADD COLUMN approval_proposal_id TEXT NOT NULL DEFAULT ''")
                connection.execute("""INSERT INTO active_model_runtime
                    (singleton_id,runtime_id,profile_id,model_id,base_url,activated_at,smoke_test_json,approval_proposal_id)
                    VALUES(1,?,'',?,?,?,?,?) ON CONFLICT(singleton_id) DO UPDATE SET
                    runtime_id=excluded.runtime_id,model_id=excluded.model_id,base_url=excluded.base_url,
                    activated_at=excluded.activated_at,smoke_test_json=excluded.smoke_test_json,
                    approval_proposal_id=excluded.approval_proposal_id""",
                    (runtime["id"], model_id, base_url, _now(), _canonical(evidence), proposal_id))
                connection.execute("UPDATE basalt_deployment_proposals SET status='running',runtime_id=?,smoke_test_json=?,error='' WHERE id=?",
                                   (runtime["id"], _canonical(evidence), proposal_id))
                connection.commit()
            return {"status": "running", "runtime": runtime, "model_id": model_id,
                    "base_url": base_url, "active_in_chat": True, "evidence": evidence}
        except Exception as exc:
            runtime_id = locals().get("runtime", {}).get("id")
            stopped = False
            if runtime_id:
                try:
                    stopped = bool(runtime_service.stop(runtime_id))
                except Exception:
                    stopped = False
            with lock:
                connection.execute("UPDATE basalt_deployment_proposals SET status='failed',runtime_id=?,error=? WHERE id=?",
                                   (runtime_id, str(exc)[:1000], proposal_id))
                connection.commit()
            raise HTTPException(status_code=409, detail={
                "message": "Basalt deployment did not pass verification; it was not activated.",
                "reason": str(exc)[:500], "runtime_stopped": stopped,
            }) from exc

    return router
