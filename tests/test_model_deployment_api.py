import sqlite3
import threading
import unittest

from fastapi import HTTPException

from evo_core.model_deployment_api import (
    ModelDeploymentFitRequest,
    ModelDeploymentLaunchRequest,
    build_model_deployment_router,
)


class ModelDeploymentRouterTests(unittest.TestCase):
    def setUp(self):
        self.acquisition = sqlite3.connect(":memory:")
        self.acquisition.row_factory = sqlite3.Row
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.router = build_model_deployment_router(
            self.acquisition, self.lock, self.db, self.lock, object()
        )

    def tearDown(self):
        self.acquisition.close()
        self.db.close()

    def _endpoint(self, path, method="POST"):
        return next(
            route.endpoint for route in self.router.routes
            if getattr(route, "path", None) == path and method in route.methods
        )

    def test_active_runtime_starts_unconfigured_and_can_be_cleared(self):
        active = self._endpoint("/api/v1/hardware/model-deployments/active", "GET")
        clear = self._endpoint("/api/v1/hardware/model-deployments/active", "DELETE")
        self.assertEqual(active(), {"active": False})
        self.assertEqual(clear(), {"active": False, "runtime_stopped": False})

    def test_fit_preview_requires_completed_model_and_backend_jobs(self):
        fit = self._endpoint("/api/v1/hardware/model-deployments/fit-preview")
        request = ModelDeploymentFitRequest(
            model_acquisition_job_id="missing-model",
            backend_install_job_id="missing-backend",
        )
        with self.assertRaises(HTTPException) as error:
            fit(request)
        self.assertEqual(error.exception.status_code, 409)

    def test_launch_requires_explicit_approval_and_a_current_proposal(self):
        launch = self._endpoint("/api/v1/hardware/model-deployments/{proposal_id}/launch")
        denied = ModelDeploymentLaunchRequest(approved=False, fingerprint="a" * 64)
        with self.assertRaises(HTTPException) as error:
            launch("missing-proposal", denied)
        self.assertEqual(error.exception.status_code, 409)
        approved = ModelDeploymentLaunchRequest(approved=True, fingerprint="a" * 64)
        with self.assertRaises(HTTPException) as error:
            launch("missing-proposal", approved)
        self.assertEqual(error.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
