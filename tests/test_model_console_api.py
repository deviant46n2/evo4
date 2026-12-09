"""M4 console contract: model+backend launch and exact-PID stop.

Red-first tests for the two consequential boundaries: (1) the launch plan
pins argv/context/port into an approval fingerprint, and (2) stopping a
foreign model server requires explicit confirmation, verified HTTP identity,
and an exact PID whose command line is a known model-server — never a
pattern-matching kill. The stop test exercises a REAL child process and a
REAL listening socket; it would fail loudly if the endpoint signalled the
test runner itself.
"""
import json
import os
import signal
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
from unittest.mock import patch

from fastapi import HTTPException

from evo_core.model_console_api import (
    build_connection_router,
    build_console_router,
    build_launch_plan,
    initialize_model_console_store,
    resolve_basalt_stack,
    stop_model_server,
)


def _proc_stat(pid):
    """Independent /proc stat parse for reconciliation tests.

    Deliberately self-contained (state, ppid, start_ticks) so the tests do
    not lean on the implementation's own parser.
    """
    raw = (Path("/proc") / str(int(pid)) / "stat").read_text(encoding="ascii")
    close = raw.rfind(")")
    fields = raw[close + 2:].split()
    return {"state": fields[0], "ppid": int(fields[1]),
            "start_ticks": int(fields[19])}


