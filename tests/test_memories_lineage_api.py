"""B6 contract: supersession lineage must be reachable through the read API.

The store preserves supersession metadata (metadata_json.supersedes_memory_id,
supersession_reason) and memory_relations; before B6 the list endpoint dropped
it, so the UI could not present supersession history at all. Additive keys only:
old clients ignore unknown fields, no existing field changes meaning.
"""
import asyncio
import json as _json
import tempfile
import unittest
from pathlib import Path

from evo_core.api import create_app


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
    payload = b"" if body is None else _json.dumps(body).encode()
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
    parsed = _json.loads(raw) if raw else None
    return status, parsed


class MemoryLineageApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = create_app(make_config(self.root))

    def test_supersession_lineage_is_exposed_on_the_active_record(self):
        status, created = asgi_request(self.app, "POST", "/api/v1/memories",
                                       {"content": "Original preference", "category": "preference"})
        self.assertEqual(status, 201)
        old_id = created["id"]
        status, superseded = asgi_request(self.app, "POST", f"/api/v1/memories/{old_id}/supersede",
                                          {"content": "Corrected preference",
                                           "reason": "User updated their preference"})
        self.assertEqual(status, 200)  # existing route contract: default 200
        new_id = superseded["id"]
        self.assertEqual(superseded["supersedes"], old_id)

        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        self.assertEqual(status, 200)
        active = next(row for row in rows if row["id"] == new_id)
        self.assertEqual(active["supersedes_memory_id"], old_id)
        self.assertEqual(active["supersession_reason"], "User updated their preference")

        status, superseded_rows = asgi_request(self.app, "GET", "/api/v1/memories?status=superseded")
        self.assertEqual(status, 200)
        old = next(row for row in superseded_rows if row["id"] == old_id)
        self.assertIsNone(old["supersedes_memory_id"])
        self.assertEqual(old["supersession_reason"], "")

    def test_lineage_keys_present_without_supersession_history(self):
        status, created = asgi_request(self.app, "POST", "/api/v1/memories",
                                       {"content": "Plain fact", "category": "fact"})
        self.assertEqual(status, 201)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        row = next(item for item in rows if item["id"] == created["id"])
        self.assertIsNone(row["supersedes_memory_id"])
        self.assertEqual(row["supersession_reason"], "")

    # ---- B8 review corrections: behavioral proof of the additive resolution ----

    def test_supersedes_memory_resolves_the_actual_prior_record(self):
        # The resolved object must carry the prior record's real identity —
        # not merely exist as a field.
        status, created = asgi_request(self.app, "POST", "/api/v1/memories",
                                       {"content": "Original preference", "category": "preference"})
        self.assertEqual(status, 201)
        old_id = created["id"]
        status, superseded = asgi_request(self.app, "POST", f"/api/v1/memories/{old_id}/supersede",
                                          {"content": "Corrected preference",
                                           "reason": "User updated their preference"})
        self.assertEqual(status, 200)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        self.assertEqual(status, 200)
        active = next(row for row in rows if row["id"] == superseded["id"])
        prior = active["supersedes_memory"]
        self.assertIsNotNone(prior)
        self.assertEqual(prior["id"], old_id)
        self.assertEqual(prior["content"], "Original preference")
        self.assertEqual(prior["status"], "superseded")

    def test_memory_without_history_resolves_to_null(self):
        status, created = asgi_request(self.app, "POST", "/api/v1/memories",
                                       {"content": "Standalone fact", "category": "fact"})
        self.assertEqual(status, 201)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        row = next(item for item in rows if item["id"] == created["id"])
        self.assertIsNone(row["supersedes_memory"])
        self.assertIsNone(row["supersedes_memory_id"])

    def test_lineage_reference_across_scope_stays_unresolved(self):
        # A visible record whose lineage metadata references a record outside
        # the requesting scope must NOT resolve: the read endpoint applies the
        # same scope filter to the prior lookup, and the additive reference
        # fields (id + reason) stay available for the honest fallback.
        store = self.app.state.assistant.store
        # A real project row so scope validation stays genuine: the prior
        # memory is legitimately scoped, and the requesting global context
        # simply cannot see that scope.
        from evo_core.store import utc_now
        with store.lock:
            now = utc_now()
            store.db.execute(
                "INSERT INTO software_projects(project_id,name,description,status,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?)",
                ("proj-hidden", "Hidden fixture project", "", "active", now, now))
        prior_id = store.add_memory("Prior scoped to a hidden project", "preference",
                                    project_id="proj-hidden")
        status, created = asgi_request(self.app, "POST", "/api/v1/memories",
                                       {"content": "Visible corrected preference", "category": "preference"})
        self.assertEqual(status, 201)
        visible_id = created["id"]
        # Construct the edge state directly: the supersede route itself refuses
        # out-of-scope targets, so this metadata state can only arrive via
        # direct writes — which is exactly what the read side must survive.
        with store.lock:
            store.db.execute(
                "UPDATE memories SET metadata_json=? WHERE id=?",
                (_json.dumps({"supersedes_memory_id": prior_id,
                              "supersession_reason": "Hidden-scope correction"}), visible_id))
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        self.assertEqual(status, 200)
        visible = next(row for row in rows if row["id"] == visible_id)
        self.assertIsNone(visible["supersedes_memory"])
        self.assertEqual(visible["supersedes_memory_id"], prior_id)
        self.assertEqual(visible["supersession_reason"], "Hidden-scope correction")


if __name__ == "__main__":
    unittest.main()