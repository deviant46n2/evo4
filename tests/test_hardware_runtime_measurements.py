"""Focused tests for managed-runtime measurement persistence.

Uses temporary databases, fake telemetry, and synthetic fixtures. No real GPU
or model is required for unit tests.
"""
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, MagicMock

from evo_experiments.runtime_lifecycle import (
    ManagedRuntimeLifecycle, initialize_runtime_lifecycle,
    _sample_runtime_resources, save_runtime_measurements,
)
from evo_experiments.resource_measurements import ResourceMeasurementCollector
from evo_experiments.monitor import ResourceMonitor
from evo_experiments.db import ResultsDB


class FakePopen:
    """Fake subprocess.Popen for lifecycle tests without real child processes."""
    def __init__(self, pid, stdout=None, stderr=None, stdin=None):
        self.pid = pid
        self._stdin = stdin if stdin is not None else MagicMock()
        self.stdout = stdout
        self.stderr = stderr
        self._returncode = None

    def poll(self):
        return self._returncode

    def wait(self, timeout=3):
        if self._returncode is None:
            self._returncode = 0
        return self._returncode

    def kill(self):
        self._returncode = -signal.SIGKILL

    @property
    def stdin(self):
        return self._stdin

    @stdin.setter
    def stdin(self, value):
        self._stdin = value


