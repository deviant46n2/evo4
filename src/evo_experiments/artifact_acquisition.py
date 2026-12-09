"""Approval-gated, resumable acquisition of pinned GGUF artifact sets.

This module never runs model/backend executables or changes runtime profiles.
A download requires approval bound to the exact manifest digest and destination.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
import shutil
from pathlib import Path, PurePosixPath
import re
import urllib.parse
import urllib.request

MODEL_REPOSITORY = "ggml-org/Qwen4-35B-A3B-GGUF"
# Owner decision 2026-12-09: acquisition covers any well-formed Hugging Face
# repository — not a reviewed shortlist. The boundary is the owner/name id
# format (valid_repository_id below) plus the manifest's verifiable-identity
# requirements (pinned revision, publisher SHA-256 per artifact, numbered
# shard sequence), the size caps, and the explicit approval gate. The Basalt
# native pack (jesdga/Qwen4-35B-A3B-Basalt) keeps its own separate flow.
HF_HOST = "huggingface.co"
MAX_ARTIFACTS = 128
MAX_ARTIFACT_BYTES = 200 * 1024 ** 3
MAX_TOTAL_BYTES = 500 * 1024 ** 3
CHUNK_BYTES = 1024 * 1024
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REVISION = re.compile(r"^[0-9a-f]{40}$")
_REPO_ID = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def valid_repository_id(repository) -> bool:
    """True for a well-formed owner/name Hugging Face repository id.

    The acquisition trust boundary since the 2026-12-09 owner decision: any
    well-formed repository may be acquired through the same approval-gated
    flow; this format check plus the manifest's verifiable-identity
    requirements are what Evo enforces before any download.
    """
    return isinstance(repository, str) and _REPO_ID.fullmatch(repository) is not None
_SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)


class AcquisitionError(ValueError):
    """An artifact manifest or acquisition operation is unsafe or incomplete."""


class AcquisitionCancelled(AcquisitionError):
    """An approved acquisition was cancelled by the user; verified partials may resume."""


def _safe_relative_path(value):
    if not isinstance(value, str) or not value or "\\" in value:
        raise AcquisitionError("Artifact path must be a non-empty POSIX relative path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise AcquisitionError("Artifact path escapes the managed artifact directory")
    if any("\x00" in part for part in path.parts):
        raise AcquisitionError("Artifact path contains a NUL byte")
    return path


def _canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def manifest_digest(manifest):
    """Return a stable SHA-256 digest for the complete manifest payload."""
    payload = dict(manifest)
    payload.pop("manifest_sha256", None)
    return hashlib.sha256(_canonical_json(payload)).hexdigest()


def _validate_shard_sequence(paths):
    groups = {}
    numbered = 0
    for value in paths:
        match = _SHARD.search(value)
        if match:
            numbered += 1
            index, total = int(match.group(1)), int(match.group(2))
            if total < 1 or index < 1 or index > total:
                raise AcquisitionError("GGUF shard numbering is invalid")
            groups.setdefault(total, set()).add(index)
    if len(paths) > 1 and numbered != len(paths):
        raise AcquisitionError("Multi-file GGUF sets must use explicit shard numbering")
    if len(groups) > 1:
        raise AcquisitionError("Artifact set contains conflicting GGUF shard totals")
    if groups:
        total, indexes = next(iter(groups.items()))
        if indexes != set(range(1, total + 1)):
            raise AcquisitionError("GGUF shard sequence is incomplete")


def build_acquisition_manifest(report, *, quantization="Q4_K_M",
                                repository=MODEL_REPOSITORY):
    """Build an exact, pinned manifest only when every listed shard is verifiable.

    Completeness is proven from numbered shard filenames; every artifact must
    have a positive size and a SHA-256 supplied by the Hub's LFS metadata.
    """
    if not valid_repository_id(repository):
        raise AcquisitionError("Repository must be a valid owner/name id to acquire")
    if not isinstance(report, dict):
        raise AcquisitionError("Discovery report must be an object")
    sets = [
        item for item in report.get("quantization_sets", [])
        if isinstance(item, dict)
        and item.get("repository") == repository
        and item.get("quantization") == quantization
    ]
    if len(sets) != 1:
        raise AcquisitionError("Requested quantization set is missing or ambiguous")
    repos = [
        item for item in report.get("repositories", [])
        if isinstance(item, dict) and item.get("repository") == repository
    ]
    if len(repos) != 1:
        raise AcquisitionError("Pinned repository metadata is missing or ambiguous")
    revision = repos[0].get("revision")
    if not isinstance(revision, str) or not _REVISION.fullmatch(revision):
        raise AcquisitionError("Repository revision must be a full 40-character commit SHA")
    quant_set = sets[0]
    listed_paths = quant_set.get("shard_paths")
    if not isinstance(listed_paths, list) or not listed_paths or len(listed_paths) > MAX_ARTIFACTS:
        raise AcquisitionError("Quantization set has no bounded, explicit shard list")
    if quant_set.get("set_completeness") != "unknown":
        # Discovery currently cannot establish completeness; require a future
        # explicit evidence contract rather than trusting a caller assertion.
        raise AcquisitionError("Unexpected discovery completeness state")
    if quant_set.get("disk_assessment") != "disk_candidate":
        raise AcquisitionError("Destination disk assessment is not a safe acquisition candidate")
    disk_reserve_bytes = quant_set.get("disk_reserve_bytes")
    if (isinstance(disk_reserve_bytes, bool) or not isinstance(disk_reserve_bytes, int)
            or disk_reserve_bytes < 0):
        raise AcquisitionError("Destination disk reserve is missing or invalid")

    artifacts_by_path = {}
    for item in repos[0].get("artifacts", []):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        if item["path"] in artifacts_by_path:
            raise AcquisitionError("Pinned repository metadata contains duplicate artifact paths")
        artifacts_by_path[item["path"]] = item
    if quant_set.get("revision") != revision:
        raise AcquisitionError("Quantization set revision does not match pinned repository revision")
    artifacts = []
    seen = set()
    for raw_path in listed_paths:
        path = _safe_relative_path(raw_path).as_posix()
        if path in seen:
            raise AcquisitionError("Quantization set contains duplicate artifact paths")
        seen.add(path)
        source = artifacts_by_path.get(path)
        if source is None:
            raise AcquisitionError("A listed shard is absent from pinned repository metadata")
        size = source.get("size_bytes")
        digest = source.get("lfs_sha256")
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0 or size > MAX_ARTIFACT_BYTES:
            raise AcquisitionError("Artifact size is missing, invalid, or exceeds the acquisition limit")
        if isinstance(digest, str) and digest.lower().startswith("sha256:"):
            digest = digest[7:]
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest.lower()):
            raise AcquisitionError("Artifact lacks a verified SHA-256 LFS object identifier")
        url = (
            "https://" + HF_HOST + "/" + repository + "/resolve/" + revision + "/"
            + urllib.parse.quote(path, safe="/") + "?download=true"
        )
        artifacts.append({
            "path": path, "size_bytes": size, "sha256": digest.lower(),
            "url": url, "source": "huggingface_hub_lfs_metadata",
        })
    if set(seen) != set(_safe_relative_path(p).as_posix() for p in listed_paths):
        raise AcquisitionError("Artifact manifest path normalization was inconsistent")
    _validate_shard_sequence(seen)
    total_size = sum(item["size_bytes"] for item in artifacts)
    expected_total = quant_set.get("total_size_bytes")
    if total_size > MAX_TOTAL_BYTES:
        raise AcquisitionError("Combined artifact set exceeds the acquisition size limit")
    if (
        isinstance(expected_total, bool)
        or not isinstance(expected_total, int)
        or expected_total != total_size
    ):
        raise AcquisitionError("Pinned artifact sizes do not match the discovery quantization-set total")
    manifest = {
        "schema_version": 1,
        "repository": repository,
        "revision": revision,
        "quantization": quantization,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifact_count": len(artifacts),
        "total_size_bytes": total_size,
        "disk_reserve_bytes": disk_reserve_bytes,
        "completeness": (
            "numbered_shard_sequence_verified" if len(artifacts) > 1
            or _SHARD.search(artifacts[0]["path"])
            else "single_artifact_verified"
        ),
        "artifacts": sorted(artifacts, key=lambda item: item["path"]),
        "authorization_required": True,
        "activation_performed": False,
    }
    manifest["manifest_sha256"] = manifest_digest(manifest)
    return manifest


def validate_manifest(manifest):
    """Validate all security-relevant manifest fields before any filesystem write."""
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise AcquisitionError("Unsupported acquisition manifest")
    repository = manifest.get("repository")
    if not valid_repository_id(repository):
        raise AcquisitionError("Manifest repository is not a valid owner/name id")
    revision = manifest.get("revision")
    if not isinstance(revision, str) or not _REVISION.fullmatch(revision):
        raise AcquisitionError("Manifest revision is not pinned")
    disk_reserve_bytes = manifest.get("disk_reserve_bytes")
    if (isinstance(disk_reserve_bytes, bool) or not isinstance(disk_reserve_bytes, int)
            or disk_reserve_bytes < 0):
        raise AcquisitionError("Manifest disk reserve is missing or invalid")
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts or len(artifacts) > MAX_ARTIFACTS:
        raise AcquisitionError("Manifest artifact list is empty or exceeds the limit")
    paths = []
    total = 0
    for item in artifacts:
        if not isinstance(item, dict):
            raise AcquisitionError("Malformed artifact entry")
        path = _safe_relative_path(item.get("path")).as_posix()
        digest = item.get("sha256")
        size = item.get("size_bytes")
        parsed = urllib.parse.urlparse(item.get("url", ""))
        # Manifests may be supplied by callers, so validate the complete
        # authority and URL envelope rather than trusting our own builder.
        try:
            parsed_port = parsed.port
        except ValueError as exc:
            raise AcquisitionError("Artifact URL has an invalid port") from exc
        if (
            parsed.scheme != "https"
            or parsed.netloc != HF_HOST
            or parsed.hostname != HF_HOST
            or parsed.username is not None
            or parsed.password is not None
            or parsed_port is not None
            or parsed.query != "download=true"
            or parsed.fragment
        ):
            raise AcquisitionError("Artifact URL must use the exact pinned HTTPS Hub authority and query")
        expected_url_path = (
            "/" + repository + "/resolve/" + revision + "/"
            + urllib.parse.quote(path, safe="/")
        )
        if parsed.path != expected_url_path:
            raise AcquisitionError("Artifact URL does not match the pinned artifact path and revision")
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise AcquisitionError("Artifact SHA-256 is invalid")
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0 or size > MAX_ARTIFACT_BYTES:
            raise AcquisitionError("Artifact size is invalid")
        paths.append(path)
        total += size
    if len(paths) != len(set(paths)):
        raise AcquisitionError("Manifest contains duplicate paths")
    _validate_shard_sequence(paths)
    if total > MAX_TOTAL_BYTES:
        raise AcquisitionError("Combined artifact set exceeds the acquisition size limit")
    if manifest.get("artifact_count") != len(artifacts) or manifest.get("total_size_bytes") != total:
        raise AcquisitionError("Manifest totals do not match its artifact entries")
    if manifest.get("manifest_sha256") != manifest_digest(manifest):
        raise AcquisitionError("Manifest digest does not match its contents")
    return True


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    ALLOWED_HOSTS = {
        "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.huggingface.co",
        "cdn-lfs-eu-1.huggingface.co", "cdn-lfs-ap-1.huggingface.co",
        "us.aws.cdn.hf.co", "eu.aws.cdn.hf.co", "ap.aws.cdn.hf.co",
        "cas-bridge.xethub.hf.co", "cas-server.xethub.hf.co",
    }

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlparse(newurl)
        try:
            port = parsed.port
        except ValueError as exc:
            raise AcquisitionError("Artifact redirect has an invalid port") from exc
        if (
            parsed.scheme != "https"
            or parsed.hostname not in self.ALLOWED_HOSTS
            or parsed.username is not None
            or parsed.password is not None
            or port not in (None, 443)
            or parsed.fragment
        ):
            raise AcquisitionError("Artifact redirect escaped the approved HTTPS host allowlist")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _default_open(request, timeout=60):
    opener = urllib.request.build_opener(_AllowlistedRedirectHandler())
    return opener.open(request, timeout=timeout)


def _hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _contained_path(root, relative):
    target = root.joinpath(*_safe_relative_path(relative).parts)
    resolved_parent = target.parent.resolve()
    if resolved_parent != root and root not in resolved_parent.parents:
        raise AcquisitionError("Artifact path escapes the staging directory")
    current = target.parent
    while current != root:
        if current.is_symlink():
            raise AcquisitionError("Refusing to traverse a symbolic link in staging")
        current = current.parent
    if target.is_symlink():
        raise AcquisitionError("Refusing to write through a symbolic link")
    return target


def _download_one(item, staging, *, open_url, progress_callback=None):
    target = _contained_path(staging, item["path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    if part.is_symlink():
        raise AcquisitionError("Refusing to resume through a symbolic link")
    offset = part.stat().st_size if part.exists() else 0
    if offset > item["size_bytes"]:
        part.unlink()
        offset = 0
    headers = {"User-Agent": "Evo-Model-Acquisition/1.0", "Accept": "application/octet-stream"}
    if offset:
        headers["Range"] = "bytes=" + str(offset) + "-"
    request = urllib.request.Request(item["url"], headers=headers)
    response = open_url(request)
    try:
        status = getattr(response, "status", None)
        if status is None:
            status = response.getcode()
        if offset and status == 206:
            content_range = response.headers.get("Content-Range", "")
            if not content_range.startswith("bytes " + str(offset) + "-"):
                raise AcquisitionError("Resume response has an invalid Content-Range")
            mode = "ab"
        else:
            mode = "wb"
            offset = 0
        with part.open(mode) as stream:
            while True:
                chunk = response.read(CHUNK_BYTES)
                if not chunk:
                    break
                stream.write(chunk)
                if stream.tell() > item["size_bytes"]:
                    raise AcquisitionError("Downloaded artifact exceeded its pinned size")
                if progress_callback is not None:
                    progress_callback(item["path"], stream.tell(), item["size_bytes"])
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        response.close()
    actual_size = part.stat().st_size
    if actual_size != item["size_bytes"]:
        raise AcquisitionError("Downloaded artifact size does not match the pinned manifest")
    if _hash_file(part) != item["sha256"]:
        part.unlink(missing_ok=True)
        raise AcquisitionError("Downloaded artifact SHA-256 does not match the pinned manifest")
    os.replace(part, target)
    return {"path": item["path"], "size_bytes": actual_size, "sha256": item["sha256"], "status": "verified"}


def acquire_artifact_manifest(manifest, destination, *, approved=False,
                              approved_manifest_sha256=None, approved_destination=None,
                              open_url=None, progress_callback=None):
    """Download, verify, and atomically promote one approved model artifact set.

    Approval must bind both the exact manifest digest and exact destination.
    Existing final installations are never overwritten. Failed downloads remain
    in the hidden staging directory so a later approved attempt can resume.
    """
    validate_manifest(manifest)
    digest = manifest["manifest_sha256"]
    if approved is not True or approved_manifest_sha256 != digest:
        raise AcquisitionError("Explicit approval of this exact manifest is required")
    destination_input = Path(destination).expanduser()
    if destination_input.is_symlink():
        raise AcquisitionError("Destination must not be a symbolic link")
    requested_destination = str(destination_input.resolve())
    if not approved_destination or str(Path(approved_destination).expanduser().resolve()) != requested_destination:
        raise AcquisitionError("Approval does not match the exact destination")
    destination_path = Path(requested_destination)
    if destination_path.exists() and not destination_path.is_dir():
        raise AcquisitionError("Destination exists but is not a directory")
    repository_dir = manifest["repository"].replace("/", "--")
    final_parent = destination_path / repository_dir
    if final_parent.is_symlink():
        raise AcquisitionError("Model repository destination must not be a symbolic link")
    final_path = final_parent / manifest["revision"]
    if final_path.exists() or final_path.is_symlink():
        raise AcquisitionError("Pinned revision already exists; refusing to overwrite it")
    staging_parent = destination_path / ".evo-staging"
    staging = staging_parent / digest
    for candidate in (staging_parent, staging):
        if candidate.exists() and candidate.is_symlink():
            raise AcquisitionError("Staging path must not be a symbolic link")
    destination_path.mkdir(parents=True, exist_ok=True)
    staging_parent.mkdir(exist_ok=True)
    staging.mkdir(exist_ok=True)

    # Account for verified staged files and resumable partials, then preserve
    # the disk reserve captured in the approved manifest. Recheck at execution
    # time because free space may have changed since preview creation.
    remaining_bytes = 0
    for item in manifest["artifacts"]:
        target = _contained_path(staging, item["path"])
        if target.exists():
            if (target.is_symlink() or target.stat().st_size != item["size_bytes"]
                    or _hash_file(target) != item["sha256"]):
                raise AcquisitionError("Existing staged artifact failed integrity verification")
            continue
        part = target.with_name(target.name + ".part")
        if part.is_symlink():
            raise AcquisitionError("Refusing to resume through a symbolic link")
        part_size = part.stat().st_size if part.exists() else 0
        remaining_bytes += (
            item["size_bytes"] - part_size
            if 0 <= part_size <= item["size_bytes"] else item["size_bytes"]
        )
    try:
        free_bytes = shutil.disk_usage(destination_path).free
    except OSError as exc:
        raise AcquisitionError("Unable to verify free space on the model destination filesystem") from exc
    required_bytes = remaining_bytes + manifest["disk_reserve_bytes"]
    if free_bytes < required_bytes:
        raise AcquisitionError(
            "Insufficient free disk space for the remaining model artifacts and approved safety reserve"
        )

    downloader = open_url or _default_open
    verified = []
    completed_bytes = 0
    total_bytes = manifest["total_size_bytes"]
    for item in manifest["artifacts"]:
        target = _contained_path(staging, item["path"])
        if target.exists():
            if target.is_symlink() or target.stat().st_size != item["size_bytes"] or _hash_file(target) != item["sha256"]:
                raise AcquisitionError("Existing staged artifact failed integrity verification")
            verified.append({"path": item["path"], "size_bytes": item["size_bytes"],
                             "sha256": item["sha256"], "status": "verified"})
            completed_bytes += item["size_bytes"]
            if progress_callback is not None:
                progress_callback(completed_bytes, total_bytes, item["path"])
        else:
            def report_item_progress(path, current_bytes, _item_total):
                if progress_callback is not None:
                    progress_callback(completed_bytes + current_bytes, total_bytes, path)
            verified.append(_download_one(
                item, staging, open_url=downloader,
                progress_callback=report_item_progress,
            ))
            completed_bytes += item["size_bytes"]
    final_parent.mkdir(exist_ok=True)
    if final_path.exists() or final_path.is_symlink():
        raise AcquisitionError("Final installation appeared during acquisition; refusing overwrite")
    os.replace(staging, final_path)
    return {
        "status": "acquired_and_verified",
        "repository": manifest["repository"],
        "revision": manifest["revision"],
        "quantization": manifest["quantization"],
        "manifest_sha256": digest,
        "destination": str(final_path),
        "artifact_count": len(verified),
        "total_size_bytes": manifest["total_size_bytes"],
        "artifacts": verified,
        "activation_performed": False,
        "runtime_profiles_modified": False,
        "existing_services_modified": False,
    }
