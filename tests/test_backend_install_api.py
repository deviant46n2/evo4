import io
import json
import os
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path
import stat
import tarfile
import tempfile
import unittest
import urllib.request
import zipfile

from unittest.mock import patch

from evo_core.backend_install_api import (
    _extract_archive, _safe_component, _install_backend_job, _BackendRedirectPolicy,
    initialize_backend_install_store, build_backend_install_router,
    BackendInstallApprovalInput, _write_promotion_marker,
    _BACKEND_CANCEL_EVENTS, _BACKEND_CANCEL_LOCK, _validate_trusted_url,
    BackendInstallCancelled, _recommended_backend_asset,

)


ELF_X86_64 = b"\x7fELF" + bytes([2, 1]) + bytes(12) + (62).to_bytes(2, "little")


class BackendInstallUrlPolicyTests(unittest.TestCase):
    def test_accepts_only_exact_approved_https_release_origin_and_path(self):
        parsed = _validate_trusted_url(
            "https://github.com/ggml-org/llama.cpp/releases/download/v1/llama.tar.gz",
            {"github.com"},
            path_prefix="/ggml-org/llama.cpp/releases/download/",
        )
        self.assertEqual(parsed.hostname, "github.com")
        exact = _validate_trusted_url(
            "https://github.com/ggml-org/llama.cpp/releases/download/v1/llama.tar.gz",
            {"github.com"},
            exact_path="/ggml-org/llama.cpp/releases/download/v1/llama.tar.gz",
        )
        self.assertEqual(exact.path, parsed.path)
        with self.assertRaises(ValueError):
            _validate_trusted_url(
                "https://github.com/ggml-org/llama.cpp/releases/download/v1/other.tar.gz",
                {"github.com"},
                exact_path="/ggml-org/llama.cpp/releases/download/v1/llama.tar.gz",
            )
        redirected = _validate_trusted_url(
            "https://release-assets.githubusercontent.com/assets/123?sig=signed-token",
            {"github.com", "release-assets.githubusercontent.com"},
            allow_query=True,
        )
        self.assertEqual(redirected.hostname, "release-assets.githubusercontent.com")
        with self.assertRaises(ValueError):
            _validate_trusted_url(
                "https://release-assets.githubusercontent.com/assets/123?sig=signed-token",
                {"github.com", "release-assets.githubusercontent.com"},
            )

    def test_rejects_credentials_ports_queries_fragments_and_path_traversal(self):
        invalid = (
            "https://user@github.com/repo/releases/download/v1/a.tar.gz",
            "https://github.com:443/repo/releases/download/v1/a.tar.gz",
            "https://github.com/repo/releases/download/v1/a.tar.gz?token=x",
            "https://github.com/repo/releases/download/v1/a.tar.gz#fragment",
            "https://github.com/repo/releases/download/v1/%2e%2e/evil.tar.gz",
            "https://github.com/repo/releases/download/v1/a%5cb.tar.gz",
            "http://github.com/repo/releases/download/v1/a.tar.gz",
            "https://github.com.evil.invalid/repo/releases/download/v1/a.tar.gz",
        )
        for url in invalid:
            with self.subTest(url=url), self.assertRaises(ValueError):
                _validate_trusted_url(url, {"github.com"})

    def test_redirect_policy_rejects_untrusted_intermediate_hops(self):
        handler = _BackendRedirectPolicy()
        request = urllib.request.Request(
            "https://github.com/ggml-org/llama.cpp/releases/download/v1/a.tar.gz"
        )
        with self.assertRaises(ValueError):
            handler.redirect_request(
                request, None, 302, "Found", {},
                "http://127.0.0.1:8080/private",
            )
        with self.assertRaises(ValueError):
            handler.redirect_request(
                request, None, 302, "Found", {},
                "https://attacker.invalid/payload",
            )
        redirected = handler.redirect_request(
            request, None, 302, "Found", {},
            "https://release-assets.githubusercontent.com/assets/123?sig=token",
        )
        self.assertEqual(redirected.full_url,
                         "https://release-assets.githubusercontent.com/assets/123?sig=token")

    def test_release_path_prefix_is_enforced(self):
        with self.assertRaises(ValueError):
            _validate_trusted_url(
                "https://github.com/attacker/repo/releases/download/v1/a.tar.gz",
                {"github.com"},
                path_prefix="/ggml-org/llama.cpp/releases/download/",
            )


