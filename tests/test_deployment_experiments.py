import json
import unittest

from evo_experiments.deployment_experiments import build_configuration_candidates


class DeploymentExperimentCandidateTests(unittest.TestCase):
    def profile(self):
        return {
            "id": "profile-1", "name": "Qwen4 test", "runtime": "llama.cpp",
            "model": "Qwen4", "model_file": "/models/qwen4.gguf",
            "model_file_bytes": 1_000_000_000,
            "context_size": 8192, "layers": 40, "kv_heads": 8, "head_dim": 128,
            "key_bytes": 2, "value_bytes": 2,
            "resident_vram_mib": 6000, "estimated_ram_mib": 8000,
            "gpu_layers": "30", "kv_cache_k": "f16", "kv_cache_v": "f16",
            "kv_cache_placement": "gpu", "batch_size": 512, "ubatch_size": 128,
            "allowed_arguments_json": json.dumps([
                "--model", "/models/qwen4.gguf", "--port", "19001",
                "--ctx-size", "8192", "--n-gpu-layers", "30",
                "--cache-type-k", "f16", "--cache-type-v", "f16",
                "--batch-size", "512", "--ubatch-size", "128",
            ]),
        }

    def sample(self):
        return {
            "gpu_memory_total_mib": 16303, "gpu_memory_used_mib": 2000,
            "ram_available_bytes": 20 * 1024 ** 3,
        }

    def test_generates_bounded_one_factor_candidates_without_mutating_profile(self):
        profile = self.profile()
        original = dict(profile)
        plan = build_configuration_candidates(
            profile, self.sample(), trained_context_length=32768,
        )
        names = {item["name"] for item in plan["candidates"]}
        self.assertIn("context-4096", names)
        self.assertIn("context-16384", names)
        self.assertIn("kv-q8_0", names)
        self.assertIn("kv-q4_0", names)
        self.assertIn("kv-placement-host", names)
        self.assertIn("batch-256", names)
        self.assertIn("batch-1024", names)
        self.assertIn("gpu-layers-15", names)
        self.assertEqual(len(plan["candidates"]), 12)
        self.assertIn("context-4096+kv-q8_0", names)
        self.assertIn("context-4096+kv-placement-host", names)
        self.assertIn("batch-256+gpu-layers-15", names)
        self.assertIn("kv-q8_0+gpu-layers-15", names)
        self.assertEqual(profile, original)
        self.assertFalse(plan["safety"]["profile_modified"])
        self.assertFalse(plan["safety"]["runtime_launched"])
        self.assertTrue(all(item["approval_required_before_save_or_execution"] for item in plan["candidates"]))

    def test_pairwise_candidate_changes_two_independent_settings_without_execution(self):
        plan=build_configuration_candidates(
            self.profile(),self.sample(),trained_context_length=32768,
        )
        candidate=next(
            item for item in plan["candidates"]
            if item["name"]=="context-4096+kv-q8_0"
        )
        self.assertEqual(candidate["kind"],"combined")
        self.assertEqual(candidate["profile"]["context_size"],4096)
        self.assertEqual(candidate["profile"]["kv_cache_k"],"q8_0")
        argv=candidate["profile"]["allowed_arguments"]
        self.assertEqual(argv[argv.index("--ctx-size")+1],"4096")
        self.assertEqual(argv[argv.index("--cache-type-k")+1],"q8_0")
        self.assertTrue(candidate["approval_required_before_save_or_execution"])
        self.assertFalse(candidate["execution_performed"])

    def test_candidate_limit_is_hard_bounded_and_rejects_boolean_values(self):
        plan=build_configuration_candidates(
            self.profile(),self.sample(),trained_context_length=32768,max_candidates=99,
        )
        self.assertEqual(len(plan["candidates"]),12)
        one=build_configuration_candidates(
            self.profile(),self.sample(),trained_context_length=32768,max_candidates=1,
        )
        self.assertEqual(len(one["candidates"]),1)
        with self.assertRaises(ValueError):
            build_configuration_candidates(self.profile(),self.sample(),max_candidates=True)

    def test_candidate_arguments_change_only_the_selected_option(self):
        plan = build_configuration_candidates(
            self.profile(), self.sample(), trained_context_length=32768,
        )
        by_name = {item["name"]: item for item in plan["candidates"]}
        host_args = by_name["kv-placement-host"]["profile"]["allowed_arguments"]
        self.assertIn("--no-kv-offload", host_args)
        context_args = by_name["context-4096"]["profile"]["allowed_arguments"]
        self.assertEqual(context_args[context_args.index("--ctx-size") + 1], "4096")
        batch_args = by_name["batch-256"]["profile"]["allowed_arguments"]
        self.assertEqual(batch_args[batch_args.index("--batch-size") + 1], "256")
        self.assertIn("--port", context_args)
        self.assertEqual(context_args[context_args.index("--port") + 1], "19001")

    def test_moe_expert_offload_candidates_require_inspected_expert_metadata(self):
        plan = build_configuration_candidates(
            self.profile(), self.sample(),
            model_metadata={"architecture": "qwen4", "layers": 40,
                            "expert_count": 8, "expert_used_count": 2},
        )
        by_name = {item["name"]: item for item in plan["candidates"]}
        self.assertIn("cpu-moe-first-20", by_name)
        self.assertIn("cpu-moe-all", by_name)
        self.assertIn("cpu-moe-first-20+kv-q8_0", by_name)
        self.assertLessEqual(len(plan["candidates"]), 12)
        partial = by_name["cpu-moe-first-20"]
        self.assertEqual(partial["kind"], "expert_offload")
        self.assertEqual(partial["overrides"]["cpu_moe_layers"], 20)
        partial_argv = partial["profile"]["allowed_arguments"]
        self.assertEqual(partial_argv[partial_argv.index("--n-cpu-moe") + 1], "20")
        all_cpu = by_name["cpu-moe-all"]
        self.assertIn("--cpu-moe", all_cpu["profile"]["allowed_arguments"])
        self.assertNotIn("--n-cpu-moe", all_cpu["profile"]["allowed_arguments"])
        self.assertTrue(partial["approval_required_before_save_or_execution"])
        self.assertFalse(partial["execution_performed"])
        self.assertFalse(plan["safety"]["profile_modified"])
        self.assertFalse(plan["safety"]["runtime_launched"])

    def test_moe_offload_rejects_option_token_used_as_missing_layer_value(self):
        profile = self.profile()
        profile["allowed_arguments_json"] = json.dumps([
            "--model", "/models/qwen4.gguf", "--n-cpu-moe",
            "--ctx-size", "8192",
        ])
        plan = build_configuration_candidates(
            profile, self.sample(),
            model_metadata={"architecture": "qwen4", "layers": 40,
                            "expert_count": 8, "expert_used_count": 2},
        )
        self.assertFalse(any(item["kind"] == "expert_offload" for item in plan["candidates"]))
        self.assertTrue(any(
            "incomplete runtime option: --n-cpu-moe" in item
            for item in plan["unknowns"]
        ))

    def test_moe_expert_offload_is_not_guessed_without_gguf_metadata(self):
        plan = build_configuration_candidates(self.profile(), self.sample())
        self.assertFalse(any(item["kind"] == "expert_offload" for item in plan["candidates"]))
        self.assertTrue(any("expert_count metadata is absent" in item for item in plan["unknowns"]))

    def test_q8_and_q4_candidates_use_known_cache_layout_estimates(self):
        plan = build_configuration_candidates(
            self.profile(), self.sample(), trained_context_length=32768,
        )
        by_name = {item["name"]: item for item in plan["candidates"]}
        baseline_kv = plan["baseline"]["kv_cache_mib_estimate"]
        self.assertLess(by_name["kv-q8_0"]["estimate"]["kv_cache_mib_estimate"], baseline_kv)
        self.assertLess(by_name["kv-q4_0"]["estimate"]["kv_cache_mib_estimate"], baseline_kv)

    def test_missing_trained_context_does_not_invent_a_larger_context_candidate(self):
        plan = build_configuration_candidates(self.profile(), self.sample())
        names = {item["name"] for item in plan["candidates"]}
        self.assertIn("context-4096", names)
        self.assertNotIn("context-16384", names)

    def test_non_llama_runtime_is_not_given_llama_specific_candidates(self):
        profile = self.profile()
        profile["runtime"] = "Ollama"
        plan = build_configuration_candidates(profile, self.sample())
        self.assertEqual(plan["candidates"], [])
        self.assertFalse(plan["safety"]["runtime_launched"])

    def test_incomplete_argument_option_is_reported_as_unknown(self):
        profile = self.profile()
        profile["allowed_arguments_json"] = json.dumps(["--ctx-size"])
        plan = build_configuration_candidates(profile, self.sample())
        self.assertTrue(any("incomplete runtime option" in item for item in plan["unknowns"]))


if __name__ == "__main__":
    unittest.main()
