import asyncio
import json
import sys
import threading
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

try:
    from fastapi import FastAPI
    from evo_core.api import RuntimeProfileInput, SchedulerJobInput, create_app
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False


@unittest.skipUnless(FASTAPI_AVAILABLE, "FastAPI desktop dependencies are not installed")
class HardwareApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.config = root / "config.toml"
        self.config.write_text(
            f'[server]\nbase_url="http://user:secret@127.0.0.1:18997/v1?api_key=secret"\nmodel="test-model"\n'
            f'[experiment]\ndatabase="{root / "evo.sqlite3"}"\n',
            encoding="utf-8",
        )
        self.app = create_app(self.config)
        self.routes = {route.path: route.endpoint for route in self.app.routes if hasattr(route, "endpoint")}

    def tearDown(self):
        self.app.state.assistant.close()
        self.app.state.lab_db.close()
        self.temp.cleanup()

    def test_memory_search_preview_exposes_ranked_evidence(self):
        store = self.app.state.assistant.store
        store.add_memory("The local Qwen model uses CUDA for inference",
                         category="models", tags=["llama.cpp"], source="user")
        endpoint = self.routes["/api/v1/memories/search"]
        payload = endpoint(q="Qwen CUDA inference", limit=5)
        self.assertEqual(payload["count"], 1)
        self.assertIn("no embeddings", payload["retrieval"])
        self.assertIn("content:", payload["matches"][0]["reason"])
        self.assertGreater(payload["matches"][0]["coverage"], 0)

    def test_memory_review_endpoint_is_read_only_and_labels_lexical_suggestions(self):
        store = self.app.state.assistant.store
        first = store.add_memory("RTX 5070 Ti has 16 GB VRAM and CUDA support",
                                 category="hardware", source="user")
        second = store.add_memory("RTX 5070 Ti has 16 GB VRAM with CUDA support",
                                  category="hardware", source="user")
        before = {row["id"]: row["access_count"] for row in store.list_memories(10)}
        payload = self.routes["/api/v1/memories/review"](limit=10)
        self.assertFalse(payload["mutates_memory"])
        self.assertIn("no embeddings", payload["method"])
        self.assertEqual(payload["count"], 1)
        pair = payload["suggestions"][0]
        self.assertEqual({pair["left"]["id"], pair["right"]["id"]}, {first, second})
        after = {row["id"]: row["access_count"] for row in store.list_memories(10)}
        self.assertEqual(before, after)

    def _route(self, path, method):
        # FastAPI >=0.137 keeps included routers as lazy _IncludedRouter
        # nodes instead of flattening their APIRoutes into app.routes.
        # Walk that tree so tests can resolve endpoints across both layouts.
        def iter_routes(routes):
            for route in routes:
                included = getattr(route, "original_router", None)
                if included is not None:
                    yield from iter_routes(included.routes)
                else:
                    yield route

        return next(
            route.endpoint for route in iter_routes(self.app.routes)
            if getattr(route, "path", None) == path
            and method in (getattr(route, "methods", None) or set())
        )

    def test_hardware_current_defers_background_work_on_sustained_full_memory_stalls(self):
        sample = {
            "gpu_available": False, "ram_used_percent": 55,
            "ram_available_bytes": 8 * 1024**3,
            "memory_psi_some_10": 8.0, "memory_psi_some_60": 4.0,
            "memory_psi_full_10": 1.25, "memory_psi_full_60": 0.5,
            "gpu_processes": [],
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            result = self._route("/api/v1/hardware/current", "GET")()
        self.assertEqual(result["budget"]["background_work"], "defer")
        warning = next(item for item in result["warnings"] if item["code"] == "memory_stall_pressure")
        self.assertEqual(warning["level"], "warning")
        self.assertIn("full memory stalls", warning["message"])

    def test_hardware_current_does_not_treat_swap_use_alone_as_memory_pressure(self):
        sample = {
            "gpu_available": False, "ram_used_percent": 55,
            "ram_available_bytes": 8 * 1024**3,
            "swap_total_bytes": 8 * 1024**3, "swap_used_percent": 75,
            "memory_psi_full_10": 0.0, "gpu_processes": [],
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            result = self._route("/api/v1/hardware/current", "GET")()
        self.assertEqual(result["budget"]["background_work"], "limited")
        self.assertNotIn("memory_stall_pressure", [item["code"] for item in result["warnings"]])

    def test_runtime_profiles_can_be_created_updated_and_estimated_without_launching(self):
        create = self._route("/api/v1/hardware/profiles", "POST")
        model_file = Path(self.temp.name) / "qwen-test.gguf"
        model_file.write_bytes(b"x" * (2 * 1024 * 1024))
        payload = RuntimeProfileInput(
            name="Qwen local baseline", model="Qwen 27B", model_file=str(model_file),
            runtime="llama.cpp", context_size=65536, layers=64, kv_heads=8, head_dim=128,
            key_bytes=1, value_bytes=1, resident_vram_mib=4096, estimated_ram_mib=8192,
        )
        saved = create(payload)
        self.assertTrue(saved["id"])
        self.assertEqual(saved["layers"], 64)
        self.assertEqual(saved["key_bytes"], 1)

        profiles = self._route("/api/v1/hardware/profiles", "GET")()
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["id"], saved["id"])

        update = self._route("/api/v1/hardware/profiles/{profile_id}", "PUT")
        revised = update(saved["id"], RuntimeProfileInput(
            name="Qwen local baseline", model="Qwen 27B", model_file=str(model_file),
            runtime="llama.cpp", context_size=98304, layers=64, kv_heads=8, head_dim=128,
            key_bytes=1, value_bytes=1, resident_vram_mib=4096, estimated_ram_mib=8192,
        ))
        self.assertEqual(revised["id"], saved["id"])
        self.assertEqual(revised["context_size"], 98304)

        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 6000,
            "ram_available_bytes": 12 * 1024**3, "gpu_available": True,
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            estimate = self._route(
                "/api/v1/hardware/profiles/{profile_id}/estimate", "GET")(saved["id"])
        self.assertEqual(estimate["profile"]["id"], saved["id"])
        self.assertEqual(estimate["profile"]["name"], "Qwen local baseline")
        self.assertEqual(estimate["estimate"]["kv_cache_mib_estimate"],
                         round(98304 * 64 * 8 * 128 * 2 / 1048576 * 1.15, 1))
        self.assertEqual(estimate["estimate"]["vram_free_mib"], 10384)
        self.assertEqual(estimate["estimate"]["model_file_mib"], 2.0)
        self.assertEqual(estimate["assessment"], "insufficient_headroom")
        self.assertEqual(estimate["admission_estimate"]["estimated_ram_mib"], 8192)
        self.assertEqual(estimate["admission_estimate"]["estimated_vram_mib"],
                         4096 + estimate["estimate"]["kv_cache_mib_estimate"])
        self.assertTrue(estimate["admission_estimate"]["resource_estimates_complete"])
        self.assertTrue(estimate["admission_estimate"]["ready_for_cpu_admission"])
        self.assertTrue(estimate["limitations"])
        self.assertEqual(len(self._route("/api/v1/hardware/profiles", "GET")()), 1)

    def _asgi_request(self, method, path, headers=None):
        messages = []
        incoming = [{"type": "http.request", "body": b"", "more_body": False}]
        response_finished = asyncio.Event()
        raw_headers = [(b"host", b"127.0.0.1")]
        raw_headers.extend(
            (key.lower().encode("latin-1"), value.encode("latin-1"))
            for key, value in (headers or {}).items()
        )
        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1", "method": method, "scheme": "http",
            "path": path, "raw_path": path.encode("ascii"), "query_string": b"",
            "root_path": "", "headers": raw_headers,
            "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 8765),
            "state": {}, "extensions": {},
        }

        async def receive():
            if incoming:
                return incoming.pop(0)
            await response_finished.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)
            if (message["type"] == "http.response.body"
                    and not message.get("more_body", False)):
                response_finished.set()

        asyncio.run(self.app(scope, receive, send))
        status = next(message["status"] for message in messages if message["type"] == "http.response.start")
        response_headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for message in messages if message["type"] == "http.response.start"
            for key, value in message.get("headers", [])
        }
        body = b"".join(
            message.get("body", b"") for message in messages
            if message["type"] == "http.response.body"
        )
        return status, response_headers, body

    def test_unsafe_requests_require_csrf_marker_and_approved_origin(self):
        allowed_origin = "http://localhost:5173"

        read_only, _headers, _body = self._asgi_request(
            "GET", "/api/v1/hardware/managed-runtimes",
        )
        self.assertEqual(read_only, 200)

        missing_marker, _headers, _body = self._asgi_request(
            "POST", "/api/v1/demo/seed", {"Origin": allowed_origin},
        )
        self.assertEqual(missing_marker, 403)

        rejected_origin, _headers, _body = self._asgi_request(
            "POST", "/api/v1/demo/seed",
            {"Origin": "https://attacker.example", "X-Evo-Request": "1"},
        )
        self.assertEqual(rejected_origin, 403)

        # Fetch Metadata protects browser requests even if Origin is omitted.
        cross_site_without_origin, _headers, _body = self._asgi_request(
            "POST", "/api/v1/demo/seed",
            {"Sec-Fetch-Site": "cross-site", "X-Evo-Request": "1"},
        )
        self.assertEqual(cross_site_without_origin, 403)
        browser_without_origin_marker, _headers, _body = self._asgi_request(
            "POST", "/api/v1/demo/seed",
            {"Sec-Fetch-Site": "same-origin"},
        )
        self.assertEqual(browser_without_origin_marker, 403)

        preflight, preflight_headers, _body = self._asgi_request(
            "OPTIONS", "/api/v1/demo/seed",
            {
                "Origin": allowed_origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "x-evo-request",
            },
        )
        self.assertEqual(preflight, 200)
        self.assertIn("x-evo-request", preflight_headers.get("access-control-allow-headers", "").lower())

        accepted, _headers, _body = self._asgi_request(
            "POST", "/api/v1/demo/seed",
            {"Origin": allowed_origin, "X-Evo-Request": "1"},
        )
        self.assertEqual(accepted, 200)
        cleared, _headers, _body = self._asgi_request(
            "DELETE", "/api/v1/demo/seed",
            {"Origin": allowed_origin, "X-Evo-Request": "1"},
        )
        self.assertEqual(cleared, 200)

        # Origin-less loopback clients are local API callers, not browser
        # cross-origin requests; retain compatibility for CLI and test clients.
        local_mutation, _headers, _body = self._asgi_request(
            "POST", "/api/v1/demo/seed",
        )
        self.assertEqual(local_mutation, 200)
        local_clear, _headers, _body = self._asgi_request(
            "DELETE", "/api/v1/demo/seed",
        )
        self.assertEqual(local_clear, 200)

    def test_managed_runtime_proposal_requires_confirmation_and_holds_reservation_until_stop(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal, RuntimeLaunchConfirmation
        from fastapi import HTTPException
        profile = self._route("/api/v1/hardware/profiles", "POST")(RuntimeProfileInput(
            name="Managed API test profile", model="test model", runtime="llama.cpp",
            context_size=2048, layers=8, kv_heads=4, head_dim=64,
            resident_vram_mib=100, estimated_ram_mib=512,
            executable_path=sys.executable,
            allowed_arguments=["-c", "import time; time.sleep(60)"],
        ))
        proposal_route = self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")
        payload = RuntimeLaunchProposal(
            name="Managed API test",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id=profile["id"],
        )
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            RuntimeLaunchProposal(
                name="Override attempt",
                working_directory=str(Path(self.temp.name).resolve()),
                profile_id=profile["id"],
                argv=["/bin/bash", "-c", "malicious override"],
            )
        proposal = proposal_route(payload)
        self.assertTrue(proposal["approval_required"])
        self.assertEqual(proposal["executable_path"], str(Path(sys.executable).resolve()))
        self.assertEqual(
            proposal["arguments"], ["-c", "import time; time.sleep(60)"],
        )
        self.assertEqual(
            self._route("/api/v1/hardware/managed-runtimes", "GET")()["items"], []
        )
        declined = self._route("/api/v1/hardware/managed-runtimes/confirm", "POST")(
            RuntimeLaunchConfirmation(proposal_id=proposal["proposal_id"], approved=False)
        )
        self.assertEqual(declined["status"], "declined")

        proposal = proposal_route(payload)
        sample = {
            "sampled_at": datetime.now(timezone.utc).isoformat(),
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 40,
            "cpu_logical_cores": 8, "cpu_utilization_percent": 20,
            "gpu_temperature_c": 45,
        }
        with patch("evo_core.managed_runtime_api.sample_nvidia_smi", return_value=sample):
            started = self._route("/api/v1/hardware/managed-runtimes/confirm", "POST")(
                RuntimeLaunchConfirmation(proposal_id=proposal["proposal_id"], approved=True)
            )
        runtime = started["runtime"]
        self.assertEqual(runtime["status"], "running")
        self.assertEqual(runtime["approval_proposal_id"], proposal["proposal_id"])
        self.assertEqual(runtime["approval_fingerprint"], proposal["fingerprint"])
        self.assertTrue(runtime["approval_approved_at"])
        self.assertEqual(
            runtime["approval_provenance"]["channel"],
            "loopback_ui_proposal_confirmation",
        )
        managed = self._route("/api/v1/hardware/managed-runtimes", "GET")()
        self.assertEqual(len(managed["items"]), 1)
        self.assertEqual(len(managed["resource_reservations"]), 1)
        stop = self._route("/api/v1/hardware/managed-runtimes/{runtime_id}/stop", "POST")
        stopped = stop(runtime["id"])
        self.assertEqual(stopped["status"], "stopped")
        self.assertEqual(
            self._route("/api/v1/hardware/managed-runtimes", "GET")()["resource_reservations"], []
        )

    def test_managed_runtime_proposal_rejects_profile_change_with_same_timestamp(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal, RuntimeLaunchConfirmation
        from fastapi import HTTPException
        profile = self._route("/api/v1/hardware/profiles", "POST")(RuntimeProfileInput(
            name="Same timestamp profile", model="test model", runtime="llama.cpp",
            context_size=2048, layers=8, kv_heads=4, head_dim=64,
            resident_vram_mib=100, estimated_ram_mib=512,
            executable_path=sys.executable,
            allowed_arguments=["-c", "import time; time.sleep(60)"],
        ))
        proposal = self._route(
            "/api/v1/hardware/managed-runtimes/proposals", "POST"
        )(RuntimeLaunchProposal(
            name="Stale profile proposal",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id=profile["id"],
        ))

        # SQLite CURRENT_TIMESTAMP has one-second resolution. Model a profile
        # edit in the same second by changing a launch-relevant field while
        # preserving updated_at exactly.
        with self.app.state.lab_db.lock:
            original = self.app.state.lab_db.connection.execute(
                "SELECT updated_at FROM runtime_profiles WHERE id=?",
                (profile["id"],),
            ).fetchone()
            self.app.state.lab_db.connection.execute(
                "UPDATE runtime_profiles SET context_size=?, updated_at=? WHERE id=?",
                (4096, original["updated_at"], profile["id"]),
            )
            self.app.state.lab_db.connection.commit()

        confirm = self._route(
            "/api/v1/hardware/managed-runtimes/confirm", "POST"
        )
        with self.assertRaises(HTTPException) as raised:
            confirm(RuntimeLaunchConfirmation(
                proposal_id=proposal["proposal_id"], approved=True,
            ))
        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(
            self._route("/api/v1/hardware/managed-runtimes", "GET")()["items"], []
        )

    def test_profile_edit_cannot_race_between_proposal_check_and_launch(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal, RuntimeLaunchConfirmation
        from evo_experiments.runtime_lifecycle import ManagedRuntimeLifecycle

        profile = self._route("/api/v1/hardware/profiles", "POST")(RuntimeProfileInput(
            name="Atomic confirmation profile", model="test model", runtime="llama.cpp",
            context_size=2048, layers=8, kv_heads=4, head_dim=64,
            resident_vram_mib=100, estimated_ram_mib=512,
            executable_path=sys.executable,
            allowed_arguments=["-c", "import time; time.sleep(60)"],
        ))
        proposal = self._route(
            "/api/v1/hardware/managed-runtimes/proposals", "POST"
        )(RuntimeLaunchProposal(
            name="Atomic profile confirmation",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id=profile["id"],
        ))

        edit_attempted = threading.Event()
        edit_completed = threading.Event()
        original_create = ManagedRuntimeLifecycle.create

        def edit_profile():
            edit_attempted.set()
            with self.app.state.lab_db.lock:
                self.app.state.lab_db.connection.execute(
                    "UPDATE runtime_profiles SET context_size=4096 WHERE id=?",
                    (profile["id"],),
                )
                self.app.state.lab_db.connection.commit()
            edit_completed.set()

        def gated_create(service, *args, **kwargs):
            editor = threading.Thread(target=edit_profile)
            editor.start()
            self.assertTrue(edit_attempted.wait(2))
            # Confirmation must still own the shared DB lock while create
            # reserves resources and commits the approved runtime record.
            self.assertFalse(edit_completed.wait(0.1))
            return original_create(service, *args, **kwargs)

        sample = {
            "sampled_at": datetime.now(timezone.utc).isoformat(),
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 40,
            "cpu_logical_cores": 8, "cpu_utilization_percent": 20,
            "gpu_temperature_c": 45,
        }
        with patch.object(ManagedRuntimeLifecycle, "create", gated_create), \\
             patch("evo_core.managed_runtime_api.sample_nvidia_smi", return_value=sample):
            started = self._route(
                "/api/v1/hardware/managed-runtimes/confirm", "POST"
            )(RuntimeLaunchConfirmation(
                proposal_id=proposal["proposal_id"], approved=True,
            ))

        self.assertEqual(started["runtime"]["status"], "running")
        self.assertTrue(edit_completed.wait(2))
        self.assertEqual(
            self.app.state.lab_db.connection.execute(
                "SELECT context_size FROM runtime_profiles WHERE id=?", (profile["id"],)
            ).fetchone()["context_size"],
            4096,
        )
        stopped = self._route(
            "/api/v1/hardware/managed-runtimes/{runtime_id}/stop", "POST"
        )(started["runtime"]["id"])
        self.assertEqual(stopped["status"], "stopped")

    def test_managed_runtime_proposal_requires_profile_executable_policy(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        from fastapi import HTTPException
        profile = self._route("/api/v1/hardware/profiles", "POST")(RuntimeProfileInput(
            name="Profile without launch policy", model="test model", runtime="llama.cpp",
            context_size=2048, layers=8, kv_heads=4, head_dim=64,
            resident_vram_mib=100, estimated_ram_mib=512,
        ))
        proposal = RuntimeLaunchProposal(
            name="Must not launch without policy",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id=profile["id"],
        )
        with self.assertRaises(HTTPException) as rejected:
            self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")(proposal)
        self.assertEqual(rejected.exception.status_code, 422)

    def test_pending_runtime_proposals_are_bounded_and_declines_release_capacity(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal, RuntimeLaunchConfirmation
        from fastapi import HTTPException
        profile = self._route("/api/v1/hardware/profiles", "POST")(RuntimeProfileInput(
            name="Bounded proposal profile", model="test model", runtime="llama.cpp",
            context_size=2048, layers=8, kv_heads=4, head_dim=64,
            resident_vram_mib=100, estimated_ram_mib=512,
            executable_path=sys.executable,
            allowed_arguments=["-c", "import time; time.sleep(60)"],
        ))
        proposal_route = self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")
        payload = RuntimeLaunchProposal(
            name="Bounded proposal test",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id=profile["id"],
        )
        confirm = self._route("/api/v1/hardware/managed-runtimes/confirm", "POST")
        with patch("evo_core.managed_runtime_api.MAX_PENDING_PROPOSALS", 1):
            first = proposal_route(payload)
            with self.assertRaises(HTTPException) as full:
                proposal_route(payload)
            self.assertEqual(full.exception.status_code, 429)
            declined = confirm(RuntimeLaunchConfirmation(
                proposal_id=first["proposal_id"], approved=False,
            ))
            self.assertEqual(declined["status"], "declined")
            next_proposal = proposal_route(payload)
        self.assertTrue(next_proposal["proposal_id"])
        self.assertEqual(
            self._route("/api/v1/hardware/managed-runtimes", "GET")()["items"], []
        )

    def test_managed_proposal_uses_host_ram_and_gpu_residency_estimates(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        profile = self._route("/api/v1/hardware/profiles", "POST")(RuntimeProfileInput(
            name="Host KV proposal profile", model="test model", runtime="llama.cpp",
            context_size=8192, layers=1, kv_heads=1, head_dim=32,
            kv_cache_k="f16", kv_cache_v="f16",
            resident_vram_mib=4000, estimated_ram_mib=2048,
            kv_cache_placement="host",
            executable_path=sys.executable,
            allowed_arguments=["-c", "import time; time.sleep(60)", "--no-kv-offload"],
        ))
        self.assertEqual(profile["kv_cache_placement"], "host")
        proposal_route = self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")
        payload = RuntimeLaunchProposal(
            name="Host KV proposal",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id=profile["id"],
        )
        proposal = proposal_route(payload)
        self.assertEqual(proposal["profile"]["kv_cache_placement"], "host")
        self.assertEqual(proposal["resource_estimates"]["estimated_vram_mib"], 4000.0)
        kv = round(8192*1*1*32*4/1048576*1.15, 1)
        self.assertEqual(proposal["resource_estimates"]["estimated_ram_mib"], 2048.0 + kv)

    def _insert_inconsistent_profile(self, profile_id, runtime, placement, arguments):
        conn = self.app.state.lab_db.connection
        conn.execute(
            """INSERT INTO runtime_profiles
            (id,name,model,model_file,runtime,executable_path,allowed_arguments_json,
             context_size,layers,kv_heads,head_dim,key_bytes,value_bytes,
             resident_vram_mib,estimated_ram_mib,estimated_cpu_cores,gpu_layers,
             kv_cache_k,kv_cache_v,batch_size,ubatch_size,readiness_probe_port,
             kv_cache_placement,notes,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
            (profile_id, "Inconsistent "+profile_id, "test", "", runtime, sys.executable,
             json.dumps(arguments), 8192, 1, 1, 32, 2, 2, 4000.0, 2048.0, None, "", "",
             "", "", None, None, placement, "inconsistent profile for contract test"))
        conn.commit()

    def test_proposal_rejects_host_placement_without_no_kv_offload(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        from fastapi import HTTPException
        self._insert_inconsistent_profile("host-no-flag", "llama.cpp", "host", ["-c", "import time; time.sleep(60)"])
        proposal = RuntimeLaunchProposal(
            name="Rejected",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id="host-no-flag",
        )
        with self.assertRaises(HTTPException) as rejected:
            self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")(proposal)
        self.assertEqual(rejected.exception.status_code, 422)

    def test_proposal_rejects_gpu_placement_with_no_kv_offload(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        from fastapi import HTTPException
        self._insert_inconsistent_profile("gpu-with-flag", "llama.cpp", "gpu", ["-c", "import time; time.sleep(60)", "--no-kv-offload"])
        proposal = RuntimeLaunchProposal(
            name="Rejected",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id="gpu-with-flag",
        )
        with self.assertRaises(HTTPException) as rejected:
            self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")(proposal)
        self.assertEqual(rejected.exception.status_code, 422)

    def test_proposal_rejects_host_placement_non_llama_cpp(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        from fastapi import HTTPException
        self._insert_inconsistent_profile("host-vllm", "vllm", "host", ["-c", "import time; time.sleep(60)", "--no-kv-offload"])
        proposal = RuntimeLaunchProposal(
            name="Rejected",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id="host-vllm",
        )
        with self.assertRaises(HTTPException) as rejected:
            self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")(proposal)
        self.assertEqual(rejected.exception.status_code, 422)

    def test_proposal_rejects_host_placement_with_suffixed_no_kv_offload(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        from fastapi import HTTPException
        self._insert_inconsistent_profile("host-suffixed", "llama.cpp", "host",
                                          ["-c", "import time; time.sleep(60)", "--no-kv-offload=yes"])
        proposal = RuntimeLaunchProposal(
            name="Rejected",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id="host-suffixed",
        )
        with self.assertRaises(HTTPException) as rejected:
            self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")(proposal)
        self.assertEqual(rejected.exception.status_code, 422)

    def test_proposal_rejects_gpu_placement_with_suffixed_no_kv_offload(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        from fastapi import HTTPException
        self._insert_inconsistent_profile("gpu-suffixed", "llama.cpp", "gpu",
                                          ["-c", "import time; time.sleep(60)", "--no-kv-offload=yes"])
        proposal = RuntimeLaunchProposal(
            name="Rejected",
            working_directory=str(Path(self.temp.name).resolve()),
            profile_id="gpu-suffixed",
        )
        with self.assertRaises(HTTPException) as rejected:
            self._route("/api/v1/hardware/managed-runtimes/proposals", "POST")(proposal)
        self.assertEqual(rejected.exception.status_code, 422)

    def test_runtime_profile_update_rejects_unknown_or_mismatched_ids(self):
        from fastapi import HTTPException
        update = self._route("/api/v1/hardware/profiles/{profile_id}", "PUT")
        payload = RuntimeProfileInput(name="Profile")
        with self.assertRaises(HTTPException) as missing:
            update("missing", payload)
        self.assertEqual(missing.exception.status_code, 404)

        saved = self._route("/api/v1/hardware/profiles", "POST")(payload)
        with self.assertRaises(HTTPException) as mismatch:
            update(saved["id"], RuntimeProfileInput(id="another-id", name="Profile"))
        self.assertEqual(mismatch.exception.status_code, 422)

    def test_saved_profile_estimate_reports_unknown_when_telemetry_is_unavailable(self):
        saved = self._route("/api/v1/hardware/profiles", "POST")(
            RuntimeProfileInput(name="Incomplete profile", context_size=32768))
        with patch("evo_core.api.sample_nvidia_smi", side_effect=RuntimeError("probe unavailable")):
            result = self._route(
                "/api/v1/hardware/profiles/{profile_id}/estimate", "GET")(saved["id"])
        self.assertEqual(result["assessment"], "unknown")
        self.assertIn("RuntimeError", result["telemetry_error"])
        self.assertIsNone(result["estimate"]["kv_cache_mib_estimate"])

    def test_runtime_profile_estimate_does_not_treat_a_directory_as_a_model_file(self):
        saved = self._route("/api/v1/hardware/profiles", "POST")(
            RuntimeProfileInput(name="Directory is not a model", model_file=self.temp.name))
        with patch("evo_core.api.sample_nvidia_smi", return_value={}):
            result = self._route(
                "/api/v1/hardware/profiles/{profile_id}/estimate", "GET")(saved["id"])
        self.assertIsNone(result["estimate"]["model_file_mib"])
        self.assertEqual(result["assessment"], "unknown")

    def _create_admission_profile(self, **overrides):
        values = {
            "name": "Admission profile", "model": "Qwen 27B", "runtime": "llama.cpp",
            "context_size": 32768, "layers": 32, "kv_heads": 8, "head_dim": 128,
            "key_bytes": 2, "value_bytes": 2, "resident_vram_mib": 4000,
            "estimated_ram_mib": 2048,
        }
        values.update(overrides)
        return self._route("/api/v1/hardware/profiles", "POST")(RuntimeProfileInput(**values))

    def test_scheduler_decision_history_endpoint_exposes_read_only_audit_metadata(self):
        job = self._route("/api/v1/hardware/scheduler/jobs", "POST")(
            SchedulerJobInput(name="Decision history API test",
                              estimated_vram_mib=1000, estimated_ram_mib=512))
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 40,
            "sampled_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            self._route("/api/v1/hardware/scheduler/dispatch", "POST")()
        payload = self._route("/api/v1/hardware/scheduler/decisions", "GET")(
            limit=10, job_id=job["id"])
        self.assertTrue(payload["history_is_append_only"])
        self.assertTrue(payload["capacity_snapshots_are_dispatch_time_observations"])
        self.assertFalse(payload["measurements_are_process_attributed"])
        self.assertEqual(len(payload["decisions"]), 1)
        self.assertEqual(payload["decisions"][0]["job_id"], job["id"])
        self.assertEqual(payload["decisions"][0]["decision"], "allow")
        self.assertEqual(payload["decisions"][0]["resource_estimates"]["estimated_vram_mib"], 1000)
        self.assertEqual(payload["decisions"][0]["capacity_snapshot"]["scheduler_reserved_vram_mib"], 0)
        self.assertEqual(payload["decisions"][0]["profile_evidence"], {})

    def test_saved_profile_estimate_reports_memory_fit_assessment(self):
        profile = self._create_admission_profile()
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 4096,
            "ram_available_bytes": 8 * 1024**3,
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            result = self._route(
                "/api/v1/hardware/profiles/{profile_id}/estimate", "GET"
            )(profile["id"])
        self.assertEqual(result["assessment"], "fits_estimates")
        self.assertEqual(result["estimate"]["fit_assessment"], "fits_estimates")
        self.assertIn("1,024 MiB VRAM", result["estimate"]["fit_assessment_reason"])
        self.assertFalse(result["telemetry_error"])

    def test_scheduler_uses_saved_profile_for_resource_admission_and_reserves_snapshot(self):
        profile = self._create_admission_profile()
        create = self._route("/api/v1/hardware/scheduler/jobs", "POST")
        job = create(SchedulerJobInput(name="Profile-linked benchmark",
                                       runtime_profile_id=profile["id"]))
        self.assertEqual(job["runtime_profile_id"], profile["id"])
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 2000,
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 50,
            "gpu_temperature_c": 55,
            "sampled_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            result = self._route("/api/v1/hardware/scheduler/dispatch", "POST")()
        row = next(item for item in result["jobs"] if item["id"] == job["id"])
        expected_kv = round(32768 * 32 * 8 * 128 * 4 / 1048576 * 1.15, 1)
        self.assertEqual(row["status"], "reserved")
        self.assertEqual(row["estimated_vram_mib"], 4000 + expected_kv)
        self.assertEqual(row["estimated_ram_mib"], 2048)
        decision = row["last_decision"]
        self.assertEqual(decision["runtime_profile"]["runtime_profile_id"], profile["id"])
        self.assertTrue(decision["runtime_profile"]["profile_updated_at"])
        self.assertEqual(decision["runtime_profile"]["kv_cache_mib_estimate"], expected_kv)
        self.assertEqual(decision["decision"], "allow")

    def test_scheduler_keeps_profile_linked_job_unknown_without_complete_memory_estimates(self):
        profile = self._create_admission_profile(resident_vram_mib=None, layers=None)
        job = self._route("/api/v1/hardware/scheduler/jobs", "POST")(
            SchedulerJobInput(name="Incomplete profile workload", runtime_profile_id=profile["id"]))
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 40,
            "sampled_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            result = self._route("/api/v1/hardware/scheduler/dispatch", "POST")()
        row = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(row["status"], "queued")
        self.assertEqual(row["last_decision"]["decision"], "unknown")
        self.assertIsNone(row["estimated_vram_mib"])
        self.assertIn("GPU headroom or workload VRAM estimate is unknown.",
                      row["last_decision"]["reasons"])

    def test_scheduler_job_level_estimate_overrides_profile_vram_estimate(self):
        profile = self._create_admission_profile()
        job = self._route("/api/v1/hardware/scheduler/jobs", "POST")(
            SchedulerJobInput(name="Explicit budget workload", runtime_profile_id=profile["id"],
                              estimated_vram_mib=3000, estimated_ram_mib=1024))
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 40,
            "sampled_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            result = self._route("/api/v1/hardware/scheduler/dispatch", "POST")()
        row = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(row["status"], "reserved")
        self.assertEqual(row["estimated_vram_mib"], 3000)
        self.assertEqual(row["estimated_ram_mib"], 1024)

    def test_scheduler_rejects_unknown_runtime_profile_id(self):
        from fastapi import HTTPException
        create = self._route("/api/v1/hardware/scheduler/jobs", "POST")
        with self.assertRaises(HTTPException) as missing:
            create(SchedulerJobInput(name="Invalid profile workload",
                                     runtime_profile_id="does-not-exist"))
        self.assertEqual(missing.exception.status_code, 422)

    def test_hardware_endpoint_is_observe_only_and_surfaces_pressure(self):
        sample = {
            "sampled_at": "2026-11-21T12:00:00+00:00",
            "gpu_available": True, "gpu_memory_used_percent": 95,
            "gpu_temperature_c": 86, "ram_used_percent": 92,
            "cpu_utilization_percent": 97, "gpu_processes": [],
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            payload = self.routes["/api/v1/hardware/current"]()
        self.assertEqual(payload["policy"]["mode"], "observe_only")
        self.assertEqual(payload["runtime"]["endpoint"], "http://127.0.0.1:18997/v1")
        self.assertNotIn("secret", payload["runtime"]["endpoint"])
        self.assertFalse(payload["policy"]["actions_enabled"])
        self.assertEqual(
            {item["code"] for item in payload["warnings"]},
            {"vram_pressure", "gpu_temperature", "ram_pressure", "cpu_saturation"},
        )

    def test_experiments_endpoint_reports_empty_initialized_lab_database(self):
        payload = self.routes["/api/v1/experiments"](limit=30)
        self.assertTrue(payload["available"])
        self.assertEqual(payload["runs"], [])


    def test_experiment_and_resource_history_are_read_from_shared_database(self):
        lab = self.app.state.lab_db
        experiment_id = lab.create_experiment({
            "started_at": "2026-11-21T12:00:00+00:00", "task_id": "local-smoke",
            "category": "coding", "repetition": 1, "model": "test-model",
            "run_label": "test-config", "base_url": "http://127.0.0.1:18997",
            "config_json": "{}", "prompt": "hello", "status": "completed",
            "tokens_per_second": 42.5, "time_to_first_token_seconds": 0.4,
        })
        lab.add_sample(experiment_id, {
            "sampled_at": "2026-11-21T12:00:01+00:00",
            "gpu_memory_used_mib": 4096, "gpu_memory_total_mib": 16384,
            "ram_used_mib": 8192, "cpu_utilization_percent": 35,
            "cpu_frequency_avg_mhz": 4300, "cpu_frequency_max_mhz": 5200,
            "memory_psi_some_10": 3.5, "memory_psi_some_60": 2.0,
            "memory_psi_some_300": 1.0, "memory_psi_full_10": 0.25,
            "memory_psi_full_60": 0.1, "memory_psi_full_300": 0.05,
            "swap_used_mib": 4096, "swap_used_percent": 12.5,
            "swap_in_mib_per_second": 1.25, "swap_out_mib_per_second": 0.5,
            "gpu_graphics_clock_mhz": 2400, "gpu_sm_clock_mhz": 2350, "gpu_memory_clock_mhz": 9000,
            "gpu_power_limit_w": 300, "gpu_memory_controller_utilization_percent": 72, "gpu_fan_speed_percent": 65,
        })
        experiments = self.routes["/api/v1/experiments"](limit=30)
        self.assertTrue(experiments["available"])
        self.assertEqual(experiments["runs"][0]["task_id"], "local-smoke")
        self.assertEqual(experiments["aggregates"][0]["avg_tokens_per_second"], 42.5)
        history = self.routes["/api/v1/hardware/history"](limit=180)
        self.assertEqual(history[0]["experiment_id"], experiment_id)
        self.assertEqual(history[0]["cpu_utilization_percent"], 35)
        self.assertEqual(history[0]["cpu_frequency_avg_mhz"], 4300)
        self.assertEqual(history[0]["cpu_frequency_max_mhz"], 5200)
        self.assertEqual(history[0]["memory_psi_some_10"], 3.5)
        self.assertEqual(history[0]["memory_psi_full_10"], 0.25)
        self.assertEqual(history[0]["swap_used_mib"], 4096)
        self.assertEqual(history[0]["swap_in_mib_per_second"], 1.25)
        self.assertEqual(history[0]["swap_out_mib_per_second"], 0.5)
        self.assertEqual(history[0]["swap_used_percent"], 12.5)
        self.assertEqual(history[0]["gpu_graphics_clock_mhz"], 2400)
        self.assertEqual(history[0]["gpu_sm_clock_mhz"], 2350)
        self.assertEqual(history[0]["gpu_memory_clock_mhz"], 9000)
        self.assertEqual(history[0]["gpu_power_limit_w"], 300)
        self.assertEqual(history[0]["gpu_memory_controller_utilization_percent"], 72)
        self.assertEqual(history[0]["gpu_fan_speed_percent"], 65)

    def test_hardware_history_is_empty_before_first_experiment(self):
        payload = self.routes["/api/v1/hardware/history"](limit=180)
        self.assertEqual(payload, [])

    def test_hardware_probe_exception_returns_partial_dashboard_payload(self):
        with patch("evo_core.api.sample_nvidia_smi", side_effect=RuntimeError("probe unavailable")):
            payload = self.routes["/api/v1/hardware/current"]()
        self.assertFalse(payload["sample"]["gpu_available"])
        self.assertIsNone(payload["sample"]["gpu_clock_event_reasons"])
        self.assertIsNone(payload["sample"]["gpu_sm_clock_mhz"])
        self.assertIsNone(payload["sample"]["collection_duration_seconds"])
        self.assertIn("RuntimeError", payload["telemetry_error"])
        self.assertEqual(payload["budget"]["background_work"], "unknown")

    def test_cpu_ram_only_telemetry_is_not_reported_as_unknown(self):
        sample = {
            "sampled_at": "2026-11-21T12:00:00+00:00",
            "gpu_available": False, "gpu_processes": [],
            "ram_used_percent": 42, "ram_available_bytes": 8 * 1024**3,
            "cpu_utilization_percent": 18,
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample):
            payload = self.routes["/api/v1/hardware/current"]()
        self.assertEqual(payload["budget"]["background_work"], "limited")
        self.assertIn("GPU headroom is unknown", payload["budget"]["reason"])

    def test_demo_seed_endpoints_are_reversible_and_label_experiment_data(self):
        seed_endpoint = next(route.endpoint for route in self.app.routes
                             if getattr(route, "path", None) == "/api/v1/demo/seed" and "POST" in (getattr(route, "methods", None) or set()))
        clear_endpoint = next(route.endpoint for route in self.app.routes
                              if getattr(route, "path", None) == "/api/v1/demo/seed" and "DELETE" in (getattr(route, "methods", None) or set()))
        seeded = seed_endpoint()
        self.assertGreater(seeded["seeded"]["memories"], 0)
        status = self.routes["/api/v1/demo/status"]()
        self.assertTrue(status["active"])
        experiments = self.routes["/api/v1/experiments"](limit=30)
        self.assertTrue(all(row["is_demo"] for row in experiments["runs"]))
        self.assertTrue(all(row["is_demo"] for row in experiments["aggregates"]))
        history = self.routes["/api/v1/hardware/history"](limit=180)
        self.assertTrue(history)
        self.assertTrue(all(row["is_demo"] for row in history))
        removed = clear_endpoint()
        self.assertGreater(removed["removed"]["agent_runs"], 0)
        self.assertFalse(self.routes["/api/v1/demo/status"]()["active"])


if __name__ == "__main__":
    unittest.main()
