import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from evo_experiments.db import ResultsDB


class TelemetryPersistenceTests(unittest.TestCase):
    def test_expanded_sample_persists_processes_and_system_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = ResultsDB(Path(tmp) / "results.sqlite3")
            try:
                experiment_id = db.create_experiment({
                    "started_at": "2026-11-21T12:00:00+00:00", "task_id": "smoke",
                    "category": "test", "repetition": 1, "model": "test-model",
                    "base_url": "http://127.0.0.1:18997", "config_json": "{}",
                    "prompt": "hello", "status": "running",
                })
                db.add_sample(experiment_id, {
                    "sampled_at": "2026-11-21T12:00:01+00:00",
                    "gpu_memory_used_mib": 4096, "gpu_memory_used_percent": 25,
                    "gpu_processes": [{"pid": 123, "process_name": "llama-server"}],
                    "gpu_available": True, "cpu_utilization_percent": 40,
                    "cpu_logical_cores": 16, "cpu_frequency_avg_mhz": 4200, "cpu_frequency_max_mhz": 5100, "ram_used_mib": 8192,
                    "ram_total_bytes": 32 * 1024**3, "ram_available_bytes": 24 * 1024**3,
                    "ram_used_bytes": 8 * 1024**3, "ram_used_percent": 25,
                    "load_average_1m": 1.2, "load_average_5m": 1.1,
                    "load_average_15m": 0.9,
                    "memory_psi_some_10": 2.5, "memory_psi_some_60": 1.2,
                    "memory_psi_some_300": 0.5, "memory_psi_full_10": 0.75,
                    "memory_psi_full_60": 0.25, "memory_psi_full_300": 0.1,
                    "swap_used_mib": 32768, "swap_used_percent": 50,
                    "swap_in_mib_per_second": 0.5, "swap_out_mib_per_second": 0.25,
                    "gpu_graphics_clock_mhz": 2400, "gpu_sm_clock_mhz": 2350, "gpu_memory_clock_mhz": 9000,
                    "gpu_power_limit_w": 300, "gpu_memory_controller_utilization_percent": 72, "gpu_fan_speed_percent": 65,
                })
                row = db.connection.execute("SELECT * FROM resource_samples").fetchone()
                self.assertEqual(row["cpu_utilization_percent"], 40)
                self.assertEqual(row["cpu_frequency_avg_mhz"], 4200)
                self.assertEqual(row["cpu_frequency_max_mhz"], 5100)
                self.assertEqual(row["gpu_memory_used_percent"], 25)
                self.assertEqual(json.loads(row["gpu_processes_json"])[0]["pid"], 123)
                self.assertEqual(row["gpu_available"], 1)
                self.assertEqual(row["memory_psi_some_10"], 2.5)
                self.assertEqual(row["memory_psi_full_10"], 0.75)
                self.assertEqual(row["memory_psi_full_300"], 0.1)
                self.assertEqual(row["swap_used_mib"], 32768)
                self.assertEqual(row["swap_used_percent"], 50)
                self.assertEqual(row["swap_in_mib_per_second"], 0.5)
                self.assertEqual(row["swap_out_mib_per_second"], 0.25)
                self.assertEqual(row["gpu_graphics_clock_mhz"], 2400)
                self.assertEqual(row["gpu_sm_clock_mhz"], 2350)
                self.assertEqual(row["gpu_memory_clock_mhz"], 9000)
                self.assertEqual(row["gpu_power_limit_w"], 300)
                self.assertEqual(row["gpu_memory_controller_utilization_percent"], 72)
                self.assertEqual(row["gpu_fan_speed_percent"], 65)
            finally:
                db.close()

    def test_existing_resource_sample_schema_is_migrated(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.sqlite3"
            connection = sqlite3.connect(path)
            connection.executescript("""
                CREATE TABLE experiments (
                    id INTEGER PRIMARY KEY, started_at TEXT NOT NULL,
                    task_id TEXT NOT NULL, category TEXT NOT NULL,
                    repetition INTEGER NOT NULL, model TEXT NOT NULL,
                    base_url TEXT NOT NULL, config_json TEXT NOT NULL,
                    prompt TEXT NOT NULL, status TEXT NOT NULL
                );
                CREATE TABLE resource_samples (
                    id INTEGER PRIMARY KEY, experiment_id INTEGER NOT NULL,
                    sampled_at TEXT NOT NULL, gpu_name TEXT,
                    gpu_utilization_percent REAL, gpu_memory_used_mib REAL,
                    gpu_memory_total_mib REAL, gpu_temperature_c REAL,
                    gpu_power_w REAL, ram_used_mib REAL
                );
            """)
            connection.execute("INSERT INTO experiments (id,started_at,task_id,category,repetition,model,base_url,config_json,prompt,status) VALUES (1,'2026-11-21T12:00:00Z','legacy','test',1,'model','http://localhost','{}','hello','completed')")
            connection.execute("INSERT INTO resource_samples (id,experiment_id,sampled_at,gpu_name,gpu_memory_used_mib) VALUES (7,1,'2026-11-21T12:00:01Z','Legacy GPU',1234)")
            connection.commit()
            connection.close()
            db = ResultsDB(path)
            try:
                columns = {row[1] for row in db.connection.execute("PRAGMA table_info(resource_samples)")}
                self.assertIn("cpu_utilization_percent", columns)
                self.assertIn("gpu_processes_json", columns)
                self.assertIn("ram_used_percent", columns)
                self.assertIn("memory_psi_some_10", columns)
                self.assertIn("memory_psi_full_300", columns)
                self.assertIn("swap_used_mib", columns)
                self.assertIn("swap_used_percent", columns)
                self.assertIn("swap_in_mib_per_second", columns)
                self.assertIn("swap_out_mib_per_second", columns)
                self.assertIn("gpu_graphics_clock_mhz", columns)
                self.assertIn("gpu_sm_clock_mhz", columns)
                self.assertIn("gpu_memory_clock_mhz", columns)
                self.assertIn("gpu_power_limit_w", columns)
                self.assertIn("gpu_memory_controller_utilization_percent", columns)
                self.assertIn("gpu_fan_speed_percent", columns)
                self.assertIn("cpu_frequency_avg_mhz", columns)
                self.assertIn("cpu_frequency_max_mhz", columns)
                legacy = db.connection.execute("SELECT id,gpu_name,gpu_memory_used_mib,memory_psi_full_10 FROM resource_samples WHERE id=7").fetchone()
                self.assertEqual((legacy["id"],legacy["gpu_name"],legacy["gpu_memory_used_mib"]),(7,"Legacy GPU",1234))
                self.assertIsNone(legacy["memory_psi_full_10"])
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
