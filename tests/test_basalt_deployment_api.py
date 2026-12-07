import io
import json
import sqlite3
import tarfile
import tempfile
import threading
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi import FastAPI

from evo_core.backend_install_api import build_backend_install_router
from evo_core.basalt_deployment_api import (
    _MODEL_FILE, _MODEL_REVISION, _MODEL_SHA256, _MODEL_SIZE,
    _BACKEND_SHA256, _BACKEND_SIZE, _safe_url, _safe_extract,
    _hf_model_manifest, build_basalt_deployment_router, _REPO,
)
from evo_experiments.acquisition_workflow import initialize_acquisition_store
from evo_experiments.model_discovery import (
    _installed_backend_candidates, inspect_backend_executables,
)


class _Response:
    def __init__(self, payload, url):
        self.payload = payload
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def geturl(self):
        return self.url

    def read(self, size=-1):
        return self.payload[:size]


class _Opener:
    def __init__(self, response):
        self.response = response

    def open(self, request, timeout=0):
        return self.response


class BasaltDeploymentTests(unittest.TestCase):
    def test_pinned_release_and_model_identity_are_explicit(self):
        self.assertEqual(_BACKEND_SIZE, 115_873_872)
        self.assertEqual(len(_BACKEND_SHA256), 64)
        self.assertEqual(_MODEL_FILE, "Qwen4-35B-A3B-NVFP4.basalt")
        self.assertEqual(_MODEL_REVISION, "6c7102b3")
        self.assertEqual(_MODEL_SIZE, 34_384_266_479)
        self.assertEqual(_MODEL_SHA256, "bf3508be2b110236fe6142182821ef774a7dce3fa18f0c5dc94cd7c49d2531fb")

    def test_download_url_allowlist_rejects_non_https_and_untrusted_hosts(self):
        with self.assertRaises(ValueError):
            _safe_url("http://huggingface.co/model")
        with self.assertRaises(ValueError):
            _safe_url("https://example.com/model")
        with self.assertRaises(ValueError):
            _safe_url("https://user@huggingface.co/model")
        with self.assertRaises(ValueError):
            _safe_url("https://github.com/jesdga95/basalt/releases/download/v0.6.2/file", github=True)
        self.assertEqual(_safe_url(
            "https://github.com/jesdga95/basalt/releases/download/v0.7.0/basalt-v0.7.0-linux-x64.tar.gz",
            github=True,
        ).hostname, "github.com")

    def test_hugging_face_metadata_must_match_exact_reviewed_pack(self):
        payload = {
            "sha": "a" * 40,
            "siblings": [{
                "rfilename": _MODEL_FILE,
                "size": _MODEL_SIZE,
                "lfs": {"oid": "sha256:" + _MODEL_SHA256},
            }],
        }
        encoded = json.dumps(payload).encode()
        response = _Response(encoded, "https://huggingface.co/api/models/jesdga/Qwen4-35B-A3B-Basalt/revision/6c7102b3?blobs=true")
        with patch("evo_core.basalt_deployment_api.urllib.request.build_opener",
                   return_value=_Opener(response)):
            manifest = _hf_model_manifest()
        self.assertEqual(manifest["revision"], "a" * 40)
        self.assertEqual(manifest["artifacts"][0]["sha256"], _MODEL_SHA256)
        self.assertTrue(manifest["manifest_sha256"])
        self.assertTrue(manifest["artifacts"][0]["url"].endswith("/" + _MODEL_FILE + "?download=true"))

    def test_hugging_face_xet_metadata_without_lfs_digest_uses_pinned_hash(self):
        payload = {
            "sha": "b" * 40,
            "siblings": [{
                "rfilename": _MODEL_FILE,
                "size": _MODEL_SIZE,
                "lfs": None,
                "blobId": "1eef088a6fbc4435f071e018f75dffd205913716",
            }],
        }
        response = _Response(json.dumps(payload).encode(),
            "https://huggingface.co/api/models/jesdga/Qwen4-35B-A3B-Basalt/revision/6c7102b3?blobs=true")
        with patch("evo_core.basalt_deployment_api.urllib.request.build_opener",
                   return_value=_Opener(response)):
            manifest = _hf_model_manifest()
        artifact = manifest["artifacts"][0]
        self.assertEqual(artifact["sha256"], _MODEL_SHA256)
        self.assertEqual(artifact["source"], "pinned_sha256_verified_after_download")
        self.assertEqual(manifest["revision"], "b" * 40)

    def test_hugging_face_manifest_digest_is_stable_across_preview_calls(self):
        payload = {
            "sha": "d" * 40,
            "siblings": [{
                "rfilename": _MODEL_FILE,
                "size": _MODEL_SIZE,
                "lfs": None,
                "blobId": "1eef088a6fbc4435f071e018f75dffd205913716",
            }],
        }
        response = _Response(json.dumps(payload).encode(),
            "https://huggingface.co/api/models/jesdga/Qwen4-35B-A3B-Basalt/revision/6c7102b3?blobs=true")
        with patch("evo_core.basalt_deployment_api.urllib.request.build_opener",
                   return_value=_Opener(response)):
            first = _hf_model_manifest()
            second = _hf_model_manifest()
        self.assertEqual(first["manifest_sha256"], second["manifest_sha256"])
        self.assertNotIn("created_at", first)

    def test_hugging_face_wrong_lfs_digest_still_fails_closed(self):
        payload = {
            "sha": "c" * 40,
            "siblings": [{
                "rfilename": _MODEL_FILE,
                "size": _MODEL_SIZE,
                "lfs": {"oid": "sha256:" + ("0" * 64)},
                "blobId": "1eef088a6fbc4435f071e018f75dffd205913716",
            }],
        }
        response = _Response(json.dumps(payload).encode(),
            "https://huggingface.co/api/models/jesdga/Qwen4-35B-A3B-Basalt/revision/6c7102b3?blobs=true")
        with patch("evo_core.basalt_deployment_api.urllib.request.build_opener",
                   return_value=_Opener(response)):
            with self.assertRaisesRegex(ValueError, "differs from the reviewed"):
                _hf_model_manifest()

    def test_hugging_face_metadata_mismatch_fails_closed(self):
        payload = {
            "sha": "a" * 40,
            "siblings": [{
                "rfilename": _MODEL_FILE,
                "size": _MODEL_SIZE + 1,
                "lfs": {"oid": "sha256:" + _MODEL_SHA256},
            }],
        }
        response = _Response(json.dumps(payload).encode(),
            "https://huggingface.co/api/models/jesdga/Qwen4-35B-A3B-Basalt/revision/6c7102b3?blobs=true")
        with patch("evo_core.basalt_deployment_api.urllib.request.build_opener",
                   return_value=_Opener(response)):
            with self.assertRaisesRegex(ValueError, "differs from the reviewed"):
                _hf_model_manifest()

    def _write_basalt_archive(self, archive_path, wrappers):
        required = {
            "bin/basalt": (b"#!/bin/sh\\nexit 0\\n", 0o755),
            "data/profiles/qwen4exp-40x256.prof": (b"profile", 0o644),
            "requirements.txt": (b"example-dependency==1.0\\n", 0o644),
        }
        with tarfile.open(archive_path, "w:gz") as tar:
            for wrapper in wrappers:
                for relative, (content, mode) in required.items():
                    info = tarfile.TarInfo("/".join(part for part in (wrapper, relative) if part))
                    info.size = len(content)
                    info.mode = mode
                    tar.addfile(info, io.BytesIO(content))

    def test_safe_extract_accepts_pinned_release_top_level_wrapper(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "wrapped.tar.gz"
            self._write_basalt_archive(archive, ["basalt-v0.7.0-linux-x64"])
            result = _safe_extract(archive, Path(directory) / "out")
            self.assertEqual(
                Path(result["binary"]),
                Path(directory) / "out" / "basalt-v0.7.0-linux-x64" / "bin" / "basalt",
            )
            self.assertTrue(Path(result["binary"]).stat().st_mode & 0o111)
            self.assertTrue(Path(result["expert_profile"]).is_file())
            self.assertTrue(Path(result["requirements"]).is_file())

    def test_safe_extract_still_accepts_root_payload_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "root.tar.gz"
            self._write_basalt_archive(archive, [""])
            result = _safe_extract(archive, Path(directory) / "out")
            self.assertEqual(Path(result["binary"]), Path(directory) / "out" / "bin" / "basalt")

    def test_safe_extract_rejects_ambiguous_multiple_payload_roots(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "ambiguous.tar.gz"
            self._write_basalt_archive(archive, ["first", "second"])
            with self.assertRaisesRegex(ValueError, "exactly one complete payload"):
                _safe_extract(archive, Path(directory) / "out")

    def test_safe_extract_rejects_symlinks_and_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "bad.tar.gz"
            with tarfile.open(archive, "w:gz") as tar:
                info = tarfile.TarInfo("../escape")
                info.size = 1
                tar.addfile(info, io.BytesIO(b"x"))
            with self.assertRaisesRegex(ValueError, "traversing"):
                _safe_extract(archive, Path(directory) / "out")

    def test_existing_basalt_install_and_qwen4_acquisition_are_listed_for_ui_recovery(self):
        acquisition = sqlite3.connect(":memory:")
        acquisition.row_factory = sqlite3.Row
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        initialize_acquisition_store(acquisition, lock)

        class Executor:
            def submit(self, *args, **kwargs):
                raise AssertionError("listing existing records must not queue work")

        router = build_basalt_deployment_router(
            acquisition, lock, db, lock, Executor(), object()
        )
        db.execute(
            """INSERT INTO basalt_install_jobs
               (id,manifest_json,manifest_sha256,status,stage,progress_bytes,
                result_json,error,created_at,updated_at)
               VALUES(?,?,?,'completed','completed',1,?,NULL,'now','now')""",
            ("basalt-job", json.dumps({"backend": "basalt", "version": "0.7.0"}),
             "a" * 64, json.dumps({"binary": "/opt/basalt", "status": "installed_unactivated"})),
        )
        db.commit()
        model_manifest = {
            "repository": _REPO, "revision": "b" * 40, "quantization": "NVFP4",
            "total_size_bytes": _MODEL_SIZE,
            "artifacts": [{"path": _MODEL_FILE, "sha256": _MODEL_SHA256,
                           "size_bytes": _MODEL_SIZE}],
        }
        acquisition.execute(
            """INSERT INTO model_acquisition_jobs
               (id,manifest_json,manifest_sha256,destination,quantization,status,
                created_at,updated_at,result_json,error,progress_bytes,total_bytes,
                current_artifact,cancel_requested)
               VALUES(?,?,?,?,?,'completed','now','now',?,NULL,?,?,NULL,0)""",
            ("qwen-job", json.dumps(model_manifest), "c" * 64, "/models/qwen4",
             "NVFP4", json.dumps({"destination": "/models/qwen4"}),
             _MODEL_SIZE, _MODEL_SIZE),
        )
        acquisition.commit()

        backend_list = next(
            route.endpoint for route in router.routes
            if route.path == "/api/v1/hardware/basalt/installations"
            and "GET" in route.methods
        )()
        model_list = next(
            route.endpoint for route in router.routes
            if route.path == "/api/v1/hardware/basalt/model-acquisitions"
            and "GET" in route.methods
        )()
        self.assertEqual(backend_list["items"][0]["id"], "basalt-job")
        self.assertEqual(backend_list["items"][0]["result"]["binary"], "/opt/basalt")
        self.assertEqual(model_list["items"][0]["id"], "qwen-job")
        self.assertEqual(model_list["items"][0]["result"]["destination"], "/models/qwen4")
        acquisition.close()
        db.close()

    def test_installed_basalt_is_discovered_from_versioned_install_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "backends"
            install = root / "basalt" / "0.7.0"
            binary = install / "basalt-v0.7.0-linux-x64" / "bin" / "basalt"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"not executed")
            binary.chmod(0o755)
            marker = {
                "schema_version": 1, "backend": "basalt", "version": "0.7.0",
                "archive_sha256": "a" * 64, "binary": str(binary),
                "installed_at": "2026-12-06T00:00:00+00:00",
            }
            (install / ".evo-basalt-install.json").write_text(json.dumps(marker))
            found = _installed_backend_candidates(root)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["path"], str(binary.resolve()))
            self.assertEqual(found[0]["installation"]["backend_id"], "basalt")
            self.assertEqual(found[0]["installation"]["version"], "0.7.0")
            self.assertEqual(found[0]["installation"]["archive_sha256"], "a" * 64)
            inspected = inspect_backend_executables(installed_backend_root=root)
            basalt = next(item for item in inspected if item.get("backend_id") == "basalt")
            self.assertEqual(basalt["path"], str(binary.resolve()))
            self.assertEqual(basalt["installation"]["version"], "0.7.0")

    def test_installed_basalt_discovery_rejects_binary_outside_install_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "backends"
            install = root / "basalt" / "0.7.0"
            install.mkdir(parents=True)
            outside = Path(directory) / "basalt"
            outside.write_bytes(b"not executed")
            outside.chmod(0o755)
            marker = {
                "backend": "basalt", "version": "0.7.0",
                "archive_sha256": "a" * 64, "binary": str(outside),
            }
            (install / ".evo-basalt-install.json").write_text(json.dumps(marker))
            self.assertEqual(_installed_backend_candidates(root), [])

    def test_router_registers_basalt_acquisition_install_and_deployment_routes(self):
        acquisition = sqlite3.connect(":memory:")
        acquisition.row_factory = sqlite3.Row
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()

        class Executor:
            def submit(self, *args, **kwargs):
                raise AssertionError("preview must not queue work")

        router = build_basalt_deployment_router(
            acquisition, lock, db, lock, Executor(), object()
        )
        paths = {route.path for route in router.routes}
        self.assertIn("/api/v1/hardware/basalt/preflight", paths)
        self.assertIn("/api/v1/hardware/backend-installations/basalt/preview", paths)
        self.assertIn("/api/v1/hardware/basalt/installations", paths)
        self.assertIn("/api/v1/hardware/basalt/model-acquisitions", paths)
        self.assertIn("/api/v1/hardware/model-acquisitions/basalt/preview", paths)
        self.assertIn("/api/v1/hardware/basalt/deployment/preview", paths)
        self.assertIn("/api/v1/hardware/basalt/deployment/{proposal_id}/launch", paths)
        acquisition.close()
        db.close()

    def test_basalt_list_routes_not_shadowed_by_job_id_route(self):
        """Basalt list endpoints (/basalt/installations, /basalt/model-acquisitions)
        must not be captured by backend_install_router's /{job_id} route when
        basalt_deployment_router is mounted first."""
        acquisition = sqlite3.connect(":memory:")
        acquisition.row_factory = sqlite3.Row
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()

        class Executor:
            def submit(self, *args, **kwargs):
                raise AssertionError("listing must not queue work")

        basalt_router = build_basalt_deployment_router(
            acquisition, lock, db, lock, Executor(), object()
        )
        backend_router = build_backend_install_router(db, lock, Executor())

        app = FastAPI()
        app.include_router(basalt_router)
        app.include_router(backend_router)

        # Collect all route paths, recursing into included routers
        all_paths = set()

        def collect_paths(router):
            for route in getattr(router, "routes", []):
                path = getattr(route, "path", None)
                if path:
                    all_paths.add(path)
                sub = getattr(route, "original_router", None)
                if sub is not None:
                    collect_paths(sub)

        collect_paths(app)
        self.assertIn("/api/v1/hardware/basalt/installations", all_paths)
        self.assertIn("/api/v1/hardware/basalt/model-acquisitions", all_paths)

        # Verify basalt list route comes before /{job_id} in route order.
        # app.routes contains _IncludedRouter wrappers; inspect original_router
        # to determine which router each entry wraps.
        basalt_idx = None
        job_id_idx = None

        for i, route in enumerate(app.routes):
            sub = getattr(route, "original_router", None)
            if sub is None:
                continue
            sub_paths = {getattr(r, "path", None) for r in sub.routes}
            if "/api/v1/hardware/basalt/installations" in sub_paths:
                basalt_idx = i
            if "/api/v1/hardware/backend-installations/{job_id}" in sub_paths:
                job_id_idx = i
        self.assertIsNotNone(basalt_idx, "basalt/installations route not found")
        self.assertIsNotNone(job_id_idx, "/backend-installations/{job_id} route not found")
        self.assertLess(basalt_idx, job_id_idx)

        # Seed a completed basalt install job so the list is non-empty
        db.execute(
            """INSERT INTO basalt_install_jobs
               (id,manifest_json,manifest_sha256,status,stage,progress_bytes,
                result_json,error,created_at,updated_at)
               VALUES(?,?,?,'completed','completed',1,?,NULL,'now','now')""",
            ("basalt-job", json.dumps({"backend": "basalt", "version": "0.7.0"}),
             "a" * 64, json.dumps({"binary": "/opt/basalt", "status": "installed_unactivated"})),
        )
        db.commit()

        # Directly invoke the basalt installations endpoint handler
        endpoint = None

        def find_endpoint(router):
            nonlocal endpoint
            for route in getattr(router, "routes", []):
                if getattr(route, "path", None) == "/api/v1/hardware/basalt/installations":
                    endpoint = route.endpoint
                    return
                sub = getattr(route, "original_router", None)
                if sub is not None:
                    find_endpoint(sub)

        find_endpoint(app)
        self.assertIsNotNone(endpoint, "basalt/installations endpoint not found")
        result = endpoint()
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["id"], "basalt-job")


if __name__ == "__main__":
    unittest.main()
