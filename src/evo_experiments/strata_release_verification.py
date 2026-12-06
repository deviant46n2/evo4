"""Side-effect-free verification of Strata's signed feed and Q4 Lite engine archive."""
from __future__ import annotations
import base64, hashlib, io, json, re, tarfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit, unquote, urljoin
from typing import Any
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

STRATA_REPOSITORY = "Niko1221/Strata"
STRATA_FEED_KEY_ID = "5d1bc23abbeffd0d"
STRATA_FEED_PUBLIC_KEY_B64 = "KjnXZB0T1r3dmBNot8h+c4rTicRtllg1LH9fUlTw4ZY="
STRATA_SHAPE = "q4_lite"
STRATA_COMPONENT_ID = "strata-q4-lite"
STRATA_PLATFORM = "linux-x86_64"
STRATA_BACKEND = "cuda"
MAX_FEED_BYTES = 8 * 1024 * 1024
MAX_SIGNATURE_BYTES = 16 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_ARCHIVE_BYTES = 12 * 1024 ** 3
MAX_ARCHIVE_CONTENT_BYTES = 20 * 1024 ** 3
MAX_ARCHIVE_MEMBERS = 100_000
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+(?:\.\d+)?$")


class StrataVerificationError(ValueError):
    """A Strata feed or engine archive failed an explicit trust or integrity check."""


def _trusted_keys(keys=None):
    if keys is not None:
        normalized = {}
        for key_id, public in keys.items():
            if not isinstance(key_id, str) or not re.fullmatch(r"[0-9a-f]{16}", key_id):
                raise StrataVerificationError("Trusted key id is malformed")
            if not isinstance(public, bytes) or len(public) != 32:
                raise StrataVerificationError("Trusted Ed25519 public key must be 32 bytes")
            if hashlib.sha256(public).digest()[:8].hex() != key_id:
                raise StrataVerificationError("Trusted key id does not match its public key")
            normalized[key_id] = public
        return normalized
    public = base64.b64decode(STRATA_FEED_PUBLIC_KEY_B64, validate=True)
    if len(public) != 32 or hashlib.sha256(public).digest()[:8].hex() != STRATA_FEED_KEY_ID:
        raise RuntimeError("Pinned Strata signing key failed its consistency check")
    return {STRATA_FEED_KEY_ID: public}


