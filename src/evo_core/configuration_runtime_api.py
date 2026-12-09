"""Resolve the local runtime backing an AI configuration (D-039 batch 2).

The configurations view may start and stop what a configuration actually
points at — and only that: loopback model components, honest status from
the durable launch record (batch 1) or an unrecorded listener, and a
launch offer only when the installed-model match is unambiguous and a
backend is available. Launch and stop themselves stay on the model
console endpoints behind their existing approval and confirmation
gates; this module is read-only resolution so the view's controls are
truthful and never inert. It signals no process and writes nothing.
"""
from __future__ import annotations

import ipaddress
import threading
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException

from .ai_configurations import ConfigurationNotFoundError, get_configuration
from .model_browser_api import (
    DEFAULT_DESTINATION,
    default_inventory_roots,
    runtime_profile_model_files,
    scan_model_inventory,
)
from .model_console_api import (
    build_launch_plan,
    describe_backends,
    describe_port,
    ensure_basalt_launcher,
    reconcile_launch_records,
    resolve_basalt_stack,
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _loopback_host(parsed) -> bool:
    host = (parsed.hostname or "").rstrip(".").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _endpoint_port(parsed) -> int:
    if parsed.port:
        return int(parsed.port)
    return 443 if parsed.scheme == "https" else 80


def _backing_components(definition):
    """Loopback model components of a schema-2 definition, plus an honest
    note when there are none. Schema-1 components are opaque and those
    definitions are not executable; they are reported, never parsed."""
    if not isinstance(definition, dict):
        return [], "Configuration definition is unavailable."
    if definition.get("schema_version") != 2:
        return [], ("Schema-1 definitions are readable but not executable; "
                    "no backing runtime can be resolved.")
    components = definition.get("components")
    if not isinstance(components, dict):
        return [], "No model component in this configuration."
    loopback = []
    remote = 0
    for key in sorted(components):
        component = components[key]
        if not isinstance(component, dict) or component.get("type") != "model":
            continue
        settings = component.get("settings")
        settings = settings if isinstance(settings, dict) else {}
        endpoint = settings.get("endpoint")
        if not isinstance(endpoint, str) or not endpoint:
            continue
        try:
            parsed = urlsplit(endpoint)
        except ValueError:
            continue
        if _loopback_host(parsed):
            model_name = settings.get("model")
            loopback.append({
                "component": key,
                "endpoint": endpoint,
                "port": _endpoint_port(parsed),
                "model_name": str(model_name) if isinstance(model_name, str) else "",
            })
        else:
            remote += 1
    if loopback:
        return loopback, None
    if remote:
        return [], (f"{remote} model component(s) point at remote endpoints; "
                    "Evo does not launch those.")
    return [], "No model component in this configuration."


def _server_state(port, connection, lock):
    """Honest status of the port: an Evo launch record wins; otherwise a
    listener is external and its ownership unverified; otherwise nothing
    is running. Read-only."""
    records = reconcile_launch_records(connection, lock)
    if records:
        for entry in records:
            if int(entry["port"]) == int(port):
                return {"state": entry["status"], "pid": entry["pid"],
                        "listening": bool(entry["listening"]),
                        "provided_models": None, "note": entry["note"]}
    described = describe_port(port)
    if described["listening"]:
        pids = described["pids"]
        identity = described["identity"] or {}
        return {"state": "external",
                "pid": pids[0] if len(pids) == 1 else None,
                "listening": True,
                "provided_models": identity.get("models"),
                "note": ("A process is listening on this port but Evo has no "
                         "launch record for it — it may be user-managed or "
                         "started before launch tracking. Ownership is "
                         "unverified; Evo will not claim it.")}
    return {"state": "not-running", "pid": None, "listening": False,
            "provided_models": None,
            "note": "Nothing is listening on this port."}


def _match_items(items, model_name):
    target = str(model_name).casefold().strip()
    if not target:
        return []
    matches = []
    for item in items:
        name = str(item.get("name", "")).casefold()
        if name and (target in name or name in target):
            matches.append(item)
    return matches


def _launch_offer(port, model_name, server_state, *, stack, root, home,
                  destination, results_dir, connection, lock):
    """What Start would do for this backing component, or the honest reason
    it cannot. Read-only: building a plan never starts anything, and a
    running server is reported instead of offered a competing Start."""
    if server_state["state"] in {"supervised", "orphaned", "external"}:
        return None, "A server is already running on this port; stop it first."
    if not str(model_name).strip():
        return None, "The configuration model component has no model name."
    effective_stack = stack or resolve_basalt_stack(home=root)
    inventory = scan_model_inventory(
        roots=default_inventory_roots(home=home, destination=destination),
        profile_model_files=(runtime_profile_model_files(connection, lock)
                             if connection is not None else []))
    matches = _match_items(inventory["items"], model_name)
    if not matches:
        return None, f"No installed model file matches '{model_name}'."
    if len(matches) > 1:
        names = ", ".join(sorted({str(item.get("name", "?")) for item in matches}))
        return None, (f"{len(matches)} installed model files match "
                      f"'{model_name}': {names}. Resolve the ambiguity in "
                      "the Models console.")
    backends = describe_backends(connection, lock, effective_stack)["items"]
    basalt = next(item for item in backends if item["id"] == "basalt")
    llama = next(item for item in backends if item["id"] == "llamacpp")
    if basalt["available"]:
        backend, context, executable = "basalt", 262144, None
    elif llama["available"]:
        backend, context, executable = "llamacpp", 8192, llama.get("executable_path")
    else:
        return None, "No available model backend on this host."
    launcher = (ensure_basalt_launcher(effective_stack, results_dir=results_dir)
                if backend == "basalt" else None)
    try:
        plan = build_launch_plan(
            model_path=matches[0]["path"], backend=backend, context_size=context,
            port=port, stack=effective_stack, root=root,
            backend_executable=executable, launcher=launcher)
    except ValueError as exc:
        return None, str(exc)
    return {"backend": backend, "context_size": context,
            "model_file": plan["model"], "backend_executable": executable,
            "plan": plan}, None


def resolve_configuration_runtime(store, configuration_id, *, connection=None,
                                  lock=None, stack=None, root=None, home=None,
                                  destination=None, results_dir=None):
    """Read-only resolution of the runtime backing a configuration.

    Raises ConfigurationNotFoundError for an unknown configuration. Never
    signals a process and never writes; the launch/stop actions themselves
    stay behind the model console's approval and confirmation gates.
    """
    config = get_configuration(store, configuration_id)
    revision = config.get("current_revision") or {}
    backing_components, note = _backing_components(revision.get("definition"))
    effective_lock = lock or threading.RLock()
    backing = []
    for component in backing_components:
        server = _server_state(component["port"], connection, effective_lock)
        launch, reason = _launch_offer(
            component["port"], component["model_name"], server,
            stack=stack, root=root, home=home,
            destination=destination or DEFAULT_DESTINATION,
            results_dir=results_dir, connection=connection,
            lock=effective_lock)
        backing.append({**component, "server": server, "launch": launch,
                        "not_launchable_reason": reason})
    return {"configuration_id": configuration_id,
            "status": config.get("status"),
            "checked_at": _now(),
            "backing": backing,
            "note": note}


def build_configuration_runtime_router(store, connection=None, lock=None, *,
                                       stack=None, root=None, home=None,
                                       destination=None, results_dir=None):
    router = APIRouter()
    _connection = connection
    _lock = lock or threading.RLock()

    @router.get("/api/v1/configurations/{configuration_id}/runtime")
    def configuration_runtime(configuration_id: str):
        try:
            return resolve_configuration_runtime(
                store, configuration_id, connection=_connection, lock=_lock,
                stack=stack, root=root, home=home, destination=destination,
                results_dir=results_dir)
        except ConfigurationNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return router