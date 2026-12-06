"""Safe, side-by-side acquisition and staging for Strata Q4 Lite components.

This module never executes Strata binaries or changes runtime/provider activation.
The caller must place this operation behind an explicit approval gate.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import urllib.parse
import urllib.request
from typing import Any

from evo_experiments.strata_release_verification import (
    MAX_ARCHIVE_BYTES,
    MAX_ARCHIVE_CONTENT_BYTES,
    MAX_ARCHIVE_MEMBERS,
    STRATA_REPOSITORY,
    verify_q4_lite_engine_archive,
)

_DOWNLOAD_HOSTS = {
    "github.com", "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
_CHUNK = 1024 * 1024


class StrataInstallError(ValueError):
    """A Strata component could not be safely acquired, verified, or staged."""


class _RedirectPolicy(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        _validate_asset_url(new_url, allow_redirect=True)
        return super().redirect_request(request, response, code, message, headers, new_url)


def _validate_asset_url(url: str, *, allow_redirect: bool = False) -> urllib.parse.SplitResult:
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()
        port = parsed.port
        path = urllib.parse.unquote(parsed.path)
    except (TypeError, ValueError):
        raise StrataInstallError("Strata package URL is malformed") from None
    allowed = _DOWNLOAD_HOSTS if allow_redirect else {"github.com"}
    if (parsed.scheme != "https" or host not in allowed or parsed.username or parsed.password
            or port is not None or parsed.fragment or not path.startswith("/")
            or "\\" in path or "\x00" in path
            or any(part in ("", ".", "..") for part in path.split("/")[1:])):
        raise StrataInstallError("Strata package URL is outside the approved HTTPS release origins")
    if not allow_redirect:
        prefix = f"/{STRATA_REPOSITORY}/releases/download/"
        if not path.startswith(prefix) or parsed.query:
            raise StrataInstallError("Strata package URL is outside the approved release path")
    return parsed


def _safe_relative_path(value: str) -> PurePosixPath:
    if (not isinstance(value, str) or not value or "\x00" in value or "\\" in value
            or value.startswith("/")):
        raise StrataInstallError("Strata archive contains an invalid path")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise StrataInstallError("Strata archive contains an absolute or traversing path")
    path = PurePosixPath(value)
    if path.is_absolute():
        raise StrataInstallError("Strata archive contains an absolute path")
    return path


def _assert_no_symlink_ancestors(path: Path) -> Path:
    absolute = path.expanduser().absolute()
    for candidate in (absolute, *absolute.parents):
        if candidate.is_symlink():
            raise StrataInstallError("Strata installation path traverses a symbolic link")
    return absolute


def _download_verified(package: dict[str, Any], target: Path, *, opener_factory=None,
                       cancelled=None, progress=None) -> dict[str, Any]:
    url = package.get("url")
    size = package.get("size_bytes")
    expected = package.get("sha256")
    if (not isinstance(url, str) or isinstance(size, bool) or not isinstance(size, int)
            or size <= 0 or size > MAX_ARCHIVE_BYTES or not isinstance(expected, str)
            or len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected)):
        raise StrataInstallError("Signed Strata package metadata is invalid or exceeds supported limits")
    _validate_asset_url(url)
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    count = 0
    opener = (opener_factory or (lambda: urllib.request.build_opener(_RedirectPolicy())))()
    request = urllib.request.Request(url, headers={
        "Accept": "application/octet-stream", "User-Agent": "Evo-Strata-Installer/1.0",
    })
    try:
        with opener.open(request, timeout=60) as response:
            final = _validate_asset_url(response.geturl(), allow_redirect=True)
            if final.hostname == "github.com":
                original = urllib.parse.urlsplit(url)
                if final.path != original.path:
                    raise StrataInstallError("Strata package redirect changed its authenticated release path")
            declared = response.headers.get("Content-Length")
            if declared is not None and int(declared) != size:
                raise StrataInstallError("Strata package Content-Length differs from signed feed metadata")
            with target.open("xb") as output:
                while True:
                    if cancelled and cancelled():
                        raise StrataInstallError("Strata package download was cancelled")
                    chunk = response.read(_CHUNK)
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > size or count > MAX_ARCHIVE_BYTES:
                        raise StrataInstallError("Strata package exceeded its signed size limit")
                    digest.update(chunk)
                    output.write(chunk)
                    if progress:
                        progress(count)
    except StrataInstallError:
        target.unlink(missing_ok=True)
        raise
    except (OSError, TimeoutError, ValueError) as exc:
        target.unlink(missing_ok=True)
        raise StrataInstallError("Unable to download Strata package: " + str(exc)[:240]) from exc
    actual = digest.hexdigest()
    if count != size or actual != expected:
        target.unlink(missing_ok=True)
        raise StrataInstallError("Strata package size or SHA-256 does not match the signed feed")
    return {"size_bytes": count, "sha256": actual, "url": url}


def verify_control_archive(archive_path: str | Path, package: dict[str, Any]) -> dict[str, Any]:
    """Verify Control archive hash and safe TAR inventory without extracting or executing it."""
    path = Path(archive_path)
    size = package.get("size_bytes")
    installed_limit = package.get("installed_bytes")
    if (isinstance(size, bool) or not isinstance(size, int) or size <= 0
            or isinstance(installed_limit, bool) or not isinstance(installed_limit, int)
            or installed_limit <= 0 or installed_limit > MAX_ARCHIVE_CONTENT_BYTES):
        raise StrataInstallError("Signed Strata Control size limits are invalid")
    if path.stat().st_size != size:
        raise StrataInstallError("Strata Control archive size differs from the signed feed")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(_CHUNK), b""):
            digest.update(chunk)
    if digest.hexdigest() != package.get("sha256"):
        raise StrataInstallError("Strata Control archive SHA-256 differs from the signed feed")

    entries: dict[str, tarfile.TarInfo] = {}
    total = 0
    with tarfile.open(path, mode="r:gz") as archive:
        for index, member in enumerate(archive):
            if index >= MAX_ARCHIVE_MEMBERS:
                raise StrataInstallError("Strata Control archive contains too many members")
            name = member.name.rstrip("/")
            if not name:
                continue
            relative = _safe_relative_path(name).as_posix()
            if relative in entries:
                raise StrataInstallError("Strata Control archive contains duplicate paths")
            if not (member.isfile() or member.isdir()):
                raise StrataInstallError("Strata Control archive contains a link or special file")
            if member.isfile():
                if member.size < 0:
                    raise StrataInstallError("Strata Control archive contains an invalid file size")
                total += member.size
                if total > installed_limit or total > MAX_ARCHIVE_CONTENT_BYTES:
                    raise StrataInstallError("Strata Control archive exceeds its signed expanded-size limit")
            entries[relative] = member
    entrypoints = [
        name for name, member in entries.items()
        if member.isfile() and PurePosixPath(name).name == "strata"
        and "bin" in PurePosixPath(name).parts and (member.mode & 0o111)
    ]
    if len(entrypoints) != 1:
        raise StrataInstallError("Strata Control archive must contain exactly one executable bin/strata entrypoint")
    return {
        "verified": True, "archive_sha256": digest.hexdigest(),
        "entrypoint": entrypoints[0], "file_count": len(entries),
        "expanded_bytes": total, "extracted": False, "executed": False,
    }


def _extract_verified_tar(archive_path: Path, destination: Path, *, cancelled=None) -> int:
    """Extract only regular files/directories after the package-specific verifier passed."""
    destination.mkdir(parents=True, exist_ok=False)
    total = 0
    with tarfile.open(archive_path, mode="r:gz") as archive:
        seen: set[str] = set()
        for index, member in enumerate(archive):
            if cancelled and cancelled():
                raise StrataInstallError("Strata component staging was cancelled")
            if index >= MAX_ARCHIVE_MEMBERS:
                raise StrataInstallError("Strata archive contains too many members")
            name = member.name.rstrip("/")
            if not name:
                continue
            relative = _safe_relative_path(name)
            normalized = relative.as_posix()
            if normalized in seen:
                raise StrataInstallError("Strata archive contains duplicate paths")
            seen.add(normalized)
            target = destination.joinpath(*relative.parts)
            _assert_no_symlink_ancestors(target.parent)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise StrataInstallError("Strata archive changed after verification")
            total += member.size
            if total > MAX_ARCHIVE_CONTENT_BYTES:
                raise StrataInstallError("Strata archive expanded beyond the global limit")
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise StrataInstallError("Strata archive member could not be read")
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            fd = os.open(target, flags, 0o600)
            with source, os.fdopen(fd, "wb") as output:
                remaining = member.size
                while remaining:
                    if cancelled and cancelled():
                        raise StrataInstallError("Strata component staging was cancelled")
                    chunk = source.read(min(_CHUNK, remaining))
                    if not chunk:
                        raise StrataInstallError("Strata archive member was truncated during extraction")
                    output.write(chunk)
                    remaining -= len(chunk)
            os.chmod(target, (member.mode & 0o755) or 0o644)
    return total


def stage_strata_components(*, engine_package: dict[str, Any], control_package: dict[str, Any],
                            destination_root: str | Path, trusted_keys=None,
                            feed_evidence: dict[str, Any] | None = None,
                            opener_factory=None, cancelled=None, progress=None) -> dict[str, Any]:
    """Download, verify, and atomically stage both components; never execute or activate.

    This is intentionally a low-level operation. The API layer must require explicit
    approval of the exact signed feed/package digest before invoking it.
    """
    root = _assert_no_symlink_ancestors(Path(destination_root))
    if root.name != "strata":
        raise StrataInstallError("Strata destination root must be the dedicated strata backend directory")
    root.mkdir(parents=True, exist_ok=True)
    if root.is_symlink():
        raise StrataInstallError("Strata destination root cannot be a symbolic link")
    engine_version = engine_package.get("version")
    control_version = control_package.get("version")
    if not all(isinstance(v, str) and v and all(c.isalnum() or c in ".-_" for c in v)
               for v in (engine_version, control_version)):
        raise StrataInstallError("Strata component version is invalid")
    destination = root / f"engine-{engine_version}__control-{control_version}"
    if destination.exists():
        raise StrataInstallError("This Strata component version is already present; refusing to overwrite it")
    stage = root / (".strata-stage-" + os.urandom(8).hex())
    stage.mkdir(mode=0o700)
    engine_archive = stage / "engine.tar.gz"
    control_archive = stage / "control.tar.gz"
    payload = stage / "payload"
    try:
        engine_download = _download_verified(
            engine_package, engine_archive, opener_factory=opener_factory,
            cancelled=cancelled, progress=progress,
        )
        def control_progress(value):
            if progress:
                progress(engine_package["size_bytes"] + value)
        control_download = _download_verified(
            control_package, control_archive, opener_factory=opener_factory,
            cancelled=cancelled, progress=control_progress,
        )
        engine_verification = verify_q4_lite_engine_archive(engine_archive, engine_package, trusted_keys=trusted_keys)
        control_verification = verify_control_archive(control_archive, control_package)
        payload.mkdir(mode=0o700)
        engine_root = payload / "engine"
        control_root = payload / "control"
        _extract_verified_tar(engine_archive, engine_root, cancelled=cancelled)
        _extract_verified_tar(control_archive, control_root, cancelled=cancelled)
        marker = {
            "schema_version": 1, "backend_id": "strata",
            "engine": {**engine_verification, "download": engine_download},
            "control": {**control_verification, "download": control_download},
            "feed_sequence": (feed_evidence or {}).get("sequence"),
            "feed_key_id": (feed_evidence or {}).get("key_id"),
            "feed_payload_sha256": (feed_evidence or {}).get("payload_sha256"),
            "installed_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
            "binary_executed": False, "runtime_activated": False,
        }
        marker_path = payload / ".evo-strata-install.json"
        marker_bytes = json.dumps(marker, sort_keys=True, separators=(",", ":")).encode("utf-8")
        with marker_path.open("xb") as stream:
            stream.write(marker_bytes)
        marker_sha256 = hashlib.sha256(marker_bytes).hexdigest()
        if cancelled and cancelled():
            raise StrataInstallError("Strata component staging was cancelled before promotion")
        if destination.exists():
            raise StrataInstallError("Strata destination appeared during staging; refusing overwrite")
        os.replace(payload, destination)
        return {
            "status": "installed_unactivated", "backend_id": "strata",
            "destination": str(destination),
            "engine_version": engine_version, "control_version": control_version,
            "engine_sha256": engine_download["sha256"],
            "control_sha256": control_download["sha256"],
            "marker_sha256": marker_sha256,
            "binary_executed": False, "runtime_activated": False,
            "inference_verified": False,
        }
    except Exception:
        if destination.exists():
            # Promotion is the final operation; never delete a destination if an
            # exception occurs after promotion because it may be a valid install.
            raise
        raise
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