def _verify_ed25519(payload: bytes, signature_bytes: bytes, trusted_keys=None) -> str:
    if not isinstance(payload, bytes) or not payload or len(payload) > MAX_FEED_BYTES:
        raise StrataVerificationError("Signed document is missing or exceeds the size limit")
    if not isinstance(signature_bytes, bytes) or not signature_bytes or len(signature_bytes) > MAX_SIGNATURE_BYTES:
        raise StrataVerificationError("Signature document is missing or exceeds the size limit")
    try:
        signature = json.loads(signature_bytes.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        raise StrataVerificationError("Detached signature is not valid JSON") from None
    if not isinstance(signature, dict) or signature.get("alg") != "ed25519":
        raise StrataVerificationError("Detached signature must declare Ed25519")
    key_id = signature.get("key_id")
    public = _trusted_keys(trusted_keys).get(key_id) if isinstance(key_id, str) else None
    if public is None:
        raise StrataVerificationError("Signature was made by an untrusted Strata signing key")
    try:
        raw = base64.b64decode(signature.get("value", ""), validate=True)
    except (ValueError, TypeError):
        raise StrataVerificationError("Signature value is not valid base64") from None
    if len(raw) != 64:
        raise StrataVerificationError("Ed25519 signature must be exactly 64 bytes")
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(raw, payload)
    except (InvalidSignature, ValueError):
        raise StrataVerificationError("Ed25519 signature does not match the exact document bytes") from None
    return key_id


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise StrataVerificationError(f"Signed feed has no valid {field}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise StrataVerificationError(f"Signed feed has an invalid {field}") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def verify_strata_feed(payload: bytes, signature_bytes: bytes, *, now=None,
                       minimum_sequence=None, trusted_keys=None, source_url=None) -> dict[str, Any]:
    """Verify exact feed bytes, channel, expiry, and optional persisted anti-rollback sequence."""
    key_id = _verify_ed25519(payload, signature_bytes, trusted_keys)
    try:
        document = json.loads(payload.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        raise StrataVerificationError("Signed feed is not valid UTF-8 JSON") from None
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise StrataVerificationError("Unsupported Strata feed schema")
    if document.get("feed") != "strata-updates" or document.get("channel") != "stable":
        raise StrataVerificationError("Feed is not the expected stable Strata update feed")
    sequence = document.get("sequence")
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
        raise StrataVerificationError("Feed sequence is invalid")
    if minimum_sequence is not None:
        if isinstance(minimum_sequence, bool) or not isinstance(minimum_sequence, int) or minimum_sequence < 0:
            raise StrataVerificationError("Persisted minimum feed sequence is invalid")
        if sequence < minimum_sequence:
            raise StrataVerificationError("Feed sequence is older than the last accepted sequence")
    generated = _timestamp(document.get("generated_at"), "generated_at")
    expires = _timestamp(document["expires_at"], "expires_at") if document.get("expires_at") is not None else None
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    current = current.astimezone(timezone.utc)
    if generated > current.replace(microsecond=0):
        raise StrataVerificationError("Feed generation time is in the future")
    if expires is not None and expires <= current:
        raise StrataVerificationError("Signed feed has expired")
    if expires is not None and expires <= generated:
        raise StrataVerificationError("Feed expiry must be later than its generation time")
    if source_url is not None:
        parsed_source = urlsplit(source_url)
        source_path = unquote(parsed_source.path)
        if (parsed_source.scheme != "https" or parsed_source.netloc.lower() != "github.com"
                or parsed_source.username or parsed_source.password or parsed_source.port is not None
                or parsed_source.query or parsed_source.fragment
                or not source_path.startswith(f"/{STRATA_REPOSITORY}/releases/download/")
                or PurePosixPath(source_path).name not in ("strata-feed.json", "strata-feed-linux-aarch64.json")
                or any(part in ("", ".", "..") for part in source_path.split("/")[1:])):
            raise StrataVerificationError("Feed source URL is not an approved Strata release feed")
    return {"verified": True, "key_id": key_id, "sequence": sequence, "channel": "stable",
            "generated_at": generated.isoformat(), "expires_at": expires.isoformat() if expires else None,
            "payload_sha256": hashlib.sha256(payload).hexdigest(), "source_url": source_url,
            "document": document}


def _release_asset_url(value, expected_name, release_source_url=None):
    if not isinstance(value, str) or not value or "\\\\" in value:
        raise StrataVerificationError("Engine package URL is not a valid Strata release reference")
    if value.startswith("https://"):
        resolved = value
    else:
        if (not isinstance(release_source_url, str) or not release_source_url.startswith("https://github.com/")
                or value.startswith("/") or any(part in ("", ".", "..") for part in value.split("/"))):
            raise StrataVerificationError("Relative package URL has no trusted release base or contains traversal")
        resolved = urljoin(release_source_url.rsplit("/", 1)[0] + "/", value)
    parsed = urlsplit(resolved)
    path = unquote(parsed.path)
    prefix = f"/{STRATA_REPOSITORY}/releases/download/"
    if (parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or parsed.username
            or parsed.password or parsed.port is not None):
        raise StrataVerificationError("Engine package URL must use the approved HTTPS Strata release host")
    if (parsed.query or parsed.fragment or not path.startswith(prefix) or "\\\\" in path
            or any(part in ("", ".", "..") for part in path.split("/")[1:])):
        raise StrataVerificationError("Engine package URL escapes the Strata GitHub release path")
    if path.rsplit("/", 1)[-1] != expected_name or not expected_name or "/" in expected_name or "\\\\" in expected_name:
        raise StrataVerificationError("Engine package URL does not match its signed asset name")
    return resolved

def select_q4_lite_packages(verified_feed: dict[str, Any]) -> dict[str, Any]:
    """Select the unique signed Linux CUDA q4_lite engine and Control packages."""
    if not isinstance(verified_feed, dict) or verified_feed.get("verified") is not True:
        raise StrataVerificationError("A successfully verified Strata feed is required")
    document = verified_feed.get("document")
    if not isinstance(document, dict):
        raise StrataVerificationError("Verified feed document is missing")
    member = document.get("shape_engines")
    packages = member.get("packages") if isinstance(member, dict) else None
    if not isinstance(packages, list):
        raise StrataVerificationError("Signed feed has no shape_engines package list")
    matches = [p for p in packages if isinstance(p, dict) and p.get("shape") == STRATA_SHAPE
               and p.get("platform") == STRATA_PLATFORM and p.get("backend") == STRATA_BACKEND]
    if len(matches) != 1:
        raise StrataVerificationError("Signed feed must contain exactly one Linux x86-64 CUDA q4_lite engine")
    engine = matches[0]
    version = engine.get("version")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise StrataVerificationError("Signed q4_lite engine version is invalid")
    url = engine.get("url")
    name = url.rsplit("/", 1)[-1] if isinstance(url, str) else ""
    engine_format = engine.get("format")
    if engine_format != "tar.gz":
        raise StrataVerificationError("Q4 Lite engine archive format is not supported by this verifier")
    resolved_engine_url = _release_asset_url(url, name, verified_feed.get("source_url"))
    size, installed = engine.get("size"), engine.get("installed_bytes")
    if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in (size, installed)):
        raise StrataVerificationError("Signed q4_lite package sizes are invalid")
    archive_hash, manifest_hash = engine.get("sha256"), engine.get("manifest_sha256")
    if not isinstance(archive_hash, str) or not _HEX64.fullmatch(archive_hash):
        raise StrataVerificationError("Signed q4_lite archive SHA-256 is invalid")
    if not isinstance(manifest_hash, str) or not _HEX64.fullmatch(manifest_hash):
        raise StrataVerificationError("Signed q4_lite manifest SHA-256 is invalid")
    archs, driver = engine.get("archs"), engine.get("min_driver")
    if not isinstance(archs, list) or not archs or not all(isinstance(a, str) and a for a in archs):
        raise StrataVerificationError("Signed q4_lite package has no valid GPU architecture list")
    if not isinstance(driver, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in driver.items()):
        raise StrataVerificationError("Signed q4_lite package has invalid minimum-driver metadata")
    control_member = document.get("control")
    control_packages = control_member.get("packages") if isinstance(control_member, dict) else None
    control_version = control_member.get("version") if isinstance(control_member, dict) else None
    if not isinstance(control_packages, list) or not isinstance(control_version, str) or not _VERSION.fullmatch(control_version):
        raise StrataVerificationError("Signed feed has no valid Control package list")
    controls = [p for p in control_packages if isinstance(p, dict) and p.get("platform") == STRATA_PLATFORM]
    if len(controls) != 1:
        raise StrataVerificationError("Signed feed must contain exactly one Linux x86-64 Control package")
    control = controls[0]
    control_url = control.get("url")
    control_name = control_url.rsplit("/", 1)[-1] if isinstance(control_url, str) else ""
    control_format = control.get("format")
    if control_format != "tar.gz":
        raise StrataVerificationError("Linux Control archive format is not supported by this verifier")
    resolved_control_url = _release_asset_url(control_url, control_name, verified_feed.get("source_url"))
    if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0
           for v in (control.get("size"), control.get("installed_bytes"))):
        raise StrataVerificationError("Signed Control package sizes are invalid")
    if not isinstance(control.get("sha256"), str) or not _HEX64.fullmatch(control["sha256"]):
        raise StrataVerificationError("Signed Control package SHA-256 is invalid")
    return {
        "feed_sequence": verified_feed["sequence"], "feed_key_id": verified_feed["key_id"],
        "engine": {"component_id": STRATA_COMPONENT_ID, "shape": STRATA_SHAPE, "version": version,
                   "platform": STRATA_PLATFORM, "backend": STRATA_BACKEND, "format": engine_format, "url": resolved_engine_url, "asset_name": name,
                   "size_bytes": size, "sha256": archive_hash, "manifest_sha256": manifest_hash,
                   "installed_bytes": installed, "archs": list(archs), "min_driver": dict(driver),
                   "min_runtime": engine.get("min_runtime"), "build_id": engine.get("build_id")},
        "control": {"version": control_version, "platform": STRATA_PLATFORM, "format": control_format, "url": resolved_control_url,
                    "asset_name": control_name, "size_bytes": control["size"], "sha256": control["sha256"],
                    "installed_bytes": control["installed_bytes"]},
        "archive_verified": False, "installable": False, "activation_performed": False}


