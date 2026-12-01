"""Bounded system-wide resource measurements for Evo-managed executions.

These measurements describe the host during an execution window. They are not
process-attributed measurements and must never be presented as such.
"""
import math
import threading

_METRICS = (
    "gpu_memory_used_mib",
    "ram_used_mib",
    "gpu_utilization_percent",
    "cpu_utilization_percent",
    "gpu_temperature_c",
    "gpu_power_w",
)


def summarize_resource_samples(samples, *, errors=0, interval_seconds=1.0):
    """Return a compact, JSON-safe peak summary from system telemetry samples."""
    peaks = {key: None for key in _METRICS}
    metric_sample_counts = {key: 0 for key in _METRICS}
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
        "limitations": [
            "Measurements include other workloads running during the window.",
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
                # Retain only compact numeric/timestamp fields, not process lists.
                self._samples.append({key: value.get(key) for key in (*_METRICS, "sampled_at")})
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
