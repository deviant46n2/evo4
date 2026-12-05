import unittest
from unittest.mock import patch
from evo_core.api import create_app

class ModelDeploymentPlanApiTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()

    def tearDown(self):
        assistant = getattr(self.app.state, "assistant", None)
        if assistant is not None:
            assistant.close()
        lab_db = getattr(self.app.state, "lab_db", None)
        if lab_db is not None:
            lab_db.close()

    def _route(self):
        return next(
            route.endpoint for route in self.app.routes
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
