"""Read-only model artifact and local backend discovery.

This module deliberately stops before acquisition or runtime execution. Remote
metadata is evidence about published artifacts, not proof of local compatibility.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import stat
import urllib.error
import urllib.parse
import urllib.request

HF_API = "https://huggingface.co/api/models/"
DEFAULT_REPOSITORIES = ("Qwen/Qwen4-35B-A3B", "ggml-org/Qwen4-35B-A3B-GGUF")
DEFAULT_DESTINATION = "/mnt/evo-ssd/evo/models"
DEFAULT_DISK_RESERVE_BYTES = 20 * 1024 ** 3
MAX_METADATA_BYTES = 8 * 1024 * 1024
MAX_PAGES = 12
MAX_HASH_BYTES = 64 * 1024 * 1024
BACKEND_CANDIDATES = (
    "llama-server",
    "~/.local/lib/ollama/llama-server",
    "~/.hermes/tools/llamacpp-cuda-12144-linux-x64/llama-server",
)


class DiscoveryError(ValueError):
    """Invalid discovery input or unsafe metadata response."""


def _request_json(url, timeout=8.0):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "huggingface.co":
        raise DiscoveryError("Only HTTPS Hugging Face Hub metadata URLs are allowed")
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "Evo-Model-Discovery/1.0"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(MAX_METADATA_BYTES + 1)
        if len(raw) > MAX_METADATA_BYTES:
            raise DiscoveryError("Remote metadata response exceeded the size limit")
        payload = json.loads(raw.decode("utf-8"))
        next_url = None
        link_header = response.headers.get("Link", "")
        for item in link_header.split(","):
            if 'rel="next"' in item:
                candidate = item.split(";", 1)[0].strip().strip("<>")
                if candidate:
                    next_url = urllib.parse.urljoin(url, candidate)
                break
    if not isinstance(payload, dict):
        raise DiscoveryError("Remote repository metadata must be a JSON object")
    return payload, next_url


def fetch_repository_metadata(repository, *, request_json=None, timeout=8.0):
    """Fetch bounded repository metadata only; never request artifact bytes."""
    if not isinstance(repository, str) or not repository or repository.count("/") != 1:
        raise DiscoveryError("Repository must use owner/name form")
    if any(part in repository for part in ("..", "?", "#", "\\", " ")):
        raise DiscoveryError("Repository name contains invalid characters")
    fetch = request_json or (lambda url: _request_json(url, timeout=timeout))
    url = HF_API + urllib.parse.quote(repository, safe="/") + "?blobs=true"
    pages = []
    visited = set()
    for _ in range(MAX_PAGES):
        if url in visited:
            raise DiscoveryError("Remote metadata pagination loop detected")
        visited.add(url)
        payload, next_url = fetch(url)
        pages.append(payload)
        if not next_url:
            break
        parsed = urllib.parse.urlparse(next_url)
        if parsed.scheme != "https" or parsed.hostname != "huggingface.co":
            raise DiscoveryError("Remote metadata pagination escaped Hugging Face Hub")
        url = next_url
    else:
        raise DiscoveryError("Remote metadata pagination exceeded the page limit")

    first = pages[0]
    siblings = []
    for page in pages:
        entries = page.get("siblings", [])
        if not isinstance(entries, list):
            raise DiscoveryError("Repository siblings metadata is malformed")
        siblings.extend(entries)
    normalized = []
    for item in siblings:
        if not isinstance(item, dict):
            continue
        path = item.get("rfilename")
        if not isinstance(path, str) or not path or path.startswith("/") or ".." in Path(path).parts:
            continue
        lfs = item.get("lfs") if isinstance(item.get("lfs"), dict) else {}
        size = item.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            size = None
        lfs_size = lfs.get("size")
        if isinstance(lfs_size, bool) or not isinstance(lfs_size, int) or lfs_size < 0:
            lfs_size = None
        if size is None:
            size = lfs_size
        normalized.append({
            "path": path,
            "size_bytes": size,
            "blob_id": item.get("blobId") if isinstance(item.get("blobId"), str) else None,
            "lfs_sha256": lfs.get("oid") if isinstance(lfs.get("oid"), str) else None,
            "lfs_size_bytes": lfs_size,
            "evidence": "verified_fact" if size is not None else "unknown",
        })
    card = first.get("cardData") if isinstance(first.get("cardData"), dict) else {}
    revision = first.get("sha") if isinstance(first.get("sha"), str) else None
    return {
        "repository": repository,
        "revision": revision,
        "license": card.get("license") if isinstance(card.get("license"), str) else None,
        "last_modified": first.get("lastModified") if isinstance(first.get("lastModified"), str) else None,
        "private": first.get("private") if isinstance(first.get("private"), bool) else None,
        "artifacts": normalized,
        "metadata_pages": len(pages),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "https://huggingface.co/" + repository,
        "status": "available" if revision else "partial",
        "limitations": [
            "Repository metadata does not establish local runtime compatibility.",
            "Missing sizes or checksums remain unknown; no artifact bytes are downloaded.",
        ],
    }




# Backend release discovery is deliberately limited to curated upstream projects.
# A catalog record is a research candidate, never evidence of local compatibility.
BACKEND_REPOSITORIES = ("ggml-org/llama.cpp",)
MAX_RELEASES = 12
MAX_RELEASE_ASSETS = 64


def _request_github_json(url, timeout=8.0):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "api.github.com":
        raise DiscoveryError("Only HTTPS GitHub API metadata URLs are allowed")
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Evo-Backend-Discovery/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(MAX_METADATA_BYTES + 1)
        if len(raw) > MAX_METADATA_BYTES:
            raise DiscoveryError("GitHub release metadata exceeded the size limit")
        payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, list):
        raise DiscoveryError("GitHub releases response must be a JSON array")
    return payload


def fetch_backend_release_catalog(repository="ggml-org/llama.cpp", *, request_json=None,
                                  timeout=8.0):
    """Read published release metadata from a curated upstream; never download assets."""
    if repository not in BACKEND_REPOSITORIES:
        raise DiscoveryError("Backend repository is not in Evo's curated upstream allowlist")
    url = (
        "https://api.github.com/repos/" + repository
        + "/releases?per_page=" + str(MAX_RELEASES)
    )
    fetch = request_json or (lambda target: _request_github_json(target, timeout=timeout))
    payload = fetch(url)
    if not isinstance(payload, list):
        raise DiscoveryError("GitHub releases response must be a JSON array")
    releases = []
    for item in payload[:MAX_RELEASES]:
        if not isinstance(item, dict):
            continue
        tag = item.get("tag_name")
        html_url = item.get("html_url")
        if not isinstance(tag, str) or not tag:
            continue
        if not isinstance(html_url, str) or not html_url.startswith(
            "https://github.com/" + repository + "/releases/"
        ):
            continue
        raw_assets = item.get("assets") if isinstance(item.get("assets"), list) else []
        assets = []
        for asset in raw_assets[:MAX_RELEASE_ASSETS]:
            if not isinstance(asset, dict):
                continue
            name = asset.get("name")
            size = asset.get("size")
            download_url = asset.get("browser_download_url")
            if not isinstance(name, str) or not name:
                continue
            if isinstance(size, bool) or not isinstance(size, int) or size < 0:
                size = None
            if not isinstance(download_url, str) or not download_url.startswith(
                "https://github.com/" + repository + "/releases/download/"
            ):
                download_url = None
            digest = asset.get("digest")
            if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
                digest = None
            assets.append({
                "name": name,
                "size_bytes": size,
                "digest": digest,
                "download_url": download_url,
            })
        releases.append({
            "tag": tag,
            "name": item.get("name") if isinstance(item.get("name"), str) else tag,
            "release_url": html_url,
            "published_at": item.get("published_at") if isinstance(item.get("published_at"), str) else None,
            "prerelease": item.get("prerelease") if isinstance(item.get("prerelease"), bool) else None,
            "draft": item.get("draft") if isinstance(item.get("draft"), bool) else None,
            "target_commitish": item.get("target_commitish") if isinstance(item.get("target_commitish"), str) else None,
            "assets": assets,
            "evidence": "upstream_declared",
            "local_compatibility": "unknown",
        })
    return {
        "repository": repository,
        "source_url": "https://github.com/" + repository,
        "api_url": url,
        "status": "available",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "releases": releases,
        "evidence": "upstream_declared",
        "limitations": [
            "Release metadata is upstream-declared and is not a local compatibility result.",
            "Assets are listed but no release files are downloaded or executed.",
            "Missing asset digests remain unknown; a release tag is not a binary integrity check.",
        ],
    }


def build_backend_release_catalog(*, repositories=BACKEND_REPOSITORIES,
                                  request_json=None):
    """Build a bounded catalog of curated upstream releases, preserving failures."""
    catalog = []
    for repository in repositories:
        try:
            catalog.append(fetch_backend_release_catalog(
                repository, request_json=request_json
            ))
        except (OSError, urllib.error.URLError, TimeoutError, ValueError,
                json.JSONDecodeError) as exc:
            catalog.append({
                "repository": repository,
                "source_url": "https://github.com/" + str(repository),
                "status": "unavailable",
                "releases": [],
                "evidence": "unknown",
                "error": str(exc)[:500],
            })
    return catalog


def inspect_destination(path=DEFAULT_DESTINATION):
    """Observe free space at path or its nearest existing parent without creating it."""
    requested = str(Path(path).expanduser())
    candidate = Path(requested)
    if not candidate.is_absolute():
        return {"requested_path": requested, "status": "unknown", "free_bytes": None,
                "evidence": "unknown", "reason": "Destination must be an absolute path"}
    probe = candidate
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        if not probe.is_dir():
            return {"requested_path": requested, "probe_path": str(probe), "status": "unknown",
                    "free_bytes": None, "evidence": "unknown",
                    "reason": "Nearest existing parent is not a directory"}
        usage = shutil.disk_usage(probe)
    except OSError as exc:
        return {"requested_path": requested, "probe_path": str(probe), "status": "unknown",
                "free_bytes": None, "evidence": "unknown", "reason": str(exc)}
    return {
        "requested_path": requested, "probe_path": str(probe),
        "destination_exists": candidate.exists(),
        "free_bytes": usage.free, "total_bytes": usage.total,
        "status": "observed", "evidence": "verified_fact",
        "note": "Free space is measured on the nearest existing parent filesystem; the destination was not created.",
    }


def inspect_backend_executables(candidates=None):
    """Inspect executable file identity without invoking it or inspecting processes."""
    records = []
    seen = set()
    candidates = BACKEND_CANDIDATES if candidates is None else tuple(candidates)
    for candidate in candidates:
        expanded = str(Path(candidate).expanduser()) if candidate.startswith("~") else candidate
        resolved = shutil.which(expanded) if "/" not in expanded else expanded
        if not resolved:
            continue
        try:
            path = Path(resolved).resolve(strict=True)
            info = path.stat()
            if not stat.S_ISREG(info.st_mode) or not os.access(path, os.X_OK):
                continue
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            digest = None
            hash_status = "not_hashed_size_limit"
            if info.st_size <= MAX_HASH_BYTES:
                hasher = hashlib.sha256()
                with path.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        hasher.update(chunk)
                digest = hasher.hexdigest()
                hash_status = "sha256"
            records.append({
                "configured_candidate": candidate, "path": key,
                "size_bytes": info.st_size, "mtime_ns": info.st_mtime_ns,
                "device": info.st_dev, "inode": info.st_ino,
                "sha256": digest, "hash_status": hash_status,
                "version": None, "build_revision": None,
                "capabilities": {"qwen4_35b_a3b": "unknown", "ple": "unknown",
                                 "expert_offload": "unknown"},
                "evidence": "verified_fact",
                "limitations": ["Executable was not launched; version/build identity and model-specific capabilities remain unknown."],
            })
        except OSError:
            continue
    return records


def assess_artifact(artifact, disk, reserve_bytes=DEFAULT_DISK_RESERVE_BYTES):
    size = artifact.get("size_bytes")
    free = disk.get("free_bytes")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        status, reason = "unknown", "Artifact size is unavailable or invalid"
    elif not isinstance(free, int) or isinstance(free, bool) or free < 0:
        status, reason = "unknown", "Destination filesystem free space is unavailable"
    elif free - reserve_bytes < size:
        status, reason = "insufficient_headroom", "Artifact does not fit while preserving the configured disk reserve"
    else:
        status, reason = "disk_candidate", "Artifact fits observed free space after the configured disk reserve"
    return {
        "path": artifact.get("path"), "size_bytes": size,
        "disk_assessment": status, "disk_reason": reason,
        "disk_reserve_bytes": reserve_bytes, "evidence": "estimate" if status != "unknown" else "unknown",
        "memory_assessment": "unknown",
        "runtime_compatibility": "unknown",
        "reason_memory_unknown": "Artifact file size and active parameter count do not establish resident VRAM/RAM, KV cache, PLE, or expert placement.",
    }


def _quantization_from_path(path):
    """Return a conservative GGUF quantization label when encoded in the filename."""
    name = Path(path).name.lower()
    match = re.search(
        r"(?:^|[-_.])(q[2-8]_[a-z0-9]+(?:_[a-z0-9]+)*|iq[1-4]_[a-z0-9]+(?:_[a-z0-9]+)*)(?:-\d{5}-of-\d{5})?\.gguf$",
        name,
    )
    return match.group(1).upper() if match else None


def _auxiliary_role_from_path(path):
    """Identify known auxiliary GGUF artifacts by their explicit filename prefix."""
    name = Path(path).name.lower()
    if name.startswith("mtp-"):
        return "multi_token_prediction"
    if name.startswith("mmproj-"):
        return "multimodal_projection"
    return None


def assess_artifact_set(artifacts, disk, reserve_bytes=DEFAULT_DISK_RESERVE_BYTES):
    """Assess the combined storage requirement for every shard in a quantization set."""
    sizes = [item.get("size_bytes") for item in artifacts]
    complete = bool(artifacts) and all(
        isinstance(size, int) and not isinstance(size, bool) and size >= 0
        for size in sizes
    )
    total = sum(sizes) if complete else None
    free = disk.get("free_bytes")
    if not complete:
        status, reason = "unknown", "One or more shard sizes are unavailable"
    elif not isinstance(free, int) or isinstance(free, bool) or free < 0:
        status, reason = "unknown", "Destination filesystem free space is unavailable"
    elif free - reserve_bytes < total:
        status, reason = "insufficient_headroom", "Combined quantization shards do not fit while preserving the configured disk reserve"
    else:
        status, reason = "disk_candidate", "Observed GGUF files matching this filename quantization token fit after the configured disk reserve; set completeness is not established"
    return {
        "quantization": _quantization_from_path(artifacts[0].get("path", "")) if artifacts else None,
        "grouping_basis": "filename_quantization_token",
        "set_completeness": "unknown",
        "shard_count": len(artifacts), "shard_paths": [item.get("path") for item in artifacts],
        "total_size_bytes": total, "disk_assessment": status, "disk_reason": reason,
        "disk_reserve_bytes": reserve_bytes,
        "evidence": "estimate" if status != "unknown" else "unknown",
        "memory_assessment": "unknown", "runtime_compatibility": "unknown",
    }


def build_discovery_report(*, destination_path=DEFAULT_DESTINATION, hardware_sample=None,
                           repositories=DEFAULT_REPOSITORIES, request_json=None,
                           backend_candidates=None, disk_reserve_bytes=DEFAULT_DISK_RESERVE_BYTES,
                           backend_request_json=None, backend_repositories=BACKEND_REPOSITORIES,
                           now=None):
    """Build a read-only evidence report; network failures are represented, not hidden."""
    timestamp = now or datetime.now(timezone.utc).isoformat()
    disk = inspect_destination(destination_path)
    sample = hardware_sample if isinstance(hardware_sample, dict) else {}
    hardware = {
        "sampled_at": sample.get("sampled_at"),
        "gpu_name": sample.get("gpu_name"),
        "gpu_memory_total_mib": sample.get("gpu_memory_total_mib"),
        "gpu_memory_used_mib": sample.get("gpu_memory_used_mib"),
        "ram_total_bytes": sample.get("ram_total_bytes"),
        "ram_available_bytes": sample.get("ram_available_bytes"),
        "evidence": "observed_sample" if sample.get("sampled_at") else "unknown",
        "field_evidence": {
            key: ("verified_fact" if sample.get(key) is not None else "unknown")
            for key in ("gpu_name", "gpu_memory_total_mib", "gpu_memory_used_mib",
                        "ram_total_bytes", "ram_available_bytes")
        },
    }
    catalog = []
    for repository in repositories:
        try:
            catalog.append(fetch_repository_metadata(repository, request_json=request_json))
        except (OSError, urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            catalog.append({
                "repository": repository, "revision": None, "license": None,
                "artifacts": [], "status": "unavailable",
                "retrieved_at": timestamp, "error": str(exc)[:500],
                "evidence": "unknown",
            })
    candidates = []
    quantization_groups = {}
    auxiliary_gguf_artifacts = []
    unsupported_model_artifacts = []
    for repo in catalog:
        if repo.get("status") != "available":
            continue
        for artifact in repo.get("artifacts", []):
            path = artifact["path"]
            suffix = Path(path).suffix.lower()
            if suffix == ".gguf":
                role = _auxiliary_role_from_path(path)
                candidate = assess_artifact(artifact, disk, reserve_bytes=disk_reserve_bytes)
                candidate["repository"] = repo["repository"]
                candidate["revision"] = repo["revision"]
                candidate["role"] = role or "model_quantization_artifact"
                candidates.append(candidate)
                if role:
                    auxiliary = {
                        "repository": repo["repository"], "revision": repo["revision"],
                        "path": path, "size_bytes": artifact.get("size_bytes"),
                        "role": role, "disk_assessment": candidate["disk_assessment"],
                        "lfs_sha256": artifact.get("lfs_sha256"),
                    }
                    auxiliary_gguf_artifacts.append(auxiliary)
                    continue
                quantization = _quantization_from_path(path)
                if quantization:
                    key = (repo["repository"], repo["revision"], quantization)
                    quantization_groups.setdefault(key, []).append(artifact)
            elif suffix in {".safetensors", ".bin", ".pt", ".pth"}:
                unsupported_model_artifacts.append({
                    "repository": repo["repository"], "revision": repo["revision"],
                    "path": path, "format": suffix.lstrip("."),
                    "status": "not_supported_by_gguf_runtime_candidate_path",
                })
    quantization_sets = []
    for (repository, revision, _quantization), artifacts in sorted(quantization_groups.items()):
        item = assess_artifact_set(artifacts, disk, reserve_bytes=disk_reserve_bytes)
        item["repository"] = repository
        item["revision"] = revision
        quantization_sets.append(item)
    return {
        "schema_version": 1, "generated_at": timestamp,
        "mode": "read_only_discovery",
        "mutations_performed": False,
        "artifact_downloads_performed": False,
        "destination": disk, "hardware": hardware,
        "repositories": catalog, "backend_catalog": build_backend_release_catalog(
            repositories=backend_repositories,
            request_json=backend_request_json if backend_request_json is not None else request_json,
        ), "candidates": candidates,
        "quantization_sets": quantization_sets,
        "auxiliary_gguf_artifacts": auxiliary_gguf_artifacts,
        "unsupported_model_artifacts": unsupported_model_artifacts,
        "backends": inspect_backend_executables(backend_candidates),
        "deployment_conclusion": "not_yet_assessed",
        "global_unknowns": [
            "Exact Qwen4-35B-A3B support in each installed backend build.",
            "PLE execution and placement behavior.",
            "Expert placement/offload behavior and actual resident tensor distribution.",
            "Runtime buffers, allocator overhead, KV-cache allocation and usable context at target settings.",
            "Measured load stability, throughput, and quality on this machine.",
        ],
        "safety": {
            "downloads": False, "model_launches": False, "compiles": False,
            "installs": False, "existing_services_modified": False,
            "profiles_or_databases_modified": False, "destination_created": False,
        },
    }
