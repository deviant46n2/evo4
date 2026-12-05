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
    }


def build_configuration_candidates(profile, hardware_sample=None, *, trained_context_length=None,
                                   max_candidates=8):
    """Return a small one-factor-at-a-time candidate set for a saved llama.cpp profile."""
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

    baseline = estimate_runtime(profile, hardware_sample or {})
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "read_only_one_factor_at_a_time_candidates",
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
            "Candidates vary one known setting at a time; combinations and expert-offload controls are not generated.",
            "The resource estimate covers configured resident estimates and KV projection, not every backend buffer or allocator overhead.",
            "Every saved candidate and runtime launch requires separate user action and managed-runtime approval.",
        ],
    }
