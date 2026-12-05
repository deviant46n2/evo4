"""Low-overhead Linux/NVIDIA telemetry shared by Evo Lab and the desktop API."""
from datetime import datetime, timezone
import csv
import io
import math
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time


_cpu_lock = threading.Lock()
_previous_cpu = None
_swap_activity_lock = threading.Lock()
_previous_swap_activity = None


def _ram(meminfo_path="/proc/meminfo"):
    try:
        values = {}
        for line in Path(meminfo_path).read_text(encoding="utf-8").splitlines():
            key, value = line.split(":", 1)
            values[key] = float(value.strip().split()[0]) * 1024
        total = values["MemTotal"]
        available = values.get("MemAvailable", values.get("MemFree", 0))
        used = max(0.0, total - available)
        swap_total = values.get("SwapTotal")
        swap_free = values.get("SwapFree")
        swap_used = max(0.0, swap_total - swap_free) if swap_total is not None and swap_free is not None else None
        return {
            "ram_total_bytes": total,
            "ram_available_bytes": available,
            "ram_used_bytes": used,
            "ram_used_mib": used / (1024 * 1024),
            "ram_used_percent": (used / total * 100) if total else None,
            "swap_total_bytes": swap_total,
            "swap_available_bytes": swap_free,
            "swap_used_bytes": swap_used,
            "swap_used_mib": swap_used / (1024 * 1024) if swap_used is not None else None,
            "swap_used_percent": (swap_used / swap_total * 100) if swap_used is not None and swap_total else None,
        }
    except (OSError, ValueError, KeyError):
        return {"ram_total_bytes": None, "ram_available_bytes": None,
                "ram_used_bytes": None, "ram_used_mib": None, "ram_used_percent": None, "swap_total_bytes": None,
                "swap_available_bytes": None, "swap_used_bytes": None,
                "swap_used_mib": None, "swap_used_percent": None}




def _swap_activity(vmstat_path="/proc/vmstat"):
    """Return observed swap-in/out rates from Linux cumulative page counters."""
    global _previous_swap_activity
    result = {"swap_in_mib_per_second": None, "swap_out_mib_per_second": None}
    try:
        # Serialize counter reads and baseline updates so concurrent API and
        # monitor samples cannot move the rate baseline backwards in time.
        with _swap_activity_lock:
            counters = {}
            for line in Path(vmstat_path).read_text(encoding="ascii").splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[0] in {"pswpin", "pswpout"}:
                    counters[parts[0]] = int(parts[1])
            if not {"pswpin", "pswpout"}.issubset(counters):
                return result
            page_size = int(os.sysconf("SC_PAGE_SIZE"))
            if page_size <= 0:
                return result
            now = time.monotonic()
            current = (counters["pswpin"], counters["pswpout"], now, page_size)
            previous = _previous_swap_activity
            _previous_swap_activity = current
        if previous is None:
            return result
        elapsed = now - previous[2]
        if elapsed <= 0 or page_size != previous[3]:
            return result
        swap_in_pages = current[0] - previous[0]
        swap_out_pages = current[1] - previous[1]
        if swap_in_pages < 0 or swap_out_pages < 0:
            return result
        result["swap_in_mib_per_second"] = round(swap_in_pages * page_size / 1048576 / elapsed, 3)
        result["swap_out_mib_per_second"] = round(swap_out_pages * page_size / 1048576 / elapsed, 3)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return result

def _memory_pressure(pressure_path="/proc/pressure/memory"):
    """Read Linux PSI memory stall percentages; unavailable kernels remain unknown."""
    result = {
        "memory_psi_some_10": None, "memory_psi_some_60": None,
        "memory_psi_some_300": None, "memory_psi_some_total_us": None,
        "memory_psi_full_10": None, "memory_psi_full_60": None,
        "memory_psi_full_300": None, "memory_psi_full_total_us": None,
    }
    try:
        for line in Path(pressure_path).read_text(encoding="utf-8").splitlines():
            fields = line.split()
            if not fields or fields[0] not in {"some", "full"}:
                continue
            values = {}
            for item in fields[1:]:
                key, separator, raw = item.partition("=")
                if not separator:
                    continue
                try:
                    values[key] = float(raw)
                except ValueError:
                    continue
            prefix = "memory_psi_" + fields[0]
            for window in ("avg10", "avg60", "avg300"):
                value = values.get(window)
                result[prefix + "_" + window.removeprefix("avg")] = value if value is not None and math.isfinite(value) and 0 <= value <= 100 else None
            total_raw = next((item.partition("=")[2] for item in fields[1:] if item.startswith("total=")), None)
            try:
                total = int(total_raw) if total_raw is not None else None
            except ValueError:
                total = None
            result[prefix + "_total_us"] = total if total is not None and total >= 0 else None
    except (OSError, UnicodeError):
        pass
    return result


