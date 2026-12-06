"""Approval-gated, side-by-side llama.cpp backend release installation.

Only curated GitHub release assets are considered. Installation is versioned,
never overwrites an existing backend, rejects unsafe archive entries, and does
not execute the installed binary or alter runtime profiles.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
import platform
import re
import subprocess
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import tarfile
import threading
import urllib.parse
import urllib.request
import zipfile
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from evo_experiments.model_discovery import (
    BACKEND_REPOSITORIES, build_backend_release_catalog,
)

MAX_ARCHIVE_BYTES = 12 * 1024 ** 3
MAX_EXTRACTED_BYTES = 20 * 1024 ** 3
MAX_ARCHIVE_MEMBERS = 100_000
ALLOWED_DOWNLOAD_HOSTS = {
    "github.com", "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
SUPPORTED_SUFFIXES = (".tar.gz", ".tar.xz", ".tgz", ".zip")
_BACKEND_CANCEL_EVENTS = {}
_BACKEND_CANCEL_LOCK = threading.RLock()


class BackendInstallCancelled(Exception):
    pass


class _BackendRedirectPolicy(urllib.request.HTTPRedirectHandler):
    """Validate every redirect hop, not only the final response URL."""
    def redirect_request(self, request, response, code, message, headers, new_url):
        _validate_trusted_url(
            new_url, ALLOWED_DOWNLOAD_HOSTS, allow_query=True,
        )
        return super().redirect_request(
            request, response, code, message, headers, new_url,
        )


def _now():
    return datetime.now(timezone.utc).isoformat()


def _safe_component(value):
    if not isinstance(value, str) or not value or len(value) > 160:
        raise ValueError("Release identifier is invalid")
    if value in (".", "..") or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._+-" for c in value):
        raise ValueError("Release identifier contains unsupported characters")
    return value


def _managed_root():
    return Path.home() / ".local" / "share" / "evo" / "backends"


def _assert_no_symlink_ancestors(path):
    absolute = Path(path).expanduser()
    for candidate in (absolute, *absolute.parents):
        if candidate.is_symlink():
            raise ValueError("Backend installation path traverses a symbolic link")
    return absolute


def _safe_member(name):
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        raise ValueError("Archive contains an invalid path")
    item = PurePosixPath(name)
    if item.is_absolute() or any(part in ("", ".", "..") for part in item.parts):
        raise ValueError("Archive contains an absolute or traversing path")
    return item


def _write_member(source, target, size, mode, total, *, cancelled=None):
    if size < 0 or size > MAX_EXTRACTED_BYTES or total[0] + size > MAX_EXTRACTED_BYTES:
        raise ValueError("Backend archive exceeds the extracted-size limit")
    target.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(target, flags, 0o600)
    written = 0
    try:
        with os.fdopen(fd, "wb") as output:
            while written < size:
                if cancelled and cancelled():
                    raise BackendInstallCancelled("Backend installation cancelled during extraction")
                chunk = source.read(min(1024 * 1024, size - written))
                if not chunk:
                    raise ValueError("Backend archive member was truncated")
                output.write(chunk)
                written += len(chunk)
    except Exception:
        try:
            target.unlink()
        except OSError:
            pass
        raise
    os.chmod(target, (mode & 0o755) or 0o644)
    total[0] += written


def _extract_archive(archive, destination, *, cancelled=None):
    root = Path(destination).resolve()
    root.mkdir(parents=True, exist_ok=False)
    total = [0]
    count = 0

    def target_for(name):
        relative = _safe_member(name)
        target = root.joinpath(*relative.parts)
        if root not in target.resolve().parents and target.resolve() != root:
            raise ValueError("Archive member escaped the staging directory")
        return target

    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as bundle:
            infos = bundle.infolist()
            if len(infos) > MAX_ARCHIVE_MEMBERS:
                raise ValueError("Backend archive contains too many entries")
            for info in infos:
                count += 1
                if cancelled and cancelled():
                    raise BackendInstallCancelled("Backend installation cancelled during extraction")
                target = target_for(info.filename.rstrip("/")) if info.filename.rstrip("/") else None
                mode = (info.external_attr >> 16) & 0xFFFF
                kind = stat.S_IFMT(mode)
                if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValueError("Backend ZIP contains a link or special file")
                if info.is_dir():
                    if target is not None:
                        target.mkdir(parents=True, exist_ok=True)
                    continue
                if target is None:
                    raise ValueError("Backend ZIP contains an empty file path")
                with bundle.open(info, "r") as source:
                    _write_member(source, target, info.file_size, mode, total, cancelled=cancelled)
    else:
        with tarfile.open(archive, mode="r:*") as bundle:
            members = bundle.getmembers()
            if len(members) > MAX_ARCHIVE_MEMBERS:
                raise ValueError("Backend archive contains too many entries")
            for member in members:
                count += 1
                if cancelled and cancelled():
                    raise BackendInstallCancelled("Backend installation cancelled during extraction")
                target = target_for(member.name.rstrip("/")) if member.name.rstrip("/") else None
                if member.isdir():
                    if target is not None:
                        target.mkdir(parents=True, exist_ok=True)
                    continue
                if not member.isfile() or member.issym() or member.islnk():
                    raise ValueError("Backend TAR contains a link or special file")
                if target is None:
                    raise ValueError("Backend TAR contains an empty file path")
                source = bundle.extractfile(member)
                if source is None:
                    raise ValueError("Backend TAR member could not be read")
                with source:
                    _write_member(source, target, member.size, member.mode, total, cancelled=cancelled)

    binaries = [p for p in root.rglob("llama-server") if p.is_file() and not p.is_symlink()]
    valid = []
    for binary in binaries:
        try:
            with binary.open("rb") as stream:
                header = stream.read(20)
            if (len(header) >= 20 and header[:4] == b"\x7fELF"
                    and header[4] == 2 and header[5] == 1
                    and int.from_bytes(header[18:20], "little") == 62
                    and os.access(binary, os.X_OK)):
                valid.append(binary)
        except OSError:
            continue
    if len(valid) != 1:
        raise ValueError("Release archive must contain exactly one executable x86-64 Linux llama-server")
    return valid[0].relative_to(root).as_posix(), total[0], count


def _validate_trusted_url(url, hosts, *, path_prefix=None, exact_path=None, allow_query=False):
    try:
        parsed = urllib.parse.urlsplit(url)
        hostname = (parsed.hostname or "").lower()
        decoded_path = urllib.parse.unquote(parsed.path)
        port = parsed.port
    except (TypeError, ValueError):
        raise ValueError("Backend download URL is malformed")
    if (parsed.scheme != "https" or hostname not in hosts or parsed.username is not None
            or parsed.password is not None or port is not None or (parsed.query and not allow_query) or parsed.fragment
            or not decoded_path.startswith("/") or "\\" in decoded_path
            or any(part in (".", "..") for part in decoded_path.split("/"))):
        raise ValueError("Backend download URL is outside the approved HTTPS origin and path policy")
    if path_prefix is not None and not decoded_path.startswith(path_prefix):
        raise ValueError("Backend release asset URL does not match its approved repository path")
    if exact_path is not None and decoded_path != exact_path:
        raise ValueError("Backend release asset URL does not match the exact approved asset")
    return parsed


def _download(url, target, expected_size, *, progress=None, cancelled=None):
    request = urllib.request.Request(url, headers={"User-Agent": "Evo-Backend-Installer/1.0"})
    digest = hashlib.sha256()
    total = 0
    opener = urllib.request.build_opener(_BackendRedirectPolicy())
    with opener.open(request, timeout=60) as response:
        _validate_trusted_url(response.geturl(), ALLOWED_DOWNLOAD_HOSTS, allow_query=True)
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) != expected_size:
            raise ValueError("Backend release asset size changed since preview")
        with Path(target).open("xb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                if cancelled and cancelled():
                    raise BackendInstallCancelled("Backend installation cancelled during download")
                total += len(chunk)
                if total > MAX_ARCHIVE_BYTES or total > expected_size:
                    raise ValueError("Backend release asset exceeded its approved size")
                digest.update(chunk)
                output.write(chunk)
                if progress:
                    progress(total)
    if total != expected_size:
        raise ValueError("Backend release asset size did not match the approved preview")
    return digest.hexdigest()


def _file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _write_promotion_marker(payload, manifest_sha256, archive_sha256, binary_relative,
                            extracted_bytes, archive_members):
    root = Path(payload)
    entries = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Backend payload unexpectedly contains a symbolic link")
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            entries.append({"path": relative, "kind": "directory"})
        elif path.is_file():
            entries.append({
                "path": relative, "kind": "file", "size_bytes": path.stat().st_size,
                "sha256": _file_sha256(path), "executable": bool(os.access(path, os.X_OK)),
            })
        else:
            raise ValueError("Backend payload contains an unsupported filesystem object")
    marker = {
        "schema_version": 1, "manifest_sha256": manifest_sha256,
        "archive_sha256": archive_sha256, "binary_relative": binary_relative,
        "extracted_bytes": extracted_bytes, "archive_members": archive_members,
        "entries": entries,
    }
    encoded = json.dumps(marker, sort_keys=True, separators=(",", ":")).encode("utf-8")
    marker_path = root / ".evo-backend-install.json"
    with marker_path.open("xb") as stream:
        stream.write(encoded)
    return hashlib.sha256(encoded).hexdigest()


def _verify_promoted_installation(destination, manifest_sha256, marker_sha256):
    root = _assert_no_symlink_ancestors(destination)
    marker_path = root / ".evo-backend-install.json"
    if not marker_path.is_file() or marker_path.is_symlink():
        return None
    if _file_sha256(marker_path) != marker_sha256:
        return None
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return None
    if not isinstance(marker, dict):
        return None
    if marker.get("schema_version") != 1 or marker.get("manifest_sha256") != manifest_sha256:
        return None
    expected = marker.get("entries")
    if not isinstance(expected, list):
        return None
    actual = []
    for path in sorted(root.rglob("*")):
        if path == marker_path:
            continue
        if path.is_symlink():
            return None
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            actual.append({"path": relative, "kind": "directory"})
        elif path.is_file():
            try:
                actual.append({
                    "path": relative, "kind": "file", "size_bytes": path.stat().st_size,
                    "sha256": _file_sha256(path), "executable": bool(os.access(path, os.X_OK)),
                })
            except OSError:
                return None
        else:
            return None
    if actual != expected:
        return None
    binary_relative = marker.get("binary_relative")
    if not isinstance(binary_relative, str):
        return None
    try:
        relative = _safe_member(binary_relative)
    except ValueError:
        return None
    binary = root.joinpath(*relative.parts)
    if root not in binary.resolve().parents:
        return None
    try:
        with binary.open("rb") as stream:
            header = stream.read(20)
        if not (len(header) >= 20 and header[:4] == b"\x7fELF"
                and header[4] == 2 and header[5] == 1
                and int.from_bytes(header[18:20], "little") == 62
                and os.access(binary, os.X_OK)):
            return None
    except OSError:
        return None
    return {
        "archive_sha256": marker.get("archive_sha256"),
        "executable_path": str(binary),
        "extracted_bytes": marker.get("extracted_bytes"),
        "archive_members": marker.get("archive_members"),
    }


def _cleanup_backend_install_stage(manifest, staging_path):
    """Remove only a recorded Evo staging directory beneath its approved root."""
    if not isinstance(staging_path, str) or not staging_path:
        return False
    try:
        root = _assert_no_symlink_ancestors(manifest["destination_root"])
        stage = _assert_no_symlink_ancestors(staging_path)
        if stage.parent != root or not stage.name.startswith(".backend-install-"):
            return False
        if stage.is_symlink():
            return False
        if stage.exists():
            if not stage.is_dir():
                return False
            shutil.rmtree(stage)
        return True
    except (KeyError, TypeError, ValueError, OSError):
        return False


def initialize_backend_install_store(connection, lock):
    with lock:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS backend_install_jobs (
                id TEXT PRIMARY KEY, manifest_json TEXT NOT NULL,
                manifest_sha256 TEXT NOT NULL, status TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                result_json TEXT, error TEXT
            )"""
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(backend_install_jobs)")}
        for name, definition in (
            ("progress_bytes", "INTEGER NOT NULL DEFAULT 0"),
            ("total_bytes", "INTEGER NOT NULL DEFAULT 0"),
            ("current_stage", "TEXT NOT NULL DEFAULT 'previewed'"),
            ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"),
            ("promotion_marker_sha256", "TEXT"),
            ("staging_path", "TEXT"),
        ):
            if name not in columns:
                connection.execute("ALTER TABLE backend_install_jobs ADD COLUMN " + name + " " + definition)
        connection.execute(
            """UPDATE backend_install_jobs SET status='interrupted', updated_at=?,
               current_stage='interrupted',
               error=COALESCE(error,'Process stopped during backend installation')
               WHERE status='installing'""", (_now(),)
        )
        interrupted = connection.execute(
            """SELECT id,manifest_json,manifest_sha256,result_json,
                      promotion_marker_sha256,total_bytes,staging_path
               FROM backend_install_jobs WHERE status='interrupted'"""
        ).fetchall()
        for row in interrupted:
            marker_sha = row["promotion_marker_sha256"]
            manifest = None
            destination = None
            result = None
            verified = None
            try:
                manifest = json.loads(row["manifest_json"])
                destination = Path(manifest["destination"])
                if marker_sha and row["result_json"]:
                    result = json.loads(row["result_json"])
                    verified = _verify_promoted_installation(
                        destination, row["manifest_sha256"], marker_sha,
                    )
                    if not isinstance(result, dict):
                        verified = None
            except (KeyError, TypeError, ValueError, OSError):
                verified = None
                result = None
            if verified is not None and result is not None:
                result.update(verified)
                connection.execute(
                    """UPDATE backend_install_jobs SET status='completed',updated_at=?,
                       current_stage='completed',progress_bytes=total_bytes,
                       result_json=?,error=NULL,cancel_requested=0 WHERE id=?""",
                    (_now(),json.dumps(result,sort_keys=True),row["id"]),
                )
            elif destination is not None and destination.exists():
                connection.execute(
                    """UPDATE backend_install_jobs SET error=COALESCE(error,?)
                       WHERE id=?""",
                    ("Promoted backend failed crash-recovery integrity verification; inspect manually.",
                     row["id"]),
                )
            # A pre-promotion crash has no final destination; a verified
            # post-promotion crash has a durable installation. In either case
            # the temporary archive/extraction tree is no longer needed.
            if manifest is not None and destination is not None and (
                verified is not None or not destination.exists()
            ):
                if _cleanup_backend_install_stage(manifest, row["staging_path"]):
                    connection.execute(
                        "UPDATE backend_install_jobs SET staging_path=NULL WHERE id=?",
                        (row["id"],),
                    )

        # A crash can occur after the terminal SQLite update but before the
        # worker's finally block removes its temporary directory.
        terminal = connection.execute(
            """SELECT id,manifest_json,status,staging_path
               FROM backend_install_jobs
               WHERE staging_path IS NOT NULL AND status IN ('completed','cancelled','failed')"""
        ).fetchall()
        for row in terminal:
            try:
                manifest = json.loads(row["manifest_json"])
                destination = Path(manifest["destination"])
                safe_to_clean = row["status"] in {"completed", "cancelled"} or not destination.exists()
                if safe_to_clean and _cleanup_backend_install_stage(manifest, row["staging_path"]):
                    connection.execute(
                        "UPDATE backend_install_jobs SET staging_path=NULL WHERE id=?",
                        (row["id"],),
                    )
            except (KeyError, TypeError, ValueError, OSError):
                continue
        connection.commit()


