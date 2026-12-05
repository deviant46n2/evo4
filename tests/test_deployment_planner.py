import unittest
from evo_experiments.deployment_planner import build_deployment_plan

class DeploymentPlannerTests(unittest.TestCase):
    def report(self):
        return {
            "generated_at": "2026-12-04T20:00:00+00:00",
            "repositories": [{"repository": "ggml-org/Qwen4-35B-A3B-GGUF", "revision": "pinned-revision"}],
            "quantization_sets": [{
                "repository": "ggml-org/Qwen4-35B-A3B-GGUF", "revision": "pinned-revision",
                "quantization": "Q4_K_M", "total_size_bytes": 32_000_000_000,
                "disk_assessment": "disk_candidate", "set_completeness": "unknown", "shard_count": 3,
            }],
            "destination": {"free_bytes": 100_000_000_000},
            "hardware": {
                "sampled_at": "2026-12-04T20:00:00+00:00", "gpu_name": "RTX test",
                "gpu_memory_total_mib": 16_000, "gpu_memory_used_mib": 2_000,
                "ram_total_bytes": 32_000_000_000, "ram_available_bytes": 18_000_000_000,
            },
            "backends": [{
                "path": "/opt/llama/llama-server", "sha256": "abc", "elf": {"build_id": "build"},
                "capabilities": {
                    key: {"status": "static_evidence_found"}
                    for key in (
                        "qwen4_architecture", "ple_support", "moe_graph_support", "lazy_mode_flag",
                        "cpu_moe_flag", "n_cpu_moe_flag", "moe_cache_flag", "gpu_layers_flag",
                        "tensor_override_flag",
                    )
                },
            }],
        }

    def test_identifies_static_candidate_but_keeps_runtime_fit_unknown(self):
        plan = build_deployment_plan(self.report())
        self.assertEqual(plan["proposal"]["status"], "candidate_identified_runtime_validation_required")
        self.assertEqual(plan["preferred_static_candidate"]["classification"], "static_candidate_not_runtime_validated")
        self.assertEqual(plan["fit_assessment"]["resident_vram"], "unknown")
        self.assertEqual(plan["fit_assessment"]["ple_placement"], "unknown")
        self.assertEqual(plan["fit_assessment"]["kv_cache_capacity"], "unknown")
        self.assertEqual(plan["resource_snapshot"]["gpu_memory_free_mib"], 14_000)

    def test_partial_static_evidence_is_not_selected(self):
        report = self.report()
        report["backends"][0]["capabilities"]["ple_support"]["status"] = "unknown"
        plan = build_deployment_plan(report)
        self.assertEqual(plan["proposal"]["status"], "blocked_no_static_backend_candidate")
        self.assertIsNone(plan["preferred_static_candidate"])

    def test_storage_failure_blocks_candidate(self):
        report = self.report()
        report["quantization_sets"][0]["disk_assessment"] = "insufficient_headroom"
        plan = build_deployment_plan(report)
        self.assertEqual(plan["proposal"]["status"], "blocked_artifact_storage_not_confirmed")

    def test_missing_quantization_blocks_candidate(self):
        report = self.report()
        report["quantization_sets"] = []
        plan = build_deployment_plan(report)
        self.assertEqual(plan["target"]["artifact_status"], "missing_or_ambiguous")
        self.assertEqual(plan["proposal"]["status"], "blocked_incomplete_discovery")

    def test_never_invents_unmeasured_launch_parameters(self):
        plan = build_deployment_plan(self.report())
        for field in ("gpu_layer_count", "kv_cache_type", "context_length", "batch_size"):
            self.assertIsNone(plan["proposal"][field])
        self.assertFalse(any(plan["safety"].values()))

    def test_missing_hardware_telemetry_remains_unknown(self):
        report = self.report()
        report["hardware"] = {}
        plan = build_deployment_plan(report)
        self.assertIsNone(plan["resource_snapshot"]["gpu_memory_free_mib"])
        self.assertEqual(plan["resource_snapshot"]["evidence"], "unknown")

if __name__ == "__main__":
    unittest.main()
