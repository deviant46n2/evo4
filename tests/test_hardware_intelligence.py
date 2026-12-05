import sqlite3
import hashlib
import json
import tempfile
from pathlib import Path
import unittest
from evo_experiments.intelligence import assess_workload, discover_runtimes, estimate_runtime, initialize_profiles, kv_cache_estimate_mib, compute_placement_estimates, list_profiles, save_profile

class HardwareIntelligenceTests(unittest.TestCase):
    def test_kv_formula_includes_k_and_v_and_margin(self):
        self.assertEqual(kv_cache_estimate_mib(4096,32,8,128,2,2),round(4096*32*8*128*4/1048576*1.15,1))
    def test_invalid_kv_dimensions_rejected(self):
        with self.assertRaises(ValueError): kv_cache_estimate_mib(4096,0,8,128)
    def test_supported_kv_type_layouts_cover_element_and_quantized_blocks(self):
        head_bytes={"f32":512,"f16":256,"bf16":256,"f8_e4m3":128,
                    "q8_0":136,"q4_0":72,"q4_1":80,"q5_0":88,"q5_1":96,"iq4_nl":72}
        for cache_type,per_head in head_bytes.items():
            with self.subTest(cache_type=cache_type):
                profile={"context_size":8192,"layers":1,"kv_heads":1,"head_dim":128,
                         "key_bytes":2,"value_bytes":2,"kv_cache_k":cache_type,"kv_cache_v":cache_type}
                result=estimate_runtime(profile,{})
                expected=round(8192*(per_head*2)/1048576*1.15,1)
                self.assertEqual(result["kv_cache_mib_estimate"],expected)

    def test_quantized_kv_types_include_exact_ggml_block_overhead(self):
        profile={"context_size":32768,"layers":32,"kv_heads":8,"head_dim":128,
                 "key_bytes":2,"value_bytes":2,"kv_cache_k":"q8_0","kv_cache_v":"q4_0"}
        result=estimate_runtime(profile,{})
        expected=round(32768*32*8*((128//32*34)+(128//32*18))/1048576*1.15,1)
        self.assertEqual(result["kv_cache_mib_estimate"],expected)
        self.assertIn("Q8_0 block layout",result["kv_cache_method"])
        self.assertIn("Q4_0 block layout",result["kv_cache_method"])

    def test_quantized_kv_type_with_incompatible_head_dimension_stays_unknown(self):
        profile={"context_size":8192,"layers":32,"kv_heads":8,"head_dim":100,
                 "key_bytes":2,"value_bytes":2,"kv_cache_k":"q8_0","kv_cache_v":"f16"}
        result=estimate_runtime(profile,{})
        self.assertIsNone(result["kv_cache_mib_estimate"])
        self.assertIn("divisible by 32",result["kv_cache_method"])

    def test_unknown_kv_type_label_uses_explicit_legacy_byte_fallback(self):
        profile={"context_size":8192,"layers":32,"kv_heads":8,"head_dim":128,
                 "key_bytes":1,"value_bytes":2,"kv_cache_k":"custom-k","kv_cache_v":"custom-v"}
        result=estimate_runtime(profile,{})
        expected=kv_cache_estimate_mib(8192,32,8,128,1,2)
        self.assertEqual(result["kv_cache_mib_estimate"],expected)
        self.assertIn("unrecognized type label",result["kv_cache_method"])

    def test_missing_architecture_stays_unknown(self):
        result=estimate_runtime({"context_size":65536},{"gpu_memory_total_mib":16384,"gpu_memory_used_mib":8000})
        self.assertIsNone(result["kv_cache_mib_estimate"]); self.assertEqual(result["fit_assessment"],"unknown")
    def test_headroom_is_reported(self):
        result=estimate_runtime({},{"gpu_memory_total_mib":16384,"gpu_memory_used_mib":4000,"ram_available_bytes":4*1024**3})
        self.assertEqual(result["vram_free_mib"],12384); self.assertEqual(result["ram_free_mib"],4096)
    def test_unknown_gpu_headroom_fails_closed(self):
        result=assess_workload({},{"kind":"benchmark","gpu_heavy":True,"estimated_vram_mib":4000})
        self.assertEqual(result["decision"],"unknown"); self.assertFalse(result["process_actions"])
    def test_reserve_prevents_oversubscription(self):
        sample={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":12000,"ram_available_bytes":8*1024**3,"ram_used_percent":50}
        self.assertEqual(assess_workload(sample,{"kind":"benchmark","gpu_heavy":True,"estimated_vram_mib":4000,"estimated_ram_mib":512})["decision"],"defer")
    def test_default_background_is_gpu_heavy_and_unknown_fails_closed(self):
        result=assess_workload({},{"kind":"benchmark","estimated_vram_mib":2048,"estimated_ram_mib":512})
        self.assertEqual(result["decision"],"unknown")
    def test_non_finite_telemetry_and_demands_fail_closed(self):
        base={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":1000,
              "ram_available_bytes":8*1024**3,"ram_used_percent":50}
        for bad in (float("nan"),float("inf"),float("-inf")):
            with self.subTest(value=bad):
                result=assess_workload({**base,"gpu_memory_used_mib":bad},
                    {"kind":"benchmark","gpu_heavy":True,"estimated_vram_mib":512,"estimated_ram_mib":512})
                self.assertEqual(result["decision"],"unknown")
                result=assess_workload(base,
                    {"kind":"benchmark","gpu_heavy":True,"estimated_vram_mib":bad,"estimated_ram_mib":512})
                self.assertEqual(result["decision"],"unknown")
                result=assess_workload({**base,"ram_available_bytes":bad},
                    {"kind":"cpu","gpu_heavy":False,"estimated_ram_mib":512})
                self.assertEqual(result["decision"],"unknown")

    def test_invalid_resource_reserves_fail_closed(self):
        sample={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":1000,
                "ram_available_bytes":8*1024**3}
        result=assess_workload(sample,{"kind":"benchmark","gpu_heavy":True,
            "estimated_vram_mib":512,"estimated_ram_mib":512},reserve_vram_mib=float("nan"))
        self.assertEqual(result["decision"],"unknown")
        result=assess_workload(sample,{"kind":"cpu","gpu_heavy":False,
            "estimated_ram_mib":512},reserve_ram_mib=float("inf"))
        self.assertEqual(result["decision"],"unknown")

    def test_runtime_fit_assessment_uses_user_estimates_and_protected_reserves(self):
        profile = {
            "context_size": 4096, "layers": 1, "kv_heads": 1, "head_dim": 32,
            "kv_cache_k": "f16", "kv_cache_v": "f16",
            "resident_vram_mib": 4000, "estimated_ram_mib": 2048,
        }
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 4096,
            "ram_available_bytes": 8 * 1024**3,
        }
        result = estimate_runtime(profile, sample)
        self.assertEqual(result["fit_assessment"], "fits_estimates")
        self.assertIn("1,024 MiB VRAM", result["fit_assessment_reason"])

    def test_runtime_fit_assessment_detects_insufficient_vram_headroom(self):
        profile = {
            "context_size": 4096, "layers": 1, "kv_heads": 1, "head_dim": 32,
            "kv_cache_k": "f16", "kv_cache_v": "f16",
            "resident_vram_mib": 4000, "estimated_ram_mib": 2048,
        }
        sample = {
            "gpu_memory_total_mib": 8192, "gpu_memory_used_mib": 4096,
            "ram_available_bytes": 8 * 1024**3,
        }
        result = estimate_runtime(profile, sample)
        self.assertEqual(result["fit_assessment"], "insufficient_headroom")

    def test_runtime_fit_assessment_stays_unknown_when_estimates_or_telemetry_are_missing(self):
        profile = {"resident_vram_mib": 4000, "estimated_ram_mib": 2048}
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 4096,
            "ram_available_bytes": 8 * 1024**3,
        }
        self.assertEqual(estimate_runtime(profile, sample)["fit_assessment"], "unknown")
        profile["context_size"] = 4096
        profile["layers"] = 1
        profile["kv_heads"] = 1
        profile["head_dim"] = 32
        profile["kv_cache_k"] = "f16"
        profile["kv_cache_v"] = "f16"
        self.assertEqual(estimate_runtime(profile, {"ram_available_bytes": 8 * 1024**3})["fit_assessment"], "unknown")

    def test_runtime_estimate_ignores_non_finite_telemetry(self):
        result=estimate_runtime({},{"gpu_memory_total_mib":float("inf"),
            "gpu_memory_used_mib":1000,"ram_available_bytes":float("nan")})
        self.assertIsNone(result["vram_free_mib"])
        self.assertIsNone(result["ram_free_mib"])

    def test_non_finite_profile_budgets_are_rejected(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        for bad in (float("nan"),float("inf"),float("-inf")):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    save_profile(db,{"name":"Invalid budget","resident_vram_mib":bad})
                with self.assertRaises(ValueError):
                    save_profile(db,{"name":"Invalid RAM budget","estimated_ram_mib":bad})

    def test_background_without_resource_estimates_is_unknown(self):
        self.assertEqual(assess_workload({},{"kind":"background"})["decision"],"unknown")
    def test_cpu_only_background_still_requires_ram_headroom_and_estimate(self):
        sample={"ram_available_bytes":8*1024**3,"ram_used_percent":50}
        result=assess_workload(sample,{"kind":"background","gpu_heavy":False,"estimated_ram_mib":512})
        self.assertEqual(result["decision"],"allow")
    def test_ram_reserve_prevents_cpu_only_background_work(self):
        sample={"ram_available_bytes":2*1024**3,"ram_used_percent":80}
        result=assess_workload(sample,{"kind":"background","gpu_heavy":False,"estimated_ram_mib":512})
        self.assertEqual(result["decision"],"defer")
    def test_gpu_background_with_missing_vram_demand_is_unknown(self):
        sample={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":2000,"ram_available_bytes":8*1024**3}
        result=assess_workload(sample,{"kind":"background","estimated_ram_mib":512})
        self.assertEqual(result["decision"],"unknown")
    def test_high_gpu_temperature_defers_background_work(self):
        sample={"ram_available_bytes":8*1024**3,"gpu_memory_total_mib":16384,"gpu_memory_used_mib":1000,"gpu_temperature_c":86}
        result=assess_workload(sample,{"kind":"benchmark","estimated_vram_mib":2048,"estimated_ram_mib":512})
        self.assertEqual(result["decision"],"defer")
    def test_high_ram_pressure_defers_background_work(self):
        sample={"ram_available_bytes":8*1024**3,"ram_used_percent":91,"gpu_memory_total_mib":16384,"gpu_memory_used_mib":1000}
        result=assess_workload(sample,{"kind":"benchmark","estimated_vram_mib":2048,"estimated_ram_mib":512})
        self.assertEqual(result["decision"],"defer")
    def test_full_memory_stall_pressure_defers_background_admission(self):
        sample = {
            "gpu_memory_total_mib": 16384, "gpu_memory_used_mib": 1000,
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 55,
            "memory_psi_full_10": 1.2,
        }
        result = assess_workload(sample, {
            "kind": "background", "gpu_heavy": False, "estimated_ram_mib": 512,
        })
        self.assertEqual(result["decision"], "defer")
        self.assertIn("Linux PSI reports at least 1% full memory stalls over 10 seconds.",
                      result["reasons"])

    def test_swap_occupancy_without_memory_stalls_does_not_defer_admission(self):
        sample = {
            "ram_available_bytes": 8 * 1024**3, "ram_used_percent": 55,
            "swap_used_percent": 80, "memory_psi_full_10": 0.0,
        }
        result = assess_workload(sample, {
            "kind": "background", "gpu_heavy": False, "estimated_ram_mib": 512,
        })
        self.assertEqual(result["decision"], "allow")

    def test_interactive_priority_does_not_preempt(self):
        result=assess_workload({},{"kind":"chat"})
        self.assertEqual(result["priority"],100); self.assertFalse(result["preemption"])
    def test_runtime_discovery_uses_process_name_and_correlates_gpu_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"4242"; root.mkdir()
            (root/"comm").write_text("llama-server")
            result=discover_runtimes([{"pid":4242,"memory_used_mib":700}],{"model":"qwen"},tmp)
            self.assertEqual(result["processes"][0]["runtime"],"llama.cpp")
            self.assertEqual(result["processes"][0]["gpu_memory_used_mib"],700)
            self.assertFalse(result["processes"][0]["identity_verified"])
            self.assertEqual(result["processes"][0]["identity_confidence"],"heuristic")
            self.assertEqual(result["processes"][0]["ownership"],"unverified")
            self.assertNotIn("argv",result["processes"][0])

    def test_profiles_persist_architecture_metadata_for_kv_estimates(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{"name":"Qwen baseline","model":"qwen","context_size":49152,
                               "layers":64,"kv_heads":8,"head_dim":128,"key_bytes":1,"value_bytes":1})
        profile=list_profiles(db)[0]
        self.assertEqual(profile["id"],saved["id"])
        self.assertEqual((profile["layers"],profile["kv_heads"],profile["head_dim"]), (64,8,128))
        estimate=estimate_runtime(profile,{"gpu_memory_total_mib":16384,"gpu_memory_used_mib":4000})
        self.assertIsNotNone(estimate["kv_cache_mib_estimate"])
        self.assertEqual(estimate["kv_cache_mib_estimate"],kv_cache_estimate_mib(49152,64,8,128,1,1))
        self.assertEqual(estimate["model_file_mib"],estimate["model_weights_mib"])
        updated=save_profile(db,{"id":saved["id"],"name":"Qwen baseline","context_size":32768,
                                 "layers":64,"kv_heads":8,"head_dim":128})
        self.assertEqual(updated["id"],saved["id"])
        self.assertEqual(list_profiles(db)[0]["context_size"],32768)
        with self.assertRaises(ValueError): save_profile(db,{"name":"bad","context_size":-1})
        with self.assertRaises(ValueError): save_profile(db,{"name":"bad dimensions","layers":0})

    def test_profiles_persist_exact_executable_and_argument_policy(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{
            "name":"Approved llama server",
            "executable_path":"/usr/bin/llama-server",
            "allowed_arguments":["--model","/models/qwen.gguf","--port","19000"],
        })
        profile=list_profiles(db)[0]
        self.assertEqual(profile["executable_path"],"/usr/bin/llama-server")
        self.assertEqual(profile["allowed_arguments"],["--model","/models/qwen.gguf","--port","19000"])
        self.assertEqual(saved["allowed_arguments"],profile["allowed_arguments"])
        with self.assertRaisesRegex(ValueError,"absolute path"):
            save_profile(db,{"name":"Relative executable","executable_path":"llama-server"})
        with self.assertRaisesRegex(ValueError,"shell interpreters"):
            save_profile(db,{"name":"Shell executable","executable_path":"/bin/bash"})
        with self.assertRaisesRegex(ValueError,"credential-shaped"):
            save_profile(db,{"name":"Credential argument","executable_path":"/usr/bin/llama-server",
                             "allowed_arguments":["--api-key","secret"]})
        with self.assertRaisesRegex(ValueError,"16 KiB"):
            save_profile(db,{"name":"Oversized arguments","executable_path":"/usr/bin/llama-server",
                             "allowed_arguments":["x" * 4096 for _ in range(5)]})
        db.close()

    def test_profiles_persist_explicit_resource_budgets(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{"name":"Admission profile","resident_vram_mib":4096.5,
                               "estimated_ram_mib":8192})
        profile=list_profiles(db)[0]
        self.assertEqual(profile["id"],saved["id"])
        self.assertEqual(profile["resident_vram_mib"],4096.5)
        self.assertEqual(profile["estimated_ram_mib"],8192)
        updated=save_profile(db,{"id":saved["id"],"name":"Admission profile",
                                 "resident_vram_mib":0,"estimated_ram_mib":0})
        self.assertEqual(updated["resident_vram_mib"],0)
        self.assertEqual(updated["estimated_ram_mib"],0)
        with self.assertRaises(ValueError):
            save_profile(db,{"name":"Invalid budget","resident_vram_mib":-1})

    def test_profile_schema_migrates_existing_rows_without_data_loss(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row
        db.execute("""CREATE TABLE runtime_profiles (
            id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, model TEXT NOT NULL DEFAULT '',
            model_file TEXT NOT NULL DEFAULT '', runtime TEXT NOT NULL DEFAULT '', context_size INTEGER,
            gpu_layers TEXT NOT NULL DEFAULT '', kv_cache_k TEXT NOT NULL DEFAULT '', kv_cache_v TEXT NOT NULL DEFAULT '',
            batch_size INTEGER, ubatch_size INTEGER, notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("INSERT INTO runtime_profiles (id,name,model,context_size) VALUES ('legacy','Old profile','qwen',4096)")
        db.commit()
        initialize_profiles(db)
        profile=list_profiles(db)[0]
        self.assertEqual((profile["id"],profile["name"],profile["context_size"]),("legacy","Old profile",4096))
        self.assertEqual((profile["key_bytes"],profile["value_bytes"]),(2,2))
        self.assertEqual(profile["executable_path"],"")
        self.assertEqual(profile["allowed_arguments"],[])
        self.assertIsNone(profile["resident_vram_mib"])
        self.assertIsNone(profile["estimated_ram_mib"])
        self.assertEqual(profile["kv_cache_placement"],"gpu")

    def test_default_placement_is_gpu_when_not_supplied(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{"name":"Legacy-style","model":"qwen","resident_vram_mib":1000,"estimated_ram_mib":512})
        profile=list_profiles(db)[0]
        self.assertEqual(profile["kv_cache_placement"],"gpu")

    def test_host_placement_persists_and_reloads(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{
            "name":"Host KV","model":"qwen","runtime":"llama.cpp",
            "context_size":8192,"layers":32,"kv_heads":8,"head_dim":128,
            "kv_cache_k":"q8_0","kv_cache_v":"q4_0",
            "resident_vram_mib":4000,"estimated_ram_mib":2048,
            "kv_cache_placement":"host",
            "executable_path":"/usr/bin/llama-server",
            "allowed_arguments":["--model","/m.gguf","--no-kv-offload"],
        })
        profile=list_profiles(db)[0]
        self.assertEqual(profile["kv_cache_placement"],"host")
        estimate=estimate_runtime(profile,{"gpu_memory_total_mib":16384,"gpu_memory_used_mib":4000,"ram_available_bytes":8*1024**3})
        self.assertEqual(estimate["kv_cache_placement"],"host")
        self.assertEqual(estimate["gpu_kv_demand_mib"],0.0)
        self.assertGreater(estimate["host_kv_demand_mib"],0)
        self.assertEqual(estimate["estimated_vram_mib"],4000.0)
        self.assertEqual(estimate["estimated_ram_mib"],2048.0+estimate["host_kv_demand_mib"])

    def test_gpu_placement_adds_kv_demand_to_vram(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{
            "name":"GPU KV","model":"qwen","runtime":"llama.cpp",
            "context_size":8192,"layers":1,"kv_heads":1,"head_dim":32,
            "kv_cache_k":"f16","kv_cache_v":"f16",
            "resident_vram_mib":4000,"estimated_ram_mib":2048,
            "kv_cache_placement":"gpu",
        })
        profile=list_profiles(db)[0]
        kv=kv_cache_estimate_mib(8192,1,1,32,2,2)
        estimate=estimate_runtime(profile,{"gpu_memory_total_mib":16384,"gpu_memory_used_mib":4000,"ram_available_bytes":8*1024**3})
        self.assertEqual(estimate["kv_cache_placement"],"gpu")
        self.assertEqual(estimate["gpu_kv_demand_mib"],kv)
        self.assertEqual(estimate["host_kv_demand_mib"],0.0)
        self.assertEqual(estimate["estimated_vram_mib"],4000.0+kv)
        self.assertEqual(estimate["estimated_ram_mib"],2048.0)

    def test_host_placement_adds_kv_demand_to_ram_instead(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{
            "name":"Host KV","model":"qwen","runtime":"llama.cpp",
            "context_size":8192,"layers":1,"kv_heads":1,"head_dim":32,
            "kv_cache_k":"f16","kv_cache_v":"f16",
            "resident_vram_mib":4000,"estimated_ram_mib":2048,
            "kv_cache_placement":"host",
            "executable_path":"/usr/bin/llama-server",
            "allowed_arguments":["--model","/m.gguf","--no-kv-offload"],
        })
        profile=list_profiles(db)[0]
        kv=kv_cache_estimate_mib(8192,1,1,32,2,2)
        estimate=estimate_runtime(profile,{"gpu_memory_total_mib":16384,"gpu_memory_used_mib":4000,"ram_available_bytes":8*1024**3})
        self.assertEqual(estimate["kv_cache_placement"],"host")
        self.assertEqual(estimate["gpu_kv_demand_mib"],0.0)
        self.assertEqual(estimate["host_kv_demand_mib"],kv)
        self.assertEqual(estimate["estimated_vram_mib"],4000.0)
        self.assertEqual(estimate["estimated_ram_mib"],2048.0+kv)

    def test_host_placement_without_no_kv_offload_is_rejected(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        with self.assertRaisesRegex(ValueError,"--no-kv-offload"):
            save_profile(db,{"name":"Host no flag","model":"qwen","runtime":"llama.cpp",
                             "kv_cache_placement":"host",
                             "executable_path":"/usr/bin/llama-server",
                             "allowed_arguments":["--model","/m.gguf"]})

    def test_gpu_placement_with_no_kv_offload_is_rejected(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        with self.assertRaisesRegex(ValueError,"must not include --no-kv-offload"):
            save_profile(db,{"name":"GPU with flag","model":"qwen","runtime":"llama.cpp",
                             "kv_cache_placement":"gpu",
                             "executable_path":"/usr/bin/llama-server",
                             "allowed_arguments":["--model","/m.gguf","--no-kv-offload"]})

    def test_host_placement_with_suffixed_no_kv_offload_is_rejected(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        with self.assertRaisesRegex(ValueError,"--no-kv-offload"):
            save_profile(db,{"name":"Host suffixed flag","model":"qwen","runtime":"llama.cpp",
                             "kv_cache_placement":"host",
                             "executable_path":"/usr/bin/llama-server",
                             "allowed_arguments":["--model","/m.gguf","--no-kv-offload=yes"]})

    def test_gpu_placement_with_suffixed_no_kv_offload_is_rejected(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        with self.assertRaisesRegex(ValueError,"must not include --no-kv-offload"):
            save_profile(db,{"name":"GPU suffixed flag","model":"qwen","runtime":"llama.cpp",
                             "kv_cache_placement":"gpu",
                             "executable_path":"/usr/bin/llama-server",
                             "allowed_arguments":["--model","/m.gguf","--no-kv-offload=yes"]})

    def test_host_placement_with_non_llama_cpp_runtime_is_rejected(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        with self.assertRaisesRegex(ValueError,"only for llama.cpp"):
            save_profile(db,{"name":"Host vllm","model":"qwen","runtime":"vllm",
                             "kv_cache_placement":"host",
                             "executable_path":"/usr/bin/vllm",
                             "allowed_arguments":["--model","/m","--no-kv-offload"]})

    def test_invalid_placement_is_rejected(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        with self.assertRaisesRegex(ValueError,"must be 'gpu' or 'host'"):
            save_profile(db,{"name":"Bad placement","model":"qwen","kv_cache_placement":"offload"})

    def test_host_kv_can_fail_ram_admission_even_when_vram_fits(self):
        db=sqlite3.connect(":memory:"); db.row_factory=sqlite3.Row; initialize_profiles(db)
        saved=save_profile(db,{
            "name":"Host tight RAM","model":"qwen","runtime":"llama.cpp",
            "context_size":131072,"layers":32,"kv_heads":8,"head_dim":128,
            "kv_cache_k":"q8_0","kv_cache_v":"q4_0",
            "resident_vram_mib":1000,"estimated_ram_mib":512,
            "kv_cache_placement":"host",
            "executable_path":"/usr/bin/llama-server",
            "allowed_arguments":["--model","/m.gguf","--no-kv-offload"],
        })
        profile=list_profiles(db)[0]
        # Plenty of free VRAM, but host KV pushes RAM demand over reserve.
        sample={"gpu_memory_total_mib":16384,"gpu_memory_used_mib":1000,"ram_available_bytes":2*1024**3}
        estimate=estimate_runtime(profile,sample)
        self.assertEqual(estimate["estimated_vram_mib"],1000.0)
        self.assertGreater(estimate["estimated_ram_mib"],512.0)
        self.assertEqual(estimate["fit_assessment"],"insufficient_headroom")

    def test_invalid_placement_keeps_fit_unknown(self):
        profile={"kv_cache_placement":"nonsense","resident_vram_mib":1000,"estimated_ram_mib":512}
        estimate=estimate_runtime(profile,{"gpu_memory_total_mib":16384,"gpu_memory_used_mib":1000,"ram_available_bytes":8*1024**3})
        self.assertEqual(estimate["kv_cache_placement"],"nonsense")
        self.assertEqual(estimate["fit_assessment"],"unknown")


    def test_list_profiles_exposes_fingerprint_of_exact_persisted_profile(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        initialize_profiles(db)
        saved = save_profile(db, {
            "name": "Fingerprint test", "model": "qwen4", "runtime": "llama.cpp",
            "executable_path": "/usr/bin/llama-server",
            "allowed_arguments": ["--model", "/models/qwen4.gguf"],
        })
        profile = next(item for item in list_profiles(db) if item["id"] == saved["id"])
        raw = dict(db.execute("SELECT * FROM runtime_profiles WHERE id=?", (saved["id"],)).fetchone())
        expected = hashlib.sha256(
            json.dumps(raw, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        self.assertEqual(profile["profile_fingerprint"], expected)
        self.assertEqual(len(profile["profile_fingerprint"]), 64)

if __name__=="__main__": unittest.main()
