import hashlib
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from evo_core.backend_capability_api import (
    _capabilities, _run_probe, build_backend_capability_router, probe_backend_candidate, probe_backend_installation,
)


class BackendCapabilityProbeTests(unittest.TestCase):
    def test_capability_parser_reports_flags_as_observed_hints(self):
        found = _capabilities(
            "  --cpu-moe\n  --n-cpu-moe N\n  --cache-type-k TYPE\n"
            "  --cache-type-v TYPE\n  --no-kv-offload\n  --n-gpu-layers N\n"
            "  --ctx-size N\n  --model FNAME --host HOST --port PORT\n  --batch-size N\n  --ubatch-size N\n"
            "  --lazy-mode --moe-cache N --moe-cache-type TYPE"
        )
        self.assertTrue(all(found.values()))
        self.assertFalse(_capabilities("unrelated help text")["cpu_moe_all"])

    @unittest.skipUnless(os.name == "posix" and hasattr(os, "fork") and Path("/proc").is_dir(),
                         "process-group probe containment test requires Linux")
    def test_probe_timeout_kills_descendant_processes(self):
        with tempfile.TemporaryDirectory() as root:
            work = Path(root)
            executable = work / "forking-backend"
            executable.write_text(
                "#!/usr/bin/env python3\n"
                "import os, time\n"
                "pid = os.fork()\n"
                "if pid == 0:\n"
                "    time.sleep(30)\n"
                "else:\n"
                "    open(os.path.join(os.environ['HOME'], 'child.pid'), 'w').write(str(pid))\n"
                "    time.sleep(30)\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)
            with patch("evo_core.backend_capability_api._TIMEOUT_SECONDS", 2.0):
                result = _run_probe(executable, ["--version"], work)
            self.assertEqual(result["status"], "timeout")
            child_pid_file = work / "child.pid"
            self.assertTrue(child_pid_file.exists())
            child_pid = int(child_pid_file.read_text(encoding="utf-8"))
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                try:
                    state = Path(f"/proc/{child_pid}/stat").read_text(encoding="utf-8").split()[2]
                except (FileNotFoundError, ProcessLookupError):
                    break
                if state == "Z":
                    break
                time.sleep(0.02)
            else:
                self.fail("backend probe left a descendant process running after timeout")

    def test_local_candidate_probe_binds_execution_to_exact_file_hash(self):
        with tempfile.TemporaryDirectory() as root:
            executable = Path(root) / "llama-server"
            executable.write_text(
                "#!/usr/bin/env python3\\n"
                "import sys\\n"
                "if '--version' in sys.argv: print('llama.cpp candidate-build'); raise SystemExit(0)\\n"
                "if '--help' in sys.argv: print('--n-gpu-layers --ctx-size --cache-type-k --cache-type-v'); raise SystemExit(0)\\n"
                "raise SystemExit(2)\\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)
            digest = hashlib.sha256(executable.read_bytes()).hexdigest()
            evidence = probe_backend_candidate(str(executable), digest)
            self.assertEqual(evidence["status"], "verified")
            self.assertEqual(evidence["executable_sha256"], digest)
            self.assertTrue(evidence["capabilities"]["gpu_layer_offload"])
            self.assertIn("do not prove CUDA", " ".join(evidence["limitations"]))
            with self.assertRaisesRegex(ValueError, "changed after discovery"):
                probe_backend_candidate(str(executable), "0" * 64)

    def test_local_candidate_probe_route_requires_approval_and_persists_evidence(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = __import__("threading").RLock()
        router = build_backend_capability_router(db, lock)
        endpoint = next(
            item.endpoint for item in router.routes
            if getattr(item, "path", "") == "/api/v1/hardware/backend-candidate-probes"
            and "POST" in item.methods
        )
        with self.assertRaises(HTTPException) as denied:
            endpoint(type("Request", (), {
                "approved": False, "executable_path": "/tmp/llama-server",
                "executable_sha256": "a" * 64,
            })())
        self.assertEqual(denied.exception.status_code, 409)
        expected = {
            "executable_path": "/tmp/llama-server", "executable_sha256": "a" * 64,
            "status": "verified",
        }
        with patch("evo_core.backend_capability_api.probe_backend_candidate", return_value=expected):
            result = endpoint(type("Request", (), {
                "approved": True, "executable_path": "/tmp/llama-server",
                "executable_sha256": "a" * 64,
            })())
        self.assertEqual(result["status"], "verified")
        stored = db.execute("SELECT evidence_json FROM backend_candidate_probes").fetchone()
        self.assertEqual(json.loads(stored["evidence_json"])["executable_sha256"], "a" * 64)
        db.close()

    def test_probe_requires_approval_and_records_verified_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            executable = Path(root) / "llama-server"
            executable.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "if '--version' in sys.argv: print('llama.cpp test-build'); raise SystemExit(0)\n"
                "if '--help' in sys.argv: print('--cpu-moe --n-cpu-moe --ctx-size --no-kv-offload'); raise SystemExit(0)\n"
                "raise SystemExit(2)\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)
            db = sqlite3.connect(":memory:")
            db.row_factory = sqlite3.Row
            lock = __import__("threading").RLock()
            db.execute(
                """CREATE TABLE backend_install_jobs (
                    id TEXT PRIMARY KEY, manifest_json TEXT, manifest_sha256 TEXT,
                    result_json TEXT, promotion_marker_sha256 TEXT, status TEXT
                )"""
            )
            db.execute(
                "INSERT INTO backend_install_jobs VALUES(?,?,?,?,?,?)",
                ("job", json.dumps({"destination": root}), "a" * 64,
                 json.dumps({"executable_path": str(executable)}), "b" * 64, "completed"),
            )
            router = build_backend_capability_router(db, lock)
            endpoint = next(
                item.endpoint for item in router.routes
                if getattr(item, "path", "") .endswith("/capability-probe")
            )
            with self.assertRaises(HTTPException) as denied:
                endpoint("job", type("Request", (), {"approved": False})())
            self.assertEqual(denied.exception.status_code, 409)

            with patch(
                "evo_core.backend_capability_api._verify_promoted_installation",
                return_value={"executable_path": str(executable)},
            ):
                evidence = endpoint("job", type("Request", (), {"approved": True})())
            self.assertEqual(evidence["status"], "verified")
            self.assertEqual(evidence["dependency_status"], "dynamic_loader_resolved")
            self.assertTrue(evidence["capabilities"]["cpu_moe_all"])
            self.assertIn("not proof", " ".join(evidence["limitations"]))
            stored = db.execute(
                "SELECT evidence_json FROM backend_capability_probes WHERE installation_id='job'"
            ).fetchone()
            self.assertIsNotNone(stored)
            self.assertEqual(json.loads(stored["evidence_json"])["status"], "verified")
            db.close()


if __name__ == "__main__":
    unittest.main()
