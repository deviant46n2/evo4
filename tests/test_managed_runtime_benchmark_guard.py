import threading
import unittest

try:
    from fastapi import HTTPException
    from evo_core.managed_runtime_api import _serialize_benchmark_by_runtime
    AVAILABLE = True
except ImportError:
    AVAILABLE = False


@unittest.skipUnless(AVAILABLE, "FastAPI desktop dependencies are not installed")
class ManagedRuntimeBenchmarkSerializationTests(unittest.TestCase):
    def test_overlapping_benchmarks_for_one_runtime_are_rejected(self):
        locks = {}
        guard = threading.RLock()
        started = threading.Event()
        release = threading.Event()
        results = []

        def endpoint(runtime_id, payload):
            started.set()
            if not release.wait(3):
                raise AssertionError("test did not release the first benchmark")
            return {"runtime_id": runtime_id, "payload": payload}

        wrapped = _serialize_benchmark_by_runtime(
            endpoint, locks=locks, guard=guard,
        )
        worker = threading.Thread(
            target=lambda: results.append(wrapped("runtime-1", {"run": 1})),
        )
        worker.start()
        self.assertTrue(started.wait(1))

        with self.assertRaises(HTTPException) as raised:
            wrapped("runtime-1", {"run": 2})
        self.assertEqual(raised.exception.status_code, 409)

        # A different managed runtime remains independently benchmarkable.
        self.assertEqual(
            wrapped("runtime-2", {"run": 3}),
            {"runtime_id": "runtime-2", "payload": {"run": 3}},
        )
        release.set()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results, [{"runtime_id": "runtime-1", "payload": {"run": 1}}])
        self.assertEqual(locks, {})

        # The lock is reusable after the original benchmark has completed.
        self.assertEqual(
            wrapped("runtime-1", {"run": 4}),
            {"runtime_id": "runtime-1", "payload": {"run": 4}},
        )
        self.assertEqual(locks, {})


if __name__ == "__main__":
    unittest.main()
