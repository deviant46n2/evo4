"""Approval-bound bounded context-pressure and stability sweeps.

Sweeps use an already-ready Evo-owned runtime. They do not edit profiles,
launch/stop processes, or change runtime configuration. Prompt sizes are
character targets only; actual prompt token counts are recorded from the server.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import threading
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from evo_experiments.client import stream_chat_completion
from evo_experiments.monitor import ResourceMonitor
from evo_experiments.runtime_lifecycle import sample_runtime_resources, normalize_runtime_argv


def _fingerprint(profile):
    return hashlib.sha256(
        json.dumps(profile, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


class ContextSweepRequest(BaseModel):
    profile_id: str = Field(min_length=1, max_length=128)
    profile_fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    approved: bool
    prompt_seed: str = Field(min_length=1, max_length=4000)
    prompt_char_targets: list[int] = Field(min_length=1, max_length=4)
    repetitions: int = Field(default=1, ge=1, le=2)
    max_tokens: int = Field(default=64, ge=1, le=128)
    timeout_seconds: int = Field(default=90, ge=1, le=120)

    @field_validator("prompt_char_targets")
    @classmethod
    def validate_targets(cls, values):
        if any(isinstance(value, bool) or not isinstance(value, int) or not 256 <= value <= 20000
               for value in values):
            raise ValueError("Prompt character targets must be integers between 256 and 20000")
        if values != sorted(set(values)):
            raise ValueError("Prompt character targets must be unique and ascending")
        return values

    class Config:
        extra = "forbid"


def _build_prompt(seed: str, target: int):
    unit = seed.strip() + "\n"
    if not unit.strip():
        raise ValueError("Prompt seed must contain non-whitespace text")
    repeats = (target + len(unit) - 1) // len(unit)
    return (unit * repeats)[:target]


def build_runtime_sweep_router(connection, lock, service, sweep_lock):
    router = APIRouter()

    @router.post("/api/v1/hardware/managed-runtimes/{runtime_id}/context-sweep")
    def managed_runtime_context_sweep(runtime_id: str, payload: ContextSweepRequest):
        if payload.approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required before running a context sweep")
        if not sweep_lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="Another managed-runtime benchmark or sweep is active on this Evo host")
        try:
            with lock:
                row = connection.execute(
                    "SELECT * FROM runtime_profiles WHERE id=?", (payload.profile_id,)
                ).fetchone()
                reservation = connection.execute(
                    """SELECT source_profile_id,status FROM managed_runtime_reservations
                       WHERE runtime_id=?""", (runtime_id,)
                ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Runtime profile not found")
            profile = dict(row)
            if _fingerprint(profile) != payload.profile_fingerprint:
                raise HTTPException(status_code=409, detail="Runtime profile changed; refresh and approve a new sweep")
            if (reservation is None or reservation["status"] != "active"
                    or reservation["source_profile_id"] != payload.profile_id):
                raise HTTPException(status_code=409, detail="Runtime is not actively reserved by the selected profile")
            try:
                arguments = json.loads(profile.get("allowed_arguments_json") or "[]")
                expected_argv = normalize_runtime_argv([profile.get("executable_path", ""), *arguments])
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise HTTPException(status_code=422, detail="Runtime profile executable policy is invalid") from exc
            service.check_runtime_health(runtime_id)
            runtime = service.get(runtime_id)
            if runtime is None or runtime.get("status") != "running":
                raise HTTPException(status_code=409, detail="Managed runtime is not running")
            try:
                runtime_argv = json.loads(runtime.get("argv_json") or "[]")
                readiness = json.loads(runtime.get("readiness_probe_json") or "{}")
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=409, detail="Managed runtime launch evidence is malformed") from exc
            port = profile.get("readiness_probe_port")
            if (runtime_argv != expected_argv or readiness.get("type") != "llama_cpp_http"
                    or readiness.get("port") != port or runtime.get("readiness_status") != "ready"
                    or isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535):
                raise HTTPException(status_code=409, detail="Sweep requires the selected profile's verified ready loopback runtime")
            model = str(profile.get("model") or "").strip()
            if not model:
                raise HTTPException(status_code=422, detail="Runtime profile has no exact model API identifier")

            run_id = uuid4().hex
            measurements = []
            experiment_ids = []
            config = {
                "benchmark_kind": "managed_runtime_context_pressure_sweep_v1",
                "runtime_id": runtime_id,
                "profile_id": payload.profile_id,
                "profile_fingerprint": payload.profile_fingerprint,
                "profile_snapshot": profile,
                "model_api_id": model,
                "prompt_char_targets": payload.prompt_char_targets,
                "repetitions": payload.repetitions,
                "max_tokens": payload.max_tokens,
                "timeout_seconds": payload.timeout_seconds,
                "prompt_tokenizer": "backend_reported_prompt_tokens",
                "runtime_configuration_changed": False,
            }
            for target in payload.prompt_char_targets:
                for repetition in range(1, payload.repetitions + 1):
                    prompt = _build_prompt(payload.prompt_seed, target)
                    started_at = datetime.now(timezone.utc).isoformat()
                    with lock:
                        cursor = connection.execute(
                            """INSERT INTO experiments
                               (started_at,task_id,category,repetition,model,run_label,base_url,
                                config_json,prompt,status)
                               VALUES(?,?,?,?,?,?,?,?,?,'running')""",
                            (started_at, "phase6-context-sweep", "runtime_context_sweep",
                             repetition, model, "Context sweep · " + str(target) + " chars",
                             "http://127.0.0.1:" + str(port), json.dumps(config, sort_keys=True), prompt),
                        )
                        experiment_id = int(cursor.lastrowid)
                        connection.commit()
                    experiment_ids.append(experiment_id)

                    def record_sample(sample, eid=experiment_id):
                        item = {"experiment_id": eid, **sample}
                        if "gpu_processes" in item:
                            item["gpu_processes_json"] = json.dumps(item.pop("gpu_processes"), ensure_ascii=False)
                        if "gpu_available" in item:
                            item["gpu_available"] = int(bool(item["gpu_available"]))
                        with lock:
                            columns = {entry[1] for entry in connection.execute("PRAGMA table_info(resource_samples)")}
                            item = {key: value for key, value in item.items() if key in columns}
                            keys = list(item)
                            connection.execute(
                                "INSERT INTO resource_samples (" + ",".join(keys) + ") VALUES (" +
                                ",".join("?" for _ in keys) + ")",
                                [item[key] for key in keys],
                            )
                            connection.commit()

                    monitor = ResourceMonitor(
                        1.0, record_sample,
                        sampler=lambda: sample_runtime_resources(connection, lock, runtime_id),
                    )
                    error = None
                    try:
                        monitor.start()
                        result = stream_chat_completion(
                            base_url="http://127.0.0.1:" + str(port),
                            api_key="no-key", model=model,
                            system_prompt="You are a helpful assistant.",
                            prompt=prompt, max_tokens=payload.max_tokens,
                            temperature=0.0, timeout=payload.timeout_seconds,
                        )
                        finish = result.get("finish_reason")
                        status = "completed" if finish == "stop" else (
                            "truncated" if finish == "length" else "incomplete"
                        )
                        measurement = {
                            "experiment_id": experiment_id, "prompt_char_target": target,
                            "repetition": repetition, "status": status,
                            "finish_reason": finish,
                            "prompt_tokens": result.get("prompt_tokens"),
                            "completion_tokens": result.get("completion_tokens"),
                            "elapsed_seconds": result.get("elapsed_seconds"),
                            "time_to_first_token_seconds": result.get("time_to_first_token_seconds"),
                            "tokens_per_second": result.get("tokens_per_second"),
                        }
                        with lock:
                            connection.execute(
                                """UPDATE experiments SET finished_at=?,response=?,status=?,
                                   finish_reason=?,elapsed_seconds=?,time_to_first_token_seconds=?,
                                   prompt_tokens=?,completion_tokens=?,tokens_per_second=?,
                                   evaluation_status='not_run_benchmark' WHERE id=? AND status='running'""",
                                (datetime.now(timezone.utc).isoformat(), result.get("response", ""),
                                 status, finish, result.get("elapsed_seconds"),
                                 result.get("time_to_first_token_seconds"), result.get("prompt_tokens"),
                                 result.get("completion_tokens"), result.get("tokens_per_second"), experiment_id),
                            )
                            connection.commit()
                    except Exception as exc:
                        error = type(exc).__name__ + ": " + str(exc)[:1000]
                        measurement = {
                            "experiment_id": experiment_id, "prompt_char_target": target,
                            "repetition": repetition, "status": "failed", "error": error,
                        }
                        with lock:
                            connection.execute(
                                "UPDATE experiments SET finished_at=?,status='failed',error=? WHERE id=? AND status='running'",
                                (datetime.now(timezone.utc).isoformat(), error, experiment_id),
                            )
                            connection.commit()
                    finally:
                        try:
                            monitor.stop()
                        except Exception:
                            pass
                    with lock:
                        peaks = connection.execute(
                            """SELECT MAX(gpu_memory_used_mib) AS peak_system_vram_mib,
                                      MAX(ram_used_mib) AS peak_system_ram_mib,
                                      MAX(execution_gpu_memory_used_mib) AS peak_owned_process_gpu_mib,
                                      MAX(execution_process_memory_used_mib) AS peak_owned_process_pss_mib
                               FROM resource_samples WHERE experiment_id=?""",
                            (experiment_id,),
                        ).fetchone()
                    measurement.update(dict(peaks))
                    measurements.append(measurement)
                    if error:
                        break
                if measurements and measurements[-1]["status"] == "failed":
                    break

            status = "completed" if measurements and all(
                item["status"] == "completed" for item in measurements
            ) else "partial_or_failed"
            snapshot_id = uuid4().hex
            config["sweep_run_id"] = run_id
            config["approval"] = {
                "approved": True, "approved_at": datetime.now(timezone.utc).isoformat(),
                "approval_subject_sha256": hashlib.sha256(
                    json.dumps({
                        "runtime_id": runtime_id, "profile_id": payload.profile_id,
                        "profile_fingerprint": payload.profile_fingerprint,
                        "prompt_char_targets": payload.prompt_char_targets,
                        "repetitions": payload.repetitions, "max_tokens": payload.max_tokens,
                        "timeout_seconds": payload.timeout_seconds,
                        "prompt_seed_sha256": hashlib.sha256(payload.prompt_seed.encode()).hexdigest(),
                    }, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
            }
            with lock:
                connection.execute(
                    """INSERT INTO deployment_profile_snapshots
                       (id,source_profile_id,source_profile_fingerprint,runtime_id,model_api_id,
                        status,config_json,measurements_json,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (snapshot_id, payload.profile_id, payload.profile_fingerprint,
                     runtime_id, model, status, json.dumps(config, sort_keys=True),
                     json.dumps(measurements, sort_keys=True), datetime.now(timezone.utc).isoformat()),
                )
                connection.commit()
            return {
                "run_id": run_id, "status": status, "runtime_id": runtime_id,
                "profile_id": payload.profile_id, "deployment_profile_id": snapshot_id,
                "experiment_ids": experiment_ids, "measurements": measurements,
                "approved_prompt_char_targets": payload.prompt_char_targets,
                "maximum_requests": len(payload.prompt_char_targets) * payload.repetitions,
                "actual_prompt_token_counts": [item.get("prompt_tokens") for item in measurements],
                "runtime_configuration_modified": False,
                "runtime_process_control_used": False,
                "profile_modified": False,
                "note": "Prompt character targets are load levels, not exact token/context lengths. Actual prompt tokens and stability outcomes are reported by the backend.",
            }
        finally:
            sweep_lock.release()

    return router
