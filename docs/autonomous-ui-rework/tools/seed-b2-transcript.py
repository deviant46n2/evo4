#!/usr/bin/env python3
"""Seed a deterministic long transcript into the HARNESS store only.

The harness backend (port 8766) runs against the worktree's gitignored
`results/experiments.sqlite3`; this script writes fixture rows directly so the
B2 checks can exercise transcript pagination, copy, and message styling against
a realistic DOM. It never touches the user's running instance store.

Usage: python3 seed-b2-transcript.py [db_path] [message_count=120]
"""
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

TITLE = "B2 transcript fixture"
CONV_ID = "b2-transcript-fixture"


def main() -> int:
    repo = Path(__file__).resolve().parents[3]
    db = Path(sys.argv[1]) if len(sys.argv) > 1 else repo / "results" / "experiments.sqlite3"
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    if count < 101:
        print("message_count must exceed the 100-message transcript page size", file=sys.stderr)
        return 2
    if not db.exists():
        print(f"harness store missing: {db}", file=sys.stderr)
        return 2
    base = datetime(2026, 12, 1, 0, 0, 0)
    conn = sqlite3.connect(db, timeout=10)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (CONV_ID,))
        conn.execute("DELETE FROM conversations WHERE id = ?", (CONV_ID,))
        conn.execute(
            "INSERT INTO conversations(id, title, created_at, updated_at, metadata_json) VALUES(?,?,?,?,?)",
            (CONV_ID, TITLE, base.isoformat() + "Z", (base + timedelta(minutes=count)).isoformat() + "Z", "{}"),
        )
        rows = []
        for i in range(count):
            role = "user" if i % 2 == 0 else "assistant"
            content = f"Fixture {role} message {i + 1} of {count}. " + (
                "Deterministic body for B2 transcript checks." if role == "assistant"
                else "Deterministic prompt for B2 transcript checks."
            )
            rows.append((CONV_ID, role, content, (base + timedelta(minutes=i)).isoformat() + "Z", "{}"))
        conn.executemany(
            "INSERT INTO messages(conversation_id, role, content, created_at, metadata_json) VALUES(?,?,?,?,?)",
            rows,
        )
        conn.commit()
    finally:
        conn.close()
    print(f"seeded {count} messages into {db} as conversation {CONV_ID!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())