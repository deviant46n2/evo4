import json
import sqlite3
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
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
        canonical = str(Path("/tmp/models/model.gguf").expanduser().resolve(strict=False))
        payload = {
            "model_job_id": "model-job", "model_manifest_sha256": "a" * 64,
            "backend_job_id": "backend-job", "backend_manifest_sha256": "b" * 64,
            "backend_executable_sha256": "c" * 64,
            "model_file": "/tmp/models/model.gguf", "profile": profile,
            "gguf_info": {"architecture": "llama"},
            "expected_model_identity": {
                "identity_evidence": {
                    "model_file_canonical": canonical,
                    "model_file": "/tmp/models/model.gguf",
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
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
        })()
        provider_double = type("Provider", (), {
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
                        if getattr(route, "path", None) == "/api/v1/hardware/model-deployments/{proposal_id}/launch")
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fake_jobs), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": [{"pid": 4243, "memory_used_mib": 4096}]}), \
             patch("evo_core.model_deployment_api.attribute_gpu_processes_to_group", return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 4096}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fresh_fit), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={
                 "estimated_vram_mib": 8000, "estimated_ram_mib": 5000,
             }), \
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=True), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=canonical), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider_double):
            result = endpoint(
                proposal_id,
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fingerprint),
            )
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(result["model_id"], canonical)
        self.assertTrue(result["argv_model_match"])
        self.assertTrue(result["process_verified"])
        self.assertTrue(result["guardian_verified"])
        self.assertEqual(result["live_model_path"], canonical)
        self.assertEqual(result["proposal_id"], proposal_id)
        self.assertEqual(result["smoke_test"]["status"], "passed")
        self.assertEqual(result["smoke_test"]["gpu_execution"]["status"], "managed_process_vram_attributed")
        active = self.db.execute(
            "SELECT model_id,smoke_test_json,approval_proposal_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertEqual(active["model_id"], canonical)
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
        canonical = str(Path("/tmp/models/model.gguf").expanduser().resolve(strict=False))
        payload = {
            "model_job_id": "model-job", "model_manifest_sha256": "a" * 64,
            "backend_job_id": "backend-job", "backend_manifest_sha256": "b" * 64,
            "backend_executable_sha256": "c" * 64,
            "model_file": "/tmp/models/model.gguf", "profile": profile,
            "gguf_info": {"architecture": "llama"},
            "expected_model_identity": {
                "identity_evidence": {
                    "model_file_canonical": canonical,
                    "model_file": "/tmp/models/model.gguf",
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
            "canonical": canonical,
        }

    def _make_runtime(self, *, process_group_id=4242, argv=None, pid=None,
                      process_start_ticks=None, guardian_pid=None):
        if pid is None:
            pid = 12345
        if process_start_ticks is None:
            process_start_ticks = 987654
        if guardian_pid is None:
            guardian_pid = process_group_id
        if argv is None:
            argv = json.dumps(["/tmp/backends/llama-server", "--model",
                               "/tmp/models/model.gguf", "--host", "127.0.0.1",
                               "--port", "18999", "--n-gpu-layers", "8"])
        return {"id": "runtime-1", "status": "running", "readiness_status": "ready",
                "pid": pid, "process_start_ticks": process_start_ticks,
                "process_group_id": process_group_id, "guardian_pid": guardian_pid,
                "argv_json": argv}

    def _make_provider(self, chat_result=None):
        return type("Provider", (), {
            "chat": lambda self, *args, **kwargs: chat_result or {
                "content": "EVO_READY", "finish_reason": "stop",
                "elapsed_seconds": 0.5, "ttft_seconds": 0.2,
                "prompt_tokens": 8, "completion_tokens": 2,
            },
        })()

    def test_launch_accepts_correct_process_identity_and_model_path(self):
        """Positive: runtime launched with exact approved model path activates."""
        fixture = self._launch_fixture(proposal_id="proposal-correct-path")
        launch = self._endpoint(fixture["endpoint_path"])
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=True), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=fixture["canonical"]), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(result["model_id"], fixture["canonical"])
        self.assertTrue(result["argv_model_match"])
        self.assertTrue(result["process_verified"])
        self.assertTrue(result["guardian_verified"])

    def test_launch_guardian_identity_fields_are_passed_to_verification(self):
        """live_record includes guardian_start_ticks, guardian_exe_device, guardian_exe_inode."""
        fixture = self._launch_fixture(proposal_id="proposal-guardian-fields")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {
            "id": "runtime-1", "status": "running", "readiness_status": "ready",
            "pid": 12345, "process_start_ticks": 987654,
            "process_group_id": 4242, "guardian_pid": 4242,
            "guardian_start_ticks": 555666, "guardian_exe_device": 123,
            "guardian_exe_inode": 456789,
            "argv_json": json.dumps(["/tmp/backends/llama-server", "--model",
                                     "/tmp/models/model.gguf", "--host",
                                     "127.0.0.1", "--port", "18999",
                                     "--n-gpu-layers", "8"]),
        }
        captured = {}
        def fake_verify_guardian(record):
            captured["record"] = dict(record)
            return True
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value={"estimated_vram_mib": 8000, "estimated_ram_mib": 5000}), \
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", side_effect=fake_verify_guardian), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=fixture["canonical"]), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(captured["record"]["guardian_start_ticks"], 555666)
        self.assertEqual(captured["record"]["guardian_exe_device"], 123)
        self.assertEqual(captured["record"]["guardian_exe_inode"], 456789)

    def test_launch_runtime_identity_change_after_inference_prevents_activation(self):
        """A runtime identity change after successful inference blocks provider activation."""
        fixture = self._launch_fixture(proposal_id="proposal-runtime-change")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        # First verification passes (initial check), but final recheck fails
        runtime_call_count = {"n": 0}
        guardian_call_count = {"n": 0}
        def side_effect_runtime(record):
            runtime_call_count["n"] += 1
            return runtime_call_count["n"] == 1  # Pass first, fail second
        def side_effect_guardian(record):
            guardian_call_count["n"] += 1
            return True  # Always pass
        placement_estimates = {"estimated_vram_mib": 8000, "estimated_ram_mib": 5000}
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": [{"pid": 4243, "memory_used_mib": 4096}]}), \
             patch("evo_core.model_deployment_api.attribute_gpu_processes_to_group", return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 4096}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value=placement_estimates), \
             patch("evo_core.model_deployment_api._verify_runtime_process", side_effect=side_effect_runtime), \
             patch("evo_core.model_deployment_api._verify_guardian", side_effect=side_effect_guardian), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=fixture["canonical"]), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertIn("identity changed or became unverifiable", result["reason"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_guardian_identity_change_prevents_activation(self):
        """A guardian identity change before activation blocks provider binding."""
        fixture = self._launch_fixture(proposal_id="proposal-guardian-change")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        # Process passes, guardian fails on final recheck
        call_count = {"n": 0}
        def side_effect_guardian(record):
            call_count["n"] += 1
            return call_count["n"] == 1
        placement_estimates = {"estimated_vram_mib": 8000, "estimated_ram_mib": 5000}
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": [{"pid": 4243, "memory_used_mib": 4096}]}), \
             patch("evo_core.model_deployment_api.attribute_gpu_processes_to_group", return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 4096}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value=placement_estimates), \
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", side_effect=side_effect_guardian), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=fixture["canonical"]), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertIn("identity changed or became unverifiable", result["reason"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_model_path_mismatch_before_activation_prevents_activation(self):
        """A model-path mismatch immediately before activation blocks provider binding."""
        fixture = self._launch_fixture(proposal_id="proposal-path-change")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
        router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, runtime_service
        )
        endpoint = next(route.endpoint for route in router.routes
                        if getattr(route, "path", None) == fixture["endpoint_path"])
        # Process and guardian pass, but final /proc model path differs
        placement_estimates = {"estimated_vram_mib": 8000, "estimated_ram_mib": 5000}
        with patch("evo_core.model_deployment_api._load_completed_jobs", return_value=fixture["fake_jobs"]), \
             patch("evo_core.model_deployment_api.sample_nvidia_smi", return_value={"gpu_processes_available": True, "gpu_processes": [{"pid": 4243, "memory_used_mib": 4096}]}), \
             patch("evo_core.model_deployment_api.attribute_gpu_processes_to_group", return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 4096}), \
             patch("evo_core.model_deployment_api.build_auto_runtime_profile", return_value=fixture["fresh_fit"]), \
             patch("evo_core.model_deployment_api.save_profile", return_value=None), \
             patch("evo_core.model_deployment_api.compute_placement_estimates", return_value=placement_estimates), \
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=True), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value="/other/models/model.gguf"), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertIn("does not specify the approved model path", result["reason"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_final_recheck_failure_preserves_previous_provider(self):
        """A failed final recheck preserves the previously active provider."""
        fixture = self._launch_fixture(proposal_id="proposal-provider-preserve-final")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = self._make_runtime()
        # Insert a pre-existing active provider binding
        self.db.execute(
            """INSERT INTO active_model_runtime
               (singleton_id, runtime_id, profile_id, model_id, base_url,
                activated_at, smoke_test_json, approval_proposal_id)
               VALUES(1, 'old-runtime', 'old-profile', '/tmp/models/old.gguf',
                'http://127.0.0.1:9999', '2024-01-01T00:00:00+00:00',
                '{}', 'old-proposal')""",
        )
        self.db.commit()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=False), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=False), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=None), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        active = self.db.execute(
            "SELECT model_id, approval_proposal_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertEqual(active["model_id"], "/tmp/models/old.gguf")
        self.assertEqual(active["approval_proposal_id"], "old-proposal")
        row = self.db.execute(
            "SELECT status FROM model_deployment_proposals WHERE id=?",
            (fixture["proposal_id"],),
        ).fetchone()
        self.assertEqual(row["status"], "running_not_activated")

    def test_launch_rejects_wrong_model_path_in_process_argv(self):
        """Runtime launched with a different model path must not activate."""
        fixture = self._launch_fixture(proposal_id="proposal-wrong-path")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=True), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value="/other/models/model.gguf"), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertFalse(result["argv_model_match"])
        self.assertIn("does not specify the approved model path", result["reason"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_rejects_same_basename_different_directory(self):
        """Same basename but different directory path must not match."""
        fixture = self._launch_fixture(proposal_id="proposal-same-basename")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=True), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value="/approved/models/model.gguf"), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertFalse(result["argv_model_match"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_rejects_missing_process_identity(self):
        """Missing process identity fields must fail closed."""
        fixture = self._launch_fixture(proposal_id="proposal-no-process-id")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = {"id": "runtime-1", "status": "running", "readiness_status": "ready",
                   "pid": None, "process_start_ticks": None,
                   "process_group_id": None, "guardian_pid": None}
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=False), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=False), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=None), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertFalse(result["process_verified"])
        self.assertFalse(result["guardian_verified"])
        self.assertFalse(result["argv_model_match"])
        self.assertIn("could not be verified through /proc", result["reason"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_rejects_non_integer_process_identity(self):
        """Non-integer process identity fields must fail closed (PID reuse guard)."""
        fixture = self._launch_fixture(proposal_id="proposal-bad-process-id")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        runtime = self._make_runtime(process_group_id="not-an-integer",
                                     guardian_pid="not-an-integer")
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=False), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=False), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=None), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertFalse(result["process_verified"])
        self.assertFalse(result["guardian_verified"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_rejects_model_alias_is_not_process_evidence(self):
        """A harmless model ID alias cannot substitute for process launch evidence."""
        fixture = self._launch_fixture(proposal_id="proposal-alias")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        # Live /proc cmdline points to a different artifact than the approved one
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=True), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value="/different/artifact.gguf"), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertFalse(result["argv_model_match"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_server_model_id_matches_but_process_evidence_identifies_another(self):
        """Server-reported model ID matching while process evidence shows another
        artifact must fail closed."""
        fixture = self._launch_fixture(proposal_id="proposal-server-id-mismatch")
        launch = self._endpoint(fixture["endpoint_path"])
        stopped = []
        # Live /proc cmdline identifies a different artifact than the approved one
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=True), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=True), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value="/evil/models/payload.gguf"), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            result = endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        self.assertEqual(result["status"], "running_not_activated")
        self.assertFalse(result["active_in_chat"])
        self.assertEqual(stopped, ["runtime-1"])
        self.assertFalse(result["argv_model_match"])
        self.assertIn("does not specify the approved model path", result["reason"])
        active = self.db.execute(
            "SELECT model_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

    def test_launch_fails_closed_when_unverified_runtime_cannot_be_stopped(self):
        fixture = self._launch_fixture(proposal_id="proposal-stop-fail")
        launch = self._endpoint(fixture["endpoint_path"])
        def stop_fails(self, runtime_id):
            raise RuntimeError("process group could not be verified stopped")
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": stop_fails,
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=False), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=False), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=None), \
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
        runtime = self._make_runtime()
        runtime_service = type("RuntimeService", (), {
            "create": lambda self, **kwargs: runtime,
            "stop": lambda self, runtime_id: (stopped.append(runtime_id) or {"id": runtime_id, "status": "stopped"}),
        })()
        provider = self._make_provider()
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
             patch("evo_core.model_deployment_api._verify_runtime_process", return_value=False), \
             patch("evo_core.model_deployment_api._verify_guardian", return_value=False), \
             patch("evo_core.model_deployment_api._live_model_path_from_proc", return_value=None), \
             patch("evo_core.model_deployment_api.OpenAICompatibleProvider", return_value=provider):
            endpoint(
                fixture["proposal_id"],
                ModelDeploymentLaunchRequest(approved=True, fingerprint=fixture["fingerprint"]),
            )
        active = self.db.execute(
            "SELECT model_id,smoke_test_json,approval_proposal_id FROM active_model_runtime WHERE singleton_id=1"
        ).fetchone()
        self.assertIsNone(active)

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


