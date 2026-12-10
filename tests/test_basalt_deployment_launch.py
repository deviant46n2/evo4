"""Behavioral coverage for the Basalt managed-deployment launch verification chain.

Activation must be refused unless live process identity, the approved model
path in the live /proc cmdline, bounded inference evidence, GPU attribution,
and a final identity re-check all hold. The happy path exercises the real OS
boundary (a real workload process verified through real /proc); only the
network and GPU-observation seams are patched collaborators.
"""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from evo_core.basalt_deployment_api import (
    BasaltLaunchApproval, build_basalt_deployment_router,
)
from evo_experiments.runtime_lifecycle import _proc_stat


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


class _UnusedExecutor:
    def submit(self, *args, **kwargs):
        raise AssertionError("launch must not queue executor work")


class _FakeRuntimeService:
    """Injected runtime service; optionally spawns a real workload process
    whose live /proc identity the launch flow must verify."""

    def __init__(self):
        self.calls = []
        self.stop_calls = []
        self.workload = None
        self.workload_argv = None
        self.record_override = None

    def create(self, **kwargs):
        self.calls.append(kwargs)
        record = {"id": "runtime-1", "pid": 0, "process_start_ticks": 0,
                  "process_group_id": 0, "guardian_pid": 0,
                  "guardian_start_ticks": 0, "guardian_exe_device": 0,
                  "guardian_exe_inode": 0}
        if self.workload_argv is not None:
            proc = subprocess.Popen(self.workload_argv, start_new_session=True,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            self.workload = proc
            stat = _proc_stat(proc.pid)
            exe = Path("/proc/%d/exe" % proc.pid).stat()
            # Deterministic-spawn contract: the recorded process must be
            # observable through /proc with exactly the intended argv before
            # launch reads it. A transient empty cmdline (e.g., an exited
            # child not yet reaped) would otherwise surface as a misleading
            # model-path mismatch inside the launch flow.
            deadline = time.monotonic() + 2.0
            cmdline = b""
            while time.monotonic() < deadline:
                try:
                    cmdline = Path("/proc/%d/cmdline" % proc.pid).read_bytes()
                except OSError:
                    cmdline = b""
                if cmdline:
                    break
                time.sleep(0.01)
            observed = [item for item in cmdline.split(b"\x00") if item]
            if observed != [os.fsencode(item) for item in self.workload_argv]:
                raise RuntimeError(
                    "spawned workload /proc cmdline diverged from argv; poll=%r observed=%r argv=%r"
                    % (proc.poll(), observed, self.workload_argv))
            record.update({
                "pid": proc.pid,
                "process_start_ticks": stat["start_ticks"],
                "process_group_id": stat["pgrp"],
                "guardian_pid": proc.pid,
                "guardian_start_ticks": stat["start_ticks"],
                "guardian_exe_device": int(exe.st_dev),
                "guardian_exe_inode": int(exe.st_ino),
            })
        if self.record_override:
            record.update(self.record_override)
        return record

    def stop(self, runtime_id):
        self.stop_calls.append(runtime_id)
        self._kill_workload()
        return True

    def _kill_workload(self):
        if self.workload is not None and self.workload.poll() is None:
            self.workload.kill()
            try:
                self.workload.wait(timeout=5)
            except Exception:
                pass

    def cleanup(self):
        self._kill_workload()


class _ModelApiServer:
    """Loopback OpenAI-compatible fixture: /v1/models plus streaming chat."""

    def __init__(self, model_id="Qwen4-35B-A3B", smoke_reply="EVO_READY",
                 tail_reply="TAIL-MARK-777"):
        self.model_id = model_id
        self.smoke_reply = smoke_reply
        self.tail_reply = tail_reply
        self.chat_requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/v1/models":
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps({"data": [{"id": outer.model_id}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.path != "/v1/chat/completions":
                    self.send_response(404)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                outer.chat_requests.append(body)
                prompt = json.dumps(body.get("messages", []))
                reply = outer.tail_reply if "TAIL-MARK-777" in prompt else outer.smoke_reply
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for event in ({"choices": [{"delta": {"content": reply}}]},
                              {"choices": [{"delta": {}, "finish_reason": "stop"}]}):
                    self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class BasaltDeploymentLaunchVerificationTests(unittest.TestCase):
    LAUNCH_PATH = "/api/v1/hardware/basalt/deployment/{proposal_id}/launch"

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        root = Path(self._temp.name).resolve()
        self.acquisition = sqlite3.connect(":memory:")
        self.acquisition.row_factory = sqlite3.Row
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.service = _FakeRuntimeService()
        self.server = None
        model_file = root / "models" / "Qwen4-fake.basalt"
        model_file.parent.mkdir(parents=True)
        model_file.write_bytes(b"fake-model-pack-bytes")
        self.model_path = str(model_file.resolve())
        backend = root / "backends" / "basalt" / "0.7.0" / "basalt"
        backend.parent.mkdir(parents=True)
        backend.write_bytes(b"fake-backend-binary")
        self.backend_path = str(backend.resolve())
        self.model_sha = _sha256_file(self.model_path)
        self.backend_sha = _sha256_file(self.backend_path)
        router = build_basalt_deployment_router(
            self.acquisition, self.lock, self.db, self.lock,
            _UnusedExecutor(), self.service)
        self.launch = {route.path: route.endpoint
                       for route in router.routes}[self.LAUNCH_PATH]
        self._patch_module("_host_preflight", lambda: {
            "eligible": True, "evidence": {"ram_available_mib": 20000}})
        self._patch_module("sample_nvidia_smi", lambda: {
            "gpu_processes": [], "gpu_processes_available": False})
        self._patch_module("attribute_gpu_processes_to_group",
                           lambda *args, **kwargs: {
                               "status": "attributed", "memory_used_mib": 12345})
        self.addCleanup(self._temp.cleanup)
        self.addCleanup(self.service.cleanup)
        self.addCleanup(self.acquisition.close)
        self.addCleanup(self.db.close)

    def _patch_module(self, name, *args, **kwargs):
        patcher = patch("evo_core.basalt_deployment_api." + name, *args, **kwargs)
        patcher.start()
        self.addCleanup(patcher.stop)
        return patcher

    def _start_server(self, **options):
        self.server = _ModelApiServer(**options)
        self.addCleanup(self.server.close)
        return self.server

    def _payload(self):
        return {
            "model_path": self.model_path,
            "model_sha256": self.model_sha,
            "model_revision": "6c7102b3",
            "model_manifest_sha256": "a" * 64,
            "backend_binary": self.backend_path,
            "backend_sha256": self.backend_sha,
            "backend_version": "0.7.0",
            "expert_profile": str(Path(self.backend_path).parent / "expert.json"),
            "port": self.server.port,
            "argv": [self.backend_path, "serve", self.model_path,
                     "--host", "127.0.0.1", "--port", str(self.server.port)],
            "host": {"ram_available_mib": 20000},
            "configuration": {"max_context": 8192, "max_running": 1, "kv": "int8",
                              "ple_io": "direct", "vision": "dynamic",
                              "ram_reserve_mib": 2048},
            "resource_gate": {"available_ram_mib": 20000,
                              "minimum_ram_mib": 18500, "free_vram_mib": 15000},
        }

    def _insert_proposal(self, payload, fingerprint="a" * 64,
                         proposal_id="proposal-1", status="previewed", expires=None):
        now = datetime.now(timezone.utc)
        expires = expires or (now + timedelta(minutes=5)).isoformat()
        self.db.execute(
            "INSERT INTO basalt_deployment_proposals "
            "(id,fingerprint,payload_json,status,created_at,expires_at) "
            "VALUES(?,?,?,?,?,?)",
            (proposal_id, fingerprint, json.dumps(payload), status,
             now.isoformat(), expires))
        self.db.commit()

    def _call_launch(self, proposal_id="proposal-1", approved=True, fingerprint=None):
        row = self.db.execute(
            "SELECT fingerprint FROM basalt_deployment_proposals WHERE id=?",
            (proposal_id,)).fetchone()
        request = BasaltLaunchApproval(
            approved=approved, fingerprint=fingerprint or row["fingerprint"])
        return self.launch(proposal_id=proposal_id, request=request)

    def _workload(self, with_model_path=True):
        argv = [sys.executable, "-c", "import time; time.sleep(300)"]
        if with_model_path:
            argv.append(self.model_path)
        self.service.workload_argv = argv

    def _expect_launch_error(self, reason_fragment, stopped):
        with self.assertRaises(HTTPException) as ctx:
            self._call_launch()
        self.assertEqual(ctx.exception.status_code, 409)
        detail = ctx.exception.detail
        self.assertIsInstance(detail, dict)
        self.assertIn(reason_fragment, detail["reason"])
        self.assertEqual(detail["runtime_stopped"], stopped)
        row = self.db.execute(
            "SELECT status FROM basalt_deployment_proposals WHERE id='proposal-1'"
        ).fetchone()
        self.assertEqual(row["status"], "failed")
        tables = {r["name"] for r in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn("active_model_runtime", tables)

    def test_launch_activates_with_full_identity_and_inference_evidence(self):
        self._start_server()
        payload = self._payload()
        self._workload()
        self._insert_proposal(payload)
        result = self._call_launch()
        self.assertEqual(result["status"], "running")
        self.assertTrue(result["active_in_chat"])
        self.assertEqual(result["model_id"], "Qwen4-35B-A3B")
        self.assertEqual(result["base_url"],
                         "http://127.0.0.1:" + str(self.server.port))
        evidence = result["evidence"]
        self.assertEqual(evidence["status"], "passed")
        self.assertEqual(evidence["smoke_test"]["status"], "passed")
        self.assertEqual(evidence["tail_test"]["status"], "passed")
        self.assertEqual(evidence["gpu"]["status"], "attributed")
        self.assertEqual(self.service.stop_calls, [])
        self.assertEqual(len(self.service.calls), 1)
        proposal = self.db.execute(
            "SELECT * FROM basalt_deployment_proposals WHERE id='proposal-1'"
        ).fetchone()
        self.assertEqual(proposal["status"], "running")
        self.assertEqual(proposal["runtime_id"], "runtime-1")
        active = self.db.execute(
            "SELECT * FROM active_model_runtime WHERE singleton_id=1").fetchone()
        self.assertEqual(active["model_id"], "Qwen4-35B-A3B")
        self.assertEqual(active["approval_proposal_id"], "proposal-1")
        self.assertIn("passed", active["smoke_test_json"])
        # The live workload process must still run after activation.
        self.assertIsNone(self.service.workload.poll())

    def test_launch_stops_runtime_when_process_identity_drifts(self):
        self._start_server()
        payload = self._payload()
        self._workload()
        self.service.record_override = {"process_start_ticks": 999999}
        self._insert_proposal(payload)
        self._expect_launch_error("could not be verified", stopped=True)
        self.assertEqual(self.service.stop_calls, ["runtime-1"])

    def test_launch_stops_runtime_when_live_cmdline_lacks_model_path(self):
        self._start_server()
        payload = self._payload()
        self._workload(with_model_path=False)
        self._insert_proposal(payload)
        self._expect_launch_error("does not contain the approved model path",
                                  stopped=True)
        self.assertEqual(self.service.stop_calls, ["runtime-1"])

    def test_launch_requires_explicit_approval(self):
        self._start_server()
        self._insert_proposal(self._payload())
        with self.assertRaises(HTTPException) as ctx:
            self._call_launch(approved=False)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.service.calls, [])

    def test_launch_rejects_expired_proposal(self):
        self._start_server()
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self._insert_proposal(self._payload(), expires=past)
        with self.assertRaises(HTTPException) as ctx:
            self._call_launch()
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.service.calls, [])

    def test_launch_rejects_fingerprint_mismatch(self):
        self._start_server()
        self._insert_proposal(self._payload(), fingerprint="a" * 64)
        with self.assertRaises(HTTPException) as ctx:
            self._call_launch(fingerprint="b" * 64)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.service.calls, [])

    def test_launch_rejects_already_claimed_proposal(self):
        self._start_server()
        self._insert_proposal(self._payload(), status="launching")
        with self.assertRaises(HTTPException) as ctx:
            self._call_launch()
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(self.service.calls, [])

    def test_launch_fails_closed_when_model_hash_changes_after_preview(self):
        self._start_server()
        payload = self._payload()
        payload["model_sha256"] = "0" * 64
        self._insert_proposal(payload)
        with self.assertRaises(HTTPException) as ctx:
            self._call_launch()
        self.assertEqual(ctx.exception.status_code, 409)
        detail = ctx.exception.detail
        self.assertIn("identity changed after preview", detail["reason"])
        self.assertFalse(detail["runtime_stopped"])
        self.assertEqual(self.service.calls, [])
        row = self.db.execute(
            "SELECT status FROM basalt_deployment_proposals WHERE id='proposal-1'"
        ).fetchone()
        self.assertEqual(row["status"], "failed")

    def test_launch_fails_closed_when_host_gate_regresses(self):
        self._start_server()
        self._insert_proposal(self._payload())
        self._patch_module("_host_preflight", lambda: {
            "eligible": True, "evidence": {"ram_available_mib": 1000}})
        with self.assertRaises(HTTPException) as ctx:
            self._call_launch()
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("gate changed after approval", ctx.exception.detail["reason"])
        self.assertEqual(self.service.calls, [])

    def test_launch_fails_closed_when_smoke_inference_does_not_confirm(self):
        self._start_server(smoke_reply="NOT-READY")
        payload = self._payload()
        self._workload()
        self._insert_proposal(payload)
        self._expect_launch_error(
            "did not pass the bounded inference smoke test", stopped=True)
        self.assertEqual(self.service.stop_calls, ["runtime-1"])

    def test_launch_fails_closed_when_tail_integrity_fails(self):
        self._start_server(tail_reply="WRONG-TAIL")
        payload = self._payload()
        self._workload()
        self._insert_proposal(payload)
        self._expect_launch_error(
            "failed the long-prompt tail-integrity test", stopped=True)
        self.assertEqual(self.service.stop_calls, ["runtime-1"])

    def test_launch_fails_closed_when_gpu_use_cannot_be_attributed(self):
        self._start_server()
        payload = self._payload()
        self._workload()
        self._insert_proposal(payload)
        self._patch_module("attribute_gpu_processes_to_group",
                           lambda *args, **kwargs: {
                               "status": "unavailable", "error": "no processes"})
        self._expect_launch_error("could not be attributed", stopped=True)
        self.assertEqual(self.service.stop_calls, ["runtime-1"])

    def test_launch_rechecks_identity_before_final_activation(self):
        self._start_server()
        payload = self._payload()
        self._workload()
        self._insert_proposal(payload)
        # Call order: initial gate, readiness loop, post-inference, final.
        self._patch_module("verify_runtime_process_identity",
                           side_effect=[True, True, True, False])
        self._patch_module("verify_guardian_identity", return_value=True)
        self._expect_launch_error(
            "identity changed before final activation", stopped=True)
        self.assertEqual(self.service.stop_calls, ["runtime-1"])

    def test_launch_fails_closed_when_process_exits_during_startup(self):
        self._start_server()
        payload = self._payload()
        self._workload()
        self._insert_proposal(payload)
        # Initial gate passes; the readiness loop sees the process gone.
        self._patch_module("verify_runtime_process_identity",
                           side_effect=[True, False])
        self._patch_module("verify_guardian_identity", return_value=True)
        self._expect_launch_error("exited during startup", stopped=True)
        self.assertEqual(self.service.stop_calls, ["runtime-1"])