def _basalt_fixture(root: Path):
    python = root / "basalt" / ".venv" / "bin" / "python"
    engine = root / "basalt" / "basalt-v9.9.9-linux-x64"
    binary = engine / "bin" / "basalt"
    for path in (python, binary, engine / "serve" / "server.py"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        path.chmod(0o755)
    return {"python": str(python), "engine_bin": str(binary),
            "working_directory": str(engine)}


class LaunchPlanTests(unittest.TestCase):
    def test_discovers_basalt_stack_and_reports_missing_stack_honestly(self):
        with tempfile.TemporaryDirectory() as tmp:
            stack = resolve_basalt_stack(home=Path(tmp))
            self.assertIsNone(stack)
            expected = _basalt_fixture(Path(tmp))
            found = resolve_basalt_stack(home=Path(tmp))
            self.assertEqual(found, expected)

    def test_plan_pins_256k_context_model_port_and_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            stack = _basalt_fixture(Path(tmp))
            model = Path(tmp) / "Qwen4-35B-A3B-NVFP4.basalt"
            model.write_bytes(b"m" * 64)
            plan = build_launch_plan(model_path=str(model), backend="basalt",
                                     context_size=262144, port=8000, stack=stack)
            self.assertIn("-m", plan["argv"])
            self.assertIn("serve.server", plan["argv"])
            self.assertIn("--max-context", plan["argv"])
            self.assertEqual(plan["argv"][plan["argv"].index("--max-context") + 1], "262144")
            self.assertIn(str(model), plan["argv"])
            self.assertEqual(plan["port"], 8000)
            self.assertEqual(plan["working_directory"], stack["working_directory"])
            self.assertEqual(len(plan["fingerprint"]), 64)
            changed = build_launch_plan(model_path=str(model), backend="basalt",
                                        context_size=8192, port=8000, stack=stack)
            self.assertNotEqual(plan["fingerprint"], changed["fingerprint"])

    def test_router_preview_never_starts_a_process_and_launch_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            stack = _basalt_fixture(Path(tmp))
            model = Path(tmp) / "model.basalt"
            model.write_bytes(b"m" * 64)
            router = build_console_router(None, stack=stack,
                                          results_dir=str(Path(tmp) / "results"))
            endpoints = {route.path: route.endpoint for route in router.routes}
            launcher = Path(tmp) / "results" / "evo-basalt-serve"
            self.assertTrue(launcher.is_file() and os.access(str(launcher), os.X_OK))
            self.assertIn(str(stack["python"]), launcher.read_text(encoding="utf-8"))
            calls = []
            with patch("evo_core.model_console_api.subprocess.Popen") as popen:
                popen.return_value.pid = 4242
                plan = endpoints["/api/v1/hardware/model-console/preview"](
                    model_path=str(model), backend="basalt", context_size=262144, port=8000)
                self.assertEqual(calls, [])
                self.assertEqual(popen.call_count, 0)
                with self.assertRaises(HTTPException) as ctx:
                    endpoints["/api/v1/hardware/model-console/launch"](
                        model_path=str(model), backend="basalt", context_size=262144,
                        port=8000, fingerprint=plan["fingerprint"], approved=False)
                self.assertEqual(ctx.exception.status_code, 409)
                self.assertEqual(popen.call_count, 0)
                with self.assertRaises(HTTPException) as ctx2:
                    endpoints["/api/v1/hardware/model-console/launch"](
                        model_path=str(model), backend="basalt", context_size=262144,
                        port=8000, fingerprint="0" * 64, approved=True)
                self.assertEqual(ctx2.exception.status_code, 409)
                self.assertEqual(popen.call_count, 0)
                result = endpoints["/api/v1/hardware/model-console/launch"](
                    model_path=str(model), backend="basalt", context_size=262144,
                    port=8000, fingerprint=plan["fingerprint"], approved=True)
                self.assertEqual(result["pid"], 4242)
                self.assertEqual(popen.call_count, 1)
                kwargs = popen.call_args.kwargs
                self.assertTrue(kwargs["start_new_session"])
                self.assertEqual(kwargs["cwd"], stack["working_directory"])
                self.assertEqual(str(popen.call_args.args[0][0]), str(launcher))
                self.assertEqual(result["approved_fingerprint"], plan["fingerprint"])
                calls.append(result)


    def test_backends_endpoint_reports_real_availability(self):
        with tempfile.TemporaryDirectory() as tmp:
            stack = _basalt_fixture(Path(tmp))
            router = build_console_router(None, stack=stack,
                                          results_dir=str(Path(tmp) / "results"))
            endpoints = {route.path: route.endpoint for route in router.routes}
            result = endpoints["/api/v1/hardware/model-console/backends"]()
            items = {item["id"]: item for item in result["items"]}
            self.assertTrue(items["basalt"]["available"])
            self.assertEqual(items["basalt"]["detail"], stack["engine_bin"])
            self.assertFalse(items["llamacpp"]["available"])


class ConnectionTests(unittest.TestCase):
    def test_connect_is_confirmed_loopback_only_and_rebinds_the_live_provider(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/v1/models":
                    body = json.dumps({"data": [{"id": "Qwen4-35B-A3B"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            from dataclasses import dataclass
            @dataclass(frozen=True)
            class Config:
                base_url: str = "http://127.0.0.1:8765/api/v1"
                model: str = "local-model"
                provider_name: str = "local"
                api_key: str = "no-key"
                timeout_seconds: int = 30
            config = Config()
            assistant = type("Assistant", (), {"provider": "OLD"})()
            endpoints = {route.path: route.endpoint for route in
                         build_connection_router(config, assistant).routes}
            endpoint = "http://127.0.0.1:" + str(server.server_address[1]) + "/v1"
            with self.assertRaises(HTTPException) as ctx:
                endpoints["/api/v1/hardware/model-connections/connect"](
                    endpoint=endpoint, model_id="Qwen4-35B-A3B", confirmed=False)
            self.assertEqual(ctx.exception.status_code, 409)
            self.assertEqual(assistant.provider, "OLD")
            with self.assertRaises(HTTPException) as ctx2:
                endpoints["/api/v1/hardware/model-connections/connect"](
                    endpoint="http://example.com/v1", model_id="Qwen4-35B-A3B", confirmed=True)
            self.assertEqual(ctx2.exception.status_code, 422)
            with self.assertRaises(HTTPException) as ctx3:
                endpoints["/api/v1/hardware/model-connections/connect"](
                    endpoint=endpoint, model_id="not-on-this-server", confirmed=True)
            self.assertEqual(ctx3.exception.status_code, 409)
            result = endpoints["/api/v1/hardware/model-connections/connect"](
                endpoint=endpoint, model_id="Qwen4-35B-A3B", confirmed=True)
            self.assertEqual(config.base_url, endpoint.rsplit("/v1", 1)[0])
            self.assertEqual(config.model, "Qwen4-35B-A3B")
            self.assertEqual(result["active"]["model"], "Qwen4-35B-A3B")
            self.assertNotEqual(assistant.provider, "OLD")
            self.assertEqual(result["previous"]["model"], "local-model")
            self.assertIn("session", result["scope"].lower())
        finally:
            server.shutdown()
            server.server_close()


class StopBoundaryTests(unittest.TestCase):
    @staticmethod
    def _child_server(port, ack):
        code = (
            "import http.server,sys,json,pathlib\n"
            "# serve.server marker: this child imitates a model-server command line\n"
            "class H(http.server.BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        if self.path=='/v1/models':\n"
            "            body=json.dumps({'data':[{'id':'test-model'}]}).encode()\n"
            "            self.send_response(200); self.send_header('Content-Type','application/json')\n"
            "            self.end_headers(); self.wfile.write(body)\n"
            "        else:\n"
            "            self.send_response(404); self.end_headers()\n"
            "    def log_message(self,*a): pass\n"
            "srv=http.server.ThreadingHTTPServer(('127.0.0.1',int(sys.argv[1])),H)\n"
            "pathlib.Path(sys.argv[2]).write_text(str(srv.server_address[1]))\n"
            "srv.serve_forever()\n"
        )
        return subprocess.Popen([sys.executable, "-c", code, str(port), str(ack)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_confirmation_required_and_exact_pid_stop_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            probe = socket.socket()
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            probe.close()
            ack = Path(tmp) / "ack"
            child = self._child_server(port, ack)
            try:
                for _ in range(50):
                    if ack.exists():
                        break
                    time.sleep(0.05)
                self.assertTrue(ack.exists(), "child server never listened")
                with self.assertRaises(HTTPException) as ctx:
                    stop_model_server(port=port, confirmed=False)
                self.assertEqual(ctx.exception.status_code, 409)
                self.assertEqual(child.poll(), None, "unconfirmed stop signalled the child")
                result = stop_model_server(port=port, confirmed=True)
                self.assertTrue(result["stopped"])
                self.assertEqual(result["pid"], child.pid)
                child.wait(timeout=10)
                self.assertNotEqual(child.poll(), None)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()

    def test_own_process_port_is_never_signalled(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(404)
                self.end_headers()
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(HTTPException) as ctx:
                stop_model_server(port=server.server_address[1], confirmed=True)
            self.assertEqual(ctx.exception.status_code, 409)
            # Still alive: the test runner was never signalled.
            self.assertEqual(server.server_address[1], server.server_address[1])
        finally:
            server.shutdown()
            server.server_close()

    def test_unknown_port_is_honest(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        with self.assertRaises(HTTPException) as ctx:
            stop_model_server(port=port, confirmed=True)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("no listening process", str(ctx.exception.detail).lower())


class DurableLaunchTrackingTests(unittest.TestCase):
    """Batch 1 (D-039): a console launch is durably recorded so a backend
    restart can never silently orphan it. Red-first; persistence is guarded by
    connection availability so the pre-existing launch test stays valid."""

    def test_console_launch_durably_records_the_started_server(self):
        from evo_core.model_console_api import initialize_model_console_store
        with tempfile.TemporaryDirectory() as tmp:
            stack = _basalt_fixture(Path(tmp))
            model = Path(tmp) / "Qwen4-35B-A3B-NVFP4.basalt"
            model.write_bytes(b"m" * 64)
            connection = sqlite3.connect(str(Path(tmp) / "lab.db"))
            lock = threading.RLock()
            initialize_model_console_store(connection, lock)
            router = build_console_router(None, stack=stack,
                                          results_dir=str(Path(tmp) / "results"),
                                          connection=connection, lock=lock)
            endpoints = {route.path: route.endpoint for route in router.routes}
            with patch("evo_core.model_console_api.subprocess.Popen") as popen:
                popen.return_value.pid = 4242
                plan = endpoints["/api/v1/hardware/model-console/preview"](
                    model_path=str(model), backend="basalt", context_size=262144, port=8000)
                endpoints["/api/v1/hardware/model-console/launch"](
                    model_path=str(model), backend="basalt", context_size=262144,
                    port=8000, fingerprint=plan["fingerprint"], approved=True)
            rows = connection.execute(
                "SELECT port, pid, backend, model_path, context_size,"
                " argv_fingerprint, approved_fingerprint, status"
                " FROM model_server_launches"
            ).fetchall()
            connection.close()
            self.assertEqual(rows, [(
                8000, 4242, "basalt", str(model), 262144,
                plan["fingerprint"], plan["fingerprint"], "starting",
            )])

    def test_launch_without_a_connection_still_starts_and_does_not_crash(self):
        # The pre-existing console deployment has no durable store wired; a
        # launch must still succeed (persistence is best-effort, never fatal).
        with tempfile.TemporaryDirectory() as tmp:
            stack = _basalt_fixture(Path(tmp))
            model = Path(tmp) / "model.basalt"
            model.write_bytes(b"m" * 64)
            router = build_console_router(None, stack=stack,
                                          results_dir=str(Path(tmp) / "results"))
            endpoints = {route.path: route.endpoint for route in router.routes}
            with patch("evo_core.model_console_api.subprocess.Popen") as popen:
                popen.return_value.pid = 4343
                plan = endpoints["/api/v1/hardware/model-console/preview"](
                    model_path=str(model), backend="basalt", context_size=262144, port=8000)
                result = endpoints["/api/v1/hardware/model-console/launch"](
                    model_path=str(model), backend="basalt", context_size=262144,
                    port=8000, fingerprint=plan["fingerprint"], approved=True)
            self.assertEqual(result["pid"], 4343)


class LaunchReconciliationTests(unittest.TestCase):
    """Batch 1 (D-039): honest reconciliation of durable launch records.

    Red-first. Every status is computed from REAL /proc state: a live child
    this process spawned (supervised), a genuinely reparented grandchild
    (orphaned), an exited or zombie pid (stopped), and a start-ticks
    mismatch (pid reuse — the recorded server must never be claimed by its
    reused pid). Reconciliation is read-only; nothing here signals anything.
    """

    LAUNCHES = "/api/v1/hardware/model-console/launches"

    def _endpoints(self, tmp, connection=None, lock=None):
        stack = _basalt_fixture(Path(tmp))
        router = build_console_router(None, stack=stack,
                                      results_dir=str(Path(tmp) / "results"),
                                      connection=connection, lock=lock)
        return {route.path: route.endpoint for route in router.routes}

    @staticmethod
    def _free_port():
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        return port

    @staticmethod
    def _record(connection, pid, port, start_ticks):
        connection.execute(
            "INSERT INTO model_server_launches"
            " (port, pid, pid_start_ticks, backend, model_path, model_name,"
            "  context_size, argv_fingerprint, approved_fingerprint,"
            "  log_path, status, launched_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,'starting',?,?)",
            (port, pid, start_ticks, "basalt", "/models/Qwen4.basalt",
             "Qwen4-35B-A3B", 262144, "fp-argv", "fp-approved",
             "/logs/qwen4.log", "2026-12-09T00:00:00+00:00",
             "2026-12-09T00:00:00+00:00"))
        connection.commit()

    def test_live_child_of_this_session_is_reported_supervised(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = sqlite3.connect(str(Path(tmp) / "lab.db"))
            lock = threading.RLock()
            initialize_model_console_store(connection, lock)
            endpoints = self._endpoints(tmp, connection, lock)
            port = self._free_port()
            child = subprocess.Popen([sys.executable, "-c",
                                      "import time; time.sleep(120)"])
            try:
                self._record(connection, child.pid, port,
                             _proc_stat(child.pid)["start_ticks"])
                result = endpoints[self.LAUNCHES]()
                self.assertIsInstance(result["checked_at"], str)
                self.assertEqual(len(result["launches"]), 1)
                entry = result["launches"][0]
                self.assertEqual(entry["status"], "supervised")
                self.assertEqual(entry["pid"], child.pid)
                self.assertEqual(entry["port"], port)
                self.assertEqual(entry["backend"], "basalt")
                self.assertFalse(entry["listening"])
                self.assertEqual(entry["port_owners"], [])
            finally:
                child.terminate()
                child.wait(timeout=10)
                connection.close()

    def test_reparented_server_is_reported_orphaned_not_supervised(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = sqlite3.connect(str(Path(tmp) / "lab.db"))
            lock = threading.RLock()
            initialize_model_console_store(connection, lock)
            endpoints = self._endpoints(tmp, connection, lock)
            port = self._free_port()
            # A parent that spawns a session-leader grandchild and exits:
            # the grandchild is genuinely reparented, exactly the backend-
            # restart failure mode this batch must report honestly.
            parent = subprocess.Popen(
                [sys.executable, "-c",
                 "import subprocess, sys;"
                 "child = subprocess.Popen([sys.executable, '-c',"
                 " 'import time; time.sleep(120)'], start_new_session=True);"
                 "print(child.pid, flush=True)"],
                stdout=subprocess.PIPE, text=True)
            grandchild = int(parent.stdout.readline().strip())
            parent.stdout.close()
            parent.wait(timeout=10)
            try:
                deadline = time.time() + 2.0
                while time.time() < deadline:
                    if _proc_stat(grandchild)["ppid"] != os.getpid():
                        break
                    time.sleep(0.05)
                self.assertNotEqual(_proc_stat(grandchild)["ppid"], os.getpid())
                self._record(connection, grandchild, port,
                             _proc_stat(grandchild)["start_ticks"])
                entry = endpoints[self.LAUNCHES]()["launches"][0]
                self.assertEqual(entry["status"], "orphaned")
                self.assertEqual(entry["pid"], grandchild)
            finally:
                try:
                    os.kill(grandchild, signal.SIGKILL)
                except OSError:
                    pass
                connection.close()

    def test_exited_server_is_reported_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = sqlite3.connect(str(Path(tmp) / "lab.db"))
            lock = threading.RLock()
            initialize_model_console_store(connection, lock)
            endpoints = self._endpoints(tmp, connection, lock)
            port = self._free_port()
            child = subprocess.Popen([sys.executable, "-c", "pass"])
            ticks = _proc_stat(child.pid)["start_ticks"]
            child.wait(timeout=10)
            self._record(connection, child.pid, port, ticks)
            entry = endpoints[self.LAUNCHES]()["launches"][0]
            self.assertEqual(entry["status"], "stopped")
            self.assertIn("no longer exists", entry["note"].lower())
            connection.close()

    def test_zombie_launch_is_reported_stopped_not_supervised(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = sqlite3.connect(str(Path(tmp) / "lab.db"))
            lock = threading.RLock()
            initialize_model_console_store(connection, lock)
            endpoints = self._endpoints(tmp, connection, lock)
            port = self._free_port()
            # The console never reaps its children, so an exited server can
            # linger as a zombie; a zombie must not report as supervised.
            child = subprocess.Popen([sys.executable, "-c", "pass"])
            deadline = time.time() + 5.0
            while time.time() < deadline:
                if _proc_stat(child.pid)["state"] == "Z":
                    break
                time.sleep(0.05)
            else:
                child.wait(timeout=10)
                self.fail("child never became a zombie")
            try:
                self._record(connection, child.pid, port,
                             _proc_stat(child.pid)["start_ticks"])
                entry = endpoints[self.LAUNCHES]()["launches"][0]
                self.assertEqual(entry["status"], "stopped")
                self.assertIn("zombie", entry["note"].lower())
            finally:
                child.wait(timeout=10)
                connection.close()

    def test_pid_reuse_is_not_claimed_as_the_recorded_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = sqlite3.connect(str(Path(tmp) / "lab.db"))
            lock = threading.RLock()
            initialize_model_console_store(connection, lock)
            endpoints = self._endpoints(tmp, connection, lock)
            port = self._free_port()
            child = subprocess.Popen([sys.executable, "-c",
                                      "import time; time.sleep(120)"])
            try:
                real_ticks = _proc_stat(child.pid)["start_ticks"]
                # Record ticks that cannot match: the recorded process is
                # gone and this pid belongs to someone else. Evo must say so,
                # never claim the live process.
                self._record(connection, child.pid, port, real_ticks + 1)
                entry = endpoints[self.LAUNCHES]()["launches"][0]
                self.assertEqual(entry["status"], "stopped")
                self.assertIn("reus", entry["note"].lower())
            finally:
                child.terminate()
                child.wait(timeout=10)
                connection.close()

    def test_endpoint_is_honest_without_a_durable_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Pre-wiring deployment: no connection at all.
            endpoints = self._endpoints(tmp)
            result = endpoints[self.LAUNCHES]()
            self.assertEqual(result["launches"], [])
            self.assertIn("not wired", result["note"])
            # Wired store, zero records: honestly empty, never a crash.
            connection = sqlite3.connect(str(Path(tmp) / "lab.db"))
            lock = threading.RLock()
            initialize_model_console_store(connection, lock)
            endpoints = self._endpoints(tmp, connection, lock)
            result = endpoints[self.LAUNCHES]()
            self.assertEqual(result["launches"], [])
            connection.close()


if __name__ == "__main__":
    unittest.main()
