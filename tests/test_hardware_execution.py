import sqlite3
import sys
import os
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from pathlib import Path

from evo_experiments.execution import (
    _safe_environment, command_allowed, get_execution, initialize_execution, list_executions,
    _remaining_descendants, _read_process_identity, _verify_persisted_keeper_identity,
    recover_interrupted_executions, register_execution, run_execution,
)
from evo_experiments.scheduler import create_job, dispatch_jobs, get_job, initialize_scheduler


class ManagedExecutionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        initialize_scheduler(self.db)
        initialize_execution(self.db)
        self.allowed = [(sys.executable, "-c")]
        self.sample = {"ram_available_bytes": 8 * 1024**3, "ram_used_percent": 40, "sampled_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}

    def tearDown(self):
        self.db.close()

    def reserve(self, name="worker", ram=128):
        job = create_job(self.db, {
            "name": name, "kind": "cpu", "estimated_ram_mib": ram,
            "gpu_heavy": False,
        })
        dispatch_jobs(self.db, self.sample)
        self.assertEqual(get_job(self.db, job["id"])["status"], "reserved")
        return job

    def register(self, job, argv, timeout=5):
        return register_execution(self.db, job["id"], argv, self.allowed,
                                  tempfile.gettempdir(), timeout)

    def test_command_must_match_explicit_argv_prefix(self):
        self.assertTrue(command_allowed([sys.executable, "-c", "print(1)"], self.allowed))
        self.assertFalse(command_allowed(["sh", "-c", "echo unsafe"], self.allowed))
        self.assertFalse(command_allowed([sys.executable, "-c", "x\x00y"], self.allowed))
        self.assertFalse(command_allowed([], self.allowed))

    def test_execution_captures_output_and_completes_scheduler_job(self):
        job = self.reserve()
        record = self.register(job, [sys.executable, "-c", "print('worker-ok')"])
        self.assertEqual(get_job(self.db, job["id"])["status"], "running")
        run_execution(self.db, self.lock, record["id"])
        result = get_execution(self.db, record["id"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["returncode"], 0)
        self.assertIn("worker-ok", result["stdout"])
        self.assertEqual(get_job(self.db, job["id"])["status"], "completed")
        self.assertIsNone(result["pid"])

    def test_child_process_descendants_do_not_outlive_managed_command(self):
        job = self.reserve("child cleanup")
        code = "import subprocess,sys; subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])"
        record = self.register(job, [sys.executable, "-c", code])
        run_execution(self.db, self.lock, record["id"])
        result = get_execution(self.db, record["id"])
        self.assertEqual(result["status"], "completed")
        self.assertLess(result["elapsed_seconds"], 5)

    def test_keeper_identity_is_persisted_before_workload_launch(self):
        import subprocess as subprocess_module

        job = self.reserve("keeper identity ordering")
        record = self.register(job, [sys.executable, "-c", "print('never launched')"])
        original_popen = subprocess_module.Popen
        calls = {"count": 0}
        observed = {}

        def popen_with_launch_barrier(*args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                return original_popen(*args, **kwargs)
            saved = get_execution(self.db, record["id"])
            observed.update(saved)
            self.assertEqual(saved["status"], "launching")
            self.assertIsNotNone(saved["process_group_id"])
            self.assertTrue(_verify_persisted_keeper_identity(saved))
            raise RuntimeError("injected workload launch failure")

        with patch("evo_experiments.execution.subprocess.Popen",
                   side_effect=popen_with_launch_barrier):
            run_execution(self.db, self.lock, record["id"])

        self.assertEqual(calls["count"], 2)
        self.assertEqual(observed["process_group_id"], observed["keeper_started_ticks"] * 0 +
                         observed["process_group_id"])
        self.assertIsNotNone(observed["keeper_started_ticks"])
        self.assertIsNotNone(observed["keeper_exe_device"])
        self.assertIsNotNone(observed["keeper_exe_inode"])
        self.assertEqual(get_execution(self.db, record["id"])["status"], "failed")

    def test_persisted_keeper_identity_rejects_pid_reuse_and_missing_identity(self):
        with tempfile.TemporaryDirectory() as proc_root:
            pid = 4242
            process_dir = Path(proc_root) / str(pid)
            process_dir.mkdir()
            executable = Path(proc_root) / "python"
            executable.write_text("executable", encoding="ascii")
            (process_dir / "exe").symlink_to(executable)
            # Fields after ')' start at state; starttime is index 19.
            fields = ["S", "1", str(pid)] + ["0"] * 16 + ["987654"]
            (process_dir / "stat").write_text(
                f"{pid} (keeper process) " + " ".join(fields), encoding="ascii"
            )
            identity = _read_process_identity(pid, proc_root=proc_root)
            self.assertIsNotNone(identity)
            record = {
                "process_group_id": pid,
                "keeper_started_ticks": identity["started_ticks"],
                "keeper_exe_device": identity["exe_device"],
                "keeper_exe_inode": identity["exe_inode"],
            }
            self.assertTrue(_verify_persisted_keeper_identity(record, proc_root=proc_root))
            record["keeper_started_ticks"] += 1
            self.assertFalse(_verify_persisted_keeper_identity(record, proc_root=proc_root))
            self.assertFalse(_verify_persisted_keeper_identity(
                {"process_group_id": pid}, proc_root=proc_root
            ))

    def test_zombie_group_members_do_not_keep_legacy_keeper_alive(self):
        with tempfile.TemporaryDirectory() as proc_root:
            group_id = 4242
            child_pid = 4243
            child_dir = Path(proc_root) / str(child_pid)
            child_dir.mkdir()
            stat_path = child_dir / "stat"

            # /proc/<pid>/stat: pid (comm) state ppid pgrp ...
            stat_path.write_text(f"{child_pid} (orphaned-child) Z 1 {group_id} {group_id}\\n",
                                 encoding="ascii")
            self.assertEqual(_remaining_descendants(group_id, group_id, proc_root), 0)

            stat_path.write_text(f"{child_pid} (live-child) S 1 {group_id} {group_id}\\n",
                                 encoding="ascii")
            self.assertEqual(_remaining_descendants(group_id, group_id, proc_root), 1)

    def test_credential_environment_is_filtered_without_broad_substring_matches(self):
        with patch.dict(os.environ, {
            "EVO_TEST_TOKEN": "secret-value",
            "EVO_TEST_API_KEY": "secret-key",
            "EVO_TEST_SETTING": "ordinary",
            "MONKEY": "banana",
        }, clear=False):
            env = _safe_environment()
        self.assertNotIn("EVO_TEST_TOKEN", env)
        self.assertNotIn("EVO_TEST_API_KEY", env)
        self.assertEqual(env["EVO_TEST_SETTING"], "ordinary")
        self.assertEqual(env["MONKEY"], "banana")

    def test_nonzero_exit_is_failed_and_stderr_is_captured(self):
        job = self.reserve("failure")
        record = self.register(job, [sys.executable, "-c", "import sys; print('bad', file=sys.stderr); sys.exit(7)"])
        run_execution(self.db, self.lock, record["id"])
        result = get_execution(self.db, record["id"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["returncode"], 7)
        self.assertIn("bad", result["stderr"])
        self.assertEqual(get_job(self.db, job["id"])["status"], "failed")

    def test_timeout_terminates_only_the_evo_created_process_group(self):
        job = self.reserve("timeout")
        record = self.register(job, [sys.executable, "-c", "import time; time.sleep(10)"], timeout=1)
        run_execution(self.db, self.lock, record["id"])
        result = get_execution(self.db, record["id"])
        self.assertEqual(result["status"], "failed")
        self.assertIn("timed out", result["error"])
        self.assertIsNone(result["pid"])
        self.assertEqual(get_job(self.db, job["id"])["status"], "failed")

    def test_output_is_bounded_to_recent_tail(self):
        job = self.reserve("large output")
        code = "print('x' * 40000)"
        record = self.register(job, [sys.executable, "-c", code])
        run_execution(self.db, self.lock, record["id"])
        result = get_execution(self.db, record["id"])
        self.assertLessEqual(len(result["stdout"].encode("utf-8")), 20000)

    def test_environment_contract_rejects_sensitive_values(self):
        job = self.reserve("env")
        with self.assertRaisesRegex(ValueError, "sensitive"):
            register_execution(self.db, job["id"], [sys.executable, "-c", "print(1)"],
                               self.allowed, tempfile.gettempdir(),
                               environment={"API_KEY": "secret"})

    def test_expected_artifacts_are_collected(self):
        root = Path(tempfile.mkdtemp())
        (root / "out.txt").write_text("artifact", encoding="utf-8")
        job = self.reserve("artifact")
        record = register_execution(
            self.db, job["id"], [sys.executable, "-c", "print('ok')"],
            self.allowed, str(root), expected_artifacts=["out.txt", "missing.txt"],
        )
        run_execution(self.db, self.lock, record["id"])
        result = get_execution(self.db, record["id"])
        self.assertEqual(result["status"], "completed")
        artifacts = {item["path"]: item for item in result["artifacts"]}
        self.assertEqual(artifacts["out.txt"]["status"], "collected")
        self.assertEqual(artifacts["missing.txt"]["status"], "missing")

    def test_artifact_collection_rejects_symlinked_parent_directory(self):
        from evo_experiments.execution import _collect_artifacts
        root = Path(tempfile.mkdtemp())
        outside = Path(tempfile.mkdtemp())
        (outside / "secret.txt").write_text("outside", encoding="utf-8")
        (root / "linked").symlink_to(outside, target_is_directory=True)
        result = _collect_artifacts(str(root), ["linked/secret.txt"])
        self.assertEqual(result[0]["status"], "unsafe")
        self.assertNotIn("sha256", result[0])

    def test_resource_support_requires_every_requested_limit(self):
        import types
        from evo_experiments.execution import _resource_limits_supported
        fake_resource = types.SimpleNamespace(setrlimit=lambda *args: None, RLIMIT_CPU=1)
        with patch.dict("sys.modules", {"resource": fake_resource}):
            self.assertTrue(_resource_limits_supported({"cpu_seconds": 1}))
            self.assertFalse(_resource_limits_supported({"processes": 1}))

    def test_artifact_collection_does_not_block_on_special_files(self):
        from evo_experiments.execution import _collect_artifacts
        root = Path(tempfile.mkdtemp())
        fifo = root / "pipe"
        os.mkfifo(fifo)
        result = _collect_artifacts(str(root), ["pipe"])
        self.assertEqual(result[0]["status"], "unsafe")

    def test_duplicate_execution_and_unapproved_command_are_rejected(self):
        job = self.reserve("duplicate")
        with self.assertRaisesRegex(ValueError, "not permitted"):
            register_execution(self.db, job["id"], ["sh", "-c", "echo nope"],
                               self.allowed, tempfile.gettempdir())
        record = self.register(job, [sys.executable, "-c", "print(1)"])
        with self.assertRaisesRegex(ValueError, "Only a reserved job"):
            register_execution(self.db, job["id"], [sys.executable, "-c", "print(2)"],
                               self.allowed, tempfile.gettempdir())
        self.assertEqual(len(list_executions(self.db)), 1)
        self.assertEqual(record["status"], "queued")

    def test_execution_rechecks_persisted_policy_at_launch(self):
        job = self.reserve("policy recheck")
        record = self.register(job, [sys.executable, "-c", "print('should-not-run')"])
        self.db.execute(
            "UPDATE workload_executions SET policy_json='[]' WHERE id=?", (record["id"],)
        )
        self.db.commit()
        with patch("evo_experiments.execution.subprocess.Popen") as popen:
            run_execution(self.db, self.lock, record["id"])
        popen.assert_not_called()
        result = get_execution(self.db, record["id"])
        self.assertEqual(result["status"], "failed")
        self.assertIn("execution policy snapshot", result["error"])

    def test_launch_uncertain_recovery_keeps_job_capacity_reserved(self):
        job = self.reserve("launch uncertain")
        record = self.register(job, [sys.executable, "-c", "import time; time.sleep(10)"])
        self.db.execute(
            "UPDATE workload_executions SET status='launching',pid=NULL WHERE id=?",
            (record["id"],))
        self.db.execute(
            "UPDATE workload_jobs SET status='running',lease_expires_at=NULL WHERE id=?",
            (job["id"],))
        self.db.commit()

        recovered = recover_interrupted_executions(self.db)

        self.assertEqual(recovered, [record["id"]])
        saved = get_execution(self.db, record["id"])
        self.assertEqual(saved["status"], "launch_uncertain")
        self.assertIsNone(saved["pid"])
        self.assertIn("did not signal", saved["error"])
        self.assertEqual(get_job(self.db, job["id"])["status"], "running")

    def test_restart_recovery_marks_interrupted_without_signalling_pid(self):
        job = self.reserve("restart")
        record = self.register(job, [sys.executable, "-c", "import time; time.sleep(10)"])
        self.db.execute("UPDATE workload_executions SET status='running',pid=424242 WHERE id=?",
                        (record["id"],))
        self.db.commit()
        recovered = recover_interrupted_executions(self.db)
        self.assertEqual(recovered, [record["id"]])
        saved = get_execution(self.db, record["id"])
        self.assertEqual(saved["status"], "interrupted")
        self.assertEqual(saved["pid"], 424242)
        self.assertIn("did not signal", saved["error"])
        recovered_job = get_job(self.db, job["id"])
        self.assertEqual(recovered_job["status"], "running")
        self.assertIsNone(recovered_job["lease_expires_at"])


if __name__ == "__main__":
    unittest.main()
