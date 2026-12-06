"""Backend-neutral compatibility contracts and evidence-based recommendations.

This module separates upstream claims, static inspection, and exact-build runtime
validation. Unknown evidence never becomes a positive score.
"""
from __future__ import annotations

from typing import Any


BACKEND_ADAPTERS = (
    {
        "backend_id": "llama.cpp",
        "display_name": "llama.cpp",
        "upstream_repository": "ggml-org/llama.cpp",
        "adapter_version": 1,
        "model_formats": ("gguf",),
        "architectures": ("qwen4",),
        "platforms": ("linux", "windows", "macos"),
        "machines": ("x86_64", "aarch64"),
        "runtime_contract": "openai_compatible_http",
        "launch_contract": "llama_server_cli",
        "capability_evidence_policy": "exact_build_required",
    },
    {
        "backend_id": "strata",
        "display_name": "Strata",
        "upstream_repository": "Niko1221/Strata",
        "adapter_version": 1,
        "engine_id": "strata-q4-lite",
        "model_formats": ("gguf", "strata_pack"),
        "architectures": ("qwen4-35b-a3b",),
        "platforms": ("linux", "windows"),
        "machines": ("x86_64", "aarch64"),
        "runtime_contract": "openai_compatible_http",
        "launch_contract": "strata_engine_cli",
        "capability_evidence_policy": "exact_engine_build_and_artifact_required",
    },
)


def backend_adapter_registry() -> list[dict[str, Any]]:
    """Return serializable adapter descriptors without claiming local support."""
    return [
        {
            **adapter,
            "model_formats": list(adapter["model_formats"]),
            "architectures": list(adapter["architectures"]),
            "platforms": list(adapter["platforms"]),
            "machines": list(adapter["machines"]),
            "status": "adapter_defined",
            "local_compatibility": "unknown",
        }
        for adapter in BACKEND_ADAPTERS
    ]


def _normalized(value: Any) -> str:
    return value.strip().lower().replace("_", "-") if isinstance(value, str) else ""


def _release_for_adapter(catalog: list[dict[str, Any]], repository: str) -> list[dict[str, Any]]:
    for item in catalog:
        if item.get("repository") == repository and item.get("status") == "available":
            return [release for release in item.get("releases", []) if isinstance(release, dict)]
    return []