def _safe_archive_path(name):
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        raise StrataVerificationError("Engine archive contains an invalid path")
    if name.startswith("/") or any(part in ("", ".", "..") for part in name.split("/")):
        raise StrataVerificationError("Engine archive contains an absolute or traversing path")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise StrataVerificationError("Engine archive contains an absolute or traversing path")
    return path.as_posix()


def _verify_manifest_signature(manifest, trusted_keys):
    signature = manifest.get("signature")
    if not isinstance(signature, dict):
        raise StrataVerificationError("Engine component manifest is unsigned")
    body = {key: value for key, value in manifest.items() if key != "signature"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return _verify_ed25519(canonical, json.dumps(signature).encode("utf-8"), trusted_keys)


def verify_q4_lite_engine_archive(archive_source, package: dict[str, Any], *, trusted_keys=None) -> dict[str, Any]:
    """Verify a downloaded archive path or bytes, without extracting or installing it."""
    if not isinstance(package, dict) or package.get("component_id") not in (None, STRATA_COMPONENT_ID):
        raise StrataVerificationError("Expected a signed Strata Q4 Lite package record")
    if package.get("format", "tar.gz") != "tar.gz":
        raise StrataVerificationError("Only the signed tar.gz Q4 Lite archive format is supported")
    if isinstance(archive_source, bytes):
        archive_size = len(archive_source)
        fileobj = io.BytesIO(archive_source)
        archive_name = None
    elif isinstance(archive_source, (str, Path)):
        archive_path = Path(archive_source)
        try:
            archive_size = archive_path.stat().st_size
            fileobj = archive_path.open("rb")
            archive_name = archive_path
        except OSError:
            raise StrataVerificationError("Engine archive file cannot be read") from None
    else:
        raise StrataVerificationError("Engine archive source must be bytes or a local file path")
    if archive_size <= 0 or archive_size > MAX_ARCHIVE_BYTES:
        raise StrataVerificationError("Engine archive is empty or exceeds the archive-size limit")
    if archive_size != package.get("size_bytes"):
        fileobj.close()
        raise StrataVerificationError("Engine archive size does not match the signed feed")
    installed_limit = package.get("installed_bytes")
    if (isinstance(installed_limit, bool) or not isinstance(installed_limit, int)
            or installed_limit <= 0 or installed_limit > MAX_ARCHIVE_CONTENT_BYTES):
        fileobj.close()
        raise StrataVerificationError("Signed engine installed-size limit is invalid")
    digest = hashlib.sha256()
    try:
        for chunk in iter(lambda: fileobj.read(1024 * 1024), b""):
            digest.update(chunk)
        archive_hash = digest.hexdigest()
        fileobj.seek(0)
        archive = tarfile.open(fileobj=fileobj, mode="r:gz")
    except (tarfile.TarError, OSError):
        raise StrataVerificationError("Q4 Lite engine archive is not a valid gzip TAR") from None
    if archive_hash != package.get("sha256"):
        archive.close()
        raise StrataVerificationError("Engine archive SHA-256 does not match the signed feed")
    with archive:
        members = []
        for member in archive:
            members.append(member)
            if len(members) > MAX_ARCHIVE_MEMBERS:
                raise StrataVerificationError("Engine archive contains too many members")
        entries, archive_total = {}, 0
        for member in members:
            name = _safe_archive_path(member.name.rstrip("/")) if member.name.rstrip("/") else ""
            if not name:
                continue
            if name in entries:
                raise StrataVerificationError("Engine archive contains duplicate member paths")
            if not (member.isfile() or member.isdir()):
                raise StrataVerificationError("Engine archive contains a link or special file")
            if member.isfile():
                if member.size < 0:
                    raise StrataVerificationError("Engine archive contains an invalid file size")
                archive_total += member.size
                if archive_total > MAX_ARCHIVE_CONTENT_BYTES:
                    raise StrataVerificationError("Engine archive exceeds the global expanded-size limit")
            entries[name] = member
        manifest_names = [n for n in entries if PurePosixPath(n).name == "engine-component.json"]
        if len(manifest_names) != 1:
            raise StrataVerificationError("Engine archive must contain exactly one engine-component.json")
        manifest_member = entries[manifest_names[0]]
        if not manifest_member.isfile() or manifest_member.size > MAX_MANIFEST_BYTES:
            raise StrataVerificationError("Engine component manifest is not a bounded regular file")
        stream = archive.extractfile(manifest_member)
        if stream is None:
            raise StrataVerificationError("Engine component manifest could not be read")
        with stream:
            manifest_bytes = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(manifest_bytes) != manifest_member.size or len(manifest_bytes) > MAX_MANIFEST_BYTES:
            raise StrataVerificationError("Engine component manifest is truncated or oversized")
        if hashlib.sha256(manifest_bytes).hexdigest() != package.get("manifest_sha256"):
            raise StrataVerificationError("Engine component manifest hash does not match the signed feed")
        try:
            manifest = json.loads(manifest_bytes.decode("utf-8-sig"))
        except (UnicodeError, ValueError):
            raise StrataVerificationError("Engine component manifest is not valid JSON") from None
        if not isinstance(manifest, dict) or manifest.get("schema_version") not in (1, 2):
            raise StrataVerificationError("Engine component manifest schema is unsupported")
        if (manifest.get("id") != STRATA_COMPONENT_ID or manifest.get("name", STRATA_COMPONENT_ID) != STRATA_COMPONENT_ID
                or manifest.get("shape") != STRATA_SHAPE or manifest.get("platform") != STRATA_PLATFORM
                or manifest.get("backend") != STRATA_BACKEND or manifest.get("version") != package.get("version")
                or manifest.get("archs") != package.get("archs")
                or manifest.get("min_driver") != package.get("min_driver")
                or manifest.get("min_runtime") != package.get("min_runtime")
                or manifest.get("build_id") != package.get("build_id")):
            raise StrataVerificationError("Engine component manifest identity does not match signed Q4 Lite package")
        key_id = _verify_manifest_signature(manifest, trusted_keys)
        raw_files = manifest.get("files")
        if not isinstance(raw_files, list) or not raw_files:
            raise StrataVerificationError("Engine component manifest has no file inventory")
        expected = {}
        for row in raw_files:
            if not isinstance(row, dict):
                raise StrataVerificationError("Engine component manifest file entry is malformed")
            path, digest, size = _safe_archive_path(row.get("path")), row.get("sha256"), row.get("bytes")
            if not isinstance(digest, str) or not _HEX64.fullmatch(digest):
                raise StrataVerificationError("Engine component manifest has an invalid file SHA-256")
            if isinstance(size, bool) or not isinstance(size, int) or size < 0 or path in expected:
                raise StrataVerificationError("Engine component manifest has an invalid or duplicate file entry")
            expected[path] = (digest, size)
        # Strata's packer archives the component folder at its root. Accept one common wrapper
        # directory for transport, but refuse payload files outside that wrapper.
        root_prefix = manifest_names[0].rsplit("/", 1)[0] + "/" if "/" in manifest_names[0] else ""
        payload_names = [n for n, item in entries.items() if item.isfile() and n != manifest_names[0]]
        if root_prefix and any(not n.startswith(root_prefix) for n in payload_names):
            raise StrataVerificationError("Engine archive has unlisted files outside its component root")
        normalized_entries = {n[len(root_prefix):] if root_prefix else n: item
                              for n, item in entries.items() if item.isfile() and n != manifest_names[0]}
        if set(normalized_entries) != set(expected):
            raise StrataVerificationError("Engine archive files do not exactly match the signed component inventory")
        payload_total = sum(
            member.size for name, member in entries.items()
            if member.isfile() and name != manifest_names[0]
        )
        if payload_total > installed_limit:
            raise StrataVerificationError("Engine payload exceeds the signed installed-size limit")
        if sum(size for _, size in expected.values()) > installed_limit:
            raise StrataVerificationError("Signed component inventory exceeds the feed installed-size limit")
        for path, (digest, size) in expected.items():
            member = normalized_entries[path]
            if member.size != size:
                raise StrataVerificationError(f"Engine archive file size mismatch: {path}")
            stream = archive.extractfile(member)
            if stream is None:
                raise StrataVerificationError(f"Engine archive file could not be read: {path}")
            hasher, count = hashlib.sha256(), 0
            with stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    hasher.update(chunk)
                    count += len(chunk)
            if count != size or hasher.hexdigest() != digest:
                raise StrataVerificationError(f"Engine archive file integrity mismatch: {path}")
        entrypoint = manifest.get("entrypoint")
        if not isinstance(entrypoint, str) or _safe_archive_path(entrypoint) not in expected:
            raise StrataVerificationError("Engine component entrypoint is not in the signed file inventory")
        if not (normalized_entries[entrypoint].mode & 0o111):
            raise StrataVerificationError("Engine component entrypoint is not marked executable in the archive")
        return {"verified": True, "feed_archive_sha256": archive_hash,
                "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(), "manifest_key_id": key_id,
                "component_id": STRATA_COMPONENT_ID, "shape": STRATA_SHAPE, "version": manifest["version"],
                "entrypoint": entrypoint, "file_count": len(expected),
                "verified_payload_bytes": sum(size for _, size in expected.values()),
                "archive_extracted": False, "installed": False, "activated": False}
