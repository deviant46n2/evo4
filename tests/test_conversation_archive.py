import tempfile
import unittest
from pathlib import Path

from evo_core.store import EvoStore


class ConversationArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = EvoStore(Path(self.temp_dir.name) / "evo.sqlite3")

    def tearDown(self):
        self.store.db.close()
        self.temp_dir.cleanup()

    def test_archive_hides_conversation_without_deleting_messages_and_restore_recovers_it(self):
        conversation_id = self.store.create_conversation("Keep this history")
        self.store.add_message(conversation_id, "user", "Important original message")

        self.assertTrue(self.store.archive_conversation(conversation_id))
        self.assertEqual([], self.store.list_conversations())
        archived = self.store.list_conversations(archived_only=True)
        self.assertEqual([conversation_id], [row["id"] for row in archived])
        self.assertIsNotNone(archived[0]["archived_at"])
        self.assertEqual("Important original message", self.store.get_messages(conversation_id)[0]["content"])

        self.assertTrue(self.store.restore_conversation(conversation_id))
        self.assertEqual([conversation_id], [row["id"] for row in self.store.list_conversations()])
        self.assertEqual([], self.store.list_conversations(archived_only=True))
        self.assertIsNone(self.store.get_conversation_record(conversation_id)["archived_at"])

    def test_archive_and_restore_are_idempotent(self):
        conversation_id = self.store.create_conversation("Idempotent")
        self.assertTrue(self.store.archive_conversation(conversation_id))
        self.assertTrue(self.store.archive_conversation(conversation_id))
        self.assertTrue(self.store.restore_conversation(conversation_id))
        self.assertTrue(self.store.restore_conversation(conversation_id))

    def test_archive_respects_conversation_scope(self):
        conversation_id = self.store.create_conversation("Global")
        with self.assertRaises(ValueError):
            self.store.archive_conversation(conversation_id, workspace_id="orphan-workspace")
        self.assertEqual([conversation_id], [row["id"] for row in self.store.list_conversations()])

    def test_archive_filter_can_include_both_active_and_archived(self):
        active_id = self.store.create_conversation("Active")
        archived_id = self.store.create_conversation("Archived")
        self.store.archive_conversation(archived_id)
        rows = self.store.list_conversations(include_archived=True)
        self.assertEqual({active_id, archived_id}, {row["id"] for row in rows})

    def test_existing_database_receives_archive_column_during_migration(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite3"
        import sqlite3
        legacy_db = sqlite3.connect(legacy_path)
        legacy_db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        legacy_db.commit()
        legacy_db.close()
        migrated = EvoStore(legacy_path)
        try:
            columns = {row["name"] for row in migrated.db.execute("PRAGMA table_info(conversations)")}
            self.assertIn("archived_at", columns)
        finally:
            migrated.db.close()

    def test_archived_conversation_rejects_new_messages_without_mutating_history(self):
        conversation_id = self.store.create_conversation("Archived history")
        self.store.add_message(conversation_id, "user", "Original message")
        self.store.archive_conversation(conversation_id)

        with self.assertRaisesRegex(ValueError, "restore it before adding messages"):
            self.store.add_message(conversation_id, "user", "Should not be appended")

        messages = self.store.get_messages(conversation_id)
        self.assertEqual(["Original message"], [row["content"] for row in messages])
        self.assertIsNotNone(self.store.get_conversation_record(conversation_id)["archived_at"])

    def test_restored_conversation_accepts_new_messages_again(self):
        conversation_id = self.store.create_conversation("Restore then continue")
        self.store.archive_conversation(conversation_id)
        self.assertTrue(self.store.restore_conversation(conversation_id))
        self.store.add_message(conversation_id, "user", "New message after restore")
        self.assertEqual(
            ["New message after restore"],
            [row["content"] for row in self.store.get_messages(conversation_id)],
        )

    def test_archive_filter_and_search_work_together(self):
        active_id = self.store.create_conversation("Active topic")
        archived_id = self.store.create_conversation("Archived topic")
        self.store.archive_conversation(archived_id)
        self.assertEqual([active_id], [row["id"] for row in self.store.list_conversations(query="topic")])
        self.assertEqual([archived_id], [row["id"] for row in self.store.list_conversations(query="topic", archived_only=True)])


    def test_message_history_offset_returns_older_messages_in_chronological_order(self):
        conversation_id = self.store.create_conversation("Long transcript")
        for content in ("First", "Second", "Third", "Fourth", "Fifth"):
            self.store.add_message(conversation_id, "user", content)

        latest_page = self.store.get_messages(conversation_id, limit=2)
        older_page = self.store.get_messages(conversation_id, limit=2, offset=2)
        self.assertEqual(["Fourth", "Fifth"], [row["content"] for row in latest_page])
        self.assertEqual(["Second", "Third"], [row["content"] for row in older_page])
        self.assertFalse(
            {row["content"] for row in latest_page}
            & {row["content"] for row in older_page}
        )

    def test_visible_transcript_pagination_ignores_hidden_message_roles(self):
        conversation_id = self.store.create_conversation("Visible transcript")
        self.store.add_message(conversation_id, "user", "First")
        self.store.add_message(conversation_id, "system", "Internal context")
        self.store.add_message(conversation_id, "user", "Second")
        self.store.add_message(conversation_id, "tool", "Tool output")
        self.store.add_message(conversation_id, "assistant", "Third")
        self.store.add_message(conversation_id, "user", "Fourth")

        latest_page = self.store.get_messages(conversation_id, limit=2, visible_only=True)
        older_page = self.store.get_messages(conversation_id, limit=2, offset=2, visible_only=True)
        self.assertEqual(["Third", "Fourth"], [row["content"] for row in latest_page])
        self.assertEqual(["First", "Second"], [row["content"] for row in older_page])

    def test_conversation_history_cursor_is_stable_when_new_conversations_arrive(self):
        for index in range(5):
            self.store.create_conversation(f"Conversation {index}")
        baseline = self.store.list_conversations(limit=5)
        first_page = self.store.list_conversations(limit=2)
        self.assertEqual([row["id"] for row in baseline[:2]], [row["id"] for row in first_page])

        self.store.create_conversation("New conversation")
        self.store.db.execute(
            "UPDATE conversations SET updated_at=? WHERE title=?",
            ("9999-12-31T23:59:59+00:00", "New conversation"),
        )
        self.store.db.commit()

        cursor = first_page[-1]
        second_page = self.store.list_conversations(
            limit=2,
            before_updated_at=cursor["updated_at"],
            before_id=cursor["id"],
        )
        self.assertEqual([row["id"] for row in baseline[2:4]], [row["id"] for row in second_page])
        self.assertFalse({row["id"] for row in first_page} & {row["id"] for row in second_page})

    def test_conversation_history_cursor_requires_both_values(self):
        with self.assertRaisesRegex(ValueError, "must be supplied together"):
            self.store.list_conversations(before_updated_at="2026-01-01T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "must be supplied together"):
            self.store.list_conversations(before_id="conversation-id")

        for timestamp in ("not-a-timestamp", "2026-01-01T00:00:00"):
            with self.subTest(timestamp=timestamp):
                with self.assertRaisesRegex(ValueError, "valid ISO 8601 timestamp|must include a timezone"):
                    self.store.list_conversations(
                        before_updated_at=timestamp,
                        before_id="conversation-id",
                    )

    def test_message_history_cursor_is_stable_when_new_messages_arrive(self):
        conversation_id = self.store.create_conversation("Cursor transcript")
        for content in ("First", "Second", "Third", "Fourth", "Fifth"):
            self.store.add_message(conversation_id, "user", content)

        latest_page = self.store.get_messages(conversation_id, limit=2, include_id=True)
        self.assertEqual(["Fourth", "Fifth"], [row["content"] for row in latest_page])
        self.store.add_message(conversation_id, "user", "Sixth")

        older_page = self.store.get_messages(
            conversation_id,
            limit=2,
            before_id=latest_page[0]["id"],
            visible_only=True,
            include_id=True,
        )
        self.assertEqual(["Second", "Third"], [row["content"] for row in older_page])
        self.assertFalse(
            {row["id"] for row in latest_page}
            & {row["id"] for row in older_page}
        )

    def test_message_history_cursor_requires_a_positive_integer(self):
        conversation_id = self.store.create_conversation("Invalid cursor")
        for before_id in (0, -1, True, "12"):
            with self.subTest(before_id=before_id):
                with self.assertRaisesRegex(ValueError, "before_id must be a positive message ID"):
                    self.store.get_messages(conversation_id, before_id=before_id)

    def test_message_history_offset_is_clamped_to_non_negative(self):
        conversation_id = self.store.create_conversation("Transcript offset")
        self.store.add_message(conversation_id, "user", "First")
        self.store.add_message(conversation_id, "user", "Second")
        self.assertEqual(
            ["First", "Second"],
            [row["content"] for row in self.store.get_messages(conversation_id, limit=10, offset=-20)],
        )

    def test_conversation_history_offset_returns_disjoint_ordered_pages(self):
        ids = []
        for index, title in enumerate(("First", "Second", "Third"), start=1):
            conversation_id = self.store.create_conversation(title)
            self.store.add_message(conversation_id, "user", title)
            self.store.db.execute(
                "UPDATE conversations SET updated_at=? WHERE id=?",
                (f"2026-01-01T00:00:0{index}+00:00", conversation_id),
            )
            ids.append(conversation_id)
        self.store.db.commit()

        first_page = self.store.list_conversations(limit=2)
        second_page = self.store.list_conversations(limit=2, offset=2)
        self.assertEqual(ids[::-1][:2], [row["id"] for row in first_page])
        self.assertEqual(ids[:1], [row["id"] for row in second_page])
        self.assertFalse(set(row["id"] for row in first_page) & set(row["id"] for row in second_page))

    def test_conversation_history_offset_applies_after_search_and_archive_filters(self):
        matching_ids = []
        for index, title in enumerate(("needle one", "needle two", "needle three"), start=1):
            conversation_id = self.store.create_conversation(title)
            self.store.add_message(conversation_id, "user", title)
            self.store.db.execute(
                "UPDATE conversations SET updated_at=? WHERE id=?",
                (f"2026-01-01T00:00:0{index}+00:00", conversation_id),
            )
            matching_ids.append(conversation_id)
        self.store.db.commit()
        self.store.archive_conversation(matching_ids[1])

        active_page = self.store.list_conversations(query="needle", limit=1, offset=1)
        archived_page = self.store.list_conversations(query="needle", archived_only=True, limit=1, offset=0)
        self.assertEqual([matching_ids[0]], [row["id"] for row in active_page])
        self.assertEqual([matching_ids[1]], [row["id"] for row in archived_page])


if __name__ == "__main__":
    unittest.main()
