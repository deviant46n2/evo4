"""Read-only, bounded runtime configuration candidate generation.

Candidates are hypotheses derived from an existing saved profile. This module
never edits profiles, launches runtimes, or treats static estimates as proof.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json

from .intelligence import estimate_runtime


def _positive_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _replace_option(arguments, aliases, canonical, value):
    """Replace every spelling of one value-taking option without shell parsing."""
    output = []
    index = 0
    while index < len(arguments):
        token = arguments[index]
        if token in aliases:
            if index + 1 >= len(arguments) or arguments[index + 1].startswith("-"):
                raise ValueError("Profile contains an incomplete runtime option: " + token)
            index += 2
            continue
        if any(token.startswith(alias + "=") for alias in aliases):
            index += 1
            continue
        output.append(token)
        index += 1
    output.extend((canonical, str(value)))
    return output


def _set_flag(arguments, flag, enabled):
    output = [
        token for token in arguments
        if token != flag and not token.startswith(flag + "=")
    ]
    if enabled:
        output.append(flag)
    return output


def _set_moe_offload(arguments, layers):
    """Replace mutually exclusive llama.cpp CPU-MoE placement options."""
    output = []
    index = 0
    while index < len(arguments):
        token = arguments[index]
        if token in ("--cpu-moe", "-cmoe"):
            index += 1
            continue
        if token in ("--n-cpu-moe", "-ncmoe"):
            if index + 1 >= len(arguments) or arguments[index + 1].startswith("-"):
                raise ValueError("Profile contains an incomplete runtime option: " + token)
            index += 2
            continue
        if token.startswith("--n-cpu-moe=") or token.startswith("-ncmoe="):
            index += 1
            continue
        output.append(token)
        index += 1
    if layers == "all":
        output.append("--cpu-moe")
    elif _positive_int(layers):
        output.extend(("--n-cpu-moe", str(layers)))
    else:
        raise ValueError("CPU-MoE layer count must be a positive integer or 'all'")
    return output


def _apply_candidate_overrides(arguments, overrides):
    """Apply a bounded set of independent candidate dimensions to an argv list."""
    output = list(arguments)
    if "context_size" in overrides:
        output = _replace_option(output, ("--ctx-size", "-c"), "--ctx-size", overrides["context_size"])
    if "kv_cache_k" in overrides:
        output = _replace_option(output, ("--cache-type-k",), "--cache-type-k", overrides["kv_cache_k"])
    if "kv_cache_v" in overrides:
        output = _replace_option(output, ("--cache-type-v",), "--cache-type-v", overrides["kv_cache_v"])
    if "kv_cache_placement" in overrides:
        output = _set_flag(output, "--no-kv-offload", overrides["kv_cache_placement"] == "host")
    if "batch_size" in overrides:
        output = _replace_option(output, ("--batch-size", "-b"), "--batch-size", overrides["batch_size"])
    if "ubatch_size" in overrides:
        output = _replace_option(output, ("--ubatch-size",), "--ubatch-size", overrides["ubatch_size"])
    if "gpu_layers" in overrides:
        output = _replace_option(output, ("--n-gpu-layers", "-ngl"), "--n-gpu-layers", overrides["gpu_layers"])
    if "cpu_moe_layers" in overrides:
        output = _set_moe_offload(output, overrides["cpu_moe_layers"])
    return output


def _profile_arguments(profile):
    value = profile.get("allowed_arguments")
    if value is None:
        try:
            value = json.loads(profile.get("allowed_arguments_json") or "[]")
        except (TypeError, ValueError) as exc:
            raise ValueError("Saved profile arguments are invalid JSON") from exc
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError("Saved profile arguments must be a list of strings")
    return list(value)


def _candidate(profile, sample, name, kind, overrides, arguments, assumptions):
    candidate_profile = dict(profile)
    candidate_profile.update(overrides)
    candidate_profile["allowed_arguments"] = list(arguments)
    candidate_profile.pop("allowed_arguments_json", None)
    candidate_profile.pop("id", None)
    candidate_profile.pop("created_at", None)
    candidate_profile.pop("updated_at", None)
    suffix = " · " + name
    base_name = str(profile.get("name") or "Runtime profile")[:max(1, 100 - len(suffix))]
    candidate_profile["name"] = base_name + suffix
    estimate = estimate_runtime(candidate_profile, sample or {})
    identity = {
        "name": name, "kind": kind, "overrides": overrides,
        "allowed_arguments": arguments,
    }
    fingerprint = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    return {
        "id": fingerprint[:16],
        "name": name,
        "kind": kind,
        "profile": candidate_profile,
        "estimate": estimate,
        "assumptions": assumptions,
        "approval_required_before_save_or_execution": True,
        "execution_performed": False,
        "overrides": dict(overrides),
    }


def build_configuration_candidates(profile, hardware_sample=None, *, trained_context_length=None,
                                   model_metadata=None, max_candidates=12):
    """Return bounded one-factor and pairwise candidates for a saved llama.cpp profile."""
    if isinstance(max_candidates, bool) or not isinstance(max_candidates, int):
        raise ValueError("Candidate limit must be an integer")
    max_candidates = min(max(max_candidates, 1), 12)
    profile = dict(profile or {})
    if profile.get("runtime") != "llama.cpp":
        return {
            "schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": "read_only_candidate_planning", "profile_id": profile.get("id"),
            "baseline": estimate_runtime(profile, hardware_sample or {}),
            "candidates": [], "unknowns": ["Candidate generation currently supports llama.cpp profiles only."],
            "safety": {"profile_modified": False, "runtime_launched": False},
        }
    arguments = _profile_arguments(profile)
    candidates = []
    unknowns = []

    def add(name, kind, overrides, argv, assumptions):
        if len(candidates) >= max_candidates:
            return
        candidates.append(_candidate(
            profile, hardware_sample or {}, name, kind, overrides, argv, assumptions,
        ))

    context = profile.get("context_size")
    if _positive_int(context):
        lower = max(1024, context // 2)
        if _positive_int(trained_context_length):
            lower = min(lower, trained_context_length)
        if lower < context:
            try:
                argv = _replace_option(arguments, ("--ctx-size", "-c"), "--ctx-size", lower)
                add("context-" + str(lower), "context", {"context_size": lower}, argv,
                    ["Halves the saved context size; this is a lower-memory hypothesis, not a throughput guarantee."])
            except ValueError as exc:
                unknowns.append(str(exc))
        if _positive_int(trained_context_length) and context < trained_context_length:
            higher = min(context * 2, trained_context_length)
            if higher > context:
                try:
                    argv = _replace_option(arguments, ("--ctx-size", "-c"), "--ctx-size", higher)
                    add("context-" + str(higher), "context", {"context_size": higher}, argv,
                        ["Doubles saved context without exceeding the inspected GGUF trained-context metadata."])
                except ValueError as exc:
                    unknowns.append(str(exc))
        if not _positive_int(trained_context_length):
            unknowns.append("Trained context metadata is unavailable; verify model limits before executing context candidates.")
    else:
        unknowns.append("Context candidates unavailable: the saved profile has no positive context size.")

    current_k = str(profile.get("kv_cache_k") or "").strip().lower()
    current_v = str(profile.get("kv_cache_v") or "").strip().lower()
    for cache_type in ("q8_0", "q4_0"):
        if len(candidates) >= max_candidates:
            break
        if (current_k, current_v) == (cache_type, cache_type):
            continue
        try:
            argv = _replace_option(arguments, ("--cache-type-k",), "--cache-type-k", cache_type)
            argv = _replace_option(argv, ("--cache-type-v",), "--cache-type-v", cache_type)
            add("kv-" + cache_type, "kv_cache",
                {"kv_cache_k": cache_type, "kv_cache_v": cache_type}, argv,
                ["Uses the known GGML " + cache_type.upper() + " block layout in the KV estimate.",
                 "Backend support and model quality/performance effects still require runtime verification."])
        except ValueError as exc:
            unknowns.append(str(exc))

    placement = profile.get("kv_cache_placement", "gpu")
    if len(candidates) < max_candidates and placement in ("gpu", "host"):
        alternate = "host" if placement == "gpu" else "gpu"
        argv = _set_flag(arguments, "--no-kv-offload", alternate == "host")
        add("kv-placement-" + alternate, "kv_placement",
            {"kv_cache_placement": alternate}, argv,
            ["Changes KV-cache placement only; host placement requires --no-kv-offload.",
             "Resource admission and actual placement must be verified by the managed runtime."])

    batch = profile.get("batch_size")
    if _positive_int(batch):
        lower = max(1, batch // 2)
        if lower < batch and len(candidates) < max_candidates:
            ubatch = profile.get("ubatch_size")
            new_ubatch = min(ubatch, lower) if _positive_int(ubatch) else None
            overrides = {"batch_size": lower}
            argv = _replace_option(arguments, ("--batch-size", "-b"), "--batch-size", lower)
            if new_ubatch is not None:
                overrides["ubatch_size"] = new_ubatch
                argv = _replace_option(argv, ("--ubatch-size",), "--ubatch-size", new_ubatch)
            add("batch-" + str(lower), "batch", overrides, argv,
                ["Reduces batch demand; throughput may also decrease."])
        higher = min(batch * 2, 2048)
        if higher > batch and len(candidates) < max_candidates:
            overrides = {"batch_size": higher}
            argv = _replace_option(arguments, ("--batch-size", "-b"), "--batch-size", higher)
            ubatch = profile.get("ubatch_size")
            if _positive_int(ubatch):
                new_ubatch = min(ubatch * 2, higher)
                overrides["ubatch_size"] = new_ubatch
                argv = _replace_option(argv, ("--ubatch-size",), "--ubatch-size", new_ubatch)
            add("batch-" + str(higher), "batch", overrides, argv,
                ["Increases batch demand; the estimate does not model all backend workspace allocations."])
    else:
        unknowns.append("Batch candidates unavailable: the saved profile has no positive batch size.")

    gpu_layers = profile.get("gpu_layers")
    try:
        numeric_gpu_layers = int(gpu_layers) if str(gpu_layers).strip() else None
    except (TypeError, ValueError):
        numeric_gpu_layers = None
    if (numeric_gpu_layers is not None and numeric_gpu_layers > 1
            and len(candidates) < max_candidates):
        lower_layers = max(1, numeric_gpu_layers // 2)
        argv = _replace_option(
            arguments, ("--n-gpu-layers", "-ngl"), "--n-gpu-layers", lower_layers,
        )
        add("gpu-layers-" + str(lower_layers), "gpu_layers",
            {"gpu_layers": str(lower_layers)}, argv,
            ["Reduces GPU layer offload; model-specific layer placement and throughput require measurement."])

    # CPU-MoE placement is proposed only when the inspected GGUF explicitly
    # declares expert_count. The flags are upstream llama.cpp controls; the
    # installed binary must still be probed and tested before execution.
    metadata = model_metadata if isinstance(model_metadata, dict) else {}
    expert_count = metadata.get("expert_count")
    model_layers = metadata.get("layers") or profile.get("layers")
    if _positive_int(expert_count) and _positive_int(model_layers):
        existing_all = any(token in ("--cpu-moe", "-cmoe") for token in arguments)
        existing_partial = None
        for index, token in enumerate(arguments[:-1]):
            if token in ("--n-cpu-moe", "-ncmoe"):
                try:
                    existing_partial = int(arguments[index + 1])
                except ValueError:
                    existing_partial = None
        partial_layers = max(1, (model_layers + 1) // 2)
        try:
            if (not existing_all and existing_partial != partial_layers
                    and len(candidates) < max_candidates):
                argv = _set_moe_offload(arguments, partial_layers)
                add("cpu-moe-first-" + str(partial_layers), "expert_offload",
                    {"cpu_moe_layers": partial_layers}, argv,
                    ["Keeps MoE expert weights for the first " + str(partial_layers) + " model layers in host RAM using llama.cpp --n-cpu-moe.",
                     "GGUF metadata confirms an MoE expert count; actual backend support and host-memory cost remain unverified."])
            if not existing_all and len(candidates) < max_candidates:
                argv = _set_moe_offload(arguments, "all")
                add("cpu-moe-all", "expert_offload", {"cpu_moe_layers": "all"}, argv,
                    ["Keeps all MoE expert weights in host RAM using llama.cpp --cpu-moe.",
                     "This can reduce VRAM demand while increasing host-RAM use and CPU transfer/compute cost; measure before retaining."])
        except ValueError as exc:
            unknowns.append(str(exc))
    elif expert_count is None:
        unknowns.append("Expert-offload candidates unavailable: GGUF expert_count metadata is absent or unrecognized.")
    else:
        unknowns.append("Expert-offload candidates unavailable: MoE expert count or layer count is not a positive integer.")

    # Preserve one-factor candidates first, then add a fixed, deterministic
    # pairwise set. No higher-order Cartesian sweep is attempted.
    by_name = {item["name"]: item for item in candidates}
    moe_candidate = next(
        (item["name"] for item in candidates if item["kind"] == "expert_offload"),
        None,
    )
    combinations = []
    if moe_candidate:
        combinations.append((moe_candidate, "kv-q8_0"))
    combinations.extend([
        ("context-4096", "kv-q8_0"),
        ("context-4096", "kv-placement-host"),
        ("batch-256", "gpu-layers-15"),
        ("kv-q8_0", "gpu-layers-15"),
    ])
    for left_name, right_name in combinations:
        if len(candidates) >= max_candidates:
            break
        left, right = by_name.get(left_name), by_name.get(right_name)
        if left is None or right is None or left["kind"] == right["kind"]:
            continue
        overrides = dict(left["overrides"])
        if set(overrides).intersection(right["overrides"]):
            continue
        overrides.update(right["overrides"])
        name = left_name + "+" + right_name
        argv = _apply_candidate_overrides(arguments, overrides)
        add(
            name, "combined", overrides, argv,
            list(left["assumptions"]) + list(right["assumptions"]) + [
                "This pairwise hypothesis changes two independent settings; it is not evidence of optimality."
            ],
        )

    baseline = estimate_runtime(profile, hardware_sample or {})
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "read_only_bounded_one_factor_and_pairwise_candidates",
        "profile_id": profile.get("id"),
        "baseline": baseline,
        "candidates": candidates,
        "unknowns": unknowns,
        "safety": {
            "profile_modified": False,
            "runtime_launched": False,
            "downloads_performed": False,
            "candidate_values_are_estimates_not_guarantees": True,
        },
        "limitations": [
            "Candidates include a small fixed set of pairwise combinations; higher-order interactions are not generated.",
            "CPU-MoE candidates are emitted only when GGUF expert metadata is present. The installed backend's support for --cpu-moe/--n-cpu-moe must be verified before execution.",
            "The resource estimate covers configured resident estimates and KV projection, not every backend buffer or allocator overhead.",
            "Every saved candidate and runtime launch requires separate user action and managed-runtime approval.",
        ],
    }
