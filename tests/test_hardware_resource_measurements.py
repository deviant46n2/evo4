import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from evo_experiments.execution import (
    TABLE_SQL, get_execution, initialize_execution, save_execution_measurements,
)
from evo_experiments.resource_measurements import (
    ResourceMeasurementCollector, ProcessGroupCPUMeter, attribute_gpu_processes_to_group, attribute_process_group_memory,
    attribute_process_group_pss,
    summarize_resource_samples,
)


class ResourceMeasurementTests(unittest.TestCase):
    def test_process_group_cpu_meter_uses_tick_deltas_and_host_normalization(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "123"
            directory.mkdir()
            def write_stat(user_ticks, system_ticks):
                fields = ["S", "1", "77"] + ["0"] * 8 + [str(user_ticks), str(system_ticks)] + ["0"] * 9
                (directory / "stat").write_text(f"123 (worker) " + " ".join(fields))
            now = [10.0]
            write_stat(100, 50)
            meter = ProcessGroupCPUMeter(77, root, clock=lambda: now[0],
                                         clock_ticks=100, logical_cores=8)
            first = meter.sample()
            self.assertEqual(first["status"], "baseline_established")
            self.assertIsNone(first["cpu_percent"])
            now[0] = 11.0
            write_stat(150, 100)
            second = meter.sample()
        self.assertEqual(second["status"], "attributed")
        self.assertEqual(second["core_equivalents"], 1.0)
        self.assertEqual(second["cpu_percent"], 12.5)

    def test_process_group_cpu_meter_marks_partial_reads_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "123"
            directory.mkdir()
            (directory / "stat").write_text("malformed")
            meter = ProcessGroupCPUMeter(77, root, clock=lambda: 1.0,
                                         clock_ticks=100, logical_cores=4)
            result = meter.sample()
        self.assertEqual(result["status"], "partial_procfs_read")
        self.assertIsNone(result["cpu_percent"])

    def test_summary_separates_process_cpu_from_host_cpu(self):
        result = summarize_resource_samples([
            {"cpu_utilization_percent": 70, "execution_process_cpu_status": "attributed",
             "execution_process_cpu_percent": 12.5, "execution_process_cpu_core_equivalents": 1.0},
            {"cpu_utilization_percent": 90, "execution_process_cpu_status": "baseline_established"},
        ])
        attribution = result["process_cpu_attribution"]
        self.assertEqual(result["peaks"]["cpu_utilization_percent"], 90)
        self.assertEqual(attribution["peak_cpu_percent_of_host_capacity"], 12.5)
        self.assertEqual(attribution["peak_core_equivalents"], 1.0)
        self.assertEqual(attribution["sample_count"], 1)
        self.assertEqual(attribution["status_counts"]["baseline_established"], 1)

    def test_process_group_memory_sums_only_verified_group_rss(self):
        with tempfile.TemporaryDirectory() as root:
            for pid, group, rss_pages in ((123, 77, 256), (124, 88, 512), (125, 77, 128)):
                directory = Path(root) / str(pid)
                directory.mkdir()
                fields = ["S", "1", str(group)] + ["0"] * 18 + [str(rss_pages)]
                (directory / "stat").write_text(f"{pid} (worker (child)) " + " ".join(fields))
            result = attribute_process_group_memory(77, root, page_size=4096)
        self.assertEqual(result, {
            "status": "attributed", "process_count": 2, "memory_used_mib": 1.5
        })

    def test_process_group_pss_apportions_shared_memory_and_ignores_other_groups(self):
        with tempfile.TemporaryDirectory() as root:
            for pid, group, pss_kib in ((123, 77, 1024), (124, 77, 512), (125, 88, 4096)):
                directory = Path(root) / str(pid)
                directory.mkdir()
                fields = ["S", "1", str(group)] + ["0"] * 18 + ["0"]
                (directory / "stat").write_text(f"{pid} (worker (child)) " + " ".join(fields))
                (directory / "smaps_rollup").write_text(
                    f"Rss: 4096 kB\nPss: {pss_kib} kB\n"
                )
            result = attribute_process_group_pss(77, root)
        self.assertEqual(result, {
            "status": "attributed", "process_count": 2, "memory_used_mib": 1.5,
        })

    def test_process_group_pss_fails_closed_when_smaps_rollup_is_missing(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "123"
            directory.mkdir()
            fields = ["S", "1", "77"] + ["0"] * 18 + ["0"]
            (directory / "stat").write_text("123 (worker) " + " ".join(fields))
            result = attribute_process_group_pss(77, root)
        self.assertEqual(result["status"], "partial_procfs_read")
        self.assertIsNone(result["memory_used_mib"])

    def test_process_group_memory_keeps_unreadable_sample_unknown(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "123"
            directory.mkdir()
            (directory / "stat").write_text("malformed")
            result = attribute_process_group_memory(77, root, page_size=4096)
        self.assertEqual(result["status"], "partial_procfs_read")
        self.assertIsNone(result["memory_used_mib"])

    def test_process_group_memory_distinguishes_empty_and_unknown_group(self):
        with tempfile.TemporaryDirectory() as root:
            empty = attribute_process_group_memory(77, root, page_size=4096)
        missing = attribute_process_group_memory(None, page_size=4096)
        self.assertEqual(empty["status"], "no_processes_observed")
        self.assertEqual(empty["memory_used_mib"], 0.0)
        self.assertEqual(missing["status"], "process_group_unavailable")
        self.assertIsNone(missing["memory_used_mib"])

    def test_summary_keeps_process_memory_separate_from_host_ram(self):
        result = summarize_resource_samples([
            {
                "ram_used_mib": 12000,
                "execution_process_memory_status": "attributed",
                "execution_process_memory_used_mib": 800,
                "execution_process_count": 3,
            },
            {
                "ram_used_mib": 13000,
                "execution_process_memory_status": "partial_procfs_read",
                "execution_process_memory_used_mib": None,
                "execution_process_count": 2,
            },
        ])
        self.assertEqual(result["peaks"]["ram_used_mib"], 13000)
        attribution = result["process_memory_attribution"]
        self.assertEqual(attribution["peak_memory_used_mib"], 800)
        self.assertEqual(attribution["peak_process_count"], 3)
        self.assertEqual(attribution["sample_count"], 1)
        self.assertEqual(attribution["status_counts"]["partial_procfs_read"], 1)
    def test_gpu_process_attribution_requires_verified_process_group_membership(self):
        with tempfile.TemporaryDirectory() as root:
            for pid, group in ((123, 77), (124, 88), (125, 77)):
                directory = Path(root) / str(pid)
                directory.mkdir()
                (directory / "stat").write_text(
                    f"{pid} (worker (child)) S 1 {group} {group} 0 0 0"
                )
            result = attribute_gpu_processes_to_group([
                {"pid": 123, "memory_used_mib": 400},
                {"pid": 124, "memory_used_mib": 600},
                {"pid": 125, "memory_used_mib": 200},
                {"pid": 123, "memory_used_mib": 400},
                {"pid": 126, "memory_used_mib": 900},
            ], 77, root)
        self.assertEqual(result, {
            "status": "attributed", "process_count": 2, "memory_used_mib": 600.0
        })

    def test_gpu_process_attribution_reports_unknown_group_without_zero(self):
        result = attribute_gpu_processes_to_group(
            [{"pid": 123, "memory_used_mib": 400}], None
        )
        self.assertEqual(result["status"], "process_group_unavailable")
        self.assertIsNone(result["memory_used_mib"])
        self.assertIsNone(result["process_count"])
        unavailable = attribute_gpu_processes_to_group(
            [], 77, probe_available=False
        )
        self.assertEqual(unavailable["status"], "gpu_process_probe_unavailable")
        self.assertIsNone(unavailable["memory_used_mib"])

    def test_summary_separates_attributed_gpu_memory_from_host_peaks(self):
        result = summarize_resource_samples([
            {"gpu_memory_used_mib": 12000,
             "execution_gpu_attribution_status": "attributed",
             "execution_gpu_memory_used_mib": 900,
             "execution_gpu_process_count": 2},
            {"gpu_memory_used_mib": 13000,
             "execution_gpu_attribution_status": "no_gpu_processes_observed",
             "execution_gpu_memory_used_mib": 0,
             "execution_gpu_process_count": 0},
            {"execution_gpu_attribution_status": "process_group_unavailable"},
        ])
        attribution = result["gpu_process_attribution"]
        self.assertEqual(result["peaks"]["gpu_memory_used_mib"], 13000)
        self.assertEqual(attribution["peak_memory_used_mib"], 900)
        self.assertEqual(attribution["peak_process_count"], 2)
        self.assertEqual(attribution["sample_count"], 2)
        self.assertEqual(attribution["status_counts"]["process_group_unavailable"], 1)
        self.assertIn("GPU memory only", " ".join(attribution["limitations"]))

    def test_summary_keeps_host_scope_and_uses_finite_peaks(self):
        result = summarize_resource_samples([
            {"sampled_at": "t1", "gpu_memory_used_mib": 100, "ram_used_mib": 500,
             "gpu_utilization_percent": 20},
            {"sampled_at": "t2", "gpu_memory_used_mib": 150, "ram_used_mib": 450,
             "gpu_utilization_percent": 70, "cpu_utilization_percent": float("nan")},
        ], errors=1)
        self.assertEqual(result["scope"], "system_wide")
        self.assertEqual(result["sample_count"], 2)
        self.assertEqual(result["sample_errors"], 1)
        self.assertEqual(result["peaks"]["gpu_memory_used_mib"], 150)
        self.assertEqual(result["peaks"]["ram_used_mib"], 500)
        self.assertEqual(result["peaks"]["gpu_utilization_percent"], 70)
        self.assertIsNone(result["peaks"]["cpu_utilization_percent"])
        self.assertIn("not attributable", result["attribution"])

    def test_summary_reports_probe_quality_and_per_metric_coverage(self):
        result = summarize_resource_samples([
            {"gpu_memory_used_mib": 100, "ram_used_mib": 500},
            {"gpu_memory_used_mib": 150},
            {"ram_used_mib": 600},
        ], errors=1)
        self.assertEqual(result["sampling_quality"], "probe_errors")
        self.assertEqual(result["sample_attempts"], 4)
        self.assertEqual(result["sample_success_rate_percent"], 75.0)
        self.assertEqual(result["metric_sample_counts"]["gpu_memory_used_mib"], 2)
        self.assertEqual(result["metric_sample_counts"]["ram_used_mib"], 2)
        self.assertEqual(result["metric_sample_counts"]["gpu_temperature_c"], 0)

    def test_summary_distinguishes_single_sample_and_no_samples(self):
        single = summarize_resource_samples([{"ram_used_mib": 10}])
        self.assertEqual(single["sampling_quality"], "single_sample")
        self.assertEqual(single["sample_success_rate_percent"], 100.0)
        empty = summarize_resource_samples([], errors=2)
        self.assertEqual(empty["sampling_quality"], "probe_errors")
        self.assertEqual(empty["sample_count"], 0)
        self.assertEqual(empty["sample_success_rate_percent"], 0.0)
        no_attempts = summarize_resource_samples([])
        self.assertEqual(no_attempts["sampling_quality"], "no_samples")
        self.assertIsNone(no_attempts["sample_success_rate_percent"])

    def test_collector_samples_immediately_and_stops_cleanly(self):
        calls = []
        def sample():
            calls.append(len(calls))
            return {"sampled_at": "now", "ram_used_mib": 42}
        collector = ResourceMeasurementCollector(sample, interval_seconds=0.25)
        collector.start()
        result = collector.stop()
        self.assertGreaterEqual(len(calls), 1)
        self.assertEqual(result["sample_count"], len(calls))
        self.assertEqual(result["peaks"]["ram_used_mib"], 42)

    def test_collector_counts_probe_errors_without_fabricating_zeroes(self):
        collector = ResourceMeasurementCollector(
            lambda: (_ for _ in ()).throw(RuntimeError("probe failed")),
            interval_seconds=0.25,
        )
        collector.start()
        result = collector.stop()
        self.assertGreaterEqual(result["sample_errors"], 1)
        self.assertIsNone(result["peaks"]["gpu_memory_used_mib"])

    def test_interval_rejects_non_finite_or_unbounded_values(self):
        for value in (float("nan"), float("inf"), 0.1, 31, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    ResourceMeasurementCollector(lambda: {}, interval_seconds=value)

    def test_existing_execution_schema_gets_additive_measurement_column(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        legacy_sql = TABLE_SQL.replace(
            ",\n resource_measurements_json TEXT NOT NULL DEFAULT '{}'", ""
        ).replace(",\n process_group_id INTEGER", "")
        db.execute(legacy_sql)
        db.execute(
            """INSERT INTO workload_executions
               (id, argv_json, policy_json, workspace, status, timeout_seconds, created_at)
               VALUES ('legacy-run','[]','[]','/tmp','completed',5,'now')"""
        )
        db.commit()
        initialize_execution(db)
        columns = {row[1] for row in db.execute("PRAGMA table_info(workload_executions)")}
        self.assertIn("resource_measurements_json", columns)
        self.assertIn("process_group_id", columns)
        self.assertIsNone(get_execution(db, "legacy-run")["process_group_id"])
        self.assertEqual(get_execution(db, "legacy-run")["resource_measurements"], {})
        db.close()

    def test_managed_execution_wrapper_persists_live_measurements(self):
        from evo_core.api import _run_execution_with_measurements
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        initialize_execution(db)
        db.execute(
            """INSERT INTO workload_executions
               (id, argv_json, policy_json, workspace, status, timeout_seconds, created_at)
               VALUES ('wrapped-run','[]','[]','/tmp','completed',5,'now')"""
        )
        db.commit()
        sample = {
            "sampled_at": "now", "gpu_memory_used_mib": 128,
            "ram_used_mib": 256, "gpu_utilization_percent": 10,
        }
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample), patch(
            "evo_core.api.run_execution", return_value="execution-result"
        ):
            result = _run_execution_with_measurements(db, lock, "wrapped-run")
        self.assertEqual(result, "execution-result")
        measurements = get_execution(db, "wrapped-run")["resource_measurements"]
        self.assertEqual(measurements["scope"], "system_wide")
        self.assertEqual(measurements["peaks"]["gpu_memory_used_mib"], 128)
        db.close()

    def test_execution_wrapper_attributes_gpu_pids_to_owned_group(self):
        from evo_core.api import _run_execution_with_measurements
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        initialize_execution(db)
        db.execute(
            """INSERT INTO workload_executions
               (id, argv_json, policy_json, workspace, status, timeout_seconds, created_at, pid, process_group_id)
               VALUES ('attributed-run','[]','[]','/tmp','running',5,'now',123,77)"""
        )
        db.commit()
        sample = {
            "sampled_at": "now", "gpu_memory_used_mib": 12000,
            "gpu_processes": [{"pid": 456, "memory_used_mib": 700}],
            "gpu_processes_available": True,
        }
        attributed = {"status": "attributed", "process_count": 1,
                      "memory_used_mib": 700.0}
        process_memory = {"status": "attributed", "process_count": 2,
                          "memory_used_mib": 512.0}
        with patch("evo_core.api.sample_nvidia_smi", return_value=sample), patch(
            "evo_core.api.attribute_gpu_processes_to_group", return_value=attributed
        ), patch(
            "evo_core.api.attribute_process_group_memory", return_value=process_memory
        ), patch("evo_core.api.run_execution", return_value="execution-result"):
            _run_execution_with_measurements(db, lock, "attributed-run")
        measurements = get_execution(db, "attributed-run")["resource_measurements"]
        self.assertEqual(
            measurements["gpu_process_attribution"]["peak_memory_used_mib"], 700.0
        )
        self.assertEqual(
            measurements["gpu_process_attribution"]["peak_process_count"], 1
        )
        self.assertEqual(
            measurements["gpu_process_attribution"]["status_counts"]["attributed"], 1
        )
        self.assertEqual(
            measurements["process_memory_attribution"]["peak_memory_used_mib"], 512.0
        )
        self.assertEqual(
            measurements["process_memory_attribution"]["peak_process_count"], 2
        )
        db.close()

    def test_execution_measurements_persist_through_execution_record(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        lock = threading.RLock()
        initialize_execution(db)
        db.execute(
            """INSERT INTO workload_executions
               (id, argv_json, policy_json, workspace, status, timeout_seconds, created_at)
               VALUES ('run-1','[]','[]','/tmp','completed',5,'now')"""
        )
        db.commit()
        summary = summarize_resource_samples([
            {"sampled_at": "now", "ram_used_mib": 64}
        ])
        save_execution_measurements(db, lock, "run-1", summary)
        row = db.execute(
            "SELECT resource_measurements_json FROM workload_executions WHERE id='run-1'"
        ).fetchone()
        self.assertIn('"scope": "system_wide"', row["resource_measurements_json"])
        decoded = get_execution(db, "run-1")
        self.assertEqual(decoded["resource_measurements"]["scope"], "system_wide")
        self.assertEqual(decoded["resource_measurements"]["peaks"]["ram_used_mib"], 64)
        with self.assertRaises(ValueError):
            save_execution_measurements(db, lock, "missing", summary)
        with self.assertRaises(ValueError):
            save_execution_measurements(db, lock, "run-1", {"scope": "process"})
        db.close()


if __name__ == "__main__":
    unittest.main()
