import struct
import tempfile
import unittest
from pathlib import Path

from evo_experiments.gguf import inspect_gguf


def _gguf(metadata):
    entries = []
    for key, value_type, value in metadata:
        encoded = key.encode()
        entries.append(struct.pack("<Q", len(encoded)) + encoded + struct.pack("<I", value_type) + value)
    return b"GGUF" + struct.pack("<IQQ", 3, 0, len(entries)) + b"".join(entries)


def _u32(value):
    return struct.pack("<I", value)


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

    def test_extracts_architecture_and_derives_head_dimension(self):
        path = self.write(_gguf([
            ("general.architecture", 8, _string("qwen3")),
            ("qwen3.block_count", 4, _u32(64)),
            ("qwen3.embedding_length", 4, _u32(4096)),
            ("qwen3.attention.head_count", 4, _u32(32)),
            ("qwen3.attention.head_count_kv", 4, _u32(8)),
            ("qwen3.context_length", 4, _u32(32768)),
        ]))
        result = inspect_gguf(path)
        self.assertEqual(result["architecture"], "qwen3")
        self.assertEqual(result["layers"], 64)
        self.assertEqual(result["kv_heads"], 8)
        self.assertEqual(result["head_dim"], 128)
        self.assertEqual(result["trained_context_length"], 32768)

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