class BackendInstallArchiveTests(unittest.TestCase):
    def test_safe_component_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            _safe_component("../release")

    def test_extracts_one_executable_x86_64_llama_server_from_zip(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "backend.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                info = zipfile.ZipInfo("llama-bin/llama-server")
                info.external_attr = (stat.S_IFREG | 0o755) << 16
                bundle.writestr(info, ELF_X86_64)
            destination = Path(root) / "payload"
            relative, total, count = _extract_archive(archive, destination)
            binary = destination / relative
            self.assertEqual(relative, "llama-bin/llama-server")
            self.assertTrue(os.access(binary, os.X_OK))
            self.assertEqual(total, len(ELF_X86_64))
            self.assertEqual(count, 1)

    def test_extracts_executable_from_tar_gz(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "backend.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                info = tarfile.TarInfo("bin/llama-server")
                info.size = len(ELF_X86_64)
                info.mode = 0o755
                bundle.addfile(info, io.BytesIO(ELF_X86_64))
            relative, _, _ = _extract_archive(archive, Path(root) / "payload")
            self.assertEqual(relative, "bin/llama-server")

    def test_rejects_tar_path_traversal(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "unsafe.tar"
            with tarfile.open(archive, "w") as bundle:
                info = tarfile.TarInfo("../escape")
                info.size = 1
                bundle.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(ValueError):
                _extract_archive(archive, Path(root) / "payload")

    def test_rejects_tar_symbolic_links(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "unsafe.tar"
            with tarfile.open(archive, "w") as bundle:
                info = tarfile.TarInfo("llama-server")
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                bundle.addfile(info)
            with self.assertRaises(ValueError):
                _extract_archive(archive, Path(root) / "payload")

    def test_rejects_non_x86_64_or_non_executable_payload(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "backend.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("llama-server", b"not an ELF executable")
            with self.assertRaises(ValueError):
                _extract_archive(archive, Path(root) / "payload")


class BackendInstallRecommendationTests(unittest.TestCase):
    def test_recommends_matching_x64_cuda_13_5_asset_from_latest_publisher_checked_release(self):
        catalog = [{
            "repository": "ggml-org/llama.cpp", "status": "available",
            "releases": [{
                "tag": "b13004", "draft": False, "prerelease": True,
                "assets": [{
                    "name": "llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz",
                    "download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b13004/llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz",
                    "digest": "sha256:" + "a" * 64, "size_bytes": 233713044,
                }],
            }],
        }]
        completed = type("Completed", (), {"stdout": "NVIDIA-SMI 620.70.06    CUDA Version: 13.5", "stderr": "", "returncode": 0})()
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
            "evo_core.backend_install_api.subprocess.run", return_value=completed
        ), patch("evo_core.backend_install_api.build_backend_release_catalog", return_value=catalog):
            result = _recommended_backend_asset()
        self.assertEqual(result["tag"], "b13004")
        self.assertEqual(result["asset_name"], "llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz")
        self.assertEqual(result["build_channel"], "pre-release")
        self.assertIn("CUDA 13.5", result["reason"])

    def test_recommended_accepts_cuda_umd_version_field(self):
        """Newer nvidia-smi reports CUDA UMD Version instead of CUDA Version."""
        catalog = [{
            "repository": "ggml-org/llama.cpp", "status": "available",
            "releases": [{
                "tag": "b13004", "draft": False, "prerelease": True,
                "assets": [{
                    "name": "llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz",
                    "download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b13004/llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz",
                    "digest": "sha256:" + "a" * 64, "size_bytes": 233713044,
                }],
            }],
        }]
        completed = type("Completed", (), {"stdout": "NVIDIA-SMI 620.70.06    CUDA UMD Version: 13.5", "stderr": "", "returncode": 0})()
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
            "evo_core.backend_install_api.subprocess.run", return_value=completed
        ), patch("evo_core.backend_install_api.build_backend_release_catalog", return_value=catalog):
            result = _recommended_backend_asset()
        self.assertEqual(result["tag"], "b13004")
        self.assertEqual(result["asset_name"], "llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz")
        self.assertIn("CUDA 13.5", result["reason"])

    def test_recommended_accepts_legacy_cuda_version_field(self):
        """Legacy nvidia-smi reports CUDA Version (already covered but locked in)."""
        completed = type("Completed", (), {"stdout": "NVIDIA-SMI 560.00.00    CUDA Version: 12.8", "stderr": "", "returncode": 0})()
        catalog_128 = {
            "repository": "ggml-org/llama.cpp", "status": "available",
            "releases": [{
                "tag": "b12800", "draft": False, "prerelease": True,
                "assets": [{
                    "name": "llama-b12800-bin-ubuntu-cuda-12.8-x64.tar.gz",
                    "download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b12800/llama-b12800-bin-ubuntu-cuda-12.8-x64.tar.gz",
                    "digest": "sha256:" + "b" * 64, "size_bytes": 233713044,
                }],
            }],
        }
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
            "evo_core.backend_install_api.subprocess.run", return_value=completed
        ), patch("evo_core.backend_install_api.build_backend_release_catalog", return_value=[catalog_128]):
            result = _recommended_backend_asset()
        self.assertEqual(result["tag"], "b12800")
        self.assertEqual(result["asset_name"], "llama-b12800-bin-ubuntu-cuda-12.8-x64.tar.gz")
        self.assertIn("CUDA 12.8", result["reason"])

    def test_recommended_refuses_missing_cuda_version_field(self):
        """No CUDA version field at all must fail closed."""
        completed = type("Completed", (), {"stdout": "NVIDIA-SMI 620.70.06", "stderr": "", "returncode": 0})()
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
            "evo_core.backend_install_api.subprocess.run", return_value=completed
        ):
            with self.assertRaisesRegex(ValueError, "did not report its supported CUDA version"):
                _recommended_backend_asset()

    def test_recommended_refuses_malformed_cuda_version(self):
        """Malformed CUDA version string must fail closed."""
        completed = type("Completed", (), {"stdout": "NVIDIA-SMI 620.70.06    CUDA UMD Version: not-a-number", "stderr": "", "returncode": 0})()
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
            "evo_core.backend_install_api.subprocess.run", return_value=completed
        ):
            with self.assertRaisesRegex(ValueError, "did not report its supported CUDA version"):
                _recommended_backend_asset()

    def test_recommended_refuses_when_nvidia_smi_missing(self):
        """nvidia-smi not installed must fail closed (CPU-only fallback path)."""
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value=None):
            result = _recommended_backend_asset()
        self.assertEqual(result["reason"], "No NVIDIA GPU was detected; selecting the CPU backend")

    def test_recommended_driver_version_must_not_be_confused_with_cuda_version(self):
        """Driver version (620.70.06) must not be mistaken for CUDA version."""
        catalog = [{
            "repository": "ggml-org/llama.cpp", "status": "available",
            "releases": [{
                "tag": "b13004", "draft": False, "prerelease": True,
                "assets": [{
                    "name": "llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz",
                    "download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b13004/llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz",
                    "digest": "sha256:" + "a" * 64, "size_bytes": 233713044,
                }],
            }],
        }]
        completed = type("Completed", (), {"stdout": "NVIDIA-SMI 620.70.06    Driver Version: 620.70.06    CUDA UMD Version: 13.5", "stderr": "", "returncode": 0})()
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
            "evo_core.backend_install_api.subprocess.run", return_value=completed
        ), patch("evo_core.backend_install_api.build_backend_release_catalog", return_value=catalog):
            result = _recommended_backend_asset()
        self.assertEqual(result["tag"], "b13004")
        self.assertEqual(result["asset_name"], "llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz")

    def test_recommended_preview_creates_exact_side_by_side_install_manifest(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        router = build_backend_install_router(db, lock)
        endpoint = next(
            route.endpoint for route in router.routes
            if getattr(route, "path", None) == "/api/v1/hardware/backend-installations/recommended-preview"
        )
        recommendation = {
            "repository": "ggml-org/llama.cpp", "tag": "b13004",
            "asset_name": "llama-b13004-bin-ubuntu-cuda-13.5-x64.tar.gz",
            "reason": "NVIDIA driver reports CUDA 13.5 compatibility",
            "build_channel": "pre-release", "size_bytes": 233713044,
        }
        release = {
            "tag": "b13004", "name": "b13004",
            "release_url": "https://github.com/ggml-org/llama.cpp/releases/tag/b13004",
            "assets": [{
                "name": recommendation["asset_name"], "size_bytes": 233713044,
                "digest": "sha256:" + "a" * 64,
                "download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b13004/" + recommendation["asset_name"],
            }],
        }
        with patch("evo_core.backend_install_api._recommended_backend_asset", return_value=recommendation), patch(
            "evo_core.backend_install_api.build_backend_release_catalog",
            return_value=[{"repository": "ggml-org/llama.cpp", "status": "available", "releases": [release]}],
        ):
            result = endpoint()
        self.assertEqual(result["status"], "previewed")
        self.assertEqual(result["manifest"]["asset_name"], recommendation["asset_name"])
        self.assertEqual(result["recommendation"]["build_channel"], "pre-release")
        row = db.execute("SELECT status FROM backend_install_jobs WHERE id=?", (result["id"],)).fetchone()
        self.assertEqual(row["status"], "previewed")
        db.close()

    def test_refuses_to_guess_when_nvidia_driver_cuda_version_is_unknown(self):
        completed = type("Completed", (), {"stdout": "NVIDIA-SMI 620.70.06", "stderr": "", "returncode": 0})()
        with patch("evo_core.backend_install_api.platform.system", return_value="Linux"), patch(
            "evo_core.backend_install_api.platform.machine", return_value="x86_64"
        ), patch("evo_core.backend_install_api.shutil.which", return_value="/usr/bin/nvidia-smi"), patch(
            "evo_core.backend_install_api.subprocess.run", return_value=completed
        ):
            with self.assertRaisesRegex(ValueError, "refusing to guess"):
                _recommended_backend_asset()

class BackendInstallWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)
        self.lock = threading.RLock()
        initialize_backend_install_store(self.connection, self.lock)
        self.root = Path(self.temp.name) / "managed-backends"
        self.destination = self.root / "ggml-org--llama.cpp" / "test-release"
        self.manifest = {
            "repository": "ggml-org/llama.cpp", "tag": "test-release",
            "asset_name": "llama-linux-x64.tar.gz", "download_url": "https://github.com/ggml-org/llama.cpp/releases/download/test-release/llama-linux-x64.tar.gz",
            "size_bytes": 1024, "publisher_digest": None,
            "integrity_mode": "local_sha256_over_https",
            "destination_root": str(self.root), "destination": str(self.destination),
        }
        encoded = json.dumps(self.manifest, sort_keys=True)
        self.connection.execute(
            """INSERT INTO backend_install_jobs
               (id,manifest_json,manifest_sha256,status,created_at,updated_at)
               VALUES(?,?,?,'installing','now','now')""",
            ("job-1", encoded, "a" * 64),
        )
        self.connection.commit()

    def test_approval_queues_worker_and_returns_durable_install_status(self):
        class CaptureExecutor:
            def __init__(self):
                self.function = None
                self.args = None
            def submit(self, function, *args):
                self.function = function
                self.args = args

        executor = CaptureExecutor()
        encoded = json.dumps(self.manifest, sort_keys=True)
        self.connection.execute(
            """INSERT INTO backend_install_jobs
               (id,manifest_json,manifest_sha256,status,created_at,updated_at)
               VALUES(?,?,?,'previewed','now','now')""",
            ("job-2", encoded, "c" * 64),
        )
        self.connection.commit()
        router = build_backend_install_router(self.connection, self.lock, executor)
        endpoint = next(
            route.endpoint for route in router.routes
            if getattr(route, "path", None) == "/api/v1/hardware/backend-installations/{job_id}/approve"
        )
        result = endpoint("job-2", BackendInstallApprovalInput(
            approved=True, manifest_sha256="c" * 64,
        ))
        self.assertEqual(result["status"], "installing")
        self.assertEqual(result["id"], "job-2")
        self.assertIs(executor.function, _install_backend_job)
        self.assertEqual(executor.args[2], "job-2")
        self.assertEqual(executor.args[3], self.manifest)
        self.assertEqual(executor.args[4], "c" * 64)
        cancel_endpoint = next(
            route.endpoint for route in router.routes
            if getattr(route, "path", None) == "/api/v1/hardware/backend-installations/{job_id}/cancel"
        )
        cancelled = cancel_endpoint("job-2")
        self.assertTrue(executor.args[5].is_set())
        self.assertTrue(cancelled["cancel_requested"])
        self.assertEqual(cancelled["current_stage"], "queued")
        with _BACKEND_CANCEL_LOCK:
            _BACKEND_CANCEL_EVENTS.pop("job-2", None)

    def test_worker_records_completed_install_without_executing_backend(self):
        def fake_extract(_archive, destination, *, cancelled=None):
            destination.mkdir()
            binary = destination / "bin" / "llama-server"
            binary.parent.mkdir()
            binary.write_bytes(ELF_X86_64)
            binary.chmod(0o755)
            return "bin/llama-server", len(ELF_X86_64), 1

        with patch("evo_core.backend_install_api._download", return_value="b" * 64), patch(
            "evo_core.backend_install_api._extract_archive", side_effect=fake_extract
        ):
            _install_backend_job(self.connection, self.lock, "job-1", self.manifest, "a" * 64)

        row = self.connection.execute(
            "SELECT status,result_json FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        result = json.loads(row["result_json"])
        self.assertEqual(row["status"], "completed")
        self.assertEqual(result["archive_sha256"], "b" * 64)
        self.assertFalse(result["binary_executed"])
        self.assertFalse(result["runtime_activated"])
        self.assertTrue(Path(result["executable_path"]).is_file())

    def test_worker_honors_prestart_cancellation_without_downloading(self):
        event = threading.Event()
        event.set()
        with patch("evo_core.backend_install_api._download") as download:
            _install_backend_job(
                self.connection, self.lock, "job-1", self.manifest, "a" * 64, event,
            )
        row = self.connection.execute(
            "SELECT status,current_stage FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        self.assertEqual(row["status"], "cancelled")
        self.assertEqual(row["current_stage"], "cancelled")
        download.assert_not_called()
        self.assertFalse(self.destination.exists())

    def test_startup_reconciles_atomic_promotion_completed_before_sqlite_commit(self):
        self.destination.mkdir(parents=True)
        binary = self.destination / "bin" / "llama-server"
        binary.parent.mkdir()
        binary.write_bytes(ELF_X86_64)
        binary.chmod(0o755)
        marker_sha = _write_promotion_marker(
            self.destination, "a" * 64, "b" * 64,
            "bin/llama-server", len(ELF_X86_64), 1,
        )
        result = {
            "status": "installed_and_integrity_checked",
            "repository": self.manifest["repository"], "tag": self.manifest["tag"],
            "asset_name": self.manifest["asset_name"],
            "archive_sha256": "b" * 64, "destination": str(self.destination),
            "executable_path": str(binary), "promotion_marker_sha256": marker_sha,
            "runtime_activated": False, "binary_executed": False,
        }
        self.connection.execute(
            """UPDATE backend_install_jobs SET status='interrupted',result_json=?,
               promotion_marker_sha256=?,current_stage='interrupted'
               WHERE id='job-1'""",
            (json.dumps(result,sort_keys=True),marker_sha),
        )
        self.connection.commit()
        initialize_backend_install_store(self.connection, self.lock)
        row = self.connection.execute(
            "SELECT status,result_json,error FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        self.assertEqual(row["status"], "completed")
        self.assertIsNone(row["error"])
        recovered = json.loads(row["result_json"])
        self.assertEqual(recovered["executable_path"], str(binary))
        self.assertFalse(recovered["runtime_activated"])

    @unittest.skipUnless(sys.platform == "linux", "hard process-exit recovery test requires Linux")
    def test_real_process_crash_after_promotion_is_reconciled_and_stage_cleaned(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = root / "backend-installs.sqlite3"
            destination_root = root / "managed-backends"
            destination = destination_root / "ggml-org--llama.cpp" / "test-release"
            manifest = dict(self.manifest)
            manifest["destination_root"] = str(destination_root)
            manifest["destination"] = str(destination)
            script = r'''
import json, os, sqlite3, sys, threading
from pathlib import Path
from types import SimpleNamespace
import evo_core.backend_install_api as api

database, manifest_json = sys.argv[1], sys.argv[2]
manifest = json.loads(manifest_json)
connection = sqlite3.connect(database)
connection.row_factory = sqlite3.Row
lock = threading.RLock()
api.initialize_backend_install_store(connection, lock)
connection.execute(
    """INSERT INTO backend_install_jobs
       (id,manifest_json,manifest_sha256,status,created_at,updated_at,total_bytes)
       VALUES(?,?,?,?,?,?,?)""",
    ("crash-job", json.dumps(manifest, sort_keys=True), "a" * 64,
     "installing", "now", "now", manifest["size_bytes"]),
)
connection.commit()
api.shutil.disk_usage = lambda _path: SimpleNamespace(free=10**12)

def fake_download(_url, target, _size, **_kwargs):
    Path(target).write_bytes(b"fake backend archive")
    return "b" * 64

def fake_extract(_archive, payload, *, cancelled=None):
    payload.mkdir()
    binary = payload / "bin" / "llama-server"
    binary.parent.mkdir()
    binary.write_bytes(b"\x7fELF" + bytes([2, 1]) + bytes(12) + (62).to_bytes(2, "little"))
    binary.chmod(0o755)
    return "bin/llama-server", binary.stat().st_size, 1

api._download = fake_download
api._extract_archive = fake_extract
real_replace = os.replace

def exit_after_atomic_promotion(source, target):
    real_replace(source, target)
    os._exit(73)

api.os.replace = exit_after_atomic_promotion
api._install_backend_job(connection, lock, "crash-job", manifest, "a" * 64)
'''
            process = subprocess.run(
                [sys.executable, "-c", script, str(database), json.dumps(manifest)],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(process.returncode, 73, process.stderr)
            connection = sqlite3.connect(database)
            connection.row_factory = sqlite3.Row
            self.addCleanup(connection.close)
            crashed = connection.execute(
                "SELECT status,staging_path FROM backend_install_jobs WHERE id='crash-job'"
            ).fetchone()
            self.assertEqual(crashed["status"], "installing")
            self.assertTrue(crashed["staging_path"])
            staging = Path(crashed["staging_path"])
            self.assertTrue(staging.is_dir())
            self.assertTrue((staging / "backend-asset").is_file())

            initialize_backend_install_store(connection, threading.RLock())
            recovered = connection.execute(
                "SELECT status,staging_path,result_json FROM backend_install_jobs WHERE id='crash-job'"
            ).fetchone()
            self.assertEqual(recovered["status"], "completed")
            self.assertIsNone(recovered["staging_path"])
            self.assertFalse(staging.exists())
            result = json.loads(recovered["result_json"])
            self.assertEqual(result["executable_path"], str(destination / "bin" / "llama-server"))
            self.assertTrue(Path(result["executable_path"]).is_file())
            self.assertFalse(result["runtime_activated"])
            self.assertFalse(result["binary_executed"])

    @unittest.skipUnless(sys.platform == "linux", "hard process-exit recovery test requires Linux")
    def test_real_process_crash_during_download_marks_interrupted_and_cleans_stage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = root / "backend-installs.sqlite3"
            destination_root = root / "managed-backends"
            destination = destination_root / "ggml-org--llama.cpp" / "test-release"
            manifest = dict(self.manifest)
            manifest["destination_root"] = str(destination_root)
            manifest["destination"] = str(destination)
            script = r'''
import json, os, sqlite3, sys, threading
from pathlib import Path
from types import SimpleNamespace
import evo_core.backend_install_api as api

database, manifest_json = sys.argv[1], sys.argv[2]
manifest = json.loads(manifest_json)
connection = sqlite3.connect(database)
connection.row_factory = sqlite3.Row
lock = threading.RLock()
api.initialize_backend_install_store(connection, lock)
connection.execute(
    """INSERT INTO backend_install_jobs
       (id,manifest_json,manifest_sha256,status,created_at,updated_at,total_bytes)
       VALUES(?,?,?,?,?,?,?)""",
    ("crash-job", json.dumps(manifest, sort_keys=True), "a" * 64,
     "installing", "now", "now", manifest["size_bytes"]),
)
connection.commit()
api.shutil.disk_usage = lambda _path: SimpleNamespace(free=10**12)

def crash_during_download(_url, target, _size, **_kwargs):
    Path(target).write_bytes(b"partial backend archive")
    os._exit(74)

api._download = crash_during_download
api._install_backend_job(connection, lock, "crash-job", manifest, "a" * 64)
'''
            process = subprocess.run(
                [sys.executable, "-c", script, str(database), json.dumps(manifest)],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(process.returncode, 74, process.stderr)
            connection = sqlite3.connect(database)
            connection.row_factory = sqlite3.Row
            self.addCleanup(connection.close)
            crashed = connection.execute(
                "SELECT status,staging_path FROM backend_install_jobs WHERE id='crash-job'"
            ).fetchone()
            self.assertEqual(crashed["status"], "installing")
            self.assertTrue(crashed["staging_path"])
            staging = Path(crashed["staging_path"])
            self.assertTrue((staging / "backend-asset").is_file())
            self.assertFalse(destination.exists())

            initialize_backend_install_store(connection, threading.RLock())
            recovered = connection.execute(
                "SELECT status,staging_path FROM backend_install_jobs WHERE id='crash-job'"
            ).fetchone()
            self.assertEqual(recovered["status"], "interrupted")
            self.assertIsNone(recovered["staging_path"])
            self.assertFalse(staging.exists())

    def test_startup_cleans_recorded_staging_after_pre_promotion_interruption(self):
        staging = self.root / ".backend-install-interrupted"
        staging.mkdir(parents=True)
        (staging / "backend-asset").write_bytes(b"partial archive")
        self.connection.execute(
            "UPDATE backend_install_jobs SET status='interrupted',staging_path=? WHERE id='job-1'",
            (str(staging),),
        )
        self.connection.commit()
        initialize_backend_install_store(self.connection, self.lock)
        row = self.connection.execute(
            "SELECT status,staging_path FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        self.assertEqual(row["status"], "interrupted")
        self.assertIsNone(row["staging_path"])
        self.assertFalse(staging.exists())

    def test_worker_cancellation_during_download_persists_progress_and_preserves_destination(self):
        event=threading.Event()
        def fake_download(url,target,size,*,progress=None,cancelled=None):
            progress(size)
            event.set()
            if cancelled():
                raise BackendInstallCancelled("cancelled during test transfer")
            return "b"*64
        with patch("evo_core.backend_install_api._download",side_effect=fake_download):
            _install_backend_job(
                self.connection,self.lock,"job-1",self.manifest,"a"*64,event,
            )
        row=self.connection.execute(
            "SELECT status,current_stage,progress_bytes,total_bytes FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        self.assertEqual(row["status"],"cancelled")
        self.assertEqual(row["current_stage"],"cancelled")
        self.assertEqual(row["progress_bytes"],self.manifest["size_bytes"])
        self.assertEqual(row["total_bytes"],self.manifest["size_bytes"])
        self.assertFalse(self.destination.exists())

    def test_startup_does_not_reconcile_corrupted_promoted_backend(self):
        self.destination.mkdir(parents=True)
        binary = self.destination / "bin" / "llama-server"
        binary.parent.mkdir()
        binary.write_bytes(ELF_X86_64)
        binary.chmod(0o755)
        marker_sha = _write_promotion_marker(
            self.destination, "a" * 64, "b" * 64,
            "bin/llama-server", len(ELF_X86_64), 1,
        )
        binary.write_bytes(b"corrupted after promotion")
        staging = self.root / ".backend-install-preserve-for-inspection"
        staging.mkdir(parents=True)
        (staging / "backend-asset").write_bytes(b"archive evidence")
        self.connection.execute(
            """UPDATE backend_install_jobs SET status='interrupted',result_json=?,
               promotion_marker_sha256=?,current_stage='interrupted',staging_path=?
               WHERE id='job-1'""",
            (json.dumps({"status":"installed_and_integrity_checked"}),marker_sha,str(staging)),
        )
        self.connection.commit()
        initialize_backend_install_store(self.connection, self.lock)
        row = self.connection.execute(
            "SELECT status,error FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        self.assertEqual(row["status"], "interrupted")
        self.assertIn("failed crash-recovery integrity verification", row["error"])
        self.assertTrue(binary.is_file())
        self.assertTrue(staging.is_dir())
        self.assertEqual(
            self.connection.execute(
                "SELECT staging_path FROM backend_install_jobs WHERE id='job-1'"
            ).fetchone()["staging_path"],
            str(staging),
        )

    def test_startup_does_not_reconcile_promoted_backend_with_unexpected_file(self):
        self.destination.mkdir(parents=True)
        binary=self.destination/"bin"/"llama-server"
        binary.parent.mkdir()
        binary.write_bytes(ELF_X86_64)
        binary.chmod(0o755)
        marker_sha=_write_promotion_marker(
            self.destination,"a"*64,"b"*64,"bin/llama-server",len(ELF_X86_64),1,
        )
        extra=self.destination/"unexpected.txt"
        extra.write_text("unexpected",encoding="utf-8")
        result={
            "status":"installed_and_integrity_checked",
            "executable_path":str(binary),
            "runtime_activated":False,"binary_executed":False,
        }
        self.connection.execute(
            """UPDATE backend_install_jobs SET status='interrupted',result_json=?,
               promotion_marker_sha256=?,current_stage='interrupted'
               WHERE id='job-1'""",
            (json.dumps(result,sort_keys=True),marker_sha),
        )
        self.connection.commit()
        initialize_backend_install_store(self.connection,self.lock)
        row=self.connection.execute(
            "SELECT status,error FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        self.assertEqual(row["status"],"interrupted")
        self.assertIn("failed crash-recovery integrity verification",row["error"])
        self.assertTrue(extra.is_file())
        self.assertTrue(binary.is_file())

    def test_worker_records_failure_and_preserves_no_partial_install(self):
        with patch("evo_core.backend_install_api._download", side_effect=OSError("network unavailable")):
            _install_backend_job(self.connection, self.lock, "job-1", self.manifest, "a" * 64)

        row = self.connection.execute(
            "SELECT status,error FROM backend_install_jobs WHERE id='job-1'"
        ).fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertIn("network unavailable", row["error"])
        self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()
