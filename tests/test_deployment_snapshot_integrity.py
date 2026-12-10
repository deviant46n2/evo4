"""Integrity and comparison coverage for deployment evidence snapshots.

ROADMAP Phase 6 requires immutable deployment snapshots and a comparison
surface. These tests prove: snapshot rows refuse UPDATE/DELETE at the
database level (including on a pre-existing database upgraded by
re-initialization), and the read-only comparison produces a deterministic,
bounded diff of configuration and measurements.
"""
import json
import sqlite3
import threading
import unittest

from fastapi import HTTPException

from evo_core.managed_runtime_api import (
    _compare_snapshot_rows, _measurement_aggregates,
    build_managed_runtime_router, initialize_deployment_profile_store,
)

COMPARE_PATH = "/api/v1/hardware/deployment-profiles/compare"
DETAIL_PATH = "/api/v1/hardware/deployment-profiles/{profile_id}"


def _snapshot_row(snapshot_id, config=None, measurements=None,
                  status="completed", profile_id="profile-1", fingerprint="a" * 64):
    return {
        "id": snapshot_id,
        "source_profile_id": profile_id,
        "source_profile_fingerprint": fingerprint,
        "runtime_id": "runtime-1",
        "model_api_id": "Qwen4-35B-A3B",
        "status": status,
        "config": config if config is not None else {
            "context_size": 8192, "kv_cache_k": "int8"},
        "measurements": measurements if measurements is not None else [{
            "status": "completed", "finish_reason": "stop",
            "elapsed_seconds": 1.5, "time_to_first_token_seconds": 0.2,
            "prompt_tokens": 100, "completion_tokens": 16,
            "tokens_per_second": 10.5,
        }],
        "created_at": "2026-12-09T00:00:00+00:00",
    }


def _insert_snapshot(db, snapshot_id, config=None, measurements=None,
                     status="completed", profile_id="profile-1",
                     fingerprint="a" * 64,
                     created_at="2026-12-09T00:00:00+00:00"):
    db.execute(
        """INSERT INTO deployment_profile_snapshots
           (id, source_profile_id, source_profile_fingerprint, runtime_id,
            model_api_id, status, config_json, measurements_json, created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (snapshot_id, profile_id, fingerprint, "runtime-1", "Qwen4-35B-A3B",
         status, json.dumps(config if config is not None else {"context_size": 8192}),
         json.dumps(measurements if measurements is not None else []),
         created_at),
    )
    db.commit()


def _new_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    return db


class DeploymentSnapshotImmutabilityTests(unittest.TestCase):
    def test_store_initializer_creates_immutable_snapshot_triggers(self):
        db = _new_db()
        self.addCleanup(db.close)
        lock = threading.RLock()
        initialize_deployment_profile_store(db, lock)
        triggers = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'")}
        self.assertIn("deployment_snapshot_no_update", triggers)
        self.assertIn("deployment_snapshot_no_delete", triggers)
        _insert_snapshot(db, "snap-1")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE deployment_profile_snapshots SET status='tampered' "
                       "WHERE id='snap-1'")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("DELETE FROM deployment_profile_snapshots WHERE id='snap-1'")
        # The refused statements must not have modified durable state.
        row = db.execute("SELECT status FROM deployment_profile_snapshots "
                         "WHERE id='snap-1'").fetchone()
        self.assertEqual(row["status"], "completed")

    def test_existing_database_is_upgraded_with_immutability_triggers(self):
        # Simulate a pre-triggers database: table exists, triggers do not.
        db = _new_db()
        self.addCleanup(db.close)
        db.execute(
            """CREATE TABLE deployment_profile_snapshots (
                id TEXT PRIMARY KEY,
                source_profile_id TEXT NOT NULL,
                source_profile_fingerprint TEXT NOT NULL,
                runtime_id TEXT NOT NULL,
                model_api_id TEXT NOT NULL,
                status TEXT NOT NULL,
                config_json TEXT NOT NULL,
                measurements_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        db.commit()
        _insert_snapshot(db, "legacy-snap")
        lock = threading.RLock()
        initialize_deployment_profile_store(db, lock)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE deployment_profile_snapshots SET status='tampered' "
                       "WHERE id='legacy-snap'")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("DELETE FROM deployment_profile_snapshots "
                       "WHERE id='legacy-snap'")

    def test_initializer_is_idempotent(self):
        db = _new_db()
        self.addCleanup(db.close)
        lock = threading.RLock()
        initialize_deployment_profile_store(db, lock)
        initialize_deployment_profile_store(db, lock)
        triggers = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' "
            "AND name LIKE 'deployment_snapshot%'")]
        self.assertEqual(sorted(triggers),
                         ["deployment_snapshot_no_delete",
                          "deployment_snapshot_no_update"])


