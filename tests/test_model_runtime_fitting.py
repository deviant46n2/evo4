import tempfile
import unittest
from pathlib import Path

from evo_experiments.model_runtime_fitting import build_auto_runtime_profile


class AutomaticRuntimeFittingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.model = root / "model-00001-of-00002.gguf"
        self.backend = root / "llama-server"
        self.model.write_bytes(b"gguf-test")
        self.backend.write_bytes(b"elf-test")
        self.backend.chmod(0o755)

    def tearDown(self):
        self.temp.cleanup()

    def _backend(self, *, moe=True, cuda=True, cache_unit=True):
        capabilities = {
            "gpu_layer_offload": True, "context_size": True, "model_path": True,
            "host": True, "port": True, "batch_size": True, "ubatch_size": True,
            "host_kv_cache": True, "expert_offload": moe, "lazy_mode": moe,
            "moe_cache": moe,
        }
        static = {
            "cuda_backend_library": {"status": "static_evidence_found" if cuda else "unknown", "matches": []},
            "qwen4_architecture": {"status": "static_evidence_found", "matches": []},
            "moe_graph_support": {"status": "static_evidence_found", "matches": []},
            "ple_support": {"status": "static_evidence_found", "matches": []},
            "cpu_moe_flag": {"status": "static_evidence_found", "matches": []},
            "lazy_mode_flag": {"status": "static_evidence_found", "matches": []},
            "moe_cache_flag": {"status": "static_evidence_found", "matches": [
                {"token": "LLAMA_ARG_MOE_CACHE_MIB"}
            ] if cache_unit else []},
        }
        return {
            "status": "verified", "capabilities": capabilities,
            "static_evidence": static,
            "help_probe": {"stdout": "--moe-cache N\n--lazy-mode", "stderr": ""},
        }

    def _sample(self):
        return {
            "gpu_available": True, "gpu_memory_total_mib": 16303,
            "gpu_memory_used_mib": 2000, "ram_available_bytes": 20 * 1024 ** 3,
        }

    def _info(self, *, moe=False, complete=True):
        return {
            "architecture": "qwen4_moe" if moe else "llama",
            "layers": 2, "kv_heads": 8, "head_dim": 128,
            "tensor_payload_bytes": 3 * 1024 ** 3,
            "shared_tensor_payload_bytes": 256 * 1024 ** 2,
            "expert_tensor_payload_bytes": 10 * 1024 ** 3 if moe else 0,
            "expert_count": 128 if moe else 0,
            "expert_used_count": 8 if moe else 0,
            "tensor_payload_complete": complete,
            "layer_payloads_complete": complete,
            "layer_payloads": [
                {"layer": 0, "payload_complete": complete,
                 "non_expert_payload_bytes": 1024 ** 3, "expert_payload_bytes": 5 * 1024 ** 3 if moe else 0},
                {"layer": 1, "payload_complete": complete,
                 "non_expert_payload_bytes": 1024 ** 3, "expert_payload_bytes": 5 * 1024 ** 3 if moe else 0},
            ],
        }

    def test_dense_model_gets_a_bounded_gpu_first_profile(self):
        result = build_auto_runtime_profile(
            self._info(), self._backend(moe=False), self._sample(),
            model_file=str(self.model), executable_path=str(self.backend),
            model_name="Small dense model", port=18999,
        )
        self.assertEqual(result["status"], "candidate_ready")
        self.assertEqual(result["selected"]["gpu_layers"], 2)
        self.assertIn("--n-gpu-layers", result["profile"]["allowed_arguments"])
        self.assertEqual(result["profile"]["readiness_probe_port"], 18999)

    def test_qwen4_moe_requires_compiled_lazy_cpu_moe_and_cache_evidence(self):
        result = build_auto_runtime_profile(
            self._info(moe=True), self._backend(moe=True), self._sample(),
            model_file=str(self.model), executable_path=str(self.backend),
            model_name="Qwen4-35B-A3B", port=18999,
        )
        self.assertEqual(result["status"], "candidate_ready")
        self.assertEqual(result["selected"]["moe_cache_mib"], 4096)
        args = result["profile"]["allowed_arguments"]
        self.assertIn("--cpu-moe", args)
        self.assertIn("--lazy-mode", args)
        self.assertEqual(args[args.index("--moe-cache") + 1], "4096")

    def test_moe_fit_fails_closed_without_verified_cache_units(self):
        result = build_auto_runtime_profile(
            self._info(moe=True), self._backend(moe=True, cache_unit=False), self._sample(),
            model_file=str(self.model), executable_path=str(self.backend),
            model_name="Qwen4-35B-A3B", port=18999,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn("cache unit", result["reason"])

    def test_qwen4_moe_requires_gpu_headroom_and_never_falls_back_to_cpu_only(self):
        sample = self._sample()
        sample["gpu_available"] = False
        result = build_auto_runtime_profile(
            self._info(moe=True), self._backend(moe=True), sample,
            model_file=str(self.model), executable_path=str(self.backend),
            model_name="Qwen4-35B-A3B", port=18999,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn("GPU headroom", result["reason"])

    def test_qwen4_moe_requires_cuda_compilation_evidence_for_gpu_layers(self):
        result = build_auto_runtime_profile(
            self._info(moe=True), self._backend(moe=True, cuda=False), self._sample(),
            model_file=str(self.model), executable_path=str(self.backend),
            model_name="Qwen4-35B-A3B", port=18999,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn("candidate fits", result["reason"])

    def test_incomplete_tensor_metadata_blocks_automatic_fit(self):
        result = build_auto_runtime_profile(
            self._info(complete=False), self._backend(moe=False), self._sample(),
            model_file=str(self.model), executable_path=str(self.backend),
            model_name="Small dense model", port=18999,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn("incomplete", result["reason"].lower())

    def test_untrusted_oversized_layer_count_is_bounded(self):
        info = self._info()
        info["layers"] = 10**9
        result = build_auto_runtime_profile(
            info, self._backend(moe=False), self._sample(),
            model_file=str(self.model), executable_path=str(self.backend),
            model_name="Malformed model metadata", port=18999,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn("bounded", result["reason"].lower())


if __name__ == "__main__":
    unittest.main()
