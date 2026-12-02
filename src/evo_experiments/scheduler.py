"""Persistent, reservation-based workload scheduler.

The scheduler admits and reserves work; it never launches, kills, or reconfigures
processes. A caller remains responsible for starting a reserved workload and
reporting its completion.
"""
from datetime import datetime, timedelta, timezone
import json
import math
import sqlite3
import time
import uuid

from .intelligence import assess_workload, kv_cache_estimate_mib
from .resource_measurements import attribute_gpu_processes_to_group, attribute_process_group_pss
from .runtime_lifecycle import _verify_guardian

LEASE_SECONDS = 300
TELEMETRY_MAX_AGE_SECONDS = 15.0
TELEMETRY_FUTURE_SKEW_SECONDS = 5.0
RAM_ATTRIBUTION_MAX_AGE_SECONDS = 1.0


def _telemetry_freshness(sample, now):
    """Require a recent, timezone-aware host snapshot before reserving work."""
    stamp = sample.get("sampled_at")
    if not isinstance(stamp, str) or not stamp.strip():
        return False, None, "Hardware telemetry has no valid sample timestamp."
    try:
        parsed = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError):
        return False, None, "Hardware telemetry sample timestamp is invalid."
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return False, None, "Hardware telemetry sample timestamp has no timezone."
    age = (now.astimezone(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds()
    if not math.isfinite(age):
        return False, None, "Hardware telemetry sample age is invalid."
    if age < -TELEMETRY_FUTURE_SKEW_SECONDS:
        return False, round(age, 3), "Hardware telemetry timestamp is unexpectedly in the future."
    if age > TELEMETRY_MAX_AGE_SECONDS:
        return False, round(age, 3), (
            f"Hardware telemetry is stale ({age:.1f}s old; maximum age is "
            f"{TELEMETRY_MAX_AGE_SECONDS:.0f}s). Refresh telemetry before dispatch."
        )
    return True, round(max(0.0, age), 3), "Hardware telemetry is fresh."


FINAL_STATES = {"completed", "failed", "cancelled"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS workload_jobs (
 id TEXT PRIMARY KEY,
 name TEXT NOT NULL,
 description TEXT NOT NULL DEFAULT '',
 kind TEXT NOT NULL DEFAULT 'background',
 status TEXT NOT NULL DEFAULT 'queued',
 priority INTEGER NOT NULL DEFAULT 10,
 gpu_heavy INTEGER,
 estimated_vram_mib REAL,
 estimated_ram_mib REAL,
 estimated_cpu_cores REAL,
 runtime_profile_id TEXT,
 decision_json TEXT NOT NULL DEFAULT '{}',
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 reserved_at TEXT,
 lease_expires_at TEXT,
 started_at TEXT,
 finished_at TEXT,
 outcome_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_workload_jobs_queue
 ON workload_jobs(status, priority DESC, created_at ASC);
CREATE TABLE IF NOT EXISTS scheduler_decision_history (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 job_id TEXT NOT NULL,
 decided_at TEXT NOT NULL,
 decision TEXT NOT NULL,
 reasons_json TEXT NOT NULL DEFAULT '[]',
 resource_estimates_json TEXT NOT NULL DEFAULT '{}',
 capacity_snapshot_json TEXT NOT NULL DEFAULT '{}',
 profile_evidence_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_scheduler_decision_history_job
 ON scheduler_decision_history(job_id, id DESC);
CREATE TABLE IF NOT EXISTS managed_runtime_reservations (
 runtime_id TEXT PRIMARY KEY, estimated_vram_mib REAL NOT NULL,
 estimated_ram_mib REAL NOT NULL, estimated_cpu_cores REAL,
 source_profile_id TEXT, decision_json TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL, released_at TEXT,
 reconciliation_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_runtime_reservations_status
 ON managed_runtime_reservations(status, created_at);
"""

def _now():
    return datetime.now(timezone.utc)

def _stamp(value=None):
    return (value or _now()).isoformat(timespec="seconds")

def _valid_mib(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and 0 <= value <= 1000000 and math.isfinite(value))

def _finite_snapshot(source, keys):
    snapshot = {}
    for key in keys:
        value = source.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if math.isfinite(value):
            snapshot[key] = value
    stamp = source.get("sampled_at")
    if isinstance(stamp, str):
        snapshot["sampled_at"] = stamp[:80]
    return snapshot


def _record_decision(connection, job_id, decided_at, decision, estimates,
                     capacity_snapshot, profile_evidence=None):
    connection.execute(
        """INSERT INTO scheduler_decision_history
           (job_id,decided_at,decision,reasons_json,resource_estimates_json,
            capacity_snapshot_json,profile_evidence_json)
           VALUES (?,?,?,?,?,?,?)""",
        (job_id, decided_at, str(decision.get("decision", "unknown")),
         json.dumps(decision.get("reasons", []), ensure_ascii=False, allow_nan=False),
         json.dumps(estimates, ensure_ascii=False, allow_nan=False),
         json.dumps(capacity_snapshot, ensure_ascii=False, allow_nan=False),
         json.dumps(profile_evidence or {}, ensure_ascii=False, allow_nan=False)),
    )


def list_decision_history(connection, limit=100, job_id=None):
    bounded = min(max(int(limit), 1), 500)
    if job_id is None:
        rows = connection.execute(
            """SELECT * FROM scheduler_decision_history
               ORDER BY id DESC LIMIT ?""", (bounded,)).fetchall()
    else:
        rows = connection.execute(
            """SELECT * FROM scheduler_decision_history WHERE job_id=?
               ORDER BY id DESC LIMIT ?""", (job_id, bounded)).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        for column, key, default in (
            ("reasons_json", "reasons", []),
            ("resource_estimates_json", "resource_estimates", {}),
            ("capacity_snapshot_json", "capacity_snapshot", {}),
            ("profile_evidence_json", "profile_evidence", {}),
        ):
            try:
                item[key] = json.loads(item.pop(column) or json.dumps(default))
            except (ValueError, TypeError):
                item[key] = default
        result.append(item)
    return result

def initialize_scheduler(connection):
    connection.executescript(SCHEMA)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(workload_jobs)")}
    if "runtime_profile_id" not in columns:
        connection.execute("ALTER TABLE workload_jobs ADD COLUMN runtime_profile_id TEXT")
    if "estimated_cpu_cores" not in columns:
        connection.execute("ALTER TABLE workload_jobs ADD COLUMN estimated_cpu_cores REAL")
    reservation_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(managed_runtime_reservations)")
    }
    if "reconciliation_json" not in reservation_columns:
        connection.execute(
            "ALTER TABLE managed_runtime_reservations ADD COLUMN reconciliation_json TEXT NOT NULL DEFAULT '{}'"
        )
    connection.commit()

def create_job(connection, payload, now=None):
    name = str(payload.get("name", "")).strip()
    if not name or len(name) > 120:
        raise ValueError("Job name must contain 1-120 characters")
    description = str(payload.get("description", ""))[:2000]
    kind = str(payload.get("kind", "background")).strip().lower()
    if kind not in {"background", "benchmark", "research", "agent", "maintenance", "cpu"}:
        raise ValueError("Unsupported workload kind")
    priority = payload.get("priority", 10)
    if not isinstance(priority, int) or isinstance(priority, bool) or not 1 <= priority <= 100:
        raise ValueError("priority must be an integer from 1 to 100")
    gpu_heavy = payload.get("gpu_heavy")
    if kind == "cpu" and gpu_heavy is None:
        gpu_heavy = False
    if gpu_heavy is not None and not isinstance(gpu_heavy, bool):
        raise ValueError("gpu_heavy must be true, false, or null")
    values = {}
    for key in ("estimated_vram_mib", "estimated_ram_mib"):
        value = payload.get(key)
        if value is not None and not _valid_mib(value):
            raise ValueError(key + " must be between 0 and 1000000 MiB")
        values[key] = float(value) if value is not None else None
    cpu_demand = payload.get("estimated_cpu_cores")
    if cpu_demand is not None and (isinstance(cpu_demand, bool) or not isinstance(cpu_demand, (int, float)) or not math.isfinite(cpu_demand) or not 0 <= cpu_demand <= 256):
        raise ValueError("estimated_cpu_cores must be between 0 and 256")
    values["estimated_cpu_cores"] = float(cpu_demand) if cpu_demand is not None else None
    runtime_profile_id = payload.get("runtime_profile_id")
    if runtime_profile_id is not None:
        if not isinstance(runtime_profile_id, str) or not runtime_profile_id.strip() or len(runtime_profile_id) > 128:
            raise ValueError("runtime_profile_id must be a non-empty profile id")
        runtime_profile_id = runtime_profile_id.strip()
        try:
            exists = connection.execute(
                "SELECT 1 FROM runtime_profiles WHERE id=?", (runtime_profile_id,)).fetchone()
        except sqlite3.OperationalError as exc:
            raise ValueError("Runtime profiles are unavailable") from exc
        if exists is None:
            raise ValueError("Runtime profile not found")
    now_text = _stamp(now)
    job_id = uuid.uuid4().hex
    connection.execute(
        """INSERT INTO workload_jobs
        (id,name,description,kind,status,priority,gpu_heavy,estimated_vram_mib,
         estimated_ram_mib,estimated_cpu_cores,runtime_profile_id,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (job_id, name, description, kind, "queued", priority,
         None if gpu_heavy is None else int(gpu_heavy),
         values["estimated_vram_mib"], values["estimated_ram_mib"], values["estimated_cpu_cores"], runtime_profile_id,
         now_text, now_text))
    connection.commit()
    return get_job(connection, job_id)

def _decode(row):
    item = dict(row)
    item["gpu_heavy"] = None if item["gpu_heavy"] is None else bool(item["gpu_heavy"])
    try:
        item["last_decision"] = json.loads(item.pop("decision_json") or "{}")
    except (ValueError, TypeError):
        item["last_decision"] = {}
    return item

def get_job(connection, job_id):
    row = connection.execute("SELECT * FROM workload_jobs WHERE id=?", (job_id,)).fetchone()
    return _decode(row) if row else None

def list_jobs(connection, limit=100, now=None):
    bounded = min(max(int(limit), 1), 200)
    # Lazy lease reaping keeps GET refreshes truthful without a background thread.
    if _expire_reservations(connection, _stamp(now)):
        connection.commit()
    rows = connection.execute(
        """SELECT * FROM workload_jobs
        ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'reserved' THEN 1
          WHEN 'queued' THEN 2 ELSE 3 END, priority DESC, created_at ASC LIMIT ?""",
        (bounded,)).fetchall()
    counts = {row["status"]: row["n"] for row in connection.execute(
        "SELECT status,COUNT(*) AS n FROM workload_jobs GROUP BY status")}
    return {"jobs": [_decode(row) for row in rows], "counts": counts,
            "lease_seconds": LEASE_SECONDS,
            "process_control": False}

def _expire_reservations(connection, now_text):
    rows = connection.execute(
        "SELECT id FROM workload_jobs WHERE status='reserved' AND lease_expires_at<=?",
        (now_text,)).fetchall()
    for row in rows:
        expired_decision = {
            "decision":"expired",
            "reasons":["Reservation lease expired; job returned to queue."],
        }
        _record_decision(connection, row["id"], now_text, expired_decision, {}, {}, {})
        connection.execute(
            """UPDATE workload_jobs SET status='queued',reserved_at=NULL,lease_expires_at=NULL,
            updated_at=?,decision_json=? WHERE id=? AND status='reserved'""",
            (now_text, json.dumps(expired_decision), row["id"]))
    return len(rows)

def _runtime_vram_accounting(connection, sample):
    """Return the unconsumed part of active runtime VRAM reservations.

    Host GPU telemetry already includes resident managed processes. Only subtract
    a runtime's measured use when NVIDIA process telemetry is available and each
    PID is verified in that runtime's persisted process group. Unknown attribution
    remains fully reserved, preserving conservative admission.
    """
    totals = {"estimated_vram_mib": 0.0, "observed_vram_mib": 0.0,
              "unconsumed_vram_mib": 0.0, "attributed_runtime_count": 0,
              "unattributed_runtime_count": 0}
    if connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_runtime_reservations'"
    ).fetchone() is None:
        return totals
    has_runtime_table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_runtimes'"
    ).fetchone() is not None
    if has_runtime_table:
        rows = connection.execute(
            """SELECT r.estimated_vram_mib, m.*
               FROM managed_runtime_reservations r
               LEFT JOIN managed_runtimes m ON m.id=r.runtime_id
               WHERE r.status='active'"""
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT estimated_vram_mib, NULL AS process_group_id "
            "FROM managed_runtime_reservations WHERE status='active'"
        ).fetchall()
    probe_available = sample.get("gpu_processes_available") is True
    processes = sample.get("gpu_processes", [])
    for row in rows:
        estimate = row["estimated_vram_mib"]
        if not _valid_mib(estimate):
            # A corrupt reservation must not create optimistic headroom.
            totals["unattributed_runtime_count"] += 1
            totals["unconsumed_vram_mib"] += 1_000_000
            continue
        estimate = float(estimate)
        totals["estimated_vram_mib"] += estimate
        observed = None
        record = dict(row)
        group_id = record.get("process_group_id")
        # Do not discount a reservation based on a process group whose guardian
        # identity is no longer verifiable. PID/PGID reuse must fail closed.
        guardian_valid = bool(record.get("guardian_pid")) and _verify_guardian(record)
        if (probe_available and guardian_valid
                and isinstance(group_id, int) and not isinstance(group_id, bool) and group_id > 0):
            attribution = attribute_gpu_processes_to_group(
                processes, group_id, probe_available=True,
            )
            if attribution.get("status") in {"attributed", "no_gpu_processes_observed"}:
                value = attribution.get("memory_used_mib")
                if _valid_mib(value):
                    observed = float(value)
        if observed is None:
            totals["unattributed_runtime_count"] += 1
            totals["unconsumed_vram_mib"] += estimate
        else:
            totals["attributed_runtime_count"] += 1
            totals["observed_vram_mib"] += observed
            totals["unconsumed_vram_mib"] += max(0.0, estimate - observed)
    for key in ("estimated_vram_mib", "observed_vram_mib", "unconsumed_vram_mib"):
        totals[key] = round(totals[key], 1)
    return totals


def _runtime_ram_accounting(connection, sample, now=None):
    """Return unconsumed active runtime RAM reservations using verified PSS.

    Host available-RAM telemetry already reflects resident process memory. A
    reservation is discounted only when the guardian identity is verified and
    every relevant procfs read succeeds. PSS apportions shared pages; unknown or
    partial measurements keep the full reservation charged.
    """
    totals = {"estimated_ram_mib": 0.0, "observed_ram_mib": 0.0,
              "unconsumed_ram_mib": 0.0, "attributed_runtime_count": 0,
              "unattributed_runtime_count": 0}
    if connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_runtime_reservations'"
    ).fetchone() is None:
        return totals
    has_runtime_table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_runtimes'"
    ).fetchone() is not None
    if has_runtime_table:
        rows = connection.execute(
            """SELECT r.estimated_ram_mib,m.*
               FROM managed_runtime_reservations r
               LEFT JOIN managed_runtimes m ON m.id=r.runtime_id
               WHERE r.status='active'"""
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT estimated_ram_mib,NULL AS process_group_id "
            "FROM managed_runtime_reservations WHERE status='active'"
        ).fetchall()
    now_dt = now or _now()
    telemetry_fresh, telemetry_age, _reason = _telemetry_freshness(
        sample, now_dt if now_dt.tzinfo is not None else now_dt.replace(tzinfo=timezone.utc)
    )
    telemetry_aligned = (
        telemetry_fresh and telemetry_age is not None
        and 0 <= telemetry_age <= RAM_ATTRIBUTION_MAX_AGE_SECONDS
    )
    for row in rows:
        estimate = row["estimated_ram_mib"]
        if not _valid_mib(estimate):
            totals["unattributed_runtime_count"] += 1
            totals["unconsumed_ram_mib"] += 1_000_000
            continue
        estimate = float(estimate)
        totals["estimated_ram_mib"] += estimate
        observed = None
        record = dict(row)
        group_id = record.get("process_group_id")
        guardian_valid = bool(record.get("guardian_pid")) and _verify_guardian(record)
        if (telemetry_aligned and guardian_valid and isinstance(group_id, int)
                and not isinstance(group_id, bool) and group_id > 0):
            scan_started = time.monotonic()
            attribution = attribute_process_group_pss(group_id)
            scan_duration = max(0.0, time.monotonic() - scan_started)
            # PSS is only subtracted from a host RAM snapshot that is tightly
            # time-aligned with the process scan. A stale sample keeps full reserve.
            if (telemetry_age + scan_duration <= RAM_ATTRIBUTION_MAX_AGE_SECONDS
                    and attribution.get("status") in {"attributed", "no_processes_observed"}):
                value = attribution.get("memory_used_mib")
                if _valid_mib(value):
                    observed = float(value)
        if observed is None:
            totals["unattributed_runtime_count"] += 1
            totals["unconsumed_ram_mib"] += estimate
        else:
            totals["attributed_runtime_count"] += 1
            totals["observed_ram_mib"] += observed
            totals["unconsumed_ram_mib"] += max(0.0, estimate - observed)
    for key in ("estimated_ram_mib", "observed_ram_mib", "unconsumed_ram_mib"):
        totals[key] = round(totals[key], 1)
    return totals


def reserve_runtime_resources(connection, runtime_id, estimates, sample, *, source_profile_id=None, now=None):
    """Durably reserve capacity for a persistent runtime; there is no lease."""
    if not isinstance(runtime_id, str) or not runtime_id.strip() or len(runtime_id) > 128:
        raise ValueError("runtime_id must be a non-empty id of at most 128 characters")
    if not isinstance(estimates, dict):
        raise ValueError("runtime resource estimates must be an object")
    vram, ram, cpu = (estimates.get("estimated_vram_mib"), estimates.get("estimated_ram_mib"),
                      estimates.get("estimated_cpu_cores"))
    if not _valid_mib(vram) or not _valid_mib(ram):
        raise ValueError("persistent runtimes require finite VRAM and RAM estimates")
    if cpu is not None and (not _valid_mib(cpu) or cpu > 256):
        raise ValueError("estimated_cpu_cores must be between 0 and 256")
    now_dt = now or _now()
    fresh, age, reason = _telemetry_freshness(sample, now_dt if now_dt.tzinfo else now_dt.replace(tzinfo=timezone.utc))
    connection.execute("BEGIN IMMEDIATE")
    try:
        if connection.execute("SELECT 1 FROM managed_runtime_reservations WHERE runtime_id=?", (runtime_id,)).fetchone():
            raise ValueError("runtime already has a durable resource reservation")
        totals = connection.execute(
            "SELECT COALESCE(SUM(estimated_vram_mib),0) vram, COALESCE(SUM(estimated_ram_mib),0) ram, COALESCE(SUM(estimated_cpu_cores),0) cpu FROM managed_runtime_reservations WHERE status='active'").fetchone()
        jobs = connection.execute(
            "SELECT COALESCE(SUM(estimated_vram_mib),0) vram, COALESCE(SUM(estimated_ram_mib),0) ram, COALESCE(SUM(estimated_cpu_cores),0) cpu FROM workload_jobs WHERE status IN ('reserved','running')").fetchone()
        runtime_vram = _runtime_vram_accounting(connection, sample)
        runtime_ram = _runtime_ram_accounting(connection, sample, now_dt)
        effective = dict(sample)
        if isinstance(sample.get("gpu_memory_total_mib"), (int,float)) and isinstance(sample.get("gpu_memory_used_mib"), (int,float)):
            effective["gpu_memory_used_mib"] = min(
                sample["gpu_memory_total_mib"],
                sample["gpu_memory_used_mib"] + runtime_vram["unconsumed_vram_mib"] + jobs["vram"],
            )
        if isinstance(sample.get("ram_available_bytes"), (int,float)):
            effective["ram_available_bytes"] = max(
                0, sample["ram_available_bytes"]
                - (runtime_ram["unconsumed_ram_mib"] + jobs["ram"]) * 1048576
            )
        effective["scheduler_reserved_cpu_cores"] = totals["cpu"] + jobs["cpu"]
        decision = assess_workload(effective, {"kind":"background", "gpu_heavy":True,
            "estimated_vram_mib":float(vram), "estimated_ram_mib":float(ram),
            "estimated_cpu_cores":float(cpu) if cpu is not None else None})
        decision["telemetry_fresh"], decision["telemetry_age_seconds"] = fresh, age
        decision["managed_runtime_accounting"] = {
            "vram": runtime_vram,
            "ram": runtime_ram,
        }
        if not fresh:
            decision["decision"], decision["reasons"] = "unknown", [reason]
        if decision["decision"] != "allow":
            connection.rollback()
            return {"reserved":False, "decision":decision}
        stamp = _stamp(now_dt)
        connection.execute(
            """INSERT INTO managed_runtime_reservations
               (runtime_id,estimated_vram_mib,estimated_ram_mib,estimated_cpu_cores,
                source_profile_id,decision_json,status,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (runtime_id,float(vram),float(ram),float(cpu) if cpu is not None else None,
             source_profile_id,json.dumps(decision,ensure_ascii=False,allow_nan=False),"active",stamp))
        connection.commit()
        return {"reserved":True,"runtime_id":runtime_id,"decision":decision}
    except Exception:
        if connection.in_transaction: connection.rollback()
        raise


def release_runtime_resources(connection, runtime_id, *, verified_stopped=False, now=None):
    """Release capacity only after verified process-group termination."""
    if verified_stopped is not True:
        raise PermissionError("verified process-group termination is required to release resources")
    connection.execute("BEGIN IMMEDIATE")
    try:
        cur = connection.execute(
            "UPDATE managed_runtime_reservations SET status='released',released_at=? WHERE runtime_id=? AND status='active'",
            (_stamp(now),runtime_id))
        connection.commit()
        return cur.rowcount == 1
    except Exception:
        if connection.in_transaction: connection.rollback()
        raise


def list_runtime_reservations(connection, include_released=False):
    query = "SELECT * FROM managed_runtime_reservations"
    if not include_released: query += " WHERE status='active'"
    return [dict(row) for row in connection.execute(query + " ORDER BY created_at DESC").fetchall()]


def reconcile_runtime_reservations(connection, now=None):
    """Release only reservations whose durable records prove no workload remains.

    Runtime creation commits its managed_runtimes row before spawning a guardian
    or child. Therefore an active reservation with no runtime row is proof that
    the crash occurred before any process could have been launched. Likewise,
    stopped/failed rows with stopped_at are written only after verified group
    emptiness. All other active reservations remain held.
    """
    tables = {
        row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('managed_runtime_reservations','managed_runtimes')"
        )
    }
    if tables != {"managed_runtime_reservations", "managed_runtimes"}:
        return {"status": "unavailable", "released_orphans": 0,
                "released_terminal": 0, "retained": 0}
    columns = {
        row[1] for row in connection.execute(
            "PRAGMA table_info(managed_runtime_reservations)"
        )
    }
    if "reconciliation_json" not in columns:
        connection.execute(
            "ALTER TABLE managed_runtime_reservations ADD COLUMN reconciliation_json TEXT NOT NULL DEFAULT '{}'"
        )
        connection.commit()
    stamp = _stamp(now)
    released_orphans = 0
    released_terminal = 0
    retained = 0
    connection.execute("BEGIN IMMEDIATE")
    try:
        rows = connection.execute(
            """SELECT r.runtime_id,m.id AS managed_runtime_id,m.status,m.stopped_at
               FROM managed_runtime_reservations r
               LEFT JOIN managed_runtimes m ON m.id=r.runtime_id
               WHERE r.status='active'
               ORDER BY r.created_at,r.runtime_id"""
        ).fetchall()
        for row in rows:
            if row["managed_runtime_id"] is None:
                basis = "runtime_record_absent_before_spawn"
                released_orphans += 1
            elif row["status"] in {"stopped", "failed"} and row["stopped_at"]:
                basis = "terminal_runtime_record_after_verified_group_cleanup"
                released_terminal += 1
            else:
                retained += 1
                continue
            evidence = json.dumps({
                "action": "released",
                "basis": basis,
                "reconciled_at": stamp,
            }, sort_keys=True, separators=(",", ":"), allow_nan=False)
            connection.execute(
                """UPDATE managed_runtime_reservations
                   SET status='released',released_at=?,reconciliation_json=?
                   WHERE runtime_id=? AND status='active'""",
                (stamp, evidence, row["runtime_id"]),
            )
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    return {
        "status": "complete",
        "released_orphans": released_orphans,
        "released_terminal": released_terminal,
        "retained": retained,
    }


def dispatch_jobs(connection, sample, limit=5, now=None):
    """Reserve the highest-priority queued jobs that fit current headroom."""
    bounded = min(max(int(limit), 1), 20)
    now_dt = now or _now()
    now_text = _stamp(now_dt)
    expires = _stamp(now_dt + timedelta(seconds=LEASE_SECONDS))
    connection.execute("BEGIN IMMEDIATE")
    try:
        expired = _expire_reservations(connection, now_text)
        reserved = connection.execute(
            """SELECT COALESCE(SUM(estimated_vram_mib),0) AS vram,
                      COALESCE(SUM(estimated_ram_mib),0) AS ram,
                      COALESCE(SUM(estimated_cpu_cores),0) AS cpu
               FROM workload_jobs WHERE status IN ('reserved','running')""").fetchone()
        runtime_reserved = connection.execute(
            """SELECT COALESCE(SUM(estimated_vram_mib),0) AS vram,
                      COALESCE(SUM(estimated_ram_mib),0) AS ram,
                      COALESCE(SUM(estimated_cpu_cores),0) AS cpu
               FROM managed_runtime_reservations WHERE status='active'""").fetchone()
        total = sample.get("gpu_memory_total_mib")
        used = sample.get("gpu_memory_used_mib")
        effective = dict(sample)
        # Preserve the raw host observation separately from projected admission
        # usage, which includes unconsumed scheduler reservations.
        if isinstance(used, (int, float)) and not isinstance(used, bool) and math.isfinite(used):
            effective["host_gpu_memory_used_mib"] = used
        runtime_vram = _runtime_vram_accounting(connection, sample)
        runtime_ram = _runtime_ram_accounting(connection, sample, now_dt)
        # Running managed processes are already present in host-wide GPU usage.
        # Add only the unconsumed portion of their reservation; if PID-level
        # attribution is unavailable, the full reservation remains counted.
        total_reserved_vram = reserved["vram"] + runtime_vram["unconsumed_vram_mib"]
        total_reserved_ram = reserved["ram"] + runtime_ram["unconsumed_ram_mib"]
        total_reserved_cpu = reserved["cpu"] + runtime_reserved["cpu"]
        if isinstance(total, (int,float)) and isinstance(used, (int,float)):
            effective["gpu_memory_used_mib"] = min(total, used + total_reserved_vram)
        if isinstance(sample.get("ram_available_bytes"), (int,float)):
            effective["ram_available_bytes"] = max(
                0, sample["ram_available_bytes"] - total_reserved_ram * 1048576)
        effective["scheduler_reserved_vram_mib"] = total_reserved_vram
        effective["scheduler_runtime_estimated_vram_mib"] = runtime_vram["estimated_vram_mib"]
        effective["scheduler_runtime_observed_vram_mib"] = runtime_vram["observed_vram_mib"]
        effective["scheduler_runtime_unconsumed_vram_mib"] = runtime_vram["unconsumed_vram_mib"]
        effective["scheduler_runtime_attributed_count"] = runtime_vram["attributed_runtime_count"]
        effective["scheduler_runtime_unattributed_count"] = runtime_vram["unattributed_runtime_count"]
        effective["scheduler_reserved_ram_mib"] = total_reserved_ram
        effective["scheduler_runtime_estimated_ram_mib"] = runtime_ram["estimated_ram_mib"]
        effective["scheduler_runtime_observed_ram_mib"] = runtime_ram["observed_ram_mib"]
        effective["scheduler_runtime_unconsumed_ram_mib"] = runtime_ram["unconsumed_ram_mib"]
        effective["scheduler_runtime_ram_attributed_count"] = runtime_ram["attributed_runtime_count"]
        effective["scheduler_runtime_ram_unattributed_count"] = runtime_ram["unattributed_runtime_count"]
        effective["scheduler_reserved_cpu_cores"] = total_reserved_cpu
        queued = connection.execute(
            """SELECT * FROM workload_jobs WHERE status='queued'
               ORDER BY priority DESC,created_at ASC LIMIT ?""", (bounded,)).fetchall()
        decisions = []
        for row in queued:
            gpu_heavy = None if row["gpu_heavy"] is None else bool(row["gpu_heavy"])
            estimated_vram = row["estimated_vram_mib"]
            estimated_ram = row["estimated_ram_mib"]
            estimated_cpu = row["estimated_cpu_cores"]
            if not _valid_mib(estimated_cpu) or estimated_cpu > 256:
                estimated_cpu = None
            if not _valid_mib(estimated_vram):
                estimated_vram = None
            if not _valid_mib(estimated_ram):
                estimated_ram = None
            profile_evidence = None
            if row["runtime_profile_id"]:
                profile_row = connection.execute(
                    "SELECT * FROM runtime_profiles WHERE id=?", (row["runtime_profile_id"],)).fetchone()
                if profile_row is not None:
                    profile = dict(profile_row)
                    profile_evidence = {"runtime_profile_id": profile["id"],
                                        "profile_name": profile["name"],
                                        "profile_updated_at": profile["updated_at"]}
                    profile_ram = profile.get("estimated_ram_mib")
                    if estimated_ram is None and _valid_mib(profile_ram):
                        estimated_ram = float(profile_ram)
                    profile_cpu = profile.get("estimated_cpu_cores")
                    if estimated_cpu is None and _valid_mib(profile_cpu) and profile_cpu <= 256:
                        estimated_cpu = float(profile_cpu)
                    profile_evidence["estimated_cpu_cores"] = (
                        float(profile_cpu) if _valid_mib(profile_cpu) and profile_cpu <= 256 else None)
                    if estimated_vram is None and gpu_heavy is not False:
                        resident = profile.get("resident_vram_mib")
                        if not _valid_mib(resident):
                            resident = None
                        dims = (profile.get("context_size"), profile.get("layers"),
                                profile.get("kv_heads"), profile.get("head_dim"),
                                profile.get("key_bytes", 2), profile.get("value_bytes", 2))
                        kv_estimate = None
                        if all(isinstance(value, int) and not isinstance(value, bool) and value > 0
                               for value in dims):
                            try:
                                kv_estimate = kv_cache_estimate_mib(*dims)
                            except ValueError:
                                kv_estimate = None
                        if resident is not None and kv_estimate is not None:
                            estimated_vram = float(resident) + kv_estimate
                        profile_evidence["resident_vram_mib"] = resident
                        profile_evidence["kv_cache_mib_estimate"] = kv_estimate
            workload = {"kind":row["kind"], "gpu_heavy":gpu_heavy,
                        "estimated_vram_mib":estimated_vram,
                        "estimated_ram_mib":estimated_ram,"estimated_cpu_cores":estimated_cpu}
            telemetry_fresh, telemetry_age, freshness_reason = _telemetry_freshness(
                sample, now_dt if now_dt.tzinfo is not None else now_dt.replace(tzinfo=timezone.utc))
            if telemetry_fresh:
                decision = assess_workload(effective, workload)
            else:
                decision = {
                    "decision": "unknown", "priority": 10,
                    "preemption": False, "process_actions": False,
                    "reasons": [freshness_reason],
                    "observed_vram_free_mib": None,
                    "observed_ram_free_mib": None,
                    "observed_cpu_available_cores": None,
                    "protected_cpu_reserve_cores": 1.0,
                    "estimated_cpu_cores": estimated_cpu,
                }
            decision["telemetry_fresh"] = telemetry_fresh
            decision["telemetry_age_seconds"] = telemetry_age
            if profile_evidence is not None:
                decision["runtime_profile"] = profile_evidence
            capacity_snapshot = _finite_snapshot(effective, (
                "gpu_memory_total_mib","gpu_memory_used_mib","host_gpu_memory_used_mib",
                "ram_available_bytes","ram_used_percent",
                "gpu_temperature_c","gpu_utilization_percent",
                "cpu_utilization_percent","cpu_logical_cores","scheduler_reserved_vram_mib",
                "scheduler_runtime_estimated_vram_mib","scheduler_runtime_observed_vram_mib",
                "scheduler_runtime_unconsumed_vram_mib","scheduler_runtime_attributed_count",
                "scheduler_runtime_unattributed_count","scheduler_reserved_ram_mib",
                "scheduler_runtime_estimated_ram_mib","scheduler_runtime_observed_ram_mib",
                "scheduler_runtime_unconsumed_ram_mib","scheduler_runtime_ram_attributed_count",
                "scheduler_runtime_ram_unattributed_count","scheduler_reserved_cpu_cores"))
            capacity_snapshot["telemetry_fresh"] = telemetry_fresh
            if telemetry_age is not None:
                capacity_snapshot["telemetry_age_seconds"] = telemetry_age
            _record_decision(
                connection, row["id"], now_text, decision,
                {"gpu_heavy":gpu_heavy,"estimated_vram_mib":estimated_vram,
                 "estimated_ram_mib":estimated_ram,"estimated_cpu_cores":estimated_cpu,
                 "source":"job_override_or_runtime_profile"},
                capacity_snapshot, profile_evidence,
            )
            # Persist the resolved resource snapshot so later dispatches account
            # for the exact reservation even if the source profile is edited.
            connection.execute(
                "UPDATE workload_jobs SET estimated_vram_mib=?,estimated_ram_mib=?,estimated_cpu_cores=? WHERE id=?",
                (estimated_vram, estimated_ram, estimated_cpu, row["id"]))
            if decision["decision"] == "allow":
                connection.execute(
                    """UPDATE workload_jobs SET status='reserved',reserved_at=?,lease_expires_at=?,
                       updated_at=?,decision_json=? WHERE id=? AND status='queued'""",
                    (now_text, expires, now_text, json.dumps(decision), row["id"]))
                decisions.append({"id":row["id"],"decision":"reserved","reasons":decision["reasons"]})
                if isinstance(total,(int,float)) and isinstance(used,(int,float)) and workload["gpu_heavy"] is not False:
                    effective["gpu_memory_used_mib"] += workload["estimated_vram_mib"] or 0
                if isinstance(effective.get("ram_available_bytes"),(int,float)):
                    effective["ram_available_bytes"] = max(0,effective["ram_available_bytes"] - (workload["estimated_ram_mib"] or 0)*1048576)
                effective["scheduler_reserved_cpu_cores"] += workload["estimated_cpu_cores"] or 0
            else:
                connection.execute(
                    "UPDATE workload_jobs SET updated_at=?,decision_json=? WHERE id=? AND status='queued'",
                    (now_text,json.dumps(decision),row["id"]))
                decisions.append({"id":row["id"],"decision":decision["decision"],"reasons":decision["reasons"]})
        connection.commit()
        return {"decisions":decisions,"expired_reservations":expired,
                "jobs":list_jobs(connection, now=now_dt)["jobs"]}
    except Exception:
        connection.rollback()
        raise

def start_job(connection, job_id, now=None):
    now_text = _stamp(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        _expire_reservations(connection, now_text)
        cur = connection.execute(
            """UPDATE workload_jobs SET status='running',started_at=?,updated_at=?,
               lease_expires_at=NULL WHERE id=? AND status='reserved' AND lease_expires_at>?""",
            (now_text,now_text,job_id,now_text))
        if cur.rowcount != 1:
            connection.commit()
            raise ValueError("Job is not currently reserved; refresh the queue before starting it")
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    return get_job(connection,job_id)

def finish_job(connection, job_id, outcome, note="", now=None, commit=True):
    if outcome not in {"completed","failed"}:
        raise ValueError("Running jobs can only be marked completed or failed; Evo does not stop processes")
    now_text = _stamp(now)
    try:
        cur = connection.execute(
            """UPDATE workload_jobs SET status=?,finished_at=?,updated_at=?,outcome_note=?
               WHERE id=? AND status='running'""",
            (outcome,now_text,now_text,str(note)[:2000],job_id))
        if cur.rowcount != 1:
            connection.rollback()
            raise ValueError("Only a running job can be finished")
        if commit:
            connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    return get_job(connection,job_id)

def cancel_job(connection, job_id, now=None, commit=True):
    now_text = _stamp(now)
    try:
        cur = connection.execute(
            """UPDATE workload_jobs SET status='cancelled',finished_at=?,updated_at=?,
               lease_expires_at=NULL,outcome_note='Cancelled before start; no process action taken.'
               WHERE id=? AND status IN ('queued','reserved')""",
            (now_text,now_text,job_id))
        if cur.rowcount != 1:
            connection.rollback()
            raise ValueError("Only queued or reserved jobs can be cancelled; running processes are never stopped")
        if commit:
            connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    return get_job(connection,job_id)
