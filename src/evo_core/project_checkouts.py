import os
import sqlite3
import stat
import uuid
from pathlib import Path

from .store import utc_now


class ProjectNotFoundError(Exception):
    pass


class CheckoutNotFoundError(Exception):
    pass


class ProjectValidationError(ValueError):
    pass


class ProjectConflictError(Exception):
    pass


class ProjectArchivedError(ProjectValidationError):
    pass


class CheckoutPathError(ProjectValidationError):
    pass


class CheckoutPathConflictError(ProjectConflictError):
    pass


class CheckoutInUseError(ProjectConflictError):
    pass


def _expected_version(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ProjectValidationError("expected_version must be a positive integer")
    return value


def _text(value, field, *, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise ProjectValidationError(f"{field} must be a string")
    if required and not value.strip():
        raise ProjectValidationError(f"{field} must not be empty")
    return value.strip() if required else value


def _store_db(store):
    if store is None or not hasattr(store, "db") or not hasattr(store, "lock"):
        raise ValueError("a valid EvoStore is required")
    return store.db


def _write(store, operation):
    db = _store_db(store)
    with store.lock:
        db.execute("BEGIN IMMEDIATE")
        try:
            result = operation(db)
            db.commit()
            return result
        except Exception:
            if db.in_transaction:
                db.rollback()
            raise


def _read(store, operation):
    db = _store_db(store)
    with store.lock:
        return operation(db)


def _project_row(db, project_id):
    row = db.execute(
        "SELECT * FROM software_projects WHERE project_id=?",
        (project_id,),
    ).fetchone()
    if row is None:
        raise ProjectNotFoundError(f"project not found: {project_id}")
    return dict(row)


def _checkout_row(db, checkout_id):
    row = db.execute(
        "SELECT * FROM project_checkouts WHERE checkout_id=?",
        (checkout_id,),
    ).fetchone()
    if row is None:
        raise CheckoutNotFoundError(f"checkout not found: {checkout_id}")
    return dict(row)


def _canonical_directory(path):
    if not isinstance(path, (str, os.PathLike)):
        raise CheckoutPathError("checkout path must be a filesystem path")
    if isinstance(path, str) and not path.strip():
        raise CheckoutPathError("checkout path must not be empty")
    try:
        supplied = Path(path).expanduser()
        if not str(supplied).strip():
            raise CheckoutPathError("checkout path must not be empty")
        canonical = supplied.resolve(strict=True)
        if not stat.S_ISDIR(canonical.stat().st_mode):
            raise CheckoutPathError("checkout path must identify a directory")
        with os.scandir(canonical) as entries:
            next(entries, None)
        return str(canonical)
    except CheckoutPathError:
        raise
    except FileNotFoundError as exc:
        raise CheckoutPathError("checkout directory does not exist") from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise CheckoutPathError(f"checkout directory cannot be validated: {exc}") from exc


def _case_tolerant_walk(root, parts):
    """Walk path parts under root, adopting unique case-insensitive matches.

    Returns (resolved, corrections, ambiguous): resolved is a Path only when
    every part resolved (exactly or via a unique case-variant directory
    match); corrections are human-readable disclosures; ambiguous lists
    candidate paths when more than one case-variant match blocked the walk.
    """
    current = root
    completed = True
    corrections = []
    ambiguous = []
    for part in parts:
        exact = current / part
        if exact.is_dir():
            current = exact
            continue
        if exact.exists():
            completed = False
            break
        try:
            with os.scandir(current) as entries:
                matches = sorted(
                    entry.name for entry in entries
                    if entry.name != part
                    and entry.name.casefold() == part.casefold()
                    and entry.is_dir()
                )
        except OSError:
            matches = []
        if len(matches) == 1:
            corrections.append(f"'{part}' matched '{matches[0]}' under '{current}'")
            current = current / matches[0]
        else:
            if matches:
                ambiguous.extend(str(current / name) for name in matches)
            completed = False
            break
    return (current if completed else None), corrections, ambiguous


def resolve_project_directory(path, *, notes=None):
    """Validate a user-supplied directory path with bounded near-miss tolerance.

    Exact, existing paths behave exactly like _canonical_directory. When the
    supplied path does not exist, bounded near-miss resolution may adopt a
    unique case-insensitive variant (per component) or, for relative input,
    the absolute interpretation of the same parts. A resolution is adopted
    only when exactly one candidate exists across interpretations; every
    deviation is disclosed through `notes`. Ambiguous near-misses raise with
    candidate suggestions; when no candidate is found, the original strict
    error is preserved. Callers that require strictness (task workspaces)
    keep using _canonical_directory directly.
    """
    if not isinstance(path, (str, os.PathLike)):
        raise CheckoutPathError("checkout path must be a filesystem path")
    if isinstance(path, str) and not path.strip():
        raise CheckoutPathError("checkout path must not be empty")
    supplied = Path(path).expanduser()
    if not str(supplied).strip():
        raise CheckoutPathError("checkout path must not be empty")
    try:
        return _canonical_directory(supplied)
    except CheckoutPathError as exc:
        # The `as` target is unbound at block end; keep the object explicitly
        # so it can be re-raised when near-miss analysis finds no candidate.
        strict_error = exc

    if supplied.is_absolute():
        interpretations = [(Path(supplied.anchor), list(supplied.parts)[1:], False)]
    else:
        interpretations = [
            (Path.cwd(), list(supplied.parts), False),
            (Path("/"), list(supplied.parts), True),
        ]

    resolutions = {}
    ambiguous = []
    for root, parts, reinterpreted in interpretations:
        resolved, corrections, candidates = _case_tolerant_walk(root, parts)
        ambiguous.extend(candidates)
        if resolved is None:
            continue
        pieces = list(corrections)
        if reinterpreted:
            pieces.append("relative input interpreted as absolute")
        resolutions.setdefault(str(resolved), pieces)
    unique = sorted(resolutions)
    if len(unique) == 1:
        canonical = _canonical_directory(Path(unique[0]))
        pieces = resolutions[unique[0]]
        detail = f" ({'; '.join(pieces)})" if pieces else ""
        if notes is not None:
            notes.append(f"resolved '{path}' to '{canonical}'{detail}")
        return canonical
    if len(unique) > 1:
        raise CheckoutPathError(
            "checkout directory does not exist; multiple near-miss candidates: "
            + ", ".join(unique[:5])
        )
    if ambiguous:
        raise CheckoutPathError(
            "checkout directory does not exist; ambiguous case-insensitive matches: "
            + ", ".join(sorted(set(ambiguous))[:5])
        )
    raise strict_error


def _availability(path):
    try:
        target = Path(path)
        info = target.stat()
        if not stat.S_ISDIR(info.st_mode):
            return "unavailable"
        with os.scandir(target) as entries:
            next(entries, None)
        return "available"
    except FileNotFoundError:
        return "missing"
    except (OSError, RuntimeError, ValueError):
        return "unavailable"


def register_project(
    store,
    name,
    *,
    description="",
    git_remote=None,
    default_ref=None,
    project_type=None,
):
    name = _text(name, "name", required=True)
    description = _text(description, "description")
    git_remote = _text(git_remote, "git_remote")
    default_ref = _text(default_ref, "default_ref")
    project_type = _text(project_type, "project_type")
    project_id = str(uuid.uuid4())
    now = utc_now()

    def operation(db):
        db.execute(
            """INSERT INTO software_projects
               (project_id, name, description, git_remote, default_ref,
                project_type, status, created_at, updated_at, version)
               VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, 1)""",
            (project_id, name, description, git_remote, default_ref,
             project_type, now, now),
        )
        return _project_row(db, project_id)

    return _write(store, operation)


def get_project(store, project_id):
    return _read(store, lambda db: _project_row(db, project_id))


def list_projects(store, status=None):
    if status is not None and status not in {"active", "archived"}:
        raise ProjectValidationError("status must be active or archived")
    def operation(db):
        if status is None:
            rows = db.execute(
                "SELECT * FROM software_projects ORDER BY updated_at DESC, project_id",
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM software_projects WHERE status=? ORDER BY updated_at DESC, project_id",
                (status,),
            ).fetchall()
        return [dict(row) for row in rows]
    return _read(store, operation)


def update_project(store, project_id, updates, *, expected_version):
    expected_version = _expected_version(expected_version)
    if not isinstance(updates, dict):
        raise ProjectValidationError("updates must be an object")
    allowed = {"name", "description", "git_remote", "default_ref", "project_type"}
    unknown = set(updates) - allowed
    if unknown:
        raise ProjectValidationError(f"unsupported project fields: {sorted(unknown)}")
    if not updates:
        raise ProjectValidationError("no mutable fields supplied")

    normalized = {}
    for field, value in updates.items():
        if field == "name":
            normalized[field] = _text(value, field, required=True)
        else:
            normalized[field] = _text(value, field)

    def operation(db):
        project = _project_row(db, project_id)
        if project["version"] != expected_version:
            raise ProjectConflictError("stale project version")
        assignments = [f"{field}=?" for field in normalized]
        values = list(normalized.values())
        now = utc_now()
        assignments.extend(["updated_at=?", "version=?"])
        values.extend([now, expected_version + 1, project_id, expected_version])
        cursor = db.execute(
            f"UPDATE software_projects SET {', '.join(assignments)} "
            "WHERE project_id=? AND version=?",
            values,
        )
        if cursor.rowcount != 1:
            raise ProjectConflictError("stale project version")
        return _project_row(db, project_id)

    return _write(store, operation)


def _set_project_status(store, project_id, expected_version, status):
    expected_version = _expected_version(expected_version)

    def operation(db):
        project = _project_row(db, project_id)
        if project["version"] != expected_version:
            raise ProjectConflictError("stale project version")
        now = utc_now()
        cursor = db.execute(
            """UPDATE software_projects
               SET status=?, updated_at=?, version=?
               WHERE project_id=? AND version=?""",
            (status, now, expected_version + 1, project_id, expected_version),
        )
        if cursor.rowcount != 1:
            raise ProjectConflictError("stale project version")
        return _project_row(db, project_id)

    return _write(store, operation)


def archive_project(store, project_id, *, expected_version):
    return _set_project_status(store, project_id, expected_version, "archived")


def reactivate_project(store, project_id, *, expected_version):
    return _set_project_status(store, project_id, expected_version, "active")


def delete_project(store, project_id, *, expected_version, delete_conversations=False):
    """Delete a project with data-preservation semantics (D-031, amended D-032).

    Two honest paths:

    - Hard delete (clean projects): conversations only when explicitly
      confirmed (``delete_conversations``), then task-workspace state and
      its file changes cascade, workspace bindings cascade, checkout
      registrations are removed (the folders on disk are never touched),
      and the project row goes.
    - Archive tombstone (provenance-tied projects): invocation snapshots
      and binding history are append-only by architectural trigger — they
      are never fought. When either references the project's workspaces,
      confirmed conversations are still removed, but the project is
      archived instead: it leaves the active list while its record and
      provenance survive.

    Version conflicts follow the existing archive/reactivate contract.
    """
    expected_version = _expected_version(expected_version)
    if not isinstance(delete_conversations, bool):
        raise ProjectValidationError("delete_conversations must be a boolean")

    def _table_exists(db, name):
        return db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone() is not None

    def operation(db):
        project = _project_row(db, project_id)
        if project["version"] != expected_version:
            raise ProjectConflictError("stale project version")
        conversation_ids = [
            row["id"] for row in db.execute(
                "SELECT id FROM conversations WHERE project_id=?", (project_id,)).fetchall()
        ]
        if conversation_ids and not delete_conversations:
            raise ProjectConflictError(
                f"this project still has {len(conversation_ids)} conversation(s); "
                "move or delete them first, or pass delete_conversations=true"
            )
        workspace_ids = [
            row["workspace_id"] for row in db.execute(
                "SELECT workspace_id FROM workspaces WHERE project_id=?", (project_id,)).fetchall()
        ]
        # Provenance diagnosis (D-032): snapshots and binding history are
        # delete-protected by trigger; their presence forces the tombstone.
        snapshot_count = 0
        history_count = 0
        if workspace_ids and _table_exists(db, "runtime_invocation_snapshots"):
            placeholders = ",".join("?" for _ in workspace_ids)
            snapshot_count = db.execute(
                f"SELECT COUNT(*) AS n FROM runtime_invocation_snapshots WHERE workspace_id IN ({placeholders})",
                workspace_ids).fetchone()["n"]
        if workspace_ids and _table_exists(db, "workspace_binding_history"):
            placeholders = ",".join("?" for _ in workspace_ids)
            history_count = db.execute(
                f"SELECT COUNT(*) AS n FROM workspace_binding_history WHERE workspace_id IN ({placeholders})",
                workspace_ids).fetchone()["n"]

        if snapshot_count or history_count:
            # Tombstone path: remove confirmed conversations, archive the
            # project, preserve every provenance record and binding.
            if conversation_ids:
                for conversation_id in conversation_ids:
                    # messages cascade via the conversations FK.
                    db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
            cursor = db.execute(
                """UPDATE software_projects
                   SET status='archived', updated_at=?, version=?
                   WHERE project_id=? AND version=?""",
                (utc_now(), expected_version + 1, project_id, expected_version),
            )
            if cursor.rowcount != 1:
                raise ProjectConflictError("stale project version")
            return {
                "deleted": False,
                "archived": True,
                "conversations_deleted": len(conversation_ids),
                "task_workspaces_deleted": 0,
                "file_changes_deleted": 0,
                "workspaces_deleted": 0,
                "checkouts_deleted": 0,
            }

        # Hard path.
        file_changes_deleted = 0
        task_workspaces_deleted = 0
        if _table_exists(db, "task_workspace_file_changes") and _table_exists(db, "task_workspaces"):
            file_changes_deleted = db.execute(
                """DELETE FROM task_workspace_file_changes
                   WHERE operation_id IN (SELECT operation_id FROM task_workspaces WHERE project_id=?)""",
                (project_id,)).rowcount
            task_workspaces_deleted = db.execute(
                "DELETE FROM task_workspaces WHERE project_id=?", (project_id,)).rowcount
        for conversation_id in conversation_ids:
            db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
        for workspace_id in workspace_ids:
            db.execute("DELETE FROM workspaces WHERE workspace_id=?", (workspace_id,))
        checkouts_deleted = db.execute(
            "DELETE FROM project_checkouts WHERE project_id=?", (project_id,)).rowcount
        cursor = db.execute(
            "DELETE FROM software_projects WHERE project_id=? AND version=?",
            (project_id, expected_version),
        )
        if cursor.rowcount != 1:
            raise ProjectConflictError("stale project version")
        return {
            "deleted": True,
            "archived": False,
            "conversations_deleted": len(conversation_ids),
            "task_workspaces_deleted": task_workspaces_deleted,
            "file_changes_deleted": file_changes_deleted,
            "workspaces_deleted": len(workspace_ids),
            "checkouts_deleted": checkouts_deleted,
        }

    return _write(store, operation)


def list_all_checkouts(store):
    def operation(db):
        rows = db.execute("SELECT * FROM project_checkouts ORDER BY created_at, checkout_id").fetchall()
        return [dict(row) for row in rows]
    return _read(store, operation)


def _paths_overlap(left, right):
    left_path = Path(left)
    right_path = Path(right)
    try:
        left_path.relative_to(right_path)
        return True
    except ValueError:
        pass
    try:
        right_path.relative_to(left_path)
        return True
    except ValueError:
        pass
    return False


def register_checkout(
    store,
    project_id,
    path,
    *,
    branch_or_ref=None,
    last_known_commit=None,
    path_notes=None,
):
    canonical_path = resolve_project_directory(path, notes=path_notes)
    branch_or_ref = _text(branch_or_ref, "branch_or_ref")
    last_known_commit = _text(last_known_commit, "last_known_commit")
    checkout_id = str(uuid.uuid4())
    now = utc_now()

    def operation(db):
        project = _project_row(db, project_id)
        if project["status"] != "active":
            raise ProjectArchivedError("cannot register a checkout to an archived project")
        for row in db.execute("SELECT canonical_path FROM project_checkouts").fetchall():
            if _paths_overlap(canonical_path, row["canonical_path"]):
                raise CheckoutPathConflictError("checkout path overlaps an already registered checkout")
        try:
            db.execute(
                """INSERT INTO project_checkouts
                   (checkout_id, project_id, canonical_path, branch_or_ref,
                    last_known_commit, availability_status, created_at, updated_at, version)
                   VALUES (?, ?, ?, ?, ?, 'available', ?, ?, 1)""",
                (checkout_id, project_id, canonical_path, branch_or_ref,
                 last_known_commit, now, now),
            )
        except sqlite3.IntegrityError as exc:
            if "canonical_path" in str(exc).lower() or "unique" in str(exc).lower():
                raise CheckoutPathConflictError(
                    "a checkout is already registered at this canonical path"
                ) from exc
            raise
        return _checkout_row(db, checkout_id)

    return _write(store, operation)


def register_project_and_checkout(
    store,
    name,
    *,
    path,
    description="",
    git_remote=None,
    default_ref=None,
    project_type=None,
    branch_or_ref=None,
    last_known_commit=None,
    path_notes=None,
):
    name = _text(name, "name", required=True)
    description = _text(description, "description")
    git_remote = _text(git_remote, "git_remote")
    default_ref = _text(default_ref, "default_ref")
    project_type = _text(project_type, "project_type")
    branch_or_ref = _text(branch_or_ref, "branch_or_ref")
    last_known_commit = _text(last_known_commit, "last_known_commit")
    canonical_path = resolve_project_directory(path, notes=path_notes)
    project_id = str(uuid.uuid4())
    checkout_id = str(uuid.uuid4())
    now = utc_now()

    def operation(db):
        for row in db.execute("SELECT canonical_path FROM project_checkouts").fetchall():
            if _paths_overlap(canonical_path, row["canonical_path"]):
                raise CheckoutPathConflictError("checkout path overlaps an already registered checkout")
        db.execute(
            """INSERT INTO software_projects
               (project_id, name, description, git_remote, default_ref,
                project_type, status, created_at, updated_at, version)
               VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, 1)""",
            (project_id, name, description, git_remote, default_ref,
             project_type, now, now),
        )
        try:
            db.execute(
                """INSERT INTO project_checkouts
                   (checkout_id, project_id, canonical_path, branch_or_ref,
                    last_known_commit, availability_status, created_at, updated_at, version)
                   VALUES (?, ?, ?, ?, ?, 'available', ?, ?, 1)""",
                (checkout_id, project_id, canonical_path, branch_or_ref,
                 last_known_commit, now, now),
            )
        except sqlite3.IntegrityError as exc:
            if "canonical_path" in str(exc).lower() or "unique" in str(exc).lower():
                raise CheckoutPathConflictError(
                    "a checkout is already registered at this canonical path"
                ) from exc
            raise
        return _project_row(db, project_id), _checkout_row(db, checkout_id)

    project, checkout = _write(store, operation)
    return project, checkout


def get_checkout(store, checkout_id):
    return _read(store, lambda db: _checkout_row(db, checkout_id))


def list_checkouts(store, project_id):
    def operation(db):
        _project_row(db, project_id)
        rows = db.execute(
            """SELECT * FROM project_checkouts
               WHERE project_id=? ORDER BY created_at, checkout_id""",
            (project_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    return _read(store, operation)


def update_checkout(store, checkout_id, updates, *, expected_version):
    expected_version = _expected_version(expected_version)
    if not isinstance(updates, dict):
        raise ProjectValidationError("updates must be an object")
    allowed = {"branch_or_ref", "last_known_commit"}
    unknown = set(updates) - allowed
    if unknown:
        raise ProjectValidationError(f"unsupported checkout fields: {sorted(unknown)}")
    if not updates:
        raise ProjectValidationError("no mutable fields supplied")
    normalized = {
        field: _text(value, field)
        for field, value in updates.items()
    }

    def operation(db):
        checkout = _checkout_row(db, checkout_id)
        if checkout["version"] != expected_version:
            raise ProjectConflictError("stale checkout version")
        assignments = [f"{field}=?" for field in normalized]
        values = list(normalized.values())
        now = utc_now()
        assignments.extend(["updated_at=?", "version=?"])
        values.extend([now, expected_version + 1, checkout_id, expected_version])
        cursor = db.execute(
            f"UPDATE project_checkouts SET {', '.join(assignments)} "
            "WHERE checkout_id=? AND version=?",
            values,
        )
        if cursor.rowcount != 1:
            raise ProjectConflictError("stale checkout version")
        return _checkout_row(db, checkout_id)

    return _write(store, operation)


def refresh_checkout_availability(store, checkout_id):
    def operation(db):
        checkout = _checkout_row(db, checkout_id)
        status = _availability(checkout["canonical_path"])
        if status == checkout["availability_status"]:
            return checkout
        now = utc_now()
        db.execute(
            """UPDATE project_checkouts
               SET availability_status=?, updated_at=?, version=version+1
               WHERE checkout_id=?""",
            (status, now, checkout_id),
        )
        return _checkout_row(db, checkout_id)

    return _write(store, operation)


def unregister_checkout(store, checkout_id, *, expected_version):
    expected_version = _expected_version(expected_version)

    def operation(db):
        checkout = _checkout_row(db, checkout_id)
        if checkout["version"] != expected_version:
            raise ProjectConflictError("stale checkout version")
        references = db.execute(
            "SELECT 1 FROM workspaces WHERE checkout_id=? LIMIT 1",
            (checkout_id,),
        ).fetchone()
        if references is not None:
            raise CheckoutInUseError("checkout is referenced by a workspace")
        cursor = db.execute(
            "DELETE FROM project_checkouts WHERE checkout_id=? AND version=?",
            (checkout_id, expected_version),
        )
        if cursor.rowcount != 1:
            raise ProjectConflictError("stale checkout version")
        return {"checkout_id": checkout_id, "unregistered": True}

    return _write(store, operation)
