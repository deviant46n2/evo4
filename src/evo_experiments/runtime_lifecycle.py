"""Explicitly authorized, Evo-owned long-running process lifecycle.

This module is intentionally separate from finite workload execution. A guardian
process owns a dedicated process group so ownership can be re-verified after an
Evo restart. Managed workloads are launched through a fail-closed seccomp wrapper
that denies setsid/setpgid, keeping descendants inside that owned group. This is
process-tree containment, not a general filesystem/network sandbox.
"""
from datetime import datetime, timezone
import hashlib
import http.client
import json
import logging
import os
from pathlib import Path
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
import weakref

from .runtime_guardian import (
    PROTOCOL_VERSION, TYPE_PIDFD_TRANSFER, TYPE_READY, TYPE_START, TYPE_STARTED,
    _close_fds, _decode_message, _recv_packet, _send_packet,
)

from evo_experiments.monitor import sample_nvidia_smi
from evo_experiments.resource_measurements import (
    ResourceMeasurementCollector,
    attribute_gpu_processes_to_group,
    attribute_process_group_pss,
    summarize_resource_samples,
)

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS managed_runtimes (
 id TEXT PRIMARY KEY,
 name TEXT NOT NULL,
 argv_json TEXT NOT NULL,
 working_directory TEXT NOT NULL,
 status TEXT NOT NULL,
 pid INTEGER,
 process_start_ticks INTEGER,
 process_group_id INTEGER,
 guardian_pid INTEGER,
 guardian_start_ticks INTEGER,
 guardian_exe_device INTEGER,
 guardian_exe_inode INTEGER,
 created_at TEXT NOT NULL,
 started_at TEXT,
 updated_at TEXT NOT NULL,
 stopped_at TEXT,
 error TEXT NOT NULL DEFAULT '',
 approval_proposal_id TEXT,
 approval_fingerprint TEXT,
 approval_approved_at TEXT,
 approval_provenance_json TEXT NOT NULL DEFAULT '{}',
  readiness_probe_json TEXT NOT NULL DEFAULT '{}',
  readiness_status TEXT NOT NULL DEFAULT 'not_configured',
  readiness_checked_at TEXT,
  resource_measurements_json TEXT NOT NULL DEFAULT '{}'
)
"""
TERMINAL = {"stopped", "failed"}
ACTIVE = {"starting", "running", "stopping", "recovery_required"}
_SENSITIVE_ARG_MARKERS = ("token", "secret", "password", "passwd", "api-key", "apikey", "credential")

# A database connection can be shared by several lifecycle-service instances
# (for example, API recovery and a test-owned controller). Shutdown must drain
# every observer using that connection, not merely the instance receiving the
# shutdown callback.
_LIFECYCLE_REGISTRY_LOCK = threading.Lock()
_LIFECYCLE_SERVICES_BY_CONNECTION = {}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _proc_stat(pid, proc_root="/proc"):
    """Return Linux proc stat identity fields without parsing the comm field."""
    raw = (Path(proc_root) / str(int(pid)) / "stat").read_text(encoding="ascii")
    close = raw.rfind(")")
    if close < 0:
        raise ValueError("malformed proc stat")
    fields = raw[close + 2:].split()
    if len(fields) < 20:
        raise ValueError("incomplete proc stat")
    return {
        "state": fields[0],
        "ppid": int(fields[1]),
        "pgrp": int(fields[2]),
        "session": int(fields[3]),
        "start_ticks": int(fields[19]),
    }


def _executable_identity(pid, proc_root="/proc"):
    info = os.stat(Path(proc_root) / str(int(pid)) / "exe")
    return int(info.st_dev), int(info.st_ino)


def _guardian_identity(pid, proc_root="/proc"):
    stat = _proc_stat(pid, proc_root)
    device, inode = _executable_identity(pid, proc_root)
    if (stat["state"] == "Z" or stat["pgrp"] != int(pid)
            or stat["session"] != int(pid)):
        raise ValueError("guardian process group/session identity mismatch")
    return {
        "guardian_pid": int(pid),
        "guardian_start_ticks": stat["start_ticks"],
        "guardian_exe_device": device,
        "guardian_exe_inode": inode,
    }


def _verify_runtime_process(record, proc_root="/proc"):
    try:
        stat = _proc_stat(record["pid"], proc_root)
        group_id = int(record["process_group_id"])
        start_ticks = int(record["process_start_ticks"])
    except (OSError, ValueError, TypeError, KeyError):
        return False
    return (stat["state"] != "Z" and stat["pgrp"] == group_id
            and stat["session"] == int(record["guardian_pid"])
            and stat["start_ticks"] == start_ticks)


def _open_verified_guardian_pidfd(record, proc_root="/proc"):
    """Open a pidfd only after proving the persisted guardian identity and session."""
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        raise RuntimeError("Linux pidfd process-group signaling is unavailable")
    try:
        pid = int(record["guardian_pid"])
        expected_ticks = int(record["guardian_start_ticks"])
        expected_device = int(record["guardian_exe_device"])
        expected_inode = int(record["guardian_exe_inode"])
        expected_group = int(record["process_group_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("persisted guardian identity is incomplete") from exc
    if pid <= 0 or expected_group != pid:
        raise RuntimeError("persisted guardian process-group identity is invalid")
    try:
        pidfd = os.pidfd_open(pid, 0)
    except OSError as exc:
        raise RuntimeError("guardian pidfd could not be acquired") from exc
    try:
        stat = _proc_stat(pid, proc_root)
        device, inode = _executable_identity(pid, proc_root)
        if (stat["state"] == "Z" or stat["pgrp"] != pid
                or stat["session"] != pid
                or stat["start_ticks"] != expected_ticks
                or device != expected_device or inode != expected_inode):
            raise RuntimeError("guardian identity or session could not be verified")
        return pidfd
    except BaseException:
        try:
            os.close(pidfd)
        except OSError:
            pass
        raise


def _pidfd_signal_process_group(pidfd, sig):
    """Signal the pidfd-anchored process group; never fall back to numeric IDs."""
    if not hasattr(signal, "pidfd_send_signal"):
        raise RuntimeError("signal.pidfd_send_signal is unavailable")
    signal.pidfd_send_signal(pidfd, sig, None, 4)


def _verify_guardian(record, proc_root="/proc"):
    try:
        current = _guardian_identity(record["guardian_pid"], proc_root)
    except (OSError, ValueError, TypeError):
        return False
    try:
        if int(record["process_group_id"]) != int(record["guardian_pid"]):
            return False
    except (TypeError, ValueError, KeyError):
        return False
    return all(current.get(key) == record.get(key) for key in (
        "guardian_pid", "guardian_start_ticks",
        "guardian_exe_device", "guardian_exe_inode",
    ))


def verify_runtime_process_identity(record, proc_root="/proc"):
    """Public read-only check of a managed runtime's persisted process identity."""
    return _verify_runtime_process(record, proc_root)


def verify_guardian_identity(record, proc_root="/proc"):
    """Public read-only check of the guardian executable and process-group identity."""
    return _verify_guardian(record, proc_root)


