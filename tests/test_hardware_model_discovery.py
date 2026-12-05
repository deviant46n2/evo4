import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

from evo_experiments.model_discovery import (
    assess_artifact, assess_artifact_set, build_backend_release_catalog, build_discovery_report,
    fetch_backend_release_catalog, fetch_repository_metadata, inspect_backend_executables,
    inspect_destination, search_gguf_repositories, _parse_readelf_metadata, _scan_static_tokens,
)


class ModelDiscoveryTests(unittest.TestCase):
    def test_search_returns_bounded_public_gguf_model_cards(self):
        calls = []
        payload = [
            {"id": "community/model-gguf", "downloads": 1200, "likes": 8,
             "lastModified": "2026-12-01T00:00:00Z", "tags": ["gguf", "text-generation"]},
            {"id": "../escape", "downloads": 9},
            {"id": "private/model", "private": True, "tags": ["gguf"]},
        ]
        result = search_gguf_repositories(
            "qwen", limit=12, request_json=lambda url: calls.append(url) or payload,
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["models"][0]["repository"], "community/model-gguf")
        self.assertEqual(result["models"][0]["downloads"], 1200)
        self.assertIn("filter=gguf", calls[0])
        self.assertIn("search=qwen", calls[0])
        self.assertFalse(result["artifacts_downloaded"])

    def test_search_rejects_unbounded_or_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, "query"):
            search_gguf_repositories("x" * 161, request_json=lambda url: [])
        with self.assertRaisesRegex(ValueError, "limit"):
            search_gguf_repositories("qwen", limit=51, request_json=lambda url: [])

    def test_repository_metadata_extracts_exact_revision_sizes_and_lfs_identity(self):
        payload = {
            "sha": "abc123", "cardData": {"license": "apache-2.0"},
            "siblings": [
                {"rfilename": "model-Q4_K_M.gguf", "size": 36000000000,
                 "lfs": {"sha256": "deadbeef", "size": 36000000000}},
                {"rfilename": "README.md", "size": 100},
            ],
        }
        result = fetch_repository_metadata(
            "owner/model", request_json=lambda url: (payload, None)
        )
        self.assertEqual(result["revision"], "abc123")
        self.assertEqual(result["license"], "apache-2.0")
        self.assertEqual(result["artifacts"][0]["size_bytes"], 36000000000)
        self.assertEqual(result["artifacts"][0]["lfs_sha256"], "deadbeef")

    def test_repository_metadata_returns_none_when_lfs_sha256_is_missing(self):
        payload = {"sha": "abc", "siblings": [
            {"rfilename": "model.gguf", "size": 100, "lfs": {}},
            {"rfilename": "other.gguf", "size": 100},
        ]}
        result = fetch_repository_metadata(
            "owner/model", request_json=lambda url: (payload, None)
        )
        self.assertIsNone(result["artifacts"][0]["lfs_sha256"])
        self.assertIsNone(result["artifacts"][1]["lfs_sha256"])

    def test_repository_metadata_passes_malformed_lfs_sha256_through_for_manifest_validation(self):
        payload = {"sha": "abc", "siblings": [
            {"rfilename": "model.gguf", "size": 100, "lfs": {"sha256": "not-hex"}},
        ]}
        result = fetch_repository_metadata(
            "owner/model", request_json=lambda url: (payload, None)
        )
        self.assertEqual(result["artifacts"][0]["lfs_sha256"], "not-hex")

    def test_lfs_size_is_used_when_top_level_size_is_missing(self):
        payload = {"sha": "abc", "siblings": [
            {"rfilename": "model.gguf", "lfs": {"oid": "sha256:abc", "size": 1234}},
        ]}
        result = fetch_repository_metadata(
            "owner/model", request_json=lambda url: (payload, None)
        )
        self.assertEqual(result["artifacts"][0]["size_bytes"], 1234)
        self.assertEqual(result["artifacts"][0]["lfs_size_bytes"], 1234)

    def test_rejects_malformed_repository_and_sibling_metadata(self):
        with self.assertRaises(ValueError):
            fetch_repository_metadata("../escape", request_json=lambda url: ({}, None))
        with self.assertRaisesRegex(ValueError, "siblings"):
            fetch_repository_metadata("owner/model", request_json=lambda url: ({"siblings": None}, None))

    def test_pagination_is_bounded_and_requires_huggingface_host(self):
        first = {"sha": "abc", "siblings": []}
        second = {"siblings": [{"rfilename": "part.gguf", "size": 123}]}
        calls = []
        def fetch(url):
            calls.append(url)
            return (first, "https://huggingface.co/api/models/owner/model?page=2") if len(calls) == 1 else (second, None)
        result = fetch_repository_metadata("owner/model", request_json=fetch)
        self.assertEqual(result["metadata_pages"], 2)
        self.assertEqual(len(result["artifacts"]), 1)

        def escaped(url):
            return first, "https://attacker.invalid/metadata"
        with self.assertRaisesRegex(ValueError, "escaped"):
            fetch_repository_metadata("owner/model", request_json=escaped)

    def test_quantization_set_uses_combined_shard_sizes_and_fails_closed(self):
        artifacts = [
            {"path": "Qwen4-Q4_K_M-00001-of-00002.gguf", "size_bytes": 60},
            {"path": "Qwen4-Q4_K_M-00002-of-00002.gguf", "size_bytes": 50},
        ]
        result = assess_artifact_set(artifacts, {"free_bytes": 120}, reserve_bytes=20)
        self.assertEqual(result["quantization"], "Q4_K_M")
        self.assertEqual(result["shard_count"], 2)
        self.assertEqual(result["total_size_bytes"], 110)
        self.assertEqual(result["disk_assessment"], "insufficient_headroom")
        missing = assess_artifact_set(
            [artifacts[0], {"path": artifacts[1]["path"], "size_bytes": None}],
            {"free_bytes": 1000},
        )
        self.assertEqual(missing["disk_assessment"], "unknown")
        self.assertIsNone(missing["total_size_bytes"])

    def test_missing_size_stays_unknown(self):
        candidate = assess_artifact({"path": "model.gguf", "size_bytes": None},
                                    {"free_bytes": 100 * 1024**3})
        self.assertEqual(candidate["disk_assessment"], "unknown")
        self.assertEqual(candidate["memory_assessment"], "unknown")

    def test_disk_reserve_is_enforced_and_destination_is_not_created(self):
        with tempfile.TemporaryDirectory() as root:
            destination = Path(root) / "new" / "models"
            result = inspect_destination(destination)
            self.assertFalse(destination.exists())
            self.assertEqual(result["probe_path"], root)
        candidate = assess_artifact(
            {"path": "model.gguf", "size_bytes": 90},
            {"free_bytes": 100}, reserve_bytes=20,
        )
        self.assertEqual(candidate["disk_assessment"], "insufficient_headroom")

    def test_unknown_disk_telemetry_fails_closed(self):
        result = assess_artifact({"path": "model.gguf", "size_bytes": 10},
                                 {"free_bytes": None})
        self.assertEqual(result["disk_assessment"], "unknown")

    def test_missing_remote_repositories_are_reported_not_hidden(self):
        def fail(url):
            raise TimeoutError("network timeout")
        result = build_discovery_report(
            destination_path="/definitely/not/present/evo/models",
            repositories=("owner/model",), request_json=fail,
            hardware_sample={},
        )
        self.assertEqual(result["repositories"][0]["status"], "unavailable")
        self.assertEqual(result["hardware"]["evidence"], "unknown")
        self.assertFalse(result["mutations_performed"])
        self.assertEqual(result["candidates"], [])


    def test_readelf_metadata_parser_extracts_identity_and_dynamic_dependencies(self):
        output = """
  Class:                             ELF64
  Type:                              DYN (Position-Independent Executable file)
  Machine:                           Advanced Micro Devices X86-64
  Build ID:                          abcdef123456
 0x0000000000000001 (NEEDED)          Shared library: [libllama.so.0]
 0x000000000000000e (SONAME)          Library soname: [libllama.so.0]
 0x000000000000001d (RUNPATH)         Library runpath: [$ORIGIN]
"""
        parsed = _parse_readelf_metadata(output)
        self.assertEqual(parsed["elf_class"], "ELF64")
        self.assertEqual(parsed["elf_type"], "DYN")
        self.assertEqual(parsed["machine"], "Advanced Micro Devices X86-64")
        self.assertEqual(parsed["build_id"], "abcdef123456")
        self.assertEqual(parsed["needed"], ["libllama.so.0"])
        self.assertEqual(parsed["soname"], "libllama.so.0")
        self.assertEqual(parsed["runpath"], "$ORIGIN")

    def test_static_binary_scanner_finds_capability_tokens_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "libllama-common.so"
            path.write_bytes(b"prefix\\x00LLAMA_ARG_CPU_MOE\\x00LLAMA_ARG_LAZY_MODE\\x00")
            result = _scan_static_tokens(path)
        self.assertEqual(result["status"], "scanned")
        capabilities = {item["capability"] for item in result["matches"]}
        self.assertIn("cpu_moe_flag", capabilities)
        self.assertIn("lazy_mode_flag", capabilities)

    def test_static_binary_scanner_preserves_unknown_when_size_limited(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.so"
            path.write_bytes(b"qwen4exp")
            result = _scan_static_tokens(path, max_bytes=2)
        self.assertEqual(result["status"], "size_limited")
        self.assertEqual(result["matches"], [])


    def test_backend_inventory_maps_adjacent_dependencies_and_static_feature_evidence(self):
        readelf_output = """
  Class:                             ELF64
  Type:                              DYN (Position-Independent Executable file)
  Machine:                           Advanced Micro Devices X86-64
  Build ID:                          abcdef123456
 0x0000000000000001 (NEEDED)          Shared library: [libllama.so.0]
"""
        library_output = """
  Class:                             ELF64
  Type:                              DYN (Shared object file)
  Machine:                           Advanced Micro Devices X86-64
  Build ID:                          fedcba654321
 0x000000000000000e (SONAME)          Library soname: [libllama.so.0]
"""
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "llama-server"
            library = Path(directory) / "libllama.so.0.9.0"
            executable.write_bytes(b"ELF executable")
            executable.chmod(0o755)
            library.write_bytes(b"qwen4exp qwen4exp_ple LLAMA_ARG_CPU_MOE")
            calls = []

            def fake_readelf(args, **kwargs):
                calls.append(args)
                output = library_output if args[-1] == str(library) else readelf_output
                return SimpleNamespace(returncode=0, stdout=output, stderr="")

            with patch("evo_experiments.model_discovery.shutil.which", return_value="/usr/bin/readelf"):
                with patch("evo_experiments.model_discovery.subprocess.run", side_effect=fake_readelf):
                    records = inspect_backend_executables([str(executable)])

        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["elf"]["build_id"], "abcdef123456")
        self.assertEqual(record["direct_dependencies"][0]["status"], "resolved_adjacent")
        self.assertEqual(record["direct_dependencies"][0]["local_path"], str(library))
        self.assertEqual(record["capabilities"]["qwen4_architecture"]["status"], "static_evidence_found")
        self.assertEqual(record["capabilities"]["ple_support"]["status"], "static_evidence_found")
        self.assertEqual(record["capabilities"]["cpu_moe_flag"]["status"], "static_evidence_found")
        self.assertTrue(calls)
        self.assertTrue(all(call[0] == "/usr/bin/readelf" for call in calls))

    def test_unknown_backend_capabilities_are_not_inferred_from_file_presence(self):
        records = inspect_backend_executables(candidates=[])
        self.assertEqual(records, [])
        report = build_discovery_report(
            repositories=(), backend_repositories=(), backend_candidates=[], hardware_sample={},
            destination_path="/tmp",
        )
        self.assertEqual(report["backends"], [])
        self.assertFalse(report["safety"]["model_launches"])


    def test_backend_release_catalog_reports_pinned_upstream_metadata_without_downloads(self):
        releases = [{
            "tag_name": "b12144",
            "name": "llama.cpp b12144",
            "html_url": "https://github.com/ggml-org/llama.cpp/releases/tag/b12144",
            "published_at": "2026-11-01T00:00:00Z",
            "prerelease": False,
            "draft": False,
            "target_commitish": "main",
            "assets": [{
                "name": "llama-b12144-bin-ubuntu-x64.zip",
                "size": 12345,
                "digest": "sha256:" + "a" * 64,
                "browser_download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b12144/llama.zip",
            }],
        }]
        calls = []
        result = fetch_backend_release_catalog(
            request_json=lambda url: calls.append(url) or releases
        )
        self.assertEqual(len(calls), 1)
        self.assertIn("/repos/ggml-org/llama.cpp/releases", calls[0])
        release = result["releases"][0]
        self.assertEqual(release["tag"], "b12144")
        self.assertEqual(release["assets"][0]["size_bytes"], 12345)
        self.assertEqual(release["assets"][0]["digest"], "sha256:" + "a" * 64)
        self.assertEqual(release["local_compatibility"], "unknown")
        self.assertEqual(result["evidence"], "upstream_declared")

    def test_backend_catalog_rejects_untrusted_upstream_and_filters_asset_urls(self):
        with self.assertRaisesRegex(ValueError, "allowlist"):
            fetch_backend_release_catalog("attacker/llama.cpp", request_json=lambda url: [])
        releases = [{
            "tag_name": "b1",
            "html_url": "https://github.com/ggml-org/llama.cpp/releases/tag/b1",
            "assets": [{
                "name": "payload.zip", "size": 10,
                "browser_download_url": "https://attacker.invalid/payload.zip",
                "digest": "sha256:not-a-valid-digest",
            }],
        }]
        result = fetch_backend_release_catalog(request_json=lambda url: releases)
        self.assertIsNone(result["releases"][0]["assets"][0]["download_url"])
        self.assertIsNone(result["releases"][0]["assets"][0]["digest"])

    def test_backend_catalog_failures_are_reported_as_unknown(self):
        def fail(url):
            raise TimeoutError("upstream unavailable")
        result = build_backend_release_catalog(request_json=fail)
        self.assertEqual(result[0]["status"], "unavailable")
        self.assertEqual(result[0]["evidence"], "unknown")
        self.assertEqual(result[0]["releases"], [])

    def test_non_gguf_model_formats_are_reported_as_unsupported(self):
        payload = {"sha": "rev1", "siblings": [
            {"rfilename": "model.safetensors", "size": 1000},
            {"rfilename": "config.json", "size": 100},
        ]}
        report = build_discovery_report(
            destination_path="/tmp", repositories=("owner/model",),
            request_json=lambda url: (payload, None), backend_candidates=[],
        )
        self.assertEqual(report["candidates"], [])
        self.assertEqual(len(report["unsupported_model_artifacts"]), 1)
        self.assertEqual(report["unsupported_model_artifacts"][0]["format"], "safetensors")

    def test_auxiliary_gguf_artifacts_are_excluded_from_model_quantization_sets(self):
        payload = {"sha": "rev1", "siblings": [
            {"rfilename": "Qwen4-Q8_0-00001-of-00003.gguf", "size": 100},
            {"rfilename": "Qwen4-Q8_0-00002-of-00003.gguf", "size": 110},
            {"rfilename": "Qwen4-Q8_0-00003-of-00003.gguf", "size": 120},
            {"rfilename": "mmproj-Qwen4-Q8_0.gguf", "size": 30},
            {"rfilename": "mtp-Qwen4-Q4_0.gguf", "size": 40},
        ]}
        with tempfile.TemporaryDirectory() as root:
            report = build_discovery_report(
                destination_path=root, repositories=("owner/model",),
                request_json=lambda url: (payload, None), backend_candidates=[],
                disk_reserve_bytes=0,
            )
        sets = {item["quantization"]: item for item in report["quantization_sets"]}
        self.assertEqual(sets["Q8_0"]["shard_count"], 3)
        self.assertEqual(sets["Q8_0"]["total_size_bytes"], 330)
        self.assertEqual(
            {item["role"] for item in report["auxiliary_gguf_artifacts"]},
            {"multimodal_projection", "multi_token_prediction"},
        )
        self.assertEqual(len(report["auxiliary_gguf_artifacts"]), 2)
        roles_by_path = {item["path"]: item["role"] for item in report["candidates"]}
        self.assertEqual(roles_by_path["mmproj-Qwen4-Q8_0.gguf"], "multimodal_projection")
        self.assertEqual(roles_by_path["mtp-Qwen4-Q4_0.gguf"], "multi_token_prediction")

    def test_repository_artifact_candidates_do_not_claim_runtime_or_memory_fit(self):
        payload = {
            "sha": "rev1", "siblings": [
                {"rfilename": "q4.gguf", "size": 50, "lfs": {"oid": "sha256:abc"}},
                {"rfilename": "readme.md", "size": 1},
            ],
        }
        with tempfile.TemporaryDirectory() as root:
            report = build_discovery_report(
                destination_path=root, repositories=("owner/model",),
                request_json=lambda url: (payload, None), backend_candidates=[],
                disk_reserve_bytes=0,
                hardware_sample={"sampled_at": "now", "gpu_memory_total_mib": 16000},
            )
        self.assertEqual(len(report["candidates"]), 1)
        self.assertEqual(report["candidates"][0]["disk_assessment"], "disk_candidate")
        self.assertEqual(report["candidates"][0]["memory_assessment"], "unknown")
        self.assertEqual(report["candidates"][0]["runtime_compatibility"], "unknown")


if __name__ == "__main__":
    unittest.main()
