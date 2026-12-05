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
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import tarfile
import tempfile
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


def _write_member(source, target, size, mode, total):
    if size < 0 or size > MAX_EXTRACTED_BYTES or total[0] + size > MAX_EXTRACTED_BYTES:
        raise ValueError("Backend archive exceeds the extracted-size limit")
    target.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(target, flags, 0o600)
    written = 0
    try:
        with os.fdopen(fd, "wb") as output:
            while written < size:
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


def _extract_archive(archive, destination):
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
                    _write_member(source, target, info.file_size, mode, total)
    else:
        with tarfile.open(archive, mode="r:*") as bundle:
            members = bundle.getmembers()
            if len(members) > MAX_ARCHIVE_MEMBERS:
                raise ValueError("Backend archive contains too many entries")
            for member in members:
                count += 1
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
                    _write_member(source, target, member.size, member.mode, total)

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


def _download(url, target, expected_size):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "github.com":
        raise ValueError("Backend download URL is outside the approved GitHub release origin")
    request = urllib.request.Request(url, headers={"User-Agent": "Evo-Backend-Installer/1.0"})
    digest = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(request, timeout=60) as response:
        final = urllib.parse.urlparse(response.geturl())
        if final.scheme != "https" or final.hostname not in ALLOWED_DOWNLOAD_HOSTS:
            raise ValueError("Backend download redirect escaped the approved GitHub asset hosts")
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) != expected_size:
            raise ValueError("Backend release asset size changed since preview")
        with Path(target).open("xb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ARCHIVE_BYTES or total > expected_size:
                    raise ValueError("Backend release asset exceeded its approved size")
                digest.update(chunk)
                output.write(chunk)
    if total != expected_size:
        raise ValueError("Backend release asset size did not match the approved preview")
    return digest.hexdigest()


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
        connection.execute(
            """UPDATE backend_install_jobs SET status='interrupted', updated_at=?,
               error=COALESCE(error,'Process stopped during backend installation')
               WHERE status='installing'""", (_now(),)
        )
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


def _install_backend_job(connection, lock, job_id, manifest, manifest_sha256):
    stage_root = None
    try:
        root = _assert_no_symlink_ancestors(manifest["destination_root"])
        destination = _assert_no_symlink_ancestors(manifest["destination"])
        root.mkdir(parents=True, exist_ok=True)
        root = _assert_no_symlink_ancestors(root)
        usage = shutil.disk_usage(root)
        expanded_budget = min(MAX_EXTRACTED_BYTES, max(manifest["size_bytes"] * 3, manifest["size_bytes"] + 2 * 1024 ** 3))
        required_space = manifest["size_bytes"] + expanded_budget + 1024 ** 3
        if usage.free < required_space:
            raise ValueError("Insufficient free disk space for the archive, extraction, and safety reserve")
        if destination.exists():
            raise ValueError("Versioned backend destination already exists; existing installations are never overwritten")
        stage_root = Path(tempfile.mkdtemp(prefix=".backend-install-", dir=root))
        archive = stage_root / "backend-asset"
        archive_digest = _download(manifest["download_url"], archive, manifest["size_bytes"])
        publisher_digest = manifest.get("publisher_digest")
        if publisher_digest:
            expected = publisher_digest.removeprefix("sha256:").lower()
            if expected != archive_digest:
                raise ValueError("Downloaded backend archive does not match the publisher SHA-256 digest")
        payload = stage_root / "payload"
        binary_relative, extracted_bytes, member_count = _extract_archive(archive, payload)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise ValueError("Versioned backend destination appeared during installation")
        os.replace(payload, destination)
        result = {
            "status":"installed_and_integrity_checked","repository":manifest["repository"],
            "tag":manifest["tag"],"asset_name":manifest["asset_name"],
            "archive_sha256":archive_digest,"publisher_digest":publisher_digest,
            "integrity_mode":manifest["integrity_mode"],"destination":str(destination),
            "executable_path":str(destination / binary_relative),
            "extracted_bytes":extracted_bytes,"archive_members":member_count,
            "binary_executed":False,"runtime_activated":False,
            "runtime_profiles_modified":False,"existing_backends_modified":False,
        }
        with lock:
            connection.execute(
                "UPDATE backend_install_jobs SET status='completed',updated_at=?,result_json=?,error=NULL WHERE id=?",
                (_now(),json.dumps(result,sort_keys=True),job_id),
            )
            connection.commit()
    except Exception as exc:
        with lock:
            connection.execute(
                "UPDATE backend_install_jobs SET status='failed',updated_at=?,error=? WHERE id=?",
                (_now(),str(exc)[:1000],job_id),
            )
            connection.commit()
    finally:
        if stage_root is not None:
            shutil.rmtree(stage_root, ignore_errors=True)

def build_backend_install_router(connection, lock):
    router = APIRouter()
    initialize_backend_install_store(connection, lock)

    @router.get("/api/v1/hardware/backend-releases")
    def backend_releases():
        return {"catalog": build_backend_release_catalog()}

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
            if not isinstance(url, str) or not url.startswith("https://github.com/" + request.repository + "/releases/download/"):
                raise ValueError("Release asset URL is not an approved upstream URL")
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
                       (id,manifest_json,manifest_sha256,status,created_at,updated_at)
                       VALUES(?,?,?,'previewed',?,?)""",
                    (job_id, encoded, manifest_digest, _now(), _now()),
                )
                connection.commit()
            return {"id":job_id,"status":"previewed","manifest":manifest,
                    "manifest_sha256":manifest_digest}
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
        }

    @router.post("/api/v1/hardware/backend-installations/{job_id}/approve")
    def backend_install_approve(job_id: str, request: BackendInstallApprovalInput):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required")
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
            connection.execute(
                "UPDATE backend_install_jobs SET status='installing',updated_at=? WHERE id=? AND status='previewed'",
                (_now(),job_id),
            )
            connection.commit()
        manifest = json.loads(row["manifest_json"])
        root = _assert_no_symlink_ancestors(manifest["destination_root"])
        destination = _assert_no_symlink_ancestors(manifest["destination"])
        stage_root = None
        try:
            root.mkdir(parents=True, exist_ok=True)
            root = _assert_no_symlink_ancestors(root)
            usage = shutil.disk_usage(root)
            expanded_budget = min(MAX_EXTRACTED_BYTES, max(manifest["size_bytes"] * 3, manifest["size_bytes"] + 2 * 1024 ** 3))
            required_space = manifest["size_bytes"] + expanded_budget + 1024 ** 3
            if usage.free < required_space:
                raise ValueError("Insufficient free disk space for the archive, extraction, and safety reserve")
            if destination.exists():
                raise ValueError("Versioned backend destination already exists; existing installations are never overwritten")
            stage_root = Path(tempfile.mkdtemp(prefix=".backend-install-", dir=root))
            archive = stage_root / "backend-asset"
            archive_digest = _download(manifest["download_url"], archive, manifest["size_bytes"])
            publisher_digest = manifest.get("publisher_digest")
            if publisher_digest:
                expected = publisher_digest.removeprefix("sha256:").lower()
                if expected != archive_digest:
                    raise ValueError("Downloaded backend archive does not match the publisher SHA-256 digest")
            payload = stage_root / "payload"
            binary_relative, extracted_bytes, member_count = _extract_archive(archive, payload)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise ValueError("Versioned backend destination appeared during installation")
            os.replace(payload, destination)
            result = {
                "status":"installed_and_integrity_checked","repository":manifest["repository"],
                "tag":manifest["tag"],"asset_name":manifest["asset_name"],
                "archive_sha256":archive_digest,"publisher_digest":publisher_digest,
                "integrity_mode":manifest["integrity_mode"],"destination":str(destination),
                "executable_path":str(destination / binary_relative),
                "extracted_bytes":extracted_bytes,"archive_members":member_count,
                "binary_executed":False,"runtime_activated":False,
                "runtime_profiles_modified":False,"existing_backends_modified":False,
            }
            with lock:
                connection.execute(
                    "UPDATE backend_install_jobs SET status='completed',updated_at=?,result_json=?,error=NULL WHERE id=?",
                    (_now(),json.dumps(result,sort_keys=True),job_id),
                )
                connection.commit()
            return {"id":job_id,"status":"completed","manifest":manifest,"result":result,"manifest_sha256":request.manifest_sha256}
        except Exception as exc:
            with lock:
                connection.execute(
                    "UPDATE backend_install_jobs SET status='failed',updated_at=?,error=? WHERE id=?",
                    (_now(),str(exc)[:1000],job_id),
                )
                connection.commit()
            raise HTTPException(status_code=502, detail="Backend installation failed: " + str(exc)[:500]) from exc
        finally:
            if stage_root is not None:
                shutil.rmtree(stage_root, ignore_errors=True)

    return router