def _cpu(sys_root="/sys"):
    global _previous_cpu
    result = {"cpu_utilization_percent": None, "cpu_logical_cores": os.cpu_count(),
              "cpu_frequency_avg_mhz": None, "cpu_frequency_max_mhz": None,
              "load_average_1m": None, "load_average_5m": None, "load_average_15m": None}
    try:
        fields = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0].split()[1:]
        counters = [int(value) for value in fields]
        idle = counters[3] + (counters[4] if len(counters) > 4 else 0)
        total = sum(counters)
        with _cpu_lock:
            previous = _previous_cpu
            _previous_cpu = (total, idle)
        if previous:
            delta_total, delta_idle = total - previous[0], idle - previous[1]
            if delta_total > 0:
                result["cpu_utilization_percent"] = round(
                    max(0.0, min(100.0, (delta_total - delta_idle) / delta_total * 100)), 1)
    except (OSError, ValueError, IndexError):
        pass
    # Policy-level readings avoid counting a shared frequency once per logical CPU.
    try:
        root = Path(sys_root) / "devices/system/cpu/cpufreq"
        paths = sorted(root.glob("policy*/scaling_cur_freq"))
        if not paths:
            paths = sorted((Path(sys_root) / "devices/system/cpu").glob("cpu*/cpufreq/scaling_cur_freq"))
        frequencies = []
        for path in paths:
            try:
                khz = int(path.read_text(encoding="ascii").strip())
                if 100_000 <= khz <= 10_000_000:
                    frequencies.append(khz / 1000.0)
            except (OSError, ValueError):
                continue
        if frequencies:
            result["cpu_frequency_avg_mhz"] = round(sum(frequencies) / len(frequencies), 1)
            result["cpu_frequency_max_mhz"] = round(max(frequencies), 1)
    except OSError:
        pass
    try:
        load = os.getloadavg()
        result.update({"load_average_1m": load[0], "load_average_5m": load[1],
                       "load_average_15m": load[2]})
    except (OSError, AttributeError):
        pass
    return result


