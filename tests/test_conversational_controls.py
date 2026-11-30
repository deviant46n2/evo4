import tempfile
import unittest
from pathlib import Path

from evo_core.conversational_controls import (
    apply_deferred_action,
    execute_control_tool,
)
from evo_core.platform_registry import initialize_platform_registry
from evo_core.store import EvoStore


class _Assistant:
    def __init__(self, store):
        self.store = store

    def new_conversation(self, title="New conversation", project_id=None, workspace_id=None):
        return self.store.create_conversation(
            title, project_id=project_id, workspace_id=workspace_id
        )


class ConversationalControlsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = EvoStore(Path(self.temp.name) / "evo.sqlite3")
        initialize_platform_registry(self.store)
        self.assistant = _Assistant(self.store)
        self.conversation_id = self.assistant.new_conversation("Current")

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def execute(self, name, arguments):
        return execute_control_tool(
            self.store, self.assistant, name, arguments,
            conversation_id=self.conversation_id,
        )

    def test_create_and_select_conversation_returns_navigation_action(self):
        created = self.execute("create_conversation", {"title": "Research"})
        self.assertTrue(created["created"])
        self.assertEqual(created["client_action"]["type"], "open_conversation")
        selected = self.execute(
            "select_conversation", {"conversation_id": created["conversation"]["id"]}
        )
        self.assertTrue(selected["selected"])
        self.assertEqual(selected["client_action"]["conversation_id"], created["conversation"]["id"])

    def test_ambiguous_conversation_title_does_not_guess(self):
        self.assistant.new_conversation("Repeated title")
        self.assistant.new_conversation("Repeated title")
        result = self.execute("select_conversation", {"title": "Repeated title"})
        self.assertTrue(result["ambiguous"])
        self.assertEqual(len(result["choices"]), 2)

    def test_rename_requires_visible_conversation_and_nonempty_title(self):
        result = self.execute(
            "rename_conversation",
            {"conversation_id": self.conversation_id, "title": "Renamed"},
        )
        self.assertTrue(result["renamed"])
        with self.assertRaises(ValueError):
            self.execute(
                "rename_conversation",
                {"conversation_id": self.conversation_id, "title": " "},
            )

    def test_conversation_can_move_between_global_and_project_scope_without_losing_messages(self):
        folder = Path(self.temp.name) / "move-project"
        folder.mkdir()
        project = self.execute(
            "create_project", {"name": "Move target", "path": str(folder)}
        )["project"]
        self.store.add_message(self.conversation_id, "user", "Preserve this transcript")

        self.assertTrue(self.store.move_conversation(
            self.conversation_id, project["project_id"]
        ))
        moved = self.store.get_conversation_record(self.conversation_id)
        self.assertEqual(project["project_id"], moved["project_id"])
        self.assertIsNone(moved["workspace_id"])
        self.assertEqual("Preserve this transcript", self.store.get_messages(self.conversation_id, project_id=project["project_id"])[0]["content"])

        self.assertTrue(self.store.move_conversation(
            self.conversation_id, None, project_id=project["project_id"]
        ))
        returned = self.store.get_conversation_record(self.conversation_id)
        self.assertIsNone(returned["project_id"])
        self.assertIsNone(returned["workspace_id"])
        self.assertEqual("Preserve this transcript", self.store.get_messages(self.conversation_id, project_id=project["project_id"])[0]["content"])

    def test_existing_folder_project_creation_registers_checkout(self):
        folder = Path(self.temp.name) / "existing"
        folder.mkdir()
        result = self.execute(
            "create_project", {"name": "Existing folder", "path": str(folder)}
        )
        self.assertTrue(result["created"])
        self.assertEqual(result["client_action"]["type"], "select_project")
        self.assertEqual(result["project"]["path"], str(folder.resolve()))

    def test_current_conversation_association_is_deferred_until_persisted(self):
        folder = Path(self.temp.name) / "project"
        folder.mkdir()
        project = self.execute(
            "create_project", {"name": "Project", "path": str(folder)}
        )["project"]
        pending = self.execute(
            "associate_current_conversation", {"project_id": project["project_id"]}
        )
        self.assertTrue(pending["association_pending"])
        self.assertIsNone(self.store.get_conversation_record(self.conversation_id)["project_id"])
        action = apply_deferred_action(self.store, pending["deferred_action"])
        self.assertEqual(action["type"], "open_conversation")
        self.assertEqual(
            self.store.get_conversation_record(self.conversation_id)["project_id"],
            project["project_id"],
        )

    def test_project_creation_requires_exactly_one_path_mode(self):
        with self.assertRaises(ValueError):
            self.execute("create_project", {"name": "Invalid"})
        with self.assertRaises(ValueError):
            self.execute(
                "create_project",
                {"name": "Invalid", "path": self.temp.name, "parent_path": self.temp.name},
            )


    def test_existing_project_can_connect_an_additional_local_folder(self):
        initial = Path(self.temp.name) / "initial"
        additional = Path(self.temp.name) / "additional"
        initial.mkdir()
        additional.mkdir()
        project = self.execute(
            "create_project", {"name": "Folder project", "path": str(initial)}
        )["project"]
        result = execute_control_tool(
            self.store, self.assistant, "register_project_checkout",
            {"path": str(additional)},
            conversation_id=self.conversation_id, project_id=project["project_id"],
        )
        self.assertTrue(result["connected"])
        self.assertEqual(result["path"], str(additional.resolve()))
        self.assertIn("No files were copied", result["message"])

    def test_project_can_connect_github_remote_as_metadata(self):
        folder = Path(self.temp.name) / "github-project"
        folder.mkdir()
        project = self.execute(
            "create_project", {"name": "GitHub project", "path": str(folder)}
        )["project"]
        result = execute_control_tool(
            self.store, self.assistant, "connect_project_github",
            {"git_remote": "https://github.com/example/project.git"},
            conversation_id=self.conversation_id, project_id=project["project_id"],
        )
        self.assertTrue(result["connected"])
        self.assertEqual(result["git_remote"], "https://github.com/example/project.git")
        self.assertIn("metadata", result["message"])
        with self.assertRaises(ValueError):
            execute_control_tool(
                self.store, self.assistant, "connect_project_github",
                {"git_remote": "https://example.com/not-github"},
                conversation_id=self.conversation_id, project_id=project["project_id"],
            )

    def test_github_repository_creation_opens_external_creation_page(self):
        result = self.execute("open_github_repository_creation", {})
        self.assertTrue(result["opened"])
        self.assertEqual(result["client_action"], {
            "type": "open_url", "url": "https://github.com/new",
        })


if __name__ == "__main__":
    unittest.main()
