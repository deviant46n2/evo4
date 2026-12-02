import json
import sqlite3
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from evo_experiments.scheduler import (
    LEASE_SECONDS, TELEMETRY_MAX_AGE_SECONDS, cancel_job, create_job, dispatch_jobs, finish_job, list_decision_history,
    initialize_scheduler, list_jobs, start_job, SCHEMA, reserve_runtime_resources,
    reconcile_runtime_reservations,
)
from evo_experiments.intelligence import initialize_profiles, save_profile, kv_cache_estimate_mib
from evo_experiments.runtime_lifecycle import initialize_runtime_lifecycle


class WorkloadSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        initialize_profiles(self.db)
        initialize_scheduler(self.db)
        self.now = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)
        self.sample = {
            "gpu_memory_total_mib": 16384,
            "gpu_memory_used_mib": 12000,
            "ram_available_bytes": 12 * 1024**3,
            "ram_used_percent": 55,
            "gpu_temperature_c": 60,
            "sampled_at": self.now.isoformat().replace("+00:00", "Z"),
        }

    def tearDown(self):
        self.db.close()

    def job(self, name="background", **overrides):
        values = {"name": name, "kind": "benchmark", "priority": 10,
                  "estimated_vram_mib": 1500, "estimated_ram_mib": 512}
        values.update(overrides)
        return create_job(self.db, values, now=self.now)

    def test_dispatch_fails_closed_when_sample_timestamp_is_missing(self):
        job = self.job("missing-sample-time")
        sample = dict(self.sample)
        sample.pop("sampled_at")
        result = dispatch_jobs(self.db, sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["last_decision"]["decision"], "unknown")
        self.assertFalse(saved["last_decision"]["telemetry_fresh"])

    def test_dispatch_fails_closed_when_telemetry_is_stale(self):
        job = self.job("stale-sample")
        stale = self.now - timedelta(seconds=TELEMETRY_MAX_AGE_SECONDS + 1)
        result = dispatch_jobs(
            self.db, dict(self.sample, sampled_at=stale.isoformat().replace("+00:00", "Z")),
            now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["last_decision"]["decision"], "unknown")
        self.assertIn("stale", saved["last_decision"]["reasons"][0].lower())

    def test_dispatch_rejects_timezone_free_and_far_future_timestamps(self):
        for stamp in ("2026-11-21T12:00:00", "2026-11-21T12:00:06Z"):
            with self.subTest(stamp=stamp):
                job = self.job("invalid-time-" + str(len(stamp)) + "-" + stamp[-1])
                result = dispatch_jobs(self.db, dict(self.sample, sampled_at=stamp), now=self.now)
                saved = next(item for item in result["jobs"] if item["id"] == job["id"])
                self.assertEqual(saved["status"], "queued")
                self.assertEqual(saved["last_decision"]["decision"], "unknown")

    def test_dispatch_records_freshness_age_in_audit_history(self):
        job = self.job("freshness-audit")
        sample = dict(self.sample, sampled_at=(self.now - timedelta(seconds=3)).isoformat().replace("+00:00", "Z"))
        dispatch_jobs(self.db, sample, now=self.now)
        history = list_decision_history(self.db, job_id=job["id"])
        self.assertTrue(history[0]["capacity_snapshot"]["sampled_at"])
        self.assertTrue(history[0]["capacity_snapshot"]["telemetry_fresh"])
        self.assertEqual(history[0]["capacity_snapshot"]["telemetry_age_seconds"], 3.0)
        saved = next(item for item in list_jobs(self.db, now=self.now)["jobs"] if item["id"] == job["id"])
        self.assertTrue(saved["last_decision"]["telemetry_fresh"])
        self.assertEqual(saved["last_decision"]["telemetry_age_seconds"], 3.0)

    def test_non_finite_job_estimates_are_rejected(self):
        for bad in (float("nan"),float("inf"),float("-inf")):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    create_job(self.db,{"name":"bad VRAM","estimated_vram_mib":bad})
                with self.assertRaises(ValueError):
                    create_job(self.db,{"name":"bad RAM","estimated_ram_mib":bad})

    def test_dispatch_persists_append_only_decision_with_capacity_and_demand(self):
        job = self.job("decision-history")
        sample = dict(self.sample, sampled_at="2026-11-21T12:00:00Z",
                      gpu_utilization_percent=45, cpu_utilization_percent=22)
        dispatch_jobs(self.db, sample, now=self.now)
        history = list_decision_history(self.db, job_id=job["id"])
        self.assertEqual(len(history), 1)
        decision = history[0]
        self.assertEqual(decision["decision"], "allow")
        self.assertEqual(decision["resource_estimates"]["estimated_vram_mib"], 1500)
        self.assertEqual(decision["resource_estimates"]["estimated_ram_mib"], 512)
        self.assertEqual(decision["capacity_snapshot"]["gpu_memory_used_mib"], 12000)
        self.assertEqual(decision["capacity_snapshot"]["sampled_at"], "2026-11-21T12:00:00Z")

    def test_decision_history_keeps_unknown_values_unknown_and_rejects_nonfinite_json(self):
        job = self.job("unknown-capacity", estimated_vram_mib=None, estimated_ram_mib=None)
        sample = {"gpu_memory_total_mib": float("nan"),
                  "gpu_memory_used_mib": float("inf"),
                  "ram_available_bytes": None}
        dispatch_jobs(self.db, sample, now=self.now)
        history = list_decision_history(self.db, job_id=job["id"])
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["decision"], "unknown")
        snapshot = history[0]["capacity_snapshot"]
        # Scheduler-owned reservations are known even when host telemetry is absent.
        self.assertEqual(snapshot["scheduler_reserved_vram_mib"], 0)
        self.assertEqual(snapshot["scheduler_reserved_ram_mib"], 0)
        self.assertNotIn("gpu_memory_total_mib", snapshot)
        self.assertNotIn("gpu_memory_used_mib", snapshot)
        self.assertNotIn("ram_available_bytes", snapshot)
        self.assertIsNone(history[0]["resource_estimates"]["estimated_vram_mib"])

    def test_expired_reservation_is_recorded_in_decision_history(self):
        job = self.job("expire-history")
        dispatch_jobs(self.db, self.sample, now=self.now)
        later = self.now + timedelta(seconds=LEASE_SECONDS + 1)
        list_jobs(self.db, now=later)
        history = list_decision_history(self.db, job_id=job["id"])
        self.assertEqual([item["decision"] for item in history], ["expired", "allow"])

    def test_decision_history_schema_initializes_idempotently(self):
        self.db.execute("DROP TABLE scheduler_decision_history")
        self.db.commit()
        initialize_scheduler(self.db)
        initialize_scheduler(self.db)
        tables = {row[0] for row in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("scheduler_decision_history", tables)

    def test_jobs_persist_and_are_ordered_by_priority(self):
        low = self.job("low", priority=5)
        high = self.job("high", priority=80)
        result = list_jobs(self.db)
        self.assertEqual(result["jobs"][0]["id"], high["id"])
        self.assertEqual(result["counts"]["queued"], 2)
        self.assertFalse(result["process_control"])

    def profile(self, **overrides):
        values = {"name": "scheduler-profile", "context_size": 32768, "layers": 32,
                  "kv_heads": 8, "head_dim": 128, "key_bytes": 2, "value_bytes": 2,
                  "resident_vram_mib": 4000, "estimated_ram_mib": 2048}
        values.update(overrides)
        return save_profile(self.db, values)

    def test_profile_link_supplies_vram_plus_kv_and_host_ram_estimates(self):
        profile = self.profile()
        job = self.job("profile-linked", estimated_vram_mib=None, estimated_ram_mib=None,
                       runtime_profile_id=profile["id"])
        result = dispatch_jobs(self.db, {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 12 * 1024**3, "ram_used_percent": 40,
            "gpu_temperature_c": 55,
            "sampled_at": self.now.isoformat().replace("+00:00", "Z"),
        }, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        expected_kv = kv_cache_estimate_mib(32768,32,8,128,2,2)
        self.assertEqual(saved["status"], "reserved")
        self.assertEqual(saved["estimated_vram_mib"], 4000 + expected_kv)
        self.assertEqual(saved["estimated_ram_mib"], 2048)
        self.assertEqual(saved["last_decision"]["runtime_profile"]["runtime_profile_id"], profile["id"])
        self.assertEqual(saved["last_decision"]["runtime_profile"]["kv_cache_mib_estimate"], expected_kv)
        history = list_decision_history(self.db, job_id=job["id"])
        self.assertEqual(history[0]["profile_evidence"]["runtime_profile_id"], profile["id"])
        self.assertEqual(history[0]["resource_estimates"]["estimated_vram_mib"], 4000 + expected_kv)

    def test_profile_cpu_estimate_is_inherited_when_job_has_no_override(self):
        profile = self.profile(estimated_cpu_cores=3.5)
        job = self.job("profile-cpu-inherited", estimated_vram_mib=None,
                       estimated_ram_mib=None, estimated_cpu_cores=None,
                       runtime_profile_id=profile["id"])
        result = dispatch_jobs(self.db, {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 12 * 1024**3, "ram_used_percent": 40,
            "cpu_logical_cores": 16, "cpu_utilization_percent": 10,
            "gpu_temperature_c": 55,
            "sampled_at": self.now.isoformat().replace("+00:00", "Z"),
        }, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")
        self.assertEqual(saved["estimated_cpu_cores"], 3.5)
        history = list_decision_history(self.db, job_id=job["id"])
        self.assertEqual(history[0]["resource_estimates"]["estimated_cpu_cores"], 3.5)

    def test_job_cpu_estimate_overrides_saved_profile_cpu_estimate(self):
        profile = self.profile(estimated_cpu_cores=3.5)
        job = self.job("profile-cpu-override", estimated_vram_mib=None,
                       estimated_ram_mib=None, estimated_cpu_cores=1.25,
                       runtime_profile_id=profile["id"])
        result = dispatch_jobs(self.db, {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 12 * 1024**3, "ram_used_percent": 40,
            "cpu_logical_cores": 16, "cpu_utilization_percent": 10,
            "gpu_temperature_c": 55,
            "sampled_at": self.now.isoformat().replace("+00:00", "Z"),
        }, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["estimated_cpu_cores"], 1.25)
        self.assertEqual(saved["last_decision"]["runtime_profile"]["estimated_cpu_cores"], 3.5)

    def test_incomplete_profile_never_becomes_zero_cost_admission(self):
        profile = self.profile(resident_vram_mib=None, layers=None)
        job = self.job("incomplete-profile", estimated_vram_mib=None,
                       estimated_ram_mib=None, runtime_profile_id=profile["id"])
        result = dispatch_jobs(self.db, self.sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["last_decision"]["decision"], "unknown")
        self.assertIsNone(saved["estimated_vram_mib"])
        self.assertEqual(saved["estimated_ram_mib"], 2048)

    def test_profile_backed_reservations_are_counted_against_later_jobs(self):
        profile = self.profile()
        first = self.job("first-profile-job", priority=20, estimated_vram_mib=None,
                         estimated_ram_mib=None, runtime_profile_id=profile["id"])
        second = self.job("second-profile-job", priority=10, estimated_vram_mib=None,
                          estimated_ram_mib=None, runtime_profile_id=profile["id"])
        result = dispatch_jobs(self.db, {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 16 * 1024**3, "ram_used_percent": 40,
            "sampled_at": self.now.isoformat().replace("+00:00", "Z"),
        }, now=self.now)
        by_id = {item["id"]: item for item in result["jobs"]}
        self.assertEqual(by_id[first["id"]]["status"], "reserved")
        self.assertEqual(by_id[second["id"]]["status"], "queued")
        self.assertIn(by_id[second["id"]]["last_decision"]["decision"], {"defer", "unknown"})

    def test_job_estimates_override_saved_profile_estimates(self):
        profile = self.profile()
        job = self.job("explicit-estimate", estimated_vram_mib=2500,
                       estimated_ram_mib=700, runtime_profile_id=profile["id"])
        result = dispatch_jobs(self.db, {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 12 * 1024**3, "ram_used_percent": 40,
            "sampled_at": self.now.isoformat().replace("+00:00", "Z"),
        }, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")
        self.assertEqual(saved["estimated_vram_mib"], 2500)
        self.assertEqual(saved["estimated_ram_mib"], 700)

    def test_profile_id_must_reference_an_existing_profile(self):
        with self.assertRaisesRegex(ValueError, "Runtime profile not found"):
            self.job("bad-profile", runtime_profile_id="missing")

    def test_existing_scheduler_schema_migrates_profile_reference_column(self):
        legacy_schema = SCHEMA.replace(" runtime_profile_id TEXT,\n", "")
        legacy = sqlite3.connect(":memory:")
        legacy.row_factory = sqlite3.Row
        legacy.executescript(legacy_schema)
        legacy.execute(
            "INSERT INTO workload_jobs (id,name,created_at,updated_at) VALUES ('legacy-job','Legacy job','2026-11-21T12:00:00+00:00','2026-11-21T12:00:00+00:00')")
        legacy.commit()
        initialize_scheduler(legacy)
        columns = {row[1] for row in legacy.execute("PRAGMA table_info(workload_jobs)")}
        self.assertIn("runtime_profile_id", columns)
        migrated = next(item for item in list_jobs(legacy)["jobs"] if item["id"] == "legacy-job")
        self.assertEqual(migrated["name"], "Legacy job")
        self.assertIsNone(migrated["runtime_profile_id"])
        legacy.close()

    def test_dispatch_reserves_only_with_headroom(self):
        job = self.job()
        result = dispatch_jobs(self.db, self.sample, now=self.now)
        self.assertEqual(result["decisions"][0]["decision"], "reserved")
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")
        self.assertIsNotNone(saved["lease_expires_at"])

    def test_unknown_estimates_remain_queued(self):
        job = self.job("unknown", estimated_vram_mib=None)
        result = dispatch_jobs(self.db, self.sample, now=self.now)
        self.assertEqual(result["decisions"][0]["decision"], "unknown")
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")

    def test_reserved_jobs_consume_projected_capacity(self):
        self.job("first", priority=20, estimated_vram_mib=1800, estimated_ram_mib=512)
        second = self.job("second", priority=10, estimated_vram_mib=1800, estimated_ram_mib=512)
        result = dispatch_jobs(self.db, self.sample, limit=5, now=self.now)
        by_id = {item["id"]: item for item in result["jobs"]}
        self.assertEqual(by_id[second["id"]]["status"], "queued")
        self.assertIn(by_id[second["id"]]["last_decision"]["decision"], {"defer", "unknown"})

    def test_cpu_only_jobs_reserve_ram_without_gpu_demand(self):
        job = self.job("cpu", kind="cpu", gpu_heavy=False, estimated_vram_mib=None)
        result = dispatch_jobs(self.db, {"ram_available_bytes": 12*1024**3, "ram_used_percent":50, "sampled_at": self.now.isoformat().replace("+00:00", "Z")}, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")

    def test_missing_telemetry_never_reserves_background_work(self):
        job = self.job()
        result = dispatch_jobs(self.db, {}, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(result["decisions"][0]["decision"], "unknown")

    def test_reservation_expires_back_to_queue(self):
        job = self.job()
        dispatch_jobs(self.db, self.sample, now=self.now)
        later = self.now + timedelta(seconds=LEASE_SECONDS + 1)
        result = dispatch_jobs(self.db, dict(self.sample, sampled_at=later.isoformat().replace("+00:00", "Z")), now=later)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(result["expired_reservations"], 1)
        self.assertEqual(saved["status"], "reserved")
        self.assertEqual(result["decisions"][0]["decision"], "reserved")

    def test_queue_refresh_reaps_expired_reservations(self):
        job=self.job()
        dispatch_jobs(self.db,self.sample,now=self.now)
        later=self.now+timedelta(seconds=LEASE_SECONDS+1)
        with patch("evo_experiments.scheduler._now",return_value=later):
            saved=next(item for item in list_jobs(self.db)["jobs"] if item["id"]==job["id"])
        self.assertEqual(saved["status"],"queued")
        self.assertIsNone(saved["lease_expires_at"])

    def test_start_finish_lifecycle_releases_reservation(self):
        job = self.job()
        dispatch_jobs(self.db, self.sample, now=self.now)
        running = start_job(self.db, job["id"], now=self.now)
        self.assertEqual(running["status"], "running")
        finished = finish_job(self.db, job["id"], "completed", "External workload exited normally", now=self.now)
        self.assertEqual(finished["status"], "completed")
        self.assertEqual(list_jobs(self.db)["counts"]["completed"], 1)

    def test_cancel_only_queued_or_reserved_and_never_stops_running_process(self):
        queued = self.job("queued")
        self.assertEqual(cancel_job(self.db, queued["id"], now=self.now)["status"], "cancelled")
        running = self.job("running")
        dispatch_jobs(self.db, self.sample, now=self.now)
        start_job(self.db, running["id"], now=self.now)
        with self.assertRaisesRegex(ValueError, "never stopped"):
            cancel_job(self.db, running["id"], now=self.now)

    def test_expired_reservation_cannot_be_started(self):
        job = self.job()
        dispatch_jobs(self.db, self.sample, now=self.now)
        with self.assertRaisesRegex(ValueError, "not currently reserved"):
            start_job(self.db, job["id"], now=self.now + timedelta(seconds=LEASE_SECONDS + 1))

    def test_invalid_job_fields_rejected(self):
        with self.assertRaises(ValueError):
            create_job(self.db, {"name":"", "priority":10})
        with self.assertRaises(ValueError):
            create_job(self.db, {"name":"bad", "priority":101})
        with self.assertRaises(ValueError):
            create_job(self.db, {"name":"bad", "gpu_heavy":"yes"})


    def test_database_reopen_preserves_queue_and_running_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"scheduler.sqlite3"
            db=sqlite3.connect(path);db.row_factory=sqlite3.Row;initialize_scheduler(db)
            job=create_job(db,{"name":"persistent","kind":"cpu","estimated_ram_mib":256},now=self.now)
            dispatch_jobs(db,{"ram_available_bytes":8*1024**3,"ram_used_percent":40,"sampled_at":self.now.isoformat().replace("+00:00","Z")},now=self.now)
            start_job(db,job["id"],now=self.now)
            db.close()
            reopened=sqlite3.connect(path);reopened.row_factory=sqlite3.Row
            initialize_scheduler(reopened)
            saved=list_jobs(reopened)["jobs"][0]
            self.assertEqual(saved["id"],job["id"])
            self.assertEqual(saved["status"],"running")
            reopened.close()

    def test_rejected_lifecycle_transition_does_not_leave_open_transaction(self):
        queued=self.job("queued")
        with self.assertRaises(ValueError):
            finish_job(self.db,queued["id"],"completed",now=self.now)
        self.assertFalse(self.db.in_transaction)
        with self.assertRaises(ValueError):
            cancel_job(self.db,"missing-job",now=self.now)
        self.assertFalse(self.db.in_transaction)
        self.job("after rejected transitions")
        self.assertFalse(self.db.in_transaction)

    def test_cpu_demand_uses_live_headroom_and_one_core_reserve(self):
        job = self.job("cpu-budget", estimated_cpu_cores=2.0)
        sample = dict(self.sample, cpu_logical_cores=16, cpu_utilization_percent=25)
        result = dispatch_jobs(self.db, sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")
        history = list_decision_history(self.db, job_id=job["id"])[0]
        self.assertEqual(history["resource_estimates"]["estimated_cpu_cores"], 2.0)
        self.assertEqual(history["capacity_snapshot"]["cpu_logical_cores"], 16)
        self.assertEqual(history["capacity_snapshot"]["scheduler_reserved_cpu_cores"], 0)

    def test_cpu_demand_defers_when_it_would_consume_desktop_reserve(self):
        job = self.job("cpu-over-budget", estimated_cpu_cores=12.0)
        sample = dict(self.sample, cpu_logical_cores=16, cpu_utilization_percent=25)
        result = dispatch_jobs(self.db, sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["last_decision"]["decision"], "defer")

    def test_cpu_demand_fails_closed_when_cpu_telemetry_is_missing(self):
        job = self.job("cpu-unknown", estimated_cpu_cores=1.0)
        result = dispatch_jobs(self.db, self.sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["last_decision"]["decision"], "unknown")

    def test_cpu_reservations_reduce_headroom_for_later_jobs(self):
        first = self.job("first-cpu", priority=20, estimated_cpu_cores=4.0)
        second = self.job("second-cpu", priority=10, estimated_cpu_cores=8.0)
        sample = dict(self.sample, cpu_logical_cores=16, cpu_utilization_percent=25)
        result = dispatch_jobs(self.db, sample, limit=5, now=self.now)
        by_id = {item["id"]: item for item in result["jobs"]}
        self.assertEqual(by_id[first["id"]]["status"], "reserved")
        self.assertEqual(by_id[second["id"]]["status"], "queued")
        history = list_decision_history(self.db, job_id=second["id"])[0]
        self.assertEqual(history["capacity_snapshot"]["scheduler_reserved_cpu_cores"], 4.0)

    def test_cpu_estimates_reject_nonfinite_and_out_of_range_values(self):
        for bad in (float("nan"), float("inf"), -1, 257):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    create_job(self.db, {"name": "bad CPU", "estimated_cpu_cores": bad})

    def test_existing_scheduler_schema_migrates_cpu_estimate_column(self):
        legacy_schema = SCHEMA.replace(" estimated_cpu_cores REAL,\n", "").replace(" runtime_profile_id TEXT,\n", "")
        legacy = sqlite3.connect(":memory:")
        legacy.row_factory = sqlite3.Row
        legacy.executescript(legacy_schema)
        legacy.execute("INSERT INTO workload_jobs (id,name,created_at,updated_at) VALUES ('legacy-cpu','Legacy CPU','2026-11-21T12:00:00+00:00','2026-11-21T12:00:00+00:00')")
        legacy.commit()
        initialize_scheduler(legacy)
        columns = {row[1] for row in legacy.execute("PRAGMA table_info(workload_jobs)")}
        self.assertIn("estimated_cpu_cores", columns)
        self.assertIsNone(next(item for item in list_jobs(legacy)["jobs"] if item["id"] == "legacy-cpu")["estimated_cpu_cores"])
        legacy.close()

    def test_running_jobs_cannot_be_marked_cancelled(self):
        job = self.job()
        dispatch_jobs(self.db, self.sample, now=self.now)
        start_job(self.db, job["id"], now=self.now)
        with self.assertRaisesRegex(ValueError, "completed or failed"):
            finish_job(self.db, job["id"], "cancelled")


    def _active_runtime_reservation(self, runtime_id="runtime-1", estimate=14000, process_group_id=4242):
        initialize_runtime_lifecycle(self.db)
        stamp = self.now.isoformat()
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                guardian_pid,guardian_start_ticks,guardian_exe_device,guardian_exe_inode,
                created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (runtime_id, "managed", "[]", str(Path.cwd().resolve()), "running",
             process_group_id, process_group_id, 1, 1, 1, stamp, stamp),
        )
        self.db.execute(
            """INSERT INTO managed_runtime_reservations
               (runtime_id,estimated_vram_mib,estimated_ram_mib,estimated_cpu_cores,
                decision_json,status,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (runtime_id, estimate, 1024, 1.0, "{}", "active", stamp),
        )
        self.db.commit()

    def test_runtime_reservation_reconciliation_releases_only_proven_orphans_and_terminals(self):
        initialize_runtime_lifecycle(self.db)
        stamp = self.now.isoformat()
        reservations = (
            ("orphan-before-runtime-row",),
            ("active-runtime",),
            ("verified-stopped-runtime",),
            ("terminal-without-stop-evidence",),
        )
        for (runtime_id,) in reservations:
            self.db.execute(
                """INSERT INTO managed_runtime_reservations
                   (runtime_id,estimated_vram_mib,estimated_ram_mib,estimated_cpu_cores,
                    decision_json,status,created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (runtime_id, 1000, 512, 1.0, "{}", "active", stamp),
            )
        runtime_rows = (
            ("active-runtime", "running", None),
            ("verified-stopped-runtime", "stopped", stamp),
            ("terminal-without-stop-evidence", "stopped", None),
        )
        for runtime_id, status, stopped_at in runtime_rows:
            self.db.execute(
                """INSERT INTO managed_runtimes
                   (id,name,argv_json,working_directory,status,created_at,updated_at,stopped_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (runtime_id, "managed", "[]", str(Path.cwd().resolve()),
                 status, stamp, stamp, stopped_at),
            )
        self.db.commit()

        result = reconcile_runtime_reservations(self.db, now=self.now)

        self.assertEqual(result, {
            "status": "complete", "released_orphans": 1,
            "released_terminal": 1, "retained": 2,
        })
        states = {
            row["runtime_id"]: row
            for row in self.db.execute(
                "SELECT * FROM managed_runtime_reservations"
            ).fetchall()
        }
        self.assertEqual(states["orphan-before-runtime-row"]["status"], "released")
        self.assertEqual(
            json.loads(states["orphan-before-runtime-row"]["reconciliation_json"])["basis"],
            "runtime_record_absent_before_spawn",
        )
        self.assertEqual(states["verified-stopped-runtime"]["status"], "released")
        self.assertEqual(
            json.loads(states["verified-stopped-runtime"]["reconciliation_json"])["basis"],
            "terminal_runtime_record_after_verified_group_cleanup",
        )
        self.assertEqual(states["active-runtime"]["status"], "active")
        self.assertEqual(states["terminal-without-stop-evidence"]["status"], "active")

    def test_runtime_admission_subtracts_attributed_managed_gpu_memory(self):
        self._active_runtime_reservation(estimate=14000)
        sample = dict(
            self.sample, gpu_memory_total_mib=24576, gpu_memory_used_mib=15500,
            gpu_processes_available=True,
            gpu_processes=[{"pid": 4242, "memory_used_mib": 15500}],
        )
        with patch(
            "evo_experiments.scheduler.attribute_gpu_processes_to_group",
            return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 15500},
        ), patch(
            "evo_experiments.scheduler._verify_guardian", return_value=True,
        ):

            result = reserve_runtime_resources(
                self.db, "new-runtime", {
                    "estimated_vram_mib": 1000,
                    "estimated_ram_mib": 256,
                    "estimated_cpu_cores": None,
                }, sample, now=self.now,
            )
        self.assertTrue(result["reserved"], result["decision"]["reasons"])

    def test_dispatch_subtracts_attributed_managed_gpu_memory_from_reservation(self):
        self._active_runtime_reservation(estimate=14000)
        job = self.job("coexist-with-managed-runtime", estimated_vram_mib=1000)
        sample = dict(
            self.sample, gpu_memory_total_mib=24576, gpu_memory_used_mib=15500,
            gpu_processes_available=True,
            gpu_processes=[{"pid": 4242, "memory_used_mib": 15500}],
        )
        with patch(
            "evo_experiments.scheduler.attribute_gpu_processes_to_group",
            return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 15500},
        ), patch(
            "evo_experiments.scheduler._verify_guardian", return_value=True,
        ):

            result = dispatch_jobs(self.db, sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")
        history = list_decision_history(self.db, job_id=job["id"])[0]
        self.assertEqual(history["capacity_snapshot"]["scheduler_runtime_estimated_vram_mib"], 14000)
        self.assertEqual(history["capacity_snapshot"]["scheduler_runtime_observed_vram_mib"], 15500)
        self.assertEqual(history["capacity_snapshot"]["scheduler_runtime_unconsumed_vram_mib"], 0)
        self.assertEqual(history["capacity_snapshot"]["scheduler_runtime_attributed_count"], 1)

    def test_dispatch_counts_only_unconsumed_part_of_partially_used_runtime_reservation(self):
        self._active_runtime_reservation(estimate=14000)
        job = self.job("partially-consumed-runtime", estimated_vram_mib=1000)
        sample = dict(
            self.sample, gpu_memory_total_mib=24576, gpu_memory_used_mib=15500,
            gpu_processes_available=True,
            gpu_processes=[{"pid": 4242, "memory_used_mib": 10000}],
        )
        with patch(
            "evo_experiments.scheduler.attribute_gpu_processes_to_group",
            return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 10000},
        ), patch(
            "evo_experiments.scheduler._verify_guardian", return_value=True,
        ):

            result = dispatch_jobs(self.db, sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")
        history = list_decision_history(self.db, job_id=job["id"])[0]
        self.assertEqual(history["capacity_snapshot"]["scheduler_runtime_unconsumed_vram_mib"], 4000)

    def test_dispatch_subtracts_only_verified_runtime_pss_from_ram_reservation(self):
        self._active_runtime_reservation(estimate=14000)
        job = self.job("runtime-ram-pss", estimated_vram_mib=1000, estimated_ram_mib=512)
        sample = dict(
            self.sample, gpu_memory_total_mib=24576, gpu_memory_used_mib=15500,
            gpu_processes_available=True,
            gpu_processes=[{"pid": 4242, "memory_used_mib": 15500}],
        )
        with patch(
            "evo_experiments.scheduler.attribute_gpu_processes_to_group",
            return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 15500},
        ), patch(
            "evo_experiments.scheduler.attribute_process_group_pss",
            return_value={"status": "attributed", "process_count": 2, "memory_used_mib": 768},
        ), patch(
            "evo_experiments.scheduler._verify_guardian", return_value=True,
        ):
            result = dispatch_jobs(self.db, sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "reserved")
        history = list_decision_history(self.db, job_id=job["id"])[0]
        snapshot = history["capacity_snapshot"]
        self.assertEqual(snapshot["scheduler_runtime_estimated_ram_mib"], 1024)
        self.assertEqual(snapshot["scheduler_runtime_observed_ram_mib"], 768)
        self.assertEqual(snapshot["scheduler_runtime_unconsumed_ram_mib"], 256)
        self.assertEqual(snapshot["scheduler_runtime_ram_attributed_count"], 1)
        self.assertEqual(snapshot["scheduler_reserved_ram_mib"], 256)

    def test_dispatch_does_not_credit_pss_against_stale_host_ram_telemetry(self):
        self._active_runtime_reservation(estimate=14000)
        job = self.job("stale-runtime-ram-sample", estimated_vram_mib=1000, estimated_ram_mib=512)
        stale = self.now - timedelta(seconds=2)
        sample = dict(self.sample, sampled_at=stale.isoformat())
        with patch(
            "evo_experiments.scheduler.attribute_process_group_pss",
            return_value={"status": "attributed", "process_count": 2, "memory_used_mib": 768},
        ), patch(
            "evo_experiments.scheduler._verify_guardian", return_value=True,
        ):
            result = dispatch_jobs(self.db, sample, now=self.now)
        history = list_decision_history(self.db, job_id=job["id"])[0]
        snapshot = history["capacity_snapshot"]
        self.assertEqual(snapshot["scheduler_runtime_unconsumed_ram_mib"], 1024)
        self.assertEqual(snapshot["scheduler_runtime_ram_unattributed_count"], 1)

    def test_dispatch_keeps_full_runtime_ram_reservation_when_pss_is_unknown(self):
        self._active_runtime_reservation(estimate=14000)
        job = self.job("unknown-runtime-ram-pss", estimated_vram_mib=1000, estimated_ram_mib=512)
        result = dispatch_jobs(self.db, self.sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        history = list_decision_history(self.db, job_id=job["id"])[0]
        snapshot = history["capacity_snapshot"]
        self.assertEqual(snapshot["scheduler_runtime_unconsumed_ram_mib"], 1024)
        self.assertEqual(snapshot["scheduler_runtime_ram_unattributed_count"], 1)
        self.assertEqual(snapshot["scheduler_reserved_ram_mib"], 1024)

    def test_dispatch_aggregates_multiple_runtime_reservations_independently(self):
        self._active_runtime_reservation("runtime-a", estimate=14000, process_group_id=4242)
        self._active_runtime_reservation("runtime-b", estimate=9000, process_group_id=4243)
        job = self.job("multiple-managed-runtimes", estimated_vram_mib=1000)
        sample = dict(
            self.sample, gpu_memory_total_mib=24576, gpu_memory_used_mib=15500,
            gpu_processes_available=True,
            gpu_processes=[
                {"pid": 4242, "memory_used_mib": 5000},
                {"pid": 4243, "memory_used_mib": 7000},
            ],
        )

        def attribute(_processes, group_id, *, probe_available):
            self.assertTrue(probe_available)
            values = {4242: 5000, 4243: 7000}
            return {
                "status": "attributed", "process_count": 1,
                "memory_used_mib": values[group_id],
            }

        with patch(
            "evo_experiments.scheduler.attribute_gpu_processes_to_group",
            side_effect=attribute,
        ), patch(
            "evo_experiments.scheduler._verify_guardian", return_value=True,
        ):
            dispatch_jobs(self.db, sample, now=self.now)

        history = list_decision_history(self.db, job_id=job["id"])[0]
        snapshot = history["capacity_snapshot"]
        self.assertEqual(snapshot["scheduler_runtime_estimated_vram_mib"], 23000)
        self.assertEqual(snapshot["scheduler_runtime_observed_vram_mib"], 12000)
        self.assertEqual(snapshot["scheduler_runtime_unconsumed_vram_mib"], 11000)
        self.assertEqual(snapshot["scheduler_runtime_attributed_count"], 2)

    def test_external_gpu_usage_remains_in_host_usage_when_runtime_memory_is_attributed(self):
        self._active_runtime_reservation(estimate=14000)
        job = self.job("external-gpu-consumption", estimated_vram_mib=1000)
        sample = dict(
            self.sample, gpu_memory_total_mib=24576, gpu_memory_used_mib=15500,
            gpu_processes_available=True,
            gpu_processes=[
                {"pid": 4242, "memory_used_mib": 10000},
                {"pid": 9001, "memory_used_mib": 5500},
            ],
        )
        with patch(
            "evo_experiments.scheduler.attribute_gpu_processes_to_group",
            return_value={"status": "attributed", "process_count": 1, "memory_used_mib": 10000},
        ) as attribution, patch(
            "evo_experiments.scheduler._verify_guardian", return_value=True,
        ):
            dispatch_jobs(self.db, sample, now=self.now)

        attribution.assert_called_once()
        history = list_decision_history(self.db, job_id=job["id"])[0]
        snapshot = history["capacity_snapshot"]
        # Raw host usage includes both managed (10,000 MiB) and external (5,500 MiB)
        # processes. Admission usage additionally includes the 4,000 MiB unconsumed
        # managed reservation, so it is intentionally higher.
        self.assertEqual(snapshot["host_gpu_memory_used_mib"], 15500)
        self.assertEqual(snapshot["gpu_memory_used_mib"], 19500)
        self.assertEqual(snapshot["scheduler_runtime_observed_vram_mib"], 10000)
        self.assertEqual(snapshot["scheduler_runtime_unconsumed_vram_mib"], 4000)

    def test_dispatch_keeps_full_runtime_vram_reservation_when_process_attribution_is_unknown(self):
        self._active_runtime_reservation(estimate=14000)
        job = self.job("unknown-runtime-attribution", estimated_vram_mib=1000)
        result = dispatch_jobs(self.db, self.sample, now=self.now)
        saved = next(item for item in result["jobs"] if item["id"] == job["id"])
        self.assertEqual(saved["status"], "queued")
        history = list_decision_history(self.db, job_id=job["id"])[0]
        self.assertEqual(history["capacity_snapshot"]["scheduler_runtime_unconsumed_vram_mib"], 14000)
        self.assertEqual(history["capacity_snapshot"]["scheduler_runtime_unattributed_count"], 1)



if __name__ == "__main__":
    unittest.main()
