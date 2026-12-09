"""Startup wiring for the D-039 model-runtime surfaces (batches 1 + 2).

The batch tests exercised the console store and the configuration-runtime
resolver with test-constructed parameters; nothing exercised create_app's
own wiring. These integration checks boot the real app against a temp
config and prove, through app state only:

- startup initializes the durable model_server_launches store (batch 1);
- startup registers the configuration-runtime route (batch 2);
- the route resolves a real configuration end-to-end through the wired
  store/lab connections — honest not-running status and an honest
  no-match reason for a model name that cannot exist on any host;
- an unknown configuration is a 404, not a crash.
"""
import socket
import tempfile
import unittest
from pathlib import Path

try:
    from fastapi import HTTPException
    from evo_core.ai_configurations import create_configuration
    from evo_core.api import create_app
    WIRING_AVAILABLE = True
except ImportError:
    WIRING_AVAILABLE = False

DEFINITION = {
    "schema_version": 2,
    "components": {
        "primary_model": {
            "type": "model",
            "component_version": 1,
            "adapter": {"id": "openai_compatible_chat", "contract_version": 1},
            "settings": {"endpoint": "http://127.0.0.1:1/v1",
                         "model": "wiring-test-model", "timeout_seconds": 30},
        },
        "assistant": {
            "type": "assistant_runtime",
            "component_version": 1,
            "adapter": {"id": "evo_assistant_runtime", "contract_version": 1},
            "settings": {
                "model_component": "primary_model",
                "persona_prompt": "Be careful.",
                "max_output_tokens": 256,
                "temperature": 0.0,
                "context_window_tokens": 4096,
                "history_messages": 4,
                "max_history_chars": 4000,
                "memory_limit": 4,
            },
        },
    },
    "entrypoints": {"assistant": "assistant"},
}


def _free_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


@unittest.skipUnless(WIRING_AVAILABLE, "FastAPI desktop dependencies are not installed")
class D039StartupWiringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        config = root / "config.toml"
        config.write_text(
            f'[server]\nbase_url="http://user:secret@127.0.0.1:18997/v1?api_key=secret"\nmodel="test-model"\n'
            f'[experiment]\ndatabase="{root / "evo.sqlite3"}"\n',
            encoding="utf-8",
        )
        self.app = create_app(config)

    def _all_routes(self):
        # FastAPI >=0.137 keeps included routers as lazy _IncludedRouter
        # nodes instead of flattening their APIRoutes into app.routes
        # (same walk as tests/test_hardware_api.py).
        def iter_routes(routes):
            for route in routes:
                included = getattr(route, "original_router", None)
                if included is not None:
                    yield from iter_routes(included.routes)
                else:
                    yield route
        return list(iter_routes(self.app.routes))

    def _route(self, path):
        return next(route.endpoint for route in self._all_routes()
                    if getattr(route, "path", None) == path)

    def tearDown(self):
        self.app.state.assistant.close()
        self.app.state.lab_db.close()
        self.app.state.store.close()
        self.temp.cleanup()

    def test_startup_initializes_the_durable_launch_store(self):
        rows = self.app.state.lab_db.connection.execute(
            "SELECT name FROM sqlite_master"
            " WHERE type='table' AND name='model_server_launches'").fetchall()
        self.assertEqual(len(rows), 1)

    def test_startup_registers_the_configuration_runtime_route(self):
        paths = {getattr(route, "path", None) for route in self._all_routes()}
        self.assertIn("/api/v1/configurations/{configuration_id}/runtime", paths)

    def test_configuration_runtime_resolves_end_to_end_through_wired_app(self):
        port = _free_port()
        definition = {**DEFINITION, "components": {
            **DEFINITION["components"],
            "primary_model": {
                **DEFINITION["components"]["primary_model"],
                "settings": {**DEFINITION["components"]["primary_model"]["settings"],
                             "endpoint": f"http://127.0.0.1:{port}/v1"},
            },
        }}
        created = create_configuration(self.app.state.store, definition,
                                       name="wired")
        configuration_id = created["configuration"]["configuration_id"]
        payload = self._route("/api/v1/configurations/{configuration_id}/runtime")(
            configuration_id=configuration_id)
        self.assertEqual(payload["configuration_id"], configuration_id)
        self.assertEqual(payload["status"], "active")
        self.assertEqual(len(payload["backing"]), 1)
        backing = payload["backing"][0]
        self.assertEqual(backing["port"], port)
        self.assertEqual(backing["server"]["state"], "not-running")
        # The model name cannot exist on any host: the resolver must say so
        # honestly rather than offer an inert or guessed Start.
        self.assertIsNone(backing["launch"])
        self.assertIn("wiring-test-model", backing["not_launchable_reason"])

    def test_unknown_configuration_is_a_404_through_the_wired_app(self):
        with self.assertRaises(HTTPException) as ctx:
            self._route("/api/v1/configurations/{configuration_id}/runtime")(
                configuration_id="does-not-exist")
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()