class RuntimeMeasurementTests(unittest.TestCase):
    """Tests for durable runtime measurement summary persistence."""

    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        initialize_runtime_lifecycle(self.db)
        self.lock = threading.RLock()
        self.created = []
        self._guardian_identity_patch = patch(
            "evo_experiments.runtime_lifecycle._verify_guardian", return_value=True
        )
        self._runtime_identity_patch = patch(
            "evo_experiments.runtime_lifecycle._verify_runtime_process", return_value=True
        )
        self._guardian_identity_patch.start()
        self._runtime_identity_patch.start()
        self.addCleanup(self._guardian_identity_patch.stop)
        self.addCleanup(self._runtime_identity_patch.stop)
        # These tests exercise collector behavior with synthetic guardian PIDs.
        # Supply a harmless descriptor and suppress group signalling; real pidfd
        # ownership and process-group signalling are covered by lifecycle tests.
        self._pidfd_signal_patch = patch(
            "evo_experiments.runtime_lifecycle._pidfd_signal_process_group"
        )
        self._pidfd_signal_patch.start()
        self.addCleanup(self._pidfd_signal_patch.stop)

    def tearDown(self):
        for runtime_id in self.created:
            record = self.db.execute(
                "SELECT status FROM managed_runtimes WHERE id=?", (runtime_id,)
            ).fetchone()
            if record and record["status"] not in {"stopped", "failed"}:
                try:
                    service = ManagedRuntimeLifecycle(self.db)
                    service.stop(runtime_id, grace_seconds=0.1)
                    service.close_health_monitors()
                except Exception:
                    pass
        self.db.close()

    def test_resource_monitor_uses_injected_verified_runtime_sampler(self):
        sampled=threading.Event()
        observed=[]
        monitor=ResourceMonitor(
            0.01,lambda value:(observed.append(value),sampled.set()),
            sampler=lambda:{"execution_gpu_memory_used_mib":321.0},
        )
        monitor.start()
        self.assertTrue(sampled.wait(1))
        monitor.stop()
        self.assertEqual(observed[0]["execution_gpu_memory_used_mib"],321.0)

    def test_legacy_experiment_samples_migrate_execution_attribution_columns(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"legacy.sqlite3"
            legacy=sqlite3.connect(path)
            legacy.execute(
                "CREATE TABLE resource_samples (id INTEGER PRIMARY KEY,experiment_id INTEGER,sampled_at TEXT)"
            )
            legacy.execute(
                "INSERT INTO resource_samples(id,experiment_id,sampled_at) VALUES(1,7,'before-migration')"
            )
            legacy.commit()
            legacy.close()
            database=ResultsDB(path)
            try:
                columns={row[1] for row in database.connection.execute("PRAGMA table_info(resource_samples)")}
                for name in (
                    "execution_gpu_attribution_status","execution_gpu_process_count",
                    "execution_gpu_memory_used_mib","execution_process_memory_status",
                    "execution_process_memory_used_mib","execution_process_count",
                ):
                    self.assertIn(name,columns)
                row=database.connection.execute(
                    "SELECT sampled_at FROM resource_samples WHERE id=1"
                ).fetchone()
                self.assertEqual(row["sampled_at"],"before-migration")
            finally:
                database.close()

    # ── Migration ──────────────────────────────────────────────────────

    def test_migration_adds_resource_measurements_column_to_existing_table(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        legacy_sql = """
        CREATE TABLE IF NOT EXISTS managed_runtimes (
         id TEXT PRIMARY KEY, name TEXT NOT NULL, argv_json TEXT NOT NULL,
         working_directory TEXT NOT NULL, status TEXT NOT NULL, pid INTEGER,
         process_start_ticks INTEGER, process_group_id INTEGER,
         guardian_pid INTEGER, guardian_start_ticks INTEGER,
         guardian_exe_device INTEGER, guardian_exe_inode INTEGER,
         created_at TEXT NOT NULL, started_at TEXT, updated_at TEXT NOT NULL,
         stopped_at TEXT, error TEXT NOT NULL DEFAULT '',
         approval_proposal_id TEXT, approval_fingerprint TEXT,
         approval_approved_at TEXT, approval_provenance_json TEXT NOT NULL DEFAULT '{}',
         readiness_probe_json TEXT NOT NULL DEFAULT '{}',
         readiness_status TEXT NOT NULL DEFAULT 'not_configured',
         readiness_checked_at TEXT
        )
        """
        db.execute(legacy_sql)
        db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,created_at,updated_at)
               VALUES ('legacy-rt','legacy','["/usr/bin/llama-server"]','/tmp','starting','now','now')"""
        )
        db.commit()
        initialize_runtime_lifecycle(db)
        columns = {row[1] for row in db.execute("PRAGMA table_info(managed_runtimes)")}
        self.assertIn("resource_measurements_json", columns)
        row = db.execute(
            "SELECT resource_measurements_json FROM managed_runtimes WHERE id='legacy-rt'"
        ).fetchone()
        self.assertEqual(row["resource_measurements_json"], "{}")
        db.close()

    def test_legacy_runtime_ids_and_records_preserved_by_migration(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute(
            """CREATE TABLE managed_runtimes (
             id TEXT PRIMARY KEY, name TEXT NOT NULL, argv_json TEXT NOT NULL,
             working_directory TEXT NOT NULL, status TEXT NOT NULL,
             created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
             error TEXT NOT NULL DEFAULT '')
            """
        )
        db.execute(
            "INSERT INTO managed_runtimes "
            "(id,name,argv_json,working_directory,status,created_at,updated_at) "
            "VALUES ('keep-me','keep','[\"/usr/bin/llama-server\"]','/tmp','running','now','now')"
        )
        db.commit()
        # initialize_runtime_lifecycle moves active statuses to recovery_required
        initialize_runtime_lifecycle(db)
        row = db.execute(
            "SELECT id,name,status FROM managed_runtimes WHERE id='keep-me'"
        ).fetchone()
        self.assertEqual(row["id"], "keep-me")
        self.assertEqual(row["name"], "keep")
        self.assertEqual(row["status"], "recovery_required")
        db.close()

    # ── save_runtime_measurements ──────────────────────────────────────

    def test_save_runtime_measurements_persists_bounded_summary(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                created_at,updated_at)
               VALUES ('rt-1','rt one','["/usr/bin/llama-server"]','/tmp','running',777,'now','now')"""
        )
        self.db.commit()
        summary = {
            "scope": "system_wide",
            "sample_count": 3,
            "peaks": {"gpu_memory_used_mib": 128.0, "ram_used_mib": 256.0},
        }
        result = save_runtime_measurements(self.db, self.lock, "rt-1", summary)
        self.assertIsNotNone(result)
        stored = self.db.execute(
            "SELECT resource_measurements_json FROM managed_runtimes WHERE id='rt-1'"
        ).fetchone()
        decoded = json.loads(stored["resource_measurements_json"])
        self.assertEqual(decoded["scope"], "system_wide")
        self.assertEqual(decoded["sample_count"], 3)
        self.assertEqual(decoded["peaks"]["gpu_memory_used_mib"], 128.0)

    def test_save_runtime_measurements_rejects_non_dict(self):
        with self.assertRaises(ValueError):
            save_runtime_measurements(self.db, self.lock, "nope", "not-a-dict")

    def test_save_runtime_measurements_missing_runtime_raises(self):
        with self.assertRaises(ValueError):
            save_runtime_measurements(self.db, self.lock, "does-not-exist", {})

    # ── _sample_runtime_resources ──────────────────────────────────────

    def test_sample_runtime_resources_attributes_gpu_only_to_owned_group(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                created_at,updated_at)
               VALUES ('rt-gpu','rt gpu','["/usr/bin/llama-server"]','/tmp','running',777,'now','now')"""
        )
        self.db.commit()
        sample = {
            "sampled_at": "now",
            "gpu_memory_used_mib": 5000,
            "gpu_processes": [
                {"pid": 456, "process_name": "llama-server", "memory_used_mib": 700},
                {"pid": 999, "process_name": "other", "memory_used_mib": 100},
            ],
            "gpu_processes_available": True,
        }
        with patch(
            "evo_experiments.runtime_lifecycle.sample_nvidia_smi", return_value=sample
        ), patch(
            "evo_experiments.runtime_lifecycle.attribute_gpu_processes_to_group"
        ) as mock_attr, patch(
            "evo_experiments.runtime_lifecycle.attribute_process_group_pss"
        ) as mock_pss:
            mock_attr.return_value = {
                "status": "attributed", "process_count": 1, "memory_used_mib": 700.0
            }
            mock_pss.return_value = {
                "status": "attributed", "process_count": 1, "memory_used_mib": 512.0
            }
            result = _sample_runtime_resources(
                self.db, self.lock, "rt-gpu", proc_root="/proc"
            )
        # GPU attribution received the verified process group ID
        mock_attr.assert_called_once()
        call_args = mock_attr.call_args
        self.assertEqual(call_args[0][1], 777)  # process_group_id
        # PSS attribution also used the group ID
        mock_pss.assert_called_once()
        self.assertEqual(mock_pss.call_args[0][0], 777)
        # Sample carries attributed fields
        self.assertEqual(result["execution_gpu_attribution_status"], "attributed")
        self.assertEqual(result["execution_gpu_memory_used_mib"], 700.0)
        self.assertEqual(result["execution_gpu_process_count"], 1)
        self.assertEqual(result["execution_process_memory_status"], "attributed")
        self.assertEqual(result["execution_process_memory_used_mib"], 512.0)
        self.assertEqual(result["execution_process_count"], 1)

    def test_sample_runtime_resources_unknown_when_procfs_incomplete(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                created_at,updated_at)
               VALUES ('rt-unknown','rt unknown','["/usr/bin/llama-server"]','/tmp','running',777,'now','now')"""
        )
        self.db.commit()
        sample = {
            "sampled_at": "now",
            "gpu_memory_used_mib": None,
            "gpu_processes": [],
            "gpu_processes_available": True,
        }
        with patch(
            "evo_experiments.runtime_lifecycle.sample_nvidia_smi", return_value=sample
        ), patch(
            "evo_experiments.runtime_lifecycle.attribute_gpu_processes_to_group"
        ) as mock_attr, patch(
            "evo_experiments.runtime_lifecycle.attribute_process_group_pss"
        ) as mock_pss:
            mock_attr.return_value = {
                "status": "no_gpu_processes_observed",
                "process_count": 0, "memory_used_mib": None,
            }
            mock_pss.return_value = {
                "status": "partial_procfs_read",
                "process_count": None, "memory_used_mib": None,
            }
            result = _sample_runtime_resources(
                self.db, self.lock, "rt-unknown", proc_root="/proc"
            )
        # Missing telemetry stays unknown, never zero
        self.assertIsNone(result["execution_gpu_memory_used_mib"])
        self.assertIsNone(result["execution_process_memory_used_mib"])
        self.assertEqual(result["execution_gpu_attribution_status"], "no_gpu_processes_observed")
        self.assertEqual(result["execution_process_memory_status"], "partial_procfs_read")

    def test_sample_runtime_resources_unknown_when_no_group_id(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                created_at,updated_at)
               VALUES ('rt-nogroup','rt nogroup','["/usr/bin/llama-server"]','/tmp','running',NULL,'now','now')"""
        )
        self.db.commit()
        sample = {
            "sampled_at": "now",
            "gpu_memory_used_mib": None,
            "gpu_processes": [],
            "gpu_processes_available": False,
        }
        with patch(
            "evo_experiments.runtime_lifecycle.sample_nvidia_smi", return_value=sample
        ):
            result = _sample_runtime_resources(
                self.db, self.lock, "rt-nogroup", proc_root="/proc"
            )
        # No owned process group: GPU probe unavailable
        self.assertEqual(result["execution_gpu_attribution_status"],
                         "gpu_process_probe_unavailable")
        self.assertEqual(result["execution_process_memory_status"],
                         "process_group_unavailable")

    def test_sample_runtime_resources_system_wide_scope_preserved(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                created_at,updated_at)
               VALUES ('rt-sys','rt sys','["/usr/bin/llama-server"]','/tmp','running',777,'now','now')"""
        )
        self.db.commit()
        sample = {
            "sampled_at": "now",
            "ram_used_mib": 4096,
            "gpu_memory_used_mib": 1024,
            "gpu_processes": [],
            "gpu_processes_available": True,
        }
        with patch(
            "evo_experiments.runtime_lifecycle.sample_nvidia_smi", return_value=sample
        ), patch(
            "evo_experiments.runtime_lifecycle.attribute_gpu_processes_to_group"
        ) as mock_attr, patch(
            "evo_experiments.runtime_lifecycle.attribute_process_group_pss"
        ) as mock_pss:
            mock_attr.return_value = {
                "status": "attributed", "process_count": 1, "memory_used_mib": 100.0
            }
            mock_pss.return_value = {
                "status": "attributed", "process_count": 1, "memory_used_mib": 200.0
            }
            result = _sample_runtime_resources(
                self.db, self.lock, "rt-sys", proc_root="/proc"
            )
        # System-wide telemetry is preserved and distinguished
        self.assertEqual(result["ram_used_mib"], 4096)
        self.assertEqual(result["gpu_memory_used_mib"], 1024)
        # Process-attributed values are separate fields
        self.assertEqual(result["execution_gpu_memory_used_mib"], 100.0)
        self.assertEqual(result["execution_process_memory_used_mib"], 200.0)

    def _insert_identity_runtime(self, runtime_id):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,pid,process_start_ticks,
                process_group_id,guardian_pid,guardian_start_ticks,guardian_exe_device,
                guardian_exe_inode,created_at,updated_at)
               VALUES (?,?,?,?,'running',1001,6000,777,777,5000,1,2,'now','now')""",
            (runtime_id, runtime_id, '["/usr/bin/llama-server"]', "/tmp"),
        )
        self.db.commit()

    def test_sampler_refuses_attribution_when_guardian_identity_is_unverified(self):
        self._insert_identity_runtime("rt-guardian-lost")
        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian", return_value=False
        ), patch(
            "evo_experiments.runtime_lifecycle.sample_nvidia_smi",
            return_value={"gpu_processes": [{"pid": 777, "memory_used_mib": 900}],
                          "gpu_processes_available": True},
        ), patch(
            "evo_experiments.runtime_lifecycle.attribute_gpu_processes_to_group"
        ) as gpu_attr, patch(
            "evo_experiments.runtime_lifecycle.attribute_process_group_pss"
        ) as pss_attr:
            result = _sample_runtime_resources(
                self.db, self.lock, "rt-guardian-lost", proc_root="/proc"
            )
        gpu_attr.assert_not_called()
        pss_attr.assert_not_called()
        self.assertEqual(result["execution_gpu_attribution_status"],
                         "guardian_identity_unverified")
        self.assertIsNone(result["execution_gpu_memory_used_mib"])
        self.assertEqual(result["execution_process_memory_status"],
                         "guardian_identity_unverified")
        self.assertIsNone(result["execution_process_memory_used_mib"])

    def test_sampler_invalidates_attribution_if_guardian_changes_mid_sample(self):
        self._insert_identity_runtime("rt-pgid-reuse")
        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian",
            side_effect=[True, False],
        ), patch(
            "evo_experiments.runtime_lifecycle._verify_runtime_process",
            return_value=True,
        ), patch(
            "evo_experiments.runtime_lifecycle.sample_nvidia_smi",
            return_value={"gpu_processes": [{"pid": 777, "memory_used_mib": 900}],
                          "gpu_processes_available": True},
        ), patch(
            "evo_experiments.runtime_lifecycle.attribute_gpu_processes_to_group",
            return_value={"status": "attributed", "process_count": 1,
                          "memory_used_mib": 900.0},
        ) as gpu_attr, patch(
            "evo_experiments.runtime_lifecycle.attribute_process_group_pss",
            return_value={"status": "attributed", "process_count": 1,
                          "memory_used_mib": 800.0},
        ) as pss_attr:
            result = _sample_runtime_resources(
                self.db, self.lock, "rt-pgid-reuse", proc_root="/proc"
            )
        gpu_attr.assert_called_once()
        pss_attr.assert_called_once()
        self.assertEqual(result["execution_gpu_attribution_status"],
                         "guardian_identity_unverified")
        self.assertIsNone(result["execution_gpu_memory_used_mib"])
        self.assertIsNone(result["execution_process_memory_used_mib"])
        self.assertIsNone(result["execution_gpu_process_count"])
        self.assertIsNone(result["execution_process_count"])

    def test_save_runtime_measurements_holds_database_lock_through_final_select(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,created_at,updated_at)
               VALUES ('rt-lock','rt lock','["/usr/bin/llama-server"]','/tmp','running','now','now')"""
        )
        self.db.commit()
        class CheckedLock:
            def __init__(self):
                self.lock = threading.RLock()
                self.held = False
            def __enter__(self):
                self.lock.acquire()
                self.held = True
                return self
            def __exit__(self, *_):
                self.held = False
                self.lock.release()
        checked = CheckedLock()
        class CheckedConnection:
            def __init__(self, db, checked_lock):
                self.db, self.checked_lock = db, checked_lock
            def execute(self, *args):
                if not self.checked_lock.held:
                    raise AssertionError("SQLite accessed outside lifecycle lock")
                return self.db.execute(*args)
            def commit(self):
                if not self.checked_lock.held:
                    raise AssertionError("SQLite committed outside lifecycle lock")
                return self.db.commit()
        proxy = CheckedConnection(self.db, checked)
        result = save_runtime_measurements(proxy, checked, "rt-lock", {"sample_count": 1})
        self.assertIsNotNone(result)

    def test_shutdown_waits_for_concurrent_collector_drain_and_persistence(self):
        service = ManagedRuntimeLifecycle(self.db)
        entered = threading.Event()
        release = threading.Event()
        stop_done = threading.Event()
        shutdown_done = threading.Event()
        class BlockingCollector:
            def stop(self):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("test release timed out")
                return {"scope": "system_wide", "sample_count": 1}
        runtime_id = "rt-drain-race"
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,created_at,updated_at)
               VALUES (?,'race','["/usr/bin/llama-server"]','/tmp','running','now','now')""",
            (runtime_id,),
        )
        self.db.commit()
        service._measurement_collectors[runtime_id] = BlockingCollector()
        def drain():
            service._stop_measurement_collector(runtime_id)
            stop_done.set()
        def shutdown():
            service.close_health_monitors()
            shutdown_done.set()
        stopper = threading.Thread(target=drain)
        stopper.start()
        self.assertTrue(entered.wait(2))
        closer = threading.Thread(target=shutdown)
        closer.start()
        time.sleep(0.05)
        self.assertFalse(shutdown_done.is_set(),
                         "shutdown returned while another collector drain was active")
        self.assertIn(runtime_id, service._measurement_collectors,
                      "collector must remain discoverable until persistence completes")
        release.set()
        stopper.join(3)
        closer.join(3)
        self.assertTrue(stop_done.is_set())
        self.assertTrue(shutdown_done.is_set())
        self.assertNotIn(runtime_id, service._measurement_collectors)
        stored = self.db.execute(
            "SELECT resource_measurements_json FROM managed_runtimes WHERE id=?",
            (runtime_id,),
        ).fetchone()
        self.assertEqual(json.loads(stored["resource_measurements_json"])["sample_count"], 1)

    # ── Collector lifecycle integration ────────────────────────────────

    def _make_fake_popen(self, guardian_pid, child_pid):
        """Return fake Popen objects for guardian and child."""
        guardian = FakePopen(guardian_pid)
        child = FakePopen(child_pid)
        return guardian, child

    def _create_runtime_with_fake_popen(self, service, name="measured runtime",
                                         guardian_pid=1000, child_pid=1001):
        """Create a runtime using fake Popen, returning the record."""
        with patch.object(service, "popen") as mock_popen, \
             patch(
                 "evo_experiments.runtime_lifecycle._guardian_identity",
                 return_value={
                     "guardian_pid": guardian_pid,
                     "guardian_start_ticks": 5000,
                     "guardian_exe_device": 1,
                     "guardian_exe_inode": 2,
                 },
             ), patch(
                 "evo_experiments.runtime_lifecycle._proc_stat",
                 return_value={
                     "state": "R", "ppid": 1, "pgrp": guardian_pid,
                     "session": guardian_pid, "start_ticks": 6000,
                 },
             ), patch(
                 "evo_experiments.runtime_lifecycle.time.sleep", return_value=None
             ), patch(
                 "evo_experiments.runtime_lifecycle._open_verified_guardian_pidfd",
                 side_effect=lambda *_args, **_kwargs: os.open(os.devnull, os.O_RDONLY),
             ), patch(
                 "evo_experiments.runtime_lifecycle._send_packet"
             ), patch(
                 "evo_experiments.runtime_lifecycle._recv_packet",
                 side_effect=[
                     (json.dumps({"type": 2, "version": 1}).encode("utf-8"), []),
                     (json.dumps({
                         "type": 4, "version": 1,
                         "pid": child_pid, "start_ticks": 6000,
                     }).encode("utf-8"), []),
                 ],
             ):
            guardian, child = self._make_fake_popen(guardian_pid, child_pid)
            mock_popen.side_effect = [guardian, child]
            record = service.create(
                name, [sys.executable, "-c", "import time; time.sleep(60)"],
                str(Path.cwd().resolve()), authorized=True,
            )
        return record

    def test_shutdown_gate_prevents_late_collector_attachment(self):
        service = ManagedRuntimeLifecycle(self.db)
        service._health_monitors_closed = True
        with patch(
            "evo_experiments.runtime_lifecycle.ResourceMeasurementCollector"
        ) as collector_type:
            service._start_measurement_collector("late-runtime")
        collector_type.assert_not_called()
        self.assertEqual(service._measurement_collectors, {})

    def test_collector_starts_immediately_after_running(self):
        service = ManagedRuntimeLifecycle(
            self.db, startup_grace_seconds=0.05,
        )
        record = self._create_runtime_with_fake_popen(service)
        self.created.append(record["id"])
        # Collector should be running
        self.assertIn(record["id"], service._measurement_collectors)
        collector = service._measurement_collectors[record["id"]]
        self.assertIsNotNone(collector._thread)
        self.assertTrue(collector._thread.is_alive())
        service.close_health_monitors()

    def test_stop_persists_final_measurement_summary(self):
        service = ManagedRuntimeLifecycle(
            self.db, startup_grace_seconds=0.05,
        )
        record = self._create_runtime_with_fake_popen(service)
        runtime_id = record["id"]
        self.created.append(runtime_id)
        # Stop the runtime: collector should be drained and summary persisted
        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian", return_value=True
        ), patch(
            "evo_experiments.runtime_lifecycle._live_group_members", return_value=[]
        ), patch(
            "evo_experiments.runtime_lifecycle.os.killpg"
        ):
            stopped = service.stop(runtime_id, grace_seconds=0.1)
        self.assertEqual(stopped["status"], "stopped")
        # Collector should no longer be tracked
        self.assertNotIn(runtime_id, service._measurement_collectors)
        # Measurement summary should be persisted
        row = self.db.execute(
            "SELECT resource_measurements_json FROM managed_runtimes WHERE id=?",
            (runtime_id,),
        ).fetchone()
        self.assertIsNotNone(row)
        decoded = json.loads(row["resource_measurements_json"])
        self.assertEqual(decoded["scope"], "system_wide")
        self.assertGreaterEqual(decoded["sample_count"], 1)
        service.close_health_monitors()

    def test_health_check_failure_stops_collection_and_persists_summary(self):
        service = ManagedRuntimeLifecycle(
            self.db, startup_grace_seconds=0.05,
            health_check_interval_seconds=0.05,
        )
        # This test invokes the health check explicitly. Suppress the periodic
        # monitor so fake PIDs cannot race the deterministic assertion through
        # real /proc identity verification.
        with patch.object(service, "_start_health_monitor"):
            record = self._create_runtime_with_fake_popen(service)
        runtime_id = record["id"]
        self.created.append(runtime_id)
        # Collector is running
        self.assertIn(runtime_id, service._measurement_collectors)
        # Make the guardian unverifiable: health check will move to recovery_required
        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian", return_value=False
        ), patch(
            "evo_experiments.runtime_lifecycle._live_group_members",
            return_value=None,
        ):
            result = service.check_runtime_health(runtime_id)
        self.assertEqual(result, "recovery_required")
        # Collector should have been stopped
        self.assertNotIn(runtime_id, service._measurement_collectors)
        # Final summary should be persisted
        row = self.db.execute(
            "SELECT resource_measurements_json,status FROM managed_runtimes WHERE id=?",
            (runtime_id,),
        ).fetchone()
        decoded = json.loads(row["resource_measurements_json"])
        self.assertEqual(decoded["scope"], "system_wide")
        self.assertEqual(row["status"], "recovery_required")
        service.close_health_monitors()

    def test_recovery_starts_collection_only_after_identity_verified(self):
        # Insert a runtime in recovery_required with verifiable identity
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                guardian_pid,guardian_start_ticks,guardian_exe_device,
                guardian_exe_inode,created_at,updated_at)
               VALUES ('rec-rt','rec rt','["/usr/bin/llama-server"]','/tmp','recovery_required',777,
                999,5000,1,2,'now','now')"""
        )
        self.db.commit()
        service = ManagedRuntimeLifecycle(self.db, startup_grace_seconds=0.05)
        pidfd = os.pidfd_open(os.getpid(), 0)
        self.addCleanup(os.close, pidfd)
        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian", return_value=True
        ), patch(
            "evo_experiments.runtime_lifecycle._open_verified_guardian_pidfd",
            return_value=pidfd,
        ), patch(
            "evo_experiments.runtime_lifecycle._verify_runtime_process", return_value=True
        ):
            results = service.recover()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], "running")
        # Collector should be running after recovery
        self.assertIn("rec-rt", service._measurement_collectors)
        service.close_health_monitors()

    def test_recovery_does_not_collect_when_identity_unverified(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                guardian_pid,guardian_start_ticks,guardian_exe_device,
                guardian_exe_inode,created_at,updated_at)
               VALUES ('rec-bad','rec bad','["/usr/bin/llama-server"]','/tmp','recovery_required',777,
                999,5000,1,2,'now','now')"""
        )
        self.db.commit()
        service = ManagedRuntimeLifecycle(self.db, startup_grace_seconds=0.05)
        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian", return_value=False
        ), patch(
            "evo_experiments.runtime_lifecycle._live_group_members", return_value=None
        ):
            results = service.recover()
        self.assertEqual(results[0]["status"], "recovery_required")
        # No collector should be started
        self.assertNotIn("rec-bad", service._measurement_collectors)
        service.close_health_monitors()

    def test_shutdown_drains_collectors_without_stopping_workloads(self):
        service = ManagedRuntimeLifecycle(
            self.db, startup_grace_seconds=0.05,
        )
        record = self._create_runtime_with_fake_popen(service)
        runtime_id = record["id"]
        self.created.append(runtime_id)
        # Collector is running
        self.assertIn(runtime_id, service._measurement_collectors)
        # Shutdown drain: collectors stopped and persisted, but runtime stays
        service.close_health_monitors()
        self.assertNotIn(runtime_id, service._measurement_collectors)
        # Runtime record still exists and is not terminal
        row = self.db.execute(
            "SELECT status FROM managed_runtimes WHERE id=?", (runtime_id,)
        ).fetchone()
        self.assertEqual(row["status"], "running")
        # Summary was persisted
        mrow = self.db.execute(
            "SELECT resource_measurements_json FROM managed_runtimes WHERE id=?",
            (runtime_id,),
        ).fetchone()
        decoded = json.loads(mrow["resource_measurements_json"])
        self.assertEqual(decoded["scope"], "system_wide")

    def test_malformed_persisted_json_does_not_break_listing(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                resource_measurements_json,created_at,updated_at)
               VALUES ('bad-json','bad json','["/usr/bin/llama-server"]','/tmp','running',777,
                '{not valid json}}}','now','now')"""
        )
        self.db.commit()
        service = ManagedRuntimeLifecycle(self.db, startup_grace_seconds=0.05)
        items = service.list()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "bad-json")
        # Malformed JSON decodes to empty dict, not an error
        self.assertEqual(items[0]["resource_measurements"], {})
        service.close_health_monitors()

    def test_api_get_returns_decoded_measurement_summary(self):
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,process_group_id,
                resource_measurements_json,created_at,updated_at)
               VALUES ('rt-get','rt get','["/usr/bin/llama-server"]','/tmp','running',777,
                '{"scope":"system_wide","sample_count":2}','now','now')"""
        )
        self.db.commit()
        service = ManagedRuntimeLifecycle(self.db, startup_grace_seconds=0.05)
        record = service.get("rt-get")
        self.assertIsNotNone(record)
        self.assertEqual(record["resource_measurements"]["scope"], "system_wide")
        self.assertEqual(record["resource_measurements"]["sample_count"], 2)
        service.close_health_monitors()

    # ── Concurrent stop/shutdown ─────────────────────────────────────

    def test_concurrent_stop_and_shutdown_do_not_leave_collector_threads(self):
        service = ManagedRuntimeLifecycle(
            self.db, startup_grace_seconds=0.05,
        )
        record = self._create_runtime_with_fake_popen(service)
        runtime_id = record["id"]
        self.created.append(runtime_id)
        self.assertIn(runtime_id, service._measurement_collectors)
        # Run stop and shutdown concurrently
        stop_done = threading.Event()
        shutdown_done = threading.Event()
        errors = []

        def do_stop():
            try:
                with patch(
                    "evo_experiments.runtime_lifecycle._verify_guardian",
                    return_value=True,
                ), patch(
                    "evo_experiments.runtime_lifecycle._live_group_members",
                    return_value=[],
                ), patch(
                    "evo_experiments.runtime_lifecycle.os.killpg"
                ):
                    service.stop(runtime_id, grace_seconds=0.1)
            except Exception as exc:
                errors.append(str(exc))
            finally:
                stop_done.set()

        def do_shutdown():
            try:
                service.close_health_monitors()
            except Exception as exc:
                errors.append(str(exc))
            finally:
                shutdown_done.set()

        t1 = threading.Thread(target=do_stop)
        t2 = threading.Thread(target=do_shutdown)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)
        self.assertTrue(stop_done.is_set())
        self.assertTrue(shutdown_done.is_set())
        self.assertEqual(errors, [])
        # No collector threads should remain
        self.assertNotIn(runtime_id, service._measurement_collectors)
        for rid, collector in service._measurement_collectors.items():
            self.assertFalse(collector._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
