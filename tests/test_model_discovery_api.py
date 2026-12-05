"""Contract tests for the read-only model-discovery API endpoint."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from evo_core.api import create_app
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False


@unittest.skipUnless(FASTAPI_AVAILABLE, "FastAPI desktop dependencies are not installed")
class ModelDiscoveryApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.config = root / "config.toml"
        self.config.write_text(
            f'[server]\nbase_url="http://127.0.0.1:18997/v1"\nmodel="test-model"\n'
            f'[experiment]\ndatabase="{root / "evo.sqlite3"}"\n',
            encoding="utf-8",
        )
        self.app = create_app(self.config)

    def tearDown(self):
        self.app.state.assistant.close()
        self.app.state.lab_db.close()
        self.temp.cleanup()

    def _route(self, path, method):
        def iter_routes(routes):
            for route in routes:
                included = getattr(route, "original_router", None)
                if included is not None:
                    yield from iter_routes(included.routes)
                else:
                    yield route

        return next(
            route.endpoint for route in iter_routes(self.app.routes)
            if getattr(route, "path", None) == path
            and method in (getattr(route, "methods", None) or set())
        )

    def test_model_discovery_endpoint_passes_destination_and_live_hardware_sample(self):
        destination = str(Path(self.temp.name) / "models-not-created")
        sample = {
            "gpu_name": "Test GPU",
            "gpu_memory_total_mib": 16384,
            "gpu_memory_used_mib": 1024,
        }
        expected = {
            "status": "ok",
            "mutations_performed": False,
            "candidates": [],
        }
        with (
            patch("evo_core.api.sample_nvidia_smi", return_value=sample),
            patch("evo_core.api.build_discovery_report", return_value=expected) as build,
        ):
            result = self._route("/api/v1/hardware/model-discovery", "GET")(
                destination=destination
            )

        self.assertIs(result, expected)
        build.assert_called_once_with(
            destination_path=destination,
            hardware_sample=sample,
        )
        self.assertFalse(Path(destination).exists())

    def test_model_discovery_endpoint_degrades_to_unknown_hardware_on_probe_failure(self):
        expected = {"status": "partial", "mutations_performed": False}
        with (
            patch("evo_core.api.sample_nvidia_smi", side_effect=OSError("probe unavailable")),
            patch("evo_core.api.build_discovery_report", return_value=expected) as build,
        ):
            result = self._route("/api/v1/hardware/model-discovery", "GET")()

        self.assertIs(result, expected)
        build.assert_called_once_with(
            destination_path="/mnt/evo-ssd/evo/models",
            hardware_sample={},
        )


if __name__ == "__main__":
    unittest.main()
