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
    acquire_artifact_manifest,
    validate_manifest,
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


def initialize_acquisition_store(connection, lock):
    """Create durable workflow state and fail closed on interrupted acquisitions."""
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
        connection.execute(
            """UPDATE model_acquisition_jobs
               SET status='interrupted', updated_at=?, error=COALESCE(error, 'Process stopped during acquisition')
               WHERE status='acquiring'""",
            (_now(),),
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
                status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'previewed', ?, ?)""",
            (job_id, encoded, manifest["manifest_sha256"], destination_path,
             manifest["quantization"], now, now),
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


def approve_and_run_acquisition(
    connection, lock, job_id, *, approved, manifest_sha256, destination,
    open_url=None,
):
    """Run only after explicit approval of the stored digest and exact destination."""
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
        if row["status"] not in {"previewed", "failed", "interrupted"}:
            raise AcquisitionError("Acquisition is not in an approvable state")
        manifest = json.loads(row["manifest_json"])
        validate_manifest(manifest)
        if manifest["manifest_sha256"] != row["manifest_sha256"]:
            raise AcquisitionError("Stored manifest digest does not match its record")
        now = _now()
        cursor = connection.execute(
            """UPDATE model_acquisition_jobs
               SET status='acquiring', updated_at=?, error=NULL, result_json=NULL
               WHERE id=? AND status IN ('previewed','failed','interrupted')""",
            (now, str(job_id)),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise AcquisitionError("Acquisition state changed; refresh before retrying")
        connection.commit()

    try:
        result = acquire_artifact_manifest(
            manifest, approved_destination, approved=True,
            approved_manifest_sha256=manifest_sha256,
            approved_destination=approved_destination, open_url=open_url,
        )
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
               SET status='completed', updated_at=?, result_json=?, error=NULL
               WHERE id=? AND status='acquiring'""",
            (_now(), json.dumps(result, sort_keys=True), str(job_id)),
        )
        connection.commit()
    return get_acquisition_job(connection, lock, job_id)
