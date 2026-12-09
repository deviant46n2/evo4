"""Chat coding tools: file and command capabilities inside the chat turn.

Product directive (2026-12-09): the regular chat interface must be able to
write code on its own, inside the active project's checkout, using defaults
when the project is not fully set up. No workspace or AI-configuration
bootstrap may be required for chat coding.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from evo_core.conversational_controls import control_tools, execute_control_tool
from evo_core.platform_registry import initialize_platform_registry
from evo_core.project_checkouts import list_checkouts, register_checkout, register_project
from evo_core.store import EvoStore
from evo_core.workspace import WorkspaceError


class _Assistant:
    def __init__(self, store, config=None):
        self.store = store
        self.config = config


class _CodingToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = EvoStore(root / "evo.sqlite3")
        initialize_platform_registry(self.store)
        self.default_parent = root / "default-projects"
        config = SimpleNamespace(
            workspace_root=self.default_parent,
            allowed_commands=(),
        )
        self.assistant = _Assistant(self.store, config)
        self.conversation_id = self.store.create_conversation("Coding")

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def execute(self, name, arguments, project_id=None):
        return execute_control_tool(
            self.store, self.assistant, name, arguments,
            conversation_id=self.conversation_id, project_id=project_id,
        )

    def make_project(self, name="calc"):
        return register_project(self.store, name)["project_id"]


class ToolAdvertisingTests(_CodingToolTests):
    def test_coding_tools_are_advertised(self):
        names = {tool["function"]["name"] for tool in control_tools()}
        for expected in ("list_files", "read_file", "write_file", "run_command"):
            self.assertIn(expected, names)

    def test_write_file_schema_requires_path_and_content(self):
        schemas = {tool["function"]["name"]: tool["function"] for tool in control_tools()}
        properties = schemas["write_file"]["parameters"]["properties"]
        self.assertIn("path", properties)
        self.assertIn("content", properties)


class CodingScopeTests(_CodingToolTests):
    def test_without_project_returns_guidance(self):
        with self.assertRaises(ValueError) as ctx:
            self.execute("write_file", {"path": "a.txt", "content": "x"})
        self.assertIn("project", str(ctx.exception).lower())

    def test_multiple_checkouts_require_a_choice(self):
        project_id = self.make_project()
        first = Path(self.temp.name) / "co-first"
        second = Path(self.temp.name) / "co-second"
        first.mkdir()
        second.mkdir()
        register_checkout(self.store, project_id, str(first))
        register_checkout(self.store, project_id, str(second))
        with self.assertRaises(ValueError) as ctx:
            self.execute("list_files", {}, project_id=project_id)
        message = str(ctx.exception)
        self.assertIn(str(first), message)
        self.assertIn(str(second), message)


class FileCodingTests(_CodingToolTests):
    def setUp(self):
        super().setUp()
        self.project_id = self.make_project()
        self.checkout = Path(self.temp.name) / "checkout"
        self.checkout.mkdir()
        register_checkout(self.store, self.project_id, str(self.checkout))

    def test_write_read_list_roundtrip(self):
        written = self.execute(
            "write_file", {"path": "src/app.py", "content": "print('hi')\n"},
            project_id=self.project_id,
        )
        self.assertEqual(written["written"], "src/app.py")
        self.assertEqual(written["project_directory"], str(self.checkout))
        self.assertTrue((self.checkout / "src" / "app.py").is_file())

        read = self.execute("read_file", {"path": "src/app.py"}, project_id=self.project_id)
        self.assertEqual(read["content"], "print('hi')\n")

        listing = self.execute("list_files", {"path": "src"}, project_id=self.project_id)
        self.assertIn("src/app.py", listing["files"])

    def test_existing_file_requires_explicit_overwrite(self):
        self.execute("write_file", {"path": "a.txt", "content": "one"},
                     project_id=self.project_id)
        with self.assertRaises(WorkspaceError):
            self.execute("write_file", {"path": "a.txt", "content": "two"},
                         project_id=self.project_id)
        replaced = self.execute(
            "write_file", {"path": "a.txt", "content": "two", "overwrite": True},
            project_id=self.project_id,
        )
        self.assertEqual(replaced["written"], "a.txt")
        self.assertEqual(
            (self.checkout / "a.txt").read_text(encoding="utf-8"), "two")

    def test_path_traversal_is_rejected_and_writes_nothing_outside(self):
        outside = Path(self.temp.name) / "escape.txt"
        with self.assertRaises(WorkspaceError):
            self.execute("write_file", {"path": "../escape.txt", "content": "x"},
                         project_id=self.project_id)
        self.assertFalse(outside.exists())

    def test_test_paths_are_writable_in_chat(self):
        # Product decision: chat coding writes the project's own tests too;
        # the task-workspace approval gate does not apply inside chat.
        written = self.execute(
            "write_file", {"path": "tests/test_calc.py", "content": "def test(): pass\n"},
            project_id=self.project_id,
        )
        self.assertEqual(written["written"], "tests/test_calc.py")

    def test_read_missing_file_errors(self):
        with self.assertRaises(WorkspaceError):
            self.execute("read_file", {"path": "nope.txt"}, project_id=self.project_id)


class AutoProvisionDefaultsTests(_CodingToolTests):
    def test_project_without_checkout_gets_a_default_directory(self):
        project_id = self.make_project("calc")
        self.assertEqual(list_checkouts(self.store, project_id), [])
        result = self.execute(
            "write_file", {"path": "calc.py", "content": "print(1)\n"},
            project_id=project_id,
        )
        self.assertTrue(result["provisioned"])
        directory = Path(result["project_directory"])
        self.assertEqual(directory.parent, self.default_parent)
        self.assertTrue(directory.name.startswith("calc-"))
        self.assertEqual(len(directory.name), len("calc-") + 8)
        self.assertTrue((directory / "calc.py").is_file())
        checkouts = list_checkouts(self.store, project_id)
        self.assertEqual(len(checkouts), 1)
        self.assertEqual(checkouts[0]["canonical_path"], str(directory))

    def test_unresolvable_default_parent_errors_with_guidance(self):
        # A relative workspace_root and no home/Projects fallback reachable:
        # the tool must not invent a directory silently.
        config = SimpleNamespace(workspace_root=Path("."), allowed_commands=())
        assistant = _Assistant(self.store, config)
        project_id = self.make_project()
        with mock.patch.object(Path, "home", return_value=Path(self.temp.name) / "no-home"):
            with self.assertRaises(ValueError):
                execute_control_tool(
                    self.store, assistant, "write_file",
                    {"path": "a.txt", "content": "x"},
                    conversation_id=self.conversation_id, project_id=project_id,
                )


class RunCommandTests(_CodingToolTests):
    def setUp(self):
        super().setUp()
        self.project_id = self.make_project()
        self.checkout = Path(self.temp.name) / "checkout"
        self.checkout.mkdir()
        register_checkout(self.store, self.project_id, str(self.checkout))

    def test_allowlisted_command_runs_inside_the_checkout(self):
        result = self.execute(
            "run_command",
            {"argv": ["python3", "-c", "import os; print(os.getcwd())"]},
            project_id=self.project_id,
        )
        self.assertEqual(result["argv"], ["python3", "-c", "import os; print(os.getcwd())"])
        self.assertEqual(result["returncode"], 0)
        self.assertIn(str(self.checkout), result["stdout"])
        self.assertEqual(result["project_directory"], str(self.checkout))

    def test_command_outside_the_allowlist_is_refused(self):
        with self.assertRaises(WorkspaceError) as ctx:
            self.execute(
                "run_command", {"argv": ["bash", "-c", "echo hi"]},
                project_id=self.project_id,
            )
        self.assertIn("allowlist", str(ctx.exception).lower())


if __name__ == "__main__":
    unittest.main()