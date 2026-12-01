import tempfile
import unittest
from pathlib import Path

from evo_experiments.monitor import _memory_pressure, _ram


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
                "some avg10=2.50 avg60=1.25 avg300=0.50 total=123456\\n"
                "full avg10=0.75 avg60=0.25 avg300=0.10 total=45678\\n"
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
            pressure.write_text("some avg10=nan avg60=bad total=not-a-number\\n")
            result = _memory_pressure(pressure)
        self.assertIsNone(result["memory_psi_some_10"])
        self.assertIsNone(result["memory_psi_some_60"])
        self.assertIsNone(result["memory_psi_some_300"])
        self.assertIsNone(result["memory_psi_some_total_us"])
        self.assertIsNone(result["memory_psi_full_10"])


    def test_memory_pressure_rejects_out_of_range_percentages(self):
        with tempfile.TemporaryDirectory() as root:
            pressure = Path(root) / "memory"
            pressure.write_text("some avg10=101 avg60=-1 avg300=0 total=10\\n")
            result = _memory_pressure(pressure)
        self.assertIsNone(result["memory_psi_some_10"])
        self.assertIsNone(result["memory_psi_some_60"])
        self.assertEqual(result["memory_psi_some_300"], 0)

    def test_memory_pressure_missing_file_is_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            result = _memory_pressure(Path(root) / "missing")
        self.assertTrue(all(value is None for value in result.values()))

    def test_ram_probe_reports_zero_swap_without_division_by_zero(self):
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text("MemTotal: 1024 kB\nMemAvailable: 512 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
            result = _ram(meminfo)
        self.assertEqual(result["swap_used_mib"], 0)
        self.assertIsNone(result["swap_used_percent"])


if __name__ == "__main__":
    unittest.main()