def _live_group_members(group_id, proc_root="/proc"):
    """Return non-zombie PIDs still present in a dedicated managed process group."""
    members = []
    try:
        entries = list(Path(proc_root).iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            stat = _proc_stat(int(entry.name), proc_root)
        except FileNotFoundError:
            # A process can exit after the directory listing but before stat is read.
            continue
        except (OSError, ValueError, TypeError):
            # Permission failures and malformed proc entries make the scan
            # inconclusive. Never interpret an unreadable PID as an empty group.
            return None
        if stat["pgrp"] == int(group_id) and stat["state"] != "Z":
            members.append(int(entry.name))
    return members


def _validate_readiness_probe(command, probe):
    """Accept only the supported llama.cpp loopback /health contract."""
    if probe is None:
        return None
    if not isinstance(probe, dict) or set(probe) != {"type", "port"}:
        raise ValueError("readiness probe must contain only type and port")
    port = probe.get("port")
    if probe.get("type") != "llama_cpp_http" or not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ValueError("readiness probe must be llama_cpp_http with a valid TCP port")
    if Path(command[0]).name != "llama-server":
        raise ValueError("llama.cpp HTTP readiness is supported only for the llama-server executable")
    def option_values(flag):
        values = []
        for index, item in enumerate(command[1:]):
            if item == flag:
                if index + 2 >= len(command):
                    raise ValueError("readiness probe launch option is missing its value: " + flag)
                values.append(command[index + 2])
            elif item.startswith(flag + "="):
                values.append(item[len(flag) + 1:])
        return values
    if option_values("--host") != ["127.0.0.1"] or option_values("--port") != [str(port)]:
        raise ValueError("readiness probe requires exactly one --host 127.0.0.1 and matching --port in the approved argv")
    return {"type": "llama_cpp_http", "port": port}


def _wait_for_readiness(probe, record, proc_root="/proc",
                        timeout_seconds=60.0, attempt_timeout_seconds=1.0,
                        retry_interval_seconds=0.25):
    """Probe only the configured loopback llama.cpp health endpoint."""
    if probe is None:
        return None
    deadline = time.monotonic() + max(1.0, min(float(timeout_seconds), 60.0))
    last_status = "no response"
    while time.monotonic() < deadline:
        if not _verify_guardian(record, proc_root) or not _verify_runtime_process(record, proc_root):
            raise RuntimeError("runtime ownership or process identity became unverifiable during readiness probing")
        connection = http.client.HTTPConnection(
            "127.0.0.1", int(probe["port"]),
            timeout=max(0.1, min(float(attempt_timeout_seconds), 1.0)),
        )
        try:
            connection.request("GET", "/health", headers={"Accept": "application/json"})
            response = connection.getresponse()
            body = response.read(4097)
            if len(body) > 4096:
                last_status = "response exceeded 4 KiB"
            elif response.status == 200:
                if not _verify_guardian(record, proc_root) or not _verify_runtime_process(record, proc_root):
                    raise RuntimeError("runtime identity became unverifiable after readiness response")
                return _now()
            else:
                last_status = "HTTP " + str(response.status)
        except (OSError, http.client.HTTPException, TimeoutError) as exc:
            last_status = type(exc).__name__
        finally:
            connection.close()
        time.sleep(min(retry_interval_seconds, max(0.0, deadline - time.monotonic())))
    raise RuntimeError("runtime did not become ready before the 60-second deadline (" + last_status + ")")


def _safe_argv(argv):
    if not isinstance(argv, (list, tuple)) or not 1 <= len(argv) <= 128:
        raise ValueError("argv must contain 1-128 arguments")
    values = []
    for index, item in enumerate(argv):
        if not isinstance(item, str) or not item or len(item) > 4096 or "\x00" in item:
            raise ValueError("argv entries must be non-empty strings of at most 4096 characters")
        if index and any(marker in item.casefold() for marker in _SENSITIVE_ARG_MARKERS):
            raise ValueError("credential-shaped command-line arguments are not permitted")
        values.append(item)
    executable = Path(values[0]).expanduser()
    if not executable.is_absolute() or not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("runtime executable must be an existing absolute executable path")
    if executable.name.casefold() in {"sh", "bash", "zsh", "fish", "dash", "ash", "cmd", "powershell"}:
        raise ValueError("shell interpreters cannot be launched as managed runtimes")
    return [str(executable.resolve()), *values[1:]]

def normalize_runtime_argv(argv):
    """Public boundary for validating and canonicalizing a managed runtime argv."""
    return _safe_argv(argv)


def _safe_environment():
    # Do not pass credentials or arbitrary application secrets to long-lived children.
    result = {}
    for key in ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "CUDA_VISIBLE_DEVICES",
                "LD_LIBRARY_PATH", "XDG_RUNTIME_DIR"):
        value = os.environ.get(key)
        if value is not None:
            result[key] = value
    return result


def _sample_runtime_resources(connection, lock, runtime_id, proc_root="/proc"):
    """Sample host telemetry and attribute process metrics only across verified identity."""
    with lock:
        row = connection.execute(
            "SELECT * FROM managed_runtimes WHERE id=?", (runtime_id,)
        ).fetchone()
    if row is None:
        raise ValueError("runtime not found")
    record = dict(row)
    process_group_id = record.get("process_group_id")

    def identity_status():
        if not _verify_guardian(record, proc_root):
            return "guardian_identity_unverified"
        if not _verify_runtime_process(record, proc_root):
            return "runtime_identity_unverified"
        return None

    sample = sample_nvidia_smi()
    initial_identity_error = identity_status()
    if initial_identity_error is not None:
        sample["execution_gpu_attribution_status"] = initial_identity_error
        sample["execution_gpu_process_count"] = None
        sample["execution_gpu_memory_used_mib"] = None
        sample["execution_process_memory_status"] = initial_identity_error
        sample["execution_process_memory_used_mib"] = None
        sample["execution_process_count"] = None
        return sample

    gpu_processes = sample.get("gpu_processes") or []
    gpu_attribution = attribute_gpu_processes_to_group(
        gpu_processes, process_group_id, proc_root=proc_root,
        probe_available=sample.get("gpu_processes_available") is True,
    )
    ps = attribute_process_group_pss(process_group_id, proc_root=proc_root)

    # A guardian can disappear while procfs/NVIDIA telemetry is being read. A
    # reused PGID must never inherit attribution from the old runtime.
    final_identity_error = identity_status()
    if final_identity_error is not None:
        sample["execution_gpu_attribution_status"] = final_identity_error
        sample["execution_gpu_process_count"] = None
        sample["execution_gpu_memory_used_mib"] = None
        sample["execution_process_memory_status"] = final_identity_error
        sample["execution_process_memory_used_mib"] = None
        sample["execution_process_count"] = None
        return sample

    sample["execution_gpu_attribution_status"] = gpu_attribution["status"]
    sample["execution_gpu_process_count"] = gpu_attribution["process_count"]
    sample["execution_gpu_memory_used_mib"] = gpu_attribution["memory_used_mib"]
    sample["execution_process_memory_status"] = ps["status"]
    sample["execution_process_memory_used_mib"] = ps["memory_used_mib"]
    sample["execution_process_count"] = ps["process_count"]
    return sample

