"""API contracts for the durable, approval-gated model acquisition workflow."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from evo_core.api import create_app
    from evo_core.managed_runtime_api import _deployment_environment_evidence
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False


def _manifest():
    return {
        "schema_version": 1,
        "repository": "ggml-org/Qwen4-35B-A3B-GGUF",
        "revision": "a" * 40,
        "quantization": "Q4_K_M",
        "created_at": "2026-12-04T00:00:00+00:00",
        "artifact_count": 1,
        "total_size_bytes": 4,
        "completeness": "single_artifact_verified",
        "artifacts": [{
            "path": "Qwen4-Q4_K_M.gguf",
            "size_bytes": 4,
            "sha256": hashlib.sha256(b"data").hexdigest(),
            "url": "https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/resolve/" + "a" * 40 + "/Qwen4-Q4_K_M.gguf?download=true",
            "source": "huggingface_hub_lfs_metadata",
        }],
        "authorization_required": True,
        "activation_performed": False,
        "manifest_sha256": "",
    }


@unittest.skipUnless(FASTAPI_AVAILABLE, "FastAPI desktop dependencies are not installed")
class ModelAcquisitionApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        config = root / "config.toml"
        config.write_text(
            f'[server]\nbase_url="http://127.0.0.1:18997/v1"\nmodel="test-model"\n'
            f'[experiment]\ndatabase="{root / "evo.sqlite3"}"\n',
            encoding="utf-8",
        )
        self.app = create_app(config)

    def tearDown(self):
        self.app.state.assistant.close()
        self.app.state.lab_db.close()
        self.temp.cleanup()

    def _route(self, path, method):
        return next(
            route.endpoint for route in self.app.routes
            if getattr(route, "path", None) == path
            and method in (getattr(route, "methods", None) or set())
        )

    def test_deployment_environment_fingerprint_records_driver_and_host_evidence(self):
        sample = {"gpu_name": "RTX Test", "sampled_at": "2026-12-04T00:00:00Z"}
        completed = type("Completed", (), {"returncode": 0, "stdout": "620.70.06\\n"})()
        with patch("evo_core.managed_runtime_api.sample_nvidia_smi", return_value=sample), patch(
            "evo_core.managed_runtime_api.shutil.which", return_value="/usr/bin/nvidia-smi"
        ), patch("evo_core.managed_runtime_api.subprocess.run", return_value=completed) as run:
            evidence = _deployment_environment_evidence()
        self.assertEqual(evidence["gpu_name"], "RTX Test")
        self.assertEqual(evidence["driver_version"], "620.70.06")
        self.assertEqual(evidence["driver_version_evidence"], "nvidia-smi_query")
        self.assertTrue(evidence["platform"])
        self.assertTrue(evidence["python_version"])
        run.assert_called_once()

    def test_preview_persists_manifest_without_acquiring(self):
        manifest = _manifest()
        from evo_experiments.artifact_acquisition import manifest_digest
        manifest["manifest_sha256"] = manifest_digest(manifest)
        destination = str(Path(self.temp.name) / "not-created")
        with (
            patch("evo_core.api.sample_nvidia_smi", return_value={}),
            patch("evo_core.api.build_discovery_report", return_value={"discovery": "fixture"}),
            patch("evo_core.api.build_acquisition_manifest", return_value=manifest),
        ):
            result = self._route("/api/v1/hardware/model-acquisitions/preview", "POST")(
                type("Request", (), {"destination": destination, "quantization": "Q4_K_M"})()
            )
        self.assertEqual(result["status"], "previewed")
        self.assertEqual(result["manifest_sha256"], manifest["manifest_sha256"])
        self.assertEqual(result["manifest"], manifest)
        self.assertFalse(Path(destination).exists())

    def test_status_endpoint_returns_durable_preview(self):
        from evo_experiments.acquisition_workflow import create_acquisition_preview
        manifest = _manifest()
        from evo_experiments.artifact_acquisition import manifest_digest
        manifest["manifest_sha256"] = manifest_digest(manifest)
        job = create_acquisition_preview(
            self.app.state.store.db, self.app.state.store.lock,
            manifest, str(Path(self.temp.name) / "models"),
        )
        result = self._route("/api/v1/hardware/model-acquisitions/{job_id}", "GET")(job["id"])
        self.assertEqual(result["id"], job["id"])
        self.assertEqual(result["status"], "previewed")

    def test_completed_acquisitions_are_listed_with_verified_artifact_paths(self):
        from evo_experiments.acquisition_workflow import create_acquisition_preview
        from evo_experiments.artifact_acquisition import manifest_digest
        manifest = _manifest()
        manifest["manifest_sha256"] = manifest_digest(manifest)
        destination = str(Path(self.temp.name) / "models")
        job = create_acquisition_preview(
            self.app.state.store.db, self.app.state.store.lock, manifest, destination,
        )
        result = {
            "destination": destination + "/ggml-org--Qwen4-35B-A3B-GGUF/" + manifest["revision"],
            "artifacts": [{
                "path": "Qwen4-Q4_K_M.gguf", "size_bytes": 4,
                "sha256": manifest["artifacts"][0]["sha256"], "status": "verified",
            }],
        }
        with self.app.state.store.lock:
            self.app.state.store.db.execute(
                """UPDATE model_acquisition_jobs SET status='completed',result_json=?
                   WHERE id=?""", (json.dumps(result), job["id"]),
            )
            self.app.state.store.db.commit()
        listed = self._route("/api/v1/hardware/model-acquisitions", "GET")()
        self.assertEqual(len(listed["items"]), 1)
        self.assertEqual(listed["items"][0]["id"], job["id"])
        self.assertEqual(listed["items"][0]["result"]["artifacts"][0]["path"], "Qwen4-Q4_K_M.gguf")

    def test_approval_endpoint_claims_exact_preview_and_queues_background_acquisition(self):
        from evo_experiments.acquisition_workflow import create_acquisition_preview
        from evo_experiments.artifact_acquisition import manifest_digest
        manifest = _manifest()
        manifest["manifest_sha256"] = manifest_digest(manifest)
        destination = str(Path(self.temp.name) / "models")
        job = create_acquisition_preview(
            self.app.state.store.db, self.app.state.store.lock, manifest, destination,
        )

        class CaptureExecutor:
            def __init__(self):
                self.function = None
                self.args = None
            def submit(self, function, *args):
                self.function = function
                self.args = args
                return None

        executor = CaptureExecutor()
        self.app.state.acquisition_executor = executor
        request = type("Request", (), {
            "approved": True, "manifest_sha256": job["manifest_sha256"],
            "destination": destination,
        })()
        result = self._route(
            "/api/v1/hardware/model-acquisitions/{job_id}/approve", "POST"
        )(job["id"], request)
        self.assertEqual(result["status"], "acquiring")
        self.assertEqual(result["id"], job["id"])
        self.assertIsNotNone(executor.function)
        self.assertEqual(executor.args[2], job["id"])
        self.assertEqual(executor.args[3], manifest)
        self.assertEqual(executor.args[4], destination)


if __name__ == "__main__":
    unittest.main()
