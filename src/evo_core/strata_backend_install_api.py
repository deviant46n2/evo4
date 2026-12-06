"""Approval-gated Strata component acquisition API.

A preview is bound to an authenticated feed and exact package digests. Approval
re-fetches and re-authenticates the feed before scheduling the side-by-side
installer. The worker never executes binaries or activates a runtime.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
from concurrent.futures import Executor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .strata_backend_install import StrataInstallError, stage_strata_components
from .strata_backend_api import verify_strata_bundle_preview
from evo_experiments.strata_release_verification import StrataVerificationError

_STRATA_ROOT = Path.home() / ".local" / "share" / "evo" / "backends" / "strata"
_RESERVE_BYTES = 1024 ** 3
_CANCEL_EVENTS: dict[str, threading.Event] = {}
_CANCEL_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class StrataApprovalInput(BaseModel):
    approved: bool = False
    manifest_sha256: str = Field(min_length=64, max_length=64)


def initialize_strata_install_store(connection: sqlite3.Connection, lock: threading.RLock) -> None:
    with lock:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS strata_install_jobs (
                id TEXT PRIMARY KEY,
                manifest_json TEXT NOT NULL,
                manifest_sha256 TEXT NOT NULL,
                status TEXT NOT NULL,
                current_stage TEXT NOT NULL,
                progress_bytes INTEGER NOT NULL DEFAULT 0,
                total_bytes INTEGER NOT NULL DEFAULT 0,
                result_json TEXT,
                error TEXT,
                cancel_requested INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS strata_feed_state (
                singleton_id INTEGER PRIMARY KEY CHECK(singleton_id=1),
                highest_sequence INTEGER NOT NULL,
                payload_sha256 TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        # A process restart cannot safely infer whether an interrupted worker
        # completed atomic promotion. Preserve ambiguity; never replay installs.
        connection.execute("""
            UPDATE strata_install_jobs
               SET status='interrupted', current_stage='interrupted',
                   error='Evo restarted during installation; inspect the versioned destination before retrying',
                   updated_at=?
             WHERE status='installing'
        """, (_now(),))
        connection.commit()


def _preview_manifest(preview: dict[str, Any]) -> dict[str, Any]:
    if preview.get("status") != "signed_bundle_verified":
        raise StrataVerificationError("A freshly authenticated Strata bundle preview is required")
    engine, control, feed = preview.get("engine"), preview.get("control"), preview.get("feed")
    if not all(isinstance(item, dict) for item in (engine, control, feed)):
        raise StrataVerificationError("Authenticated Strata preview is incomplete")
    return {
        "schema_version": 1,
        "backend_id": "strata",
        "feed": {
            "release_tag": feed.get("release_tag"),
            "sequence": feed.get("sequence"),
            "key_id": feed.get("key_id"),
            "payload_sha256": feed.get("payload_sha256"),
            "source_url": feed.get("source_url"),
            "expires_at": feed.get("expires_at"),
        },
        "engine": engine,
        "control": control,
        "destination_root": str(_STRATA_ROOT),
        "authorization_required": True,
        "binary_execution_authorized": False,
        "runtime_activation_authorized": False,
    }


def _manifest_digest(manifest: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(manifest).encode("utf-8")).hexdigest()


def _public_job(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "status": row["status"],
        "current_stage": row["current_stage"],
        "manifest": json.loads(row["manifest_json"]),
        "manifest_sha256": row["manifest_sha256"],
        "progress_bytes": row["progress_bytes"], "total_bytes": row["total_bytes"],
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
        "error": row["error"], "cancel_requested": bool(row["cancel_requested"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def _set_job(connection, lock, job_id: str, **values) -> None:
    values["updated_at"] = _now()
    assignments = ",".join(f"{key}=?" for key in values)
    with lock:
        connection.execute(
            f"UPDATE strata_install_jobs SET {assignments} WHERE id=?",
            [*values.values(), job_id],
        )
        connection.commit()


def _run_strata_install(connection, lock, job_id: str, manifest: dict[str, Any],
                        executor_event: threading.Event, trusted_keys=None) -> None:
    def cancelled() -> bool:
        return executor_event.is_set()

    last_progress = [0]
    def progress(value: int) -> None:
        # The staging callback reports each archive independently. Keep the
        # aggregate UI counter monotonic while the second component downloads.
        last_progress[0] = max(last_progress[0], value)
        _set_job(connection, lock, job_id, current_stage="downloading", progress_bytes=last_progress[0])

    try:
        engine, control = manifest["engine"], manifest["control"]
        _set_job(connection, lock, job_id, current_stage="checking_disk")
        required = (engine["size_bytes"] + control["size_bytes"]
                    + engine["installed_bytes"] + control["installed_bytes"]
                    + _RESERVE_BYTES)
        usage = shutil.disk_usage(Path.home())
        if usage.free < required:
            raise StrataInstallError(
                f"Insufficient free disk space: need {required} bytes including safety reserve"
            )
        if cancelled():
            raise StrataInstallError("Strata installation was cancelled before download")
        _set_job(connection, lock, job_id, current_stage="downloading", progress_bytes=0)
        result = stage_strata_components(
            engine_package=engine, control_package=control,
            destination_root=manifest["destination_root"],
            trusted_keys=trusted_keys,
            feed_evidence={
                "sequence": manifest["feed"]["sequence"],
                "key_id": manifest["feed"]["key_id"],
                "payload_sha256": manifest["feed"]["payload_sha256"],
            },
            cancelled=cancelled, progress=progress,
        )
        _set_job(
            connection, lock, job_id, status="completed", current_stage="completed",
            progress_bytes=engine["size_bytes"] + control["size_bytes"],
            result_json=_canonical(result), error=None, cancel_requested=0,
        )
    except Exception as exc:
        status = "cancelled" if cancelled() else "failed"
        _set_job(
            connection, lock, job_id, status=status, current_stage=status,
            error=(str(exc) or type(exc).__name__)[:1000],
        )
    finally:
        with _CANCEL_LOCK:
            if _CANCEL_EVENTS.get(job_id) is executor_event:
                _CANCEL_EVENTS.pop(job_id, None)


def build_strata_install_router(connection: sqlite3.Connection, lock: threading.RLock,
                                executor: Executor, *, preview_factory=None,
                                trusted_keys=None) -> APIRouter:
    initialize_strata_install_store(connection, lock)
    router = APIRouter()
    get_preview = preview_factory or verify_strata_bundle_preview

    @router.post("/api/v1/hardware/backend-installations/strata/preview")
    def strata_install_preview():
        try:
            preview = get_preview()
            manifest = _preview_manifest(preview)
            digest = _manifest_digest(manifest)
            with lock:
                row = connection.execute(
                    "SELECT highest_sequence,payload_sha256 FROM strata_feed_state WHERE singleton_id=1"
                ).fetchone()
            highest = row["highest_sequence"] if row else 0
            sequence = manifest["feed"]["sequence"]
            payload_digest = manifest["feed"]["payload_sha256"]
            if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < highest:
                raise StrataVerificationError("Strata feed sequence is older than the highest previously approved feed")
            if row is not None and sequence == highest and payload_digest != row["payload_sha256"]:
                raise StrataVerificationError("Strata feed sequence was reused with different signed content")
            job_id = str(uuid4())
            now = _now()
            encoded = _canonical(manifest)
            with lock:
                connection.execute(
                    """INSERT INTO strata_install_jobs
                       (id,manifest_json,manifest_sha256,status,current_stage,total_bytes,created_at,updated_at)
                       VALUES(?,?,?,'previewed','previewed',?,?,?)""",
                    (job_id, encoded, digest,
                     manifest["engine"]["size_bytes"] + manifest["control"]["size_bytes"], now, now),
                )
                connection.commit()
            return {
                "id": job_id, "status": "previewed", "manifest": manifest,
                "manifest_sha256": digest, "installation_authorized": False,
                "binary_execution_authorized": False, "runtime_activation_authorized": False,
                "current_stage": "previewed", "progress_bytes": 0,
                "total_bytes": manifest["engine"]["size_bytes"] + manifest["control"]["size_bytes"],
                "cancel_requested": False, "error": None, "result": None,
            }
        except (StrataVerificationError, StrataInstallError, OSError, TimeoutError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)[:500]) from exc

    @router.post("/api/v1/hardware/backend-installations/strata/{job_id}/approve", status_code=202)
    def strata_install_approve(job_id: str, request: StrataApprovalInput):
        if request.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required")
        with lock:
            row = connection.execute(
                "SELECT * FROM strata_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Strata installation preview not found")
        if row["status"] != "previewed":
            raise HTTPException(status_code=409, detail="Strata preview is no longer awaiting approval")
        if row["manifest_sha256"] != request.manifest_sha256:
            raise HTTPException(status_code=409, detail="Approval does not match the exact preview manifest")
        manifest = json.loads(row["manifest_json"])
        try:
            fresh = _preview_manifest(get_preview())
        except (StrataVerificationError, OSError, TimeoutError, ValueError) as exc:
            raise HTTPException(status_code=409, detail="Unable to re-authenticate Strata feed before approval: " + str(exc)[:300]) from exc
        if _manifest_digest(fresh) != row["manifest_sha256"]:
            raise HTTPException(status_code=409, detail="Strata feed or package metadata changed; create a fresh preview")
        with lock:
            state = connection.execute(
                "SELECT highest_sequence FROM strata_feed_state WHERE singleton_id=1"
            ).fetchone()
            highest = state["highest_sequence"] if state else 0
            sequence = manifest["feed"]["sequence"]
            if sequence < highest:
                raise HTTPException(status_code=409, detail="Strata feed rollback detected")
            changed = connection.execute(
                """UPDATE strata_install_jobs SET status='installing',current_stage='queued',
                   updated_at=? WHERE id=? AND status='previewed' AND manifest_sha256=?""",
                (_now(), job_id, request.manifest_sha256),
            ).rowcount
            if changed != 1:
                raise HTTPException(status_code=409, detail="Strata preview was already claimed")
            connection.execute(
                """INSERT INTO strata_feed_state(singleton_id,highest_sequence,payload_sha256,updated_at)
                   VALUES(1,?,?,?) ON CONFLICT(singleton_id) DO UPDATE SET
                   highest_sequence=MAX(highest_sequence,excluded.highest_sequence),
                   payload_sha256=excluded.payload_sha256,updated_at=excluded.updated_at""",
                (sequence, manifest["feed"]["payload_sha256"], _now()),
            )
            connection.commit()
        event = threading.Event()
        with _CANCEL_LOCK:
            _CANCEL_EVENTS[job_id] = event
        try:
            executor.submit(_run_strata_install, connection, lock, job_id, manifest, event, trusted_keys)
        except Exception as exc:
            _set_job(connection, lock, job_id, status="failed", current_stage="failed",
                     error="Unable to queue Strata installation worker")
            with _CANCEL_LOCK:
                _CANCEL_EVENTS.pop(job_id, None)
            raise HTTPException(status_code=503, detail="Unable to queue Strata installation worker") from exc
        with lock:
            updated = connection.execute(
                "SELECT * FROM strata_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
        return _public_job(updated)

    @router.get("/api/v1/hardware/backend-installations/strata/jobs")
    def strata_install_list():
        with lock:
            rows = connection.execute(
                "SELECT * FROM strata_install_jobs ORDER BY created_at DESC LIMIT 50"
            ).fetchall()
        return {"items": [_public_job(row) for row in rows]}

    @router.get("/api/v1/hardware/backend-installations/strata/{job_id}")
    def strata_install_status(job_id: str):
        with lock:
            row = connection.execute(
                "SELECT * FROM strata_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Strata installation job not found")
        return _public_job(row)

    @router.post("/api/v1/hardware/backend-installations/strata/{job_id}/cancel")
    def strata_install_cancel(job_id: str):
        with lock:
            row = connection.execute(
                "SELECT * FROM strata_install_jobs WHERE id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Strata installation job not found")
            if row["status"] != "installing":
                raise HTTPException(status_code=409, detail="Strata installation is not active")
            connection.execute(
                "UPDATE strata_install_jobs SET cancel_requested=1,updated_at=? WHERE id=?",
                (_now(), job_id),
            )
            connection.commit()
        with _CANCEL_LOCK:
            event = _CANCEL_EVENTS.get(job_id)
            if event is not None:
                event.set()
        return {"id": job_id, "status": "installing", "cancel_requested": True}

    return router
