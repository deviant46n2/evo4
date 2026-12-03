import sqlite3
import unittest
from datetime import datetime, timezone

from evo_experiments.scheduler import (
    start_job,
    initialize_scheduler,
    reserve_runtime_resources,
    release_runtime_resources,
    list_runtime_reservations,
    create_job,
    dispatch_jobs,
    reconcile_runtime_reservations,
)
from evo_experiments.runtime_lifecycle import initialize_runtime_lifecycle


class ManagedRuntimeReservationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        initialize_scheduler(self.db)
        self.sample = {
            "sampled_at": datetime.now(timezone.utc).isoformat(),
            "gpu_memory_total_mib": 16384,
            "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 12 * 1024**3,
            "ram_used_percent": 35,
            "cpu_logical_cores": 16,
            "cpu_utilization_percent": 20,
            "gpu_temperature_c": 50,
        }

    def tearDown(self):
        self.db.close()

    def test_runtime_reservation_is_durable_and_included_in_dispatch(self):
        result = reserve_runtime_resources(
            self.db, "runtime-a",
            {"estimated_vram_mib": 8000, "estimated_ram_mib": 2048},
            self.sample,
        )
        self.assertTrue(result["reserved"])
        reservation = list_runtime_reservations(self.db)
        self.assertEqual(len(reservation), 1)
        self.assertEqual(reservation[0]["runtime_id"], "runtime-a")

        job = create_job(self.db, {
            "name": "competing job",
            "estimated_vram_mib": 7000,
            "estimated_ram_mib": 1024,
        })
        dispatched = dispatch_jobs(self.db, self.sample)
        row = next(item for item in dispatched["jobs"] if item["id"] == job["id"])
        self.assertEqual(row["status"], "queued")
        self.assertEqual(row["last_decision"]["decision"], "defer")
        self.assertGreater(
            row["last_decision"].get("observed_vram_free_mib") or 0, 0)

    def test_running_finite_job_remains_in_capacity_accounting(self):
        first = create_job(self.db, {
            "name": "already running",
            "estimated_vram_mib": 3000,
            "estimated_ram_mib": 1024,
        })
        self.assertEqual(
            next(item for item in dispatch_jobs(self.db, self.sample)["jobs"]
                 if item["id"] == first["id"])["status"],
            "reserved",
        )
        self.assertEqual(start_job(self.db, first["id"])["status"], "running")
        competing = create_job(self.db, {
            "name": "competing workload",
            "estimated_vram_mib": 12000,
            "estimated_ram_mib": 1024,
        })
        result = dispatch_jobs(self.db, self.sample)
        row = next(item for item in result["jobs"] if item["id"] == competing["id"])
        self.assertEqual(row["status"], "queued")
        self.assertEqual(row["last_decision"]["decision"], "defer")

    def test_stale_telemetry_fails_closed_without_reservation(self):
        sample = dict(self.sample)
        sample["sampled_at"] = "2020-01-01T00:00:00+00:00"
        result = reserve_runtime_resources(
            self.db, "runtime-stale",
            {"estimated_vram_mib": 1000, "estimated_ram_mib": 512},
            sample,
        )
        self.assertFalse(result["reserved"])
        self.assertEqual(result["decision"]["decision"], "unknown")
        self.assertEqual(list_runtime_reservations(self.db), [])

    def test_release_requires_verified_process_group_termination(self):
        reserve_runtime_resources(
            self.db, "runtime-release",
            {"estimated_vram_mib": 1000, "estimated_ram_mib": 512},
            self.sample,
        )
        with self.assertRaises(PermissionError):
            release_runtime_resources(self.db, "runtime-release")
        self.assertEqual(len(list_runtime_reservations(self.db)), 1)
        self.assertTrue(release_runtime_resources(
            self.db, "runtime-release", verified_stopped=True))
        self.assertEqual(list_runtime_reservations(self.db), [])
        self.assertFalse(release_runtime_resources(
            self.db, "runtime-release", verified_stopped=True))


    def _insert_runtime_record(self, runtime_id, status, stopped_at=None):
        stamp = datetime.now(timezone.utc).isoformat()
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,created_at,updated_at,stopped_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (runtime_id, "reconciliation fixture", '["/usr/bin/example"]',
             "/tmp", status, stamp, stamp, stopped_at),
        )
        self.db.commit()

    def test_reconciliation_releases_orphan_reservation_idempotently(self):
        initialize_runtime_lifecycle(self.db)
        reserve_runtime_resources(
            self.db, "orphan-runtime",
            {"estimated_vram_mib": 1000, "estimated_ram_mib": 512},
            self.sample,
        )
        result = reconcile_runtime_reservations(self.db)
        self.assertEqual(result["released_orphans"], 1)
        self.assertEqual(result["released_terminal"], 0)
        self.assertEqual(result["retained"], 0)
        self.assertEqual(list_runtime_reservations(self.db), [])
        repeated = reconcile_runtime_reservations(self.db)
        self.assertEqual(repeated["released_orphans"], 0)
        self.assertEqual(repeated["released_terminal"], 0)

    def test_reconciliation_releases_only_terminal_rows_with_cleanup_evidence(self):
        reserve_runtime_resources(
            self.db, "verified-terminal",
            {"estimated_vram_mib": 1000, "estimated_ram_mib": 512},
            self.sample,
        )
        initialize_runtime_lifecycle(self.db)
        self._insert_runtime_record(
            "verified-terminal", "stopped",
            datetime.now(timezone.utc).isoformat(),
        )
        reserve_runtime_resources(
            self.db, "failed-without-proof",
            {"estimated_vram_mib": 1000, "estimated_ram_mib": 512},
            self.sample,
        )
        self._insert_runtime_record("failed-without-proof", "failed", None)
        result = reconcile_runtime_reservations(self.db)
        self.assertEqual(result["released_orphans"], 0)
        self.assertEqual(result["released_terminal"], 1)
        self.assertEqual(result["retained"], 1)
        active = list_runtime_reservations(self.db)
        self.assertEqual([row["runtime_id"] for row in active], ["failed-without-proof"])

    def test_reconciliation_retains_starting_and_recovery_required_reservations(self):
        initialize_runtime_lifecycle(self.db)
        for runtime_id, status in (
            ("starting-runtime", "starting"),
            ("uncertain-runtime", "recovery_required"),
        ):
            reserve_runtime_resources(
                self.db, runtime_id,
                {"estimated_vram_mib": 1000, "estimated_ram_mib": 512},
                self.sample,
            )
            self._insert_runtime_record(runtime_id, status)
        result = reconcile_runtime_reservations(self.db)
        self.assertEqual(result["released_orphans"], 0)
        self.assertEqual(result["released_terminal"], 0)
        self.assertEqual(result["retained"], 2)
        self.assertEqual(len(list_runtime_reservations(self.db)), 2)


if __name__ == "__main__":
    unittest.main()
