"""pidfd guardian for managed runtime workloads.

Standalone experiment entrypoint (no lifecycle integration yet). A future
caller launches it with ``start_new_session=True`` and an inherited Unix
``SOCK_SEQPACKET`` control-socket file descriptor.

The guardian is the session leader (PID == PGID == SID). It receives exactly
one supervisor pidfd over ``SCM_RIGHTS``, acknowledges with READY, waits for a
bounded JSON START message carrying approved argv and working directory, then
launches exactly one workload through the existing ``runtime_containment.py``
wrapper, inheriting the guardian's session/process group.

The guardian polls the transferred supervisor pidfd and the control channel.
Supervisor pidfd readability or control-channel EOF means supervisor loss; the
guardian then kills its whole process group using its own pidfd and
``signal.pidfd_send_signal(self_pidfd, SIGKILL, None, 4)`` (flag value 4,
PIDFD_SIGNAL_PROCESS_GROUP). No killpg(), numeric-PID signaling, or fallback.

All received descriptors are closed on every exit path. Message sizes are
bounded and all input is validated. argv and environment secrets are never
logged.
"""
import json
import os
import selectors
import signal
import socket
import struct
import subprocess
import sys
from pathlib import Path

PROTOCOL_VERSION = 1
MAX_MESSAGE_SIZE = 65536
MAX_ARGV_ENTRIES = 64
MAX_ARGV_LEN = 4096
MAX_CWD_LEN = 4096

TYPE_PIDFD_TRANSFER = 1
TYPE_READY = 2
TYPE_START = 3
TYPE_STARTED = 4
TYPE_ERROR = 5

KNOWN_TYPES = frozenset({
    TYPE_PIDFD_TRANSFER,
    TYPE_READY,
    TYPE_START,
    TYPE_STARTED,
    TYPE_ERROR,
})

# The seccomp containment wrapper lives next to this module.
CONTAINMENT = Path(__file__).resolve().with_name("runtime_containment.py")
PROC_ROOT = "/proc"


class ProtocolError(Exception):
    """Raised for malformed or protocol-violating messages."""

    def __init__(self, code, message=""):
        super().__init__(message)
        self.code = code
        self.message = message[:200]