class SnapshotComparisonTests(unittest.TestCase):
    def test_compare_reports_identical_for_matching_config_and_aggregates(self):
        left = _snapshot_row("snap-left")
        right = _snapshot_row("snap-right")
        result = _compare_snapshot_rows(left, right)
        self.assertTrue(result["identical"])
        self.assertEqual(result["config_changes"], [])
        self.assertEqual(result["aggregate_changes"], [])
        self.assertEqual(result["left"]["id"], "snap-left")
        self.assertEqual(result["right"]["id"], "snap-right")

    def test_compare_lists_config_changes_in_sorted_field_order(self):
        left = _snapshot_row("snap-left", config={
            "context_size": 8192, "kv_cache_k": "int8", "gpu_layers": -1})
        right = _snapshot_row("snap-right", config={
            "context_size": 16384, "kv_cache_k": "f16", "batch_size": 512})
        result = _compare_snapshot_rows(left, right)
        self.assertFalse(result["identical"])
        fields = [change["field"] for change in result["config_changes"]]
        self.assertEqual(fields, sorted(fields))
        self.assertEqual(fields, ["batch_size", "context_size", "gpu_layers",
                                  "kv_cache_k"])
        by_field = {change["field"]: change for change in result["config_changes"]}
        self.assertEqual(by_field["context_size"]["left"], 8192)
        self.assertEqual(by_field["context_size"]["right"], 16384)
        self.assertIsNone(by_field["batch_size"]["left"])
        self.assertEqual(by_field["batch_size"]["right"], 512)

    def test_aggregates_cover_completed_runs_only(self):
        measurements = [
            {"status": "completed", "tokens_per_second": 10.0,
             "time_to_first_token_seconds": 0.2, "elapsed_seconds": 1.0},
            {"status": "completed", "tokens_per_second": 20.0,
             "time_to_first_token_seconds": 0.4, "elapsed_seconds": 3.0},
            {"status": "failed", "tokens_per_second": 99.0},
        ]
        aggregates = _measurement_aggregates(measurements)
        self.assertEqual(aggregates["completed_runs"], 2)
        self.assertEqual(aggregates["tokens_per_second"]["min"], 10.0)
        self.assertEqual(aggregates["tokens_per_second"]["max"], 20.0)
        self.assertAlmostEqual(aggregates["tokens_per_second"]["avg"], 15.0)
        self.assertEqual(aggregates["elapsed_seconds"]["max"], 3.0)
        self.assertAlmostEqual(
            aggregates["time_to_first_token_seconds"]["avg"], 0.3)

    def test_aggregates_are_none_without_completed_runs(self):
        self.assertIsNone(_measurement_aggregates([]))
        self.assertIsNone(_measurement_aggregates(
            [{"status": "failed", "tokens_per_second": 5.0}]))

    def test_compare_flags_aggregate_differences_deterministically(self):
        left = _snapshot_row("snap-left", measurements=[
            {"status": "completed", "tokens_per_second": 10.0},
            {"status": "completed", "tokens_per_second": 12.0},
        ])
        right = _snapshot_row("snap-right", measurements=[
            {"status": "completed", "tokens_per_second": 30.0},
        ])
        result = _compare_snapshot_rows(left, right)
        self.assertFalse(result["identical"])
        fields = [change["field"] for change in result["aggregate_changes"]]
        self.assertEqual(fields, sorted(fields))
        self.assertIn("tokens_per_second", fields)
        by_field = {change["field"]: change for change in result["aggregate_changes"]}
        self.assertEqual(by_field["tokens_per_second"]["left"]["max"], 12.0)
        self.assertEqual(by_field["tokens_per_second"]["right"]["min"], 30.0)
        # Run-count differences are part of the deterministic diff too.
        self.assertIn("completed_runs", fields)


