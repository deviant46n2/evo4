import base64
import hashlib
import json
import unittest
from datetime import datetime, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from evo_core.strata_backend_api import verify_strata_bundle_preview
from evo_core.backend_install_api import build_backend_install_router
import sqlite3
import threading
from unittest.mock import patch
from evo_experiments.strata_release_verification import STRATA_REPOSITORY


def _signed_feed():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    key_id = hashlib.sha256(public).digest()[:8].hex()
    engine_url = "https://github.com/Niko1221/Strata/releases/download/v-test/engine.tar.gz"
    control_url = "https://github.com/Niko1221/Strata/releases/download/v-test/control.tar.gz"
    document = {
        "schema_version": 1,
        "feed": "strata-updates",
        "channel": "stable",
        "sequence": 12,
        "generated_at": "2026-12-06T00:00:00Z",
        "expires_at": None,
        "control": {
            "version": "0.1.75.0",
            "packages": [{
                "platform": "linux-x86_64", "format": "tar.gz",
                "url": control_url, "size": 100, "sha256": "a" * 64,
                "installed_bytes": 200,
            }],
        },
        "shape_engines": {
            "packages": [{
                "shape": "q4_lite", "version": "0.1.75.1",
                "platform": "linux-x86_64", "backend": "cuda",
                "format": "tar.gz", "url": engine_url, "size": 200,
                "sha256": "b" * 64, "manifest_sha256": "c" * 64,
                "installed_bytes": 300, "archs": ["sm_120"],
                "min_driver": {"nvidia": "580.65"},
                "min_runtime": None, "build_id": None,
            }],
        },
    }
    payload = json.dumps(document, separators=(",", ":")).encode()
    signature = json.dumps({
        "alg": "ed25519", "key_id": key_id,
        "value": base64.b64encode(private.sign(payload)).decode(),
    }).encode()
    return payload, signature, {key_id: public}


def _catalog():
    return [{
        "repository": STRATA_REPOSITORY,
        "status": "available",
        "releases": [{
            "tag": "v-test", "published_at": "2026-12-06T01:00:00Z",
            "draft": False, "prerelease": False,
            "assets": [{
                "name": "strata-feed.json", "size_bytes": 512,
                "download_url": "https://github.com/Niko1221/Strata/releases/download/v-test/strata-feed.json",
            }, {
                "name": "strata-feed.json.sig", "size_bytes": 128,
                "download_url": "https://github.com/Niko1221/Strata/releases/download/v-test/strata-feed.json.sig",
            }],
        }],
    }]


class StrataBackendPreviewTests(unittest.TestCase):
    def setUp(self):
        self.payload, self.signature, self.keys = _signed_feed()
        self.assets = {
            "strata-feed.json": self.payload,
            "strata-feed.json.sig": self.signature,
        }

    def fetch_asset(self, asset, **kwargs):
        return self.assets[asset["name"]]

    def test_preview_authenticates_feed_and_selects_engine_and_control_without_installing(self):
        result = verify_strata_bundle_preview(
            catalog=_catalog(), fetch_asset=self.fetch_asset, trusted_keys=self.keys,
            now=datetime(2026, 12, 6, 2, tzinfo=timezone.utc),
        )
        self.assertEqual(result["status"], "signed_bundle_verified")
        self.assertEqual(result["backend_id"], "strata")
        self.assertEqual(result["feed"]["sequence"], 12)
        self.assertEqual(result["engine"]["component_id"], "strata-q4-lite")
        self.assertEqual(result["engine"]["shape"], "q4_lite")
        self.assertEqual(result["control"]["version"], "0.1.75.0")
        self.assertFalse(result["archive_downloaded"])
        self.assertFalse(result["archive_verified"])
        self.assertFalse(result["installed"])
        self.assertFalse(result["binary_executed"])
        self.assertFalse(result["runtime_activated"])
        self.assertFalse(result["installation_authorized"])

    def test_preview_refuses_invalid_feed_signature(self):
        self.assets["strata-feed.json.sig"] = b'{"alg":"ed25519","key_id":"0000000000000000","value":"AA=="}'
        with self.assertRaisesRegex(ValueError, "untrusted"):
            verify_strata_bundle_preview(
                catalog=_catalog(), fetch_asset=self.fetch_asset, trusted_keys=self.keys,
                now=datetime(2026, 12, 6, 2, tzinfo=timezone.utc),
            )

    def test_preview_requires_unambiguous_stable_feed_and_signature_pair(self):
        catalog = _catalog()
        catalog[0]["releases"][0]["assets"].append(dict(catalog[0]["releases"][0]["assets"][0]))
        with self.assertRaisesRegex(ValueError, "unambiguous"):
            verify_strata_bundle_preview(
                catalog=catalog, fetch_asset=self.fetch_asset, trusted_keys=self.keys,
                now=datetime(2026, 12, 6, 2, tzinfo=timezone.utc),
            )


    def _find_route(self, router, path):
        for route in router.routes:
            if getattr(route, "path", None) == path:
                return route
            original = getattr(route, "original_router", None)
            if original is not None:
                found = self._find_route(original, path)
                if found is not None:
                    return found
        return None

    def test_backend_install_router_exposes_preview_without_creating_install_job(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        router = build_backend_install_router(db, threading.RLock())
        route = self._find_route(router, "/api/v1/hardware/backend-installations/strata-preview")
        self.assertIsNotNone(route)
        self.assertTrue(callable(route.endpoint))
        with patch("evo_core.strata_backend_api.verify_strata_bundle_preview", return_value={
            "status": "signed_bundle_verified", "installation_authorized": False,
        }):
            result = route.endpoint()
        self.assertEqual(result["status"], "signed_bundle_verified")
        self.assertFalse(result["installation_authorized"])
        count = db.execute("SELECT COUNT(*) FROM backend_install_jobs").fetchone()[0]
        self.assertEqual(count, 0)
        db.close()

    def test_preview_rejects_feed_expiry(self):
        document = json.loads(self.payload)
        document["expires_at"] = "2026-12-06T01:30:00Z"
        self.payload = json.dumps(document, separators=(",", ":")).encode()
        private = Ed25519PrivateKey.generate()
        public = private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        key_id = hashlib.sha256(public).digest()[:8].hex()
        self.keys = {key_id: public}
        self.assets["strata-feed.json"] = self.payload
        self.assets["strata-feed.json.sig"] = json.dumps({
            "alg": "ed25519", "key_id": key_id,
            "value": base64.b64encode(private.sign(self.payload)).decode(),
        }).encode()
        with self.assertRaisesRegex(ValueError, "expired"):
            verify_strata_bundle_preview(
                catalog=_catalog(), fetch_asset=self.fetch_asset, trusted_keys=self.keys,
                now=datetime(2026, 12, 6, 2, tzinfo=timezone.utc),
            )


if __name__ == "__main__":
    unittest.main()
