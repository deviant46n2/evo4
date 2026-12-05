import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from evo_core.backend_capability_api import (
    _capabilities, build_backend_capability_router, probe_backend_installation,
)


class BackendCapabilityProbeTests(unittest.TestCase):
    def test_capability_parser_reports_flags_as_observed_hints(self):
        found = _capabilities(
            "  --cpu-moe\n  --n-cpu-moe N\n  --cache-type-k TYPE\n"
            "  --cache-type-v TYPE\n  --no-kv-offload\n  --n-gpu-layers N\n"
            "  --ctx-size N\n  --batch-size N\n  --ubatch-size N"
        )
        self.assertTrue(all(found.values()))
        self.assertFalse(_capabilities("unrelated help text")["cpu_moe_all"])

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
