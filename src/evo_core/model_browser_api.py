"""Read-only machine-model introspection for the Models page.

Three honest boundaries:
- the inventory scans known locations on disk; nothing is downloaded,
  modified, or hashed, and symlinked directories are never traversed;
- the HuggingFace browser proxies the public models API; a network failure
  is an explicit error, never a silently empty list;
- local model-server probes are read-only HTTP identity checks. Evo never
  signals a process it did not start, so foreign servers are reported with
  that limitation stated, not hidden.
"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException

DEFAULT_DESTINATION = "/mnt/evo-ssd/evo/models"
DEFAULT_PROBE_PORTS = (11434, 8080, 8000, 1234)
HF_MODELS_API = "https://huggingface.co/api/models"
MODEL_SUFFIXES = (".gguf", ".safetensors", ".basalt", ".bin")
MAX_SCAN_DEPTH = 4
MAX_ITEMS_PER_ROOT = 50
MAX_ITEMS = 200
Q4_BYTES_PER_PARAM = 0.6
BF16_BYTES_PER_PARAM = 2.0
MIB = 1024 * 1024
SCAN_POLICY = (
    "Read-only scan: apparent file sizes only, no content hashing; "
    "symlinked directories are not traversed; empty cache entries are not reported."
)
OWNERSHIP_NOTE = (
    "Evo did not start this server and will not signal processes it does not own. "
    "Models started through Evo keep full start/stop control."
)
CONSERVATIVE_FIT_NOTE = (
    "Weights-only verdicts are conservative: runtimes that stream expert "
    "weights from SSD can run models this estimate calls too large."
)
# Curated popular-model catalog for the acquisition browser: (repository id,
# display name, family, approximate total params, approximate active params
# for MoE, wiring, note). Parameter counts are approximate model-card
# figures, labeled as such on every entry; fit verdicts are weights-only
# estimates against live hardware. Entries are candidates, not endorsements:
# nothing here downloads by itself, and only wired entries carry Evo's
# approval-gated acquisition flows (Qwen4 native + GGUF, Inkling GGUF).
CATALOG_MODELS = (
    ("Qwen/Qwen4-35B-A3B", "Qwen4 35B-A3B", "Qwen4", 35e9, 3e9, "basalt_native",
     "Native .basalt pack; Evo-managed acquisition and verified launch."),
    ("ggml-org/Qwen4-35B-A3B-GGUF", "Qwen4 35B-A3B GGUF", "Qwen4", 35e9, 3e9, "gguf",
     "GGUF quantizations for llama.cpp-family runtimes."),
    ("unsloth/Inkling-2-Mini-GGUF", "Inkling 2 Mini GGUF", "Inkling", 26.4e9, None, "gguf",
     "GGUF quantizations for llama.cpp-family runtimes. Acquisition downloads "
     "and verifies files; activation is a separate workflow."),
    ("thinkingmachines/Inkling-2-Mini", "Inkling 2 Mini", "Inkling", 26.4e9, None, None,
     "Official safetensors repository; no wired runtime yet — browse only."),
    ("Qwen/Qwen3-235B-A22B", "Qwen3 235B-A22B", "Qwen3", 235e9, 22e9, None, None),
    ("Qwen/Qwen3-30B-A3B", "Qwen3 30B-A3B", "Qwen3", 30.5e9, 3.3e9, None, None),
    ("Qwen/Qwen3-32B", "Qwen3 32B", "Qwen3", 32e9, None, None, None),
    ("Qwen/Qwen3-14B", "Qwen3 14B", "Qwen3", 14e9, None, None, None),
    ("Qwen/Qwen3-8B", "Qwen3 8B", "Qwen3", 8e9, None, None, None),
    ("Qwen/Qwen3-4B", "Qwen3 4B", "Qwen3", 4e9, None, None, None),
    ("Qwen/Qwen3-1.7B", "Qwen3 1.7B", "Qwen3", 1.7e9, None, None, None),
    ("Qwen/Qwen3-0.6B", "Qwen3 0.6B", "Qwen3", 0.6e9, None, None, None),
    ("meta-llama/Llama-3.3-70B-Instruct", "Llama 3.3 70B Instruct", "Llama 3",
     70e9, None, None, None),
    ("meta-llama/Llama-3.2-11B-Vision-Instruct", "Llama 3.2 11B Vision Instruct",
     "Llama 3", 11e9, None, None, None),
    ("meta-llama/Llama-3.1-8B-Instruct", "Llama 3.1 8B Instruct", "Llama 3",
     8e9, None, None, None),
    ("meta-llama/Llama-3.2-3B-Instruct", "Llama 3.2 3B Instruct", "Llama 3",
     3e9, None, None, None),
    ("meta-llama/Llama-3.2-1B-Instruct", "Llama 3.2 1B Instruct", "Llama 3",
     1e9, None, None, None),
    ("mistralai/Mixtral-8x7B-Instruct-v0.1", "Mixtral 8x7B Instruct", "Mistral",
     46.7e9, 12.9e9, None, None),
    ("mistralai/Mistral-Nemo-Instruct-2407", "Mistral Nemo Instruct", "Mistral",
     12e9, None, None, None),
    ("mistralai/Mistral-7B-Instruct-v0.3", "Mistral 7B Instruct v0.3", "Mistral",
     7e9, None, None, None),
    ("google/gemma-3-27b-it", "Gemma 3 27B IT", "Gemma 3", 27e9, None, None, None),
    ("google/gemma-3-12b-it", "Gemma 3 12B IT", "Gemma 3", 12e9, None, None, None),
    ("google/gemma-3-4b-it", "Gemma 3 4B IT", "Gemma 3", 4e9, None, None, None),
    ("google/gemma-3-1b-it", "Gemma 3 1B IT", "Gemma 3", 1e9, None, None, None),
    ("microsoft/Phi-4", "Phi-4", "Phi", 14e9, None, None, None),
    ("microsoft/Phi-3.5-mini-instruct", "Phi-3.5 Mini Instruct", "Phi",
     3.8e9, None, None, None),
    ("deepseek-ai/DeepSeek-R1-Distill-Qwen-32B", "DeepSeek-R1 Distill Qwen 32B",
     "DeepSeek R1 distill", 32e9, None, None, None),
    ("deepseek-ai/DeepSeek-R1-Distill-Qwen-14B", "DeepSeek-R1 Distill Qwen 14B",
     "DeepSeek R1 distill", 14e9, None, None, None),
    ("deepseek-ai/DeepSeek-R1-Distill-Qwen-7B", "DeepSeek-R1 Distill Qwen 7B",
     "DeepSeek R1 distill", 7e9, None, None, None),
    ("deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B", "DeepSeek-R1 Distill Qwen 1.5B",
     "DeepSeek R1 distill", 1.5e9, None, None, None),
)
# Single source of truth for acquisition wiring: the curated catalog table
# above. Hugging Face search results carry the same wiring when a wired
# repository surfaces, so the frontend never hardcodes a second list.
_CATALOG_WIRING = {
    repo_id: wiring for repo_id, _name, _family, _total, _active, wiring, _note
    in CATALOG_MODELS if wiring
}


class HuggingFaceUnreachable(Exception):
    """Network evidence for the HuggingFace browser; never faked as empty."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _model_files_in(directory: Path):
    files = []
    try:
        for entry in os.scandir(directory):
            try:
                if not entry.is_file(follow_symlinks=True):
                    continue
                name = entry.name.lower()
                if name.endswith(MODEL_SUFFIXES):
                    files.append((entry.name, entry.stat(follow_symlinks=True).st_size))
            except OSError:
                continue
    except OSError:
        return None
    return files


