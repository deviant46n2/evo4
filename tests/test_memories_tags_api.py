"""F1 contract: memory tags must be writable and lineage-stable through the API.

The approved three-level Memory experience (D-024) organizes records into
topics via tags. The store has always persisted tags_json (and lexical
search matches it), but the HTTP layer dropped tags entirely: MemoryCreate
had no tags field, and supersede neither accepted nor inherited them, so a
correction silently erased a record's topics. Additive keys only: old
clients that omit tags keep the previous behaviour (empty tags on create;
inherited tags on supersede are the continuity fix).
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


class MemoryTagsApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = create_app(make_config(self.root))

    def _create(self, **extra):
        status, created = asgi_request(self.app, "POST", "/api/v1/memories",
                                       {"content": "Tagged fixture record", "category": "engineering", **extra})
        return status, created

    def test_create_memory_accepts_and_returns_tags(self):
        status, created = self._create(tags=["build", "ci"])
        self.assertEqual(status, 201)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        self.assertEqual(status, 200)
        row = next(item for item in rows if item["id"] == created["id"])
        self.assertEqual(row["tags"], ["build", "ci"])

    def test_create_memory_without_tags_keeps_empty_contract(self):
        status, created = self._create()
        self.assertEqual(status, 201)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        row = next(item for item in rows if item["id"] == created["id"])
        self.assertEqual(row["tags"], [])

    def test_create_memory_tag_validation_bounds(self):
        status, _ = self._create(tags=[f"tag-{i}" for i in range(13)])
        self.assertEqual(status, 422)
        status, _ = self._create(tags=["x" * 81])
        self.assertEqual(status, 422)
        # boundary: 12 tags (one at exactly 80 characters) are accepted
        boundary = [("y" * 80)] + [f"t{i}" for i in range(11)]
        status, created = self._create(tags=boundary)
        self.assertEqual(status, 201)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        row = next(item for item in rows if item["id"] == created["id"])
        self.assertEqual(row["tags"], boundary)

    def test_create_memory_tags_are_cleaned(self):
        status, created = self._create(tags=[" build ", "build", "   ", "ci"])
        self.assertEqual(status, 201)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        row = next(item for item in rows if item["id"] == created["id"])
        self.assertEqual(row["tags"], ["build", "ci"])

    def test_supersede_inherits_tags_by_default(self):
        status, created = self._create(tags=["build", "ci"])
        old_id = created["id"]
        status, superseded = asgi_request(self.app, "POST", f"/api/v1/memories/{old_id}/supersede",
                                          {"content": "Corrected fixture record", "reason": "Refined"})
        self.assertEqual(status, 200)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        new_row = next(item for item in rows if item["id"] == superseded["id"])
        self.assertEqual(new_row["tags"], ["build", "ci"])

    def test_supersede_replaces_tags_when_explicitly_given(self):
        status, created = self._create(tags=["build", "ci"])
        old_id = created["id"]
        status, superseded = asgi_request(self.app, "POST", f"/api/v1/memories/{old_id}/supersede",
                                          {"content": "Corrected fixture record", "tags": ["release"]})
        self.assertEqual(status, 200)
        status, rows = asgi_request(self.app, "GET", "/api/v1/memories")
        new_row = next(item for item in rows if item["id"] == superseded["id"])
        self.assertEqual(new_row["tags"], ["release"])


if __name__ == "__main__":
    unittest.main()