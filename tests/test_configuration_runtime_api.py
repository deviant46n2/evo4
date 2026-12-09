"""Configuration-tied runtime resolution (D-039 batch 2).

Red-first tests for the resolver behind the AI-configurations start/stop
surface. The boundaries that matter are exercised for real: real
configuration rows through the registry store, real inventory files,
real launch records, a real listening server process, and real /proc
state. The contract the view depends on:

- only loopback model components are backing runtimes (remote endpoints
  are reported, never launched);
- schema-1 definitions are not executable and must be reported so;
- status is honest: Evo record (supervised/orphaned/stopped) beats an
  unrecorded listener (external, ownership unverified) beats nothing;
- launch is offered only when the model match is unambiguous and a
  backend is available — never a guess, never an inert control;
- resolution is read-only: it signals nothing and writes nothing.
"""
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi import HTTPException

from evo_core.ai_configurations import create_configuration
from evo_core.configuration_runtime_api import (
    build_configuration_runtime_router,
    resolve_configuration_runtime,
)
from evo_core.model_console_api import initialize_model_console_store
from evo_core.platform_registry import initialize_platform_registry
from evo_core.store import EvoStore


def _definition(endpoint, model="Qwen4-35B-A3B"):
    return {
        "schema_version": 2,
        "components": {
            "primary_model": {
                "type": "model",
                "component_version": 1,
                "adapter": {"id": "openai_compatible_chat", "contract_version": 1},
                "settings": {"endpoint": endpoint, "model": model,
                             "timeout_seconds": 120},
            },
            "assistant": {
                "type": "assistant_runtime",
                "component_version": 1,
                "adapter": {"id": "evo_assistant_runtime", "contract_version": 1},
                "settings": {
                    "model_component": "primary_model",
                    "persona_prompt": "Be careful and evidence-driven.",
                    "max_output_tokens": 2048,
                    "temperature": 0.2,
                    "context_window_tokens": 49152,
                    "history_messages": 16,
                    "max_history_chars": 40000,
                    "memory_limit": 8,
                },
            },
        },
        "entrypoints": {"assistant": "assistant"},
    }


