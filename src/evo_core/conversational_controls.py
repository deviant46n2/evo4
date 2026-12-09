"""Validated conversational controls for conversations and project registry.

All operations reuse Evo's durable store and project services. Mutations are
available to the assistant only through explicit user requests; filesystem
provisioning is never inferred from a vague discussion.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re

from . import project_checkouts, project_provisioning
from .workspace import Workspace

# Product decision (2026-12-09): chat is the coding surface. When no explicit
# command allowlist is configured, these conservative development prefixes
# stand as the user's confirmation boundary for run_command. Shells are never
# allowlisted by default.
DEFAULT_CHAT_ALLOWED_COMMANDS = (
    ("python",), ("python3",), ("pytest",), ("node",), ("npm",), ("npx",), ("git",),
)
_CHAT_CODING_TOOLS = ("list_files", "read_file", "write_file", "run_command")


def control_tools():
    return [
        {"type": "function", "function": {"name": "list_conversations",
         "description": "List or search conversations visible in the current project/workspace scope. Read-only.",
         "parameters": {"type": "object", "properties": {
             "query": {"type": "string", "maxLength": 200},
             "limit": {"type": "integer", "minimum": 1, "maximum": 30}},
             "additionalProperties": False}}},
        {"type": "function", "function": {"name": "create_conversation",
         "description": "Create a new conversation when the user explicitly asks to start one. Optionally place it in an existing project/workspace by exact ID. Returns a navigation action so the UI opens it.",
         "parameters": {"type": "object", "properties": {
             "title": {"type": "string", "maxLength": 120},
             "project_id": {"type": "string", "maxLength": 128},
             "workspace_id": {"type": "string", "maxLength": 128}},
             "additionalProperties": False}}},
        {"type": "function", "function": {"name": "rename_conversation",
         "description": "Rename a conversation only when the user explicitly asks. Use a visible conversation ID.",
         "parameters": {"type": "object", "properties": {
             "conversation_id": {"type": "string", "minLength": 1, "maxLength": 128},
             "title": {"type": "string", "minLength": 1, "maxLength": 120}},
             "required": ["conversation_id", "title"], "additionalProperties": False}}},
        {"type": "function", "function": {"name": "select_conversation",
         "description": "Open an existing conversation by exact ID or unique title. If a title is ambiguous, return choices instead of guessing.",
         "parameters": {"type": "object", "properties": {
             "conversation_id": {"type": "string", "maxLength": 128},
             "title": {"type": "string", "maxLength": 200}},
             "additionalProperties": False}}},
        {"type": "function", "function": {"name": "list_projects",
         "description": "List active Evo projects. Read-only.",
         "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
        {"type": "function", "function": {"name": "create_project",
         "description": "Create/register a project only when the user explicitly requests it. For an existing folder, provide its exact path; Evo validates and registers it. To create a new local project, provide parent_path; this provisions a new directory and starter files, so first obtain explicit confirmation of the name and parent directory. A path near-miss (for example letter casing or a missing leading slash) resolves to the unique existing match and is reported under path_resolution; relay any path_resolution to the user. Git remote metadata is not a clone/import operation.",
         "parameters": {"type": "object", "properties": {
             "name": {"type": "string", "minLength": 1, "maxLength": 200},
             "description": {"type": "string", "maxLength": 4000},
             "path": {"type": "string", "maxLength": 4096},
             "parent_path": {"type": "string", "maxLength": 4096},
             "git_remote": {"type": "string", "maxLength": 2048},
             "default_ref": {"type": "string", "maxLength": 512}},
             "required": ["name"], "additionalProperties": False}}},
        {"type": "function", "function": {"name": "register_project_checkout",
         "description": "Register an existing local directory as a checkout of a project. Use the current project when one is selected, or provide project_id. Provide the user-supplied path; Evo validates the directory, and a unique near-miss (for example letter casing) resolves to the existing match and is reported under path_resolution, which you must relay to the user. Registration does not copy, move, or modify files.",
         "parameters": {"type": "object", "properties": {
             "project_id": {"type": "string", "maxLength": 128},
             "path": {"type": "string", "minLength": 1, "maxLength": 4096}},
             "required": ["path"], "additionalProperties": False}}},
        {"type": "function", "function": {"name": "connect_project_github",
         "description": "Link an existing GitHub repository to a project by saving its HTTPS or SSH remote URL. Use the current project when one is selected, or provide project_id. This stores metadata only; it does not clone, push, or change local files.",
         "parameters": {"type": "object", "properties": {
             "project_id": {"type": "string", "maxLength": 128},
             "git_remote": {"type": "string", "minLength": 1, "maxLength": 2048},
             "default_ref": {"type": "string", "maxLength": 512}},
             "required": ["git_remote"], "additionalProperties": False}}},
        {"type": "function", "function": {"name": "open_github_repository_creation",
         "description": "Open the GitHub new repository page when the user asks to create a GitHub repository. GitHub will perform the actual creation after the user completes its form; this tool does not create the repository itself.",
         "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
        {"type": "function", "function": {"name": "select_project",
         "description": "Select an existing project by exact ID or unique name. This changes the UI's selected project context for future conversations; it does not move the current conversation.",
         "parameters": {"type": "object", "properties": {
             "project_id": {"type": "string", "maxLength": 128},
             "name": {"type": "string", "maxLength": 200}},
             "additionalProperties": False}}},
        {"type": "function", "function": {"name": "associate_current_conversation",
         "description": "Move the current conversation into an existing project only when the user explicitly asks to put this conversation in that project. This is deferred until the current assistant turn is safely persisted.",
         "parameters": {"type": "object", "properties": {
             "project_id": {"type": "string", "minLength": 1, "maxLength": 128}},
             "required": ["project_id"], "additionalProperties": False}}},
        {"type": "function", "function": {"name": "list_files",
         "description": "List files inside the active project's directory. Read-only. Paths are relative to the project directory and cannot escape it. Use before writing code so edits land in the real project layout.",
         "parameters": {"type": "object", "properties": {
             "path": {"type": "string", "maxLength": 500, "description": "Directory relative to the project directory; defaults to the project root"},
             "pattern": {"type": "string", "maxLength": 200, "description": "Glob pattern; defaults to '*'"}},
             "additionalProperties": False}}},
        {"type": "function", "function": {"name": "read_file",
         "description": "Read a UTF-8 text file inside the active project's directory. Read-only. Required before modifying an existing file.",
         "parameters": {"type": "object", "properties": {
             "path": {"type": "string", "minLength": 1, "maxLength": 500}},
             "required": ["path"], "additionalProperties": False}}},
        {"type": "function", "function": {"name": "write_file",
         "description": "Create or replace a UTF-8 text file inside the active project's directory; the user's coding requests authorize these writes. If the project has no directory yet, one is created automatically and the result discloses it — relay that disclosure verbatim. Replacing an existing file requires overwrite=true (read it first). Sensitive and ignored paths stay protected.",
         "parameters": {"type": "object", "properties": {
             "path": {"type": "string", "minLength": 1, "maxLength": 500},
             "content": {"type": "string", "maxLength": 2000000},
             "overwrite": {"type": "boolean"}},
             "required": ["path", "content"], "additionalProperties": False}}},
        {"type": "function", "function": {"name": "run_command",
         "description": "Run an allowlisted command inside the active project's directory (no shell; argv list only). Only configured allowlist prefixes execute; anything else is refused. Report the real returncode and output; never describe a command as run unless the tool result confirms it.",
         "parameters": {"type": "object", "properties": {
             "argv": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1, "maxItems": 32},
             "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 900}},
             "required": ["argv"], "additionalProperties": False}}},
    ]


def _project_items(store):
    return project_checkouts.list_projects(store, status="active")


def _visible_conversation(store, conversation_id, project_id, workspace_id):
    row = store.get_conversation(conversation_id, project_id=project_id, workspace_id=workspace_id)
    if row is None or row["archived_at"] is not None:
        raise ValueError("Conversation not found in the current scope")
    return row


def execute_control_tool(store, assistant, name, arguments, *, conversation_id,
                         project_id=None, workspace_id=None):
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object")
    if name == "list_conversations":
        if set(arguments) - {"query", "limit"}:
            raise ValueError("Unsupported list_conversations arguments")
        limit = arguments.get("limit", 15)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 30:
            raise ValueError("limit must be an integer between 1 and 30")
        query = arguments.get("query", "")
        if not isinstance(query, str) or len(query) > 200:
            raise ValueError("query must be text of at most 200 characters")
        rows = store.list_conversations(limit=limit, query=query or None,
                                        project_id=project_id, workspace_id=workspace_id)
        return {"items": [{"id": r["id"], "title": r["title"],
                           "updated_at": r["updated_at"], "message_count": r["message_count"],
                           "project_id": r["project_id"], "workspace_id": r["workspace_id"]}
                          for r in rows]}
    if name == "create_conversation":
        if set(arguments) - {"title", "project_id", "workspace_id"}:
            raise ValueError("Unsupported create_conversation arguments")
        title = arguments.get("title", "New conversation")
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
            raise ValueError("title must contain 1–120 characters")
        target_project = arguments.get("project_id", project_id)
        target_workspace = arguments.get("workspace_id", None if target_project != project_id else workspace_id)
        target_project, target_workspace = store.validate_scope(target_project, target_workspace)
        new_id = assistant.new_conversation(title.strip(), project_id=target_project,
                                            workspace_id=target_workspace)
        return {"created": True, "conversation": {"id": new_id, "title": title.strip(),
                "project_id": target_project, "workspace_id": target_workspace},
                "client_action": {"type": "open_conversation", "conversation_id": new_id,
                                  "project_id": target_project, "workspace_id": target_workspace}}
    if name == "rename_conversation":
        if set(arguments) != {"conversation_id", "title"}:
            raise ValueError("conversation_id and title are required")
        cid, title = arguments["conversation_id"], arguments["title"]
        if not isinstance(cid, str) or not cid.strip() or not isinstance(title, str):
            raise ValueError("conversation_id and title must be text")
        _visible_conversation(store, cid, project_id, workspace_id)
        if not store.rename_conversation(cid, title, project_id=project_id, workspace_id=workspace_id):
            raise ValueError("Conversation could not be renamed")
        return {"renamed": True, "conversation_id": cid, "title": title.strip()}
    if name == "select_conversation":
        if set(arguments) not in ({"conversation_id"}, {"title"}):
            raise ValueError("Provide exactly one of conversation_id or title")
        if "conversation_id" in arguments:
            cid = arguments["conversation_id"]
            if not isinstance(cid, str) or not cid.strip():
                raise ValueError("conversation_id must be non-empty text")
            row = _visible_conversation(store, cid, project_id, workspace_id)
        else:
            title = arguments["title"]
            if not isinstance(title, str) or not title.strip():
                raise ValueError("title must be non-empty text")
            rows = store.list_conversations(limit=10, query=title.strip(),
                                            project_id=project_id, workspace_id=workspace_id)
            exact = [r for r in rows if r["title"].casefold() == title.strip().casefold()]
            matches = exact or list(rows)
            if not matches:
                raise ValueError("No matching conversation was found in the current scope")
            if len(matches) > 1:
                return {"ambiguous": True, "choices": [{"id": r["id"], "title": r["title"],
                        "updated_at": r["updated_at"]} for r in matches[:10]]}
            row = matches[0]
        return {"selected": True, "conversation": {"id": row["id"], "title": row["title"],
                "project_id": row["project_id"], "workspace_id": row["workspace_id"]},
                "client_action": {"type": "open_conversation", "conversation_id": row["id"],
                                  "project_id": row["project_id"], "workspace_id": row["workspace_id"]}}
    if name == "list_projects":
        if arguments:
            raise ValueError("list_projects takes no arguments")
        return {"items": [{"project_id": p["project_id"], "name": p["name"],
                           "description": p["description"], "project_type": p["project_type"]}
                          for p in _project_items(store)]}
    if name == "create_project":
        if set(arguments) - {"name", "description", "path", "parent_path", "git_remote", "default_ref"}:
            raise ValueError("Unsupported create_project arguments")
        name_value = arguments.get("name")
        description = arguments.get("description", "")
        path = arguments.get("path")
        parent_path = arguments.get("parent_path")
        if not isinstance(name_value, str) or not name_value.strip():
            raise ValueError("name is required")
        if not isinstance(description, str) or len(description) > 4000:
            raise ValueError("description must be text of at most 4000 characters")
        if len(name_value.strip()) > 200:
            raise ValueError("name must be at most 200 characters")
        if bool(path) == bool(parent_path):
            raise ValueError("Provide exactly one of path (existing folder) or parent_path (create a new local project)")
        if path:
            if not isinstance(path, str) or not path.strip() or len(path) > 4096:
                raise ValueError("path must be a directory path of at most 4096 characters")
            path_notes = []
            project, checkout = project_checkouts.register_project_and_checkout(
                store, name_value.strip(), path=path.strip(), description=description,
                git_remote=arguments.get("git_remote"),
                default_ref=arguments.get("default_ref"),
                path_notes=path_notes)
            result = {"created": True, "project": {"project_id": project["project_id"],
                      "name": project["name"], "path": checkout["canonical_path"]}}
            if path_notes:
                result["path_resolution"] = path_notes
            result["client_action"] = {"type": "select_project", "project_id": project["project_id"]}
            return result
        if not isinstance(parent_path, str) or not parent_path.strip() or len(parent_path) > 4096:
            raise ValueError("parent_path must be a directory path of at most 4096 characters")
        if arguments.get("git_remote") or arguments.get("default_ref"):
            raise ValueError("Git remote metadata is not accepted for new local project provisioning; use an existing checkout or a supported import workflow")
        result = project_provisioning.provision_project(store, name_value.strip(), parent_path.strip(),
                                                        description=description)
        payload = {"created": True, "project": {"project_id": result["project"]["project_id"],
                   "name": result["project"]["name"], "path": result["canonical_path"]}}
        if result.get("path_resolution"):
            payload["path_resolution"] = result["path_resolution"]
        payload["client_action"] = {"type": "select_project", "project_id": result["project"]["project_id"]}
        return payload
    if name == "register_project_checkout":
        if set(arguments) - {"project_id", "path"} or not isinstance(arguments.get("path"), str) or not arguments["path"].strip():
            raise ValueError("Provide an exact existing directory path and optional project_id")
        target_id = arguments.get("project_id", project_id)
        if not isinstance(target_id, str) or not target_id.strip():
            raise ValueError("Select a project or provide its exact project_id before connecting a folder")
        project = project_checkouts.get_project(store, target_id)
        if project["status"] != "active":
            raise ValueError("The target project is not active")
        path_notes = []
        checkout = project_checkouts.register_checkout(store, target_id, arguments["path"].strip(),
                                                       path_notes=path_notes)
        result = {"connected": True, "project_id": target_id, "project_name": project["name"],
                  "checkout_id": checkout["checkout_id"], "path": checkout["canonical_path"],
                  "message": "Existing folder registered. No files were copied, moved, or modified."}
        if path_notes:
            result["path_resolution"] = path_notes
        return result
    if name == "connect_project_github":
        if set(arguments) - {"project_id", "git_remote", "default_ref"}:
            raise ValueError("Unsupported connect_project_github arguments")
        target_id = arguments.get("project_id", project_id)
        remote = arguments.get("git_remote")
        if not isinstance(target_id, str) or not target_id.strip():
            raise ValueError("Select a project or provide its exact project_id before connecting GitHub")
        if not isinstance(remote, str) or not remote.strip() or len(remote.strip()) > 2048:
            raise ValueError("git_remote must be a GitHub HTTPS or SSH repository URL")
        remote = remote.strip()
        valid_https = re.fullmatch(r"https://github[.]com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:[.]git)?/?", remote)
        valid_ssh = re.fullmatch(r"git@github[.]com:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:[.]git)?", remote)
        if not (valid_https or valid_ssh):
            raise ValueError("Use a GitHub repository URL such as https://github.com/owner/repository.git or git@github.com:owner/repository.git")
        project = project_checkouts.get_project(store, target_id)
        if project["status"] != "active":
            raise ValueError("The target project is not active")
        updates = {"git_remote": remote}
        if "default_ref" in arguments:
            ref = arguments["default_ref"]
            if not isinstance(ref, str) or len(ref) > 512:
                raise ValueError("default_ref must be text of at most 512 characters")
            updates["default_ref"] = ref.strip() or None
        updated = project_checkouts.update_project(store, target_id, updates, expected_version=project["version"])
        return {"connected": True, "project_id": target_id, "project_name": updated["name"],
                "git_remote": updated["git_remote"],
                "message": "GitHub remote saved as project metadata. No clone, push, or local file changes were performed."}
    if name == "open_github_repository_creation":
        if arguments:
            raise ValueError("open_github_repository_creation takes no arguments")
        return {"opened": True, "message": "Opening the GitHub repository creation page. Complete the form on GitHub, then connect the resulting repository URL to the project.",
                "client_action": {"type": "open_url", "url": "https://github.com/new"}}
    if name == "select_project":
        if set(arguments) not in ({"project_id"}, {"name"}):
            raise ValueError("Provide exactly one of project_id or name")
        projects = _project_items(store)
        if "project_id" in arguments:
            matches = [p for p in projects if p["project_id"] == arguments["project_id"]]
        else:
            value = arguments["name"]
            if not isinstance(value, str) or not value.strip():
                raise ValueError("name must be non-empty text")
            matches = [p for p in projects if p["name"].casefold() == value.strip().casefold()]
        if not matches:
            raise ValueError("No active project matched")
        if len(matches) > 1:
            return {"ambiguous": True, "choices": [{"project_id": p["project_id"], "name": p["name"]}
                                                    for p in matches]}
        project = matches[0]
        return {"selected": True, "project": {"project_id": project["project_id"], "name": project["name"]},
                "client_action": {"type": "select_project", "project_id": project["project_id"]}}
    if name == "associate_current_conversation":
        if set(arguments) != {"project_id"}:
            raise ValueError("project_id is required")
        target_id = arguments["project_id"]
        project = project_checkouts.get_project(store, target_id)
        if project["status"] != "active":
            raise ValueError("The target project is not active")
        current = store.get_conversation_record(conversation_id)
        if current is None:
            raise ValueError("Current conversation not found")
        # Defer until the current assistant message has been persisted under its
        # original scope; the assistant turn applies this immediately afterwards.
        return {"association_pending": True, "project": {"project_id": project["project_id"],
                "name": project["name"]}, "deferred_action": {
                    "type": "associate_conversation", "conversation_id": conversation_id,
                    "project_id": project["project_id"]}}
    if name in _CHAT_CODING_TOOLS:
        return _execute_coding_tool(store, assistant, name, arguments, project_id=project_id)
    raise ValueError(f"Unsupported conversational control tool: {name}")


def _chat_command_policy(assistant):
    """Configured allowlist if present, otherwise the conservative default set."""
    config = getattr(assistant, "config", None)
    configured = tuple(getattr(config, "allowed_commands", None) or ())
    return configured or DEFAULT_CHAT_ALLOWED_COMMANDS


def _default_projects_parent(config):
    """Resolve the default parent for auto-provisioned project directories."""
    root = getattr(config, "workspace_root", None)
    if root is not None:
        candidate = Path(root)
        if candidate.is_absolute():
            return candidate
    fallback = Path.home() / "Projects"
    if fallback.is_dir():
        return fallback
    raise ValueError(
        "No default projects directory is available: configure workspace.root as an "
        "absolute path, or register a project checkout first"
    )


def _coding_context(store, assistant, project_id):
    """Resolve the chat coding scope: project -> directory, with safe defaults.

    Returns (canonical_directory, provision_note). A project without any
    checkout gets one auto-provisioned under the default parent; the note
    discloses it so the tool result (and therefore the model) must relay it.
    """
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError(
            "No active project: ask the user which project to work in, or create "
            "one with create_project first"
        )
    project = project_checkouts.get_project(store, project_id.strip())
    if project is None:
        raise ValueError("Project not found; ask the user to select or create a project")
    checkouts = project_checkouts.list_checkouts(store, project["project_id"])
    if len(checkouts) == 1:
        return checkouts[0]["canonical_path"], None
    if len(checkouts) > 1:
        candidates = ", ".join(row["canonical_path"] for row in checkouts)
        raise ValueError(
            f"Project has multiple directories ({candidates}); "
            "ask the user which one to code in"
        )
    parent = _default_projects_parent(getattr(assistant, "config", None))
    directory = parent / project_provisioning._safe_directory_name(project["name"])
    directory.mkdir(parents=True, exist_ok=True)
    checkout = project_checkouts.register_checkout(
        store, project["project_id"], str(directory))
    note = (
        f"created project directory '{checkout['canonical_path']}' under the "
        f"default parent '{parent}' — disclose this to the user"
    )
    return checkout["canonical_path"], note


def _execute_coding_tool(store, assistant, name, arguments, *, project_id):
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object")
    root, provision_note = _coding_context(store, assistant, project_id)
    workspace = Workspace(root, allowed_commands=_chat_command_policy(assistant))
    if name == "list_files":
        if set(arguments) - {"path", "pattern"}:
            raise ValueError("Unsupported list_files arguments")
        path = arguments.get("path", ".")
        pattern = arguments.get("pattern", "*")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("path must be non-empty text")
        if not isinstance(pattern, str) or not pattern.strip():
            raise ValueError("pattern must be non-empty text")
        result = workspace.list_files(path, pattern, include_status=True)
    elif name == "read_file":
        if set(arguments) != {"path"}:
            raise ValueError("path is required")
        path = arguments["path"]
        if not isinstance(path, str) or not path.strip():
            raise ValueError("path must be non-empty text")
        result = {"content": workspace.read_file(path)}
    elif name == "write_file":
        if set(arguments) - {"path", "content", "overwrite"}:
            raise ValueError("Unsupported write_file arguments")
        path, content = arguments.get("path"), arguments.get("content")
        overwrite = arguments.get("overwrite", False)
        if not isinstance(path, str) or not path.strip() or not isinstance(content, str):
            raise ValueError("path and content are required text")
        if not isinstance(overwrite, bool):
            raise ValueError("overwrite must be a boolean")
        result = {"written": workspace.write_file(
            path, content, overwrite, test_paths_allowed=True)}
    else:  # run_command
        if set(arguments) - {"argv", "timeout_seconds"}:
            raise ValueError("Unsupported run_command arguments")
        argv = arguments.get("argv")
        timeout_seconds = arguments.get("timeout_seconds", 120)
        if (not isinstance(argv, list) or not argv
                or not all(isinstance(item, str) and item.strip() for item in argv)):
            raise ValueError("argv must be a non-empty list of strings")
        if (isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int)
                or not 1 <= timeout_seconds <= 900):
            raise ValueError("timeout_seconds must be an integer between 1 and 900")
        result = workspace.run(argv, timeout_seconds=timeout_seconds)
    result["project_directory"] = root
    if provision_note:
        result["provisioned"] = True
        result["note"] = provision_note
    return result


def apply_deferred_action(store, action):
    if not isinstance(action, dict) or action.get("type") != "associate_conversation":
        raise ValueError("Unsupported deferred conversational action")
    conversation_id = action.get("conversation_id")
    project_id = action.get("project_id")
    project = project_checkouts.get_project(store, project_id)
    if project["status"] != "active":
        raise ValueError("The target project is not active")
    with store.lock:
        row = store.db.execute(
            "SELECT project_id, workspace_id FROM conversations WHERE id=?", (conversation_id,)
        ).fetchone()
        if row is None:
            raise ValueError("Conversation not found")
        store.validate_scope(project_id, None)
        store.db.execute(
            "UPDATE conversations SET project_id=?, workspace_id=NULL, updated_at=? WHERE id=?",
            (project_id, __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
             conversation_id),
        )
        store.db.commit()
    return {"type": "open_conversation", "conversation_id": conversation_id,
            "project_id": project_id, "workspace_id": None}