def _gpu_processes(binary):
    try:
        result = subprocess.run(
            [binary, "--query-compute-apps=pid,process_name,used_memory",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, check=True)
        rows = []
        for row in csv.reader(io.StringIO(result.stdout)):
            if len(row) < 3:
                continue
            try:
                pid = int(row[0].strip())
                used = float(row[2].strip())
            except ValueError:
                continue
            # Do not expose raw argv: model-server command lines can contain
            # credentials or other sensitive launch parameters.
            rows.append({"pid": pid, "process_name": row[1].strip(),
                         "memory_used_mib": used})
        return rows
    except (subprocess.SubprocessError, OSError):
        return None



def _decode_gpu_clock_events(value):
    """Decode NVIDIA's clock-event bitmask while preserving textual driver output."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw.casefold() in {"n/a", "[not supported]"}:
        return None
    try:
        try:
            mask = int(raw, 0)
        except ValueError:
            mask = int(raw, 10)
    except ValueError:
        return "None active" if raw.casefold() == "not active" else raw
    if mask < 0:
        return None
    flags = (
        (0x001, "GPU idle"),
        (0x002, "Application clocks setting"),
        (0x004, "Software power cap"),
        (0x008, "Hardware slowdown"),
        (0x010, "Sync boost"),
        (0x020, "Software thermal slowdown"),
        (0x040, "Hardware thermal slowdown"),
        (0x080, "Hardware power brake"),
        (0x100, "Display clocks setting"),
    )
    names = [label for bit, label in flags if mask & bit]
    unknown = mask & ~sum(bit for bit, _ in flags)
    if unknown:
        names.append("Unknown event flags 0x" + format(unknown, "x"))
    return "; ".join(names) if names else "None active"


def sample_nvidia_smi():
    collection_started = time.monotonic()
    sample = {
        "gpu_name": None, "gpu_utilization_percent": None,
        "gpu_memory_used_mib": None, "gpu_memory_total_mib": None,
        "gpu_memory_used_percent": None, "gpu_temperature_c": None,
        "gpu_power_w": None, "gpu_graphics_clock_mhz": None, "gpu_sm_clock_mhz": None, "gpu_memory_clock_mhz": None,
        "gpu_power_limit_w": None, "gpu_memory_controller_utilization_percent": None, "gpu_fan_speed_percent": None, "gpu_clock_event_reasons": None,
        "gpu_processes": [], "gpu_processes_available": False, "gpu_available": False,
    }
    sample.update(_ram())
    sample.update(_memory_pressure())
    sample.update(_swap_activity())
    sample.update(_cpu())
    binary = shutil.which("nvidia-smi")
    if binary:
        query = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
        try:
            result = subprocess.run([binary, f"--query-gpu={query}",
                "--format=csv,noheader,nounits"], capture_output=True, text=True,
                timeout=3, check=True)
            rows = list(csv.reader(io.StringIO(result.stdout)))
            if rows and len(rows[0]) >= 6:
                fields = [value.strip() for value in rows[0]]
                def number(value):
                    try:
                        return float(value)
                    except (ValueError, TypeError):
                        return None
                used, total = number(fields[2]), number(fields[3])
                sample.update({
                    "gpu_name": fields[0],
                    "gpu_utilization_percent": number(fields[1]),
                    "gpu_memory_used_mib": used,
                    "gpu_memory_total_mib": total,
                    "gpu_memory_used_percent": (used / total * 100) if used is not None and total else None,
                    "gpu_temperature_c": number(fields[4]),
                    "gpu_power_w": number(fields[5]),
                    "gpu_available": True,
                })
                processes = _gpu_processes(binary)
                sample["gpu_processes_available"] = processes is not None
                sample["gpu_processes"] = processes or []
                # Optional operating-state fields must never make core telemetry fail.
                try:
                    clock_fields = "clocks.current.graphics,clocks.current.sm,clocks.current.memory,power.limit,utilization.memory"
                    try:
                        clocks = subprocess.run(
                            [binary, f"--query-gpu={clock_fields},clocks_event_reasons.active",
                             "--format=csv,noheader,nounits"],
                            capture_output=True, text=True, timeout=1.5, check=True)
                    except subprocess.SubprocessError:
                        # R535+ uses clocks_event_reasons; older drivers use the legacy spelling.
                        clocks = subprocess.run(
                            [binary, f"--query-gpu={clock_fields},clocks_throttle_reasons.active",
                             "--format=csv,noheader,nounits"],
                            capture_output=True, text=True, timeout=1.5, check=True)
                    clock_rows = list(csv.reader(io.StringIO(clocks.stdout)))
                    if clock_rows and len(clock_rows[0]) >= 6:
                        values = [value.strip() for value in clock_rows[0]]
                        def optional_number(value):
                            try:
                                number = float(value)
                                return number if math.isfinite(number) and number >= 0 else None
                            except (ValueError, TypeError):
                                return None
                        sample["gpu_graphics_clock_mhz"] = optional_number(values[0])
                        sample["gpu_sm_clock_mhz"] = optional_number(values[1])
                        sample["gpu_memory_clock_mhz"] = optional_number(values[2])
                        sample["gpu_power_limit_w"] = optional_number(values[3])
                        memory_utilization = optional_number(values[4])
                        sample["gpu_memory_controller_utilization_percent"] = memory_utilization if memory_utilization is not None and memory_utilization <= 100 else None
                        sample["gpu_clock_event_reasons"] = _decode_gpu_clock_events(values[5])
                except (subprocess.SubprocessError, OSError, IndexError):
                    pass
                # Fan telemetry is independent: unsupported fan queries must not
                # hide clocks, power, or memory activity from otherwise capable drivers.
                try:
                    fan = subprocess.run(
                        [binary, "--query-gpu=fan.speed", "--format=csv,noheader,nounits"],
                        capture_output=True, text=True, timeout=1.5, check=True)
                    fan_rows = list(csv.reader(io.StringIO(fan.stdout)))
                    if fan_rows and fan_rows[0]:
                        try:
                            speed = float(fan_rows[0][0].strip())
                            if math.isfinite(speed) and 0 <= speed <= 100:
                                sample["gpu_fan_speed_percent"] = speed
                        except (ValueError, TypeError):
                            pass
                except (subprocess.SubprocessError, OSError, IndexError):
                    pass
        except (subprocess.SubprocessError, OSError, IndexError):
            pass
    # Timestamp only after every bounded probe has completed. Admission freshness
    # must describe when this complete snapshot became available, not when it began.
    sample["sampled_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    sample["collection_duration_seconds"] = round(max(0.0, time.monotonic() - collection_started), 6)
    return sample


class ResourceMonitor:
    def __init__(self, interval, callback, sampler=None):
        self.interval, self.callback = interval, callback
        self.sampler = sampler
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            try:
                self.callback((self.sampler or sample_nvidia_smi)())
            except Exception:
                pass
            self.stop_event.wait(self.interval)

    def stop(self):
        self.stop_event.set()
        thread = self.thread
        if thread is None or not thread.is_alive():
            self.thread = None
            return
        if thread is threading.current_thread():
            raise RuntimeError("ResourceMonitor.stop() cannot be called from its worker thread")
        interrupted = False
        unexpected = None
        while thread.is_alive():
            try:
                thread.join()
            except KeyboardInterrupt:
                interrupted = True
            except BaseException as exc:  # Defensive: keep waiting even if join is interrupted unexpectedly.
                unexpected = exc
        self.thread = None
        if unexpected is not None:
            raise unexpected
        if interrupted:
            raise KeyboardInterrupt
