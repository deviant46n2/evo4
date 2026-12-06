"""Backend-neutral compatibility contracts and evidence-based recommendations.

This module separates upstream claims, static inspection, and exact-build runtime
validation. Unknown evidence never becomes a positive score.
"""
from __future__ import annotations

from typing import Any
import re


BACKEND_ADAPTERS = (
    {
        "backend_id": "llama.cpp",
        "display_name": "llama.cpp",
        "upstream_repository": "ggml-org/llama.cpp",
        "adapter_version": 1,
        "model_formats": ("gguf",),
        "architectures": ("qwen4",),
        "platforms": ("linux", "windows", "macos"),
        "machines": ("x86-64", "aarch64"),
        "runtime_contract": "openai_compatible_http",
        "launch_contract": "llama_server_cli",
        "capability_evidence_policy": "exact_build_required",
    },
    {
        "backend_id": "strata",
        "display_name": "Strata",
        "upstream_repository": "Niko1221/Strata",
        "adapter_version": 1,
        "engine_id": "strata",
        "engine_component_id": "strata-q4-lite",
        "shape": "q4_lite",
        "package_id": "strata-q4-lite",
        "model_formats": ("gguf",),
        "architectures": ("qwen4-35b-a3b",),
        "platforms": ("linux", "windows"),
        "machines": ("x86-64", "aarch64"),
        "runtime_contract": "openai_compatible_http",
        "launch_contract": "strata_server_cli_unverified",
        "health_endpoint": "/health",
        "chat_endpoint": "/v1/chat/completions",
        "capability_evidence_policy": "exact_engine_build_and_artifact_required",
    },
    {
        "backend_id": "basalt",
        "display_name": "Basalt",
        "upstream_repository": "jesdga95/basalt",
        "adapter_version": 1,
        "model_formats": ("basalt",),
        "architectures": ("qwen4exp",),
        "platforms": ("linux", "windows"),
        "machines": ("x86-64",),
        "gpu_architectures": ("sm_120",),
        "accelerator_runtime": "cuda13",
        "runtime_contract": "openai_compatible_http",
        "launch_contract": "basalt_serve_config_unverified",
        "health_endpoint": "/health",
        "chat_endpoint": "/v1/chat/completions",
        "model_repository": "jesdga/Qwen4-35B-A3B-Basalt",
        "model_package_extension": ".basalt",
        "capability_evidence_policy": "exact_engine_build_and_native_pack_required",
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
            "engine_component_id": adapter.get("engine_component_id"),
            "shape": adapter.get("shape"),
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



def _release_asset_candidates(adapter: dict[str, Any], releases: list[dict[str, Any]],
                              platform_name: str, machine_name: str) -> list[dict[str, Any]]:
    if adapter["backend_id"] == "basalt":
        if platform_name != "linux" or machine_name not in ("x86-64", "x86_64", "amd64"):
            return []
        candidates = []
        for release in releases:
            tag = release.get("tag")
            if tag != "v0.7.0":
                continue
            for asset in release.get("assets", []):
                if not isinstance(asset, dict) or asset.get("name") != "basalt-v0.7.0-linux-x64.tar.gz":
                    continue
                candidates.append({
                    "release_tag": tag,
                    "backend_asset": {
                        "asset_name": asset.get("name"),
                        "size_bytes": asset.get("size_bytes"),
                        "publisher_digest": asset.get("digest"),
                        "download_url": asset.get("download_url"),
                        "release_tag": tag,
                        "published_at": release.get("published_at"),
                        "backend_version": "0.7.0",
                        "platform": "linux-x86_64",
                        "cuda_variant": "cuda13",
                    },
                    "installability": (
                        "publisher_digest_available"
                        if isinstance(asset.get("digest"), str) and asset["digest"].startswith("sha256:")
                        else "publisher_digest_unavailable"
                    ),
                })
        return candidates
    if adapter["backend_id"] != "strata" or platform_name != "linux" or machine_name not in ("x86-64", "x86_64", "amd64"):
        return []
    engines: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []
    feeds: list[dict[str, Any]] = []
    for release in releases:
        tag = release.get("tag")
        published_at = release.get("published_at")
        if not isinstance(tag, str):
            continue
        for asset in release.get("assets", []):
            if not isinstance(asset, dict) or not isinstance(asset.get("name"), str):
                continue
            name = asset["name"]
            metadata = {
                "asset_name": name,
                "size_bytes": asset.get("size_bytes"),
                "publisher_digest": asset.get("digest"),
                "download_url": asset.get("download_url"),
                "release_tag": tag,
                "published_at": published_at,
            }
            engine_match = re.fullmatch(
                r"strata-q4-lite-(?P<version>\d+\.\d+\.\d+)-linux-x86_64-cuda-cuda(?P<cuda>12|13)\.tar\.gz",
                name,
            )
            control_match = re.fullmatch(
                r"strata-control-(?P<version>\d+\.\d+\.\d+(?:\.\d+)?)-linux-x86_64\.tar\.gz",
                name,
            )
            if engine_match:
                engines.append({
                    **metadata,
                    "engine_version": engine_match.group("version"),
                    "engine_package": "strata-q4-lite",
                    "engine_component_id": "strata-q4-lite",
                    "shape": "q4_lite",
                    "gguf_entrypoint": "strata",
                    "cuda_variant": "cuda" + engine_match.group("cuda"),
                })
            elif control_match:
                controls.append({**metadata, "control_version": control_match.group("version")})
            elif name == "strata-feed.json":
                feeds.append(metadata)
            elif name == "strata-feed.json.sig":
                feeds.append({**metadata, "is_signature": True})

    if not engines or not controls:
        return []
    controls.sort(key=lambda item: (item.get("published_at") or "", item["release_tag"]), reverse=True)
    feed_files = [item for item in feeds if not item.get("is_signature")]
    feed_signatures = [item for item in feeds if item.get("is_signature")]
    feed_files.sort(key=lambda item: (item.get("published_at") or "", item["release_tag"]), reverse=True)
    feed_signatures.sort(key=lambda item: (item.get("published_at") or "", item["release_tag"]), reverse=True)
    engines.sort(
        key=lambda item: (
            item["cuda_variant"] != "cuda13",
            item.get("published_at") or "",
            item["engine_version"],
        ),
        reverse=False,
    )
    engine = engines[0]
    control = controls[0]
    feed = feed_files[0] if feed_files else None
    signature = next(
        (item for item in feed_signatures if feed and item["release_tag"] == feed["release_tag"]),
        None,
    )
    complete = bool(feed and signature)
    return [{
        "release_tag": engine["release_tag"],
        "engine_asset": engine,
        "control_asset": control,
        "feed_asset": feed,
        "feed_signature_asset": signature,
        "installability": (
            "requires_signed_feed_content_and_component_manifest_verification"
            if complete else "signed_feed_bundle_missing"
        ),
    }]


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
    model_repository = _normalized(artifact.get("repository"))
    strata_source_supported = "unsloth" in model_repository or quantization.startswith("ud-")
    basalt_source_supported = model_repository == "jesdga/qwen4-35b-a3b-basalt"
    platform_name = _normalized(host.get("platform") or "linux")
    machine_name = _normalized(host.get("machine") or "x86_64")
    candidates: list[dict[str, Any]] = []

    for adapter in BACKEND_ADAPTERS:
        repository = adapter["upstream_repository"]
        releases = _release_for_adapter(backend_catalog, repository)
        release_assets = _release_asset_candidates(adapter, releases, platform_name, machine_name)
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
            reasons.append("Strata publishes a dedicated Qwen4 GGUF engine for Unsloth GGUF artifacts; this is upstream-declared support, not local proof")
            if not strata_source_supported:
                unknowns.append("The selected repository or quantization is not identified as an Unsloth GGUF artifact; exact Strata artifact compatibility is unverified")
            if any(item["installability"] == "requires_signed_feed_content_and_component_manifest_verification" for item in release_assets):
                reasons.append("A matching Linux x86_64 CUDA engine, Control runtime, and signed feed bundle is present; the GGUF engine entrypoint is strata")
            elif release_assets:
                reasons.append("A Linux x86_64 CUDA engine package is present, but its Control runtime or signed feed bundle is incomplete")
            unknowns.append("The Linux NVIDIA engine package was not run on a card in the upstream 0.2.26 release; local package and GPU inference validation are required")
            unknowns.append("The signed engine-component manifest and per-file hashes must be verified before installation")
        if adapter["backend_id"] == "basalt" and architecture == "qwen4exp" and model_format == "basalt":
            if basalt_source_supported:
                reasons.append("The selected native .basalt repository matches Basalt's documented Qwen4-35B-A3B package")
            else:
                unknowns.append("The native .basalt package is not identified as the official Qwen4-35B-A3B Basalt repository")
            if release_assets:
                reasons.append("The pinned Basalt v0.7.0 Linux x86-64 CUDA 13 release archive is listed upstream")
            else:
                unknowns.append("The pinned Basalt v0.7.0 Linux x86-64 release archive was not found in the retrieved catalog")
            unknowns.extend([
                "Basalt requires Blackwell sm_120, CUDA 13 runtime libraries, Linux x86-64 AVX2, glibc >=2.38, GLIBCXX_3.4.32, and Python >=3.12; exact host checks are pending",
                "Physical RAM/VRAM headroom, shipped expert-profile presence, and actual model fit have not been established",
                "No exact Basalt build has yet passed model-identity, GPU-attribution, and real-inference validation on this host",
            ])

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
            "release_assets": release_assets,
            "model_format": model_format or None,
            "architecture": architecture or None,
            "repository": model_repository or None,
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
        model_format == "basalt"
        and architecture == "qwen4exp"
        and basalt_source_supported
        and any(
            item["backend_id"] == "basalt"
            and item["status"] == "unknown"
            and any(bundle.get("release_tag") == "v0.7.0" for bundle in item.get("release_assets", []))
            for item in candidates
        )
    ):
        recommendation = {
            "backend_id": "basalt",
            "status": "preferred_validation_candidate",
            "reason": "The exact native Qwen4 .basalt artifact matches Basalt's documented v0.7.0 model path. Host ABI, resource fit, package integrity, and real inference still require validation; this does not authorize installation or activation.",
        }
        conclusion = "validation_candidate_identified"
    elif (
        artifact.get("format", "gguf") == "gguf"
        and architecture == "qwen4-35b-a3b"
        and strata_source_supported
        and any(
            item["backend_id"] == "strata"
            and item["status"] == "unknown"
            and any(
                bundle["installability"] == "requires_signed_feed_content_and_component_manifest_verification"
                for bundle in item.get("release_assets", [])
            )
            for item in candidates
        )
    ):
        recommendation = {
            "backend_id": "strata",
            "status": "preferred_validation_candidate",
            "reason": "The selected artifact is identified as Unsloth GGUF, and Strata publishes a dedicated Qwen4 GGUF engine. It is the strongest upstream-specific candidate to validate first, but this is not proof of compatibility on this machine and does not authorize installation or activation.",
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
            "repository": model_repository or None,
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