class DeploymentSnapshotRouteTests(unittest.TestCase):
    """Route-surface checks without an HTTP client dependency.

    httpx/TestClient is not part of this project's dependency set, so these
    exercises call the registered route handlers directly on a router built
    over a real in-memory database. Route registration order is asserted
    because FastAPI matches routes in order: if the literal ``compare`` path
    were registered after ``{profile_id}``, it would be shadowed and answered
    as a missing snapshot id.
    """

    def setUp(self):
        self.db = _new_db()
        self.addCleanup(self.db.close)
        self.lock = threading.RLock()
        self.router = build_managed_runtime_router(self.db, self.lock)

    def _endpoint(self, path):
        for route in self.router.routes:
            if getattr(route, "path", None) == path:
                return route.endpoint
        self.fail("route not registered: %s" % path)

    def test_compare_route_is_registered_before_snapshot_detail_route(self):
        paths = [route.path for route in self.router.routes
                 if getattr(route, "path", "").startswith(
                     "/api/v1/hardware/deployment-profiles")]
        self.assertIn(COMPARE_PATH, paths)
        self.assertIn(DETAIL_PATH, paths)
        self.assertLess(paths.index(COMPARE_PATH), paths.index(DETAIL_PATH))

    def test_compare_endpoint_returns_deterministic_diff(self):
        _insert_snapshot(self.db, "snap-a", config={"context_size": 8192},
                         measurements=[{"status": "completed",
                                         "tokens_per_second": 10.0}])
        _insert_snapshot(self.db, "snap-b", config={"context_size": 16384},
                         measurements=[{"status": "completed",
                                         "tokens_per_second": 20.0}])
        body = self._endpoint(COMPARE_PATH)(left_id="snap-a", right_id="snap-b")
        self.assertFalse(body["identical"])
        self.assertEqual([c["field"] for c in body["config_changes"]],
                         ["context_size"])
        self.assertEqual(body["config_changes"][0]["left"], 8192)
        self.assertEqual(body["config_changes"][0]["right"], 16384)
        self.assertEqual(
            body["measurement_aggregates"]["left"]["tokens_per_second"]["max"],
            10.0)
        self.assertEqual(
            body["measurement_aggregates"]["right"]["tokens_per_second"]["min"],
            20.0)

    def test_compare_endpoint_reports_identical_for_same_snapshot(self):
        _insert_snapshot(self.db, "snap-a")
        body = self._endpoint(COMPARE_PATH)(left_id="snap-a", right_id="snap-a")
        self.assertTrue(body["identical"])
        self.assertEqual(body["config_changes"], [])
        self.assertEqual(body["aggregate_changes"], [])

    def test_compare_endpoint_refuses_missing_snapshot_with_404(self):
        _insert_snapshot(self.db, "snap-a")
        for absent_side in ("left_id", "right_id"):
            kwargs = {"left_id": "snap-a", "right_id": "snap-a"}
            kwargs[absent_side] = "absent"
            with self.assertRaises(HTTPException) as caught:
                self._endpoint(COMPARE_PATH)(**kwargs)
            self.assertEqual(caught.exception.status_code, 404)

    def test_detail_endpoint_parses_stored_json_and_refuses_unknown_ids(self):
        _insert_snapshot(self.db, "snap-a", config={"context_size": 4096},
                         measurements=[{"status": "completed",
                                         "tokens_per_second": 7.0}])
        body = self._endpoint(DETAIL_PATH)(profile_id="snap-a")
        self.assertEqual(body["config"], {"context_size": 4096})
        self.assertEqual(body["measurements"][0]["tokens_per_second"], 7.0)
        self.assertNotIn("config_json", body)
        with self.assertRaises(HTTPException) as caught:
            self._endpoint(DETAIL_PATH)(profile_id="absent")
        self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()