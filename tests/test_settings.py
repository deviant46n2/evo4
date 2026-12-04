import sqlite3
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from evo_core.config import EvoConfig
from evo_core import settings
from evo_core.assistant import explicit_settings_restore_change_id


class FakeStore:
    def __init__(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()


def make_assistant():
    config = EvoConfig(
        base_url="http://127.0.0.1:18997",
        api_key="no-key",
        model="test-model",
        timeout_seconds=30,
        database=Path(":memory:"),
        max_tokens=2048,
        temperature=0.2,
        system_prompt="You are Evo.",
        memory_limit=8,
        history_messages=16,
        max_history_chars=40000,
        context_window_tokens=49152,
    )
    return SimpleNamespace(config=config)


class SettingsRegistryTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.assistant = make_assistant()
        settings.initialize_settings(self.store, self.assistant)

    def tearDown(self):
        self.store.db.close()

    def test_registry_exposes_current_values_and_metadata(self):
        result = settings.list_settings(self.store, self.assistant)
        self.assertEqual(result["total"], 7)
        by_key = {item["key"]: item for item in result["items"]}
        self.assertEqual(by_key["assistant.max_tokens"]["value"], 2048)
        self.assertEqual(by_key["assistant.temperature"]["revision"], 0)
        self.assertFalse(by_key["assistant.context_window_tokens"]["requires_restart"])

    def test_update_persists_applies_and_records_history(self):
        result = settings.update_setting(
            self.store, self.assistant, "assistant.temperature", 0.65,
            expected_revision=0, source="conversation", conversation_id="conversation-1",
            change_summary="Use a more creative response style",
        )
        self.assertTrue(result["changed"])
        self.assertEqual(self.assistant.config.temperature, 0.65)
        self.assertEqual(result["setting"]["revision"], 1)
        history = settings.list_setting_history(self.store)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["source"], "conversation")
        self.assertEqual(history[0]["conversation_id"], "conversation-1")
        self.assertEqual(history[0]["previous_value"], 0.2)
        self.assertEqual(history[0]["new_value"], 0.65)

    def test_stale_revision_is_rejected(self):
        settings.update_setting(
            self.store, self.assistant, "assistant.max_tokens", 4096,
            expected_revision=0,
        )
        with self.assertRaises(settings.SettingsConflictError):
            settings.update_setting(
                self.store, self.assistant, "assistant.max_tokens", 8192,
                expected_revision=0,
            )
        self.assertEqual(self.assistant.config.max_tokens, 4096)

    def test_invalid_values_do_not_change_runtime_or_storage(self):
        for value in (True, 0, 65536, 1.5):
            with self.subTest(value=value):
                with self.assertRaises(settings.SettingsValidationError):
                    settings.update_setting(
                        self.store, self.assistant, "assistant.max_tokens", value,
                        expected_revision=0,
                    )
        self.assertEqual(self.assistant.config.max_tokens, 2048)
        self.assertEqual(settings.list_settings(self.store, self.assistant)["items"][0]["revision"], 0)

    def test_restore_creates_a_new_revision_and_preserves_history(self):
        first = settings.update_setting(
            self.store, self.assistant, "assistant.memory_limit", 12,
            expected_revision=0,
        )
        settings.update_setting(
            self.store, self.assistant, "assistant.memory_limit", 16,
            expected_revision=1,
        )
        restored = settings.restore_setting(
            self.store, self.assistant, 1, expected_revision=2,
        )
        self.assertEqual(restored["setting"]["value"], 8)
        self.assertEqual(restored["setting"]["revision"], 3)
        self.assertEqual(self.assistant.config.memory_limit, 8)
        self.assertEqual(len(settings.list_setting_history(self.store)), 3)

    def test_reinitialization_preserves_original_defaults(self):
        settings.update_setting(
            self.store, self.assistant, "assistant.temperature", 0.65,
            expected_revision=0,
        )
        settings.initialize_settings(self.store, self.assistant)
        temperature = next(
            item for item in settings.list_settings(self.store, self.assistant)["items"]
            if item["key"] == "assistant.temperature"
        )
        self.assertEqual(temperature["value"], 0.65)
        self.assertEqual(temperature["default"], 0.2)

    def test_persisted_overrides_are_reapplied_after_restart(self):
        settings.update_setting(
            self.store, self.assistant, "assistant.history_messages", 24,
            expected_revision=0,
        )
        restarted = make_assistant()
        settings.initialize_settings(self.store, restarted)
        self.assertEqual(restarted.config.history_messages, 24)
        self.assertEqual(
            next(item for item in settings.list_settings(self.store, restarted)["items"]
                 if item["key"] == "assistant.history_messages")["default"],
            16,
        )

    def test_setting_specific_tools_have_unambiguous_native_value_types(self):
        tools = {
            item["function"]["name"]: item["function"]
            for item in settings.setting_tools()
        }
        temperature = tools["set_setting_assistant_temperature"]
        self.assertEqual(
            temperature["parameters"]["properties"]["value"]["type"],
            "number",
        )
        self.assertIn("JSON number", temperature["description"])
        max_tokens = tools["set_setting_assistant_max_tokens"]
        self.assertEqual(
            max_tokens["parameters"]["properties"]["value"]["type"],
            "integer",
        )
        prompt = tools["set_setting_system_prompt"]
        self.assertEqual(
            prompt["parameters"]["properties"]["value"]["type"],
            "string",
        )
        self.assertNotIn("key", temperature["parameters"]["properties"])

    def test_setting_specific_tool_updates_temperature(self):
        result = settings.execute_setting_tool(
            self.store, self.assistant, "set_setting_assistant_temperature",
            {"value": 0.35},
            conversation_id="conversation-typed-tool",
        )
        self.assertTrue(result["changed"])
        self.assertEqual(self.assistant.config.temperature, 0.35)
        history = settings.list_setting_history(self.store)
        self.assertEqual(history[0]["key"], "assistant.temperature")
        self.assertEqual(history[0]["source"], "conversation")

    def test_explicit_numbered_restore_requests_are_detected_without_guessing(self):
        cases = {
            "Restore exact change_id 5": 5,
            "Please revert change #12": 12,
            "Undo the settings history entry 3": 3,
            "Can you restore assistant.temperature?": None,
            "Show me change_id 5": None,
            "I might want to restore change 7 later": None,
        }
        for request, expected in cases.items():
            with self.subTest(request=request):
                self.assertEqual(
                    explicit_settings_restore_change_id(request), expected,
                )

    def test_history_and_restore_tools_are_registered(self):
        tools = {
            item["function"]["name"]: item["function"]
            for item in settings.setting_tools()
        }
        self.assertIn("list_setting_history", tools)
        self.assertIn("restore_setting", tools)
        self.assertEqual(
            tools["restore_setting"]["parameters"]["properties"]["change_id"]["type"],
            "integer",
        )
        self.assertEqual(
            tools["restore_setting"]["parameters"]["required"],
            ["change_id"],
        )
        self.assertFalse(tools["restore_setting"]["parameters"]["additionalProperties"])

    def test_conversational_history_restore_reverts_exact_change(self):
        settings.update_setting(
            self.store, self.assistant, "assistant.temperature", 0.35,
            expected_revision=0, source="conversation",
        )
        settings.update_setting(
            self.store, self.assistant, "assistant.temperature", 0.6,
            expected_revision=1, source="conversation",
        )
        history = settings.execute_setting_tool(
            self.store, self.assistant, "list_setting_history", {"limit": 10},
        )
        self.assertEqual(history["total_returned"], 2)
        self.assertEqual(history["items"][0]["change_id"], 2)

        restored = settings.execute_setting_tool(
            self.store, self.assistant, "restore_setting", {"change_id": 1},
        )
        self.assertTrue(restored["restored"])
        self.assertEqual(restored["change_id"], 1)
        self.assertEqual(restored["restored_value"], 0.2)
        self.assertEqual(restored["setting"]["revision"], 3)
        self.assertEqual(restored["source"], "restore")
        self.assertEqual(self.assistant.config.temperature, 0.2)
        history_after = settings.list_setting_history(self.store)
        self.assertEqual(len(history_after), 3)
        self.assertEqual(history_after[0]["source"], "restore")
        self.assertEqual(history_after[0]["previous_value"], 0.6)
        self.assertEqual(history_after[0]["new_value"], 0.2)

    def test_history_restore_rejects_unknown_ids_and_malformed_arguments(self):
        with self.assertRaises(settings.SettingsValidationError):
            settings.execute_setting_tool(
                self.store, self.assistant, "restore_setting", {"change_id": 999},
            )
        for arguments in ({"change_id": True}, {"change_id": "1"}, {"change_id": 1, "extra": True}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(settings.SettingsValidationError):
                    settings.execute_setting_tool(
                        self.store, self.assistant, "restore_setting", arguments,
                    )
        with self.assertRaises(settings.SettingsValidationError):
            settings.execute_setting_tool(
                self.store, self.assistant, "list_setting_history", {"limit": "10"},
            )

    def test_conversation_tools_use_the_same_registry(self):
        result = settings.execute_setting_tool(
            self.store, self.assistant, "set_setting",
            {"key": "assistant.max_tokens", "value": 3072},
            conversation_id="conversation-2",
        )
        self.assertTrue(result["changed"])
        self.assertEqual(self.assistant.config.max_tokens, 3072)
        listed = settings.execute_setting_tool(
            self.store, self.assistant, "get_setting",
            {"key": "assistant.max_tokens"},
        )
        self.assertEqual(listed["setting"]["value"], 3072)


if __name__ == "__main__":
    unittest.main()