def _format_for(files):
    for suffix, fmt in ((".gguf", "gguf"), (".safetensors", "safetensors"),
                        (".basalt", "basalt"), (".bin", "bin")):
        if any(name.lower().endswith(suffix) for name, _ in files):
            return fmt
    return None


def _item(name, fmt, path, root, label, size, files, note=None):
    return {"id": path, "name": name, "format": fmt, "path": path,
            "root": root, "root_label": label, "size_bytes": size,
            "files": files, "note": note}
def _scan_generic_root(root: Path, label: str):
    """Walk a directory tree for Basalt files and model-file sets. Bounded and
    symlink-safe: directories are never followed through symlinks."""
    items = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        depth = len(Path(dirpath).relative_to(root).parts)
        if depth >= MAX_SCAN_DEPTH:
            dirnames[:] = []
        dirnames.sort()
        current = Path(dirpath)
        for name in sorted(filenames):
            if len(items) >= MAX_ITEMS_PER_ROOT:
                return items, True
            if name.lower().endswith(".basalt"):
                path = current / name
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                items.append(_item(path.stem, "basalt", str(path),
                                   str(root), label, size, 1))
        if len(items) >= MAX_ITEMS_PER_ROOT:
            return items, True
        files = _model_files_in(current)
        if files:
            fmt = _format_for(files)
            if fmt in ("gguf", "safetensors", "bin"):
                items.append(_item(current.name, fmt, str(current), str(root), label,
                                   sum(size for _, size in files), len(files)))
    return items, len(items) >= MAX_ITEMS_PER_ROOT


