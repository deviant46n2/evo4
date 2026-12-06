import hashlib
import sqlite3
import threading
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from evo_core.strata_backend_install_api import (
    StrataApprovalInput, build_strata_install_router,
)


def _preview(sequence=9, digest=None):
    digest = digest or hashlib.sha256(f"feed-{sequence}".encode()).hexdigest()
    return {
        "status": "signed_bundle_verified",
        "feed": {
            "release_tag": "v-test", "sequence": sequence, "key_id": "key-test",
            "payload_sha256": digest,
            "source_url": "https://github.com/Niko1221/Strata/releases/download/v-test/strata-feed.json",
            "expires_at": None,
        },
        "engine": {
            "component_id": "strata-q4-lite", "version": "0.1.75.1",
            "url": "https://github.com/Niko1221/Strata/releases/download/v-test/engine.tar.gz",
            "size_bytes": 100, "sha256": "a" * 64, "installed_bytes": 200,
        },
        "control": {
            "version": "0.1.75.0",
            "url": "https://github.com/Niko1221/Strata/releases/download/v-test/control.tar.gz",
            "size_bytes": 50, "sha256": "b" * 64, "installed_bytes": 100,
        },
    }


class _Executor:
    def __init__(self):
        self.calls = []

    def submit(self, fn, *args):
        self.calls.append((fn, args))
        return object()


def _find_route(router, path, method):
    for route in router.routes:
        if getattr(route, "path", None) == path and method in (getattr(route, "methods", None) or set()):
            return route
        nested = getattr(route, "original_router", None)
        if nested is not None:
            found = _find_route(nested, path, method)
            if found is not None:
                return found
    return None


class StrataApprovalGatedApiTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.executor = _Executor()
        self.current_preview = _preview()
        self.router = build_strata_install_router(
            self.db, self.lock, self.executor,
            preview_factory=lambda: self.current_preview,
        )
        self.preview_route = _find_route(
            self.router, "/api/v1/hardware/backend-installations/strata/preview", "POST"
        )
        self.approve_route = _find_route(
            self.router, "/api/v1/hardware/backend-installations/strata/{job_id}/approve", "POST"
        )
        self.status_route = _find_route(
            self.router, "/api/v1/hardware/backend-installations/strata/{job_id}", "GET"
        )
        self.cancel_route = _find_route(
            self.router, "/api/v1/hardware/backend-installations/strata/{job_id}/cancel", "POST"
        )

    def tearDown(self):
        self.db.close()

    def test_preview_is_persisted_and_never_authorizes_install(self):
        result = self.preview_route.endpoint()
        self.assertEqual(result["status"], "previewed")
        self.assertFalse(result["installation_authorized"])
        self.assertFalse(result["binary_execution_authorized"])
        self.assertFalse(result["runtime_activation_authorized"])
        self.assertEqual(result["manifest"]["feed"]["sequence"], 9)
        self.assertEqual(self.executor.calls, [])
        row = self.db.execute("SELECT status FROM strata_install_jobs WHERE id=?", (result["id"],)).fetchone()
        self.assertEqual(row["status"], "previewed")

    def test_approval_requires_explicit_true_and_exact_manifest_digest(self):
        result = self.preview_route.endpoint()
        with self.assertRaises(Exception):
            self.approve_route.endpoint(result["id"], StrataApprovalInput(
                approved=False, manifest_sha256=result["manifest_sha256"],
            ))
        with self.assertRaises(Exception):
            self.approve_route.endpoint(result["id"], StrataApprovalInput(
                approved=True, manifest_sha256="0" * 64,
            ))
        self.assertEqual(self.executor.calls, [])

    def test_approval_reauthenticates_and_rejects_changed_feed_or_package(self):
        result = self.preview_route.endpoint()
        self.current_preview = _preview(digest=hashlib.sha256(b"changed-feed").hexdigest())
        with self.assertRaises(HTTPException) as raised:
            self.approve_route.endpoint(result["id"], StrataApprovalInput(
                approved=True, manifest_sha256=result["manifest_sha256"],
            ))
        self.assertIn("changed", raised.exception.detail)
        self.assertEqual(self.executor.calls, [])
        row = self.db.execute("SELECT status FROM strata_install_jobs WHERE id=?", (result["id"],)).fetchone()
        self.assertEqual(row["status"], "previewed")

    def test_approval_queues_exact_manifest_and_persists_anti_rollback_sequence(self):
        result = self.preview_route.endpoint()
        approved = self.approve_route.endpoint(result["id"], StrataApprovalInput(
            approved=True, manifest_sha256=result["manifest_sha256"],
        ))
        self.assertEqual(approved["status"], "installing")
        self.assertEqual(len(self.executor.calls), 1)
        fn, args = self.executor.calls[0]
        self.assertEqual(fn.__name__, "_run_strata_install")
        self.assertEqual(args[3], result["manifest"])
        state = self.db.execute("SELECT highest_sequence,payload_sha256 FROM strata_feed_state").fetchone()
        self.assertEqual(state["highest_sequence"], 9)
        self.assertEqual(state["payload_sha256"], result["manifest"]["feed"]["payload_sha256"])

    def test_rejects_feed_sequence_rollback(self):
        self.db.execute(
            "INSERT INTO strata_feed_state(singleton_id,highest_sequence,payload_sha256,updated_at) VALUES(1,10,?,?)",
            ("f" * 64, "now"),
        )
        self.db.commit()
        with self.assertRaises(HTTPException) as raised:
            self.preview_route.endpoint()
        self.assertIn("older", raised.exception.detail)
        self.assertEqual(self.executor.calls, [])

    def test_rejects_reused_feed_sequence_with_different_signed_content(self):
        self.db.execute(
            "INSERT INTO strata_feed_state(singleton_id,highest_sequence,payload_sha256,updated_at) VALUES(1,9,?,?)",
            ("f" * 64, "now"),
        )
        self.db.commit()
        with self.assertRaises(HTTPException) as raised:
            self.preview_route.endpoint()
        self.assertIn("reused", raised.exception.detail)
        self.assertEqual(self.executor.calls, [])

    def test_restart_marks_inflight_install_interrupted_without_replaying(self):
        result = self.preview_route.endpoint()
        self.db.execute(
            "UPDATE strata_install_jobs SET status='installing',current_stage='downloading' WHERE id=?",
            (result["id"],),
        )
        self.db.commit()
        build_strata_install_router(self.db, self.lock, self.executor, preview_factory=lambda: self.current_preview)
        row = self.db.execute("SELECT status,current_stage FROM strata_install_jobs WHERE id=?", (result["id"],)).fetchone()
        self.assertEqual(tuple(row), ("interrupted", "interrupted"))
        self.assertEqual(self.executor.calls, [])

    def test_cancel_endpoint_only_sets_cancellation_request(self):
        result = self.preview_route.endpoint()
        self.db.execute("UPDATE strata_install_jobs SET status='installing' WHERE id=?", (result["id"],))
        self.db.commit()
        response = self.cancel_route.endpoint(result["id"])
        self.assertTrue(response["cancel_requested"])
        self.assertEqual(response["status"], "installing")
        self.assertEqual(self.executor.calls, [])


if __name__ == "__main__":
    unittest.main()