def sample_runtime_resources(connection, lock, runtime_id, proc_root="/proc"):
    """Public sampler for host telemetry plus verified Evo-owned process-group attribution."""
    return _sample_runtime_resources(connection, lock, runtime_id, proc_root=proc_root)


def save_runtime_measurements(connection, lock, runtime_id, measurements):
    """Persist one bounded runtime measurement summary.

    Only bounded summaries are stored; raw process lists, argv, and environment
    values are never persisted.
    """
    import json as _json
    if not isinstance(measurements, dict):
        raise ValueError("resource measurements must be an object")
    with lock:
        cursor = connection.execute(
            "UPDATE managed_runtimes SET resource_measurements_json=? WHERE id=?",
            (_json.dumps(measurements, ensure_ascii=False, allow_nan=False), runtime_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("Managed runtime not found")
        connection.commit()
        row = connection.execute(
            "SELECT * FROM managed_runtimes WHERE id=?", (runtime_id,)
        ).fetchone()
        return dict(row) if row else None


def initialize_runtime_lifecycle(connection):
    connection.execute(TABLE_SQL)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(managed_runtimes)")}
    if "process_start_ticks" not in columns:
        connection.execute("ALTER TABLE managed_runtimes ADD COLUMN process_start_ticks INTEGER")
    for column, definition in (
        ("approval_proposal_id", "TEXT"),
        ("approval_fingerprint", "TEXT"),
        ("approval_approved_at", "TEXT"),
        ("approval_provenance_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("readiness_probe_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("readiness_status", "TEXT NOT NULL DEFAULT 'not_configured'"),
        ("readiness_checked_at", "TEXT"),
        ("resource_measurements_json", "TEXT NOT NULL DEFAULT '{}'"),
    ):
        if column not in columns:
            connection.execute(
                "ALTER TABLE managed_runtimes ADD COLUMN " + column + " " + definition
            )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_managed_runtimes_status ON managed_runtimes(status, updated_at)"
    )
    # A process may have survived an Evo restart. Never assume it is stopped;
    # recovery verifies the persistent guardian identity before allowing control.
    connection.execute(
        """UPDATE managed_runtimes SET status='recovery_required',updated_at=?,error=?
           WHERE status IN ('running','stopping')""",
        (_now(), "Evo restarted; guardian ownership must be re-verified."),
    )
    # Preserve 'starting' so the API's startup-only recovery can distinguish
    # pre-guardian rows from launches with durable guardian identity. Converting
    # them here would bypass recover(include_starting=True) and strand guardians
    # or reservations from interrupted launches.
    connection.commit()


def _decode(row):
    item = dict(row)
    item["command"] = Path(json.loads(item.pop("argv_json"))[0]).name
    try:
        item["readiness_probe"] = json.loads(item.pop("readiness_probe_json", "{}") or "{}")
    except (ValueError, TypeError):
        item["readiness_probe"] = {}
    try:
        item["approval_provenance"] = json.loads(
            item.pop("approval_provenance_json", "{}") or "{}"
        )
    except (ValueError, TypeError):
        item["approval_provenance"] = {}
    try:
        item["resource_measurements"] = json.loads(
            item.pop("resource_measurements_json", "{}") or "{}"
        )
    except (ValueError, TypeError):
        item["resource_measurements"] = {}
    # Do not return full argv: it can disclose local paths or operational details.
    return item


class ManagedRuntimeLifecycle:
    """Owns persistent long-running child process groups on Linux."""

    def __init__(self, connection, lock=None, popen=subprocess.Popen,
                 proc_root="/proc", startup_grace_seconds=0.25,
                 reserve_resources=None, release_resources=None,
                 health_check_interval_seconds=0.25):
        self.connection = connection
        self.lock = lock or threading.RLock()
        self.popen = popen
        self.proc_root = proc_root
        self.startup_grace_seconds = max(0.05, min(float(startup_grace_seconds), 2.0))
        self.health_check_interval_seconds = max(
            0.05, min(float(health_check_interval_seconds), 5.0))
        self.reserve_resources = reserve_resources
        # Recovery services sharing one live DB connection must retain the
        # resource-release integration owned by the existing lifecycle service.
        # Otherwise a replacement service can mark a runtime stopped while
        # silently leaving its external reservation behind.
        with _LIFECYCLE_REGISTRY_LOCK:
            prior_services = list(
                _LIFECYCLE_SERVICES_BY_CONNECTION.get(id(connection), ())
            )
        if release_resources is None:
            release_resources = next(
                (service.release_resources for service in prior_services
                 if service.release_resources is not None),
                None,
            )
        self.release_resources = release_resources
        self._guardians = {}
        self._guardian_pidfds = {}
        self._guardian_pidfd_identities = {}
        self._guardian_control_sockets = {}
        self._health_monitors = {}
        self._health_monitor_lock = threading.RLock()
        self._health_monitors_closed = False
        self._measurement_collectors = {}
        self._measurement_lock = threading.RLock()
        with _LIFECYCLE_REGISTRY_LOCK:
            key = id(self.connection)
            services = _LIFECYCLE_SERVICES_BY_CONNECTION.get(key)
            if services is None or not list(services):
                services = weakref.WeakSet()
                _LIFECYCLE_SERVICES_BY_CONNECTION[key] = services
            services.add(self)

    def check_runtime_health(self, runtime_id):
        """Verify ownership and clean a lost guardian only through its retained pidfd."""
        with self._health_monitor_lock:
            if self._health_monitors_closed:
                return None
            with self.lock:
                row = self.connection.execute(
                    "SELECT * FROM managed_runtimes WHERE id=?", (runtime_id,)
                ).fetchone()
            if row is None or row["status"] != "running":
                return None
            record = dict(row)
            guardian_valid = _verify_guardian(record, self.proc_root)
            if guardian_valid and record["id"] not in self._guardian_pidfds:
                try:
                    self._guardian_pidfds[record["id"]] = _open_verified_guardian_pidfd(
                        record, self.proc_root
                    )
                    self._guardian_pidfd_identities[record["id"]] = {
                        key: record[key] for key in (
                            "guardian_pid", "guardian_start_ticks",
                            "guardian_exe_device", "guardian_exe_inode",
                            "process_group_id",
                        )
                    }
                except (OSError, RuntimeError, ValueError):
                    guardian_valid = False
            runtime_valid = guardian_valid and _verify_runtime_process(record, self.proc_root)
            if guardian_valid and runtime_valid:
                return "running"

            if not guardian_valid:
                group_id = int(record.get("process_group_id") or record.get("guardian_pid") or 0)
                pidfd = self._guardian_pidfds.get(runtime_id)
                signal_error = None
                pinned = self._guardian_pidfd_identities.get(runtime_id)
                if pidfd is not None and pinned is None:
                    signal_error = RuntimeError("retained pidfd identity evidence is missing")
                if pidfd is not None and pinned is not None and any(
                    record.get(key) != pinned.get(key) for key in (
                        "guardian_pid", "guardian_start_ticks",
                        "guardian_exe_device", "guardian_exe_inode", "process_group_id",
                    )
                ):
                    signal_error = RuntimeError("persisted guardian identity changed after pidfd acquisition")
                if pidfd is not None and signal_error is None:
                    try:
                        _pidfd_signal_process_group(pidfd, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    except Exception as exc:
                        signal_error = exc
                remaining = _live_group_members(group_id, self.proc_root) if group_id > 0 else None
                if remaining == []:
                    stamp = _now()
                    with self.lock:
                        cursor = self.connection.execute(
                            """UPDATE managed_runtimes SET status='stopped',updated_at=?,
                               stopped_at=?,error=? WHERE id=? AND status='running'""",
                            (stamp, stamp,
                             "Guardian exited; independent process-group scan verified no live members.",
                             runtime_id),
                        )
                        self.connection.commit()
                    if cursor.rowcount == 1:
                        self._guardian_pidfds.pop(runtime_id, None)
                        self._guardian_pidfd_identities.pop(runtime_id, None)
                        guardian = self._guardians.pop(runtime_id, None)
                        if guardian is not None:
                            try:
                                guardian.wait(timeout=1)
                            except subprocess.TimeoutExpired:
                                pass
                        control = self._guardian_control_sockets.pop(runtime_id, None)
                        if control is not None:
                            control.close()
                        if pidfd is not None:
                            try:
                                os.close(pidfd)
                            except OSError:
                                pass
                        if self.release_resources is not None:
                            try:
                                self.release_resources(runtime_id, verified_stopped=True)
                            except Exception:
                                pass
                        self._stop_measurement_collector(runtime_id)
                        return "stopped"

                reason = (
                    "Guardian identity could not be verified; retained pidfd group cleanup "
                    "failed or the independent process-group scan was inconclusive. "
                    "The resource reservation remains held."
                )
                if signal_error is not None:
                    reason += " Signal error: " + type(signal_error).__name__ + "."
            else:
                reason = (
                    "Runtime process exited or its identity could not be verified; "
                    "the guardian remains available for an explicit pidfd stop. "
                    "The resource reservation remains held."
                )

            with self.lock:
                cursor = self.connection.execute(
                    """UPDATE managed_runtimes SET status='recovery_required',
                       updated_at=?,error=? WHERE id=? AND status='running'""",
                    (_now(), reason, runtime_id),
                )
                self.connection.commit()
            self._stop_measurement_collector(runtime_id)
            return "recovery_required" if cursor.rowcount == 1 else None

    def _start_health_monitor(self, runtime_id):
        with self._health_monitor_lock:
            if self._health_monitors_closed:
                return
            existing = self._health_monitors.get(runtime_id)
            if existing is not None and existing[1].is_alive():
                return
            stop_event = threading.Event()

            def monitor():
                while not stop_event.wait(self.health_check_interval_seconds):
                    result = self.check_runtime_health(runtime_id)
                    if result != "running":
                        return
                # Keep the thread handle registered even after natural exit.
                # Removing it from inside the thread's finally block creates
                # a window where shutdown sees no observer although that thread
                # has not quite returned. The owner drains and removes handles.

            thread = threading.Thread(
                target=monitor, name="evo-runtime-health-" + runtime_id[:12],
                daemon=True,
            )
            self._health_monitors[runtime_id] = (stop_event, thread)
            thread.start()

    def close_health_monitors(self):
        """Drain all observers sharing this connection before it is closed.

        Multiple lifecycle-service instances can share one SQLite connection.
        Draining only the instance that received the shutdown callback leaves
        other instances' observers able to race connection.close().
        This never stops workloads or releases reservations.
        """
        with _LIFECYCLE_REGISTRY_LOCK:
            services = list(_LIFECYCLE_SERVICES_BY_CONNECTION.get(id(self.connection), ()))
        for service in services:
            service._close_own_health_monitors()

    def _close_own_health_monitors(self):
        with self._health_monitor_lock:
            self._health_monitors_closed = True
            monitors = list(self._health_monitors.values())
            self._health_monitors.clear()
        for stop_event, _thread in monitors:
            stop_event.set()
        for _stop_event, thread in monitors:
            if thread is not threading.current_thread():
                thread.join()
        # Drain measurement collectors during shutdown: stop each collector,
        # persist its final bounded summary, but never stop workloads or
        # release reservations.
        # Serialize the entire drain and persistence operation. Collectors remain
        # discoverable until their thread is stopped and the final summary commits.
        # Sampling callbacks use self.lock, never self._measurement_lock, so joining
        # while holding this lock cannot deadlock the sampler.
        with self._measurement_lock:
            for runtime_id, collector in list(self._measurement_collectors.items()):
                try:
                    summary = collector.stop()
                    save_runtime_measurements(
                        self.connection, self.lock, runtime_id, summary
                    )
                except Exception:
                    # Retain the handle so a later shutdown attempt can retry.
                    logging.getLogger("evo.runtime_lifecycle").exception(
                        "unable to drain/persist managed-runtime measurements during shutdown"
                    )
                else:
                    self._measurement_collectors.pop(runtime_id, None)

    def _start_measurement_collector(self, runtime_id):
        """Begin bounded telemetry sampling for a running runtime with verified identity."""
        # Acquire the lifecycle gate before the collector registry lock. Once
        # shutdown closes the gate, no concurrent create/recovery path may attach
        # a new sampler after the shutdown drain has completed.
        with self._health_monitor_lock:
            if self._health_monitors_closed:
                return
            with self._measurement_lock:
                if runtime_id in self._measurement_collectors:
                    return
                collector = ResourceMeasurementCollector(
                    lambda: _sample_runtime_resources(
                        self.connection, self.lock, runtime_id, self.proc_root
                    ),
                    interval_seconds=1.0,
                )
                collector.start()
                self._measurement_collectors[runtime_id] = collector

    def _stop_measurement_collector(self, runtime_id):
        """Stop and drain one runtime's collector, persisting its final summary.

        Collector failures never propagate: telemetry is supplementary and must
        not weaken lifecycle safety or prevent verified stop.
        """
        # Keep the collector registered until stop AND persistence complete.
        # The shared lock serializes this with API shutdown and other stop paths.
        with self._measurement_lock:
            collector = self._measurement_collectors.get(runtime_id)
            if collector is None:
                return
            try:
                summary = collector.stop()
                save_runtime_measurements(
                    self.connection, self.lock, runtime_id, summary
                )
            except Exception:
                # A timed-out thread or failed write remains discoverable for retry.
                logging.getLogger("evo.runtime_lifecycle").exception(
                    "unable to drain/persist managed-runtime resource measurements"
                )
            else:
                self._measurement_collectors.pop(runtime_id, None)

    def list(self, limit=100):
        bounded = min(max(int(limit), 1), 200)
        with self.lock:
            rows = self.connection.execute(
                "SELECT * FROM managed_runtimes ORDER BY created_at DESC LIMIT ?", (bounded,)
            ).fetchall()
        return [_decode(row) for row in rows]

    def get(self, runtime_id):
        with self.lock:
            row = self.connection.execute(
                "SELECT * FROM managed_runtimes WHERE id=?", (runtime_id,)
            ).fetchone()
        return _decode(row) if row else None

    def create(self, name, argv, working_directory, authorized=False,
               resource_estimates=None, source_profile_id=None, approval_evidence=None,
               readiness_probe=None):
        if authorized is not True:
            raise PermissionError("explicit user authorization is required to start a runtime")
        label = str(name).strip()
        if not label or len(label) > 120:
            raise ValueError("runtime name must contain 1-120 characters")
        command = _safe_argv(argv)
        readiness_probe = _validate_readiness_probe(command, readiness_probe)
        readiness_probe_json = json.dumps(readiness_probe or {}, sort_keys=True, separators=(",", ":"))
        directory = Path(working_directory).expanduser()
        if not directory.is_absolute() or not directory.is_dir():
            raise ValueError("working directory must be an existing absolute directory")
        runtime_id = uuid.uuid4().hex
        if approval_evidence is None:
            approval_payload = {
                "name": label, "argv": command,
                "working_directory": str(directory.resolve()),
                "resource_estimates": resource_estimates,
                "source_profile_id": source_profile_id,
            }
            approval_fingerprint = hashlib.sha256(
                json.dumps(approval_payload, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            approval_proposal_id = None
            approval_approved_at = _now()
            approval_provenance = {
                "channel": "internal_service",
                "method": "authorized_parameter",
                "scope": "in_process_caller",
            }
        else:
            if not isinstance(approval_evidence, dict):
                raise ValueError("approval_evidence must be an object")
            approval_proposal_id = approval_evidence.get("proposal_id")
            approval_fingerprint = approval_evidence.get("fingerprint")
            approval_approved_at = approval_evidence.get("approved_at")
            approval_provenance = approval_evidence.get("provenance")
            if (not isinstance(approval_proposal_id, str)
                    or not 1 <= len(approval_proposal_id) <= 64
                    or not isinstance(approval_fingerprint, str)
                    or len(approval_fingerprint) != 64
                    or any(char not in "0123456789abcdef" for char in approval_fingerprint.lower())
                    or not isinstance(approval_approved_at, str)
                    or not 1 <= len(approval_approved_at) <= 80
                    or not isinstance(approval_provenance, dict)):
                raise ValueError("approval evidence is incomplete or malformed")
            approval_fingerprint = approval_fingerprint.lower()
            try:
                approved_time = datetime.fromisoformat(
                    approval_approved_at.replace("Z", "+00:00")
                )
            except ValueError as exc:
                raise ValueError("approval timestamp is invalid") from exc
            if approved_time.tzinfo is None or approved_time.utcoffset() is None:
                raise ValueError("approval timestamp must include a timezone")
        try:
            approval_provenance_json = json.dumps(
                approval_provenance, sort_keys=True, separators=(",", ":"),
                ensure_ascii=False, allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("approval provenance must be finite JSON data") from exc
        if len(approval_provenance_json) > 2000:
            raise ValueError("approval provenance exceeds the bounded size limit")
        if self.reserve_resources is not None:
            admission = self.reserve_resources(runtime_id, resource_estimates, source_profile_id)
            if not isinstance(admission, dict) or admission.get("reserved") is not True:
                decision = admission.get("decision", {}) if isinstance(admission, dict) else {}
                reasons = decision.get("reasons", []) if isinstance(decision, dict) else []
                detail = "; ".join(str(item) for item in reasons[:4])
                raise RuntimeError("runtime resource admission denied" + (": " + detail if detail else ""))
        stamp = _now()
        guardian = None
        guardian_sock = None
        control_sock = None
        supervisor_pidfd = None
        guardian_pidfd = None
        identity = None
        child_pid = None
        child_stat = None
        try:
            with self.lock:
                self.connection.execute(
                    """INSERT INTO managed_runtimes
                       (id,name,argv_json,working_directory,status,approval_proposal_id,
                        approval_fingerprint,approval_approved_at,approval_provenance_json,
                        readiness_probe_json,readiness_status,created_at,updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (runtime_id, label, json.dumps(command), str(directory.resolve()),
                     "starting", approval_proposal_id, approval_fingerprint,
                     approval_approved_at, approval_provenance_json, readiness_probe_json,
                     "checking" if readiness_probe else "not_configured", stamp, stamp),
                )
                self.connection.commit()

            # The guardian is a dedicated session leader and launches the
            # workload itself. Evo never joins or signals a numeric process group.
            control_sock, guardian_sock = socket.socketpair(
                socket.AF_UNIX, socket.SOCK_SEQPACKET
            )
            control_sock.settimeout(5.0)
            supervisor_pidfd = os.pidfd_open(os.getpid(), 0)
            guardian_entry = Path(__file__).with_name("runtime_guardian.py")
            guardian = self.popen(
                [sys.executable, str(guardian_entry), str(guardian_sock.fileno())],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, close_fds=True,
                pass_fds=(guardian_sock.fileno(),), start_new_session=True,
                env=_safe_environment(),
            )
            guardian_sock.close()
            guardian_sock = None
            identity = _guardian_identity(guardian.pid, self.proc_root)
            guardian_record = {**identity, "process_group_id": guardian.pid}
            guardian_pidfd = _open_verified_guardian_pidfd(
                guardian_record, self.proc_root
            )

            _send_packet(control_sock, {
                "type": TYPE_PIDFD_TRANSFER, "version": PROTOCOL_VERSION,
            }, supervisor_pidfd)
            os.close(supervisor_pidfd)
            supervisor_pidfd = None

            data, received_fds = _recv_packet(control_sock)
            if received_fds:
                _close_fds(received_fds)
                raise RuntimeError("guardian READY unexpectedly carried descriptors")
            ready = _decode_message(data)
            if ready["type"] != TYPE_READY:
                raise RuntimeError("guardian did not acknowledge pidfd ownership")

            # Persist guardian identity before START can cause any workload to
            # exist. A crash before this commit leaves an unarmed guardian.
            stamp = _now()
            with self.lock:
                cur = self.connection.execute(
                    """UPDATE managed_runtimes SET process_group_id=?,guardian_pid=?,
                       guardian_start_ticks=?,guardian_exe_device=?,guardian_exe_inode=?,
                       updated_at=? WHERE id=? AND status='starting'""",
                    (guardian.pid, identity["guardian_pid"], identity["guardian_start_ticks"],
                     identity["guardian_exe_device"], identity["guardian_exe_inode"],
                     stamp, runtime_id),
                )
                if cur.rowcount != 1:
                    self.connection.rollback()
                    raise RuntimeError("runtime startup state changed before guardian ownership was recorded")
                self.connection.commit()

            _send_packet(control_sock, {
                "type": TYPE_START,
                "version": PROTOCOL_VERSION,
                "argv": command,
                "cwd": str(directory.resolve()),
            })
            data, received_fds = _recv_packet(control_sock)
            if received_fds:
                _close_fds(received_fds)
                raise RuntimeError("guardian STARTED unexpectedly carried descriptors")
            started = _decode_message(data)
            if started["type"] != TYPE_STARTED:
                raise RuntimeError("guardian did not report workload startup")
            raw_pid = started.get("pid")
            raw_ticks = started.get("start_ticks")
            if (isinstance(raw_pid, bool) or not isinstance(raw_pid, int) or raw_pid <= 0
                    or isinstance(raw_ticks, bool) or not isinstance(raw_ticks, int)
                    or raw_ticks < 0):
                raise RuntimeError("guardian returned invalid workload identity")
            child_pid = raw_pid
            child_stat = _proc_stat(child_pid, self.proc_root)
            if (child_stat["pgrp"] != guardian.pid
                    or child_stat["session"] != guardian.pid
                    or child_stat["state"] == "Z"
                    or child_stat["start_ticks"] != raw_ticks):
                raise RuntimeError("workload did not join its verified guardian session")

            stamp = _now()
            with self.lock:
                cur = self.connection.execute(
                    """UPDATE managed_runtimes SET pid=?,process_start_ticks=?,updated_at=?
                       WHERE id=? AND status='starting' AND guardian_pid=? AND guardian_start_ticks=?""",
                    (child_pid, child_stat["start_ticks"], stamp, runtime_id,
                     identity["guardian_pid"], identity["guardian_start_ticks"]),
                )
                if cur.rowcount != 1:
                    self.connection.rollback()
                    raise RuntimeError("runtime startup state changed before child identity was recorded")
                self.connection.commit()

            time.sleep(self.startup_grace_seconds)
            runtime_record = {
                **identity, "process_group_id": guardian.pid,
                "pid": child_pid, "process_start_ticks": child_stat["start_ticks"],
            }
            if (not _verify_guardian(runtime_record, self.proc_root)
                    or not _verify_runtime_process(runtime_record, self.proc_root)):
                raise RuntimeError("runtime exited before startup grace elapsed or ownership changed")
            readiness_checked_at = _wait_for_readiness(
                readiness_probe, runtime_record, self.proc_root
            )
            stamp = _now()
            with self.lock:
                cur = self.connection.execute(
                    """UPDATE managed_runtimes SET status='running',started_at=?,updated_at=?,error='',
                       readiness_status=?,readiness_checked_at=?
                       WHERE id=? AND status='starting' AND pid=? AND process_start_ticks=?
                       AND guardian_pid=? AND guardian_start_ticks=?""",
                    (stamp, stamp, "ready" if readiness_probe else "not_configured",
                     readiness_checked_at, runtime_id, child_pid, child_stat["start_ticks"],
                     identity["guardian_pid"], identity["guardian_start_ticks"]),
                )
                if cur.rowcount != 1:
                    self.connection.rollback()
                    raise RuntimeError("runtime startup state changed before running transition")
                self.connection.commit()

            self._guardians[runtime_id] = guardian
            self._guardian_pidfds[runtime_id] = guardian_pidfd
            self._guardian_pidfd_identities[runtime_id] = {**identity, "process_group_id": guardian.pid}
            self._guardian_control_sockets[runtime_id] = control_sock
            guardian_pidfd = None
            control_sock = None
            self._start_health_monitor(runtime_id)
            self._start_measurement_collector(runtime_id)
            return self.get(runtime_id)
        except BaseException as exc:
            if guardian_sock is not None:
                guardian_sock.close()
            if supervisor_pidfd is not None:
                try:
                    os.close(supervisor_pidfd)
                except OSError:
                    pass

            signal_error = None
            if guardian is not None and guardian_pidfd is not None:
                try:
                    _pidfd_signal_process_group(guardian_pidfd, signal.SIGKILL)
                except Exception as signal_exc:
                    signal_error = signal_exc
            elif guardian is not None and child_pid is None:
                # No START packet was sent, so the guardian cannot own a
                # workload. The exact Popen handle is safe for this pre-start case.
                try:
                    if guardian.poll() is None:
                        guardian.kill()
                except OSError as signal_exc:
                    signal_error = signal_exc

            if guardian is not None and signal_error is None:
                try:
                    guardian.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    signal_error = RuntimeError("guardian did not exit after group SIGKILL")

            group_id = guardian.pid if guardian is not None else None
            remaining = (_live_group_members(group_id, self.proc_root)
                         if group_id is not None else [])
            if remaining == [] and guardian is not None:
                try:
                    guardian.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    remaining = [guardian.pid]
            cleanup_verified = remaining == []
            status = "failed" if cleanup_verified else "recovery_required"
            detail = f"{type(exc).__name__}: {str(exc)[:300]}"
            if signal_error is not None:
                detail += " Startup group cleanup failed: " + type(signal_error).__name__
            if not cleanup_verified:
                if remaining is None:
                    detail += " Startup cleanup could not inspect the managed process group."
                elif remaining:
                    detail += " Startup cleanup left live group members: " + ", ".join(
                        str(pid) for pid in remaining[:20])
            stamp = _now()
            with self.lock:
                cursor = self.connection.execute(
                    """UPDATE managed_runtimes SET status=?,pid=?,process_start_ticks=?,
                       process_group_id=?,guardian_pid=?,guardian_start_ticks=?,
                       guardian_exe_device=?,guardian_exe_inode=?,updated_at=?,stopped_at=?,error=?,
                       readiness_status=? WHERE id=? AND status='starting'""",
                    (status, child_pid,
                     child_stat["start_ticks"] if child_stat is not None else None,
                     group_id,
                     identity["guardian_pid"] if identity is not None else None,
                     identity["guardian_start_ticks"] if identity is not None else None,
                     identity["guardian_exe_device"] if identity is not None else None,
                     identity["guardian_exe_inode"] if identity is not None else None,
                     stamp, stamp if cleanup_verified else None, detail[:500],
                     "failed" if readiness_probe is not None else "not_configured", runtime_id),
                )
                if cursor.rowcount != 1:
                    # A concurrent explicit stop may have completed while
                    # startup/readiness was unwinding. Its terminal row is
                    # stronger evidence than this stale exception path.
                    current = self.connection.execute(
                        "SELECT status,stopped_at FROM managed_runtimes WHERE id=?",
                        (runtime_id,),
                    ).fetchone()
                    if (current is not None and current["status"] in TERMINAL
                            and current["stopped_at"]):
                        cleanup_verified = True
                self.connection.commit()
            if cleanup_verified:
                if guardian_pidfd is not None:
                    os.close(guardian_pidfd)
                if control_sock is not None:
                    control_sock.close()
                if self.release_resources is not None:
                    try:
                        self.release_resources(runtime_id, verified_stopped=True)
                    except Exception:
                        pass
            else:
                # Abort any pending START handshake. EOF makes the guardian
                # enter its own fail-closed group-cleanup path; retain the
                # pidfd locally so an explicit recovery can retry if needed.
                if control_sock is not None:
                    control_sock.close()
                    control_sock = None
                if guardian is not None:
                    self._guardians[runtime_id] = guardian
                if guardian_pidfd is not None:
                    self._guardian_pidfds[runtime_id] = guardian_pidfd
                    if identity is not None:
                        self._guardian_pidfd_identities[runtime_id] = {**identity, "process_group_id": guardian.pid}
            raise

    def recover(self, include_starting=False):
        """Reconcile interrupted runtime states using persisted ownership evidence.

        include_starting is reserved for API startup, before launch requests can
        race recovery. Explicit in-process recovery leaves live startup alone.
        """
        results = []
        with self.lock:
            query = (
                "SELECT * FROM managed_runtimes WHERE status='recovery_required'"
                + (" OR status='starting'" if include_starting else "")
            )
            rows = self.connection.execute(query).fetchall()
        for row in rows:
            record = dict(row)
            if record["status"] == "starting":
                # Child creation is strictly after guardian identity persistence.
                # With no guardian or child/group identity, a crash could only
                # have happened before a workload was launchable (the guardian,
                # if spawned, was still blocked on its EOF-gated arming pipe).
                if all(record.get(field) is None for field in (
                    "guardian_pid", "guardian_start_ticks", "guardian_exe_device",
                    "guardian_exe_inode", "pid", "process_start_ticks",
                    "process_group_id",
                )):
                    stamp = _now()
                    with self.lock:
                        cursor = self.connection.execute(
                            """UPDATE managed_runtimes SET status='failed',updated_at=?,
                               stopped_at=?,error=? WHERE id=? AND status='starting'
                               AND guardian_pid IS NULL AND guardian_start_ticks IS NULL
                               AND guardian_exe_device IS NULL AND guardian_exe_inode IS NULL
                               AND pid IS NULL AND process_start_ticks IS NULL
                               AND process_group_id IS NULL""",
                            (stamp, stamp,
                             "Startup interrupted before guardian ownership was persisted; "
                             "no workload could have been launched.",
                             record["id"]),
                        )
                        self.connection.commit()
                    if cursor.rowcount == 1 and self.release_resources is not None:
                        try:
                            self.release_resources(record["id"], verified_stopped=True)
                        except Exception:
                            pass
                    results.append({
                        "id": record["id"],
                        "status": "failed" if cursor.rowcount == 1 else "starting",
                    })
                    continue
                # A persisted guardian is the only authority for signalling the
                # process group. stop() verifies it and CASes starting->stopping.
                try:
                    stopped = self.stop(record["id"], grace_seconds=0.1)
                    results.append({"id": record["id"], "status": stopped["status"]})
                except Exception:
                    current = self.get(record["id"])
                    results.append({
                        "id": record["id"],
                        "status": current["status"] if current else "recovery_required",
                    })
                continue
            guardian_valid = _verify_guardian(record, self.proc_root)
            if guardian_valid and record["id"] not in self._guardian_pidfds:
                try:
                    self._guardian_pidfds[record["id"]] = _open_verified_guardian_pidfd(
                        record, self.proc_root
                    )
                    self._guardian_pidfd_identities[record["id"]] = {
                        key: record[key] for key in (
                            "guardian_pid", "guardian_start_ticks",
                            "guardian_exe_device", "guardian_exe_inode", "process_group_id",
                        )
                    }
                except (OSError, RuntimeError, ValueError):
                    guardian_valid = False
            runtime_valid = guardian_valid and _verify_runtime_process(record, self.proc_root)
            if runtime_valid:
                with self.lock:
                    cursor = self.connection.execute(
                        "UPDATE managed_runtimes SET status='running',updated_at=?,error='' WHERE id=? AND status='recovery_required'",
                        (_now(), record["id"]),
                    )
                    self.connection.commit()
                if cursor.rowcount == 1:
                    self._start_health_monitor(record["id"])
                    self._start_measurement_collector(record["id"])
                    result = "running"
                else:
                    result = "recovery_required"
            else:
                if not guardian_valid:
                    group_id = int(record.get("process_group_id") or record.get("guardian_pid") or 0)
                    pidfd = self._guardian_pidfds.get(record["id"])
                    signal_error = None
                    pinned = self._guardian_pidfd_identities.get(record["id"])
                    if pidfd is not None and pinned is None:
                        signal_error = RuntimeError(
                            "retained pidfd identity evidence is missing"
                        )
                    if pidfd is not None and pinned is not None and any(
                        record.get(key) != pinned.get(key) for key in (
                            "guardian_pid", "guardian_start_ticks",
                            "guardian_exe_device", "guardian_exe_inode",
                        )
                    ):
                        signal_error = RuntimeError(
                            "persisted guardian identity changed after pidfd acquisition"
                        )
                    if pidfd is not None and signal_error is None:
                        try:
                            _pidfd_signal_process_group(pidfd, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        except Exception as exc:
                            signal_error = exc
                    remaining = _live_group_members(group_id, self.proc_root) if group_id > 0 else None
                    if remaining == []:
                        stamp = _now()
                        with self.lock:
                            cursor = self.connection.execute(
                                """UPDATE managed_runtimes SET status='stopped',updated_at=?,
                                   stopped_at=?,error=? WHERE id=? AND status='recovery_required'""",
                                (stamp, stamp,
                                 "Guardian unavailable; independent process-group scan verified no live members.",
                                 record["id"]),
                            )
                            self.connection.commit()
                        if cursor.rowcount == 1:
                            self._guardian_pidfds.pop(record["id"], None)
                            self._guardian_pidfd_identities.pop(record["id"], None)
                            guardian = self._guardians.pop(record["id"], None)
                            if guardian is not None:
                                try:
                                    guardian.wait(timeout=1)
                                except subprocess.TimeoutExpired:
                                    pass
                            control = self._guardian_control_sockets.pop(record["id"], None)
                            if control is not None:
                                control.close()
                            if pidfd is not None:
                                try:
                                    os.close(pidfd)
                                except OSError:
                                    pass
                            if self.release_resources is not None:
                                try:
                                    self.release_resources(record["id"], verified_stopped=True)
                                except Exception:
                                    pass
                            results.append({"id": record["id"], "status": "stopped"})
                            continue
                # No automatic relaunch or numeric-PID signaling when ownership
                # is uncertain. Keep the reservation until a conclusive scan.
                reason = ("Runtime process is no longer present in its owned group; "
                          "guardian remains available for an explicit stop."
                          if guardian_valid else
                          "Guardian ownership could not be verified; no process action was taken.")
                with self.lock:
                    cursor = self.connection.execute(
                        "UPDATE managed_runtimes SET status='recovery_required',updated_at=?,error=? WHERE id=? AND status='recovery_required'",
                        (_now(), reason, record["id"]),
                    )
                    self.connection.commit()
                if cursor.rowcount == 1:
                    result = "recovery_required"
                else:
                    # A concurrent stop/recovery may have completed while this
                    # observer was checking procfs. Never resurrect a terminal
                    # row or overwrite another lifecycle transition.
                    current = self.get(record["id"])
                    result = current["status"] if current else "recovery_required"
            results.append({"id": record["id"], "status": result})
        return results

    def stop(self, runtime_id, grace_seconds=2.0):
        with self.lock:
            row = self.connection.execute(
                "SELECT * FROM managed_runtimes WHERE id=?", (runtime_id,)
            ).fetchone()
        if row is None:
            raise KeyError("managed runtime not found")
        record = dict(row)
        with self._health_monitor_lock:
            monitor = self._health_monitors.get(runtime_id)
        if monitor is not None:
            monitor[0].set()
            if monitor[1] is not threading.current_thread():
                monitor[1].join()
            with self._health_monitor_lock:
                if self._health_monitors.get(runtime_id) is monitor:
                    self._health_monitors.pop(runtime_id, None)
        # A health observer may have completed guardian-loss cleanup while
        # stop() was draining it. Re-read the CAS state after the join.
        with self.lock:
            row = self.connection.execute(
                "SELECT * FROM managed_runtimes WHERE id=?", (runtime_id,)
            ).fetchone()
        if row is None:
            raise KeyError("managed runtime not found")
        record = dict(row)
        if record["status"] in TERMINAL:
            pidfd = self._guardian_pidfds.pop(runtime_id, None)
            self._guardian_pidfd_identities.pop(runtime_id, None)
            if pidfd is not None:
                try:
                    os.close(pidfd)
                except OSError:
                    pass
            control = self._guardian_control_sockets.pop(runtime_id, None)
            if control is not None:
                control.close()
            guardian = self._guardians.pop(runtime_id, None)
            if guardian is not None:
                try:
                    guardian.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
            return _decode(row)
        if record["status"] not in {"starting", "running", "recovery_required"}:
            raise RuntimeError(
                "runtime state changed concurrently; another lifecycle transition is already in progress"
            )

        pidfd = self._guardian_pidfds.get(runtime_id)
        pinned_identity = self._guardian_pidfd_identities.get(runtime_id)
        if pidfd is not None and pinned_identity is None:
            with self.lock:
                self.connection.execute(
                    "UPDATE managed_runtimes SET status='recovery_required',updated_at=?,error=? WHERE id=?",
                    (_now(), "Retained guardian pidfd has no matching identity evidence; no signal was sent.",
                     runtime_id),
                )
                self.connection.commit()
            raise RuntimeError("runtime ownership is uncertain; pidfd identity evidence is missing")
        if pidfd is not None and pinned_identity is not None:
            if any(record.get(key) != pinned_identity.get(key) for key in (
                "guardian_pid", "guardian_start_ticks",
                "guardian_exe_device", "guardian_exe_inode", "process_group_id",
            )):
                with self.lock:
                    self.connection.execute(
                        "UPDATE managed_runtimes SET status='recovery_required',updated_at=?,error=? WHERE id=?",
                        (_now(), "Persisted guardian identity changed after pidfd acquisition; no signal was sent.",
                         runtime_id),
                    )
                    self.connection.commit()
                raise RuntimeError("runtime ownership is uncertain; persisted guardian identity changed after pidfd acquisition")
        if pidfd is None:
            try:
                pidfd = _open_verified_guardian_pidfd(record, self.proc_root)
            except (OSError, RuntimeError, ValueError) as exc:
                group_id = int(record.get("process_group_id") or record.get("guardian_pid") or 0)
                remaining = _live_group_members(group_id, self.proc_root) if group_id > 0 else None
                if remaining == []:
                    stamp = _now()
                    with self.lock:
                        self.connection.execute(
                            """UPDATE managed_runtimes SET status='stopped',updated_at=?,
                               stopped_at=?,error=? WHERE id=?""",
                            (stamp, stamp,
                             "Guardian pidfd unavailable; independent process-group scan verified no live members.",
                             runtime_id),
                        )
                        self.connection.commit()
                    control = self._guardian_control_sockets.pop(runtime_id, None)
                    if control is not None:
                        control.close()
                    guardian = self._guardians.pop(runtime_id, None)
                    if guardian is not None:
                        try:
                            guardian.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            pass
                    if self.release_resources is not None:
                        try:
                            self.release_resources(runtime_id, verified_stopped=True)
                        except Exception:
                            pass
                    self._stop_measurement_collector(runtime_id)
                    return self.get(runtime_id)
                with self.lock:
                    self.connection.execute(
                        "UPDATE managed_runtimes SET status='recovery_required',updated_at=?,error=? WHERE id=?",
                        (_now(), "Guardian pidfd ownership could not be verified: " +
                         type(exc).__name__ + "; reservation retained.", runtime_id),
                    )
                    self.connection.commit()
                raise RuntimeError("runtime ownership is uncertain; no process signal was sent") from exc
            self._guardian_pidfds[runtime_id] = pidfd
            self._guardian_pidfd_identities[runtime_id] = {
                key: record[key] for key in (
                    "guardian_pid", "guardian_start_ticks",
                    "guardian_exe_device", "guardian_exe_inode",
                    "process_group_id",
                )
            }

        group_id = int(record["process_group_id"] or record["guardian_pid"])
        with self.lock:
            cursor = self.connection.execute(
                """UPDATE managed_runtimes SET status='stopping',updated_at=?
                   WHERE id=? AND status=?""",
                (_now(), runtime_id, record["status"]),
            )
            self.connection.commit()
        if cursor.rowcount != 1:
            raise RuntimeError("runtime state changed concurrently; no stop signal was sent")

        signal_error = None
        try:
            _pidfd_signal_process_group(pidfd, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except Exception as exc:
            signal_error = exc

        if signal_error is None:
            deadline = time.monotonic() + max(0.1, min(float(grace_seconds), 10.0))
            while time.monotonic() < deadline:
                time.sleep(0.05)
            try:
                _pidfd_signal_process_group(pidfd, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except Exception as exc:
                signal_error = exc

        guardian = self._guardians.get(runtime_id)
        wait_errors = []
        if guardian is not None and signal_error is None:
            try:
                guardian.wait(timeout=3)
            except subprocess.TimeoutExpired:
                wait_errors.append("guardian process did not exit within the reap timeout")

        remaining = _live_group_members(group_id, self.proc_root)
        stamp = _now()
        if remaining is None or remaining:
            detail = ("Could not inspect the managed process group after pidfd signaling."
                      if remaining is None else
                      "Processes remain in the managed group after pidfd signaling: " +
                      ", ".join(str(pid) for pid in remaining[:20]))
            if signal_error is not None:
                detail += " Group signal failed: " + type(signal_error).__name__
            if wait_errors:
                detail += " " + "; ".join(wait_errors)
            with self.lock:
                self.connection.execute(
                    "UPDATE managed_runtimes SET status='recovery_required',updated_at=?,error=? WHERE id=?",
                    (stamp, detail[:500], runtime_id),
                )
                self.connection.commit()
            raise RuntimeError("managed process group did not fully terminate; recovery is required")

        with self.lock:
            self.connection.execute(
                "UPDATE managed_runtimes SET status='stopped',updated_at=?,stopped_at=?,error='' WHERE id=?",
                (stamp, stamp, runtime_id),
            )
            self.connection.commit()

        self._guardians.pop(runtime_id, None)
        self._guardian_pidfds.pop(runtime_id, None)
        self._guardian_pidfd_identities.pop(runtime_id, None)
        control_sock = self._guardian_control_sockets.pop(runtime_id, None)
        if control_sock is not None:
            control_sock.close()
        try:
            os.close(pidfd)
        except OSError:
            pass

        if self.release_resources is not None:
            try:
                self.release_resources(runtime_id, verified_stopped=True)
            except Exception as exc:
                with self.lock:
                    self.connection.execute(
                        "UPDATE managed_runtimes SET error=? WHERE id=? AND status='stopped'",
                        ("Process group stopped; resource reservation release pending: " +
                         f"{type(exc).__name__}: {str(exc)[:300]}", runtime_id),
                    )
                    self.connection.commit()
        self._stop_measurement_collector(runtime_id)
        return self.get(runtime_id)
