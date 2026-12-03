import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time
import tempfile
import threading
import unittest
from unittest.mock import patch

from evo_experiments.runtime_lifecycle import (
    ManagedRuntimeLifecycle,
    initialize_runtime_lifecycle,
)


@unittest.skipUnless(sys.platform.startswith("linux") and Path("/proc").is_dir(),
                     "managed runtime ownership currently requires Linux procfs")
class ManagedRuntimeLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        initialize_runtime_lifecycle(self.db)
        self.service = ManagedRuntimeLifecycle(self.db, startup_grace_seconds=0.1)
        self.created = []

    def tearDown(self):
        for runtime_id in self.created:
            record = self.service.get(runtime_id)
            if record and record["status"] not in {"stopped", "failed"}:
                # Cleanup failures must fail the test instead of hiding leaked
                # test-owned processes behind a broad exception handler.
                self.service.stop(runtime_id, grace_seconds=0.1)
        # Drain the fixture-owned observer before closing its shared database.
        self.service.close_health_monitors()
        self.db.close()

    def start_sleep(self, name="test runtime"):
        record = self.service.create(
            name, [sys.executable, "-c", "import time; time.sleep(60)"],
            str(Path.cwd().resolve()), authorized=True,
        )
        self.created.append(record["id"])
        return record

    def test_resource_reservation_is_acquired_before_launch_and_released_after_verified_stop(self):
        events = []
        service = ManagedRuntimeLifecycle(
            self.db,
            startup_grace_seconds=0.1,
            reserve_resources=lambda runtime_id, estimates, profile_id: (
                events.append(("reserve", runtime_id, estimates, profile_id)) or {"reserved": True}
            ),
            release_resources=lambda runtime_id, verified_stopped=False: events.append(
                ("release", runtime_id, verified_stopped)
            ),
        )
        record = service.create(
            "reserved runtime",
            [sys.executable, "-c", "import time; time.sleep(60)"],
            str(Path.cwd().resolve()), authorized=True,
        )
        self.created.append(record["id"])
        self.assertEqual(events, [("reserve", record["id"], None, None)])
        service.stop(record["id"], grace_seconds=0.1)
        service.close_health_monitors()
        self.assertEqual(events[-1], ("release", record["id"], True))

    def test_resource_admission_denial_prevents_runtime_record_and_launch(self):
        service = ManagedRuntimeLifecycle(
            self.db,
            reserve_resources=lambda _runtime_id, _estimates, _profile_id: {
                "reserved": False, "decision": {"reasons": ["insufficient VRAM"]},
            },
        )
        with self.assertRaisesRegex(RuntimeError, "insufficient VRAM"):
            service.create(
                "denied runtime",
                [sys.executable, "-c", "import time; time.sleep(60)"],
                str(Path.cwd().resolve()), authorized=True,
            )
        self.assertEqual(service.list(), [])

    def test_explicit_authorization_is_required(self):
        with self.assertRaises(PermissionError):
            self.service.create("no approval", [sys.executable, "-c", "pass"],
                                str(Path.cwd().resolve()), authorized=False)
        self.assertEqual(self.service.list(), [])

    def test_shells_and_credential_shaped_arguments_are_rejected(self):
        with self.assertRaises(ValueError):
            self.service.create("shell", ["/bin/sh", "-c", "sleep 60"],
                                str(Path.cwd().resolve()), authorized=True)
        with self.assertRaises(ValueError):
            self.service.create("secret", [sys.executable, "-c", "pass", "--api-key=secret"],
                                str(Path.cwd().resolve()), authorized=True)
        self.assertEqual(self.service.list(), [])

    def test_pidfd_group_signal_requires_verified_session_leader(self):
        from evo_experiments.runtime_lifecycle import (
            _executable_identity,
            _open_verified_guardian_pidfd,
            _pidfd_signal_process_group,
            _proc_stat,
        )

        guardian = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
        )
        pidfd = None
        try:
            stat = _proc_stat(guardian.pid)
            device, inode = _executable_identity(guardian.pid)
            record = {
                "guardian_pid": guardian.pid,
                "guardian_start_ticks": stat["start_ticks"],
                "guardian_exe_device": device,
                "guardian_exe_inode": inode,
                "process_group_id": guardian.pid,
            }
            pidfd = _open_verified_guardian_pidfd(record)
            _pidfd_signal_process_group(pidfd, signal.SIGKILL)
            self.assertEqual(guardian.wait(timeout=3), -signal.SIGKILL)
        finally:
            if pidfd is not None:
                os.close(pidfd)
            if guardian.poll() is None:
                guardian.kill()
                guardian.wait(timeout=3)

    def test_pidfd_acquisition_rejects_process_group_leader_in_foreign_session(self):
        from evo_experiments.runtime_lifecycle import (
            _executable_identity,
            _open_verified_guardian_pidfd,
            _proc_stat,
        )

        guardian = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, process_group=0,
        )
        try:
            stat = _proc_stat(guardian.pid)
            device, inode = _executable_identity(guardian.pid)
            record = {
                "guardian_pid": guardian.pid,
                "guardian_start_ticks": stat["start_ticks"],
                "guardian_exe_device": device,
                "guardian_exe_inode": inode,
                "process_group_id": guardian.pid,
            }
            self.assertNotEqual(stat["session"], guardian.pid)
            with self.assertRaisesRegex(RuntimeError, "identity or session"):
                _open_verified_guardian_pidfd(record)
        finally:
            guardian.kill()
            guardian.wait(timeout=3)

    def test_seccomp_prevents_workload_and_descendants_leaving_owned_process_group(self):
        helper = (Path(__file__).resolve().parents[1] /
                  "src" / "evo_experiments" / "runtime_containment.py")
        guardian = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, process_group=0,
        )
        code = (
            "import os,sys\n"
            "for operation in (os.setsid, lambda: os.setpgid(0, 0)):\n"
            " try: operation()\n"
            " except PermissionError: pass\n"
            " else: raise SystemExit(10)\n"
            "pid=os.fork()\n"
            "if pid == 0:\n"
            " try: os.setsid()\n"
            " except PermissionError: pass\n"
            " else: os._exit(11)\n"
            " try: os.setpgid(0, 0)\n"
            " except PermissionError: os._exit(0)\n"
            " os._exit(12)\n"
            "_,status=os.waitpid(pid,0)\n"
            "raise SystemExit(0 if os.WIFEXITED(status) and os.WEXITSTATUS(status)==0 else 13)\n"
        )
        try:
            child = subprocess.Popen(
                [sys.executable, str(helper), "--", sys.executable, "-c", code],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, close_fds=True,
                process_group=guardian.pid,
            )
            _stdout, stderr = child.communicate(timeout=5)
            self.assertEqual(child.returncode, 0, stderr)
        finally:
            try:
                os.killpg(guardian.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            guardian.wait(timeout=3)

    def test_explicit_approval_evidence_is_persisted_with_the_runtime_record(self):
        evidence = {
            "proposal_id": "proposal-approval-test",
            "fingerprint": "a" * 64,
            "approved_at": "2026-12-02T12:00:00+00:00",
            "provenance": {
                "channel": "loopback_ui_proposal_confirmation",
                "method": "single_use_confirmation",
            },
        }
        record = self.service.create(
            "approval evidence runtime",
            [sys.executable, "-c", "import time; time.sleep(60)"],
            str(Path.cwd().resolve()), authorized=True,
            approval_evidence=evidence,
        )
        self.created.append(record["id"])
        self.assertEqual(record["approval_proposal_id"], evidence["proposal_id"])
        self.assertEqual(record["approval_fingerprint"], evidence["fingerprint"])
        self.assertEqual(record["approval_approved_at"], evidence["approved_at"])
        self.assertEqual(record["approval_provenance"], evidence["provenance"])

    def test_malformed_approval_evidence_is_rejected_before_resource_reservation(self):
        reservations = []
        service = ManagedRuntimeLifecycle(
            self.db,
            reserve_resources=lambda *_args: (
                reservations.append("reserved") or {"reserved": True}
            ),
        )
        with self.assertRaisesRegex(ValueError, "approval evidence"):
            service.create(
                "invalid approval",
                [sys.executable, "-c", "pass"],
                str(Path.cwd().resolve()), authorized=True,
                approval_evidence={
                    "proposal_id": "proposal-invalid",
                    "fingerprint": "not-a-sha256",
                    "approved_at": "2026-12-02T12:00:00+00:00",
                    "provenance": {"channel": "test"},
                },
            )
        self.assertEqual(reservations, [])

    def test_managed_runtime_launch_keeps_daemonizing_descendant_in_owned_group(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / "containment-verified"
            code = (
                "import os,pathlib,sys,time\n"
                "for operation in (os.setsid, lambda: os.setpgid(0, 0)):\n"
                " try: operation()\n"
                " except PermissionError: pass\n"
                " else: raise SystemExit(99)\n"
                "pathlib.Path(sys.argv[1]).write_text('contained')\n"
                "time.sleep(60)\n"
            )
            record = self.service.create(
                "contained runtime",
                [sys.executable, "-c", code, str(marker)],
                root, authorized=True,
            )
            self.created.append(record["id"])
            deadline = time.monotonic() + 3
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(marker.exists(), "workload did not confirm both escape syscalls were denied")
            self.assertEqual(marker.read_text(), "contained")
            self.assertEqual(os.getpgid(record["pid"]), record["process_group_id"])
            stopped = self.service.stop(record["id"], grace_seconds=0.1)
            self.assertEqual(stopped["status"], "stopped")

    def test_start_persists_only_bounded_runtime_metadata(self):
        record = self.start_sleep()
        self.assertEqual(record["status"], "running")
        self.assertEqual(record["command"], Path(sys.executable).resolve().name)
        self.assertNotIn("argv", record)
        self.assertIsInstance(record["guardian_start_ticks"], int)
        self.assertIsNotNone(record["process_group_id"])

    def test_recovery_verifies_guardian_then_stops_owned_group(self):
        record = self.start_sleep()
        initialize_runtime_lifecycle(self.db)
        recovered = ManagedRuntimeLifecycle(self.db).recover()
        self.assertEqual(recovered, [{"id": record["id"], "status": "running"}])
        recovered_service = ManagedRuntimeLifecycle(self.db)
        stopped = recovered_service.stop(record["id"], grace_seconds=0.1)
        self.assertEqual(stopped["status"], "stopped")
        original_monitor = self.service._health_monitors[record["id"]][1]
        self.service.stop(record["id"])
        self.assertFalse(original_monitor.is_alive())
        self.assertNotIn(record["id"], self.service._health_monitors)
        with self.assertRaises(ProcessLookupError):
            os.kill(record["process_group_id"], 0)

    def test_startup_recovery_stops_a_persisted_starting_process_group(self):
        record = self.start_sleep("interrupted startup")
        self.service.close_health_monitors()
        self.db.execute(
            "UPDATE managed_runtimes SET status='starting' WHERE id=?",
            (record["id"],),
        )
        self.db.commit()
        initialize_runtime_lifecycle(self.db)
        self.assertEqual(self.service.get(record["id"])["status"], "starting")
        recovered_service = ManagedRuntimeLifecycle(self.db)
        results = recovered_service.recover(include_starting=True)
        self.assertEqual(results, [{"id": record["id"], "status": "stopped"}])
        self.assertEqual(recovered_service.get(record["id"])["status"], "stopped")
        self.service.stop(record["id"])
        with self.assertRaises(ProcessLookupError):
            os.kill(record["process_group_id"], 0)

    def test_supervisor_loss_cleans_group_and_startup_recovery_releases_reservation(self):
        releases = []
        self.service.release_resources = lambda runtime_id, verified_stopped=False: releases.append(
            (runtime_id, verified_stopped)
        )
        record = self.start_sleep("supervisor loss")
        control = self.service._guardian_control_sockets[record["id"]]
        control.close()

        from evo_experiments.runtime_lifecycle import _live_group_members
        deadline = time.monotonic() + 5
        remaining = _live_group_members(record["process_group_id"])
        while remaining != [] and time.monotonic() < deadline:
            time.sleep(0.025)
            remaining = _live_group_members(record["process_group_id"])
        self.assertEqual(remaining, [])

        # Simulate a crash after the runtime row was persisted but before the
        # API could record its terminal transition.
        self.db.execute(
            "UPDATE managed_runtimes SET status='starting' WHERE id=?",
            (record["id"],),
        )
        self.db.commit()
        recovered = ManagedRuntimeLifecycle(self.db)
        results = recovered.recover(include_starting=True)
        self.assertEqual(results, [{"id": record["id"], "status": "stopped"}])
        self.assertEqual(releases, [(record["id"], True)])
        self.service.stop(record["id"])

    def test_startup_recovery_closes_starting_row_without_spawned_guardian(self):
        released = []
        service = ManagedRuntimeLifecycle(
            self.db,
            release_resources=lambda runtime_id, verified_stopped=False: released.append(
                (runtime_id, verified_stopped)
            ),
        )
        runtime_id = "interrupted-before-guardian"
        stamp = "2026-12-03T00:00:00+00:00"
        self.db.execute(
            """INSERT INTO managed_runtimes
               (id,name,argv_json,working_directory,status,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?)""",
            (runtime_id, "interrupted startup", '["/usr/bin/example"]',
             str(Path.cwd().resolve()), "starting", stamp, stamp),
        )
        self.db.commit()

        # Schema initialization must not rewrite this row before startup-only
        # recovery can prove that no guardian or workload was ever persisted.
        initialize_runtime_lifecycle(self.db)
        self.assertEqual(service.get(runtime_id)["status"], "starting")
        results = service.recover(include_starting=True)
        current = service.get(runtime_id)
        self.assertEqual(results, [{"id": runtime_id, "status": "failed"}])
        self.assertEqual(current["status"], "failed")
        self.assertIsNotNone(current["stopped_at"])
        self.assertEqual(released, [(runtime_id, True)])

    def test_uncertain_guardian_fails_closed_without_signalling(self):
        record = self.start_sleep()
        original_guardian_ticks = record["guardian_start_ticks"]
        try:
            self.db.execute(
                "UPDATE managed_runtimes SET guardian_start_ticks=guardian_start_ticks+1 WHERE id=?",
                (record["id"],),
            )
            self.db.commit()
            with self.assertRaisesRegex(RuntimeError, "ownership is uncertain"):
                self.service.stop(record["id"], grace_seconds=0.1)
            self.assertEqual(self.service.get(record["id"])["status"], "recovery_required")
            # The real child remains alive because the altered identity prevented signalling.
            os.kill(record["pid"], 0)
        finally:
            # Restore the exact captured identity, then use the normal verified
            # stop path. This is test cleanup, not a production ownership bypass.
            self.db.execute(
                "UPDATE managed_runtimes SET guardian_start_ticks=? WHERE id=?",
                (original_guardian_ticks, record["id"]),
            )
            self.db.commit()
        stopped = self.service.stop(record["id"], grace_seconds=0.1)
        self.assertEqual(stopped["status"], "stopped")

    def test_concurrent_stop_is_compare_and_set_and_signals_once(self):
        from evo_experiments import runtime_lifecycle as lifecycle_module

        releases = []
        service = ManagedRuntimeLifecycle(
            self.db,
            startup_grace_seconds=0.1,
            reserve_resources=lambda *_args: {"reserved": True},
            release_resources=lambda runtime_id, verified_stopped=False: releases.append(
                (runtime_id, verified_stopped)
            ),
        )
        record = service.create(
            "concurrent stop",
            [sys.executable, "-c", "import time; time.sleep(60)"],
            str(Path.cwd().resolve()), authorized=True,
        )
        self.created.append(record["id"])
        service.close_health_monitors()

        original_verify = lifecycle_module._verify_guardian
        initial_checks = threading.Barrier(2)
        check_lock = threading.Lock()
        check_count = 0

        def synchronized_verify(*args, **kwargs):
            nonlocal check_count
            with check_lock:
                check_count += 1
                current = check_count
            if current <= 2:
                initial_checks.wait(timeout=3)
            return original_verify(*args, **kwargs)

        outcomes = []
        outcome_lock = threading.Lock()

        def stop_runtime():
            try:
                result = service.stop(record["id"], grace_seconds=0.1)
                value = ("stopped", result["status"])
            except Exception as exc:
                value = ("error", str(exc))
            with outcome_lock:
                outcomes.append(value)

        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian",
            side_effect=synchronized_verify,
        ):
            workers = [threading.Thread(target=stop_runtime) for _ in range(2)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=5)
                self.assertFalse(worker.is_alive(), "concurrent stop did not finish")

        self.assertEqual(sum(1 for kind, value in outcomes if kind == "stopped"), 1)
        self.assertEqual(sum(1 for kind, value in outcomes if kind == "error"), 1)
        self.assertTrue(
            any("changed concurrently" in value for kind, value in outcomes if kind == "error"),
            outcomes,
        )
        self.assertEqual(service.get(record["id"])["status"], "stopped")
        self.assertEqual(releases, [(record["id"], True)])
        service.close_health_monitors()

    def test_recovery_cannot_overwrite_concurrent_successful_stop(self):
        from evo_experiments import runtime_lifecycle as lifecycle_module

        record = self.start_sleep("recovery stop race")
        self.service.close_health_monitors()
        self.db.execute(
            "UPDATE managed_runtimes SET status='recovery_required' WHERE id=?",
            (record["id"],),
        )
        self.db.commit()

        scan_entered = threading.Event()
        release_scan = threading.Event()
        original_scan = lifecycle_module._live_group_members
        recovery_results = []
        recovery_errors = []

        def block_recovery_scan(group_id, proc_root="/proc"):
            if threading.current_thread().name == "phase5-recovery-race":
                scan_entered.set()
                if not release_scan.wait(3):
                    raise AssertionError("recovery scan was not released")
                # Model a stale/inconclusive observation after stop has
                # independently verified the group empty.
                return [999999]
            return original_scan(group_id, proc_root)

        def run_recovery():
            try:
                recovery_results.extend(self.service.recover())
            except Exception as exc:
                recovery_errors.append(exc)

        with patch(
            "evo_experiments.runtime_lifecycle._verify_guardian",
            return_value=False,
        ), patch(
            "evo_experiments.runtime_lifecycle._live_group_members",
            side_effect=block_recovery_scan,
        ):
            worker = threading.Thread(
                target=run_recovery, name="phase5-recovery-race"
            )
            worker.start()
            self.assertTrue(
                scan_entered.wait(3),
                "recovery did not reach its process-group observation",
            )
            stopped = self.service.stop(record["id"], grace_seconds=0.1)
            self.assertEqual(stopped["status"], "stopped")
            release_scan.set()
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive(), "recovery thread did not finish")

        self.assertEqual(recovery_errors, [])
        self.assertEqual(
            recovery_results, [{"id": record["id"], "status": "stopped"}]
        )
        self.assertEqual(self.service.get(record["id"])["status"], "stopped")

    def test_stop_terminates_descendants_in_managed_group(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "grandchild.pid"
            code = (
                "import subprocess,sys,time; "
                "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
                "open(sys.argv[1],'w').write(str(child.pid)); time.sleep(60)"
            )
            record = self.service.create(
                "runtime with child", [sys.executable, "-c", code, str(pid_file)],
                directory, authorized=True,
            )
            self.created.append(record["id"])
            deadline = time.monotonic() + 3
            while not pid_file.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(pid_file.exists(), "runtime did not create its child PID file")
            grandchild_pid = int(pid_file.read_text())
            self.service.stop(record["id"], grace_seconds=0.1)
            from evo_experiments.runtime_lifecycle import _live_group_members
            self.assertEqual(_live_group_members(record["process_group_id"]), [])
            from evo_experiments.runtime_lifecycle import _proc_stat
            try:
                grandchild_state = _proc_stat(grandchild_pid)["state"]
            except OSError:
                grandchild_state = None
            self.assertIn(grandchild_state, (None, "Z"))

    def test_live_group_scan_fails_closed_when_proc_entry_is_unreadable(self):
        from evo_experiments.runtime_lifecycle import _live_group_members

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "12345").mkdir()
            with patch("evo_experiments.runtime_lifecycle._proc_stat",
                       side_effect=PermissionError("proc entry unreadable")):
                self.assertIsNone(_live_group_members(12345, proc_root=directory))

    def test_live_group_scan_fails_closed_on_malformed_proc_entry(self):
        from evo_experiments.runtime_lifecycle import _live_group_members

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "12346").mkdir()
            with patch("evo_experiments.runtime_lifecycle._proc_stat",
                       side_effect=ValueError("malformed stat")):
                self.assertIsNone(_live_group_members(12346, proc_root=directory))

    def test_live_group_scan_ignores_process_disappearing_after_proc_listing(self):
        from evo_experiments.runtime_lifecycle import _live_group_members

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "12347").mkdir()
            with patch("evo_experiments.runtime_lifecycle._proc_stat",
                       side_effect=FileNotFoundError("process exited")):
                self.assertEqual(_live_group_members(12347, proc_root=directory), [])

    def test_stop_does_not_claim_success_when_group_members_remain(self):
        record = self.start_sleep()
        with patch("evo_experiments.runtime_lifecycle._live_group_members", return_value=[999999]):
            with self.assertRaisesRegex(RuntimeError, "did not fully terminate"):
                self.service.stop(record["id"], grace_seconds=0.1)
        self.assertEqual(self.service.get(record["id"])["status"], "recovery_required")
        # The real managed group was still sent SIGKILL; only the postcondition
        # observation was fault-injected to exercise fail-closed status handling.
        from evo_experiments.runtime_lifecycle import _live_group_members
        self.assertEqual(_live_group_members(record["process_group_id"]), [])
        # stop() already reaped its Popen handles; the real process group is
        # now verified empty. The recovery_required status above was caused
        # solely by the deliberately falsified observation, so mark this
        # test record terminal rather than asking tearDown to signal a guardian
        # that has already exited. Production recovery/ownership rules remain
        # unchanged.
        self.db.execute(
            """UPDATE managed_runtimes
               SET status='stopped', stopped_at=updated_at
               WHERE id=? AND status='recovery_required'""",
            (record["id"],),
        )
        self.db.commit()
        self.assertEqual(self.service.get(record["id"])["status"], "stopped")

    def test_stop_retains_resource_reservation_when_group_scan_is_incomplete(self):
        released = []
        service = ManagedRuntimeLifecycle(
            self.db,
            startup_grace_seconds=0.1,
            reserve_resources=lambda rid, estimates, profile_id: {"reserved": True},
            release_resources=lambda rid, verified_stopped=False: released.append(
                (rid, verified_stopped)
            ),
        )
        record = service.create(
            "incomplete scan runtime",
            [sys.executable, "-c", "import time; time.sleep(60)"],
            str(Path.cwd().resolve()), authorized=True,
        )
        self.created.append(record["id"])
        with patch("evo_experiments.runtime_lifecycle._live_group_members", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "did not fully terminate"):
                service.stop(record["id"], grace_seconds=0.1)
        self.assertEqual(service.get(record["id"])["status"], "recovery_required")
        self.assertEqual(released, [])
        # The process group was actually terminated; only the ownership scan
        # was made inconclusive. Avoid a second stop attempt in tearDown.
        from evo_experiments.runtime_lifecycle import _live_group_members
        self.assertEqual(_live_group_members(record["process_group_id"]), [])
        self.db.execute(
            """UPDATE managed_runtimes
               SET status='stopped', stopped_at=updated_at
               WHERE id=? AND status='recovery_required'""",
            (record["id"],),
        )
        self.db.commit()
        service.close_health_monitors()

    def test_unrelated_process_group_is_not_stopped(self):
        unrelated = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
        )
        try:
            record = self.start_sleep()
            self.service.stop(record["id"], grace_seconds=0.1)
            self.assertIsNone(unrelated.poll())
        finally:
            unrelated.terminate()
            unrelated.wait(timeout=3)

    def test_loopback_readiness_probe_marks_runtime_ready(self):
        import socket
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "llama-server"
            executable.write_text(
                "#!" + sys.executable + "\n"
                "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
                "import sys\n"
                "class Handler(BaseHTTPRequestHandler):\n"
                " def do_GET(self):\n"
                "  self.send_response(200 if self.path == '/health' else 404)\n"
                "  self.end_headers()\n"
                "  self.wfile.write(b'ok')\n"
                " def log_message(self, *args): pass\n"
                "HTTPServer(('127.0.0.1', int(sys.argv[4])), Handler).serve_forever()\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            record = self.service.create(
                "readiness checked",
                [str(executable), "--host", "127.0.0.1", "--port", str(port)],
                directory, authorized=True,
                readiness_probe={"type": "llama_cpp_http", "port": port},
            )
            self.created.append(record["id"])
            self.assertEqual(record["status"], "running")
            self.assertEqual(record["readiness_status"], "ready")
            self.assertEqual(record["readiness_probe"], {"type": "llama_cpp_http", "port": port})
            self.assertIsNotNone(record["readiness_checked_at"])
            self.service.stop(record["id"], grace_seconds=0.1)

    def test_readiness_probe_rejects_non_loopback_or_mismatched_launch_arguments(self):
        from evo_experiments.runtime_lifecycle import _validate_readiness_probe
        valid = ["/usr/bin/llama-server", "--host", "127.0.0.1", "--port", "19000"]
        self.assertEqual(
            _validate_readiness_probe(valid, {"type": "llama_cpp_http", "port": 19000}),
            {"type": "llama_cpp_http", "port": 19000},
        )
        for command in (
            ["/usr/bin/llama-server", "--host", "0.0.0.0", "--port", "19000"],
            ["/usr/bin/llama-server", "--host", "127.0.0.1", "--port", "19001"],
            ["/usr/bin/other-server", "--host", "127.0.0.1", "--port", "19000"],
        ):
            with self.assertRaises(ValueError):
                _validate_readiness_probe(command, {"type": "llama_cpp_http", "port": 19000})

    def test_readiness_probe_deadline_is_bounded(self):
        import socket
        from evo_experiments.runtime_lifecycle import _wait_for_readiness
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with (
            patch("evo_experiments.runtime_lifecycle._verify_guardian", return_value=True),
            patch("evo_experiments.runtime_lifecycle._verify_runtime_process", return_value=True),
        ):
            started = time.monotonic()
            with self.assertRaisesRegex(RuntimeError, "60-second deadline"):
                _wait_for_readiness(
                    {"type": "llama_cpp_http", "port": port}, {},
                    timeout_seconds=1.0, attempt_timeout_seconds=0.1,
                    retry_interval_seconds=0.05,
                )
            self.assertLess(time.monotonic() - started, 2.0)

    def test_startup_failure_cannot_overwrite_concurrent_successful_stop(self):
        from evo_experiments import runtime_lifecycle as lifecycle_module

        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "llama-server"
            executable.write_text(
                "#!" + sys.executable + "\\n"
                "import time\\n"
                "time.sleep(60)\\n",
                encoding="utf-8",
            )
            executable.chmod(0o755)

            readiness_entered = threading.Event()
            release_readiness = threading.Event()
            errors = []
            release_events = []

            service = ManagedRuntimeLifecycle(
                self.db,
                startup_grace_seconds=0.1,
                reserve_resources=lambda *_args: {"reserved": True},
                release_resources=lambda runtime_id, verified_stopped=False: (
                    release_events.append((runtime_id, verified_stopped))
                ),
            )
            original_scan = lifecycle_module._live_group_members

            def blocked_readiness(*_args, **_kwargs):
                readiness_entered.set()
                if not release_readiness.wait(3):
                    raise AssertionError("readiness failure was not released")
                raise RuntimeError("injected readiness failure")

            def scan_with_stale_failure(group_id, proc_root="/proc"):
                if threading.current_thread().name == "phase5-startup-race":
                    # Model an inconclusive stale observation after stop has
                    # independently verified and committed terminal cleanup.
                    return None
                return original_scan(group_id, proc_root)

            def create_runtime():
                try:
                    service.create(
                        "startup/stop race",
                        [str(executable), "--host", "127.0.0.1", "--port", "19000"],
                        directory,
                        authorized=True,
                        resource_estimates={
                            "estimated_vram_mib": 512,
                            "estimated_ram_mib": 512,
                        },
                        readiness_probe={"type": "llama_cpp_http", "port": 19000},
                    )
                except Exception as exc:
                    errors.append(exc)

            with (
                patch("evo_experiments.runtime_lifecycle._wait_for_readiness",
                      side_effect=blocked_readiness),
                patch("evo_experiments.runtime_lifecycle._live_group_members",
                      side_effect=scan_with_stale_failure),
            ):
                worker = threading.Thread(
                    target=create_runtime, name="phase5-startup-race"
                )
                worker.start()
                self.assertTrue(
                    readiness_entered.wait(3),
                    "startup did not reach its bounded readiness phase",
                )
                record = service.list()[0]
                self.assertEqual(record["status"], "starting")

                stopped = service.stop(record["id"], grace_seconds=0.1)
                self.assertEqual(stopped["status"], "stopped")
                release_readiness.set()
                worker.join(timeout=5)
                self.assertFalse(worker.is_alive(), "startup cleanup did not finish")

            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], RuntimeError)
            final = service.get(record["id"])
            self.assertEqual(final["status"], "stopped")
            self.assertIsNotNone(final["stopped_at"])
            self.assertTrue(release_events)
            self.assertTrue(all(verified for _runtime_id, verified in release_events))
            self.created.append(record["id"])
            service.close_health_monitors()

    def test_early_exit_is_recorded_as_failed(self):
        with self.assertRaisesRegex(RuntimeError, "exited before startup"):
            self.service.create(
                "short lived", [sys.executable, "-c", "raise SystemExit(7)"],
                str(Path.cwd().resolve()), authorized=True,
            )
        self.assertEqual(self.service.list()[0]["status"], "failed")

    def test_early_exit_does_not_use_numeric_group_signaling(self):
        from evo_experiments import runtime_lifecycle as lifecycle_module

        from evo_experiments import runtime_lifecycle as lifecycle_module
        original_pidfd_signal = lifecycle_module._pidfd_signal_process_group
        with patch(
            "evo_experiments.runtime_lifecycle._pidfd_signal_process_group",
            side_effect=original_pidfd_signal,
        ) as pidfd_signal, patch(
            "evo_experiments.runtime_lifecycle.os.killpg"
        ) as numeric_signal:
            with self.assertRaisesRegex(RuntimeError, "exited before startup"):
                self.service.create(
                    "short lived", [sys.executable, "-c", "raise SystemExit(7)"],
                    str(Path.cwd().resolve()), authorized=True,
                )
        self.assertEqual(self.service.list()[0]["status"], "failed")
        self.assertTrue(pidfd_signal.called)
        numeric_signal.assert_not_called()

    def test_failed_insert_after_reservation_releases_resources_and_keeps_no_record(self):
        release_events = []
        insert_failures = []

        def failing_insert(sql, params):
            if sql.strip().upper().startswith("INSERT") and "managed_runtimes" in sql:
                insert_failures.append(params[0])  # capture runtime_id
                raise sqlite3.OperationalError("disk full")
            return self.db.execute(sql, params)

        class DBWrapper:
            def execute(self, sql, params):
                return failing_insert(sql, params)
            def commit(self):
                self.db.commit()

        db_wrapper = DBWrapper()
        db_wrapper.db = self.db

        service = ManagedRuntimeLifecycle(
            db_wrapper,
            startup_grace_seconds=0.1,
            reserve_resources=lambda rid, est, pid: {"reserved": True},
            release_resources=lambda rid, verified_stopped=False: release_events.append((rid, verified_stopped)),
        )

        with self.assertRaisesRegex(sqlite3.OperationalError, "disk full"):
            service.create(
                "insert fail", [sys.executable, "-c", "import time; time.sleep(60)"],
                str(Path.cwd().resolve()), authorized=True,
            )

        self.assertEqual(len(insert_failures), 1)
        failed_runtime_id = insert_failures[0]
        self.assertEqual(service.list(), [])
        self.assertEqual(release_events, [(failed_runtime_id, True)])

    def test_failed_insert_release_failure_retains_reservation_and_raises_original(self):
        release_events = []
        insert_failures = []

        def failing_insert(sql, params):
            if sql.strip().upper().startswith("INSERT") and "managed_runtimes" in sql:
                insert_failures.append(params[0])
                raise sqlite3.OperationalError("disk full")
            return self.db.execute(sql, params)

        def failing_release(rid, verified_stopped=False):
            release_events.append((rid, verified_stopped))
            raise RuntimeError("release backend down")

        class DBWrapper:
            def execute(self, sql, params):
                return failing_insert(sql, params)
            def commit(self):
                self.db.commit()

        db_wrapper = DBWrapper()
        db_wrapper.db = self.db

        service = ManagedRuntimeLifecycle(
            db_wrapper,
            startup_grace_seconds=0.1,
            reserve_resources=lambda rid, est, pid: {"reserved": True},
            release_resources=failing_release,
        )

        with self.assertRaisesRegex(sqlite3.OperationalError, "disk full"):
            service.create(
                "insert fail", [sys.executable, "-c", "import time; time.sleep(60)"],
                str(Path.cwd().resolve()), authorized=True,
            )

        self.assertEqual(len(insert_failures), 1)
        failed_runtime_id = insert_failures[0]
        self.assertEqual(service.list(), [])
        self.assertEqual(release_events, [(failed_runtime_id, True)])


    def test_guardian_identity_is_durable_before_start_message(self):
        from evo_experiments import runtime_lifecycle as lifecycle_module
        from evo_experiments.runtime_guardian import TYPE_START

        events = []
        original_send = lifecycle_module._send_packet

        def observing_send(sock, payload, fd=None):
            if payload.get("type") == TYPE_START:
                row = self.db.execute(
                    "SELECT guardian_pid,guardian_start_ticks,process_group_id "
                    "FROM managed_runtimes ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertIsInstance(row["guardian_pid"], int)
                self.assertIsInstance(row["guardian_start_ticks"], int)
                self.assertEqual(row["process_group_id"], row["guardian_pid"])
                events.append("durable-before-start")
            return original_send(sock, payload, fd)

        with patch.object(lifecycle_module, "_send_packet", side_effect=observing_send):
            record = self.service.create(
                "durable guardian", [sys.executable, "-c", "import time; time.sleep(60)"],
                str(Path.cwd().resolve()), authorized=True,
            )
        self.created.append(record["id"])
        self.assertEqual(events, ["durable-before-start"])
        self.service.stop(record["id"], grace_seconds=0.1)

    def test_keyboard_interrupt_before_start_cleans_up_durable_guardian(self):
        from evo_experiments.runtime_guardian import TYPE_START
        from evo_experiments import runtime_lifecycle as lifecycle_module
        original_send = lifecycle_module._send_packet

        def interrupt_start(sock, payload, fd=None):
            if payload.get("type") == TYPE_START:
                raise KeyboardInterrupt()
            return original_send(sock, payload, fd)

        with patch.object(lifecycle_module, "_send_packet", side_effect=interrupt_start):
            with self.assertRaises(KeyboardInterrupt):
                self.service.create(
                    "interrupted startup",
                    [sys.executable, "-c", "import time; time.sleep(60)"],
                    str(Path.cwd().resolve()), authorized=True,
                )
        record = self.service.list()[0]
        self.assertEqual(record["status"], "failed")
        self.assertIsInstance(record["guardian_pid"], int)
        from evo_experiments.runtime_lifecycle import _live_group_members
        self.assertEqual(_live_group_members(record["process_group_id"]), [])

    def test_guardian_is_launched_as_a_dedicated_session_leader(self):
        captured = []
        original_popen = subprocess.Popen

        def capture_guardian(*args, **kwargs):
            captured.append((args[0], kwargs.copy()))
            return original_popen(*args, **kwargs)

        service = ManagedRuntimeLifecycle(self.db, popen=capture_guardian)
        record = service.create(
            "persistent guardian", [sys.executable, "-c", "import time; time.sleep(60)"],
            str(Path.cwd().resolve()), authorized=True,
        )
        self.created.append(record["id"])
        command, kwargs = captured[0]
        self.assertTrue(command[1].endswith("runtime_guardian.py"))
        self.assertTrue(kwargs.get("start_new_session"))
        self.assertIn("pass_fds", kwargs)
        service.stop(record["id"], grace_seconds=0.1)

    def test_close_health_monitors_waits_for_inflight_database_check(self):
        from evo_experiments import runtime_lifecycle as lifecycle_module

        record = self.start_sleep()
        entered = threading.Event()
        release = threading.Event()
        close_finished = threading.Event()
        original_verify = lifecycle_module._verify_guardian

        def blocked_verify(*args, **kwargs):
            entered.set()
            if not release.wait(3):
                raise AssertionError("test did not release blocked health check")
            return original_verify(*args, **kwargs)

        lifecycle_module._verify_guardian = blocked_verify
        closer = None
        try:
            self.assertTrue(entered.wait(3), "health monitor did not enter identity verification")

            def close_observers():
                self.service.close_health_monitors()
                close_finished.set()

            closer = threading.Thread(target=close_observers)
            closer.start()
            self.assertFalse(
                close_finished.wait(0.1),
                "observer shutdown returned while a health check was still in flight",
            )
            release.set()
            closer.join(3)
            self.assertFalse(closer.is_alive(), "observer shutdown did not drain the health check")
            self.assertTrue(close_finished.is_set())
            self.assertEqual(self.service.get(record["id"])["status"], "running")
        finally:
            release.set()
            if closer is not None:
                closer.join(3)
            lifecycle_module._verify_guardian = original_verify

    def test_naturally_exited_health_monitor_remains_registered_until_drained(self):
        record = self.start_sleep()
        stop_event, monitor = self.service._health_monitors[record["id"]]
        self.service.check_runtime_health = lambda _runtime_id: None

        monitor.join(timeout=3)

        self.assertFalse(monitor.is_alive(), "health monitor did not exit naturally")
        self.assertIn(
            record["id"], self.service._health_monitors,
            "naturally exited monitor handle must remain registered for shutdown join",
        )
        self.service.close_health_monitors()
        self.assertEqual(self.service._health_monitors, {})
        self.assertTrue(stop_event.is_set())
        self.assertEqual(self.service.get(record["id"])["status"], "running")

    def test_shutdown_drains_observers_from_every_service_sharing_connection(self):
        record = self.start_sleep()
        monitor = self.service._health_monitors[record["id"]][1]
        second_service = ManagedRuntimeLifecycle(self.db)

        second_service.close_health_monitors()

        self.assertFalse(monitor.is_alive())
        self.assertEqual(self.service._health_monitors, {})
        self.assertEqual(self.service.get(record["id"])["status"], "running")

    def test_close_health_monitors_drains_threads_without_stopping_runtime(self):
        record = self.start_sleep()
        monitor = self.service._health_monitors[record["id"]][1]
        self.assertTrue(monitor.is_alive())

        self.service.close_health_monitors()

        self.assertFalse(monitor.is_alive())
        self.assertEqual(self.service._health_monitors, {})
        self.assertEqual(self.service.get(record["id"])["status"], "running")
        # Shutdown of the API observer must not stop the separately-owned runtime.
        os.kill(record["pid"], 0)
        self.service.close_health_monitors()
        self.service.stop(record["id"], grace_seconds=0.1)

    def test_health_monitor_cannot_restart_after_service_shutdown(self):
        record = self.start_sleep()
        self.service.close_health_monitors()
        self.service._start_health_monitor(record["id"])
        self.assertEqual(self.service._health_monitors, {})
        self.assertEqual(self.service.get(record["id"])["status"], "running")
        self.service.stop(record["id"], grace_seconds=0.1)

    def test_unexpected_runtime_exit_is_detected_and_reservation_is_retained(self):
        releases = []
        service = ManagedRuntimeLifecycle(
            self.db, startup_grace_seconds=0.1,
            health_check_interval_seconds=0.05,
            reserve_resources=lambda *_args: {"reserved": True},
            release_resources=lambda runtime_id, verified_stopped=False: releases.append(
                (runtime_id, verified_stopped)),
        )
        record = service.create(
            "short-lived runtime",
            [sys.executable, "-c", "import time; time.sleep(0.35); raise SystemExit(7)"],
            str(Path.cwd().resolve()), authorized=True,
        )
        self.created.append(record["id"])
        deadline = time.monotonic() + 3
        current = service.get(record["id"])
        while current["status"] == "running" and time.monotonic() < deadline:
            time.sleep(0.025)
            current = service.get(record["id"])
        self.assertEqual(current["status"], "recovery_required")
        self.assertIn("Runtime process exited", current["error"])
        self.assertIn("resource reservation remains held", current["error"])
        self.assertEqual(releases, [])
        stopped = service.stop(record["id"], grace_seconds=0.1)
        self.assertEqual(stopped["status"], "stopped")
        self.assertEqual(releases, [(record["id"], True)])
        service.close_health_monitors()


    def test_unexpected_guardian_death_uses_retained_pidfd_to_clean_group(self):
        releases = []
        self.service.reserve_resources = lambda *_args: {"reserved": True}
        self.service.release_resources = lambda runtime_id, verified_stopped=False: releases.append(
            (runtime_id, verified_stopped)
        )
        record = self.start_sleep("guardian loss")
        guardian = self.service._guardians[record["id"]]
        guardian.kill()
        guardian.wait(timeout=3)
        deadline = time.monotonic() + 3
        current = self.service.get(record["id"])
        while current["status"] == "running" and time.monotonic() < deadline:
            time.sleep(0.025)
            current = self.service.get(record["id"])
        self.assertEqual(current["status"], "stopped")
        self.assertEqual(releases, [(record["id"], True)])
        from evo_experiments.runtime_lifecycle import _live_group_members
        self.assertEqual(_live_group_members(record["process_group_id"]), [])


if __name__ == "__main__":
    unittest.main()
