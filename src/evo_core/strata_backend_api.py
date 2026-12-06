"""Read-only Strata signed-bundle preview for the backend installation workflow.

This endpoint authenticates the publisher feed and selects the exact engine and
Control packages. It deliberately stops before archive acquisition, installation,
execution, or runtime activation.
"""
from __future__ import annotations

import urllib.request
from typing import Any

from fastapi import APIRouter, HTTPException

from evo_experiments.model_discovery import build_backend_release_catalog
from evo_experiments.strata_release_verification import (
    MAX_FEED_BYTES,
    MAX_SIGNATURE_BYTES,
    STRATA_REPOSITORY,
    StrataVerificationError,
    select_q4_lite_packages,
    verify_strata_feed,
)

# GitHub's release asset redirector is the only additional download origin.
_RELEASE_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class _StrataAssetRedirectPolicy(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        from urllib.parse import urlsplit

        original = urlsplit(request.full_url)
        target = urlsplit(new_url)
        if ((target.hostname or "").lower() == "github.com" and target.path != original.path):
            raise StrataVerificationError("Strata asset redirect changed the authenticated GitHub release path")
        _validate_asset_url(new_url, allow_redirect=True)
        return super().redirect_request(request, response, code, message, headers, new_url)


def _validate_asset_url(url: str, *, expected_path: str | None = None, allow_redirect: bool = False):
    from urllib.parse import unquote, urlsplit

    try:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").lower()
        port = parsed.port
        path = unquote(parsed.path)
    except (TypeError, ValueError):
        raise StrataVerificationError("Strata release asset URL is malformed") from None
    hosts = _RELEASE_HOSTS if allow_redirect else {"github.com"}
    if (parsed.scheme != "https" or hostname not in hosts or parsed.username or parsed.password
            or port is not None or parsed.fragment or not path.startswith("/")
            or "\\\\" in path or "\\x00" in path
            or any(part in ("", ".", "..") for part in path.split("/")[1:])):
        raise StrataVerificationError("Strata release asset URL is outside the approved HTTPS origin")
    if not allow_redirect and parsed.query:
        raise StrataVerificationError("Strata release asset URL must not contain a query")
    if expected_path is not None and path != expected_path:
        raise StrataVerificationError("Strata release asset URL does not match the selected release asset")
    return parsed


def _read_release_asset(asset: dict[str, Any], *, repository: str, tag: str, maximum: int,
                        opener_factory=None) -> bytes:
    name = asset.get("name")
    url = asset.get("download_url")
    size = asset.get("size_bytes")
    if (not isinstance(name, str) or not name or "/" in name or "\\\\" in name
            or isinstance(size, bool) or not isinstance(size, int) or size <= 0 or size > maximum
            or not isinstance(url, str)):
        raise StrataVerificationError("Strata signed-feed asset metadata is invalid or exceeds its size limit")
    expected_path = f"/{repository}/releases/download/{tag}/{name}"
    _validate_asset_url(url, expected_path=expected_path)
    request = urllib.request.Request(
        url, headers={"Accept": "application/octet-stream", "User-Agent": "Evo-Strata-Preview/1.0"}
    )
    opener = (opener_factory or (lambda: urllib.request.build_opener(_StrataAssetRedirectPolicy())))()
    try:
        with opener.open(request, timeout=15) as response:
            from urllib.parse import urlsplit
            final_url = response.geturl()
            final_host = (urlsplit(final_url).hostname or "").lower()
            _validate_asset_url(
                final_url, allow_redirect=True,
                expected_path=expected_path if final_host == "github.com" else None,
            )
            declared = response.headers.get("Content-Length")
            if declared is not None and int(declared) != size:
                raise StrataVerificationError("Strata signed-feed asset size changed since release metadata")
            payload = response.read(maximum + 1)
    except StrataVerificationError:
        raise
    except (OSError, TimeoutError, ValueError) as exc:
        raise StrataVerificationError("Unable to retrieve the Strata signed-feed asset: " + str(exc)[:240]) from exc
    if len(payload) != size or len(payload) > maximum:
        raise StrataVerificationError("Strata signed-feed asset size does not match release metadata")
    return payload


def _latest_signed_feed_release(catalog: list[dict[str, Any]]) -> dict[str, Any]:
    source = next(
        (item for item in catalog if item.get("repository") == STRATA_REPOSITORY
         and item.get("status") == "available"),
        None,
    )
    if source is None:
        raise StrataVerificationError("Strata release catalog is unavailable")
    candidates = []
    for release in source.get("releases", []):
        if not isinstance(release, dict) or release.get("draft") is True or release.get("prerelease") is True:
            continue
        assets = release.get("assets")
        if not isinstance(assets, list):
            continue
        feeds = [item for item in assets if isinstance(item, dict) and item.get("name") == "strata-feed.json"]
        signatures = [item for item in assets if isinstance(item, dict) and item.get("name") == "strata-feed.json.sig"]
        if len(feeds) == 1 and len(signatures) == 1:
            tag = release.get("tag")
            if isinstance(tag, str) and tag:
                candidates.append((str(release.get("published_at") or ""), tag, feeds[0], signatures[0]))
    if not candidates:
        raise StrataVerificationError("No stable Strata release contains one unambiguous signed feed pair")
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    published_at, tag, feed_asset, signature_asset = candidates[0]
    return {
        "tag": tag, "published_at": published_at,
        "feed_asset": feed_asset, "signature_asset": signature_asset,
    }


def verify_strata_bundle_preview(*, catalog: list[dict[str, Any]] | None = None,
                                 fetch_asset=None, trusted_keys=None, now=None) -> dict[str, Any]:
    """Authenticate the latest stable feed and return a non-installable package preview."""
    if catalog is None:
        catalog = build_backend_release_catalog(repositories=(STRATA_REPOSITORY,))
    release = _latest_signed_feed_release(catalog)
    read_asset = fetch_asset or _read_release_asset
    feed_url = release["feed_asset"].get("download_url")
    feed_bytes = read_asset(
        release["feed_asset"], repository=STRATA_REPOSITORY, tag=release["tag"],
        maximum=MAX_FEED_BYTES,
    )
    signature_bytes = read_asset(
        release["signature_asset"], repository=STRATA_REPOSITORY, tag=release["tag"],
        maximum=MAX_SIGNATURE_BYTES,
    )
    verified = verify_strata_feed(
        feed_bytes, signature_bytes, source_url=feed_url, trusted_keys=trusted_keys, now=now,
    )
    packages = select_q4_lite_packages(verified)
    return {
        "schema_version": 1,
        "status": "signed_bundle_verified",
        "backend_id": "strata",
        "feed": {
            "release_tag": release["tag"],
            "published_at": release["published_at"],
            "sequence": verified["sequence"],
            "key_id": verified["key_id"],
            "payload_sha256": verified["payload_sha256"],
            "source_url": feed_url,
            "expires_at": verified["expires_at"],
        },
        "engine": packages["engine"],
        "control": packages["control"],
        "evidence_level": "publisher_signature_and_signed_package_metadata",
        "archive_downloaded": False,
        "archive_verified": False,
        "installed": False,
        "binary_executed": False,
        "runtime_activated": False,
        "installation_authorized": False,
        "limitations": [
            "The engine archive and embedded component manifest have not yet been downloaded or verified.",
            "The Control archive has not yet been downloaded or verified.",
            "No persistent feed anti-rollback sequence has been recorded by this preview.",
            "No local GPU compatibility or runtime inference has been established.",
        ],
    }


def build_strata_backend_router() -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/hardware/backend-installations/strata-preview")
    def strata_signed_bundle_preview():
        try:
            return verify_strata_bundle_preview()
        except (StrataVerificationError, OSError, TimeoutError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)[:500]) from exc

    return router
