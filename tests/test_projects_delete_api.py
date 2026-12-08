"""V2 contract: DELETE /api/v1/projects/{project_id} — honest hard delete.

User directive (2026-12-08): the project "..." menu gets a delete option.
Evo's data-preservation rules bound the semantics:

- Conversations are user data and are never deleted implicitly: with
  conversations present, the endpoint answers 409 naming the count and the
  move/delete guidance unless the caller explicitly passes
  ``delete_conversations: true``.
- Checkout rows are path registrations: deleting the project removes the
  registration but never the folder on disk (asserted against the real FS).
- Workspace bindings are cascade-deleted with the project (meaningless
  without it); configurations and their revisions survive.
- Provenance-tied projects (invocation snapshots / binding history
  referencing their workspaces) are append-only by architectural trigger
  and never fought: the delete tombstones via the existing archive
  lifecycle — confirmed conversations still go, the project leaves the
  active list, its record and provenance survive (D-032).
- Version conflicts follow the existing archive/reactivate contract
  (expected_version, optimistic concurrency).
"""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from evo_core.ai_configurations import create_configuration
from evo_core.api import create_app
from evo_core.platform_registry import initialize_platform_registry
from evo_core.project_checkouts import archive_project, register_checkout, register_project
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


class ProjectDeleteApiTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = create_app(make_config(self.root))
        self.store = self.app.state.store
        initialize_platform_registry(self.store)
        project = register_project(self.store, "Delete target")
        self.project_id = project["project_id"]
        self.version = project["version"]
        self.directory = self.root / "checkout"
        self.directory.mkdir()
        self.checkout = register_checkout(self.store, self.project_id, self.directory)

    def tearDown(self):
        self.app.state.chat_executor.shutdown(wait=True, cancel_futures=False)
        self.app.state.assistant.close()
        self.app.state.lab_db.close()

    def _delete(self, **extra):
        body = {"expected_version": self.version, **extra}
        return asgi_request(self.app, "DELETE", f"/api/v1/projects/{self.project_id}", body)

    def _add_conversation(self, title):
        return self.store.create_conversation(title=title, project_id=self.project_id)

    def test_delete_project_removes_record_and_checkout_keeps_folder(self):
        status, body = self._delete()
        self.assertEqual(status, 200, body)
        self.assertTrue(body["deleted"])
        self.assertEqual(body["checkouts_deleted"], 1)
        _, listed = asgi_request(self.app, "GET", "/api/v1/projects?status=active")
        self.assertNotIn(self.project_id, [item["project_id"] for item in listed["items"]])
        fetched, _ = asgi_request(self.app, "GET", f"/api/v1/projects/{self.project_id}")
        self.assertEqual(fetched, 404)
        # The real FS boundary: the registered folder itself is untouched.
        self.assertTrue(self.directory.is_dir())

    def test_delete_project_with_conversations_conflicts_with_guidance(self):
        first = self._add_conversation("One")
        self._add_conversation("Two")
        status, body = self._delete()
        self.assertEqual(status, 409, body)
        self.assertIn("2", str(body.get("detail", "")))
        self.assertIn("conversation", str(body.get("detail", "")).lower())
        # Conversations survive the rejected delete.
        self.assertIsNotNone(self.store.get_conversation(first, project_id=self.project_id))

    def test_delete_with_conversations_flag_removes_conversations_and_messages(self):
        conversation_id = self._add_conversation("Doomed")
        self.store.add_message(conversation_id, "user", "hello", project_id=self.project_id)
        status, body = self._delete(delete_conversations=True)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["conversations_deleted"], 1)
        remaining = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM conversations WHERE id=?", (conversation_id,)).fetchone()["n"]
        self.assertEqual(remaining, 0)
        messages = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM messages WHERE conversation_id=?", (conversation_id,)).fetchone()["n"]
        self.assertEqual(messages, 0)

    def test_delete_project_cascades_workspace_bindings(self):
        config_result = create_configuration(self.store, VALID_DEFINITION, name="cfg")
        workspace = create_workspace(
            self.store, "Bound workspace", self.project_id,
            config_result["configuration"]["configuration_id"],
            config_result["revision"]["revision_id"], checkout_id=self.checkout["checkout_id"])
        workspace_id = workspace["workspace_id"] if isinstance(workspace, dict) else workspace.workspace_id
        status, body = self._delete()
        self.assertEqual(status, 200, body)
        self.assertEqual(body["workspaces_deleted"], 1)
        rows = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM workspaces WHERE workspace_id=?", (workspace_id,)).fetchone()["n"]
        self.assertEqual(rows, 0)
        # The configuration itself survives — it is versioned product data.
        kept = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM ai_configurations WHERE configuration_id=?",
            (config_result["configuration"]["configuration_id"],)).fetchone()["n"]
        self.assertEqual(kept, 1)

    def test_delete_project_stale_version_conflicts(self):
        status, body = self._delete(expected_version=self.version + 99)
        self.assertEqual(status, 409, body)

    def test_delete_unknown_project_returns_404(self):
        status, _ = asgi_request(
            self.app, "DELETE", "/api/v1/projects/does-not-exist", {"expected_version": 1})
        self.assertEqual(status, 404)

    def test_delete_project_invalid_version_returns_422(self):
        status, _ = self._delete(expected_version=0)
        self.assertEqual(status, 422)

    def test_delete_archived_project_is_allowed(self):
        archive_project(self.store, self.project_id, expected_version=self.version)
        status, body = self._delete(expected_version=self.version + 1)
        self.assertEqual(status, 200, body)
        self.assertTrue(body["deleted"])

    # ---- D-032: provenance-tied projects tombstone via archive; the
    # immutability triggers on snapshots/binding history are never fought. ----

    def _add_workspace(self):
        config_result = create_configuration(self.store, VALID_DEFINITION, name="cfg")
        workspace = create_workspace(
            self.store, "Bound workspace", self.project_id,
            config_result["configuration"]["configuration_id"],
            config_result["revision"]["revision_id"], checkout_id=self.checkout["checkout_id"])
        return workspace["workspace_id"] if isinstance(workspace, dict) else workspace.workspace_id

    def _add_snapshot(self, workspace_id):
        self.store.db.execute(
            """INSERT INTO runtime_invocation_snapshots
               (invocation_id, workspace_id, project_id, workspace_version,
                configuration_id, revision_id, revision_hash, snapshot_json,
                snapshot_hash, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            ("inv-1", workspace_id, self.project_id, 1, "cfg", "rev", "hash",
             "{}", "hash", "2026-12-08T00:00:00+00:00"))
        self.store.db.commit()

    def _add_binding_history(self, workspace_id):
        self.store.db.execute(
            """INSERT INTO workspace_binding_history
               (history_id, workspace_id, from_version, to_version,
                old_configuration_id, old_revision_id, new_configuration_id,
                new_revision_id, old_checkout_id, new_checkout_id, actor,
                reason, changed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("hist-1", workspace_id, 1, 2, "cfg", "rev", "cfg", "rev",
             None, self.checkout["checkout_id"], "test", "rebind",
             "2026-12-08T00:00:00+00:00"))
        self.store.db.commit()

    def test_delete_with_invocation_snapshots_tombstones_via_archive(self):
        workspace_id = self._add_workspace()
        self._add_snapshot(workspace_id)
        status, body = self._delete()
        self.assertEqual(status, 200, body)
        self.assertFalse(body["deleted"])
        self.assertTrue(body["archived"])
        fetched, fetched_body = asgi_request(self.app, "GET", f"/api/v1/projects/{self.project_id}")
        self.assertEqual(fetched, 200)
        self.assertEqual(fetched_body["status"], "archived")
        # Provenance and the workspace survive — the immutability guarantee holds.
        rows = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM runtime_invocation_snapshots WHERE invocation_id='inv-1'").fetchone()["n"]
        self.assertEqual(rows, 1)
        ws = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM workspaces WHERE workspace_id=?", (workspace_id,)).fetchone()["n"]
        self.assertEqual(ws, 1)

    def test_delete_with_binding_history_tombstones_via_archive(self):
        workspace_id = self._add_workspace()
        self._add_binding_history(workspace_id)
        status, body = self._delete()
        self.assertEqual(status, 200, body)
        self.assertFalse(body["deleted"])
        self.assertTrue(body["archived"])
        rows = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM workspace_binding_history WHERE history_id='hist-1'").fetchone()["n"]
        self.assertEqual(rows, 1)

    def test_tombstone_still_honors_the_conversation_gate_and_flag(self):
        workspace_id = self._add_workspace()
        self._add_snapshot(workspace_id)
        conversation_id = self._add_conversation("Kept or gone")
        status, body = self._delete()
        self.assertEqual(status, 409, body)
        status, body = self._delete(delete_conversations=True)
        self.assertEqual(status, 200, body)
        self.assertTrue(body["archived"])
        self.assertEqual(body["conversations_deleted"], 1)
        rows = self.store.db.execute(
            "SELECT COUNT(*) AS n FROM conversations WHERE id=?", (conversation_id,)).fetchone()["n"]
        self.assertEqual(rows, 0)

    def test_delete_cascades_task_workspaces_and_file_changes(self):
        # Mirror production lazy-initialization of the task-workspace tables.
        from evo_core.task_workspaces import _ensure_table
        from evo_core.task_workspace_files import _ensure_file_change_table
        _ensure_table(self.store)
        _ensure_file_change_table(self.store)
        workspace_id = self._add_workspace()
        self.store.db.execute(
            """INSERT INTO task_workspaces
               (operation_id, task_id, parent_workspace_id, task_workspace_id,
                project_id, checkout_id, source_revision, destination_path,
                status, error, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("op-1", "task-1", workspace_id, workspace_id, self.project_id,
             self.checkout["checkout_id"], "rev-1", str(self.root / "tw-dest"),
             "completed", None, "2026-12-08T00:00:00+00:00", "2026-12-08T00:00:00+00:00"))
        self.store.db.execute(
            """INSERT INTO task_workspace_file_changes
               (change_id, operation_id, path, before_sha256, after_sha256,
                size_bytes, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            ("change-1", "op-1", "file.txt", None, "abc", 10,
             "2026-12-08T00:00:00+00:00"))
        self.store.db.commit()
        status, body = self._delete()
        self.assertEqual(status, 200, body)
        self.assertTrue(body["deleted"])
        self.assertEqual(body["task_workspaces_deleted"], 1)
        self.assertEqual(body["file_changes_deleted"], 1)
        for table, key in (("task_workspaces", "op-1"), ("task_workspace_file_changes", "change-1")):
            rows = self.store.db.execute(
                f"SELECT COUNT(*) AS n FROM {table} WHERE {'operation_id' if table == 'task_workspaces' else 'change_id'}=?",
                (key,)).fetchone()["n"]
            self.assertEqual(rows, 0, table)


if __name__ == "__main__":
    unittest.main()