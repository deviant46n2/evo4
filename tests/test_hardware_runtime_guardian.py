import json
import os
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

GUARDIAN = Path(__file__).resolve().parent.parent / "src" / "evo_experiments" / "runtime_guardian.py"
CONTAINMENT = Path(__file__).resolve().parent.parent / "src" / "evo_experiments" / "runtime_containment.py"

AF_UNIX = socket.AF_UNIX
SOCK_SEQPACKET = socket.SOCK_SEQPACKET

TYPE_PIDFD_TRANSFER = 1
TYPE_READY = 2
TYPE_START = 3
PROTOCOL_VERSION = 1


def _spawn_guardian(guard_fd, start_new_session=True):
    kwargs = dict(
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        pass_fds=(guard_fd,),
    )
    if start_new_session:
        kwargs["start_new_session"] = True
    return subprocess.Popen(
        [sys.executable, str(GUARDIAN), str(guard_fd)], **kwargs
    )


def _send_packet_with_fd(sock, payload, fds):
    data = json.dumps(payload).encode("utf-8")
    anc = []
    if fds:
        anc.append(
            (socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i" * len(fds), *fds))
        )
    sock.sendmsg([data], anc)


def _recv_packet(sock, max_size=65536):
    data, ancdata, _flags, _addr = sock.recvmsg(max_size, socket.CMSG_SPACE(4 * 16))
    fds = []
    for level, ctype, cdata in ancdata:
        if level == socket.SOL_SOCKET and ctype == socket.SCM_RIGHTS:
            count = len(cdata) // 4
            fds.extend(struct.unpack("i" * count, cdata[: count * 4]))
    return data, fds


def _close(sock):
    if sock is None:
        return
    try:
        sock.close()
    except OSError:
        pass


@unittest.skipUnless(
    sys.platform.startswith("linux")
    and os.path.isdir("/proc")
    and hasattr(os, "pidfd_open")
    and hasattr(signal, "pidfd_send_signal"),
    "pidfd guardian requires Linux procfs and signal.pidfd_send_signal",
)
class RuntimeGuardianTests(unittest.TestCase):
    def tearDown(self):
        # Best-effort: never leave a test-owned guardian or workload behind.
        for proc in getattr(self, "_spawned", []):
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1)
                except Exception:
                    try:
                        proc.kill()
                    except OSError:
                        pass
        self._spawned = []

    def _track(self, proc):
        getattr(self, "_spawned", []).append(proc)
        return proc

    def test_guardian_requires_session_leader(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        # Not a session leader: must fail closed before touching the protocol.
        guardian = self._track(_spawn_guardian(guard_fd, start_new_session=False))
        guard_end.close()
        _close(sup_end)
        rc = guardian.wait(timeout=5)
        self.assertEqual(rc, 3)

    def test_rejects_first_message_without_descriptor(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()
        try:
            _send_packet_with_fd(
                sup_end, {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION}, []
            )
        finally:
            _close(sup_end)
        rc = guardian.wait(timeout=5)
        self.assertNotEqual(rc, 0)

    def test_rejects_single_non_pidfd_descriptor(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guardian = self._track(_spawn_guardian(guard_end.fileno()))
        guard_end.close()
        read_fd, write_fd = os.pipe()
        try:
            _send_packet_with_fd(
                sup_end,
                {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION},
                [read_fd],
            )
        finally:
            _close(sup_end)
            for fd in (read_fd, write_fd):
                try:
                    os.close(fd)
                except OSError:
                    pass
        self.assertNotEqual(guardian.wait(timeout=5), 0)

    def test_rejects_first_message_with_extra_descriptors(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()
        r1, w1 = os.pipe()
        r2, w2 = os.pipe()
        try:
            _send_packet_with_fd(
                sup_end,
                {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION},
                [r1, r2],
            )
        finally:
            _close(sup_end)
            for fd in (r1, w1, r2, w2):
                try:
                    os.close(fd)
                except OSError:
                    pass
        rc = guardian.wait(timeout=5)
        self.assertNotEqual(rc, 0)

    def test_rejects_unsupported_version(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()
        sup_pidfd = os.pidfd_open(os.getpid(), 0)
        try:
            _send_packet_with_fd(
                sup_end,
                {"type": TYPE_PIDFD_TRANSFER, "version": 99},
                [sup_pidfd],
            )
        finally:
            _close(sup_end)
            try:
                os.close(sup_pidfd)
            except OSError:
                pass
        rc = guardian.wait(timeout=5)
        self.assertNotEqual(rc, 0)

    def test_rejects_malformed_json(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()
        sup_pidfd = os.pidfd_open(os.getpid(), 0)
        try:
            sup_end.sendmsg([b"not-json"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", sup_pidfd))])
        finally:
            _close(sup_end)
            try:
                os.close(sup_pidfd)
            except OSError:
                pass
        rc = guardian.wait(timeout=5)
        self.assertNotEqual(rc, 0)

    def test_rejects_unknown_message_type(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()
        sup_pidfd = os.pidfd_open(os.getpid(), 0)
        try:
            _send_packet_with_fd(
                sup_end, {"type": 99, "version": PROTOCOL_VERSION}, [sup_pidfd]
            )
        finally:
            _close(sup_end)
            try:
                os.close(sup_pidfd)
            except OSError:
                pass
        rc = guardian.wait(timeout=5)
        self.assertNotEqual(rc, 0)

    def test_rejects_oversized_message(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()
        sup_pidfd = os.pidfd_open(os.getpid(), 0)
        try:
            data = b"x" * 70000
            anc = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", sup_pidfd))]
            sup_end.sendmsg([data], anc)
        finally:
            _close(sup_end)
            try:
                os.close(sup_pidfd)
            except OSError:
                pass
        rc = guardian.wait(timeout=5)
        self.assertNotEqual(rc, 0)

    def test_supervisor_process_death_is_detected_by_transferred_pidfd(self):
        from evo_experiments.runtime_lifecycle import _live_group_members

        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        release_read, release_write = os.pipe()
        result_path = os.path.join(
            tempfile.gettempdir(), "evo_guardian_supervisor_%d" % os.getpid()
        )
        try:
            os.remove(result_path)
        except OSError:
            pass
        supervisor_code = (
            "import json,os,socket,struct,subprocess,sys;"
            "sup_fd=int(sys.argv[1]);guard_fd=int(sys.argv[2]);"
            "release_fd=int(sys.argv[3]);out=sys.argv[4];"
            "sup=socket.socket(fileno=sup_fd);"
            "guardian=subprocess.Popen([sys.executable,sys.argv[5],str(guard_fd)],"
            "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,"
            "close_fds=True,pass_fds=(guard_fd,),start_new_session=True);"
            "os.close(guard_fd);"
            "pidfd=os.pidfd_open(os.getpid(),0);"
            "sup.sendmsg([json.dumps({'type':1,'version':1}).encode()],"
            "[(socket.SOL_SOCKET,socket.SCM_RIGHTS,struct.pack('i',pidfd))]);"
            "os.close(pidfd);"
            "ready=json.loads(sup.recv(65536));"
            "assert ready['type']==2;"
            "sup.send(json.dumps({'type':3,'version':1,'argv':[sys.executable,'-c',"
            "'import time; time.sleep(30)'],'cwd':os.getcwd()}).encode());"
            "started=json.loads(sup.recv(65536));"
            "assert started['type']==4;"
            "open(out,'w').write(str(guardian.pid)+' '+str(started['pid']));"
            "os.read(release_fd,1);"
            "os._exit(0)"
        )
        supervisor = subprocess.Popen(
            [
                sys.executable, "-c", supervisor_code,
                str(sup_end.fileno()), str(guard_end.fileno()),
                str(release_read), result_path, str(GUARDIAN),
            ],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            pass_fds=(sup_end.fileno(), guard_end.fileno(), release_read),
        )
        guard_end.close()
        os.close(release_read)
        guardian_pidfd = None
        try:
            deadline = time.monotonic() + 5
            result_values = []
            while len(result_values) != 2 and time.monotonic() < deadline:
                try:
                    result_values = list(map(int, Path(result_path).read_text().split()))
                except (OSError, ValueError):
                    result_values = []
                if len(result_values) != 2:
                    time.sleep(0.02)
            self.assertEqual(len(result_values), 2, "supervisor did not complete guardian handshake")
            guardian_pid, workload_pid = result_values
            guardian_pidfd = os.pidfd_open(guardian_pid, 0)
            os.write(release_write, b"x")
            os.close(release_write)
            release_write = -1
            self.assertEqual(supervisor.wait(timeout=5), 0)

            deadline = time.monotonic() + 5
            remaining = _live_group_members(guardian_pid)
            while remaining != [] and time.monotonic() < deadline:
                time.sleep(0.025)
                remaining = _live_group_members(guardian_pid)
            self.assertEqual(remaining, [])
            try:
                raw_stat = Path("/proc/%d/stat" % workload_pid).read_text()
                workload_state = raw_stat[raw_stat.rfind(")") + 2:].split()[0]
            except OSError:
                workload_state = None
            self.assertIn(workload_state, (None, "Z"))
        finally:
            if release_write >= 0:
                try:
                    os.close(release_write)
                except OSError:
                    pass
            if guardian_pidfd is not None:
                try:
                    remaining = _live_group_members(guardian_pid)
                    if remaining is None or remaining:
                        signal.pidfd_send_signal(guardian_pidfd, signal.SIGKILL, None, 4)
                except (OSError, ProcessLookupError):
                    pass
                os.close(guardian_pidfd)
            _close(sup_end)
            try:
                os.remove(result_path)
            except OSError:
                pass
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait(timeout=3)

    def test_supervisor_loss_before_start_terminates_guardian(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guardian = self._track(_spawn_guardian(guard_end.fileno()))
        guard_end.close()
        sup_pidfd = os.pidfd_open(os.getpid(), 0)
        try:
            _send_packet_with_fd(
                sup_end,
                {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION},
                [sup_pidfd],
            )
            data, _fds = _recv_packet(sup_end)
            self.assertEqual(json.loads(data.decode("utf-8"))["type"], TYPE_READY)
        finally:
            os.close(sup_pidfd)
            _close(sup_end)
        # The guardian must monitor supervisor death while waiting for START.
        self.assertEqual(guardian.wait(timeout=5), -9)

    def test_group_signal_failure_never_falls_back_to_direct_child_termination(self):
        from unittest.mock import patch
        from evo_experiments.runtime_guardian import _on_supervisor_loss

        left, right = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        workload = object()
        try:
            with patch("evo_experiments.runtime_guardian._group_kill",
                       return_value=OSError("pidfd group signaling unavailable")), \
                 patch("evo_experiments.runtime_guardian.os.kill") as numeric_signal, \
                 patch("evo_experiments.runtime_guardian.signal.pause",
                       side_effect=RuntimeError("guardian retained")):
                with self.assertRaisesRegex(RuntimeError, "guardian retained"):
                    _on_supervisor_loss(None, None, right, workload)
                numeric_signal.assert_not_called()
        finally:
            _close(left)
            _close(right)

    def test_rejects_truncated_ancillary_data(self):
        left, right = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        read_fds = []
        write_fds = []
        try:
            for _ in range(20):
                rfd, wfd = os.pipe()
                read_fds.append(rfd)
                write_fds.append(wfd)
            _send_packet_with_fd(
                left,
                {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION},
                read_fds,
            )
            from evo_experiments.runtime_guardian import ProtocolError, _recv_packet
            with self.assertRaises(ProtocolError):
                _recv_packet(right)
        finally:
            _close(left)
            _close(right)
            for fd in read_fds + write_fds:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def test_sigterm_reaches_workload_but_keeps_guardian_as_group_anchor(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guardian = self._track(_spawn_guardian(guard_end.fileno()))
        guard_end.close()
        supervisor_pidfd = os.pidfd_open(os.getpid(), 0)
        guardian_pidfd = None
        try:
            _send_packet_with_fd(
                sup_end,
                {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION},
                [supervisor_pidfd],
            )
            data, _fds = _recv_packet(sup_end)
            self.assertEqual(json.loads(data.decode("utf-8"))["type"], TYPE_READY)
            _send_packet(
                sup_end,
                {
                    "type": TYPE_START,
                    "version": PROTOCOL_VERSION,
                    "argv": [sys.executable, "-c", "import time; time.sleep(30)"],
                    "cwd": str(Path.cwd().resolve()),
                },
            )
            data, _fds = _recv_packet(sup_end)
            started = json.loads(data.decode("utf-8"))
            child_pid = int(started["pid"])
            guardian_pidfd = os.pidfd_open(guardian.pid, 0)
            signal.pidfd_send_signal(guardian_pidfd, signal.SIGTERM, None, 4)

            deadline = time.monotonic() + 3
            child_state = None
            while time.monotonic() < deadline:
                try:
                    raw = Path("/proc").joinpath(str(child_pid), "stat").read_text()
                    child_state = raw[raw.rfind(")") + 2:].split()[0]
                except OSError:
                    child_state = None
                if child_state in (None, "Z"):
                    break
                time.sleep(0.02)
            self.assertIn(child_state, (None, "Z"))
            self.assertIsNone(guardian.poll(), "SIGTERM must not remove the pidfd group anchor")

            signal.pidfd_send_signal(guardian_pidfd, signal.SIGKILL, None, 4)
            self.assertEqual(guardian.wait(timeout=5), -9)
        finally:
            for fd in (supervisor_pidfd, guardian_pidfd):
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
            _close(sup_end)
            if guardian.poll() is None:
                guardian.kill()
                guardian.wait(timeout=3)

    def test_workload_runs_in_guardian_session_and_dies_on_supervisor_loss(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()

        try:
            sup_pidfd = os.pidfd_open(os.getpid(), 0)
            try:
                _send_packet_with_fd(
                    sup_end,
                    {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION},
                    [sup_pidfd],
                )
                # READY
                data, _fds = _recv_packet(sup_end)
                ready = json.loads(data.decode("utf-8"))
                self.assertEqual(ready["type"], TYPE_READY)
                self.assertEqual(ready["version"], PROTOCOL_VERSION)

                # START: approved argv + cwd.
                workload_cmd = [sys.executable, "-c", "import time; time.sleep(30)"]
                _send_packet(
                    sup_end,
                    {
                        "type": TYPE_START,
                        "version": PROTOCOL_VERSION,
                        "argv": workload_cmd,
                        "cwd": str(Path.cwd().resolve()),
                    },
                )
                # STARTED
                data, _fds = _recv_packet(sup_end)
                started = json.loads(data.decode("utf-8"))
                self.assertEqual(started["type"], 4)
                self.assertEqual(started["version"], PROTOCOL_VERSION)
                child_pid = int(started["pid"])
                start_ticks = int(started["start_ticks"])
                self.assertGreater(child_pid, 0)
                self.assertGreaterEqual(start_ticks, 0)

                # Guardian, workload share the guardian's PGID/SID.
                self.assertEqual(os.getpgid(guardian.pid), guardian.pid)
                self.assertEqual(os.getsid(guardian.pid), guardian.pid)
                self.assertEqual(os.getpgid(child_pid), guardian.pid)
                self.assertEqual(os.getsid(child_pid), guardian.pid)

                # Workload is alive before supervisor loss.
                self.assertTrue(os.path.exists("/proc/%d" % child_pid))

                # Supervisor loss: close the control channel (EOF) and drop the
                # pidfd reference held by this process.
            finally:
                try:
                    os.close(sup_pidfd)
                except OSError:
                    pass
            _close(sup_end)

            # Guardian reaps; workload and guardian-owned descendants die with
            # the group. The guardian group-kills itself on supervisor loss, so
            # it is terminated by signal rather than exiting cleanly.
            rc = guardian.wait(timeout=5)
            self.assertEqual(rc, -9)

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if not os.path.exists("/proc/%d" % child_pid):
                    break
                time.sleep(0.05)
            self.assertFalse(os.path.exists("/proc/%d" % child_pid))
        finally:
            _close(sup_end)
            if guardian.poll() is None:
                guardian.kill()
                guardian.wait(timeout=3)

    def test_supervisor_death_terminates_workload_and_descendants(self):
        sup_end, guard_end = socket.socketpair(AF_UNIX, SOCK_SEQPACKET)
        guard_fd = guard_end.fileno()
        guardian = self._track(_spawn_guardian(guard_fd))
        guard_end.close()

        grandchild_path = os.path.join(tempfile.gettempdir(), "evo_guardian_gc_%d" % os.getpid())
        try:
            if os.path.exists(grandchild_path):
                os.remove(grandchild_path)
            workload_code = (
                "import subprocess,sys,time;"
                "gc=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']);"
                "open(sys.argv[1],'w').write(str(gc.pid));"
                "time.sleep(30)"
            )
            workload_cmd = [sys.executable, "-c", workload_code, grandchild_path]

            sup_pidfd = os.pidfd_open(os.getpid(), 0)
            try:
                _send_packet_with_fd(
                    sup_end,
                    {"type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION},
                    [sup_pidfd],
                )
                data, _fds = _recv_packet(sup_end)
                self.assertEqual(json.loads(data.decode("utf-8"))["type"], TYPE_READY)
                _send_packet(
                    sup_end,
                    {
                        "type": TYPE_START,
                        "version": PROTOCOL_VERSION,
                        "argv": workload_cmd,
                        "cwd": str(Path.cwd().resolve()),
                    },
                )
                data, _fds = _recv_packet(sup_end)
                started = json.loads(data.decode("utf-8"))
                child_pid = int(started["pid"])
                self.assertGreater(child_pid, 0)
                self.assertEqual(os.getpgid(child_pid), guardian.pid)
                self.assertEqual(os.getsid(child_pid), guardian.pid)

                # Wait for the workload to report its grandchild.
                deadline = time.monotonic() + 5.0
                grandchild_pid = None
                while time.monotonic() < deadline:
                    try:
                        with open(grandchild_path, "r") as handle:
                            grandchild_pid = int(handle.read().strip() or "0")
                    except OSError:
                        grandchild_pid = None
                    if grandchild_pid:
                        break
                    time.sleep(0.05)
                self.assertIsNotNone(grandchild_pid)
                self.assertGreater(grandchild_pid, 0)
                self.assertEqual(os.getpgid(grandchild_pid), guardian.pid)
                self.assertEqual(os.getsid(grandchild_pid), guardian.pid)

                # Both workload and grandchild are alive before supervisor loss.
                self.assertTrue(os.path.exists("/proc/%d" % child_pid))
                self.assertTrue(os.path.exists("/proc/%d" % grandchild_pid))
            finally:
                try:
                    os.close(sup_pidfd)
                except OSError:
                    pass
            _close(sup_end)

            # Supervisor is gone: guardian group-kills via self pidfd. It is
            # terminated by signal rather than exiting cleanly.
            rc = guardian.wait(timeout=5)
            self.assertEqual(rc, -9)

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                wl_gone = not os.path.exists("/proc/%d" % child_pid)
                gc_gone = not os.path.exists("/proc/%d" % grandchild_pid)
                if wl_gone and gc_gone:
                    break
                time.sleep(0.05)
            self.assertFalse(os.path.exists("/proc/%d" % child_pid))
            self.assertFalse(os.path.exists("/proc/%d" % grandchild_pid))
        finally:
            _close(sup_end)
            try:
                os.remove(grandchild_path)
            except OSError:
                pass
            if guardian.poll() is None:
                guardian.kill()
                guardian.wait(timeout=3)


def _send_packet(sock, payload):
    data = json.dumps(payload).encode("utf-8")
    sock.sendmsg([data])


if __name__ == "__main__":
    unittest.main()
