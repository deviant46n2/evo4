import struct
import tempfile
import unittest
from pathlib import Path

from evo_experiments.gguf import inspect_gguf, inspect_gguf_set


def _gguf(metadata, tensors=()):
    entries = []
    for key, value_type, value in metadata:
        encoded = key.encode()
        entries.append(struct.pack("<Q", len(encoded)) + encoded + struct.pack("<I", value_type) + value)
    tensor_entries = []
    for name, shape, tensor_type, offset in tensors:
        tensor_entries.append(
            _string(name) + struct.pack("<I", len(shape))
            + b"".join(struct.pack("<Q", dimension) for dimension in shape)
            + struct.pack("<IQ", tensor_type, offset)
        )
    header = (b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(entries))
              + b"".join(entries) + b"".join(tensor_entries))
    alignment = 32
    for key, value_type, value in metadata:
        if key == "general.alignment" and value_type == 4 and len(value) == 4:
            alignment = struct.unpack("<I", value)[0]
    if alignment > 0:
        header += bytes((-len(header)) % alignment)
    return header + bytes(64)


def _u32(value):
    return struct.pack("<I", value)

def _u16(value):
    return struct.pack("<H", value)


def _string(value):
    encoded = value.encode()
    return struct.pack("<Q", len(encoded)) + encoded


