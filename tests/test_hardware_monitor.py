import tempfile
import unittest
from pathlib import Path

from evo_experiments.monitor import _ram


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
            meminfo.write_text("MemTotal: 1024 kB\\nMemAvailable: 512 kB\\nSwapTotal: 2048 kB\\n")
            result = _ram(meminfo)
        self.assertEqual(result["swap_total_bytes"], 2048 * 1024)
        self.assertIsNone(result["swap_available_bytes"])
        self.assertIsNone(result["swap_used_bytes"])

    def test_ram_probe_reports_zero_swap_without_division_by_zero(self):
        with tempfile.TemporaryDirectory() as root:
            meminfo = Path(root) / "meminfo"
            meminfo.write_text("MemTotal: 1024 kB\nMemAvailable: 512 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
            result = _ram(meminfo)
        self.assertEqual(result["swap_used_mib"], 0)
        self.assertIsNone(result["swap_used_percent"])


if __name__ == "__main__":
    unittest.main()
