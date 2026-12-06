import unittest

from evo_experiments.backend_compatibility import (
    assess_backend_compatibility,
    backend_adapter_registry,
)


class BackendCompatibilityContractTests(unittest.TestCase):
    def setUp(self):
        self.artifact = {
            "format": "gguf",
            "architecture": "qwen4-35b-a3b",
            "quantization": "UD-Q4_K_XL",
            "repository": "unsloth/Qwen4-35B-A3B-GGUF",
            "sha256": "a" * 64,
        }
        self.hardware = {"platform": "linux", "machine": "x86_64"}
        self.catalog = [
            {
                "repository": "ggml-org/llama.cpp",
                "status": "available",
                "releases": [{"tag": "b13000", "assets": []}],
            },
            {
                "repository": "Niko1221/Strata",
                "status": "available",
                "releases": [{
                    "tag": "v0.2.28",
                    "published_at": "2026-12-05T00:00:00Z",
                    "assets": [{
                        "name": "strata-control-0.1.75.0-linux-x86_64.tar.gz",
                        "size_bytes": 96526237,
                        "digest": "sha256:" + "e" * 64,
                        "download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.28/strata-control-0.1.75.0-linux-x86_64.tar.gz",
                    }, {
                        "name": "strata-feed.json",
                        "size_bytes": 58553,
                        "digest": "sha256:" + "f" * 64,
                        "download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.28/strata-feed.json",
                    }, {
                        "name": "strata-feed.json.sig",
                        "size_bytes": 151,
                        "digest": "sha256:" + "1" * 64,
                        "download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.28/strata-feed.json.sig",
                    }],
                }, {
                    "tag": "v0.2.26",
                    "published_at": "2026-12-04T00:00:00Z",
                    "assets": [{
                        "name": "strata-q4-lite-0.1.74-linux-x86_64-cuda-cuda13.tar.gz",
                        "size_bytes": 613187917,
                        "digest": "sha256:" + "d" * 64,
                        "download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.26/strata-q4-lite-0.1.74-linux-x86_64-cuda-cuda13.tar.gz",
                    }],
                }],
            },
            {
                "repository": "jesdga95/basalt",
                "status": "available",
                "releases": [{
                    "tag": "v0.7.0",
                    "published_at": "2026-12-05T00:00:00Z",
                    "assets": [{
                        "name": "basalt-v0.7.0-linux-x64.tar.gz",
                        "size_bytes": 123456789,
                        "digest": "sha256:" + "2" * 64,
                        "download_url": "https://github.com/jesdga95/basalt/releases/download/v0.7.0/basalt-v0.7.0-linux-x64.tar.gz",
                    }],
                }],
            },
        ]

    def test_registry_exposes_three_backend_neutral_adapters_without_claiming_support(self):
        registry = backend_adapter_registry()
        self.assertEqual({item["backend_id"] for item in registry}, {"llama.cpp", "strata", "basalt"})
        self.assertTrue(all(item["local_compatibility"] == "unknown" for item in registry))
        self.assertIn("gguf", next(item for item in registry if item["backend_id"] == "strata")["model_formats"])

    def test_upstream_release_metadata_does_not_become_local_compatibility(self):
        result = assess_backend_compatibility(self.artifact, self.hardware, self.catalog)
        self.assertEqual(result["conclusion"], "validation_candidate_identified")
        self.assertEqual(result["recommendation"]["status"], "preferred_validation_candidate")
        self.assertEqual(result["recommendation"]["backend_id"], "strata")
        self.assertFalse(result["deployment_eligible"])
        self.assertEqual({item["backend_id"]: item["status"] for item in result["candidates"]}, {"llama.cpp": "unknown", "strata": "unknown", "basalt": "unsupported"})
        self.assertTrue(all(item["evidence_level"] == "upstream_declared" for item in result["candidates"]))
        strata = next(item for item in result["candidates"] if item["backend_id"] == "strata")
        self.assertEqual(strata["release_assets"][0]["engine_asset"]["engine_version"], "0.1.74")
        self.assertEqual(result["model_identity"]["repository"], "unsloth/qwen4-35b-a3b-gguf")
        self.assertEqual(strata["release_assets"][0]["engine_asset"]["gguf_entrypoint"], "strata")
        self.assertEqual(strata["release_assets"][0]["engine_asset"]["engine_component_id"], "strata-q4-lite")
        self.assertEqual(strata["release_assets"][0]["engine_asset"]["shape"], "q4_lite")
        self.assertEqual(strata["release_assets"][0]["release_tag"], "v0.2.26")
        self.assertEqual(strata["release_assets"][0]["control_asset"]["control_version"], "0.1.75.0")
        self.assertEqual(strata["release_assets"][0]["control_asset"]["release_tag"], "v0.2.28")
        self.assertEqual(strata["release_assets"][0]["feed_asset"]["release_tag"], "v0.2.28")
        self.assertEqual(strata["release_assets"][0]["installability"], "requires_signed_feed_content_and_component_manifest_verification")
        self.assertFalse(result["safety"]["downloads_performed"])
        self.assertFalse(result["safety"]["provider_activation_performed"])

    def test_standard_qwen4_gguf_repository_is_not_assumed_to_be_strata_compatible(self):
        artifact = {
            **self.artifact,
            "repository": "Qwen/Qwen4-35B-A3B",
            "quantization": "Q4_K_M",
        }
        result = assess_backend_compatibility(artifact, self.hardware, self.catalog)
        self.assertEqual(result["recommendation"]["status"], "no_verified_recommendation")
        strata = next(item for item in result["candidates"] if item["backend_id"] == "strata")
        self.assertEqual(strata["status"], "unknown")
        self.assertTrue(any("not identified as an Unsloth GGUF" in item for item in strata["unknowns"]))

    def test_incomplete_strata_release_bundle_is_not_recommended(self):
        incomplete_catalog = [
            {
                "repository": "Niko1221/Strata",
                "status": "available",
                "releases": [{
                    "tag": "v0.2.26",
                    "assets": [{
                        "name": "strata-q4-lite-0.1.74-linux-x86_64-cuda-cuda13.tar.gz",
                        "size_bytes": 613187917,
                        "digest": "sha256:" + "d" * 64,
                        "download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.26/strata-q4-lite-0.1.74-linux-x86_64-cuda-cuda13.tar.gz",
                    }],
                }],
            },
        ]
        result = assess_backend_compatibility(self.artifact, self.hardware, incomplete_catalog)
        self.assertEqual(result["recommendation"]["status"], "no_verified_recommendation")
        self.assertFalse(result["deployment_eligible"])

    def test_non_gguf_artifact_is_explicitly_unsupported_by_both_initial_adapters(self):
        artifact = {**self.artifact, "format": "safetensors"}
        result = assess_backend_compatibility(artifact, self.hardware, self.catalog)
        self.assertEqual({item["status"] for item in result["candidates"]}, {"unsupported"})

    def test_official_native_qwen4_basalt_pack_selects_basalt_for_validation_only(self):
        artifact = {
            "format": "basalt",
            "architecture": "qwen4exp",
            "quantization": "nvfp4",
            "repository": "jesdga/Qwen4-35B-A3B-Basalt",
            "sha256": "c" * 64,
        }
        result = assess_backend_compatibility(artifact, self.hardware, self.catalog)
        self.assertEqual(result["recommendation"]["backend_id"], "basalt")
        self.assertEqual(result["recommendation"]["status"], "preferred_validation_candidate")
        self.assertFalse(result["deployment_eligible"])
        basalt = next(item for item in result["candidates"] if item["backend_id"] == "basalt")
        self.assertEqual(basalt["status"], "unknown")
        self.assertEqual(basalt["release_assets"][0]["release_tag"], "v0.7.0")
        self.assertEqual(basalt["release_assets"][0]["backend_asset"]["backend_version"], "0.7.0")
        self.assertTrue(any("glibc" in item for item in basalt["unknowns"]))
        self.assertTrue(any("Physical RAM/VRAM" in item for item in basalt["unknowns"]))
        self.assertFalse(result["safety"]["downloads_performed"])
        self.assertFalse(result["safety"]["launches_performed"])

    def test_basalt_is_not_recommended_for_gguf_or_unrelated_native_repositories(self):
        gguf_result = assess_backend_compatibility(self.artifact, self.hardware, self.catalog)
        self.assertNotEqual(gguf_result["recommendation"]["backend_id"], "basalt")
        artifact = {
            "format": "basalt",
            "architecture": "qwen4exp",
            "quantization": "nvfp4",
            "repository": "community/other-model",
            "sha256": "d" * 64,
        }
        result = assess_backend_compatibility(artifact, self.hardware, self.catalog)
        self.assertEqual(result["recommendation"]["status"], "no_verified_recommendation")
        basalt = next(item for item in result["candidates"] if item["backend_id"] == "basalt")
        self.assertEqual(basalt["status"], "unknown")
        self.assertTrue(any("official Qwen4-35B-A3B Basalt repository" in item for item in basalt["unknowns"]))

    def test_exact_model_and_executable_bound_runtime_validation_can_support_candidate(self):
        executable_sha = "b" * 64
        installed = [{
            "backend_id": "strata",
            "executable_sha256": executable_sha,
            "host_fingerprint": "host-v1",
            "runtime_validation": {
                "status": "passed",
                "model_fingerprint": self.artifact["sha256"],
                "model_identity_verified": True,
                "inference_status": "passed",
                "host_fingerprint": "host-v1",
                "executable_sha256": executable_sha,
            },
        }]
        result = assess_backend_compatibility(
            self.artifact, self.hardware, self.catalog, installed_backends=installed
        )
        statuses = {item["backend_id"]: item["status"] for item in result["candidates"]}
        self.assertEqual(statuses, {"llama.cpp": "unknown", "strata": "supported", "basalt": "unsupported"})
        self.assertEqual(result["recommendation"]["backend_id"], "strata")
        self.assertEqual(result["recommendation"]["status"], "recommended")

    def test_runtime_validation_for_different_artifact_does_not_transfer(self):
        executable_sha = "b" * 64
        installed = [{
            "backend_id": "strata",
            "executable_sha256": executable_sha,
            "host_fingerprint": "host-v1",
            "runtime_validation": {
                "status": "passed",
                "model_fingerprint": "c" * 64,
                "model_identity_verified": True,
                "inference_status": "passed",
                "host_fingerprint": "host-v1",
                "executable_sha256": executable_sha,
            },
        }]
        result = assess_backend_compatibility(
            self.artifact, self.hardware, self.catalog, installed_backends=installed
        )
        self.assertEqual({item["backend_id"]: item["status"] for item in result["candidates"]}, {"llama.cpp": "unknown", "strata": "unknown", "basalt": "unsupported"})


if __name__ == "__main__":
    unittest.main()