class GgufInspectionTests(unittest.TestCase):
    def write(self, data):
        temp = tempfile.NamedTemporaryFile(delete=False, suffix=".gguf")
        temp.write(data)
        temp.close()
        self.addCleanup(Path(temp.name).unlink, missing_ok=True)
        return temp.name

    def test_aggregates_complete_sharded_model_payloads(self):
        common = [
            ("general.architecture", 8, _string("qwen4")),
            ("qwen4.block_count", 4, _u32(2)),
            ("qwen4.embedding_length", 4, _u32(128)),
            ("qwen4.attention.head_count", 4, _u32(8)),
            ("qwen4.attention.head_count_kv", 4, _u32(2)),
            ("qwen4.attention.key_length", 4, _u32(16)),
            ("qwen4.attention.value_length", 4, _u32(16)),
            ("split.count", 2, _u16(2)),
        ]
        shard0 = self.write(_gguf(common + [("split.no", 2, _u16(0))], [
            ("blk.0.attn_q.weight", (32,), 2, 0),
            ("output.weight", (32,), 1, 32),
        ]))
        shard1 = self.write(_gguf(common + [("split.no", 2, _u16(1))], [
            ("blk.1.attn_k.weight", (32,), 2, 0),
        ]))
        result = inspect_gguf_set([shard1, shard0])
        self.assertEqual(result["shard_count"], 2)
        self.assertEqual(result["shard_files"], [str(Path(shard0).resolve()), str(Path(shard1).resolve())])
        self.assertEqual(result["tensor_count"], 3)
        self.assertEqual([item["layer"] for item in result["layer_payloads"]], [0, 1])
        self.assertEqual(result["shared_tensor_payload_bytes"], 64)
        self.assertEqual(result["tensor_payload_bytes"], 100)
        self.assertTrue(result["tensor_payload_complete"])

    def test_sharded_model_inspection_rejects_missing_or_duplicate_shards(self):
        common = [
            ("general.architecture", 8, _string("qwen4")),
            ("qwen4.block_count", 4, _u32(2)),
            ("qwen4.embedding_length", 4, _u32(128)),
            ("qwen4.attention.head_count", 4, _u32(8)),
            ("qwen4.attention.head_count_kv", 4, _u32(2)),
            ("split.count", 2, _u16(2)),
        ]
        shard0 = self.write(_gguf(common + [("split.no", 2, _u16(0))], [
            ("blk.0.attn_q.weight", (32,), 2, 0),
        ]))
        shard1 = self.write(_gguf(common + [("split.no", 2, _u16(1))], [
            ("blk.1.attn_k.weight", (32,), 2, 0),
        ]))
        with self.assertRaisesRegex(ValueError, "belongs to a multi-file shard set"):
            inspect_gguf_set([shard0])
        with self.assertRaisesRegex(ValueError, "unique GGUF shard set"):
            inspect_gguf_set([shard0, shard0])
        with self.assertRaisesRegex(ValueError, "missing"):
            inspect_gguf_set([shard0, self.write(_gguf(common + [("split.no", 2, _u16(0))], [
                ("blk.1.attn_k.weight", (32,), 2, 0),
            ]))])

    def test_extracts_architecture_and_derives_head_dimension(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("qwen3")),
            ("qwen3.block_count", 4, _u32(64)),
            ("qwen3.embedding_length", 4, _u32(4096)),
            ("qwen3.attention.head_count", 4, _u32(32)),
            ("qwen3.attention.head_count_kv", 4, _u32(8)),
            ("qwen3.context_length", 4, _u32(32768)),
            ("qwen3.expert_count", 4, _u32(8)),
            ("qwen3.expert_used_count", 4, _u32(2)),
        ]))
        result = inspect_gguf(path)
        self.assertEqual(result["architecture"], "qwen3")
        self.assertEqual(result["layers"], 64)
        self.assertEqual(result["kv_heads"], 8)
        self.assertEqual(result["head_dim"], 128)
        self.assertEqual(result["trained_context_length"], 32768)
        self.assertEqual(result["expert_count"], 8)
        self.assertEqual(result["expert_used_count"], 2)

    def test_reports_per_layer_and_expert_tensor_payload_breakdown(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("qwen4")),
        ], [
            ("blk.0.attn_q.weight", (32,), 2, 0),
            ("blk.0.ffn_gate_exps.weight", (64,), 2, 32),
            ("blk.1.attn_k.weight", (32,), 2, 64),
            ("output.weight", (32,), 1, 96),
        ]))
        result = inspect_gguf(path)
        self.assertEqual([item["layer"] for item in result["layer_payloads"]], [0, 1])
        self.assertEqual(result["layer_payloads"][0]["non_expert_payload_bytes"], 18)
        self.assertEqual(result["layer_payloads"][0]["expert_payload_bytes"], 36)
        self.assertEqual(result["layer_payloads"][1]["non_expert_payload_bytes"], 18)
        self.assertEqual(result["expert_tensor_payload_bytes"], 36)
        self.assertEqual(result["shared_tensor_payload_bytes"], 64)
        self.assertTrue(result["layer_payloads_complete"])

    def test_reports_parameter_count_and_tensor_type_inventory(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
        ], [
            ("blk.0.weight", (4096, 4096), 2, 0),
            ("output.weight", (4096,), 1, 128),
        ]))
        result = inspect_gguf(path)
        self.assertEqual(result["parameter_count"], 4096 * 4096 + 4096)
        self.assertEqual(result["file_size_bytes"], Path(path).stat().st_size)
        self.assertEqual(result["tensor_types"][0]["type"], "Q4_0")
        self.assertEqual(result["tensor_types"][0]["tensor_count"], 1)
        self.assertEqual(result["tensor_types"][0]["parameter_count"], 4096 * 4096)
        self.assertAlmostEqual(result["tensor_types"][0]["parameter_share_percent"], 99.98, places=2)
        self.assertEqual(result["tensor_types"][1]["type"], "F16")
        expected_payload = (4096 * 4096 // 32) * 18 + 4096 * 2
        self.assertEqual(result["tensor_payload_bytes"], expected_payload)
        self.assertTrue(result["tensor_payload_complete"])
        self.assertEqual(result["tensor_payload_parameter_coverage_percent"], 100.0)
        self.assertEqual(result["tensor_types"][0]["payload_bytes"], (4096 * 4096 // 32) * 18)


    def test_reports_default_and_explicit_gguf_alignment_and_data_offset(self):
        default_path = self.write(_gguf([("general.architecture", 8, _string("llama"))], [("weight", (32,), 2, 0)]))
        default_result = inspect_gguf(default_path)
        self.assertEqual(default_result["alignment_bytes"], 32)
        self.assertEqual(default_result["tensor_data_offset_bytes"] % 32, 0)
        self.assertEqual(default_result["tensor_data_section_bytes"], 64)
        custom_path = self.write(_gguf([("general.architecture", 8, _string("llama")), ("general.alignment", 4, _u32(64))], [("weight", (32,), 2, 64)]))
        custom_result = inspect_gguf(custom_path)
        self.assertEqual(custom_result["alignment_bytes"], 64)
        self.assertEqual(custom_result["tensor_data_offset_bytes"] % 64, 0)
        self.assertEqual(custom_result["tensor_data_section_bytes"], 64)

    def test_rejects_invalid_gguf_alignment_and_unaligned_tensor_offsets(self):
        invalid_alignment = self.write(_gguf([("general.architecture", 8, _string("llama")), ("general.alignment", 4, _u32(24))], [("weight", (32,), 2, 0)]))
        with self.assertRaisesRegex(ValueError, "general.alignment"):
            inspect_gguf(invalid_alignment)
        wrong_type = self.write(_gguf([("general.architecture", 8, _string("llama")), ("general.alignment", 10, struct.pack("<Q", 32))], [("weight", (32,), 2, 0)]))
        with self.assertRaisesRegex(ValueError, "UINT32"):
            inspect_gguf(wrong_type)
        unaligned_offset = self.write(_gguf([("general.architecture", 8, _string("llama"))], [("weight", (32,), 2, 8)]))
        with self.assertRaisesRegex(ValueError, "not aligned"):
            inspect_gguf(unaligned_offset)

    def test_iq4_xs_layout_used_by_local_model_is_256_elements_and_136_bytes(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("qwen3")),
        ], [("model.weight", (256,), 23, 0)]))
        result = inspect_gguf(path)
        self.assertEqual(result["tensor_types"][0]["type"], "IQ4_XS")
        self.assertEqual(result["tensor_types"][0]["payload_bytes"], 136)
        self.assertEqual(result["tensor_payload_bytes"], 136)
        self.assertTrue(result["tensor_payload_complete"])

    def test_removed_runtime_repacked_types_are_named_but_not_estimated(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
        ], [("removed.weight", (32,), 31, 0)]))
        result = inspect_gguf(path)
        self.assertEqual(result["unsupported_tensor_types"], ["Q4_0_4_4_REMOVED"])
        self.assertIsNone(result["tensor_types"][0]["payload_bytes"])

    def test_current_ggml_q8_1_q2_0_and_f8_layouts(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
        ], [
            ("q8_1.weight", (32,), 9, 0),
            ("q2_0.weight", (64,), 42, 0),
            ("f8.weight", (3, 2), 43, 0),
        ]))
        result = inspect_gguf(path)
        by_type = {item["type"]: item for item in result["tensor_types"]}
        self.assertEqual(by_type["Q8_1"]["payload_bytes"], 36)
        self.assertEqual(by_type["Q2_0"]["payload_bytes"], 18)
        self.assertEqual(by_type["F8_E4M3"]["payload_bytes"], 6)
        self.assertTrue(result["tensor_payload_complete"])

    def test_removed_legacy_ggml_types_are_named_but_not_estimated(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
        ], [("legacy.weight", (32,), 4, 0)]))
        result = inspect_gguf(path)
        self.assertEqual(result["unsupported_tensor_types"], ["Q4_2_REMOVED"])
        self.assertIsNone(result["tensor_types"][0]["payload_bytes"])

    def test_unknown_tensor_encoding_is_reported_as_partial_not_guessed(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
        ], [("unknown.weight", (128,), 999, 0)]))
        result = inspect_gguf(path)
        self.assertFalse(result["tensor_payload_complete"])
        self.assertEqual(result["tensor_payload_bytes"], 0)
        self.assertEqual(result["tensor_payload_parameter_coverage_percent"], 0.0)
        self.assertEqual(result["unsupported_tensor_types"], ["TYPE_999"])
        self.assertIsNone(result["tensor_types"][0]["payload_bytes"])

    def test_quantized_tensor_shape_must_fit_complete_blocks(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
        ], [("misaligned.weight", (33,), 2, 0)]))
        result = inspect_gguf(path)
        self.assertFalse(result["tensor_payload_complete"])
        self.assertEqual(result["unsupported_tensor_types"], ["Q4_0"])
        self.assertEqual(result["tensor_payload_bytes"], 0)

    def test_rejects_quantized_rows_that_are_not_block_aligned_even_when_total_is(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
        ], [("row_misaligned.weight", (16, 64), 2, 0)]))
        result = inspect_gguf(path)
        self.assertFalse(result["tensor_payload_complete"])
        self.assertEqual(result["tensor_payload_parameter_coverage_percent"], 0.0)
        self.assertEqual(result["unsupported_tensor_types"], ["Q4_0"])

    def test_rejects_invalid_tensor_dimensions_and_excessive_tensor_count(self):
        invalid = self.write(_gguf([("general.architecture", 8, _string("llama"))], [
            ("bad", (0,), 0, 0),
        ]))
        with self.assertRaisesRegex(ValueError, "invalid dimension"):
            inspect_gguf(invalid)
        too_many = b"GGUF" + struct.pack("<IQQ", 3, 100001, 0)
        with self.assertRaisesRegex(ValueError, "tensor count"):
            inspect_gguf(self.write(too_many))

    def test_explicit_key_length_takes_precedence(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("llama")),
            ("llama.attention.key_length", 4, _u32(128)),
            ("llama.embedding_length", 4, _u32(4096)),
            ("llama.attention.head_count", 4, _u32(32)),
        ]))
        self.assertEqual(inspect_gguf(path)["head_dim"], 128)

    def test_missing_optional_metadata_stays_unknown(self):
        path = self.write(_gguf([("general.architecture", 8, _string("custom"))]))
        result = inspect_gguf(path)
        self.assertIsNone(result["layers"])
        self.assertIsNone(result["kv_heads"])
        self.assertIsNone(result["head_dim"])

    def test_rejects_non_gguf_and_unsupported_version(self):
        with self.assertRaisesRegex(ValueError, "not a GGUF"):
            inspect_gguf(self.write(b"NOPE" + b"\\0" * 32))
        with self.assertRaisesRegex(ValueError, "Unsupported GGUF version"):
            inspect_gguf(self.write(b"GGUF" + struct.pack("<IQQ", 99, 0, 0)))

    def test_rejects_truncated_and_oversized_metadata(self):
        with self.assertRaisesRegex(ValueError, "truncated"):
            inspect_gguf(self.write(b"GGUF" + struct.pack("<IQQ", 3, 0, 1)))
        with self.assertRaisesRegex(ValueError, "inspection limit"):
            inspect_gguf(self.write(b"GGUF" + struct.pack("<IQQ", 3, 0, 100001)))

    def test_rejects_missing_architecture(self):
        path = self.write(_gguf([("llama.block_count", 4, _u32(32))]))
        with self.assertRaisesRegex(ValueError, "general.architecture"):
            inspect_gguf(path)


if __name__ == "__main__":
    unittest.main()