def _basalt_fixture(root):
    python = root / "basalt" / ".venv" / "bin" / "python"
    engine = root / "basalt" / "basalt-v9.9.9-linux-x64"
    binary = engine / "bin" / "basalt"
    for path in (python, binary, engine / "serve" / "server.py"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        path.chmod(0o755)
    return {"python": str(python), "engine_bin": str(binary),
            "working_directory": str(engine)}


def _free_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


class _ModelHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        payload = b'{"data":[{"id":"Qwen4-35B-A3B"}]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class ConfigurationRuntimeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.store = EvoStore(self.tmp / "evo.db")
        initialize_platform_registry(self.store)
        self.lab = sqlite3.connect(self.tmp / "lab.db")
        self.lock = threading.RLock()
        initialize_model_console_store(self.lab, self.lock)
        self.stack = _basalt_fixture(self.tmp)
        self.models = self.tmp / "models"
        self.models.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()

    def tearDown(self):
        self.lab.close()
        self.store.close()
        self._tmp.cleanup()

    def _add_model(self, name):
        (self.models / name).write_bytes(b"m" * 32)

    def _create(self, endpoint, model="Qwen4-35B-A3B", definition=None):
        result = create_configuration(
            self.store, definition or _definition(endpoint, model), name="t")
        return result["configuration"]["configuration_id"]

    def _resolve(self, configuration_id, connection="__lab__"):
        connection = self.lab if connection == "__lab__" else connection
        return resolve_configuration_runtime(
            self.store, configuration_id, connection=connection, lock=self.lock,
            stack=self.stack, home=self.home, destination=str(self.models),
            results_dir=str(self.tmp / "results"))

    def _record_launch(self, port, pid, start_ticks):
        self.lab.execute(
            "INSERT INTO model_server_launches"
            " (port, pid, pid_start_ticks, backend, model_path, model_name,"
            "  context_size, argv_fingerprint, approved_fingerprint,"
            "  log_path, status, launched_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,'starting',?,?)",
            (port, pid, start_ticks, "basalt", "/models/Qwen4.basalt",
             "Qwen4-35B-A3B", 262144, "fp", "fp", "/logs/q.log",
             "2026-12-09T00:00:00+00:00", "2026-12-09T00:00:00+00:00"))
        self.lab.commit()

    @staticmethod
    def _proc_ticks(pid):
        raw = (Path("/proc") / str(int(pid)) / "stat").read_text(encoding="ascii")
        close = raw.rfind(")")
        return int(raw[close + 2:].split()[19])

    def test_loopback_component_with_matching_model_is_launchable(self):
        self._add_model("Qwen4-35B-A3B-NVFP4.basalt")
        port = _free_port()
        configuration_id = self._create(f"http://127.0.0.1:{port}/v1")
        result = self._resolve(configuration_id)
        self.assertEqual(result["status"], "active")
        self.assertEqual(len(result["backing"]), 1)
        backing = result["backing"][0]
        self.assertEqual(backing["component"], "primary_model")
        self.assertEqual(backing["port"], port)
        self.assertEqual(backing["model_name"], "Qwen4-35B-A3B")
        self.assertEqual(backing["server"]["state"], "not-running")
        self.assertIsNotNone(backing["launch"])
        plan = backing["launch"]["plan"]
        self.assertEqual(backing["launch"]["backend"], "basalt")
        self.assertEqual(backing["launch"]["context_size"], 262144)
        self.assertEqual(plan["model_path"],
                         str(self.models / "Qwen4-35B-A3B-NVFP4.basalt"))
        self.assertEqual(len(plan["fingerprint"]), 64)
        self.assertIn("--port", plan["argv"])
        self.assertIsNone(backing["not_launchable_reason"])

    def test_remote_endpoint_is_reported_not_backing(self):
        self._add_model("Qwen4-35B-A3B-NVFP4.basalt")
        configuration_id = self._create("https://provider.example.com/v1")
        result = self._resolve(configuration_id)
        self.assertEqual(result["backing"], [])
        self.assertIn("remote", (result["note"] or "").lower())

    def test_schema1_definition_is_reported_not_executable(self):
        configuration_id = self._create(
            "", definition={"schema_version": 1,
                            "components": {"x": {"payload": 1}}})
        result = self._resolve(configuration_id)
        self.assertEqual(result["backing"], [])
        self.assertIn("schema-1", (result["note"] or "").lower())

    def test_supervised_launch_record_is_reflected(self):
        self._add_model("Qwen4-35B-A3B-NVFP4.basalt")
        port = _free_port()
        configuration_id = self._create(f"http://127.0.0.1:{port}/v1")
        child = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(120)"])
        try:
            self._record_launch(port, child.pid, self._proc_ticks(child.pid))
            backing = self._resolve(configuration_id)["backing"][0]
            self.assertEqual(backing["server"]["state"], "supervised")
            self.assertEqual(backing["server"]["pid"], child.pid)
            # A running server means Start is inert; Stop is the control.
            self.assertIsNone(backing["launch"])
            self.assertIn("already running",
                          backing["not_launchable_reason"].lower())
        finally:
            child.terminate()
            child.wait(timeout=10)

    def test_unrecorded_listener_is_reported_external(self):
        self._add_model("Qwen4-35B-A3B-NVFP4.basalt")
        port = _free_port()
        configuration_id = self._create(f"http://127.0.0.1:{port}/v1")
        server = ThreadingHTTPServer(("127.0.0.1", port), _ModelHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            deadline = time.time() + 5.0
            while time.time() < deadline:
                probe = socket.socket()
                try:
                    probe.connect(("127.0.0.1", port))
                    break
                except OSError:
                    time.sleep(0.05)
                finally:
                    probe.close()
            backing = self._resolve(configuration_id)["backing"][0]
            self.assertEqual(backing["server"]["state"], "external")
            self.assertTrue(backing["server"]["listening"])
            self.assertIn("Qwen4-35B-A3B",
                          backing["server"]["provided_models"] or [])
            self.assertIn("unverified", backing["server"]["note"].lower())
            self.assertIsNone(backing["launch"])
        finally:
            server.shutdown()
            server.server_close()

    def test_ambiguous_model_match_is_not_auto_launched(self):
        self._add_model("Qwen4-35B-A3B-NVFP4.basalt")
        self._add_model("Qwen4-35B-A3B-Q8.basalt")
        port = _free_port()
        configuration_id = self._create(f"http://127.0.0.1:{port}/v1")
        backing = self._resolve(configuration_id)["backing"][0]
        self.assertIsNone(backing["launch"])
        reason = backing["not_launchable_reason"] or ""
        self.assertIn("2", reason)
        self.assertIn("nvfp4", reason.lower())
        self.assertIn("q8", reason.lower())

    def test_missing_model_match_is_reported_honestly(self):
        port = _free_port()
        configuration_id = self._create(f"http://127.0.0.1:{port}/v1")
        backing = self._resolve(configuration_id)["backing"][0]
        self.assertEqual(backing["server"]["state"], "not-running")
        self.assertIsNone(backing["launch"])
        self.assertIn("no installed model file matches",
                      (backing["not_launchable_reason"] or "").lower())

    def test_resolution_without_a_launch_store_stays_honest(self):
        self._add_model("Qwen4-35B-A3B-NVFP4.basalt")
        port = _free_port()
        configuration_id = self._create(f"http://127.0.0.1:{port}/v1")
        backing = self._resolve(configuration_id, connection=None)["backing"][0]
        self.assertEqual(backing["server"]["state"], "not-running")
        self.assertIsNotNone(backing["launch"])

    def test_router_reports_unknown_configuration_as_404(self):
        router = build_configuration_runtime_router(
            self.store, self.lab, self.lock, stack=self.stack,
            home=self.home, destination=str(self.models),
            results_dir=str(self.tmp / "results"))
        endpoints = {route.path: route.endpoint for route in router.routes}
        with self.assertRaises(HTTPException) as ctx:
            endpoints["/api/v1/configurations/{configuration_id}/runtime"](
                configuration_id="does-not-exist")
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()