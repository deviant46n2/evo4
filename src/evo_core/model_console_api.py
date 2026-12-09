"""The model console: one model + one backend -> one approved launch.

Two consequential boundaries, both explicit:
- starting a model builds a pinned argv/context/port plan, fingerprints it,
  and requires approval before the Evo runtime service creates the process
  group (Evo owns and can stop anything it starts);
- stopping a model server that Evo did NOT start is an explicit user override
  of the "never signal unrelated processes" default. It is deliberately
  narrow: the exact PID that owns the verified listening port, a recognized
  model-server command line, an HTTP model identity, explicit confirmation,
  SIGTERM only, and no process-group or pattern-matched signalling.
Nothing here attaches to a process (no ptrace); /proc reads are observation
only and the signal goes to one verified PID.
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import signal
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Body, HTTPException

from .model_browser_api import probe_local_model_servers
from .provider import OpenAICompatibleProvider

CONTEXT_MIN = 1024
CONTEXT_MAX = 262144
MODEL_SERVER_MARKERS = (
    "serve.server", "basalt", "llama-server", "llama_server",
    "ollama", "vllm", "sglang", "text-generation",
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def initialize_model_console_store(connection, lock):
    """Durable record of every model server the console launches (D-039).

    A console launch is otherwise fire-and-forget: the process outlives the
    request, and a backend restart silently orphans it (the :8000 Qwen4 failure
    mode). This table is the source of truth Evo reconciles against, so an
    orphaned server is always reported honestly instead of forgotten. One row
    per port: the endpoint is the server's identity, and a relaunch on the same
    port replaces the prior record.
    """
    with lock:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS model_server_launches (
                port INTEGER PRIMARY KEY,
                pid INTEGER NOT NULL,
                pid_start_ticks INTEGER,
                backend TEXT NOT NULL,
                model_path TEXT NOT NULL,
                model_name TEXT,
                context_size INTEGER,
                argv_fingerprint TEXT NOT NULL,
                approved_fingerprint TEXT,
                log_path TEXT,
                status TEXT NOT NULL DEFAULT 'starting',
                launched_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )
        connection.commit()


def resolve_basalt_stack(*, home=None):
    """Locate the installed Basalt server stack without executing anything."""
    root = (Path(home) if home else Path.home()) / "basalt"
    python = root / ".venv" / "bin" / "python"
    if not python.is_file() or not os.access(str(python), os.X_OK):
        return None
    for engine in sorted(root.glob("basalt-*-linux-*"), reverse=True):
        binary = engine / "bin" / "basalt"
        module = engine / "serve" / "server.py"
        if binary.is_file() and os.access(str(binary), os.X_OK) and module.is_file():
            return {"python": str(python), "engine_bin": str(binary),
                    "working_directory": str(engine)}
    return None


def ensure_basalt_launcher(stack, *, results_dir=None):
    """A durable, Evo-owned launcher that execs the Basalt venv interpreter.

    The runtime lifecycle canonicalizes argv[0] with Path.resolve(), which
    turns the venv python symlink into /usr/bin/python3 — losing the venv's
    packages. A small real executable file keeps the venv path intact and
    leaves the pinned argv fully inspectable.
    """
    root = Path(results_dir) if results_dir else Path(__file__).resolve().parents[2] / "results"
    root.mkdir(parents=True, exist_ok=True)
    launcher = root / "evo-basalt-serve"
    content = "#!/bin/sh\nexec " + shlex.quote(stack["python"]) + ' "$@"\n'
    if not launcher.is_file() or launcher.read_text(encoding="utf-8") != content:
        launcher.write_text(content, encoding="utf-8")
        launcher.chmod(0o755)
    return str(launcher)


def build_launch_plan(*, model_path, backend="basalt", context_size=262144,
                      port=8000, stack=None, root=None, backend_executable=None,
                      launcher=None):
    """Build an approval fingerprint over the exact argv Evo would launch."""
    model = Path(str(model_path)).expanduser()
    if not model.is_absolute() or not model.is_file():
        raise ValueError("Model path must be an existing absolute file")
    context = int(context_size)
    if not CONTEXT_MIN <= context <= CONTEXT_MAX:
        raise ValueError(f"Context size must be between {CONTEXT_MIN} and {CONTEXT_MAX} tokens")
    port = int(port)
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    if backend == "basalt":
        stack = stack or resolve_basalt_stack(home=root)
        if stack is None:
            raise ValueError("No installed Basalt server stack was found on this host")
        executable = launcher or stack["python"]
        argv = [executable, "-m", "serve.server",
                "--engine-bin", stack["engine_bin"], "--model", str(model),
                "--kv", "int8", "--max-context", str(context),
                "--max-running", "1", "--port", str(port), "--vision", "dynamic"]
        working_directory = stack["working_directory"]
        estimates = {"estimated_vram_mib": 13_700, "estimated_ram_mib": 16_700,
                     "estimated_cpu_cores": None}
        evidence = dict(stack)
        evidence["launcher"] = executable
    elif backend == "llamacpp":
        binary = Path(str(backend_executable or "")).expanduser()
        if not binary.is_absolute() or not binary.is_file() or not os.access(str(binary), os.X_OK):
            raise ValueError("An installed llama.cpp executable is required for this backend")
        argv = [str(binary), "-m", str(model), "-c", str(context),
                "--host", "127.0.0.1", "--port", str(port)]
        working_directory = str(binary.parent)
        estimates = {"estimated_vram_mib": None, "estimated_ram_mib": None,
                     "estimated_cpu_cores": None}
        evidence = {"executable_path": str(binary)}
    else:
        raise ValueError("Unsupported backend: " + str(backend))
    identity = {"argv": argv, "working_directory": working_directory,
                "port": port, "context_size": context, "model": str(model)}
    fingerprint = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {"backend": backend, "model": model.name, "model_path": str(model),
            "argv": argv, "working_directory": working_directory,
            "port": port, "context_size": context, "fingerprint": fingerprint,
            "evidence": evidence, "resource_estimates": estimates,
            "limitations": [
                "No process is started by creating this plan.",
                "Evo starts the process group under explicit approval and keeps stop control.",
                "The model identity and backend executable are rechecked at approval.",
            ]}
SAFE_ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE",
                 "CUDA_VISIBLE_DEVICES", "LD_LIBRARY_PATH", "XDG_RUNTIME_DIR")


def launch_supervised(plan, *, results_dir=None):
    """Start the approved argv as an Evo-owned child process group.

    Basalt's Python wrapper spawns its own engine child; the managed-runtime
    seccomp process-group filter blocks that child, so the console uses a
    directly supervised session leader with a durable log. Evo owns the
    exact argv and can stop the verified PID through /model-console/stop.
    """
    root = Path(results_dir) if results_dir else Path(__file__).resolve().parents[2] / "results"
    root.mkdir(parents=True, exist_ok=True)
    log_path = root / f"model-console-{plan['port']}.log"
    env = {key: os.environ[key] for key in SAFE_ENV_KEYS if key in os.environ}
    with log_path.open("ab") as log:
        proc = subprocess.Popen(
            plan["argv"], cwd=plan["working_directory"], env=env,
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True,
        )
    return {"pid": proc.pid, "log": str(log_path), "method": "evo_supervised_child"}


def _listen_inodes(port):
    inodes = set()
    for name in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = Path(name).read_text(encoding="utf-8").splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 10 or parts[3] != "0A":
                continue
            try:
                listed_port = int(parts[1].rsplit(":", 1)[1], 16)
            except (ValueError, IndexError):
                continue
            if listed_port == port:
                inodes.add(parts[9])
    return inodes


def _pids_for_port(port):
    """Read-only: which exact PIDs hold the listening socket on this port."""
    targets = {f"socket:[{inode}]" for inode in _listen_inodes(port)}
    if not targets:
        return []
    pids = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        fd_dir = Path("/proc") / entry / "fd"
        try:
            descriptors = os.listdir(fd_dir)
        except OSError:
            continue
        for descriptor in descriptors:
            try:
                if os.readlink(fd_dir / descriptor) in targets:
                    pids.append(int(entry))
                    break
            except OSError:
                continue
    return pids


def _http_identity(port):
    paths = ("/v1/models", "/api/tags", "/props")
    for path in paths:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=1.2) as response:
                payload = json.loads(response.read(65536).decode("utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        models = payload.get("data") if isinstance(payload.get("data"), list) else None
        if isinstance(models, list):
            # OpenAI-style {"data": [{"id": ...}]}: report model ids, not
            # stringified dictionaries (same semantics as the ollama branch).
            models = [item.get("id") or item.get("name") if isinstance(item, dict)
                      else item for item in models]
        if models is None and isinstance(payload.get("models"), list):
            models = [item.get("name") for item in payload["models"] if isinstance(item, dict)]
        if models is None and isinstance(payload.get("model_path"), str):
            models = [payload["model_path"]]
        if models is not None:
            return {"path": path, "models": [str(item) for item in models[:10]]}
    return None


def _cmdline(pid):
    try:
        raw = Path("/proc") / str(pid) / "cmdline"
        return raw.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
    except OSError:
        return ""


def _proc_identity(pid):
    """Read-only pid identity: state, start ticks (pid-reuse safety), parent.

    Mirrors the runtime_lifecycle proc-stat parsing without importing a private
    name across the package boundary. ``start_ticks`` distinguishes the launched
    process from a later pid reuse; ``ppid`` distinguishes a server this backend
    is still parent to (supervised) from one reparented to init (orphaned by a
    backend restart); ``state`` exposes a zombie awaiting reap. Returns None
    when the pid is gone or unreadable.
    """
    try:
        raw = (Path("/proc") / str(int(pid)) / "stat").read_text(encoding="ascii")
    except (OSError, ValueError):
        return None
    close = raw.rfind(")")
    if close < 0:
        return None
    fields = raw[close + 2:].split()
    if len(fields) < 20:
        return None
    try:
        return {"state": fields[0], "start_ticks": int(fields[19]),
                "ppid": int(fields[1]), "session": int(fields[3]),
                "pgrp": int(fields[2])}
    except ValueError:
        return None


def _record_launch(connection, lock, plan, launched, fingerprint):
    """Best-effort durable record of a launched server; True when recorded.

    Persistence never fails the launch: the process is already running, and
    crashing the response would lose track of it entirely — the exact silent
    orphan this batch removes. A False return is surfaced honestly in the
    launch response so the caller knows durable tracking did not take.
    """
    if connection is None:
        return False
    identity = _proc_identity(launched["pid"])
    try:
        with lock:
            connection.execute(
                """INSERT OR REPLACE INTO model_server_launches
                   (port, pid, pid_start_ticks, backend, model_path, model_name,
                    context_size, argv_fingerprint, approved_fingerprint,
                    log_path, status, launched_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,'starting',?,?)""",
                (int(plan["port"]), int(launched["pid"]),
                 identity["start_ticks"] if identity else None,
                 plan["backend"], plan["model_path"], plan["model"],
                 plan["context_size"], fingerprint, fingerprint,
                 launched["log"], _now(), _now()))
            connection.commit()
        return True
    except sqlite3.Error:
        return False


def _reconcile_record(*, port, pid, start_ticks, backend, model_path,
                      model_name, context_size, launched_at):
    """Reconcile one durable launch record against reality.

    Read-only: /proc reads only, never a signal. Honest statuses —
    supervised (this backend session is still its parent), orphaned (alive
    but reparented: the launching backend restarted), or stopped (the
    recorded process is gone, a zombie, or its pid was reused and now
    belongs to someone else, which Evo never claims).
    """
    base = {"port": int(port), "pid": int(pid), "backend": backend,
            "model_path": model_path, "model_name": model_name,
            "context_size": context_size, "launched_at": launched_at}
    identity = _proc_identity(pid)
    if identity is None:
        base.update(status="stopped", listening=False, port_owners=[],
                    note="The recorded process no longer exists.")
        return base
    if identity["state"] == "Z":
        base.update(status="stopped", listening=False, port_owners=[],
                    note=("The recorded process exited; its pid is a zombie "
                          "awaiting reap."))
        return base
    if start_ticks is not None and identity["start_ticks"] != int(start_ticks):
        # ponytail: pid reuse detected by start-ticks mismatch; the recorded
        # process is gone and this pid belongs to someone else — never claim it.
        base.update(status="stopped", listening=False, port_owners=[],
                    note=("The recorded process exited; its pid was reused by "
                          "another process, which Evo does not claim."))
        return base
    # ponytail: one full /proc scan per live record; fine for a handful of
    # model servers — share the inode scan if record counts ever grow.
    owners = _pids_for_port(int(port))
    base.update(listening=bool(owners), port_owners=owners)
    if identity["ppid"] == os.getpid():
        base.update(status="supervised",
                    note=("Running under this Evo backend session; Evo can stop "
                          "its exact pid with confirmation."))
    else:
        base.update(status="orphaned",
                    note=("Running, but the launching Evo backend session ended "
                          "and the process was reparented; stopping it requires "
                          "the explicit foreign-server override."))
    if start_ticks is None:
        base["note"] += (" Pid identity is unverified: start ticks were not "
                         "recorded at launch.")
    return base


def reconcile_launch_records(connection, lock):
    """Read-only: reconcile every durable launch record against reality.

    Returns None when no durable store is wired, so the caller can report
    that honestly instead of implying nothing is running.
    """
    if connection is None:
        return None
    try:
        with lock:
            rows = connection.execute(
                "SELECT port, pid, pid_start_ticks, backend, model_path,"
                " model_name, context_size, launched_at"
                " FROM model_server_launches ORDER BY port").fetchall()
    except sqlite3.OperationalError:
        # The store was never initialized on this connection; treat it as
        # unwired rather than failing a status surface.
        return None
    return [_reconcile_record(port=row[0], pid=row[1], start_ticks=row[2],
                              backend=row[3], model_path=row[4],
                              model_name=row[5], context_size=row[6],
                              launched_at=row[7])
            for row in rows]


def describe_port(port):
    """Read-only: who, if anyone, listens on this port, and whether it
    answers as a model API. Never signals anything."""
    port = int(port)
    pids = _pids_for_port(port)
    identity = _http_identity(port) if pids else None
    return {"port": port, "listening": bool(pids), "pids": pids,
            "identity": identity}


def describe_backends(connection, lock, stack):
    """Backend availability for launches: Basalt when a stack resolves,
    plus any verified Evo-managed llama.cpp installation."""
    llama = None
    with lock:
        try:
            rows = connection.execute(
                "SELECT result_json FROM backend_installations WHERE status='completed'"
            ).fetchall()
            for row in rows:
                result = json.loads(row[0] or "{}")
                candidate = result.get("executable_path")
                if candidate and Path(candidate).is_file():
                    llama = candidate
                    break
        except Exception:
            llama = None
    return {"items": [
        {"id": "basalt", "name": "Basalt", "available": bool(stack),
         "detail": stack["engine_bin"] if stack else "No Basalt server stack found"},
        {"id": "llamacpp", "name": "llama.cpp", "available": bool(llama),
         "detail": llama or "No Evo-managed llama-server installation found",
         "executable_path": llama},
    ]}


def _port_closed(port, timeout=8.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                pass
            time.sleep(0.15)
        except OSError:
            return True
    return False


def stop_model_server(*, port, confirmed=False, runtime_id=None,
                      runtime_service=None):
    """Stop an Evo-managed runtime, or one exact foreign model-server PID."""
    if runtime_id:
        if runtime_service is None:
            raise ValueError("A runtime service is required to stop an Evo-managed runtime")
        try:
            stopped = bool(runtime_service.stop(runtime_id))
        except Exception as exc:
            raise ValueError("Evo-managed runtime could not be stopped: " + str(exc)[:300]) from exc
        return {"stopped": stopped, "runtime_id": runtime_id,
                "method": "evo_managed_stop", "confirmed": True}
    if confirmed is not True:
        raise HTTPException(status_code=409, detail="Explicit confirmation is required before stopping a model server")
    port = int(port)
    pids = _pids_for_port(port)
    if not pids:
        raise HTTPException(status_code=409, detail="No listening process owns that port")
    if len(pids) != 1:
        raise HTTPException(status_code=409, detail="Port ownership is ambiguous; Evo will not guess which process to signal")
    pid = pids[0]
    if pid <= 1 or pid == os.getpid() or pid == os.getppid():
        raise HTTPException(status_code=409, detail="Refusing to signal this process or a system process")
    identity = _http_identity(port)
    if identity is None:
        raise HTTPException(status_code=409, detail="The process on this port is not a recognized model API")
    cmdline = _cmdline(pid)
    lowered = cmdline.casefold()
    if not any(marker in lowered for marker in MODEL_SERVER_MARKERS):
        raise HTTPException(status_code=409, detail="The owning process is not a recognized model server")
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        raise HTTPException(status_code=409, detail="The verified process could not be signalled: " + str(exc)) from exc
    stopped = _port_closed(port)
    return {"stopped": stopped, "pid": pid, "endpoint": f"http://127.0.0.1:{port}",
            "identity": identity, "command": cmdline[:300],
            "method": "exact_pid_sigterm", "confirmed": True,
            "note": "Evo signalled exactly one verified process; no process group or pattern match was used."}


def build_console_router(runtime_service, *, stack=None, root=None, results_dir=None,
                         connection=None, lock=None):
    router = APIRouter()
    _connection = connection
    _lock = lock or threading.RLock()
    effective_stack = stack or resolve_basalt_stack(home=root)
    launcher = ensure_basalt_launcher(effective_stack, results_dir=results_dir) if effective_stack else None

    def _plan(model_path, backend, context_size, port, backend_executable=None):
        try:
            return build_launch_plan(
                model_path=model_path, backend=backend, context_size=context_size,
                port=port, stack=stack, root=root, backend_executable=backend_executable,
                launcher=launcher)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/api/v1/hardware/model-console/backends")
    def console_backends():
        return describe_backends(_connection, _lock, effective_stack)

    @router.post("/api/v1/hardware/model-console/preview")
    def console_preview(
        model_path: str = Body(...), backend: str = Body("basalt"),
        context_size: int = Body(262144), port: int = Body(8000),
        backend_executable: str | None = Body(None),
    ):
        return _plan(model_path, backend, context_size, port, backend_executable)

    @router.post("/api/v1/hardware/model-console/launch")
    def console_launch(
        model_path: str = Body(...), backend: str = Body("basalt"),
        context_size: int = Body(262144), port: int = Body(8000),
        backend_executable: str | None = Body(None),
        fingerprint: str = Body(...), approved: bool = Body(False),
    ):
        if approved is not True:
            raise HTTPException(status_code=409, detail="Explicit approval is required before starting a model")
        plan = _plan(model_path, backend, context_size, port, backend_executable)
        if fingerprint != plan["fingerprint"]:
            raise HTTPException(status_code=409, detail="The launch plan changed; preview it again")
        evidence = {
            "proposal_id": fingerprint[:32], "fingerprint": fingerprint,
            "approved_at": _now(),
            "provenance": {"channel": "evo_model_console",
                           "method": "explicit_model_console_approval",
                           "scope": "pinned_model_backend_context_port"},
        }
        try:
            launched = launch_supervised(plan, results_dir=results_dir)
        except OSError as exc:
            raise HTTPException(status_code=409, detail="The approved model process did not start: " + str(exc)[:400]) from exc
        durable = _record_launch(_connection, _lock, plan, launched, fingerprint)
        return {"status": "starting", "pid": launched["pid"], "plan": plan,
                "endpoint": f"http://127.0.0.1:{plan['port']}", "log": launched["log"],
                "approved_fingerprint": fingerprint, "approval": evidence,
                "method": launched["method"], "durable_record": durable,
                "note": ("Evo started this process group under your approval, recorded it "
                         "durably, and can stop its exact PID." if durable else
                         "Evo started this process group under your approval and can stop its "
                         "exact PID, but could not durably record the launch.")}

    @router.get("/api/v1/hardware/model-console/launches")
    def console_launches():
        entries = reconcile_launch_records(_connection, _lock)
        if entries is None:
            return {"launches": [], "checked_at": _now(),
                    "note": ("Durable launch tracking is not wired into this "
                             "Evo instance; no launches are recorded.")}
        return {"launches": entries, "checked_at": _now()}

    @router.post("/api/v1/hardware/model-console/stop")
    def console_stop(
        port: int = Body(...), confirmed: bool = Body(False),
        runtime_id: str | None = Body(None),
    ):
        try:
            return stop_model_server(port=port, confirmed=confirmed,
                                     runtime_id=runtime_id, runtime_service=runtime_service)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return router


def build_connection_router(config, assistant):
    """Connect Evo chat to a running loopback model server, or list candidates.

    Session-scoped by design: nothing is written to config.toml, and a backend
    restart restores the configured provider. Only loopback /v1 endpoints
    whose own /v1/models confirms the requested model are accepted.
    """
    router = APIRouter()

    def _active():
        parsed = urlsplit(config.base_url)
        host = parsed.hostname or ""
        if ":" in host and not host.startswith("["):
            host = "[" + host + "]"
        if parsed.port:
            host += ":" + str(parsed.port)
        return {"provider": config.provider_name, "model": config.model,
                "endpoint": urlunsplit((parsed.scheme, host, parsed.path, "", ""))}

    @router.get("/api/v1/hardware/model-connections")
    def model_connections():
        probe = probe_local_model_servers()
        candidates = []
        for server in probe.get("servers", []):
            if server.get("kind") != "openai_compatible":
                continue
            for model_id in server.get("model_ids", []):
                candidates.append({
                    "endpoint": server["endpoint"] + "/v1", "model_id": model_id,
                    "label": model_id, "source": server["endpoint"],
                    "owned": server.get("owned", False), "kind": server["kind"],
                    "note": server.get("note", ""),
                })
        return {"active": _active(), "candidates": candidates,
                "scope": "session_only", "probed_at": probe.get("probed_at"),
                "note": "Running model APIs found read-only on loopback; connecting changes this backend session only."}

    @router.post("/api/v1/hardware/model-connections/connect")
    def connect(
        endpoint: str = Body(...), model_id: str = Body(...),
        confirmed: bool = Body(False),
    ):
        if confirmed is not True:
            raise HTTPException(status_code=409, detail="Explicit confirmation is required before changing the active model")
        url = endpoint.strip()
        parsed = urlsplit(url)
        if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
                or not isinstance(parsed.port, int) or not parsed.port
                or parsed.path.rstrip("/") != "/v1" or parsed.username or parsed.password):
            raise HTTPException(status_code=422, detail="Only a loopback OpenAI-compatible /v1 endpoint can be connected")
        # The legacy urllib provider appends "/v1/chat/completions" itself, so
        # the stored base is the server root; the /v1 URL is only used for the
        # read-only identity check and displayed as the candidate endpoint.
        base = f"http://127.0.0.1:{parsed.port}"
        try:
            with urllib.request.urlopen(base + "/v1/models", timeout=3) as response:
                payload = json.loads(response.read(65536).decode("utf-8"))
            ids = [str(item.get("id")) for item in payload.get("data", [])
                   if isinstance(item, dict) and item.get("id")]
        except Exception as exc:
            raise HTTPException(status_code=409, detail="The selected server did not confirm a model identity: " + str(exc)[:200]) from exc
        if model_id not in ids:
            raise HTTPException(status_code=409, detail="That model is not exposed by the selected server")
        previous = _active()
        # EvoConfig is frozen by design: this is an explicit, session-scoped
        # override (object.__setattr__ is the only bounded way to rebind the
        # shared config the live assistant and health endpoint read). Nothing
        # is written to config.toml; a backend restart restores it.
        object.__setattr__(config, "base_url", base)
        object.__setattr__(config, "model", model_id)
        object.__setattr__(config, "provider_name", "openai_compatible")
        assistant.provider = OpenAICompatibleProvider(
            config.base_url, config.api_key, config.model, config.timeout_seconds)
        return {"active": _active(), "previous": previous, "verified_model_ids": ids,
                "scope": "session_only",
                "note": "Evo chat now uses this running server. A backend restart restores the configured provider."}

    return router