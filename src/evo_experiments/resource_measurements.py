"""Bounded resource measurements for Evo-managed executions.

Host telemetry remains system-wide. GPU process memory is separately attributed
only when an NVIDIA-reported PID is verified to share Evo's owned process group.
"""
import math
import os
from pathlib import Path
import threading

_METRICS = (
    "gpu_memory_used_mib",
    "ram_used_mib",
    "gpu_utilization_percent",
    "cpu_utilization_percent",
    "gpu_temperature_c",
    "gpu_power_w",
)


def _process_group_for_pid(pid, proc_root="/proc"):
    """Read a PID's process group from procfs without inspecting argv or environ."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    try:
        stat = (Path(proc_root) / str(pid) / "stat").read_text(encoding="utf-8")
        fields = stat.rsplit(")", 1)[1].split()
        return int(fields[2]) if len(fields) > 2 else None
    except (OSError, UnicodeError, ValueError, IndexError):
        return None


def attribute_gpu_processes_to_group(gpu_processes, process_group_id, proc_root="/proc",
                                      *, probe_available=True):
    """Attribute NVIDIA GPU PIDs only when procfs confirms owned process-group membership."""
    if probe_available is not True:
        return {"status": "gpu_process_probe_unavailable", "process_count": None,
                "memory_used_mib": None}
    if isinstance(process_group_id, bool) or not isinstance(process_group_id, int) or process_group_id <= 0:
        return {"status": "process_group_unavailable", "process_count": None,
                "memory_used_mib": None}
    matched = []
    seen = set()
    for process in gpu_processes if isinstance(gpu_processes, (list, tuple)) else ():
        if not isinstance(process, dict):
            continue
        pid = process.get("pid")
        memory = process.get("memory_used_mib")
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0 or pid in seen:
            continue
        if isinstance(memory, bool) or not isinstance(memory, (int, float)) or not math.isfinite(memory) or memory < 0:
            continue
        seen.add(pid)
        if _process_group_for_pid(pid, proc_root) == process_group_id:
            matched.append(float(memory))
    return {
        "status": "attributed" if matched else "no_gpu_processes_observed",
        "process_count": len(matched),
        "memory_used_mib": round(sum(matched), 1),
    }


def attribute_process_group_memory(process_group_id, proc_root="/proc", *,
                                    page_size=None):
    """Measure aggregate RSS for readable processes verified in an owned process group.

    RSS is summed across processes and can double-count shared pages. If procfs
    cannot be read consistently, memory remains unknown rather than a partial sum.
    """
    if isinstance(process_group_id, bool) or not isinstance(process_group_id, int) or process_group_id <= 0:
        return {"status": "process_group_unavailable", "process_count": None,
                "memory_used_mib": None}
    try:
        page_size = int(page_size or os.sysconf("SC_PAGE_SIZE"))
    except (OSError, ValueError, AttributeError):
        return {"status": "procfs_unavailable", "process_count": None,
                "memory_used_mib": None}
    if page_size <= 0:
        return {"status": "procfs_unavailable", "process_count": None,
                "memory_used_mib": None}
    root = Path(proc_root)
    matched = 0
    memory_pages = 0
    read_errors = 0
    try:
        entries = list(root.iterdir())
    except OSError:
        return {"status": "procfs_unavailable", "process_count": None,
                "memory_used_mib": None}
    for entry in entries:
        if not entry.name.isdecimal():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8")
            fields = stat.rsplit(")", 1)[1].split()
            if len(fields) <= 21:
                read_errors += 1
                continue
            if int(fields[2]) != process_group_id:
                continue
            rss_pages = int(fields[21])
            if rss_pages < 0:
                read_errors += 1
                continue
            matched += 1
            memory_pages += rss_pages
        except FileNotFoundError:
            # A process can exit between directory enumeration and stat read.
            continue
        except PermissionError:
            # Only an unreadable process owned by this user could belong to our group.
            try:
                if entry.stat().st_uid == os.getuid():
                    read_errors += 1
            except OSError:
                read_errors += 1
        except (OSError, UnicodeError, ValueError, IndexError):
            try:
                if entry.stat().st_uid == os.getuid():
                    read_errors += 1
            except OSError:
                read_errors += 1
    if read_errors:
        return {"status": "partial_procfs_read", "process_count": matched,
                "memory_used_mib": None}
    return {
        "status": "attributed" if matched else "no_processes_observed",
        "process_count": matched,
        "memory_used_mib": round(memory_pages * page_size / (1024 * 1024), 1),
    }


def attribute_process_group_pss(process_group_id, proc_root="/proc"):
    """Measure proportional set size for readable processes in an owned group.

    PSS apportions shared pages instead of summing each process's full RSS.
    Any incomplete read makes the aggregate unknown so admission cannot gain
    headroom from a partial sample.
    """
    if isinstance(process_group_id, bool) or not isinstance(process_group_id, int) or process_group_id <= 0:
        return {"status": "process_group_unavailable", "process_count": None,
                "memory_used_mib": None}
    root = Path(proc_root)
    matched = 0
    pss_kib = 0
    read_errors = 0
    try:
        entries = list(root.iterdir())
    except OSError:
        return {"status": "procfs_unavailable", "process_count": None,
                "memory_used_mib": None}
    for entry in entries:
        if not entry.name.isdecimal():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8")
            fields = stat.rsplit(")", 1)[1].split()
            if len(fields) <= 2:
                read_errors += 1
                continue
            if fields[0] == "Z" or int(fields[2]) != process_group_id:
                continue
            smaps = (entry / "smaps_rollup").read_text(encoding="utf-8")
            pss_line = next((line for line in smaps.splitlines()
                             if line.startswith("Pss:")), None)
            if pss_line is None:
                read_errors += 1
                continue
            parts = pss_line.split()
            if len(parts) < 2:
                read_errors += 1
                continue
            value = int(parts[1])
            if value < 0:
                read_errors += 1
                continue
            matched += 1
            pss_kib += value
        except FileNotFoundError:
            # A missing stat means the process exited during enumeration. A
            # missing smaps_rollup while the proc entry remains is inconclusive.
            try:
                if entry.exists() and (entry / "stat").exists():
                    read_errors += 1
            except OSError:
                read_errors += 1
        except PermissionError:
            try:
                if entry.stat().st_uid == os.getuid():
                    read_errors += 1
            except OSError:
                read_errors += 1
        except (OSError, UnicodeError, ValueError, IndexError):
            try:
                if entry.stat().st_uid == os.getuid():
                    read_errors += 1
            except OSError:
                read_errors += 1
    if read_errors:
        return {"status": "partial_procfs_read", "process_count": matched,
                "memory_used_mib": None}
    return {
        "status": "attributed" if matched else "no_processes_observed",
        "process_count": matched,
        "memory_used_mib": round(pss_kib / 1024, 1),
    }


class ProcessGroupCPUMeter:
    """Estimate CPU consumed by processes verified in one owned process group."""
    def __init__(self, process_group_id, proc_root="/proc", *, clock=None,
                 clock_ticks=None, logical_cores=None):
        self.process_group_id = process_group_id
        self.proc_root = Path(proc_root)
        self.clock = clock or __import__("time").monotonic
        self.clock_ticks = clock_ticks
        self.logical_cores = logical_cores
        self._previous = None

    def _read_snapshot(self):
        if isinstance(self.process_group_id, bool) or not isinstance(self.process_group_id, int) or self.process_group_id <= 0:
            return None, "process_group_unavailable"
        try:
            ticks = int(self.clock_ticks or os.sysconf("SC_CLK_TCK"))
            cores = int(self.logical_cores or os.cpu_count() or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            return None, "procfs_unavailable"
        if ticks <= 0 or cores <= 0:
            return None, "procfs_unavailable"
        try:
            entries = list(self.proc_root.iterdir())
        except OSError:
            return None, "procfs_unavailable"
        snapshot, errors = {}, 0
        for entry in entries:
            if not entry.name.isdecimal():
                continue
            try:
                stat = (entry / "stat").read_text(encoding="utf-8")
                fields = stat.rsplit(")", 1)[1].split()
                if len(fields) <= 12:
                    errors += 1
                    continue
                if int(fields[2]) != self.process_group_id:
                    continue
                user_ticks, system_ticks = int(fields[11]), int(fields[12])
                if user_ticks < 0 or system_ticks < 0:
                    errors += 1
                    continue
                snapshot[int(entry.name)] = user_ticks + system_ticks
            except FileNotFoundError:
                continue
            except PermissionError:
                try:
                    if entry.stat().st_uid == os.getuid():
                        errors += 1
                except OSError:
                    errors += 1
            except (OSError, UnicodeError, ValueError, IndexError):
                try:
                    if entry.stat().st_uid == os.getuid():
                        errors += 1
                except OSError:
                    errors += 1
        if errors:
            return None, "partial_procfs_read"
        return (snapshot, ticks, cores, self.clock()), "complete"

    def sample(self):
        current, status = self._read_snapshot()
        if current is None:
            self._previous = None
            return {"status": status, "cpu_percent": None, "core_equivalents": None}
        snapshot, ticks, cores, now = current
        previous = self._previous
        self._previous = current
        if previous is None:
            return {"status": "baseline_established", "cpu_percent": None,
                    "core_equivalents": None}
        old_snapshot, old_ticks, old_cores, old_now = previous
        elapsed = now - old_now
        if elapsed <= 0 or ticks != old_ticks or cores != old_cores:
            return {"status": "baseline_established", "cpu_percent": None,
                    "core_equivalents": None}
        cpu_ticks = sum(max(0, snapshot[pid] - old_snapshot[pid])
                        for pid in snapshot.keys() & old_snapshot.keys())
        core_equivalents = (cpu_ticks / ticks) / elapsed
        return {"status": "attributed" if snapshot else "no_processes_observed",
                "cpu_percent": round(core_equivalents / cores * 100, 2),
                "core_equivalents": round(core_equivalents, 3)}


def summarize_resource_samples(samples, *, errors=0, interval_seconds=1.0):
    """Return compact host peaks plus separately qualified process-group GPU attribution."""
    peaks = {key: None for key in _METRICS}
    metric_sample_counts = {key: 0 for key in _METRICS}
    gpu_attribution_status_counts = {}
    gpu_attribution_sample_count = 0
    gpu_memory_peak = None
    gpu_process_peak = None
    process_memory_status_counts = {}
    process_memory_sample_count = 0
    process_memory_peak = None
    process_count_peak = None
    process_cpu_status_counts = {}
    process_cpu_sample_count = 0
    process_cpu_peak_percent = None
    process_cpu_peak_cores = None
    first = last = None
    count = 0
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        count += 1
        stamp = sample.get("sampled_at")
        if first is None and isinstance(stamp, str):
            first = stamp
        if isinstance(stamp, str):
            last = stamp
        for key in _METRICS:
            value = sample.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            if not math.isfinite(value) or value < 0:
                continue
            metric_sample_counts[key] += 1
            current = peaks[key]
            peaks[key] = value if current is None else max(current, value)
        status = sample.get("execution_gpu_attribution_status")
        if isinstance(status, str):
            gpu_attribution_status_counts[status] = gpu_attribution_status_counts.get(status, 0) + 1
        process_status = sample.get("execution_process_memory_status")
        if isinstance(process_status, str):
            process_memory_status_counts[process_status] = process_memory_status_counts.get(process_status, 0) + 1
        if process_status in {"attributed", "no_processes_observed"}:
            memory = sample.get("execution_process_memory_used_mib")
            processes = sample.get("execution_process_count")
            if isinstance(memory, (int, float)) and not isinstance(memory, bool) and math.isfinite(memory) and memory >= 0:
                process_memory_sample_count += 1
                process_memory_peak = memory if process_memory_peak is None else max(process_memory_peak, memory)
            if isinstance(processes, int) and not isinstance(processes, bool) and processes >= 0:
                process_count_peak = processes if process_count_peak is None else max(process_count_peak, processes)
        cpu_status = sample.get("execution_process_cpu_status")
        if isinstance(cpu_status, str):
            process_cpu_status_counts[cpu_status] = process_cpu_status_counts.get(cpu_status, 0) + 1
        if cpu_status in {"attributed", "no_processes_observed"}:
            cpu_percent = sample.get("execution_process_cpu_percent")
            cpu_cores = sample.get("execution_process_cpu_core_equivalents")
            if isinstance(cpu_percent, (int, float)) and not isinstance(cpu_percent, bool) and math.isfinite(cpu_percent) and cpu_percent >= 0:
                process_cpu_sample_count += 1
                process_cpu_peak_percent = cpu_percent if process_cpu_peak_percent is None else max(process_cpu_peak_percent, cpu_percent)
            if isinstance(cpu_cores, (int, float)) and not isinstance(cpu_cores, bool) and math.isfinite(cpu_cores) and cpu_cores >= 0:
                process_cpu_peak_cores = cpu_cores if process_cpu_peak_cores is None else max(process_cpu_peak_cores, cpu_cores)
        if status in {"attributed", "no_gpu_processes_observed"}:
            memory = sample.get("execution_gpu_memory_used_mib")
            processes = sample.get("execution_gpu_process_count")
            if isinstance(memory, (int, float)) and not isinstance(memory, bool) and math.isfinite(memory) and memory >= 0:
                gpu_attribution_sample_count += 1
                gpu_memory_peak = memory if gpu_memory_peak is None else max(gpu_memory_peak, memory)
            if isinstance(processes, int) and not isinstance(processes, bool) and processes >= 0:
                gpu_process_peak = processes if gpu_process_peak is None else max(gpu_process_peak, processes)
    attempts = count + max(0, int(errors))
    if attempts == 0:
        quality = "no_samples"
    elif errors > 0:
        quality = "probe_errors"
    elif count < 2:
        quality = "single_sample"
    else:
        quality = "multi_sample_no_probe_errors"
    return {
        "scope": "system_wide",
        "attribution": "host-wide telemetry; not attributable to this process",
        "sample_count": count,
        "sample_errors": max(0, int(errors)),
        "sample_attempts": attempts,
        "sample_success_rate_percent": (
            round(count / attempts * 100, 1) if attempts else None
        ),
        "sampling_quality": quality,
        "metric_sample_counts": metric_sample_counts,
        "sample_interval_seconds": float(interval_seconds),
        "first_sampled_at": first,
        "last_sampled_at": last,
        "peaks": peaks,
        "process_memory_attribution": {
            "scope": "Evo-owned process group",
            "method": "procfs resident set size (RSS), summed across verified process-group members",
            "sample_count": process_memory_sample_count,
            "peak_memory_used_mib": process_memory_peak,
            "peak_process_count": process_count_peak,
            "status_counts": process_memory_status_counts,
            "limitations": [
                "RSS can double-count shared pages mapped by multiple processes.",
                "Processes that detach into another process group are not attributed.",
                "Incomplete procfs reads leave the sample unknown rather than reporting a partial sum.",
            ],
        },
        "process_cpu_attribution": {
            "scope": "Evo-owned process group",
            "method": "per-process user+system CPU tick deltas normalized by elapsed wall time and logical CPU count",
            "sample_count": process_cpu_sample_count,
            "peak_cpu_percent_of_host_capacity": process_cpu_peak_percent,
            "peak_core_equivalents": process_cpu_peak_cores,
            "status_counts": process_cpu_status_counts,
            "limitations": [
                "The first sample establishes a baseline and is not a CPU measurement.",
                "New processes are measured after their first observed sample; earlier CPU use is omitted.",
                "Processes that exit between samples can have final CPU time missed.",
                "Detached process groups are not attributed; host CPU remains shown separately.",
            ],
        },
        "gpu_process_attribution": {
            "scope": "Evo-owned process group",
            "method": "NVIDIA-reported GPU PIDs matched to the owned process group through procfs",
            "sample_count": gpu_attribution_sample_count,
            "peak_memory_used_mib": gpu_memory_peak,
            "peak_process_count": gpu_process_peak,
            "status_counts": gpu_attribution_status_counts,
            "limitations": [
                "Only NVIDIA-reported processes still visible in the same owned process group are counted.",
                "Processes that detach into another process group are not attributed.",
                "This covers GPU memory only; host RAM, CPU, GPU utilization, temperature, and power remain system-wide.",
                "Short executions may have too few samples to capture true peaks.",
            ],
        },
        "limitations": [
            "Host measurements include other workloads running during the window.",
            "Short executions may have too few samples to capture true peaks.",
            "Missing metrics remain unknown; they are not treated as zero.",
        ],
    }


class ResourceMeasurementCollector:
    """Sample a supplied telemetry function on a bounded background thread."""
    def __init__(self, sample_fn, interval_seconds=1.0):
        if not callable(sample_fn):
            raise ValueError("sample_fn must be callable")
        if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, (int, float)) or not math.isfinite(interval_seconds) or interval_seconds < 0.25 or interval_seconds > 30:
            raise ValueError("interval_seconds must be between 0.25 and 30")
        self.sample_fn = sample_fn
        self.interval_seconds = float(interval_seconds)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._samples = []
        self._errors = 0
        self._thread = None

    def _sample(self):
        try:
            value = self.sample_fn()
            if not isinstance(value, dict):
                raise ValueError("telemetry sampler returned a non-object")
            with self._lock:
                # Retain compact metrics and attribution results, never raw process lists.
                retained = (*_METRICS, "sampled_at", "execution_gpu_memory_used_mib",
                            "execution_gpu_process_count", "execution_gpu_attribution_status",
                            "execution_process_memory_used_mib", "execution_process_count",
                            "execution_process_memory_status", "execution_process_cpu_percent",
                            "execution_process_cpu_core_equivalents", "execution_process_cpu_status")
                self._samples.append({key: value.get(key) for key in retained})
                if len(self._samples) > 3600:
                    self._samples.pop(0)
        except Exception:
            with self._lock:
                self._errors += 1

    def start(self):
        if self._thread is not None:
            raise RuntimeError("resource measurement collector already started")
        self._sample()
        self._thread = threading.Thread(target=self._run, name="evo-execution-telemetry", daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.wait(self.interval_seconds):
            self._sample()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(5.0, self.interval_seconds + 4.0))
            if self._thread.is_alive():
                raise RuntimeError("resource measurement sampler did not stop")
            self._thread = None
        with self._lock:
            samples = list(self._samples)
            errors = self._errors
        return summarize_resource_samples(
            samples, errors=errors, interval_seconds=self.interval_seconds
        )
