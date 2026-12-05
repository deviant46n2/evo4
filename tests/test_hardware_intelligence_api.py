import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from evo_experiments.intelligence import discover_runtimes, initialize_profiles, save_profile
try:
    from evo_core.managed_runtime_api import _discover_model_api_ids
    from fastapi import HTTPException
    from evo_core.api import create_app, RuntimeProfileInput, WorkloadAssessment, SchedulerJobInput, SchedulerFinishInput
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

@unittest.skipUnless(AVAILABLE, "FastAPI desktop dependencies are not installed")
class HardwareIntelligenceApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        root=Path(self.temp.name)
        self.config=root/"config.toml"
        self.config.write_text(f'[server]\nbase_url="http://127.0.0.1:18997"\nmodel="test-model"\n[experiment]\ndatabase="{root / "evo.sqlite3"}"\n')
        self.app=create_app(self.config)
        # FastAPI may defer included routers behind wrapper objects that do not
        # expose path/endpoint themselves. Walk nested route collections so
        # tests can continue invoking registered endpoints directly.
        self.routes = {}
        pending = list(self.app.routes)
        visited = set()
        while pending:
            route = pending.pop()
            route_id = id(route)
            if route_id in visited:
                continue
            visited.add(route_id)
            path = getattr(route, "path", None)
            endpoint = getattr(route, "endpoint", None)
            methods = getattr(route, "methods", None) or []
            if path is not None and endpoint is not None:
                for method in methods:
                    self.routes[(path, method)] = endpoint
            # FastAPI's deferred _IncludedRouter wrapper does not expose
            # .routes directly. Its include context points to the included
            # APIRouter, while original_router is also retained by the wrapper.
            # Queue only these documented route-container relationships.
            nested_routes = getattr(route, "routes", None)
            if nested_routes:
                pending.extend(nested_routes)
            original_router = getattr(route, "original_router", None)
            if original_router is not None:
                pending.append(original_router)
            include_context = getattr(route, "include_context", None)
            included_router = getattr(include_context, "included_router", None)
            if included_router is not None:
                pending.append(included_router)

    def tearDown(self):
        self.app.state.assistant.close()
        self.app.state.lab_db.close()
        self.temp.cleanup()

    def test_profile_api_persists_runtime_record(self):
        payload=RuntimeProfileInput(name="Qwen baseline",model="qwen",context_size=49152,gpu_layers="all",kv_cache_k="q4_0",estimated_cpu_cores=2.5)
        saved=self.routes[("/api/v1/hardware/profiles","POST")](payload)
        self.assertEqual(saved["name"],"Qwen baseline")
        self.assertEqual(saved["estimated_cpu_cores"],2.5)
        self.assertEqual(self.routes[("/api/v1/hardware/profiles","GET")]()[0]["id"],saved["id"])

    def test_managed_runtime_proposal_includes_profile_readiness_contract(self):
        from evo_core.managed_runtime_api import RuntimeLaunchProposal
        executable = Path(self.temp.name) / "llama-server"
        executable.write_text("#!" + sys.executable + "\npass\n", encoding="utf-8")
        executable.chmod(0o755)
        profile = self.routes[("/api/v1/hardware/profiles", "POST")](
            RuntimeProfileInput(
                name="probe proposal", runtime="llama.cpp",
                executable_path=str(executable),
                allowed_arguments=["--host", "127.0.0.1", "--port", "19000"],
                context_size=1024, layers=1, kv_heads=1, head_dim=32,
                resident_vram_mib=512, estimated_ram_mib=512,
                readiness_probe_port=19000,
            )
        )
        proposal = self.routes[("/api/v1/hardware/managed-runtimes/proposals", "POST")](
            RuntimeLaunchProposal(
                name="proposed local server", working_directory=self.temp.name,
                profile_id=profile["id"],
            )
        )
        self.assertEqual(proposal["readiness_probe"], {
            "type": "llama_cpp_http", "port": 19000,
        })
        self.assertEqual(self.app.state.lab_db.connection.execute(
            "SELECT COUNT(*) FROM managed_runtimes"
        ).fetchone()[0], 0)

    def test_model_api_identity_discovery_is_bounded_and_loopback_only(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def getcode(self): return 200
            def read(self,limit): return b'{"data":[{"id":"Qwen4-35B-A3B"},{"id":"Qwen4-35B-A3B"}]}'
        class Opener:
            def open(self,request,timeout):
                self.request=request
                self.timeout=timeout
                return Response()
        opener=Opener()
        with patch("evo_core.managed_runtime_api.urllib.request.build_opener",return_value=opener):
            identifiers=_discover_model_api_ids(19000)
        self.assertEqual(identifiers,["Qwen4-35B-A3B"])
        self.assertEqual(opener.request.full_url,"http://127.0.0.1:19000/v1/models")
        self.assertEqual(opener.timeout,3)
        with self.assertRaises(ValueError):
            _discover_model_api_ids(70000)

    def test_model_api_identity_route_requires_verified_reserved_runtime(self):
        executable=Path(self.temp.name)/"llama-server"
        executable.write_text("#!"+sys.executable+"\npass\n",encoding="utf-8")
        executable.chmod(0o755)
        arguments=["--host","127.0.0.1","--port","19000"]
        profile=self.routes[("/api/v1/hardware/profiles","POST")](
            RuntimeProfileInput(
                name="identity probe",runtime="llama.cpp",
                executable_path=str(executable),allowed_arguments=arguments,
                readiness_probe_port=19000,
            )
        )
        connection=self.app.state.lab_db.connection
        connection.execute(
            """INSERT INTO managed_runtime_reservations
               (runtime_id,estimated_vram_mib,estimated_ram_mib,source_profile_id,
                decision_json,status,created_at)
               VALUES('runtime-identity',0,0,?,'{}','active','now')""",
            (profile["id"],),
        )
        connection.commit()
        runtime={
            "id":"runtime-identity","status":"running",
            "argv_json":json.dumps([str(executable),*arguments]),
            "readiness_probe_json":json.dumps({"type":"llama_cpp_http","port":19000}),
            "readiness_status":"ready",
        }
        with patch("evo_core.managed_runtime_api.ManagedRuntimeLifecycle.check_runtime_health"), patch(
            "evo_core.managed_runtime_api.ManagedRuntimeLifecycle.get",return_value=runtime
        ), patch("evo_core.managed_runtime_api._discover_model_api_ids",return_value=["exact-model-id"]):
            result=self.routes[
                ("/api/v1/hardware/managed-runtimes/{runtime_id}/models","GET")
            ]("runtime-identity",profile["id"])
        self.assertEqual(result["model_ids"],["exact-model-id"])
        self.assertFalse(result["provider_identity_guessed"])
        self.assertFalse(result["profile_modified"])
        self.assertFalse(result["runtime_configuration_modified"])
        self.assertFalse(result["runtime_process_control_used"])

    def test_profile_readiness_port_persists_and_validates(self):
        saved = self.routes[("/api/v1/hardware/profiles", "POST")](
            RuntimeProfileInput(name="llama readiness", readiness_probe_port=19000)
        )
        self.assertEqual(saved["readiness_probe_port"], 19000)
        loaded = self.routes[("/api/v1/hardware/profiles", "GET")]()
        self.assertEqual(loaded[0]["readiness_probe_port"], 19000)
        with self.assertRaises(ValueError):
            save_profile(self.app.state.lab_db.connection, {
                "name": "invalid readiness port", "readiness_probe_port": 65536,
            })

    def test_profile_cpu_estimate_validation_and_legacy_migration(self):
        with self.assertRaises(ValueError):
            save_profile(self.app.state.lab_db.connection, {"name":"invalid-cpu","estimated_cpu_cores":float("inf")})
        legacy = sqlite3.connect(":memory:")
        legacy.execute("""CREATE TABLE runtime_profiles (
            id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, model TEXT NOT NULL DEFAULT '',
            model_file TEXT NOT NULL DEFAULT '', runtime TEXT NOT NULL DEFAULT '', context_size INTEGER,
            layers INTEGER, kv_heads INTEGER, head_dim INTEGER, key_bytes INTEGER NOT NULL DEFAULT 2,
            value_bytes INTEGER NOT NULL DEFAULT 2, resident_vram_mib REAL, estimated_ram_mib REAL,
            gpu_layers TEXT NOT NULL DEFAULT '', kv_cache_k TEXT NOT NULL DEFAULT '',
            kv_cache_v TEXT NOT NULL DEFAULT '', batch_size INTEGER, ubatch_size INTEGER,
            notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        legacy.execute("INSERT INTO runtime_profiles(id,name) VALUES ('legacy','Legacy')")
        legacy.commit()
        initialize_profiles(legacy)
        columns={row[1] for row in legacy.execute("PRAGMA table_info(runtime_profiles)")}
        self.assertIn("estimated_cpu_cores",columns)
        self.assertIsNone(legacy.execute("SELECT estimated_cpu_cores FROM runtime_profiles WHERE id='legacy'").fetchone()[0])
        legacy.close()


    def test_profile_inspect_reads_gguf_header_without_applying_values(self):
        import struct
        model = Path(self.temp.name) / "tiny.gguf"
        def string(value):
            raw = value.encode()
            return struct.pack("<Q", len(raw)) + raw
        entries = []
        for key, value_type, value in [
            ("general.architecture", 8, string("llama")),
            ("llama.block_count", 4, struct.pack("<I", 32)),
            ("llama.embedding_length", 4, struct.pack("<I", 4096)),
            ("llama.attention.head_count", 4, struct.pack("<I", 32)),
            ("llama.attention.head_count_kv", 4, struct.pack("<I", 8)),
            ("llama.context_length", 4, struct.pack("<I", 8192)),
        ]:
            entries.append(string(key) + struct.pack("<I", value_type) + value)
        model.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, len(entries)) + b"".join(entries))
        saved = self.routes[("/api/v1/hardware/profiles", "POST")](
            RuntimeProfileInput(name="GGUF inspection", model_file=str(model))
        )
        inspected = self.routes[("/api/v1/hardware/profiles/{profile_id}/inspect", "GET")](saved["id"])
        self.assertEqual(inspected["architecture"], "llama")
        self.assertEqual(inspected["layers"], 32)
        self.assertEqual(inspected["kv_heads"], 8)
        self.assertEqual(inspected["head_dim"], 128)
        self.assertEqual(inspected["trained_context_length"], 8192)
        persisted = self.app.state.lab_db.connection.execute(
            "SELECT layers,kv_heads,head_dim,context_size FROM runtime_profiles WHERE id=?",
            (saved["id"],),
        ).fetchone()
        self.assertEqual(tuple(persisted), (None, None, None, None))

    def test_profile_inspect_rejects_missing_and_non_gguf_files(self):
        saved = self.routes[("/api/v1/hardware/profiles", "POST")](
            RuntimeProfileInput(name="No model file")
        )
        with self.assertRaises(HTTPException) as missing:
            self.routes[("/api/v1/hardware/profiles/{profile_id}/inspect", "GET")](saved["id"])
        self.assertEqual(missing.exception.status_code, 422)
        bad = Path(self.temp.name) / "not-a-model.gguf"
        bad.write_bytes(b"not gguf")
        saved = self.routes[("/api/v1/hardware/profiles", "POST")](
            RuntimeProfileInput(name="Bad model file", model_file=str(bad))
        )
        with self.assertRaises(HTTPException) as invalid:
            self.routes[("/api/v1/hardware/profiles/{profile_id}/inspect", "GET")](saved["id"])
        self.assertEqual(invalid.exception.status_code, 422)

    def test_estimate_api_accepts_architecture_and_reports_unknown_fit(self):
        payload=RuntimeProfileInput(name="estimate",context_size=4096,layers=32,kv_heads=8,head_dim=128)
        sample={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":4096,"ram_available_bytes":8*1024**3}
        with patch("evo_core.api.sample_nvidia_smi",return_value=sample):
            result=self.routes[("/api/v1/hardware/estimate","POST")](payload)
        self.assertIsNotNone(result["kv_cache_mib_estimate"])
        self.assertEqual(result["vram_free_mib"],12288)
        self.assertEqual(result["fit_assessment"],"unknown")

    def test_admission_api_defers_when_reserve_would_be_breached(self):
        payload=WorkloadAssessment(kind="benchmark",estimated_vram_mib=4000,estimated_ram_mib=512)
        sample={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":12000,"ram_available_bytes":8*1024**3}
        with patch("evo_core.api.sample_nvidia_smi",return_value=sample):
            result=self.routes[("/api/v1/hardware/admission","POST")](payload)
        self.assertEqual(result["decision"],"defer")
        self.assertFalse(result["process_actions"])

    def test_runtime_discovery_reports_config_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            process=Path(tmp)/"4242"
            process.mkdir()
            (process/"comm").write_text("llama-server")
            with patch("evo_core.api.sample_nvidia_smi",return_value={"gpu_processes":[{"pid":4242,"memory_used_mib":700}]}):
                with patch("evo_core.api.discover_runtimes",side_effect=lambda gpu_processes,configured: discover_runtimes(gpu_processes,configured,proc_root=tmp)):
                    result=self.routes[("/api/v1/hardware/runtimes","GET")]()
        self.assertEqual(result["configured_endpoint"]["model"],"test-model")
        self.assertEqual(len(result["processes"]),1)
        self.assertEqual(result["processes"][0]["runtime"],"llama.cpp")
        self.assertEqual(result["processes"][0]["gpu_memory_used_mib"],700)

    def test_capabilities_disclose_no_process_control(self):
        caps=self.routes[("/api/v1/capabilities","GET")]()
        self.assertTrue(caps["hardware_runtime_discovery"])
        self.assertFalse(caps["hardware_process_control"])


    def test_scheduler_api_persists_and_dispatches_without_starting_processes(self):
        create = self.routes[("/api/v1/hardware/scheduler/jobs","POST")]
        saved = create(SchedulerJobInput(name="Background benchmark",kind="benchmark",
            estimated_vram_mib=1024,estimated_ram_mib=512))
        self.assertEqual(saved["status"],"queued")
        sample={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":2000,
                "ram_available_bytes":8*1024**3,"ram_used_percent":50,"gpu_temperature_c":55,"sampled_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z")}
        with patch("evo_core.api.sample_nvidia_smi",return_value=sample):
            result=self.routes[("/api/v1/hardware/scheduler/dispatch","POST")](limit=5)
        self.assertEqual(result["decisions"][0]["decision"],"reserved")
        current=self.routes[("/api/v1/hardware/scheduler","GET")]()
        self.assertEqual(current["jobs"][0]["status"],"reserved")
        self.assertFalse(current["process_control"])

    def test_scheduler_api_requires_reserved_state_and_explicit_external_finish(self):
        create=self.routes[("/api/v1/hardware/scheduler/jobs","POST")]
        saved=create(SchedulerJobInput(name="Managed job",kind="cpu",gpu_heavy=False,
            estimated_ram_mib=256))
        with self.assertRaises(HTTPException) as raised:
            self.routes[("/api/v1/hardware/scheduler/jobs/{job_id}/start","POST")](saved["id"])
        self.assertEqual(raised.exception.status_code,409)
        with patch("evo_core.api.sample_nvidia_smi",return_value={
            "ram_available_bytes":8*1024**3,"ram_used_percent":40,"sampled_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z")}):
            self.routes[("/api/v1/hardware/scheduler/dispatch","POST")](limit=5)
        started=self.routes[("/api/v1/hardware/scheduler/jobs/{job_id}/start","POST")](saved["id"])
        self.assertEqual(started["status"],"running")
        finished=self.routes[("/api/v1/hardware/scheduler/jobs/{job_id}/finish","POST")](
            saved["id"],SchedulerFinishInput(outcome="completed",note="External process exited"))
        self.assertEqual(finished["status"],"completed")

    def test_scheduler_capability_is_advertised(self):
        caps=self.routes[("/api/v1/capabilities","GET")]()
        self.assertTrue(caps["hardware_workload_scheduler"])

    def test_external_finish_cannot_bypass_managed_launch_states(self):
        create=self.routes[("/api/v1/hardware/scheduler/jobs","POST")]
        for status in ("queued", "launching", "running", "launch_uncertain"):
            saved=create(SchedulerJobInput(name="Managed state "+status,kind="cpu",gpu_heavy=False,
                estimated_ram_mib=256))
            self.app.state.lab_db.connection.execute(
                "INSERT INTO workload_executions(id,job_id,argv_json,workspace,status,timeout_seconds,created_at) VALUES(?,?,?,?,?,?,?)",
                ("exec-"+status, saved["id"], "[]", "/tmp", status, 30, "2026-01-01T00:00:00+00:00"))
            self.app.state.lab_db.connection.execute(
                "UPDATE workload_jobs SET status='running' WHERE id=?", (saved["id"],))
            self.app.state.lab_db.connection.commit()
            with self.assertRaises(HTTPException) as raised:
                self.routes[("/api/v1/hardware/scheduler/jobs/{job_id}/finish","POST")](
                    saved["id"], SchedulerFinishInput(outcome="completed", note="external"))
            self.assertEqual(raised.exception.status_code, 409)

if __name__=="__main__":
    unittest.main()
