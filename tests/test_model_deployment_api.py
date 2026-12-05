import json
import sqlite3
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException

from evo_core.model_deployment_api import (
    ModelDeploymentFitRequest,
    ModelDeploymentLaunchRequest,
    build_model_deployment_router,
)


class ModelDeploymentRouterTests(unittest.TestCase):
    def setUp(self):
        self.acquisition = sqlite3.connect(":memory:")
        self.acquisition.row_factory = sqlite3.Row
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, object()
        )

    def tearDown(self):
        self.acquisition.close()
        self.db.close()

    def _endpoint(self, path, method="POST"):
        return next(
            route.endpoint for route in self.router.routes
            if getattr(route, "path", None) == path and method in route.methods
        )


    def test_deployment_proposal_status_is_durable_and_readable(self):
        proposal_id = "status-proposal"
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at)
               VALUES(?,?,?,?,?,?)""",
            (proposal_id, "a" * 64, json.dumps({}), "launching",
             datetime.now(timezone.utc).isoformat(),
             (datetime.now(timezone.utc) + timedelta(minutes=4)).isoformat()),
        )
        self.db.commit()
        endpoint = self._endpoint(
            "/api/v1/hardware/model-deployments/proposals/{proposal_id}", "GET"
        )
        result = endpoint(proposal_id)
        self.assertEqual(result["id"], proposal_id)
        self.assertEqual(result["status"], "launching")
        with self.assertRaises(HTTPException) as missing:
            endpoint("missing-proposal")
        self.assertEqual(missing.exception.status_code, 404)


    def test_active_runtime_starts_unconfigured_and_can_be_cleared(self):
        active = self._endpoint("/api/v1/hardware/model-deployments/active", "GET")
        clear = self._endpoint("/api/v1/hardware/model-deployments/active", "DELETE")
        self.assertEqual(active(), {"active": False})
        self.assertEqual(clear(), {"active": False, "runtime_stopped": False})

    def test_fit_preview_requires_completed_model_and_backend_jobs(self):
        fit = self._endpoint("/api/v1/hardware/model-deployments/fit-preview")
        request = ModelDeploymentFitRequest(
            model_acquisition_job_id="missing-model",
            backend_install_job_id="missing-backend",
        )
        with self.assertRaises(HTTPException) as error:
            fit(request)
        self.assertEqual(error.exception.status_code, 409)

    def test_launch_requires_explicit_approval_and_a_current_proposal(self):
        launch = self._endpoint("/api/v1/hardware/model-deployments/{proposal_id}/launch")
        denied = ModelDeploymentLaunchRequest(approved=False, fingerprint="a" * 64)
        with self.assertRaises(HTTPException) as error:
            launch("missing-proposal", denied)
        self.assertEqual(error.exception.status_code, 409)
        approved = ModelDeploymentLaunchRequest(approved=True, fingerprint="a" * 64)
        with self.assertRaises(HTTPException) as error:
            launch("missing-proposal", approved)
        self.assertEqual(error.exception.status_code, 404)

    def test_fit_preview_persists_exact_model_backend_and_profile_fingerprint(self):
        fit = self._endpoint("/api/v1/hardware/model-deployments/fit-preview")
        fake_jobs = {
            "model_row": {"manifest_sha256": "a" * 64},
            "model_manifest": {"repository": "owner/model-GGUF", "revision": "rev123",
                               "quantization": "Q4_K_M"},
            "model_result": {"destination": "/tmp/models"},
            "model_artifacts": [{"path": "/tmp/models/model.gguf", "sha256": "b" * 64,
                                 "size_bytes": 1234}],
            "model_file": "/tmp/models/model.gguf",
            "backend_row": {"manifest_sha256": "c" * 64},
            "backend_manifest": {"repository": "ggml-org/llama.cpp", "tag": "b5000"},
            "backend_result": {"executable_path": "/tmp/backends/llama-server"},
            "backend_evidence": {"status": "verified"},
            "executable_path": "/tmp/backends/llama-server",
            "executable_sha256": "d" * 64,
        }
        profile = {
            "name": "Evo auto test", "model": "owner/model · Q4_K_M",
            "model_file": "/tmp/models/model.gguf",
            "executable_path": "/tmp/backends/llama-server",
            "allowed_arguments": ["--model", "/tmp/models/model.gguf"],
            "readiness_probe_port": 18999,
        }
        fit_result = {
            "status": "candidate_ready", "profile": profile,
            "selected": {"gpu_layers": 12, "context_size": 4096,
                         "kv_cache_placement": "gpu", "moe_cache_mib": 0},
            "estimates": {"estimated_vram_mib": 8000, "estimated_ram_mib": 5000,
                          "kv_cache_mib": 512},
            "hardware_budget": {"free_vram_mib": 12000, "available_ram_mib": 18000,
                                "vram_reserve_mib": 1536, "ram_reserve_mib": 4096},
            "limitations": [],
        }
        request = ModelDeploymentFitRequest(
            model_acquisition_job_id="model-job", backend_install_job_id="backend-job"
        )
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fake_jobs), \
             patch("evo_core.model_deployment_api.inspect_gguf_set", return_value={
                 "architecture": "llama", "layers": 32, "shard_files": ["/tmp/models/model.gguf"]
             }) as inspect, \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fit_result):
            result = fit(request)
        self.assertEqual(result["status"], "candidate_ready")
        self.assertEqual(result["model"], "model-GGUF · Q4_K_M")
        inspect.assert_called_once_with(["/tmp/models/model.gguf"])
        row = self.db.execute(
            "SELECT fingerprint,payload_json,status FROM model_deployment_proposals WHERE id=?",
            (result["proposal_id"],),
        ).fetchone()
        self.assertEqual(row["fingerprint"], result["fingerprint"])
        self.assertEqual(row["status"], "previewed")
        payload = json.loads(row["payload_json"])
        self.assertEqual(payload["model_manifest_sha256"], "a" * 64)
        self.assertEqual(payload["backend_manifest_sha256"], "c" * 64)
        self.assertEqual(payload["profile"]["notes"].count("owner/model-GGUF"), 1)

    def test_approved_launch_requires_real_inference_before_chat_activation(self):
        launch = self._endpoint("/api/v1/hardware/model-deployments/{proposal_id}/launch")
        now = datetime.now(timezone.utc)
        profile = {
            "name": "Evo auto test", "model": "owner/model · Q4_K_M",
            "model_file": "/tmp/models/model.gguf",
            "executable_path": "/tmp/backends/llama-server",
            "allowed_arguments": ["--model", "/tmp/models/model.gguf", "--host", "127.0.0.1",
                                  "--port", "18999", "--n-gpu-layers", "8"],
            "readiness_probe_port": 18999, "estimated_cpu_cores": 4, "gpu_layers": "8", "layers": 32,
            "notes": "verified source and fit",
        }
        payload = {
            "model_job_id": "model-job", "model_manifest_sha256": "a" * 64,
            "backend_job_id": "backend-job", "backend_manifest_sha256": "b" * 64,
            "backend_executable_sha256": "c" * 64,
            "model_file": "/tmp/models/model.gguf", "profile": profile,
            "gguf_info": {"architecture": "llama"},
            "expected_model_identity": {
                "identity_evidence": {
                    "model_file": "/tmp/models/model.gguf",
                    "model_file_name": "model.gguf",
                    "model_file_stem": "model",
                },
                "descriptive_metadata": {
                    "repository": "owner/model-GGUF",
                    "revision": "rev123",
                    "quantization": "Q4_K_M",
                },
                "artifact_sha256": "b" * 64,
            },
        }
        fingerprint = "d" * 64
        proposal_id = "proposal-1"
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at)
               VALUES(?,?,?,?,?,?)""",
            (proposal_id, fingerprint, json.dumps(payload), "previewed",
             now.isoformat(), (now + timedelta(minutes=4)).isoformat()),
        )
        self.db.commit()
        fake_jobs = {
            "model_row": {"manifest_sha256": "a" * 64},
            "backend_row": {"manifest_sha256": "b" * 64},
            "model_file": "/tmp/models/model.gguf",
            "executable_path": "/tmp/backends/llama-server",
            "executable_sha256": "c" * 64,
            "backend_evidence": {"status": "verified"},
        }
        fresh_fit = {"status": "candidate_ready", "profile": {**profile, "notes": "unappended"}}
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
        })()
        provider = type("Provider", (), {
            "list_models": lambda self, **kwargs: ["model.gguf"],
            "chat": lambda self, *args, **kwargs: {
                "content": "EVO_READY", "finish_reason": "stop",
                "elapsed_seconds": 0.5, "ttft_seconds": 0.2,
                "prompt_tokens": 8, "completion_tokens": 2,
            },
        })()
        # Replace the opaque service captured by the router with a test double.
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == "/api/v1/hardware/model-deployments/{proposal_id}/launch")
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fake_jobs), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": [{"pid": 4243, "memory_used_mib": 4096}]}), \
             patch("evo_core.model_deployment_api.attribute_gpu_processes_to_group", return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 4096}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fresh_fit), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 8000, "estimated_ram_mib": 5000,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                proposal_id,
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(result["model_id"], "model.gguf")
        self.assertEqual(result["proposal_id"], proposal_id)
        self.assertEqual(result["smoke_test"]["status"], "passed")
        self.assertEqual(result["smoke_test"]["gpu_execution"]["status"], "managed_process_vram_attributed")
        active = self.db.execute(
            "SELECT model_id,smoke_test_json,approval_proposal_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertEqual(active["model_id"], "model.gguf")
        self.assertEqual(active["approval_proposal_id"], proposal_id)
        self.assertEqual(json.loads(active["smoke_test_json"])["status"], "passed")
        with self.assertRaises(HTTPException) as duplicate:
            endpoint(
                proposal_id,
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )
        self.assertIn(duplicate.exception.status_code, (404, 409))

    def _launch_fixture(self, proposal_id="proposal-identity"):
        """Build a launch endpoint with a proposal carrying expected_model_identity."""
        now = datetime.now(timezone.utc)
        profile = {
            "name": "Evo auto test", "model": "owner/model · Q4_K_M",
            "model_file": "/tmp/models/model.gguf",
            "executable_path": "/tmp/backends/llama-server",
            "allowed_arguments": ["--model", "/tmp/models/model.gguf", "--host", "127.0.0.1",
                                  "--port", "18999", "--n-gpu-layers", "8"],
            "readiness_probe_port": 18999, "estimated_cpu_cores": 4, "gpu_layers": "8", "layers": 32,
            "notes": "verified source and fit",
        }
        payload = {
            "model_job_id": "model-job", "model_manifest_sha256": "a" * 64,
            "backend_job_id": "backend-job", "backend_manifest_sha256": "b" * 64,
            "backend_executable_sha256": "c" * 64,
            "model_file": "/tmp/models/model.gguf", "profile": profile,
            "gguf_info": {"architecture": "llama"},
            "expected_model_identity": {
                "identity_evidence": {
                    "model_file": "/tmp/models/model.gguf",
                    "model_file_name": "model.gguf",
                    "model_file_stem": "model",
                },
                "descriptive_metadata": {
                    "repository": "owner/model-GGUF",
                    "revision": "rev123",
                    "quantization": "Q4_K_M",
                },
                "artifact_sha256": "b" * 64,
            },
        }
        fingerprint = "e" * 64
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at)
               VALUES(?,?,?,?,?,?)""",
            (proposal_id, fingerprint, json.dumps(payload), "previewed",
             now.isoformat(), (now + timedelta(minutes=4)).isoformat()),
        )
        self.db.commit()
        fake_jobs = {
            "model_row": {"manifest_sha256": "a" * 64},
            "backend_row": {"manifest_sha256": "b" * 64},
            "model_file": "/tmp/models/model.gguf",
            "executable_path": "/tmp/backends/llama-server",
            "executable_sha256": "c" * 64,
            "backend_evidence": {"status": "verified"},
        }
        fresh_fit = {"status": "candidate_ready", "profile": {**profile, "notes": "unappended"}}
        return {
            "endpoint_path": "/api/v1/hardware/model-deployments/{proposal_id}/launch",
            "proposal_id": proposal_id,
            "fingerprint": fingerprint,
            "fake_jobs": fake_jobs,
            "fresh_fit": fresh_fit,
            "profile": profile,
        }

    def _make_provider(self, model_ids, chat_result=None):
        return type("Provider", (), {
            "list_models": lambda self, **kwargs: model_ids,
            "chat": lambda self, *args, **kwargs: chat_result or {
                "content": "EVO_READY", "finish_reason": "stop",
                "elapsed_seconds": 0.5, "ttft_seconds": 0.2,
                "prompt_tokens": 8, "completion_tokens": 2,
            },
        })()

    def test_launch_selects_matching_id_from_multiple_reported_ids(self):
        fixture = self._launch_fixture(proposal_id="proposal-multi-match")
        launch = self._endpoint(fixture["endpoint_path"])
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
        })()
        provider = self._make_provider(["other-model", "model.gguf", "another-model"])
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": [{"pid": 4243, "memory_used_mib": 4096}]}), \
             patch("evo_core.model_deployment_api.attribute_gpu_processes_to_group", return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 4096}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 8000, "estimated_ram_mib": 5000,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(result["model_id"], "model.gguf")

    def test_launch_rejects_wrong_model_identity(self):
        fixture = self._launch_fixture(proposal_id="proposal-wrong-id")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider(["other-model"])
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertIn("do not match", result["reason"])
        self.assertEqual(result["reported_model_ids"], ["other-model"])
        self.assertEqual(result["expected_model_identity"]["identity_evidence"]["model_file_name"], "model.gguf")
        active = self.db.execute(
            "SELECT model_id,smoke_test_json,approval_proposal_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_rejects_multiple_ids_none_matching(self):
        fixture = self._launch_fixture(proposal_id="proposal-multi-none")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider(["model-a", "model-b"])
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertIn("do not match", result["reason"])
        self.assertEqual(result["reported_model_ids"], ["model-a", "model-b"])

    def test_launch_fails_closed_when_unverified_runtime_cannot_be_stopped(self):
        fixture = self._launch_fixture(proposal_id="proposal-stop-fail")
        launch = self._endpoint(fixture["endpoint_path"])
        def stop_fails(self, runtime_id):
            raise RuntimeError("process group could not be verified stopped")
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": stop_fails,
        })()
        provider = self._make_provider(["other-model"])
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertFalse(result["runtime_stopped"])
        self.assertIn("could not confirm", result["reason"])
        row = self.db.execute(
            "SELECT status FROM model_deployment_proposals WHERE id=?", (fixture["proposal_id"],)
        ).fetchone()
        self.assertEqual(row["status"], "running_not_activated")

    def test_launch_preserves_existing_provider_on_identity_failure(self):
        fixture = self._launch_fixture(proposal_id="proposal-provider-preserve")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider(["wrong-model"])
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        active = self.db.execute(
            "SELECT model_id,smoke_test_json,approval_proposal_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_rejects_repository_name_alone(self):
        """Repository name must not independently authorize activation."""
        fixture = self._launch_fixture(proposal_id="proposal-repo-name")
        # Server reports only the repository name (descriptive metadata, not identity)
        provider = self._make_provider(["owner/model-GGUF"])
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertEqual(result["matched_model_ids"], [])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_rejects_repository_short_name_alone(self):
        """Repository short name must not independently authorize activation."""
        fixture = self._launch_fixture(proposal_id="proposal-repo-short")
        provider = self._make_provider(["model-GGUF"])
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertEqual(result["matched_model_ids"], [])

    def test_launch_rejects_revision_alone(self):
        """Revision must not independently authorize activation."""
        fixture = self._launch_fixture(proposal_id="proposal-revision")
        provider = self._make_provider(["rev123"])
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertEqual(result["matched_model_ids"], [])

    def test_launch_rejects_quantization_alone(self):
        """Quantization label must not independently authorize activation."""
        fixture = self._launch_fixture(proposal_id="proposal-quantization")
        provider = self._make_provider(["Q4_K_M"])
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertEqual(result["matched_model_ids"], [])

    def test_launch_rejects_different_model_with_same_basename(self):
        """A different model sharing the basename must not match."""
        fixture = self._launch_fixture(proposal_id="proposal-same-basename")
        # Re-insert the proposal with identity pointing to a different file
        self.db.execute(
            "DELETE FROM model_deployment_proposals WHERE id=?", (fixture["proposal_id"],)
        )
        now = datetime.now(timezone.utc)
        profile = fixture["profile"]
        payload = {
            "model_job_id": "model-job", "model_manifest_sha256": "a" * 64,
            "backend_job_id": "backend-job", "backend_manifest_sha256": "b" * 64,
            "backend_executable_sha256": "c" * 64,
            "model_file": "/tmp/models/other-model.gguf", "profile": profile,
            "gguf_info": {"architecture": "llama"},
            "expected_model_identity": {
                "identity_evidence": {
                    "model_file": "/tmp/models/other-model.gguf",
                    "model_file_name": "other-model.gguf",
                    "model_file_stem": "other-model",
                },
                "descriptive_metadata": {
                    "repository": "owner/model-GGUF",
                    "revision": "rev123",
                    "quantization": "Q4_K_M",
                },
                "artifact_sha256": "b" * 64,
            },
        }
        fingerprint = "f" * 64
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at)
               VALUES(?,?,?,?,?,?)""",
            (fixture["proposal_id"], fingerprint, json.dumps(payload), "previewed",
             now.isoformat(), (now + timedelta(minutes=4)).isoformat()),
        )
        self.db.commit()
        # Server reports "model.gguf" but the approved identity is "other-model.gguf"
        fake_jobs = dict(fixture["fake_jobs"])
        fake_jobs["model_file"] = "/tmp/models/other-model.gguf"
        provider = self._make_provider(["model.gguf"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        launch = self._endpoint(fixture["endpoint_path"])
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fake_jobs), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertEqual(result["matched_model_ids"], [])

    def test_launch_rejects_multiple_matching_ids(self):
        """Multiple server-reported IDs matching expected identity is ambiguous → fail closed."""
        fixture = self._launch_fixture(proposal_id="proposal-multi-match-ambiguous")
        # Server reports both the full path and the basename - both match identity evidence
        provider = self._make_provider(["/tmp/models/model.gguf", "model.gguf"])
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertEqual(len(result["matched_model_ids"]), 2)
        self.assertIn("ambiguous", result["reason"])

    def test_launch_rejects_model_alias_without_artifact_identity(self):
        """A model alias that does not correspond to identity evidence must not authorize."""
        fixture = self._launch_fixture(proposal_id="proposal-alias")
        # Server reports a friendly alias, not the model file name/stem/path
        provider = self._make_provider(["Qwen4-35B-A3B"])
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": []}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 0, "estimated_ram_mib": 0,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertEqual(result["matched_model_ids"], [])

    def test_launch_accepts_exact_identity_match_from_llama_cpp_server(self):
        """Positive test: server reporting the model file name matches and activates."""
        fixture = self._launch_fixture(proposal_id="proposal-legitimate")
        provider = self._make_provider(["model.gguf"])
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready", "process_group_id": 4242}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider_double = type("Provider", (), {
            "list_models": lambda self, **kwargs: ["model.gguf"],
            "chat": lambda self, *args, **kwargs: {
                "content": "EVO_READY", "finish_reason": "stop",
                "elapsed_seconds": 0.5, "ttft_seconds": 0.2,
                "prompt_tokens": 8, "completion_tokens": 2,
            },
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": [{"pid": 4243, "memory_used_mib": 4096}]}), \
             patch("evo_core.model_deployment_api.attribute_gpu_processes_to_group", return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 4096}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 8000, "estimated_ram_mib": 5000,
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider_double):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(result["model_id"], "model.gguf")
        self.assertEqual(result["matched_model_ids"], ["model.gguf"])
        active = self.db.execute(
            "SELECT model_id,smoke_test_json,approval_proposal_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertEqual(active["model_id"], "model.gguf")
        self.assertEqual(json.loads(active["smoke_test_json"])["status"], "passed")

    def test_startup_reconciles_interrupted_launch_and_stops_its_runtime(self):
        proposal_id = "interrupted-proposal"
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at,runtime_id)
               VALUES(?,?,?,?,?,?,?)""",
            (proposal_id, "a" * 64, json.dumps({}), "launching",
             datetime.now(timezone.utc).isoformat(),
             (datetime.now(timezone.utc) + timedelta(minutes=4)).isoformat(),
             "runtime-recovered"),
        )
        self.db.commit()
        stopped = []
        runtime_service = type("RuntimeService", (), {
            "list": lambda self: [{
                "id": "runtime-recovered",
                "approval_proposal_id": proposal_id,
                "status": "running",
            }],
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()

        build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )

        self.assertEqual(stopped, ["runtime-recovered"])
        row = self.db.execute(
            "SELECT status,runtime_id,error FROM model_deployment_proposals WHERE id=?",
            (proposal_id,),
        ).fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["runtime_id"], "runtime-recovered")
        self.assertIn("interrupted", row["error"].lower())


    def test_unverified_interrupted_runtime_blocks_new_deployment_previews(self):
        proposal_id = "needs-runtime-recovery"
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at)
               VALUES(?,?,?,?,?,?)""",
            (proposal_id, "a" * 64, json.dumps({}), "recovery_required",
             datetime.now(timezone.utc).isoformat(),
             (datetime.now(timezone.utc) + timedelta(minutes=4)).isoformat()),
        )
        self.db.commit()
        stop_attempts = []
        def stop_unverified(self, runtime_id):
            stop_attempts.append(runtime_id)
            raise RuntimeError("process group could not be verified stopped")
        runtime_service = type("RuntimeService", (), {
            "list": lambda self: [{
                "id": "runtime-uncertain",
                "approval_proposal_id": proposal_id,
                "status": "recovery_required",
            }],
            "stop": stop_unverified,
        })()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        fit = next(route.endpoint for route in router.routes
                   if getattr(route, "path", None) == "/api/v1/hardware/model-deployments/fit-preview")
        with self.assertRaises(HTTPException) as error:
            fit(ModelDeploymentFitRequest(
                model_acquisition_job_id="model-job",
                backend_install_job_id="backend-job",
            ))
        self.assertEqual(error.exception.status_code, 409)
        self.assertIn("requires recovery", error.exception.detail)
        self.assertTrue(stop_attempts)
        row = self.db.execute(
            "SELECT status FROM model_deployment_proposals WHERE id=?",
            (proposal_id,),
        ).fetchone()
        self.assertEqual(row["status"], "recovery_required")


if __name__ == "__main__":
    unittest.main()
