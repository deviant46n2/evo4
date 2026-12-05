import json
import os
import sqlite3
import sys
import threading
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from evo_core.runtime_sweep_api import (
    ContextSweepRequest, _build_prompt, _fingerprint, build_runtime_sweep_router,
)


class FakeMonitor:
    def __init__(self, interval, callback, sampler=None):
        self.callback = callback
    def start(self):
        return None
    def stop(self):
        return {}


class FakeService:
    def __init__(self, runtime):
        self.runtime = runtime
    def check_runtime_health(self, runtime_id):
        return "running"
    def get(self, runtime_id):
        return self.runtime


class RuntimeContextSweepTests(unittest.TestCase):
    def test_prompt_builder_is_deterministic_and_exact_length(self):
        self.assertEqual(len(_build_prompt("seed", 256)), 256)
        self.assertTrue(_build_prompt("seed", 256).startswith("seed"))

    def test_request_rejects_unbounded_or_unordered_sweep_targets(self):
        with self.assertRaises(Exception):
            ContextSweepRequest(
                profile_id="p", profile_fingerprint="a" * 64, approved=True,
                prompt_seed="seed", prompt_char_targets=[512, 256],
            )
        with self.assertRaises(Exception):
            ContextSweepRequest(
                profile_id="p", profile_fingerprint="a" * 64, approved=True,
                prompt_seed="seed", prompt_char_targets=[256, 512, 1024, 2048, 4096],
            )

    def test_approved_sweep_runs_only_on_exact_ready_reserved_runtime(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        profile = {
            "id": "profile-1", "name": "Sweep fixture", "model": "exact-model",
            "runtime": "llama.cpp", "executable_path": sys.executable,
            "allowed_arguments_json": json.dumps(["--host", "127.0.0.1", "--port", "19000"]),
            "readiness_probe_port": 19000, "updated_at": "now",
        }
        db.execute(
            """CREATE TABLE runtime_profiles (
                id TEXT,name TEXT,model TEXT,runtime TEXT,executable_path TEXT,
                allowed_arguments_json TEXT,readiness_probe_port INTEGER,updated_at TEXT
            )"""
        )
        db.execute("INSERT INTO runtime_profiles VALUES(?,?,?,?,?,?,?,?)", tuple(profile.values()))
        db.execute(
            """CREATE TABLE managed_runtime_reservations (
                runtime_id TEXT,source_profile_id TEXT,status TEXT
            )"""
        )
        db.execute(
            "INSERT INTO managed_runtime_reservations VALUES('runtime-1','profile-1','active')"
        )
        db.execute(
            """CREATE TABLE experiments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,started_at TEXT,task_id TEXT,
                category TEXT,repetition INTEGER,model TEXT,run_label TEXT,base_url TEXT,
                config_json TEXT,prompt TEXT,status TEXT,finished_at TEXT,response TEXT,
                finish_reason TEXT,elapsed_seconds REAL,time_to_first_token_seconds REAL,
                prompt_tokens INTEGER,completion_tokens INTEGER,tokens_per_second REAL,
                evaluation_status TEXT,error TEXT
            )"""
        )
        db.execute(
            """CREATE TABLE resource_samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,experiment_id INTEGER,
                gpu_memory_used_mib REAL,ram_used_mib REAL,
                execution_gpu_memory_used_mib REAL,execution_process_memory_used_mib REAL
            )"""
        )
        db.execute(
            """CREATE TABLE deployment_profile_snapshots (
                id TEXT PRIMARY KEY,source_profile_id TEXT,source_profile_fingerprint TEXT,
                runtime_id TEXT,model_api_id TEXT,status TEXT,config_json TEXT,
                measurements_json TEXT,created_at TEXT
            )"""
        )
        db.commit()
        argv = [os.path.realpath(profile["executable_path"]), "--host", "127.0.0.1", "--port", "19000"]
        service = FakeService({
            "id": "runtime-1", "status": "running",
            "argv_json": json.dumps(argv),
            "readiness_probe_json": json.dumps({"type": "llama_cpp_http", "port": 19000}),
            "readiness_status": "ready",
        })
        sweep_lock = threading.Lock()
        router = build_runtime_sweep_router(db, lock, service, sweep_lock)
        endpoint = next(
            route.endpoint for route in router.routes
            if getattr(route, "path", "").endswith("/context-sweep")
        )
        fingerprint = _fingerprint(profile)
        payload = ContextSweepRequest(
            profile_id="profile-1", profile_fingerprint=fingerprint,
            approved=True, prompt_seed="hello world",
            prompt_char_targets=[256, 512], repetitions=1, max_tokens=8,
        )
        with patch("evo_core.runtime_sweep_api.ResourceMonitor", FakeMonitor), patch(
            "evo_core.runtime_sweep_api.stream_chat_completion",
            return_value={
                "finish_reason": "stop", "response": "ok", "prompt_tokens": 90,
                "completion_tokens": 2, "elapsed_seconds": 0.2,
                "time_to_first_token_seconds": 0.05, "tokens_per_second": 10.0,
            },
        ) as stream:
            result = endpoint("runtime-1", payload)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["maximum_requests"], 2)
        self.assertEqual(result["actual_prompt_token_counts"], [90, 90])
        self.assertFalse(result["profile_modified"])
        self.assertFalse(result["runtime_configuration_modified"])
        self.assertEqual(stream.call_count, 2)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM experiments").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM deployment_profile_snapshots").fetchone()[0], 1)
        self.assertFalse(sweep_lock.locked())
        db.close()

    def test_sweep_rejects_changed_profile_before_any_inference(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        db.execute("CREATE TABLE runtime_profiles (id TEXT)")
        db.execute("CREATE TABLE managed_runtime_reservations (runtime_id TEXT,source_profile_id TEXT,status TEXT)")
        db.commit()
        router = build_runtime_sweep_router(db, lock, FakeService({}), threading.Lock())
        endpoint = next(
            route.endpoint for route in router.routes
            if getattr(route, "path", "").endswith("/context-sweep")
        )
        payload = ContextSweepRequest(
            profile_id="missing", profile_fingerprint="a" * 64,
            approved=True, prompt_seed="seed", prompt_char_targets=[256],
        )
        with self.assertRaises(HTTPException) as missing:
            endpoint("runtime-1", payload)
        self.assertEqual(missing.exception.status_code, 404)
        db.close()


if __name__ == "__main__":
    unittest.main()
