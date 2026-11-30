"""Validated, persistent application settings shared by the UI and conversation tools.

Settings are deliberately an allowlisted registry. A model can request a change,
but validation, persistence, revision checks, and runtime application stay here.
"""
from dataclasses import replace
from datetime import datetime, timezone
import json
import math


_DEFINITIONS = (
    {
        "key": "assistant.max_tokens",
        "attribute": "max_tokens",
        "label": "Maximum response length",
        "description": "Upper limit for tokens generated in one reply.",
        "category": "Response",
        "type": "integer",
        "minimum": 128,
        "maximum": 32768,
        "step": 128,
        "unit": "tokens",
    },
    {
        "key": "assistant.temperature",
        "attribute": "temperature",
        "label": "Response temperature",
        "description": "Lower values are more predictable; higher values allow more variation.",
        "category": "Response",
        "type": "number",
        "minimum": 0.0,
        "maximum": 2.0,
        "step": 0.05,
        "unit": "",
    },
    {
        "key": "assistant.memory_limit",
        "attribute": "memory_limit",
        "label": "Memories per reply",
        "description": "Maximum number of relevant saved memories retrieved for a message.",
        "category": "Context & memory",
        "type": "integer",
        "minimum": 1,
        "maximum": 32,
        "step": 1,
        "unit": "memories",
    },
    {
        "key": "assistant.history_messages",
        "attribute": "history_messages",
        "label": "Conversation history",
        "description": "Number of recent messages considered when building context.",
        "category": "Context & memory",
        "type": "integer",
        "minimum": 2,
        "maximum": 100,
        "step": 1,
        "unit": "messages",
    },
    {
        "key": "assistant.max_history_chars",
        "attribute": "max_history_chars",
        "label": "History character budget",
        "description": "Maximum characters of recent conversation history included before context fitting.",
        "category": "Context & memory",
        "type": "integer",
        "minimum": 2000,
        "maximum": 200000,
        "step": 1000,
        "unit": "characters",
    },
    {
        "key": "assistant.context_window_tokens",
        "attribute": "context_window_tokens",
        "label": "Context budget",
        "description": "Evo's context budgeting limit. This does not resize or reconfigure the inference server's actual context window.",
        "category": "Context & memory",
        "type": "integer",
        "minimum": 4096,
        "maximum": 200000,
        "step": 1024,
        "unit": "tokens",
    },
    {
        "key": "system.prompt",
        "attribute": "system_prompt",
        "label": "Assistant instructions",
        "description": "Trusted global instructions that define Evo's default assistant behavior.",
        "category": "Instructions",
        "type": "text",
        "minimum": None,
        "maximum": 12000,
        "step": None,
        "unit": "",
    },
)
_DEFINITION_BY_KEY = {item["key"]: item for item in _DEFINITIONS}


class SettingsConflictError(ValueError):
    """Raised when a settings revision changed since it was read."""


