"""Durable approval workflow for model artifact acquisition.

The SQLite record is the source of truth for previews and acquisition outcomes.
This module never performs discovery or starts a download during preview creation.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from .artifact_acquisition import (
    AcquisitionError,
    AcquisitionCancelled,
    acquire_artifact_manifest,
    validate_manifest,
    _hash_file,
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _destination(value):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise AcquisitionError("A non-empty destination path is required")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    for candidate in reversed((path, *path.parents)):
        if candidate.is_symlink():
            raise AcquisitionError("Destination path must not traverse symbolic links")
    return str(path.resolve())


def _reconcile_promoted_installation(manifest, destination):
    """Return verified acquisition evidence if atomic promotion beat the DB commit."""
    validate_manifest(manifest)
    base = Path(_destination(destination))
    repository_dir = manifest["repository"].replace("/", "--")
    final_parent = base / repository_dir
    final_path = final_parent / manifest["revision"]
    if final_parent.is_symlink() or final_path.is_symlink():
        return None
    if not final_path.exists():
        return None
    if not final_path.is_dir() or base not in final_path.resolve().parents:
        return None

    verified = []
    expected_paths = set()
    for artifact in manifest["artifacts"]:
        relative = Path(artifact["path"])
        target = final_path.joinpath(*relative.parts)
        current = final_path
        for part in relative.parts[:-1]:
            current = current / part
            if current.is_symlink():
                return None
        if target.is_symlink() or not target.is_file():
            return None
        if target.stat().st_size != artifact["size_bytes"]:
            return None
        if _hash_file(target) != artifact["sha256"]:
            return None
        expected_paths.add(relative.as_posix())
        verified.append({
            "path": relative.as_posix(),
            "size_bytes": artifact["size_bytes"],
            "sha256": artifact["sha256"],
            "status": "verified",
        })

    # Atomic promotion moves the complete staging tree. Reject unexpected
    # files rather than silently adopting a directory with ambiguous contents.
    actual_paths = set()
    for candidate in final_path.rglob("*"):
        if candidate.is_symlink():
            return None
        if candidate.is_file():
            actual_paths.add(candidate.relative_to(final_path).as_posix())
    if actual_paths != expected_paths:
        return None

    return {
        "status": "acquired_and_verified",
        "repository": manifest["repository"],
        "revision": manifest["revision"],
        "quantization": manifest["quantization"],
        "manifest_sha256": manifest["manifest_sha256"],
        "destination": str(final_path),
        "artifact_count": len(verified),
        "total_size_bytes": manifest["total_size_bytes"],
        "artifacts": verified,
        "activation_performed": False,
        "runtime_profiles_modified": False,
        "existing_services_modified": False,
        "recovered_after_process_interruption": True,
    }


def initialize_acquisition_store(connection, lock):
    """Create durable workflow state and reconcile interrupted atomic promotions."""
    with lock:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS model_acquisition_jobs (
                id TEXT PRIMARY KEY,
                manifest_json TEXT NOT NULL,
                manifest_sha256 TEXT NOT NULL,
                destination TEXT NOT NULL,
                quantization TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                result_json TEXT,
                error TEXT
            )"""
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(model_acquisition_jobs)")}
        for name, definition in (
            ("progress_bytes", "INTEGER NOT NULL DEFAULT 0"),
            ("total_bytes", "INTEGER NOT NULL DEFAULT 0"),
            ("current_artifact", "TEXT"),
            ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if name not in columns:
                connection.execute(f"ALTER TABLE model_acquisition_jobs ADD COLUMN {name} {definition}")
        rows = connection.execute(
            """SELECT id, manifest_json, destination
               FROM model_acquisition_jobs WHERE status='acquiring'"""
        ).fetchall()
        for row in rows:
            result = None
            try:
                manifest = json.loads(row["manifest_json"])
                result = _reconcile_promoted_installation(manifest, row["destination"])
            except (AcquisitionError, OSError, ValueError, TypeError):
                # Recovery is intentionally conservative. Unverifiable output
                # remains interrupted and is never deleted or overwritten.
                result = None
            if result is not None:
                connection.execute(
                    """UPDATE model_acquisition_jobs
                       SET status='completed', updated_at=?, result_json=?, error=NULL
                       WHERE id=? AND status='acquiring'""",
                    (_now(), json.dumps(result, sort_keys=True), row["id"]),
                )
            else:
                connection.execute(
                    """UPDATE model_acquisition_jobs
                       SET status='interrupted', updated_at=?,
                           error=COALESCE(error, 'Process stopped before a verifiable atomic promotion'), cancel_requested=0
                       WHERE id=? AND status='acquiring'""",
                    (_now(), row["id"]),
                )
        connection.commit()


def create_acquisition_preview(connection, lock, manifest, destination):
    """Persist a validated, immutable preview without creating its destination."""
    validate_manifest(manifest)
    destination_path = _destination(destination)
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    job_id = str(uuid4())
    now = _now()
    with lock:
        connection.execute(
            """INSERT INTO model_acquisition_jobs
               (id, manifest_json, manifest_sha256, destination, quantization,
                status, created_at, updated_at, total_bytes)
               VALUES (?, ?, ?, ?, ?, 'previewed', ?, ?, ?)""",
            (job_id, encoded, manifest["manifest_sha256"], destination_path,
             manifest["quantization"], now, now, manifest["total_size_bytes"]),
        )
        connection.commit()
    return get_acquisition_job(connection, lock, job_id)


def get_acquisition_job(connection, lock, job_id):
    """Return a bounded durable job record, including its exact preview manifest."""
    with lock:
        row = connection.execute(
            "SELECT * FROM model_acquisition_jobs WHERE id=?", (str(job_id),)
        ).fetchone()
    if row is None:
        raise KeyError("Model acquisition job was not found")
    item = dict(row)
    item["manifest"] = json.loads(item.pop("manifest_json"))
    result_json = item.pop("result_json")
    item["result"] = json.loads(result_json) if result_json else None
    return item


def begin_acquisition(
    connection, lock, job_id, *, approved, manifest_sha256, destination,
):
    """Validate and durably claim an approved acquisition before background execution."""
    if approved is not True:
        raise AcquisitionError("Explicit user approval is required")
    approved_destination = _destination(destination)
    with lock:
        row = connection.execute(
            "SELECT * FROM model_acquisition_jobs WHERE id=?", (str(job_id),)
        ).fetchone()
        if row is None:
            raise KeyError("Model acquisition job was not found")
        if row["manifest_sha256"] != manifest_sha256:
            raise AcquisitionError("Approval does not match the stored manifest digest")
        if row["destination"] != approved_destination:
            raise AcquisitionError("Approval does not match the exact stored destination")
        if row["status"] not in {"previewed", "failed", "interrupted", "cancelled"}:
            raise AcquisitionError("Acquisition is not in an approvable state")
        manifest = json.loads(row["manifest_json"])
        validate_manifest(manifest)
        if manifest["manifest_sha256"] != row["manifest_sha256"]:
            raise AcquisitionError("Stored manifest digest does not match its record")
        cursor = connection.execute(
            """UPDATE model_acquisition_jobs
               SET status='acquiring', updated_at=?, error=NULL, result_json=NULL,
                   progress_bytes=0, total_bytes=?, current_artifact=NULL, cancel_requested=0
               WHERE id=? AND status IN ('previewed','failed','interrupted','cancelled')""",
            (_now(), manifest["total_size_bytes"], str(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise AcquisitionError("Acquisition state changed; refresh before retrying")
        connection.commit()
    return manifest, approved_destination


def run_acquisition(connection, lock, job_id, manifest, destination, *, open_url=None):
    """Execute a previously claimed acquisition, persisting byte progress and cancellation."""
    def report_progress(completed, total, artifact):
        with lock:
            row = connection.execute(
                "SELECT status,cancel_requested FROM model_acquisition_jobs WHERE id=?",
                (str(job_id),),
            ).fetchone()
            if row is None or row["status"] != "acquiring":
                raise AcquisitionCancelled("Acquisition is no longer active")
            if row["cancel_requested"]:
                raise AcquisitionCancelled("Acquisition cancelled by the user")
            connection.execute(
                """UPDATE model_acquisition_jobs
                   SET progress_bytes=?,total_bytes=?,current_artifact=?,updated_at=?
                   WHERE id=? AND status='acquiring'""",
                (min(int(completed), int(total)), int(total), str(artifact)[:1000],
                 _now(), str(job_id)),
            )
            connection.commit()

    try:
        result = acquire_artifact_manifest(
            manifest, destination, approved=True,
            approved_manifest_sha256=manifest["manifest_sha256"],
            approved_destination=destination, open_url=open_url,
            progress_callback=report_progress,
        )
    except AcquisitionCancelled as exc:
        with lock:
            connection.execute(
                """UPDATE model_acquisition_jobs SET status='cancelled',updated_at=?,error=?
                   WHERE id=? AND status='acquiring'""",
                (_now(), str(exc)[:1000], str(job_id)),
            )
            connection.commit()
        return get_acquisition_job(connection, lock, job_id)
    except Exception as exc:
        with lock:
            connection.execute(
                """UPDATE model_acquisition_jobs SET status='failed', updated_at=?, error=?
                   WHERE id=? AND status='acquiring'""",
                (_now(), f"{type(exc).__name__}: {str(exc)[:1000]}", str(job_id)),
            )
            connection.commit()
        raise

    with lock:
        connection.execute(
            """UPDATE model_acquisition_jobs
               SET status='completed', updated_at=?, result_json=?, error=NULL,
                   progress_bytes=total_bytes,current_artifact=NULL,cancel_requested=0
               WHERE id=? AND status='acquiring'""",
            (_now(), json.dumps(result, sort_keys=True), str(job_id)),
        )
        connection.commit()
    return get_acquisition_job(connection, lock, job_id)


def request_acquisition_cancel(connection, lock, job_id):
    """Request cooperative cancellation; the downloader retains verified partials for retry."""
    with lock:
        row = connection.execute(
            "SELECT status FROM model_acquisition_jobs WHERE id=?", (str(job_id),)
        ).fetchone()
        if row is None:
            raise KeyError("Model acquisition job was not found")
        if row["status"] != "acquiring":
            raise AcquisitionError("Only an active acquisition can be cancelled")
        connection.execute(
            "UPDATE model_acquisition_jobs SET cancel_requested=1,updated_at=? WHERE id=? AND status='acquiring'",
            (_now(), str(job_id)),
        )
        connection.commit()
    return get_acquisition_job(connection, lock, job_id)


def approve_and_run_acquisition(
    connection, lock, job_id, *, approved, manifest_sha256, destination,
    open_url=None,
):
    """Synchronous compatibility wrapper used by direct callers and unit tests."""
    manifest, approved_destination = begin_acquisition(
        connection, lock, job_id, approved=approved,
        manifest_sha256=manifest_sha256, destination=destination,
    )
    return run_acquisition(
        connection, lock, job_id, manifest, approved_destination, open_url=open_url,
    )