def _scan_hf_cache_root(hub: Path, label: str):
    """models--org--name entries count only when a snapshot holds real model
    files; empty cache shells are not reported as installed models."""
    items = []
    if not hub.is_dir():
        return None
    for entry in sorted(hub.iterdir()):
        if not entry.name.startswith("models--"):
            continue
        parts = entry.name[len("models--"):].split("--", 1)
        if len(parts) != 2:
            continue
        snapshots = entry / "snapshots"
        if not snapshots.is_dir():
            continue
        revisions = total = count = 0
        fmt = None
        for revision in sorted(snapshots.iterdir()):
            if not revision.is_dir():
                continue
            files = _model_files_in(revision)
            if not files:
                continue
            revisions += 1
            total += sum(size for _, size in files)
            count += len(files)
            if fmt is None:
                fmt = _format_for(files)
        if count == 0:
            continue
        note = f"{revisions} snapshot revision(s)" if revisions > 1 else None
        items.append(_item(parts[0] + "/" + parts[1], fmt, str(entry),
                           str(hub), label, total, count, note))
    return items, False


def _scan_ollama_root(models: Path, label: str):
    items = []
    manifests = models / "manifests"
    if not manifests.is_dir():
        return None
    for path in sorted(manifests.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(manifests).parts
        if len(rel) < 3:
            continue
        size = None
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            layers = manifest.get("layers")
            if isinstance(layers, list):
                size = sum(int(layer.get("size") or 0)
                           for layer in layers if isinstance(layer, dict))
        except (OSError, ValueError, TypeError):
            pass
        items.append(_item("/".join(rel[1:-1]) + ":" + rel[-1], "ollama",
                           str(path), str(models), label, size, 1,
                           None if size is not None else "manifest size unavailable"))
    return items, False


def _scan_profile_records(profile_files, label: str):
    items = []
    scanned_dirs = set()
    for raw in profile_files:
        text = str(raw or "").strip()
        if not text:
            continue
        path = Path(text).expanduser()
        try:
            # A lone .basalt file is a model pack in itself; every other model
            # file lives inside a repository directory, so scan the parent.
            if path.is_file() and path.name.lower().endswith(".basalt"):
                size = path.stat().st_size
                items.append(_item(path.stem, "basalt", str(path),
                                   str(path.parent), label, size, 1))
                continue
            parent = path if path.is_dir() else path.parent
            if str(parent) in scanned_dirs or not parent.is_dir():
                continue
            scanned_dirs.add(str(parent))
            found, _ = _scan_generic_root(parent, label)
            items.extend(found[:MAX_ITEMS_PER_ROOT])
        except OSError:
            continue
    return items
def scan_model_inventory(*, roots, profile_model_files=(), max_items=MAX_ITEMS):
    """Scan the given roots plus runtime-profile record paths. Returns items,
    the per-root scan ledger, and the scan policy — never a guess."""
    items = []
    scanned_roots = []
    seen_item_ids = set()

    def _extend(new_items):
        added = 0
        for item in new_items:
            if item["id"] in seen_item_ids or len(items) >= max_items:
                continue
            seen_item_ids.add(item["id"])
            items.append(item)
            added += 1
        return added

    for root in roots:
        path = Path(str(root.get("path", ""))).expanduser()
        label = str(root.get("label", str(path)))
        if not path.is_dir():
            scanned_roots.append({"path": str(path), "label": label,
                                  "status": "missing", "found": 0,
                                  "note": "location not present on this host"})
            continue
        if (path / "manifests").is_dir():
            found, truncated = _scan_ollama_root(path, label)
        else:
            try:
                children = list(path.iterdir())
            except OSError:
                children = []
            if any(entry.name.startswith("models--") and entry.is_dir()
                   for entry in children):
                found, truncated = _scan_hf_cache_root(path, label)
            else:
                found, truncated = _scan_generic_root(path, label)
        added = _extend(found)
        note = "item cap reached; the listing may be incomplete" if truncated else None
        scanned_roots.append({"path": str(path), "label": label,
                              "status": "scanned", "found": added, "note": note})
    if profile_model_files:
        added = _extend(_scan_profile_records(profile_model_files,
                                              "Runtime profile record"))
    return {"items": items, "scanned_roots": scanned_roots,
            "generated_at": _now(), "scan_policy": SCAN_POLICY}


def default_inventory_roots(home=None, destination=DEFAULT_DESTINATION):
    """The standard inventory roots: acquisition destination, HF cache,
    Ollama. Shared by the inventory endpoint and any other surface that
    must see the same model files (e.g. configuration-runtime resolution)."""
    base = Path(home).expanduser() if home else Path.home()
    return [
        {"path": str(Path(destination).expanduser()),
         "label": "Evo acquisition destination"},
        {"path": str(base / ".cache" / "huggingface" / "hub"),
         "label": "Hugging Face cache"},
        {"path": str(base / ".ollama" / "models"),
         "label": "Ollama models"},
    ]


def runtime_profile_model_files(connection, lock):
    """Model files recorded by runtime profiles; [] when unavailable."""
    with lock:
        try:
            rows = connection.execute(
                "SELECT model_file FROM runtime_profiles"
                "WHERE model_file IS NOT NULL AND model_file != ''").fetchall()
        except sqlite3.Error:
            return []
    return [str(row[0]) for row in rows]


def _host_budget(hardware):
    sample = hardware if isinstance(hardware, dict) else {}
    vram_free_bytes = None
    total_mib = sample.get("gpu_memory_total_mib")
    used_mib = sample.get("gpu_memory_used_mib")
    if isinstance(total_mib, (int, float)) and isinstance(used_mib, (int, float)):
        vram_free_bytes = max(0, int(total_mib - used_mib)) * MIB
    ram_available = sample.get("ram_available_bytes")
    ram_available_bytes = ram_available if isinstance(ram_available, (int, float)) else None
    return {"vram_free_bytes": vram_free_bytes,
            "ram_available_bytes": ram_available_bytes,
            "gpu_name": sample.get("gpu_name"),
            "sampled_at": sample.get("sampled_at")}


def _fit_estimate(params_total, row, budget):
    estimate = {"basis": "weights_only_estimate", "q4_weight_bytes": None,
                "bf16_weight_bytes": None, "verdict": "unknown", "note": None}
    if not isinstance(params_total, (int, float)) or params_total <= 0:
        repo_id = str(row.get("id", "")).lower()
        tags = {str(tag).lower() for tag in (row.get("tags") or [])}
        if "gguf" in tags or repo_id.endswith("-gguf"):
            estimate["note"] = ("Parameter count is not published for this GGUF "
                                "repository; check the repository files for sizes.")
        else:
            estimate["note"] = "No published parameter count for this repository."
        return estimate
    q4 = int(params_total * Q4_BYTES_PER_PARAM)
    bf16 = int(params_total * BF16_BYTES_PER_PARAM)
    estimate["q4_weight_bytes"] = q4
    estimate["bf16_weight_bytes"] = bf16
    vram_free = budget.get("vram_free_bytes")
    ram_available = budget.get("ram_available_bytes")
    if vram_free is None and ram_available is None:
        estimate["note"] = "Host memory budget is unavailable; no verdict given."
        return estimate
    if vram_free is not None and q4 <= vram_free:
        estimate["verdict"] = "fits_vram"
    elif q4 <= (vram_free or 0) + (ram_available or 0):
        estimate["verdict"] = "fits_with_offload"
    else:
        estimate["verdict"] = "too_large"
    estimate["note"] = ("Estimate covers model weights only — KV cache, activations, "
                        "and runtime overhead are not included.")
    return estimate


def _urlopen_json(url, timeout=0):
    return urllib.request.urlopen(url, timeout=timeout)


def fetch_huggingface_search(query, *, limit=12, request_json=None, hardware=None):
    """Proxy the public HuggingFace models API. Failures are explicit."""
    query = str(query or "").strip()
    if not query:
        raise ValueError("A HuggingFace search needs a non-empty query")
    limit = max(1, min(int(limit), 30))
    opener = request_json or _urlopen_json
    params = urllib.parse.urlencode({
        "search": query, "limit": limit,
        # HF relevance order surfaces official repositories first; sorting by
        # downloads buries them under high-traffic GGUF mirrors that publish
        # no parameter counts, which would blind the fit estimate.
        "expand[]": ["safetensors", "downloads", "likes"],
    }, doseq=True)
    try:
        with opener(HF_MODELS_API + "?" + params, timeout=8) as response:
            payload = json.loads(response.read(2_000_000).decode("utf-8"))
    except Exception as exc:
        raise HuggingFaceUnreachable(
            "HuggingFace is unreachable from this Evo host; the browser reports "
            f"the failure instead of an empty list. ({exc})")
    if not isinstance(payload, list):
        raise HuggingFaceUnreachable(
            "HuggingFace returned an unexpected response shape; nothing was fabricated.")
    if hardware is None:
        from evo_experiments.monitor import sample_nvidia_smi
        try:
            hardware = sample_nvidia_smi()
        except Exception:
            hardware = {}
    budget = _host_budget(hardware)
    results = []
    for row in payload[:limit]:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        safetensors = row.get("safetensors")
        params_total = safetensors.get("total") if isinstance(safetensors, dict) else None
        results.append({
            "id": str(row["id"]),
            "downloads": row.get("downloads") if isinstance(row.get("downloads"), int) else None,
            "likes": row.get("likes") if isinstance(row.get("likes"), int) else None,
            "tags": [str(tag) for tag in (row.get("tags") or [])[:6] if isinstance(tag, str)],
            "params_total": int(params_total) if isinstance(params_total, (int, float)) else None,
            "fit_estimate": _fit_estimate(params_total, row, budget),
            "wiring": _CATALOG_WIRING.get(str(row["id"])),
        })
    return {"query": query, "limit": limit, "results": results,
            "hardware_budget": budget, "generated_at": _now()}


def build_model_catalog(*, hardware=None):
    """The curated acquisition catalog with weights-only fit estimates.

    Offline by design: no network call is made. Parameter counts are
    approximate model-card figures (labeled on every entry) and verdicts
    are conservative — a "too_large" verdict carries the SSD-streaming
    caveat instead of reading as final.
    """
    if hardware is None:
        from evo_experiments.monitor import sample_nvidia_smi
        try:
            hardware = sample_nvidia_smi()
        except Exception:
            hardware = {}
    budget = _host_budget(hardware)
    models = []
    for repo_id, name, family, params_total, params_active, wiring, note in CATALOG_MODELS:
        estimate = _fit_estimate(params_total, {"id": repo_id, "tags": []}, budget)
        if estimate["verdict"] == "too_large":
            estimate["note"] = (estimate["note"] + " " if estimate["note"] else "") \
                + CONSERVATIVE_FIT_NOTE
        models.append({
            "id": repo_id, "name": name, "family": family,
            "params_total": params_total, "params_active": params_active,
            "approximate_params": True,
            "fit_estimate": estimate, "wiring": wiring, "note": note,
        })
    return {"generated_at": _now(), "hardware_budget": budget,
            "estimate_basis": "weights_only_approximate_params", "models": models}

def _tcp_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def _identify_http(port):
    attempts = (
        ("/v1/models", "openai_compatible"),
        ("/api/tags", "ollama"),
        ("/props", "llama_cpp"),
    )
    for path, kind in attempts:
        url = f"http://127.0.0.1:{port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=1.5) as response:
                payload = json.loads(response.read(1_000_000).decode("utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        if kind == "openai_compatible":
            data = payload.get("data")
            if isinstance(data, list):
                ids = [str(item.get("id")) for item in data
                       if isinstance(item, dict) and item.get("id")]
                if ids:
                    return kind, ids
        elif kind == "ollama":
            models = payload.get("models")
            if isinstance(models, list):
                names = [str(item.get("name")) for item in models
                         if isinstance(item, dict) and item.get("name")]
                if names:
                    return kind, names
        elif kind == "llama_cpp":
            model_path = payload.get("model_path") or payload.get("model")
            if isinstance(model_path, str) and model_path:
                return kind, [Path(model_path).name]
    return None, []


def _probe_port(port):
    if not _tcp_open(port):
        return {"port": port, "state": "closed"}, None
    kind, model_ids = _identify_http(port)
    if kind is None:
        return {"port": port, "state": "open_unidentified"}, None
    server = {"endpoint": f"http://127.0.0.1:{port}", "port": port, "kind": kind,
              "model_ids": model_ids, "owned": False, "note": OWNERSHIP_NOTE}
    return {"port": port, "state": kind}, server


def probe_local_model_servers(*, ports=DEFAULT_PROBE_PORTS):
    port_list = [int(port) for port in ports]
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(port_list)))) as pool:
        results = list(pool.map(_probe_port, port_list))
    return {"servers": [result[1] for result in results if result[1] is not None],
            "probed": [result[0] for result in results],
            "probed_at": _now(),
            "ownership_note": OWNERSHIP_NOTE,
            "probe_policy": ("Read-only loopback HTTP identity probes on common model-API "
                             "ports; no process is attached to or signalled.")}


def build_model_browser_api(connection, lock, *, home=None,
                            default_destination=DEFAULT_DESTINATION,
                            probe_ports=None):
    router = APIRouter()
    ports = tuple(probe_ports) if probe_ports else DEFAULT_PROBE_PORTS

    @router.get("/api/v1/hardware/model-inventory")
    def model_inventory(destination: str = default_destination):
        return scan_model_inventory(
            roots=default_inventory_roots(home=home, destination=destination),
            profile_model_files=runtime_profile_model_files(connection, lock))

    @router.get("/api/v1/hardware/hf-search")
    def hf_search(q: str = "", limit: int = 12):
        try:
            return fetch_huggingface_search(q, limit=limit)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except HuggingFaceUnreachable as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @router.get("/api/v1/hardware/model-catalog")
    def model_catalog():
        return build_model_catalog()

    @router.get("/api/v1/hardware/local-model-servers")
    def local_model_servers():
        return probe_local_model_servers(ports=ports)

    return router