def assess_backend_compatibility(
    model_artifact: dict[str, Any],
    hardware: dict[str, Any],
    backend_catalog: list[dict[str, Any]],
    installed_backends: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assess candidates using explicit evidence; default to unknown, never guess.

    A release note or static binary token is useful evidence, but cannot establish
    that a particular build runs a particular artifact on this host. Only a
    successful runtime validation record bound to the exact model fingerprint
    and backend executable digest can produce supported.
    """
    artifact = model_artifact if isinstance(model_artifact, dict) else {}
    host = hardware if isinstance(hardware, dict) else {}
    installed = installed_backends if isinstance(installed_backends, list) else []
    model_format = _normalized(artifact.get("format") or "gguf")
    architecture = _normalized(artifact.get("architecture"))
    quantization = _normalized(artifact.get("quantization"))
    fingerprint = artifact.get("sha256") or artifact.get("artifact_fingerprint")
    platform_name = _normalized(host.get("platform") or "linux")
    machine_name = _normalized(host.get("machine") or "x86_64")
    candidates: list[dict[str, Any]] = []

    for adapter in BACKEND_ADAPTERS:
        repository = adapter["upstream_repository"]
        releases = _release_for_adapter(backend_catalog, repository)
        reasons: list[str] = []
        unknowns: list[str] = []
        hard_mismatches: list[str] = []
        if model_format not in adapter["model_formats"]:
            hard_mismatches.append(
                f"{adapter['display_name']} does not declare support for {model_format or 'unknown'} artifacts"
            )
        architecture_supported = architecture in adapter["architectures"]
        if adapter["backend_id"] == "llama.cpp" and architecture.startswith("qwen4"):
            architecture_supported = True
        if architecture and not architecture_supported:
            hard_mismatches.append(
                f"{adapter['display_name']} does not declare support for {architecture}"
            )
        if platform_name and platform_name not in adapter["platforms"]:
            hard_mismatches.append(
                f"{adapter['display_name']} has no declared adapter for {platform_name}"
            )
        if machine_name and machine_name not in adapter["machines"]:
            hard_mismatches.append(
                f"{adapter['display_name']} has no declared build target for {machine_name}"
            )
        if not architecture:
            unknowns.append("Model architecture has not been established from selected artifact metadata")
        if not quantization:
            unknowns.append("Exact GGUF quantization has not been established")
        if not fingerprint:
            unknowns.append("Exact artifact fingerprint is not available before acquisition")
        if not releases:
            unknowns.append("No current upstream release metadata was retrieved")
        else:
            reasons.append(f"Found {len(releases)} upstream release record(s) for {adapter['display_name']}")
        if adapter["backend_id"] == "strata" and architecture in ("qwen4", "qwen4-35b-a3b"):
            reasons.append("Strata publishes a dedicated Qwen4 GGUF engine; this is upstream-declared support, not local proof")
            unknowns.append("Exact Strata engine release, GGUF quantization, package contents, and Linux NVIDIA runtime behavior are not yet verified")
        if adapter["backend_id"] == "llama.cpp" and architecture in ("qwen4", "qwen4-35b-a3b"):
            reasons.append("Qwen4 support is documented upstream for llama.cpp; this does not validate the selected build")
            unknowns.append("Exact llama.cpp build capabilities and this artifact runtime behavior are not yet verified")

        runtime_matches = []
        for record in installed:
            if record.get("backend_id") != adapter["backend_id"]:
                continue
            validation = record.get("runtime_validation")
            if not isinstance(validation, dict) or validation.get("status") != "passed":
                continue
            if not fingerprint or validation.get("model_fingerprint") != fingerprint:
                continue
            if validation.get("model_identity_verified") is not True or validation.get("inference_status") != "passed":
                continue
            host_fingerprint = record.get("host_fingerprint")
            if not isinstance(host_fingerprint, str) or not host_fingerprint:
                continue
            if validation.get("host_fingerprint") != host_fingerprint:
                continue
            if host.get("gpu_name") and validation.get("gpu_attribution_status") != "verified":
                continue
            executable_sha = record.get("executable_sha256")
            if not isinstance(executable_sha, str) or len(executable_sha) != 64:
                continue
            if validation.get("executable_sha256") != executable_sha:
                continue
            runtime_matches.append(record)
        if runtime_matches:
            status = "supported"
            reasons.append("Successful runtime validation is bound to this exact model fingerprint and executable digest")
        elif hard_mismatches:
            status = "unsupported"
            reasons.extend(hard_mismatches)
        else:
            status = "unknown"
            if not reasons:
                reasons.append("No backend-specific compatibility evidence is available")
        candidates.append({
            "backend_id": adapter["backend_id"],
            "display_name": adapter["display_name"],
            "upstream_repository": repository,
            "adapter_version": adapter["adapter_version"],
            "status": status,
            "evidence_level": "exact_runtime_validation" if runtime_matches else ("upstream_declared" if releases else "unknown"),
            "release_count": len(releases),
            "model_format": model_format or None,
            "architecture": architecture or None,
            "quantization": quantization or None,
            "artifact_fingerprint": fingerprint,
            "reasons": reasons,
            "unknowns": unknowns,
            "installability": "not_assessed",
            "resource_estimate": {"status": "unknown", "vram_mib": None, "ram_mib": None},
            "approval_required": True,
        })

    supported = [item for item in candidates if item["status"] == "supported"]
    if len(supported) == 1:
        recommendation = {
            "backend_id": supported[0]["backend_id"],
            "status": "recommended",
            "reason": "It is the only candidate with successful runtime evidence for the exact artifact and executable build.",
        }
        conclusion = "supported_candidate_available"
    elif len(supported) > 1:
        recommendation = {
            "backend_id": None,
            "status": "comparison_required",
            "reason": "Multiple candidates passed exact-artifact runtime validation; measured workload evidence is required to rank them.",
        }
        conclusion = "multiple_supported_candidates"
    elif (
        artifact.get("format", "gguf") == "gguf"
        and architecture == "qwen4-35b-a3b"
        and any(
            item["backend_id"] == "strata"
            and item["status"] == "unknown"
            and item["release_count"] > 0
            for item in candidates
        )
    ):
        recommendation = {
            "backend_id": "strata",
            "status": "preferred_validation_candidate",
            "reason": "Strata publishes a dedicated Qwen4 GGUF engine. It is the strongest upstream-specific candidate to validate first, but this is not proof of compatibility on this machine and does not authorize installation or activation.",
        }
        conclusion = "validation_candidate_identified"
    else:
        recommendation = {
            "backend_id": None,
            "status": "no_verified_recommendation",
            "reason": "No candidate has exact-artifact runtime evidence. Upstream claims and static inspection are not sufficient to recommend installation or activation.",
        }
        conclusion = "not_yet_assessed"
    return {
        "schema_version": 1,
        "conclusion": conclusion,
        "recommendation": recommendation,
        "deployment_eligible": recommendation["status"] == "recommended",
        "candidates": candidates,
        "model_identity": {
            "format": model_format or None,
            "architecture": architecture or None,
            "quantization": quantization or None,
            "artifact_fingerprint": fingerprint,
        },
        "safety": {
            "downloads_performed": False,
            "installs_performed": False,
            "launches_performed": False,
            "provider_activation_performed": False,
        },
    }
