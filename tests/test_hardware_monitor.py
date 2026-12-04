import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from evo_experiments.monitor import _cpu, _memory_pressure, _ram, _swap_activity, sample_nvidia_smi


class HardwareMonitorTests(unittest.TestCase):
    def test_ram_probe_reports_swap_capacity_and_usage(self):
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text(
                "MemTotal:       32768000 kB\n"
                "MemAvailable:   16384000 kB\n"
                "SwapTotal:      67108864 kB\n"
                "SwapFree:       33554432 kB\n"
            )
            result = _ram(meminfo)
        self.assertEqual(result["ram_total_bytes"], 32768000 * 1024)
        self.assertEqual(result["swap_total_bytes"], 67108864 * 1024)
        self.assertEqual(result["swap_available_bytes"], 33554432 * 1024)
        self.assertEqual(result["swap_used_bytes"], 33554432 * 1024)
        self.assertEqual(result["swap_used_mib"], 32768)
        self.assertEqual(result["swap_used_percent"], 50)

    def test_ram_probe_keeps_missing_swap_telemetry_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text("MemTotal: 1024 kB\nMemAvailable: 512 kB\n")
            result = _ram(meminfo)
        self.assertIsNone(result["swap_total_bytes"])
        self.assertIsNone(result["swap_used_mib"])
        self.assertIsNone(result["swap_used_percent"])

    def test_ram_probe_does_not_treat_missing_swap_free_as_zero(self):
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text("MemTotal: 1024 kB\nMemAvailable: 512 kB\nSwapTotal: 2048 kB\n")
            result = _ram(meminfo)
        self.assertEqual(result["swap_total_bytes"], 2048 * 1024)
        self.assertIsNone(result["swap_available_bytes"])
        self.assertIsNone(result["swap_used_bytes"])


    def test_memory_pressure_reads_some_and_full_windows(self):
        with tempfile.TemporaryDirectory() as root:
            pressure = Path(root) / "memory"
            pressure.write_text(
                "some avg10=2.50 avg60=1.25 avg300=0.50 total=123456\n"
                "full avg10=0.75 avg60=0.25 avg300=0.10 total=45678\n"
            )
            result = _memory_pressure(pressure)
        self.assertEqual(result["memory_psi_some_10"], 2.5)
        self.assertEqual(result["memory_psi_some_60"], 1.25)
        self.assertEqual(result["memory_psi_some_300"], 0.5)
        self.assertEqual(result["memory_psi_some_total_us"], 123456)
        self.assertEqual(result["memory_psi_full_10"], 0.75)
        self.assertEqual(result["memory_psi_full_total_us"], 45678)

    def test_memory_pressure_keeps_missing_or_invalid_windows_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            pressure = Path(root) / "memory"
            pressure.write_text("some avg10=nan avg60=bad total=not-a-number\n")
            result = _memory_pressure(pressure)
        self.assertIsNone(result["memory_psi_some_10"])
        self.assertIsNone(result["memory_psi_some_60"])
        self.assertIsNone(result["memory_psi_some_300"])
        self.assertIsNone(result["memory_psi_some_total_us"])
        self.assertIsNone(result["memory_psi_full_10"])


    def test_memory_pressure_rejects_out_of_range_percentages(self):
        with tempfile.TemporaryDirectory() as root:
            pressure = Path(root) / "memory"
            pressure.write_text("some avg10=101 avg60=-1 avg300=0 total=10\n")
            result = _memory_pressure(pressure)
        self.assertIsNone(result["memory_psi_some_10"])
        self.assertIsNone(result["memory_psi_some_60"])
        self.assertEqual(result["memory_psi_some_300"], 0)

    def test_memory_pressure_missing_file_is_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            result = _memory_pressure(Path(root) / "missing")
        self.assertTrue(all(value is None for value in result.values()))

    def test_gpu_clock_event_bitmask_decodes_multiple_and_unknown_flags(self):
        from evo_experiments.monitor import _decode_gpu_clock_events
        self.assertEqual(
            _decode_gpu_clock_events("0x0000000000000044"),
            "Software power cap; Hardware thermal slowdown",
        )
        self.assertEqual(
            _decode_gpu_clock_events("0x0000000000000200"),
            "Unknown event flags 0x200",
        )
        self.assertEqual(_decode_gpu_clock_events("0"), "None active")
        self.assertIsNone(_decode_gpu_clock_events("N/A"))

    def test_gpu_operating_state_is_optional_and_does_not_hide_core_telemetry(self):
        responses = [
            SimpleNamespace(stdout="NVIDIA Test, 50, 4096, 16384, 65, 180\n"),
            SimpleNamespace(stdout="123, llama-server, 3000\n"),
            SimpleNamespace(stdout="2400, 2350, 9000, 300, 72, 0x0000000000000004\n"),
            SimpleNamespace(stdout="65\n"),
        ]
        with patch("evo_experiments.monitor.shutil.which", return_value="/usr/bin/nvidia-smi"), \
             patch("evo_experiments.monitor.subprocess.run", side_effect=responses):
            result = sample_nvidia_smi()
        self.assertTrue(result["gpu_available"])
        self.assertGreaterEqual(result["collection_duration_seconds"], 0)
        self.assertEqual(result["gpu_graphics_clock_mhz"], 2400)
        self.assertEqual(result["gpu_sm_clock_mhz"], 2350)
        self.assertEqual(result["gpu_memory_clock_mhz"], 9000)
        self.assertEqual(result["gpu_power_limit_w"], 300)
        self.assertEqual(result["gpu_memory_controller_utilization_percent"], 72)
        self.assertEqual(result["gpu_fan_speed_percent"], 65)
        self.assertEqual(result["gpu_clock_event_reasons"], "Software power cap")
        self.assertEqual(result["gpu_processes"][0]["pid"], 123)

    def test_gpu_fan_probe_failure_does_not_hide_clock_telemetry(self):
        responses = [
            SimpleNamespace(stdout="NVIDIA Test, 50, 4096, 16384, 65, 180\n"),
            SimpleNamespace(stdout="123, llama-server, 3000\n"),
            SimpleNamespace(stdout="2400, 2350, 9000, 300, 72, 0x0000000000000004\n"),
            __import__("subprocess").CalledProcessError(1, "nvidia-smi"),
        ]
        with patch("evo_experiments.monitor.shutil.which", return_value="/usr/bin/nvidia-smi"), \
             patch("evo_experiments.monitor.subprocess.run", side_effect=responses):
            result = sample_nvidia_smi()
        self.assertEqual(result["gpu_graphics_clock_mhz"], 2400)
        self.assertIsNone(result["gpu_fan_speed_percent"])

    def test_gpu_operating_state_falls_back_to_legacy_throttle_field(self):
        responses = [
            SimpleNamespace(stdout="NVIDIA Test, 50, 4096, 16384, 65, 180\n"),
            SimpleNamespace(stdout="123, llama-server, 3000\n"),
            __import__("subprocess").CalledProcessError(1, "nvidia-smi"),
            SimpleNamespace(stdout="2400, 2350, 9000, 300, 72, 0x0000000000000040\n"),
            SimpleNamespace(stdout="N/A\n"),
        ]
        with patch("evo_experiments.monitor.shutil.which", return_value="/usr/bin/nvidia-smi"), \
             patch("evo_experiments.monitor.subprocess.run", side_effect=responses) as run:
            result = sample_nvidia_smi()
        self.assertEqual(result["gpu_clock_event_reasons"], "Hardware thermal slowdown")
        self.assertIn("clocks_event_reasons.active", run.call_args_list[2].args[0][1])
        self.assertIn("clocks_throttle_reasons.active", run.call_args_list[3].args[0][1])

    def test_gpu_operating_state_failure_keeps_primary_gpu_sample(self):
        responses = [
            SimpleNamespace(stdout="NVIDIA Test, 50, 4096, 16384, 65, 180\n"),
            SimpleNamespace(stdout=""),
        ]
        with patch("evo_experiments.monitor.shutil.which", return_value="/usr/bin/nvidia-smi"), \
             patch("evo_experiments.monitor.subprocess.run", side_effect=responses + [__import__("subprocess").CalledProcessError(1, "nvidia-smi"), __import__("subprocess").CalledProcessError(1, "nvidia-smi"), __import__("subprocess").CalledProcessError(1, "nvidia-smi")]):
            result = sample_nvidia_smi()
        self.assertTrue(result["gpu_available"])
        self.assertIsNone(result["gpu_graphics_clock_mhz"])
        self.assertIsNone(result["gpu_power_limit_w"])
        self.assertIsNone(result["gpu_fan_speed_percent"])

    def test_swap_activity_reports_rates_from_page_counter_deltas(self):
        with tempfile.TemporaryDirectory() as root:
            vmstat = Path(root) / "vmstat"
            vmstat.write_text("pswpin 100\npswpout 200\n")
            with patch("evo_experiments.monitor._previous_swap_activity", None), \
                 patch("evo_experiments.monitor.time.monotonic", side_effect=[10.0, 12.0]), \
                 patch("evo_experiments.monitor.os.sysconf", return_value=4096):
                first = _swap_activity(vmstat)
                vmstat.write_text("pswpin 356\npswpout 328\n")
                second = _swap_activity(vmstat)
        self.assertIsNone(first["swap_in_mib_per_second"])
        self.assertEqual(second["swap_in_mib_per_second"], 0.5)
        self.assertEqual(second["swap_out_mib_per_second"], 0.25)

    def test_swap_activity_counter_reset_returns_unknown_rate(self):
        with tempfile.TemporaryDirectory() as root:
            vmstat = Path(root) / "vmstat"
            vmstat.write_text("pswpin 100\npswpout 200\n")
            with patch("evo_experiments.monitor._previous_swap_activity", None), \
                 patch("evo_experiments.monitor.time.monotonic", side_effect=[10.0, 12.0]), \
                 patch("evo_experiments.monitor.os.sysconf", return_value=4096):
                _swap_activity(vmstat)
                vmstat.write_text("pswpin 2\npswpout 1\n")
                result = _swap_activity(vmstat)
        self.assertIsNone(result["swap_in_mib_per_second"])
        self.assertIsNone(result["swap_out_mib_per_second"])

    def test_cpu_probe_reports_average_and_max_cpufreq_policy(self):
        with tempfile.TemporaryDirectory() as root:
            policy = Path(root) / "devices/system/cpu/cpufreq"
            (policy / "policy0").mkdir(parents=True)
            (policy / "policy1").mkdir()
            (policy / "policy0/scaling_cur_freq").write_text("4200000")
            (policy / "policy1/scaling_cur_freq").write_text("5100000")
            result = _cpu(root)
        self.assertEqual(result["cpu_frequency_avg_mhz"], 4650)
        self.assertEqual(result["cpu_frequency_max_mhz"], 5100)

    def test_cpu_probe_ignores_invalid_cpufreq_values(self):
        with tempfile.TemporaryDirectory() as root:
            policy = Path(root) / "devices/system/cpu/cpufreq/policy0"
            policy.mkdir(parents=True)
            (policy / "scaling_cur_freq").write_text("not-a-frequency")
            result = _cpu(root)
        self.assertIsNone(result["cpu_frequency_avg_mhz"])
        self.assertIsNone(result["cpu_frequency_max_mhz"])

    def test_cpu_ram_and_psi_telemetry_remain_available_without_nvidia_smi(self):
        with patch("evo_experiments.monitor.shutil.which", return_value=None), \
             patch("evo_experiments.monitor._ram", return_value={"ram_available_bytes": 1024}), \
             patch("evo_experiments.monitor._memory_pressure", return_value={"memory_psi_full_10": 0.5}), \
             patch("evo_experiments.monitor._cpu", return_value={"cpu_utilization_percent": 25}):
            result = sample_nvidia_smi()
        self.assertFalse(result["gpu_available"])
        self.assertEqual(result["ram_available_bytes"], 1024)
        self.assertEqual(result["memory_psi_full_10"], 0.5)
        self.assertEqual(result["cpu_utilization_percent"], 25)
        self.assertGreaterEqual(result["collection_duration_seconds"], 0)

    def test_ram_probe_reports_zero_swap_without_division_by_zero(self):
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text("MemTotal: 1024 kB\nMemAvailable: 512 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
            result = _ram(meminfo)
        self.assertEqual(result["swap_used_mib"], 0)
        self.assertIsNone(result["swap_used_percent"])


if __name__ == "__main__":
    unittest.main()
