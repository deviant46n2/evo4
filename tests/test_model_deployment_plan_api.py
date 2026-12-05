import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evo_core.api import create_app


class ModelDeploymentPlanApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        config = root / "config.toml"
        config.write_text(
            f'[server]\nbase_url="http://127.0.0.1:18997/v1"\nmodel="test-model"\n'
            f'[experiment]\ndatabase="{root / "evo.sqlite3"}"\n',
            encoding="utf-8",
        )
        self.app = create_app(config)

    def tearDown(self):
        self.app.state.assistant.close()
        self.app.state.lab_db.close()
        self.temp.cleanup()

    def _route(self):
        def iter_routes(routes):
            for route in routes:
                included = getattr(route, "original_router", None)
                if included is not None:
                    yield from iter_routes(included.routes)
                else:
                    yield route
        return next(
            route.endpoint for route in iter_routes(self.app.routes)
            if getattr(route, "path", None) == "/api/v1/hardware/model-deployment-plan"
            and "GET" in (getattr(route, "methods", None) or set())
        )

    def test_endpoint_passes_hardware_and_requested_quantization(self):
        report = {"repositories": [], "quantization_sets": []}
        expected = {"proposal": {"status": "blocked_incomplete_discovery"}}
        sample = {"sampled_at": "now"}
        with (
            patch("evo_core.api.sample_nvidia_smi", return_value=sample),
            patch("evo_core.api.build_discovery_report", return_value=report) as discover,
            patch("evo_core.api.build_deployment_plan", return_value=expected) as plan,
        ):
            result = self._route()(destination="/tmp/models", quantization="Q5_K_M")
        self.assertIs(result, expected)
        discover.assert_called_once_with(destination_path="/tmp/models", hardware_sample=sample)
        plan.assert_called_once_with(report, target_quantization="Q5_K_M")

    def test_endpoint_degrades_to_unknown_hardware_on_probe_failure(self):
        report = {}
        expected = {"proposal": {"status": "blocked_incomplete_discovery"}}
        with (
            patch("evo_core.api.sample_nvidia_smi", side_effect=OSError("unavailable")),
            patch("evo_core.api.build_discovery_report", return_value=report) as discover,
            patch("evo_core.api.build_deployment_plan", return_value=expected),
        ):
            result = self._route()()
        self.assertIs(result, expected)
        discover.assert_called_once_with(
            destination_path="/mnt/evo-ssd/evo/models", hardware_sample={}
        )


if __name__ == "__main__":
    unittest.main()