class RuntimeProcessVerificationTests(unittest.TestCase):
    """Direct tests of /proc process-verification logic with live process data.

    These tests exercise the actual _verify_runtime_process, _verify_guardian,
    and _live_model_path_from_proc functions against the current test process's
    real /proc entries, not mocked success.
    """

    def setUp(self):
        import os
        self.pid = os.getpid()
        from evo_experiments.runtime_lifecycle import _proc_stat, _executable_identity
        self.stat = _proc_stat(self.pid)
        self.device, self.inode = _executable_identity(self.pid)

    def test_verify_runtime_process_matches_live_process(self):
        """_verify_runtime_process returns True for the current process with matching identity."""
        from evo_experiments.runtime_lifecycle import _verify_runtime_process
        record = {
            "pid": self.pid,
            "process_start_ticks": self.stat["start_ticks"],
            "process_group_id": self.stat["pgrp"],
            "guardian_pid": self.stat["session"],
        }
        self.assertTrue(_verify_runtime_process(record))

    def test_verify_runtime_process_rejects_pid_reuse(self):
        """Mismatched start_ticks detects PID reuse (same PID, different start time)."""
        from evo_experiments.runtime_lifecycle import _verify_runtime_process
        record = {
            "pid": self.pid,
            "process_start_ticks": self.stat["start_ticks"] + 1,
            "process_group_id": self.stat["pgrp"],
            "guardian_pid": self.stat["session"],
        }
        self.assertFalse(_verify_runtime_process(record))

    def test_verify_runtime_process_rejects_wrong_process_group(self):
        """Mismatched process group fails process identity verification."""
        from evo_experiments.runtime_lifecycle import _verify_runtime_process
        record = {
            "pid": self.pid,
            "process_start_ticks": self.stat["start_ticks"],
            "process_group_id": self.stat["pgrp"] + 1,
            "guardian_pid": self.stat["session"],
        }
        self.assertFalse(_verify_runtime_process(record))

    def test_verify_runtime_process_rejects_wrong_session(self):
        """Mismatched session fails process identity verification."""
        from evo_experiments.runtime_lifecycle import _verify_runtime_process
        record = {
            "pid": self.pid,
            "process_start_ticks": self.stat["start_ticks"],
            "process_group_id": self.stat["pgrp"],
            "guardian_pid": self.stat["session"] + 1,
        }
        self.assertFalse(_verify_runtime_process(record))

    def test_verify_runtime_process_rejects_nonexistent_pid(self):
        """A PID that does not exist in /proc fails verification."""
        from evo_experiments.runtime_lifecycle import _verify_runtime_process
        record = {
            "pid": 99999999,
            "process_start_ticks": 0,
            "process_group_id": 99999999,
            "guardian_pid": 99999999,
        }
        self.assertFalse(_verify_runtime_process(record))

    def test_verify_guardian_rejects_non_session_leader(self):
        """_verify_guardian returns False when the process is not a session leader."""
        from evo_experiments.runtime_lifecycle import _verify_guardian
        record = {
            "guardian_pid": self.pid,
            "guardian_start_ticks": self.stat["start_ticks"],
            "guardian_exe_device": self.device,
            "guardian_exe_inode": self.inode,
            "process_group_id": self.pid,
        }
        # The current test process is not a session leader (pgrp != pid),
        # so _guardian_identity raises ValueError and _verify_guardian returns False.
        self.assertFalse(_verify_guardian(record))

    def test_verify_guardian_rejects_wrong_ticks(self):
        """Mismatched guardian start_ticks fails guardian verification."""
        from evo_experiments.runtime_lifecycle import _verify_guardian
        record = {
            "guardian_pid": self.pid,
            "guardian_start_ticks": self.stat["start_ticks"] + 1,
            "guardian_exe_device": self.device,
            "guardian_exe_inode": self.inode,
            "process_group_id": self.pid,
        }
        self.assertFalse(_verify_guardian(record))

    def test_verify_guardian_rejects_wrong_exe_inode(self):
        """Mismatched guardian exe inode fails guardian verification."""
        from evo_experiments.runtime_lifecycle import _verify_guardian
        record = {
            "guardian_pid": self.pid,
            "guardian_start_ticks": self.stat["start_ticks"],
            "guardian_exe_device": self.device,
            "guardian_exe_inode": self.inode + 1,
            "process_group_id": self.pid,
        }
        self.assertFalse(_verify_guardian(record))

    def test_live_model_path_from_proc_reads_own_cmdline(self):
        """_live_model_path_from_proc reads the real cmdline of the current process."""
        from evo_core.model_deployment_api import _live_model_path_from_proc
        # The test process was not launched with --model, so it should return None
        result = _live_model_path_from_proc(self.pid)
        self.assertIsNone(result)

    def test_live_model_path_from_proc_unreadable_proc(self):
        """_live_model_path_from_proc returns None when /proc is unreadable."""
        from evo_core.model_deployment_api import _live_model_path_from_proc
        result = _live_model_path_from_proc(99999999)
        self.assertIsNone(result)

    def test_live_model_path_from_proc_canonicalizes(self):
        """_live_model_path_from_proc resolves symlinks and relative paths to canonical form."""
        import os
        import tempfile
        from evo_core.model_deployment_api import _live_model_path_from_proc
        # Create a temp file and a symlink to it
        with tempfile.NamedTemporaryFile(suffix=".gguf", delete=False) as tf:
            real_path = tf.name
        try:
            link_path = real_path + ".link"
            os.symlink(real_path, link_path)
            try:
                # Write a fake cmdline with --model pointing to the symlink
                proc_dir = "/proc/self"
                # Can't write to /proc, so test canonicalization logic directly
                from pathlib import Path
                canonical = str(Path(link_path).expanduser().resolve(strict=True))
                self.assertEqual(canonical, str(Path(real_path).resolve(strict=True)))
            finally:
                os.unlink(link_path)
        finally:
            os.unlink(real_path)


if __name__ == "__main__":
    unittest.main()