class SettingsValidationError(ValueError):
    """Raised when a requested setting is not in the supported registry."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _ensure_tables(store):
    store.db.execute(
        """CREATE TABLE IF NOT EXISTS evo_settings (
            setting_key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK(revision > 0),
            updated_at TEXT NOT NULL
        )"""
    )
    store.db.execute(
        """CREATE TABLE IF NOT EXISTS evo_settings_history (
            change_id INTEGER PRIMARY KEY AUTOINCREMENT,
            setting_key TEXT NOT NULL,
            previous_value_json TEXT NOT NULL,
            new_value_json TEXT NOT NULL,
            revision INTEGER NOT NULL,
            source TEXT NOT NULL,
            conversation_id TEXT,
            change_summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )"""
    )
    store.db.commit()


def _normalize_value(key, value):
    definition = _DEFINITION_BY_KEY.get(key)
    if definition is None:
        raise SettingsValidationError(f"Unknown setting: {key}")
    kind = definition["type"]
    if kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise SettingsValidationError(f"{key} must be an integer")
        if not definition["minimum"] <= value <= definition["maximum"]:
            raise SettingsValidationError(
                f"{key} must be between {definition['minimum']} and {definition['maximum']}"
            )
        return value
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise SettingsValidationError(f"{key} must be a finite number")
        normalized = round(float(value), 3)
        if not definition["minimum"] <= normalized <= definition["maximum"]:
            raise SettingsValidationError(
                f"{key} must be between {definition['minimum']} and {definition['maximum']}"
            )
        return normalized
    if kind == "text":
        if not isinstance(value, str) or not value.strip():
            raise SettingsValidationError(f"{key} must be a non-empty string")
        if len(value) > definition["maximum"] or "\x00" in value:
            raise SettingsValidationError(f"{key} must be at most {definition['maximum']} characters")
        return value.strip()
    raise SettingsValidationError(f"{key} has an unsupported setting type")


def initialize_settings(store, assistant):
    """Create durable tables and apply previously saved overrides to this runtime."""
    with store.lock:
        _ensure_tables(store)
        if not hasattr(assistant, "_settings_defaults"):
            assistant._settings_defaults = {
                item["key"]: getattr(assistant.config, item["attribute"])
                for item in _DEFINITIONS
            }
        rows = store.db.execute(
            "SELECT setting_key, value_json FROM evo_settings ORDER BY setting_key"
        ).fetchall()
    overrides = {}
    for row in rows:
        key = row["setting_key"]
        value = _normalize_value(key, json.loads(row["value_json"]))
        overrides[_DEFINITION_BY_KEY[key]["attribute"]] = value
    if overrides:
        assistant.config = replace(assistant.config, **overrides)


def list_settings(store, assistant):
    with store.lock:
        _ensure_tables(store)
        rows = {
            row["setting_key"]: row
            for row in store.db.execute(
                "SELECT setting_key, value_json, revision, updated_at FROM evo_settings"
            ).fetchall()
        }
    items = []
    defaults = getattr(assistant, "_settings_defaults", {})
    for definition in _DEFINITIONS:
        key = definition["key"]
        row = rows.get(key)
        value = getattr(assistant.config, definition["attribute"])
        items.append({
            "key": key,
            "label": definition["label"],
            "description": definition["description"],
            "category": definition["category"],
            "type": definition["type"],
            "value": value,
            "default": defaults.get(key, value),
            "revision": int(row["revision"]) if row else 0,
            "updated_at": row["updated_at"] if row else None,
            "minimum": definition["minimum"],
            "maximum": definition["maximum"],
            "step": definition["step"],
            "unit": definition["unit"],
            "requires_restart": False,
        })
    return {"items": items, "total": len(items)}


def update_setting(store, assistant, key, value, *, expected_revision=None,
                   source="settings_ui", conversation_id=None, change_summary=""):
    definition = _DEFINITION_BY_KEY.get(key)
    if definition is None:
        raise SettingsValidationError(f"Unknown setting: {key}")
    normalized = _normalize_value(key, value)
    attribute = definition["attribute"]
    with store.lock:
        _ensure_tables(store)
        row = store.db.execute(
            "SELECT value_json, revision FROM evo_settings WHERE setting_key=?",
            (key,),
        ).fetchone()
        revision = int(row["revision"]) if row else 0
        if expected_revision is not None and revision != expected_revision:
            raise SettingsConflictError(
                f"{key} changed from revision {expected_revision} to {revision}; reload before saving"
            )
        previous = getattr(assistant.config, attribute)
        if previous == normalized:
            return {
                "changed": False,
                "setting": next(item for item in list_settings(store, assistant)["items"] if item["key"] == key),
                "previous_value": previous,
            }
        next_revision = revision + 1
        now = _now()
        store.db.execute(
            """INSERT INTO evo_settings_history
               (setting_key, previous_value_json, new_value_json, revision, source, conversation_id, change_summary, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (key, json.dumps(previous), json.dumps(normalized), next_revision,
             str(source)[:40], conversation_id, str(change_summary)[:1000], now),
        )
        store.db.execute(
            """INSERT INTO evo_settings(setting_key, value_json, revision, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(setting_key) DO UPDATE SET
                 value_json=excluded.value_json,
                 revision=excluded.revision,
                 updated_at=excluded.updated_at""",
            (key, json.dumps(normalized), next_revision, now),
        )
        store.db.commit()
        assistant.config = replace(assistant.config, **{attribute: normalized})
    setting = next(item for item in list_settings(store, assistant)["items"] if item["key"] == key)
    return {"changed": True, "setting": setting, "previous_value": previous}


def list_setting_history(store, limit=50):
    bounded_limit = min(max(int(limit), 1), 200)
    with store.lock:
        _ensure_tables(store)
        rows = store.db.execute(
            """SELECT change_id, setting_key, previous_value_json, new_value_json,
                      revision, source, conversation_id, change_summary, created_at
               FROM evo_settings_history ORDER BY change_id DESC LIMIT ?""",
            (bounded_limit,),
        ).fetchall()
    return [{
        "change_id": int(row["change_id"]),
        "key": row["setting_key"],
        "previous_value": json.loads(row["previous_value_json"]),
        "new_value": json.loads(row["new_value_json"]),
        "revision": int(row["revision"]),
        "source": row["source"],
        "conversation_id": row["conversation_id"],
        "change_summary": row["change_summary"],
        "created_at": row["created_at"],
    } for row in rows]


def restore_setting(store, assistant, change_id, *, expected_revision):
    with store.lock:
        _ensure_tables(store)
        row = store.db.execute(
            """SELECT setting_key, previous_value_json, change_summary
               FROM evo_settings_history WHERE change_id=?""",
            (change_id,),
        ).fetchone()
    if row is None:
        raise SettingsValidationError("Settings history entry not found")
    return update_setting(
        store, assistant, row["setting_key"], json.loads(row["previous_value_json"]),
        expected_revision=expected_revision, source="restore",
        change_summary=f"Restore change {change_id}: {row['change_summary']}",
    )


