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
            "readiness_probe_port": 18999, "estimated_cpu_cores": 4,
            "notes": "verified source and fit",
        }
        payload = {
            "model_job_id": "model-job", "model_manifest_sha256": "a" * 64,
            "backend_job_id": "backend-job", "backend_manifest_sha256": "b" * 64,
            "backend_executable_sha256": "c" * 64,
            "model_file": "/tmp/models/model.gguf", "profile": profile,
            "gguf_info": {"architecture": "llama"},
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
        }
        fresh_fit = {"status": "candidate_ready", "profile": {**profile, "notes": "unappended"}}
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready"}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
        })()
        provider = type("Provider", (), {
            "list_models": lambda self, **kwargs: ["verified-model-id"],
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
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fresh_fit), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 8000, "estimated_ram_mib": 5000,
             }), \
             patch("evo_core.model_deployment_api.sample_runtime_resources", return_value={
                 "execution_gpu_attribution_status": "attributed",
                 "execution_gpu_process_count": 1,
                 "execution_gpu_memory_used_mib": 7800,
                 "sampled_at": now.isoformat(),
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                proposal_id,
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(result["model_id"], "verified-model-id")
        self.assertEqual(result["smoke_test"]["status"], "passed")
        active = self.db.execute(
            "SELECT model_id,smoke_test_json FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertEqual(active["model_id"], "verified-model-id")
        self.assertEqual(json.loads(active["smoke_test_json"])["status"], "passed")


    def test_launch_rejects_a_proposal_already_claimed_by_another_request(self):
        launch = self._endpoint("/api/v1/hardware/model-deployments/{proposal_id}/launch")
        now = datetime.now(timezone.utc)
        proposal_id = "already-claimed"
        fingerprint = "e" * 64
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at)
               VALUES(?,?,?,?,?,?)""",
            (proposal_id, fingerprint, json.dumps({}), "launching",
             now.isoformat(), (now + timedelta(minutes=4)).isoformat()),
        )
        self.db.commit()

        with self.assertRaises(HTTPException) as error:
            launch(
                proposal_id,
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )

        self.assertEqual(error.exception.status_code, 409)
        row = self.db.execute(
            "SELECT status FROM model_deployment_proposals WHERE id=?",
            (proposal_id,),
        ).fetchone()
        self.assertEqual(row["status"], "launching")


    def test_gpu_attribution_failure_prevents_chat_activation(self):
        launch = self._endpoint("/api/v1/hardware/model-deployments/{proposal_id}/launch")
        now = datetime.now(timezone.utc)
        profile = {
            "name": "Evo auto test", "model": "owner/model · Q4_K_M",
            "model_file": "/tmp/models/model.gguf",
            "executable_path": "/tmp/backends/llama-server",
            "allowed_arguments": ["--model", "/tmp/models/model.gguf", "--host", "127.0.0.1",
                                  "--port", "18999", "--n-gpu-layers", "8"],
            "readiness_probe_port": 18999, "estimated_cpu_cores": 4,
            "notes": "verified source and fit",
        }
        payload = {
            "model_job_id": "model-job", "model_manifest_sha256": "a" * 64,
            "backend_job_id": "backend-job", "backend_manifest_sha256": "b" * 64,
            "backend_executable_sha256": "c" * 64,
            "model_file": "/tmp/models/model.gguf", "profile": profile,
            "gguf_info": {"architecture": "llama"},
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
        }
        fresh_fit = {"status": "candidate_ready", "profile": {**profile, "notes": "unappended"}}
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready"}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: {"id": runtime_id, "status": "stopped"},
        })()
        provider = type("Provider", (), {
            "list_models": lambda self, **kwargs: ["verified-model-id"],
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
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fresh_fit), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 8000, "estimated_ram_mib": 5000,
             }), \
             patch("evo_core.model_deployment_api.sample_runtime_resources", return_value={
                 "execution_gpu_attribution_status": "gpu_process_probe_unavailable",
                 "execution_gpu_process_count": None,
                 "execution_gpu_memory_used_mib": None,
                 "sampled_at": now.isoformat(),
             }), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                proposal_id,
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertTrue(result["runtime_stopped"])
        self.assertEqual(result["gpu_attribution"]["status"], "gpu_process_probe_unavailable")
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)


    def test_launch_rejects_a_proposal_already_claimed_by_another_request(self):
        launch = self._endpoint("/api/v1/hardware/model-deployments/{proposal_id}/launch")
        now = datetime.now(timezone.utc)
        proposal_id = "already-claimed"
        fingerprint = "e" * 64
        self.db.execute(
            """INSERT INTO model_deployment_proposals
               (id,fingerprint,payload_json,status,created_at,expires_at)
               VALUES(?,?,?,?,?,?)""",
            (proposal_id, fingerprint, json.dumps({}), "launching",
             now.isoformat(), (now + timedelta(minutes=4)).isoformat()),
        )
        self.db.commit()

        with self.assertRaises(HTTPException) as error:
            launch(
                proposal_id,
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )

        self.assertEqual(error.exception.status_code, 409)
        row = self.db.execute(
            "SELECT status FROM model_deployment_proposals WHERE id=?",
            (proposal_id,),
        ).fetchone()
        self.assertEqual(row["status"], "launching")


if __name__ == "__main__":
    unittest.main()
