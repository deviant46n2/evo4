"""Evidence-graded, read-only deployment planning for discovered model/backend pairs."""

def _status(backend, capability):
    evidence = (backend.get("capabilities") or {}).get(capability, {})
    return evidence.get("status", "unknown") if isinstance(evidence, dict) else "unknown"


def build_deployment_plan(report, *, target_quantization="Q4_K_M"):
    """Build a conservative proposal; never infer runtime fit from static evidence."""
    report = report if isinstance(report, dict) else {}
    repositories = report.get("repositories") or []
    gguf_repo = next(
        (item for item in repositories
         if item.get("repository") == "ggml-org/Qwen4-35B-A3B-GGUF"),
        None,
    )
    matches = [
        item for item in report.get("quantization_sets", [])
        if item.get("repository") == "ggml-org/Qwen4-35B-A3B-GGUF"
        and item.get("quantization") == target_quantization
    ]
    artifact = matches[0] if len(matches) == 1 else None

    backend_assessments = []
    for backend in report.get("backends") or []:
        capabilities = {
            key: _status(backend, key)
            for key in (
                "qwen4_architecture", "ple_support", "moe_graph_support",
                "lazy_mode_flag", "cpu_moe_flag", "n_cpu_moe_flag",
                "moe_cache_flag", "gpu_layers_flag", "tensor_override_flag",
            )
        }
        required = (
            capabilities["qwen4_architecture"],
            capabilities["ple_support"],
            capabilities["moe_graph_support"],
        )
        if all(value == "static_evidence_found" for value in required):
            classification = "static_candidate_not_runtime_validated"
        elif any(value == "static_evidence_found" for value in required):
            classification = "partial_static_evidence"
        else:
            classification = "insufficient_static_evidence"
        backend_assessments.append({
            "path": backend.get("path"),
            "sha256": backend.get("sha256"),
            "build_id": (backend.get("elf") or {}).get("build_id"),
            "classification": classification,
            "capability_evidence": capabilities,
            "runtime_compatibility": "unknown",
            "limitation": (
                "Static strings and symbols do not prove model load, PLE/expert "
                "placement, or successful inference."
            ),
        })
    backend_assessments.sort(key=lambda item: (
        item["classification"] != "static_candidate_not_runtime_validated",
        item.get("path") or "",
    ))
    preferred = next(
        (item for item in backend_assessments
         if item["classification"] == "static_candidate_not_runtime_validated"),
        None,
    )

    artifact_status = (
        artifact.get("disk_assessment", "unknown")
        if artifact else "missing_or_ambiguous"
    )
    if artifact is None or not backend_assessments:
        decision = "blocked_incomplete_discovery"
    elif artifact_status != "disk_candidate":
        decision = "blocked_artifact_storage_not_confirmed"
    elif preferred is None:
        decision = "blocked_no_static_backend_candidate"
    else:
        decision = "candidate_identified_runtime_validation_required"

    hardware = report.get("hardware") or {}
    destination = report.get("destination") or {}
    total_vram = hardware.get("gpu_memory_total_mib")
    used_vram = hardware.get("gpu_memory_used_mib")
    valid_vram = (
        isinstance(total_vram, (int, float)) and not isinstance(total_vram, bool)
        and isinstance(used_vram, (int, float)) and not isinstance(used_vram, bool)
        and total_vram >= used_vram >= 0
    )
    free_vram = total_vram - used_vram if valid_vram else None

    return {
        "schema_version": 1,
        "generated_at": report.get("generated_at"),
        "mode": "read_only_deployment_planning",
        "target": {
            "model_repository": "Qwen/Qwen4-35B-A3B",
            "gguf_repository": "ggml-org/Qwen4-35B-A3B-GGUF",
            "model_revision": gguf_repo.get("revision") if isinstance(gguf_repo, dict) else None,
            "quantization": target_quantization,
            "artifact_status": artifact_status,
            "artifact": artifact,
        },
        "backend_assessments": backend_assessments,
        "preferred_static_candidate": preferred,
        "resource_snapshot": {
            "sampled_at": hardware.get("sampled_at"),
            "gpu_name": hardware.get("gpu_name"),
            "gpu_memory_total_mib": total_vram,
            "gpu_memory_used_mib": used_vram,
            "gpu_memory_free_mib": free_vram,
            "ram_total_bytes": hardware.get("ram_total_bytes"),
            "ram_available_bytes": hardware.get("ram_available_bytes"),
            "destination_free_bytes": destination.get("free_bytes"),
            "evidence": "observed_sample" if hardware.get("sampled_at") else "unknown",
        },
        "fit_assessment": {
            "artifact_storage": artifact_status,
            "resident_vram": "unknown",
            "resident_host_ram": "unknown",
            "ple_placement": "unknown",
            "expert_placement": "unknown",
            "kv_cache_capacity": "unknown",
            "usable_context": "unknown",
            "throughput": "unknown",
            "stability": "unknown",
            "reason": (
                "Artifact size and static backend evidence do not establish tensor "
                "placement, PLE residency, KV-cache demand, allocator overhead, "
                "or measured performance."
            ),
        },
        "proposal": {
            "status": decision,
            "backend": preferred,
            "quantization": target_quantization if artifact else None,
            "gpu_layer_count": None,
            "kv_cache_type": None,
            "context_length": None,
            "batch_size": None,
            "lazy_loading": (
                "candidate_control_present"
                if preferred and preferred["capability_evidence"]["lazy_mode_flag"] == "static_evidence_found"
                else "unknown"
            ),
            "expert_offload": (
                "candidate_control_present"
                if preferred and preferred["capability_evidence"]["cpu_moe_flag"] == "static_evidence_found"
                else "unknown"
            ),
            "values_not_selected_reason": (
                "No model-specific runtime measurements exist; Evo must not invent "
                "GPU layers, context, KV type, batch, or placement values."
            ),
        },
        "required_evidence_before_execution": [
            "Resolve the exact GGUF file list, pinned revision, shard completeness, sizes, and checksums.",
            "Verify backend source/build revision and complete dependency identity.",
            "Remeasure free VRAM, available RAM, swap pressure, and destination disk headroom immediately before execution planning.",
            "Derive conservative memory bounds for model tensors, PLE, expert cache, runtime buffers, and KV cache.",
            "Present exact backend, artifacts, destination, resource limits, launch parameters, timeout, and rollback plan for explicit approval.",
        ],
        "unknowns": [
            "Artifact-set completeness and the discrepancy between repository file totals and model-card storage estimates.",
            "Actual Qwen4 architecture and PLE compatibility in the selected backend build.",
            "Actual GPU/CPU expert placement, lazy-load behavior, and runtime memory allocation.",
            "KV-cache capacity, usable context, throughput, inference quality, and long-run stability.",
        ],
        "safety": {
            "downloads": False,
            "compiles": False,
            "installs": False,
            "activations": False,
            "model_launches": False,
            "existing_services_modified": False,
            "profiles_or_databases_modified": False,
            "destination_created": False,
        },
    }
