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
        "disk_reserve_bytes": 0,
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

    def test_profile_experiment_candidate_endpoint_is_read_only_and_uses_gguf_context(self):
        from evo_experiments.intelligence import save_profile
        profile = {
            "name": "Candidate fixture", "model": "Qwen4 test",
            "model_file": str(Path(self.temp.name) / "model.gguf"),
            "runtime": "llama.cpp", "executable_path": "/usr/bin/llama-server",
            "allowed_arguments": [
                "--model", str(Path(self.temp.name) / "model.gguf"),
                "--port", "19001", "--ctx-size", "8192",
                "--cache-type-k", "f16", "--cache-type-v", "f16",
                "--batch-size", "512", "--ubatch-size", "128",
            ],
            "context_size": 8192, "layers": 40, "kv_heads": 8, "head_dim": 128,
            "key_bytes": 2, "value_bytes": 2, "resident_vram_mib": 6000,
            "estimated_ram_mib": 8000, "gpu_layers": "30",
            "kv_cache_k": "f16", "kv_cache_v": "f16",
            "batch_size": 512, "ubatch_size": 128,
            "kv_cache_placement": "gpu",
        }
        with self.app.state.lab_db.lock:
            saved = save_profile(self.app.state.lab_db.connection, profile)
        with patch("evo_core.api.sample_nvidia_smi", return_value={
            "gpu_memory_total_mib": 16303, "gpu_memory_used_mib": 2000,
            "ram_available_bytes": 20 * 1024 ** 3,
        }), patch("evo_core.api.inspect_gguf", return_value={"trained_context_length": 32768}):
            result = self._route(
                "/api/v1/hardware/profiles/{profile_id}/experiment-candidates", "GET"
            )(saved["id"])
        names = {item["name"] for item in result["candidates"]}
        self.assertIn("context-16384", names)
        self.assertIn("kv-q8_0", names)
        self.assertFalse(result["safety"]["profile_modified"])
        self.assertFalse(result["safety"]["runtime_launched"])
        with self.app.state.lab_db.lock:
            persisted = self.app.state.lab_db.connection.execute(
                "SELECT context_size FROM runtime_profiles WHERE id=?", (saved["id"],)
            ).fetchone()
        self.assertEqual(persisted["context_size"], 8192)

    def test_deployment_environment_fingerprint_records_driver_and_host_evidence(self):
        sample = {"gpu_name": "RTX Test", "sampled_at": "2026-12-04T00:00:00Z"}
        completed = type("Completed", (), {"returncode": 0, "stdout": "620.70.06\n"})()
        with patch("evo_core.managed_runtime_api.sample_nvidia_smi", return_value=sample), patch(
            "evo_core.managed_runtime_api.shutil.which", return_value="/usr/bin/nvidia-smi"
        ), patch("evo_core.managed_runtime_api.subprocess.run", return_value=completed) as run:
            evidence = _deployment_environment_evidence()
        self.assertEqual(evidence["gpu_name"], "RTX Test")
        self.assertEqual(evidence["driver_version"], "620.70.06")
        self.assertEqual(evidence["driver_version_evidence"], "nvidia-smi_query")
        self.assertTrue(evidence["platform"])
        self.assertTrue(evidence["python_version"])
        self.assertGreaterEqual(run.call_count, 1)
        self.assertEqual(
            run.call_args_list[-1].args[0],
            ["/usr/bin/nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
        )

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
                type("Request", (), {"destination": destination, "quantization": "Q4_K_M",
                                     "repository": None})()
            )
        self.assertEqual(result["status"], "previewed")
        self.assertEqual(result["manifest_sha256"], manifest["manifest_sha256"])
        self.assertEqual(result["manifest"], manifest)
        self.assertFalse(Path(destination).exists())

    def test_preview_scopes_discovery_and_manifest_to_the_requested_repository(self):
        # Owner decision 2026-12-09: acquisition serves any well-formed
        # Hugging Face repository — this one is deliberately not on any
        # reviewed shortlist. An explicit repository scopes discovery to
        # that repo and reaches the manifest builder.
        manifest = _manifest()
        from evo_experiments.artifact_acquisition import manifest_digest
        manifest["manifest_sha256"] = manifest_digest(manifest)
        destination = str(Path(self.temp.name) / "not-created")
        captured = {}

        def fake_discovery(**kwargs):
            captured["discovery"] = kwargs
            return {"discovery": "fixture"}

        def fake_manifest(report, *, quantization, repository):
            captured["quantization"] = quantization
            captured["repository"] = repository
            return manifest

        with (
            patch("evo_core.api.sample_nvidia_smi", return_value={}),
            patch("evo_core.api.build_discovery_report", side_effect=fake_discovery),
            patch("evo_core.api.build_acquisition_manifest", side_effect=fake_manifest),
        ):
            result = self._route("/api/v1/hardware/model-acquisitions/preview", "POST")(
                type("Request", (), {"destination": destination, "quantization": "Q4_K_M",
                                     "repository": "community/some-model-GGUF"})()
            )
        self.assertEqual(captured["discovery"].get("repositories"),
                         ("community/some-model-GGUF",))
        self.assertEqual(captured["quantization"], "Q4_K_M")
        self.assertEqual(captured["repository"], "community/some-model-GGUF")
        self.assertEqual(result["status"], "previewed")
        self.assertFalse(Path(destination).exists())

    def test_preview_rejects_malformed_repository_ids_before_any_network_call(self):
        from fastapi import HTTPException
        request = type("Request", (), {
            "destination": str(Path(self.temp.name) / "x"),
            "quantization": "Q4_K_M",
            "repository": "not-a-valid-id",
        })()
        with (
            patch("evo_core.api.sample_nvidia_smi", return_value={}),
            patch("evo_core.api.build_discovery_report") as discovery,
        ):
            with self.assertRaises(HTTPException) as ctx:
                self._route("/api/v1/hardware/model-acquisitions/preview", "POST")(request)
        self.assertEqual(ctx.exception.status_code, 422)
        discovery.assert_not_called()

    def test_discovery_endpoint_scopes_to_a_requested_repository(self):
        # Owner decision 2026-12-09: acquisition covers any well-formed
        # Hugging Face repository. The discovery endpoint scopes to one
        # repository on demand so acquisition cards can present a repo's
        # own quantization sets without bloating shared discovery.
        from fastapi import HTTPException
        captured = {}

        def fake_discovery(**kwargs):
            captured["discovery"] = kwargs
            return {"repositories": [], "quantization_sets": []}

        with (
            patch("evo_core.api.sample_nvidia_smi", return_value={}),
            patch("evo_core.api.build_discovery_report", side_effect=fake_discovery),
        ):
            route = self._route("/api/v1/hardware/model-discovery", "GET")
            result = route(destination="/mnt/evo-ssd/evo/models",
                           repository="community/some-model-GGUF")
        self.assertEqual(captured["discovery"].get("repositories"),
                         ("community/some-model-GGUF",))
        self.assertEqual(result["repositories"], [])
        with self.assertRaises(HTTPException) as ctx:
            route(destination="/mnt/evo-ssd/evo/models", repository="bad id")
        self.assertEqual(ctx.exception.status_code, 422)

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