def _setting_tool_name(key):
    return "set_setting_" + key.replace(".", "_")


def setting_tools():
    tools = [
        {
            "type": "function",
            "function": {
                "name": "list_settings",
                "description": "List Evo's user-adjustable assistant settings and their current values.",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_setting",
                "description": "Read one Evo setting by its exact key.",
                "parameters": {
                    "type": "object",
                    "properties": {"key": {"type": "string", "enum": list(_DEFINITION_BY_KEY)}},
                    "required": ["key"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_setting_history",
                "description": "Inspect recent recorded setting changes. Use this to identify the exact change_id before restoring a setting.",
                "parameters": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 200}},
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "restore_setting",
                "description": "Restore a setting to the value recorded as previous_value in one exact history entry. Only use when the user explicitly asks to restore/revert a recorded change. First inspect history and use its exact change_id.",
                "parameters": {
                    "type": "object",
                    "properties": {"change_id": {"type": "integer", "minimum": 1}},
                    "required": ["change_id"],
                    "additionalProperties": False,
                },
            },
        },
    ]
    # Give each setting its own typed tool. This avoids asking smaller local
    # models to infer a dependent value type from a separate key argument.
    for definition in _DEFINITIONS:
        key = definition["key"]
        value_type = definition["type"]
        json_type = {"number": "number", "integer": "integer", "text": "string"}[value_type]
        example = (
            "0.35" if value_type == "number"
            else "4096" if value_type == "integer"
            else '"Updated assistant instructions"'
        )
        tools.append({
            "type": "function",
            "function": {
                "name": _setting_tool_name(key),
                "description": (
                    f"Change {key} only when the user explicitly requests this exact setting change. "
                    f"The value must be a JSON {json_type}; example: {example}. "
                    "Do not quote numeric values. Evo validates and records the change."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "value": {"type": json_type},
                        "change_summary": {"type": "string", "maxLength": 1000},
                    },
                    "required": ["value"],
                    "additionalProperties": False,
                },
            },
        })
    return tools


def execute_setting_tool(store, assistant, name, arguments, conversation_id=None):
    if not isinstance(arguments, dict):
        raise SettingsValidationError("Tool arguments must be an object")
    if name == "list_settings":
        if arguments:
            raise SettingsValidationError("list_settings does not accept arguments")
        return list_settings(store, assistant)
    if name == "get_setting":
        if set(arguments) != {"key"}:
            raise SettingsValidationError("get_setting requires only key")
        result = list_settings(store, assistant)
        for item in result["items"]:
            if item["key"] == arguments["key"]:
                return {"setting": item}
        raise SettingsValidationError(f"Unknown setting: {arguments['key']}")
    if name == "list_setting_history":
        if set(arguments) - {"limit"}:
            raise SettingsValidationError("list_setting_history accepts only an optional limit")
        limit = arguments.get("limit", 50)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise SettingsValidationError("history limit must be an integer between 1 and 200")
        return {"items": list_setting_history(store, limit=limit), "total_returned": len(list_setting_history(store, limit=limit))}
    if name == "restore_setting":
        if set(arguments) != {"change_id"}:
            raise SettingsValidationError("restore_setting requires only change_id")
        change_id = arguments["change_id"]
        if isinstance(change_id, bool) or not isinstance(change_id, int) or change_id < 1:
            raise SettingsValidationError("change_id must be a positive integer")
        history = list_setting_history(store, limit=200)
        entry = next((item for item in history if item["change_id"] == change_id), None)
        if entry is None:
            raise SettingsValidationError("Settings history entry not found")
        current = next(
            item for item in list_settings(store, assistant)["items"]
            if item["key"] == entry["key"]
        )
        result = restore_setting(
            store, assistant, change_id, expected_revision=current["revision"],
        )
        return {
            "restored": result["changed"],
            "change_id": change_id,
            "setting": result["setting"],
            "previous_value": result["previous_value"],
            "restored_value": result["setting"]["value"],
            "source": "restore",
        }
    if name == "set_setting" or name.startswith("set_setting_"):
        if name == "set_setting":
            if set(arguments) - {"key", "value", "change_summary"} or not {"key", "value"} <= set(arguments):
                raise SettingsValidationError("set_setting requires key and value, with optional change_summary")
            key = arguments["key"]
        else:
            key = next(
                (item["key"] for item in _DEFINITIONS if _setting_tool_name(item["key"]) == name),
                None,
            )
            if key is None:
                raise SettingsValidationError(f"Unsupported settings tool: {name}")
            if set(arguments) - {"value", "change_summary"} or "value" not in arguments:
                raise SettingsValidationError(f"{name} requires value, with optional change_summary")
        result = update_setting(
            store, assistant, key, arguments["value"],
            source="conversation", conversation_id=conversation_id,
            change_summary=arguments.get("change_summary", "Changed through conversation"),
        )
        return {
            "changed": result["changed"],
            "setting": result["setting"],
            "previous_value": result["previous_value"],
        }
    raise SettingsValidationError(f"Unsupported settings tool: {name}")
