"""Conservative automatic runtime fitting from measured GGUF tensor metadata."""
from __future__ import annotations

import math
from pathlib import Path

from .intelligence import compute_placement_estimates, kv_cache_estimate_for_profile

MIB = 1024 * 1024
GPU_RESERVE_MIB = 1536
RAM_RESERVE_MIB = 4096
WEIGHT_OVERHEAD = 1.25
RUNTIME_RAM_OVERHEAD_MIB = 2048
DEFAULT_CONTEXT_SIZE = 4096
DEFAULT_BATCH_SIZE = 128
DEFAULT_UBATCH_SIZE = 128
MOE_CACHE_MIB = 4096


def _static_found(evidence, key):
    value = evidence.get(key)
    return isinstance(value, dict) and value.get("status") == "static_evidence_found"


def _capability(capabilities, key):
    return capabilities.get(key) is True


def _help_text(evidence):
    probe = evidence.get("help_probe")
    if not isinstance(probe, dict):
        return ""
    return str(probe.get("stdout") or "") + "\n" + str(probe.get("stderr") or "")


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def build_auto_runtime_profile(
    gguf_info,
    backend_evidence,
    hardware_sample,
    *,
    model_file,
    executable_path,
    model_name,
    port,
):
    """Return a bounded first-launch profile or an evidence-based blocker.

    Weight estimates are derived from GGUF tensor payload metadata. MoE expert
    weights are kept off the GPU and capped by llama.cpp's explicit MiB cache
    option; this is only offered when the installed binary exposes matching
    runtime flags and compiled Qwen4/MoE evidence.
    """
    limitations = [
        "This is a preflight estimate, not a measured load result.",
        "Evo must still launch the model and receive a successful HTTP readiness response.",
        "A successful readiness response is not a quality or long-context benchmark.",
    ]
    if not isinstance(gguf_info, dict) or not isinstance(backend_evidence, dict):
        return {"status": "blocked", "reason": "Model or backend evidence is missing", "limitations": limitations}
    if backend_evidence.get("status") != "verified":
        return {"status": "blocked", "reason": "The backend did not pass its bounded capability probe", "limitations": limitations}
    model_path = Path(model_file)
    executable = Path(executable_path)
    if not model_path.is_absolute() or not model_path.is_file() or not executable.is_absolute() or not executable.is_file():
        return {"status": "blocked", "reason": "The verified model or backend file is no longer available", "limitations": limitations}
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        return {"status": "blocked", "reason": "A valid local readiness port is required", "limitations": limitations}

    required_metadata = ("layers", "kv_heads", "head_dim", "tensor_payload_bytes", "shared_tensor_payload_bytes")
    if any(not isinstance(gguf_info.get(key), int) or gguf_info.get(key) <= 0 for key in required_metadata):
        return {"status": "blocked", "reason": "The GGUF header does not contain complete weight and KV-cache dimensions", "limitations": limitations}
    layers = gguf_info["layers"]
    if layers > 512 or gguf_info["kv_heads"] > 4096 or gguf_info["head_dim"] > 32768:
        return {"status": "blocked", "reason": "GGUF dimensions exceed Evo's bounded automatic-fitting limits", "limitations": limitations}
    layer_payloads = gguf_info.get("layer_payloads")
    if (not isinstance(layer_payloads, list) or len(layer_payloads) != layers
            or gguf_info.get("layer_payloads_complete") is not True
            or gguf_info.get("tensor_payload_complete") is not True):
        return {"status": "blocked", "reason": "Per-layer GGUF tensor sizes are incomplete; Evo cannot safely estimate placement", "limitations": limitations}
    normalized_layers = []
    for item in layer_payloads:
        if not isinstance(item, dict) or item.get("payload_complete") is not True:
            return {"status": "blocked", "reason": "A transformer layer has unknown tensor sizes", "limitations": limitations}
        non_expert = item.get("non_expert_payload_bytes")
        expert = item.get("expert_payload_bytes")
        if (type(non_expert) is not int or type(expert) is not int
                or non_expert < 0 or expert < 0
                or non_expert + expert > (1 << 63) - 1):
            return {"status": "blocked", "reason": "Per-layer tensor payloads are not measurable", "limitations": limitations}
        normalized_layers.append((non_expert, expert))

    capabilities = backend_evidence.get("capabilities") if isinstance(backend_evidence.get("capabilities"), dict) else {}
    static = backend_evidence.get("static_evidence") if isinstance(backend_evidence.get("static_evidence"), dict) else {}
    help_text = _help_text(backend_evidence)
    for flag in ("gpu_layer_offload", "context_size", "model_path", "host", "port", "batch_size", "ubatch_size"):
        if not _capability(capabilities, flag):
            return {"status": "blocked", "reason": f"The backend does not expose the required {flag.replace('_', ' ')} option", "limitations": limitations}

    architecture = str(gguf_info.get("architecture") or "").casefold()
    expert_count = gguf_info.get("expert_count") or 0
    expert_used_count = gguf_info.get("expert_used_count") or 0
    has_experts = expert_count > 0 or gguf_info.get("expert_tensor_payload_bytes", 0) > 0
    expert_cache_mib = 0
    if has_experts:
        if "qwen4" not in architecture:
            return {"status": "blocked", "reason": "This MoE architecture is not yet covered by Evo's automatic placement policy", "limitations": limitations}
        if (not isinstance(expert_count, int) or expert_count <= 0
                or not isinstance(expert_used_count, int) or not 1 <= expert_used_count <= expert_count
                or not isinstance(gguf_info.get("expert_tensor_payload_bytes"), int)):
            return {"status": "blocked", "reason": "The model's expert topology or tensor sizes are incomplete", "limitations": limitations}
        for key in (
            "qwen4_architecture", "moe_graph_support", "ple_support",
            "cpu_moe_flag", "lazy_mode_flag", "moe_cache_flag",
        ):
            if not _static_found(static, key):
                return {"status": "blocked", "reason": f"The installed backend has no static evidence for {key.replace('_', ' ')}", "limitations": limitations}
        for key in ("expert_offload", "lazy_mode", "moe_cache"):
            if not _capability(capabilities, key):
                return {"status": "blocked", "reason": f"The backend does not expose the required {key.replace('_', ' ')} control", "limitations": limitations}
        cache_matches = static.get("moe_cache_flag", {}).get("matches", [])
        cache_unit_verified = any(
            isinstance(item, dict) and item.get("token") == "LLAMA_ARG_MOE_CACHE_MIB"
            for item in cache_matches
        )
        if "--moe-cache" not in help_text or not cache_unit_verified:
            # Static evidence is required to establish that the CLI cache value is MiB.
            return {"status": "blocked", "reason": "The backend's MoE cache unit could not be verified", "limitations": limitations}
        expert_cache_mib = MOE_CACHE_MIB
        limitations.append("MoE expert residency is bounded by the backend's 4096 MiB lazy cache; actual expert paging behavior must be measured on this machine.")

    sample = hardware_sample if isinstance(hardware_sample, dict) else {}
    gpu_total = sample.get("gpu_memory_total_mib")
    gpu_used = sample.get("gpu_memory_used_mib")
    gpu_free = max(0.0, float(gpu_total) - float(gpu_used)) if _number(gpu_total) and _number(gpu_used) and gpu_total >= gpu_used else 0.0
    ram_bytes = sample.get("ram_available_bytes")
    ram_available = float(ram_bytes) / MIB if _number(ram_bytes) else 0.0
    if ram_available <= RAM_RESERVE_MIB:
        return {"status": "blocked", "reason": "Available system RAM is too close to the desktop safety reserve", "limitations": limitations}
    gpu_available = sample.get("gpu_available") is True and gpu_free > GPU_RESERVE_MIB
    require_gpu = has_experts and "qwen4" in architecture
    if require_gpu and not gpu_available:
        return {"status": "blocked", "reason": "Qwen4 MoE deployment requires verified free NVIDIA GPU headroom; CPU-only fallback is not accepted for this target", "limitations": limitations}
    shared_mib = gguf_info["shared_tensor_payload_bytes"] / MIB
    base_arguments = [
        "--model", str(model_path.resolve()),
        "--host", "127.0.0.1",
        "--port", str(port),
        "--ctx-size", str(DEFAULT_CONTEXT_SIZE),
        "--batch-size", str(DEFAULT_BATCH_SIZE),
        "--ubatch-size", str(DEFAULT_UBATCH_SIZE),
    ]
    if has_experts:
        base_arguments.extend(["--cpu-moe", "--lazy-mode", "--moe-cache", str(expert_cache_mib)])

    candidates = []
    for gpu_layers in range(layers if gpu_available else 0, -1, -1):
        if require_gpu and gpu_layers == 0:
            continue
        gpu_weights = sum(value[0] for value in normalized_layers[layers - gpu_layers:]) if gpu_layers else 0
        host_layer_weights = sum(value[0] for value in normalized_layers[:layers - gpu_layers]) if gpu_layers < layers else 0
        resident_vram = math.ceil((gpu_weights / MIB) * WEIGHT_OVERHEAD) if gpu_weights else 0
        estimated_ram = math.ceil(
            ((host_layer_weights / MIB) + shared_mib) * WEIGHT_OVERHEAD
            + expert_cache_mib + RUNTIME_RAM_OVERHEAD_MIB
        )
        placement = "gpu" if gpu_layers > 0 else "host"
        if placement == "host" and not _capability(capabilities, "host_kv_cache"):
            continue
        if gpu_layers > 0 and sample.get("gpu_available") is True:
            if not _static_found(static, "cuda_backend_library"):
                continue
        profile = {
            "name": f"Evo auto · {model_name[:72]}",
            "model": str(model_name)[:200],
            "model_file": str(model_path.resolve()),
            "runtime": "llama.cpp",
            "executable_path": str(executable.resolve()),
            "allowed_arguments": base_arguments + ["--n-gpu-layers", str(gpu_layers)] + (
                ["--no-kv-offload"] if placement == "host" else []
            ),
            "context_size": DEFAULT_CONTEXT_SIZE,
            "layers": layers,
            "kv_heads": gguf_info["kv_heads"],
            "head_dim": gguf_info["head_dim"],
            "key_bytes": 2,
            "value_bytes": 2,
            "resident_vram_mib": resident_vram,
            "estimated_ram_mib": estimated_ram,
            "estimated_cpu_cores": 8,
            "readiness_probe_port": port,
            "kv_cache_placement": placement,
            "gpu_layers": str(gpu_layers),
            "kv_cache_k": "f16",
            "kv_cache_v": "f16",
            "batch_size": DEFAULT_BATCH_SIZE,
            "ubatch_size": DEFAULT_UBATCH_SIZE,
            "notes": (
                "Automatically generated from pinned GGUF tensor metadata and a bounded backend probe. "
                f"Weight overhead={WEIGHT_OVERHEAD:.2f}; host runtime reserve={RUNTIME_RAM_OVERHEAD_MIB} MiB; "
                f"MoE cache={expert_cache_mib} MiB. Validate with an actual model load and inference."
            ),
        }
        placement_estimates = compute_placement_estimates(profile)
        if placement_estimates.get("estimated_vram_mib") is None or placement_estimates.get("estimated_ram_mib") is None:
            continue
        if (placement_estimates["estimated_vram_mib"] <= max(0.0, gpu_free - GPU_RESERVE_MIB)
                and placement_estimates["estimated_ram_mib"] <= max(0.0, ram_available - RAM_RESERVE_MIB)):
            candidates.append((gpu_layers, profile, placement_estimates))
    if not candidates:
        return {
            "status": "blocked",
            "reason": "No automatic placement candidate fits the current VRAM and RAM budgets with Evo's desktop reserves.",
            "hardware_budget": {
                "free_vram_mib": round(gpu_free, 1),
                "available_ram_mib": round(ram_available, 1),
                "vram_reserve_mib": GPU_RESERVE_MIB,
                "ram_reserve_mib": RAM_RESERVE_MIB,
            },
            "limitations": limitations,
        }
    gpu_layers, profile, estimates = candidates[0]
    return {
        "status": "candidate_ready",
        "profile": profile,
        "selected": {
            "gpu_layers": gpu_layers,
            "context_size": DEFAULT_CONTEXT_SIZE,
            "kv_cache_placement": profile["kv_cache_placement"],
            "moe_cache_mib": expert_cache_mib,
        },
        "estimates": {
            "estimated_vram_mib": round(estimates["estimated_vram_mib"], 1),
            "estimated_ram_mib": round(estimates["estimated_ram_mib"], 1),
            "kv_cache_mib": round(estimates["gpu_kv_demand_mib"] + estimates["host_kv_demand_mib"], 1),
        },
        "hardware_budget": {
            "free_vram_mib": round(gpu_free, 1),
            "available_ram_mib": round(ram_available, 1),
            "vram_reserve_mib": GPU_RESERVE_MIB,
            "ram_reserve_mib": RAM_RESERVE_MIB,
        },
        "limitations": limitations,
    }