class BackendInstallPreviewInput(BaseModel):
    repository: str = Field(min_length=1, max_length=160)
    tag: str = Field(min_length=1, max_length=160)
    asset_name: str = Field(min_length=1, max_length=300)

    class Config:
        extra = "forbid"


class BackendInstallApprovalInput(BaseModel):
    approved: bool
    manifest_sha256: str = Field(min_length=64, max_length=64)

    class Config:
        extra = "forbid"


def _recommended_backend_asset():
    """Choose an official archive for the detected Linux architecture and NVIDIA driver ceiling."""
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system != "linux":
        raise ValueError("Automatic backend selection currently supports Linux hosts only")
    if machine in ("x86_64", "amd64"):
        arch_suffix = "x64"
    elif machine in ("aarch64", "arm64"):
        arch_suffix = "arm64"
    else:
        raise ValueError("No curated llama.cpp release asset is available for this CPU architecture")

    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            result = subprocess.run(
                [nvidia_smi], capture_output=True, text=True, timeout=3, check=True,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("NVIDIA driver capability could not be read; refusing to guess a CUDA backend") from exc
        match = re.search(r"CUDA (?:UMD )?Version:\s*(\d+)\.(\d+)", result.stdout)
        if not match:
            raise ValueError("NVIDIA driver did not report its supported CUDA version; refusing to guess a backend")
        cuda_major, cuda_minor = int(match.group(1)), int(match.group(2))
        cuda_value = cuda_major + cuda_minor / 10
        if cuda_value >= 13.5:
            variant = f"ubuntu-cuda-13.5-{arch_suffix}"
            reason = "NVIDIA driver reports CUDA 13.5 compatibility"
        elif cuda_value >= 12.8:
            variant = f"ubuntu-cuda-12.8-{arch_suffix}"
            reason = f"NVIDIA driver reports CUDA {cuda_major}.{cuda_minor} compatibility"
        else:
            raise ValueError("The detected NVIDIA driver is older than Evo's curated CUDA backend builds")
    else:
        variant = "ubuntu-" + arch_suffix
        reason = "No NVIDIA GPU was detected; selecting the CPU backend"

    catalog = build_backend_release_catalog()
    candidates = []
    for source in catalog:
        if source.get("repository") != "ggml-org/llama.cpp" or source.get("status") != "available":
            continue
        for release_index, release in enumerate(source.get("releases", [])):
            if release.get("draft") is True:
                continue
            expected = f"llama-{release.get('tag')}-bin-{variant}.tar.gz"
            for asset in release.get("assets", []):
                digest = asset.get("digest")
                if asset.get("name") != expected or not isinstance(asset.get("download_url"), str):
                    continue
                if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
                    continue
                candidates.append({
                    "repository": source["repository"], "tag": release["tag"],
                    "asset_name": asset["name"], "reason": reason,
                    "build_channel": "pre-release" if release.get("prerelease") else "stable",
                    "size_bytes": asset.get("size_bytes"),
                    "_release_index": release_index,
                })
    if candidates:
        # Prefer the newest stable archive; use a pre-release only when no
        # stable release publishes a matching, publisher-checksummed build.
        candidates.sort(key=lambda item: (item["build_channel"] != "stable", item["_release_index"]))
        selected = candidates[0]
        selected.pop("_release_index", None)
        return selected
    raise ValueError("No official llama.cpp release has a matching, publisher-checksummed backend archive")


def _install_backend_job(connection, lock, job_id, manifest, manifest_sha256, cancel_event=None):
    stage_root = None
    destination = None
    marker_sha = None
    result = None
    event = cancel_event or threading.Event()
    with _BACKEND_CANCEL_LOCK:
        _BACKEND_CANCEL_EVENTS[job_id] = event

    def cancelled():
        return event.is_set()

    def update(**values):
        values["updated_at"] = _now()
        assignments = ",".join(key + "=?" for key in values)
        with lock:
            connection.execute(
                "UPDATE backend_install_jobs SET " + assignments + " WHERE id=? AND status='installing'",
                [*values.values(), job_id],
            )
            connection.commit()

    try:
        if cancelled():
            raise BackendInstallCancelled("Backend installation cancelled before starting")
        root = _assert_no_symlink_ancestors(manifest["destination_root"])
        destination = _assert_no_symlink_ancestors(manifest["destination"])
        root.mkdir(parents=True, exist_ok=True)
        root = _assert_no_symlink_ancestors(root)
        update(current_stage="checking_disk")
        usage = shutil.disk_usage(root)
        expanded_budget = min(MAX_EXTRACTED_BYTES, max(
            manifest["size_bytes"] * 3, manifest["size_bytes"] + 2 * 1024 ** 3
        ))
        required_space = manifest["size_bytes"] + expanded_budget + 1024 ** 3
        if usage.free < required_space:
            raise ValueError("Insufficient free disk space for the archive, extraction, and safety reserve")
        if destination.exists():
            raise ValueError("Versioned backend destination already exists; existing installations are never overwritten")
        stage_root = root / (".backend-install-" + uuid4().hex)
        update(
            current_stage="downloading", progress_bytes=0,
            total_bytes=manifest["size_bytes"], staging_path=str(stage_root),
        )
        stage_root.mkdir(mode=0o700)
        archive = stage_root / "backend-asset"
        last_reported = [0]

        def report_progress(value):
            if value - last_reported[0] >= 16 * 1024 * 1024 or value >= manifest["size_bytes"]:
                last_reported[0] = value
                update(current_stage="downloading", progress_bytes=value)

        expected_release_path = (
            "/" + manifest["repository"] + "/releases/download/"
            + manifest["tag"] + "/" + manifest["asset_name"]
        )
        _validate_trusted_url(
            manifest["download_url"], {"github.com"},
            exact_path=expected_release_path,
        )
        archive_digest = _download(
            manifest["download_url"], archive, manifest["size_bytes"],
            progress=report_progress, cancelled=cancelled,
        )
        if cancelled():
            raise BackendInstallCancelled("Backend installation cancelled before verification")
        publisher_digest = manifest.get("publisher_digest")
        if publisher_digest:
            expected = publisher_digest.removeprefix("sha256:").lower()
            if expected != archive_digest:
                raise ValueError("Downloaded backend archive does not match the publisher SHA-256 digest")
        payload = stage_root / "payload"
        update(current_stage="extracting", progress_bytes=manifest["size_bytes"])
        binary_relative, extracted_bytes, member_count = _extract_archive(
            archive, payload, cancelled=cancelled,
        )
        if cancelled():
            raise BackendInstallCancelled("Backend installation cancelled before promotion")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise ValueError("Versioned backend destination appeared during installation")
        marker_sha = _write_promotion_marker(
            payload, manifest_sha256, archive_digest, binary_relative,
            extracted_bytes, member_count,
        )
        result = {
            "status":"installed_and_integrity_checked","repository":manifest["repository"],
            "tag":manifest["tag"],"asset_name":manifest["asset_name"],
            "archive_sha256":archive_digest,"publisher_digest":publisher_digest,
            "integrity_mode":manifest["integrity_mode"],"destination":str(destination),
            "executable_path":str(destination / binary_relative),
            "extracted_bytes":extracted_bytes,"archive_members":member_count,
            "binary_executed":False,"runtime_activated":False,
            "runtime_profiles_modified":False,"existing_backends_modified":False,
            "promotion_marker_sha256":marker_sha,
        }
        with lock:
            connection.execute(
                """UPDATE backend_install_jobs SET updated_at=?,result_json=?,
                   promotion_marker_sha256=?,current_stage='promoting'
                   WHERE id=? AND status='installing'""",
                (_now(),json.dumps(result,sort_keys=True),marker_sha,job_id),
            )
            connection.commit()
        if cancelled():
            raise BackendInstallCancelled("Backend installation cancelled before atomic promotion")
        os.replace(payload, destination)
        update(
            status="completed", current_stage="completed",
            progress_bytes=manifest["size_bytes"], result_json=json.dumps(result,sort_keys=True),
            error=None, cancel_requested=0,
        )
    except BackendInstallCancelled as exc:
        update(status="cancelled", current_stage="cancelled", error=str(exc)[:1000])
    except Exception as exc:
        if destination is not None and marker_sha and result is not None:
            try:
                verified = _verify_promoted_installation(destination, manifest_sha256, marker_sha)
            except (OSError, ValueError):
                verified = None
            if verified is not None:
                result.update(verified)
                update(
                    status="completed", current_stage="completed",
                    progress_bytes=manifest["size_bytes"],
                    result_json=json.dumps(result,sort_keys=True),error=None,cancel_requested=0,
                )
            else:
                update(status="failed", current_stage="failed", error=str(exc)[:1000])
        else:
            update(status="failed", current_stage="failed", error=str(exc)[:1000])
    finally:
        stage_cleaned = stage_root is None
        if stage_root is not None:
            shutil.rmtree(stage_root, ignore_errors=True)
            stage_cleaned = not stage_root.exists()
        if stage_cleaned:
            try:
                with lock:
                    connection.execute(
                        "UPDATE backend_install_jobs SET staging_path=NULL WHERE id=?",
                        (job_id,),
                    )
                    connection.commit()
            except Exception:
                # Startup reconciliation owns any remaining recorded staging path.
                pass
        with _BACKEND_CANCEL_LOCK:
            if _BACKEND_CANCEL_EVENTS.get(job_id) is event:
                _BACKEND_CANCEL_EVENTS.pop(job_id, None)


def build_backend_install_router(connection, lock, executor=None):
    router = APIRouter()
    initialize_backend_install_store(connection, lock)

    @router.get("/api/v1/hardware/backend-releases")
    def backend_releases():
        return {"catalog": build_backend_release_catalog()}

    @router.post("/api/v1/hardware/backend-installations/recommended-preview")
    def backend_install_recommended_preview():
        try:
            recommendation = _recommended_backend_asset()
            preview = backend_install_preview(BackendInstallPreviewInput(
                repository=recommendation["repository"],
                tag=recommendation["tag"],
                asset_name=recommendation["asset_name"],
            ))
            preview["recommendation"] = recommendation
            return preview
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/v1/hardware/backend-installations/preview")
    def backend_install_preview(request: BackendInstallPreviewInput):
        if request.repository not in BACKEND_REPOSITORIES:
            raise HTTPException(status_code=422, detail="Backend repository is not allowlisted")
        try:
            tag = _safe_component(request.tag)
            catalog = build_backend_release_catalog(repositories=(request.repository,))
            releases = [r for c in catalog for r in c.get("releases", []) if r.get("tag") == tag]
            if len(releases) != 1:
                raise ValueError("Requested release tag is unavailable or ambiguous")
            assets = [a for a in releases[0].get("assets", []) if a.get("name") == request.asset_name]
            if len(assets) != 1:
                raise ValueError("Requested release asset is unavailable or ambiguous")
            asset = assets[0]
            url = asset.get("download_url")
            size = asset.get("size_bytes")
            release_prefix = "/" + request.repository + "/releases/download/"
            if not isinstance(url, str):
                raise ValueError("Release asset URL is not an approved upstream URL")
            expected_release_path = release_prefix + tag + "/" + request.asset_name
            _validate_trusted_url(
                url, {"github.com"}, exact_path=expected_release_path,
            )
            if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_ARCHIVE_BYTES:
                raise ValueError("Release asset size is missing or outside the supported limit")
            if (len(request.asset_name) > 300 or request.asset_name in (".", "..")
                    or "/" in request.asset_name or "\\" in request.asset_name
                    or "\x00" in request.asset_name):
                raise ValueError("Release asset name is not a safe filename")
            if not request.asset_name.lower().endswith(SUPPORTED_SUFFIXES):
                raise ValueError("Only TAR.GZ, TAR.XZ, TGZ, and ZIP release assets are supported")
            publisher_digest = asset.get("digest")
            manifest = {
                "schema_version": 1, "repository": request.repository,
                "tag": tag, "release_url": releases[0]["release_url"],
                "asset_name": request.asset_name, "download_url": url,
                "size_bytes": size, "publisher_digest": publisher_digest,
                "integrity_mode": "publisher_sha256_and_local_sha256" if publisher_digest else "local_sha256_over_https",
                "destination_root": str(_managed_root()),
                "destination": str(_managed_root() / request.repository.replace("/", "--") / tag),
                "created_at": _now(), "authorization_required": True,
            }
            encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
            manifest_digest = hashlib.sha256(encoded.encode()).hexdigest()
            job_id = str(uuid4())
            with lock:
                connection.execute(
                    """INSERT INTO backend_install_jobs
                       (id,manifest_json,manifest_sha256,status,created_at,updated_at,
                        total_bytes,current_stage)
                       VALUES(?,?,?,'previewed',?,?,?,'previewed')""",
                    (job_id, encoded, manifest_digest, _now(), _now(), size),
                )
                connection.commit()
            return {"id":job_id,"status":"previewed","manifest":manifest,
                    "manifest_sha256":manifest_digest,"progress_bytes":0,
                    "total_bytes":size,"current_stage":"previewed","cancel_requested":False}
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/api/v1/hardware/backend-installations")
    def backend_installations():
        with lock:
            rows = connection.execute(
                """SELECT * FROM backend_install_jobs
                   WHERE status='completed' ORDER BY updated_at DESC LIMIT 100"""
            ).fetchall()
        return {"items": [
            {
                "id": row["id"], "status": row["status"],
                "manifest": json.loads(row["manifest_json"]),
                "manifest_sha256": row["manifest_sha256"],
                "result": json.loads(row["result_json"]) if row["result_json"] else None,
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]}

    @router.get("/api/v1/hardware/backend-installations/{job_id}")
    def backend_install_status(job_id: str):
        with lock:
            row = connection.execute(
                "SELECT * FROM backend_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Backend installation job not found")
        return {
            "id": row["id"], "status": row["status"],
            "manifest": json.loads(row["manifest_json"]),
            "manifest_sha256": row["manifest_sha256"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error": row["error"],
            "progress_bytes": row["progress_bytes"], "total_bytes": row["total_bytes"],
            "current_stage": row["current_stage"], "cancel_requested": bool(row["cancel_requested"]),
        }

    @router.post("/api/v1/hardware/backend-installations/{job_id}/cancel")
    def backend_install_cancel(job_id: str):
        with lock:
            row = connection.execute(
                "SELECT * FROM backend_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Backend installation job not found")
            if row["status"] != "installing":
                raise HTTPException(status_code=409, detail="Backend installation is not active")
            connection.execute(
                "UPDATE backend_install_jobs SET cancel_requested=1,updated_at=? WHERE id=?",
                (_now(),job_id),
            )
            connection.commit()
        with _BACKEND_CANCEL_LOCK:
            event = _BACKEND_CANCEL_EVENTS.get(job_id)
            if event is not None:
                event.set()
        with lock:
            updated = connection.execute(
                "SELECT * FROM backend_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
        return {
            "id": updated["id"], "status": updated["status"],
            "manifest": json.loads(updated["manifest_json"]),
            "manifest_sha256": updated["manifest_sha256"],
            "result": json.loads(updated["result_json"]) if updated["result_json"] else None,
            "error": updated["error"], "progress_bytes": updated["progress_bytes"],
            "total_bytes": updated["total_bytes"], "current_stage": updated["current_stage"],
            "cancel_requested": bool(updated["cancel_requested"]),
        }

    @router.post("/api/v1/hardware/backend-installations/{job_id}/approve")
    def backend_install_approve(job_id: str, request: BackendInstallApprovalInput):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required")
        if executor is None:
            raise HTTPException(status_code=503, detail="Backend installation worker is unavailable")
        with lock:
            row = connection.execute(
                "SELECT * FROM backend_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Backend installation preview not found")
            if row["manifest_sha256"] != request.manifest_sha256:
                raise HTTPException(status_code=409, detail="Approval does not match the stored manifest")
            if row["status"] != "previewed":
                raise HTTPException(status_code=409, detail="Backend installation job is not awaiting approval")
            manifest = json.loads(row["manifest_json"])
            changed = connection.execute(
                """UPDATE backend_install_jobs SET status='installing',updated_at=?,
                   current_stage='queued',progress_bytes=0,total_bytes=?,cancel_requested=0
                   WHERE id=? AND status='previewed'""",
                (_now(),manifest["size_bytes"],job_id),
            ).rowcount
            if changed != 1:
                raise HTTPException(status_code=409, detail="Backend installation job was already claimed")
            connection.commit()
        event = threading.Event()
        with _BACKEND_CANCEL_LOCK:
            _BACKEND_CANCEL_EVENTS[job_id] = event
        try:
            executor.submit(
                _install_backend_job, connection, lock, job_id,
                manifest, request.manifest_sha256, event,
            )
        except Exception as exc:
            with _BACKEND_CANCEL_LOCK:
                _BACKEND_CANCEL_EVENTS.pop(job_id, None)
            with lock:
                connection.execute(
                    """UPDATE backend_install_jobs SET status='failed',updated_at=?,
                       current_stage='failed',error=? WHERE id=?""",
                    (_now(),"Unable to queue backend installation worker: "+str(exc)[:500],job_id),
                )
                connection.commit()
            raise HTTPException(status_code=503, detail="Backend installation worker could not be queued") from exc
        with lock:
            updated = connection.execute(
                "SELECT * FROM backend_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
        return {
            "id":updated["id"],"status":updated["status"],
            "manifest":json.loads(updated["manifest_json"]),
            "manifest_sha256":updated["manifest_sha256"],
            "result":json.loads(updated["result_json"]) if updated["result_json"] else None,
            "error":updated["error"],"progress_bytes":updated["progress_bytes"],
            "total_bytes":updated["total_bytes"],"current_stage":updated["current_stage"],
            "cancel_requested":bool(updated["cancel_requested"]),
        }

    from .backend_capability_api import build_backend_capability_router
    from .strata_backend_api import build_strata_backend_router
    router.include_router(build_backend_capability_router(connection, lock))
    router.include_router(build_strata_backend_router())

    return router
