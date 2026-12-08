"""F2b contract: client-authored sequential plans persist through the real API.

The approved Orchestration direction (10-INTERACTIVE-PRODUCT-IMPLEMENTATION.md
§4) requires a workflow editor whose save persists through a real supported
API. Plan creation was LLM-proposal-only, so a user-authored workflow could
not be stored — a demonstrated gap under D-006. Additive design: when
`steps` are supplied the endpoint skips the provider and builds the same
proposal shape; every create_plan bound and command-policy gate still
applies. Creation of an authored plan does not dispatch provider work, so
the dispatch gate does not apply at creation; execution remains gated at
approve/execute time. The LLM path and its gate are untouched.
"""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evo_core.ai_configurations import create_configuration
from evo_core.api import create_app
from evo_core.platform_registry import initialize_platform_registry
from evo_core.project_checkouts import register_checkout, register_project
from evo_core.workspaces import create_workspace

VALID_DEFINITION = {
    "schema_version": 2,
    "components": {
        "primary_model": {
            "type": "model", "component_version": 1,
            "adapter": {"id": "openai_compatible_chat", "contract_version": 1},
            "settings": {"endpoint": "http://127.0.0.1:18997/v1", "model": "test-model", "timeout_seconds": 30},
        },
        "assistant_runtime": {
            "type": "assistant_runtime", "component_version": 1,
            "adapter": {"id": "evo_assistant_runtime", "contract_version": 1},
            "settings": {
                "model_component": "primary_model", "persona_prompt": "",
                "max_output_tokens": 256, "temperature": 0.0,
                "context_window_tokens": 4096, "history_messages": 4,
                "max_history_chars": 4000, "memory_limit": 2,
            },
        },
        "project_policy": {
            "type": "command_policy", "component_version": 1,
            "adapter": {"id": "evo_command_policy", "contract_version": 1},
            "settings": {"allowed_commands": [["python", "-c"]]},
        },
    },
    "entrypoints": {"assistant": "assistant_runtime"},
}


def make_config(root):
    config = root / "config.toml"
    config.write_text(
        '[server]\nbase_url="http://127.0.0.1:18997"\nmodel="test-model"\n'
        f'[experiment]\ndatabase="{root / "evo.sqlite3"}"\n'
        f'[workspace]\nroot="{root}"\nallowed_commands=[["python","-c"]]\n',
        encoding="utf-8",
    )
    return config


def asgi_request(app, method, path, body=None):
    if "?" in path:
        path_part, query_part = path.split("?", 1)
    else:
        path_part, query_part = path, ""
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": "http", "path": path_part, "raw_path": path_part.encode(),
        "query_string": query_part.encode(), "root_path": "", "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 8000), "state": {},
    }
    payload = b"" if body is None else json.dumps(body).encode()
    messages = []
    request_body_sent = False
    response_complete = asyncio.Event()

    async def receive():
        nonlocal request_body_sent
        if not request_body_sent:
            request_body_sent = True
            return {"type": "http.request", "body": payload, "more_body": False}
        await response_complete.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)
        if message["type"] == "http.response.body" and not message.get("more_body", False):
            response_complete.set()

    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    raw = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    parsed = json.loads(raw) if raw else None
    return status, parsed


def authored_step(**overrides):
    step = {
        "title": "Inspect the workspace",
        "description": "Read the current state before changing anything.",
        "expected_outcome": "Current state understood.",
        "verification": "Inspection output recorded.",
        "verification_commands": [["python", "-c", "print('inspected')"]],
    }
    step.update(overrides)
    return step


class ClientAuthoredPlanApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = create_app(make_config(self.root))
        self.store = self.app.state.store
        initialize_platform_registry(self.store)
        project = register_project(self.store, "Project")
        self.project_id = project["project_id"]
        self.directory = self.root / "checkout"
        self.directory.mkdir()
        checkout = register_checkout(self.store, project["project_id"], self.directory)
        config_result = create_configuration(self.store, VALID_DEFINITION, name="cfg")
        workspace = create_workspace(
            self.store, "Workspace", project["project_id"],
            config_result["configuration"]["configuration_id"],
            config_result["revision"]["revision_id"], checkout_id=checkout["checkout_id"])
        self.workspace_id = workspace["workspace_id"]

    def tearDown(self):
        self.app.state.chat_executor.shutdown(wait=True, cancel_futures=False)
        self.app.state.assistant.close()
        self.app.state.lab_db.close()

    def _post_plan(self, **extra):
        body = {"request": "author a workflow", "workspace_id": self.workspace_id, **extra}
        return asgi_request(self.app, "POST", "/api/v1/agents/plans", body)

    def test_client_authored_plan_persists_with_ordered_steps(self):
        status, body = self._post_plan(
            title="Authored workflow",
            summary="A user-authored sequential workflow.",
            steps=[
                authored_step(title="Inspect", description="Read state.",
                              expected_outcome="Understood", verification="Recorded"),
                authored_step(title="Change", description="Edit one file.",
                              expected_outcome="Edit applied", verification="Tests pass",
                              verification_commands=[["python", "-c", "print('ok')"]]),
            ])
        self.assertEqual(status, 201, body)
        self.assertEqual(body["status"], "proposed")
        self.assertEqual(body["title"], "Authored workflow")
        self.assertEqual(body["summary"], "A user-authored sequential workflow.")
        self.assertEqual([step["position"] for step in body["steps"]], [0, 1])
        self.assertEqual([step["title"] for step in body["steps"]], ["Inspect", "Change"])
        # read back through the detail endpoint (the plan is project-scoped;
        # a global-scope read correctly 404s — scope isolation is intentional)
        scope = f"?project_id={self.project_id}&workspace_id={self.workspace_id}"
        status, detail = asgi_request(self.app, "GET", f"/api/v1/agents/plans/{body['id']}{scope}")
        self.assertEqual(status, 200)
        self.assertEqual(detail["request"], "author a workflow")
        self.assertEqual(len(detail["steps"]), 2)
        self.assertEqual(detail["steps"][1]["verification_commands"], [["python", "-c", "print('ok')"]])

    def test_client_authored_plan_requires_title_and_summary(self):
        status, body = self._post_plan(steps=[authored_step()])
        self.assertEqual(status, 422)
        self.assertIn("title and summary", body["detail"])
        status, body = self._post_plan(title="Only title", steps=[authored_step()])
        self.assertEqual(status, 422)

    def test_client_authored_plan_respects_step_count_bound(self):
        status, body = self._post_plan(title="Too many", summary="s",
                                       steps=[authored_step() for _ in range(13)])
        self.assertEqual(status, 422)
        self.assertIn("1-12 steps", body["detail"])

    def test_client_authored_commands_must_match_allowlist(self):
        status, body = self._post_plan(
            title="Policy", summary="s",
            steps=[authored_step(verification_commands=[["rm", "-rf", "x"]])])
        self.assertEqual(status, 422)
        self.assertIn("command prefixes", body["detail"])

    def test_client_authored_step_requires_verification_command(self):
        status, body = self._post_plan(
            title="Unverified", summary="s",
            steps=[authored_step(verification_commands=[])])
        self.assertEqual(status, 422)
        self.assertIn("verification command", body["detail"])

    def test_llm_path_and_dispatch_gate_are_untouched(self):
        # Without client steps the endpoint keeps its dispatch gate and never
        # reaches the provider when dispatch is disabled (fixture default).
        with patch("evo_core.orchestration.propose_with_model") as mocked:
            status, body = self._post_plan()
            self.assertEqual(status, 503)
            mocked.assert_not_called()


if __name__ == "__main__":
    unittest.main()