def _pidfd_target_pid(fd):
    """Read the target PID from Linux pidfd fdinfo; reject ordinary descriptors."""
    try:
        with open(f"/proc/self/fdinfo/{int(fd)}", "r", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("Pid:"):
                    value = int(line.split(":", 1)[1].strip())
                    return value if value > 0 else None
    except (OSError, ValueError):
        return None
    return None


def _retain_guardian_on_sigterm(_signum, _frame):
    """Keep the guardian alive; exec resets this caught handler for workloads."""
    return None


def _proc_start_ticks(pid, proc_root=PROC_ROOT):
    """Return /proc/<pid>/stat starttime clock ticks for pid."""
    with open(os.path.join(proc_root, str(pid), "stat"), "r") as handle:
        raw = handle.read()
    close = raw.rfind(")")
    if close < 0:
        raise ValueError("malformed proc stat")
    fields = raw[close + 2:].split()
    # After the comm field, starttime is field 22 overall (index 19 here).
    if len(fields) < 20:
        raise ValueError("incomplete proc stat")
    return int(fields[19])


def _close_fds(fds):
    """Close every descriptor received with SCM_RIGHTS."""
    for fd in fds:
        _close_fd(fd)


def _recv_packet(sock, max_size=MAX_MESSAGE_SIZE):
    """Receive one bounded packet; reject truncation without leaking FDs."""
    data, ancdata, flags, _addr = sock.recvmsg(
        max_size, socket.CMSG_SPACE(struct.calcsize("i") * 16)
    )
    fds = []
    for level, ctype, cdata in ancdata:
        if level == socket.SOL_SOCKET and ctype == socket.SCM_RIGHTS:
            usable = len(cdata) - (len(cdata) % struct.calcsize("i"))
            if usable:
                fds.extend(struct.unpack("i" * (usable // struct.calcsize("i")),
                                         cdata[:usable]))
    if flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC):
        _close_fds(fds)
        raise ProtocolError("truncated_packet")
    if len(data) > max_size:
        _close_fds(fds)
        raise ProtocolError("message_size")
    return data, fds


def _send_packet(sock, payload, fd=None):
    """Send one JSON packet, optionally attaching one fd via SCM_RIGHTS."""
    data = json.dumps(payload).encode("utf-8")
    if len(data) > MAX_MESSAGE_SIZE:
        raise ProtocolError("message_size", "message exceeds bound")
    anc = []
    if fd is not None:
        anc.append((socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", fd)))
    sock.sendmsg([data], anc)


def _send_error(sock, code, message=""):
    try:
        _send_packet(sock, {
            "type": TYPE_ERROR,
            "version": PROTOCOL_VERSION,
            "code": code,
            "message": message,
        })
    except OSError:
        pass


def _decode_message(data):
    """Decode and validate a protocol message envelope."""
    try:
        msg = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ProtocolError("malformed_message")
    if not isinstance(msg, dict):
        raise ProtocolError("message_must_be_object")
    mtype = msg.get("type")
    version = msg.get("version")
    if isinstance(mtype, bool) or not isinstance(mtype, int) or mtype not in KNOWN_TYPES:
        raise ProtocolError("unknown_message_type")
    if isinstance(version, bool) or not isinstance(version, int) or version != PROTOCOL_VERSION:
        raise ProtocolError("unsupported_version")
    return msg


def _group_kill(self_pidfd):
    """SIGKILL the guardian's own process group via its pidfd (flag 4).

    Returns None when the signal is dispatched (the group, including the
    guardian, is being killed), or the exception when it fails so the caller
    can fail closed instead of silently orphaning the workload.
    """
    try:
        signal.pidfd_send_signal(self_pidfd, signal.SIGKILL, None, 4)
    except AttributeError as exc:
        return exc
    except OSError as exc:
        return exc
    return None


def _terminate_process(proc):
    if proc is None:
        return
    if proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass
        try:
            proc.wait(timeout=1)
        except Exception:
            try:
                proc.kill()
            except OSError:
                pass
            try:
                proc.wait(timeout=1)
            except Exception:
                pass


def _close_fd(fd):
    if fd is None:
        return
    try:
        os.close(fd)
    except OSError:
        pass


def _close_socket(sock):
    if sock is None:
        return
    try:
        sock.close()
    except OSError:
        pass


def _on_supervisor_loss(self_pidfd, sup_pidfd, sock, workload):
    """Handle supervisor loss: group-kill via self pidfd, fail closed on error."""
    err = _group_kill(self_pidfd)
    if err is not None:
        # No safe fallback exists: a direct-child signal could leave
        # descendants running, and numeric-PID/killpg fallbacks are forbidden.
        # Keep the guardian alive as the process-group anchor and retain the
        # workload rather than exiting and silently orphaning the tree.
        _send_error(sock, "group_signal_failed", repr(err))
        _close_fd(sup_pidfd)
        _close_socket(sock)
        while True:
            signal.pause()
    # Successful group signaling includes this guardian and every contained
    # descendant. Do not issue a second, weaker direct-child termination.
    _close_fd(sup_pidfd)
    _close_fd(self_pidfd)
    _close_socket(sock)
    return 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        return 2
    try:
        control_fd = int(argv[0])
    except ValueError:
        return 2

    pid = os.getpid()
    pgid = os.getpgid(pid)
    sid = os.getsid(pid)
    # The guardian must be a session leader; a future caller uses
    # start_new_session=True to establish this.
    if not (pid == pgid == sid):
        return 3

    # Normal stop sends SIGTERM to the complete group, then SIGKILL after
    # the grace period. Keep the guardian alive through that interval so its
    # pidfd remains a valid group-signal anchor for stragglers.
    signal.signal(signal.SIGTERM, _retain_guardian_on_sigterm)

    self_pidfd = None
    sup_pidfd = None
    sock = None
    workload = None
    try:
        self_pidfd = os.pidfd_open(pid, 0)
        sock = socket.fromfd(control_fd, socket.AF_UNIX, socket.SOCK_SEQPACKET)

        # First message: exactly one supervisor pidfd via SCM_RIGHTS.
        try:
            data, fds = _recv_packet(sock)
        except ProtocolError as exc:
            _send_error(sock, exc.code, exc.message)
            return 4
        if len(fds) != 1:
            _close_fds(fds)
            _send_error(sock, "descriptor_count", "expected exactly one supervisor pidfd")
            return 4
        try:
            transfer = _decode_message(data)
            if transfer["type"] != TYPE_PIDFD_TRANSFER:
                raise ProtocolError("unexpected_message", "expected supervisor pidfd transfer")
            if _pidfd_target_pid(fds[0]) != os.getppid():
                raise ProtocolError(
                    "invalid_supervisor_pidfd",
                    "descriptor is not a pidfd for the guardian's parent",
                )
        except ProtocolError as exc:
            _close_fds(fds)
            _send_error(sock, exc.code, exc.message)
            return 4
        sup_pidfd = fds[0]

        # Acknowledge readiness before the supervisor sends START.
        _send_packet(sock, {"type": TYPE_READY, "version": PROTOCOL_VERSION})

        # Wait for START while also observing supervisor death. A dead
        # supervisor must never leave an unarmed guardian blocked forever.
        start_selector = selectors.DefaultSelector()
        start_selector.register(sup_pidfd, selectors.EVENT_READ)
        start_selector.register(sock, selectors.EVENT_READ)
        while True:
            events = start_selector.select()
            if any(key.fileobj == sup_pidfd for key, _ in events):
                return _on_supervisor_loss(self_pidfd, sup_pidfd, sock, workload)
            if any(key.fileobj == sock for key, _ in events):
                break
        start_selector.close()

        # Bounded START message: approved argv and working directory only.
        try:
            data, fds = _recv_packet(sock)
        except ProtocolError as exc:
            _send_error(sock, exc.code, exc.message)
            return 4
        if fds:
            _close_fds(fds)
            _send_error(sock, "descriptor_count", "START must carry no descriptors")
            return 4
        try:
            start = _decode_message(data)
        except ProtocolError as exc:
            _send_error(sock, exc.code, exc.message)
            return 4
        if start["type"] != TYPE_START:
            _send_error(sock, "unexpected_message", "expected START")
            return 4
        argv_list = start.get("argv")
        cwd = start.get("cwd")
        if not isinstance(argv_list, list) or not argv_list:
            _send_error(sock, "invalid_payload", "argv must be a non-empty list")
            return 4
        if len(argv_list) > MAX_ARGV_ENTRIES:
            _send_error(sock, "invalid_payload", "argv too long")
            return 4
        for arg in argv_list:
            if not isinstance(arg, str) or not arg or len(arg) > MAX_ARGV_LEN:
                _send_error(sock, "invalid_payload", "argv entries must be non-empty bounded strings")
                return 4
        if not isinstance(cwd, str) or not cwd or len(cwd) > MAX_CWD_LEN:
            _send_error(sock, "invalid_payload", "cwd must be a non-empty bounded string")
            return 4

        # Launch exactly one workload through the containment wrapper.
        # Inherit the guardian's session/process group: do not use process_group,
        # start_new_session, preexec_fn, or shell execution for the workload.
        workload = subprocess.Popen(
            [sys.executable, str(CONTAINMENT), "--", *argv_list],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        try:
            start_ticks = _proc_start_ticks(workload.pid)
        except OSError:
            start_ticks = -1
        _send_packet(sock, {
            "type": TYPE_STARTED,
            "version": PROTOCOL_VERSION,
            "pid": workload.pid,
            "start_ticks": start_ticks,
        })

        # Monitor both the supervisor pidfd and the control channel.
        sel = selectors.DefaultSelector()
        sel.register(sup_pidfd, selectors.EVENT_READ)
        sel.register(sock, selectors.EVENT_READ)
        while True:
            for key, _ in sel.select():
                if key.fileobj is sup_pidfd:
                    return _on_supervisor_loss(self_pidfd, sup_pidfd, sock, workload)
                try:
                    chunk = sock.recv(MAX_MESSAGE_SIZE)
                except OSError:
                    chunk = b""
                if not chunk:
                    # Control-channel EOF => supervisor loss.
                    return _on_supervisor_loss(self_pidfd, sup_pidfd, sock, workload)
    finally:
        # Once a workload has been launched, every abnormal guardian exit must
        # clean the entire group. Direct-child termination is insufficient:
        # descendants may already have been forked.
        if workload is not None:
            err = _group_kill(self_pidfd)
            if err is not None:
                _send_error(sock, "group_signal_failed", repr(err))
                _close_fd(sup_pidfd)
                _close_socket(sock)
                while True:
                    signal.pause()
        _close_fd(sup_pidfd)
        _close_fd(self_pidfd)
        _close_socket(sock)


if __name__ == "__main__":
    sys.exit(main())
