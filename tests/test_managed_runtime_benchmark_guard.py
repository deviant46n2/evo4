import threading
import unittest

try:
    from fastapi import HTTPException
    from evo_core.managed_runtime_api import _serialize_runtime_benchmark
    AVAILABLE = True
except ImportError:
    AVAILABLE = False


@unittest.skipUnless(AVAILABLE, "FastAPI desktop dependencies are not installed")
class ManagedRuntimeBenchmarkSerializationTests(unittest.TestCase):
    def test_stop_style_endpoint_shares_measurement_lock(self):
        lock = threading.Lock()
        calls = []

        @_serialize_runtime_benchmark(lock=lock)
        def stop_endpoint(runtime_id):
            calls.append(runtime_id)
            return {"runtime_id": runtime_id, "status": "stopped"}

        self.assertTrue(lock.acquire(blocking=False))
        try:
            with self.assertRaises(HTTPException) as active_measurement:
                stop_endpoint("runtime-1")
            self.assertEqual(active_measurement.exception.status_code, 409)
            self.assertEqual(calls, [])
        finally:
            lock.release()

        self.assertEqual(
            stop_endpoint("runtime-1"),
            {"runtime_id": "runtime-1", "status": "stopped"},
        )
        self.assertEqual(calls, ["runtime-1"])
        self.assertFalse(lock.locked())

    def test_overlapping_benchmarks_on_host_are_rejected_and_lock_releases(self):
        lock = threading.Lock()
        started = threading.Event()
        release = threading.Event()
        results = []

        @_serialize_runtime_benchmark(lock=lock)
        def endpoint(runtime_id, payload):
            started.set()
            if not release.wait(3):
                raise AssertionError("test did not release the first benchmark")
            return {"runtime_id": runtime_id, "payload": payload}

        worker = threading.Thread(
            target=lambda: results.append(endpoint("runtime-1", {"run": 1})),
        )
        worker.start()
        self.assertTrue(started.wait(1))

        with self.assertRaises(HTTPException) as same_runtime:
            endpoint("runtime-1", {"run": 2})
        self.assertEqual(same_runtime.exception.status_code, 409)

        # Host-wide serialization also blocks a different runtime so shared
        # GPU/RAM contention cannot contaminate benchmark measurements.
        with self.assertRaises(HTTPException) as other_runtime:
            endpoint("runtime-2", {"run": 3})
        self.assertEqual(other_runtime.exception.status_code, 409)

        release.set()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results, [{"runtime_id": "runtime-1", "payload": {"run": 1}}])
        self.assertFalse(lock.locked())

        # The lock is reusable after the original benchmark has completed.
        release.set()
        self.assertEqual(
            endpoint("runtime-1", {"run": 4}),
            {"runtime_id": "runtime-1", "payload": {"run": 4}},
        )
        self.assertFalse(lock.locked())


if __name__ == "__main__":
    unittest.main()
