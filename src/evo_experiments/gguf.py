"""Bounded, read-only extraction of architecture metadata from GGUF headers."""
from pathlib import Path
import struct

MAX_HEADER_BYTES = 16 * 1024 * 1024
MAX_STRING_BYTES = 1024 * 1024
MAX_METADATA_ENTRIES = 100_000
MAX_ARRAY_ITEMS = 1_000_000

_TYPES = {
    0: ("B", 1), 1: ("b", 1), 2: ("H", 2), 3: ("h", 2),
    4: ("I", 4), 5: ("i", 4), 6: ("f", 4), 7: ("?", 1),
    10: ("Q", 8), 11: ("q", 8), 12: ("d", 8),
}


class _Reader:
    def __init__(self, stream, file_size):
        self.stream = stream
        self.file_size = file_size

    def read(self, size):
        if size < 0 or self.stream.tell() + size > min(self.file_size, MAX_HEADER_BYTES):
            raise ValueError("GGUF metadata header exceeds the inspection limit or is truncated")
        data = self.stream.read(size)
        if len(data) != size:
            raise ValueError("GGUF metadata header is truncated")
        return data

    def unpack(self, fmt):
        return struct.unpack("<" + fmt, self.read(struct.calcsize("<" + fmt)))[0]

    def string(self):
        length = self.unpack("Q")
        if length > MAX_STRING_BYTES:
            raise ValueError("GGUF metadata string exceeds the inspection limit")
        try:
            return self.read(length).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("GGUF metadata contains invalid UTF-8") from exc

    def skip_value(self, value_type):
        if value_type in _TYPES:
            self.read(_TYPES[value_type][1])
            return
        if value_type == 8:
            self.string()
            return
        if value_type == 9:
            element_type = self.unpack("I")
            count = self.unpack("Q")
            if count > MAX_ARRAY_ITEMS:
                raise ValueError("GGUF metadata array exceeds the inspection limit")
            if element_type == 8:
                for _ in range(count):
                    self.string()
            elif element_type in _TYPES:
                self.read(count * _TYPES[element_type][1])
            else:
                raise ValueError("GGUF metadata contains an unsupported array type")
            return
        raise ValueError("GGUF metadata contains an unsupported value type")

    def value(self, value_type):
        if value_type in _TYPES:
            fmt = _TYPES[value_type][0]
            return struct.unpack("<" + fmt, self.read(_TYPES[value_type][1]))[0]
        if value_type == 8:
            return self.string()
        self.skip_value(value_type)
        return None


def inspect_gguf(path):
    """Read only the bounded GGUF header; never load tensor data or modify the file."""
    model_path = Path(path).expanduser()
    try:
        resolved = model_path.resolve(strict=True)
        if not resolved.is_file():
            raise ValueError("Model path must identify a regular GGUF file")
        file_size = resolved.stat().st_size
        with resolved.open("rb") as stream:
            reader = _Reader(stream, file_size)
            if reader.read(4) != b"GGUF":
                raise ValueError("The selected file is not a GGUF model")
            version = reader.unpack("I")
            if version not in (2, 3):
                raise ValueError(f"Unsupported GGUF version: {version}")
            tensor_count = reader.unpack("Q")
            metadata_count = reader.unpack("Q")
            if metadata_count > MAX_METADATA_ENTRIES:
                raise ValueError("GGUF metadata entry count exceeds the inspection limit")
            metadata = {}
            wanted_suffixes = {
                "context_length", "block_count", "embedding_length",
                "attention.head_count", "attention.head_count_kv",
                "attention.key_length", "attention.value_length",
            }
            for _ in range(metadata_count):
                key = reader.string()
                value_type = reader.unpack("I")
                suffix = key.split(".", 1)[-1]
                value = reader.value(value_type)
                if key == "general.architecture" or suffix in wanted_suffixes:
                    metadata[key] = value
            header_bytes_read = stream.tell()
    except FileNotFoundError as exc:
        raise ValueError("The model file does not exist") from exc
    except OSError as exc:
        raise ValueError(f"Unable to read model file: {exc}") from exc

    architecture = metadata.get("general.architecture")
    if not isinstance(architecture, str) or not architecture or len(architecture) > 100:
        raise ValueError("GGUF metadata does not contain a valid general.architecture")
    prefix = architecture + "."

    def positive_int(suffix):
        value = metadata.get(prefix + suffix)
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None

    layers = positive_int("block_count")
    kv_heads = positive_int("attention.head_count_kv") or positive_int("attention.head_count")
    head_dim = positive_int("attention.key_length")
    if head_dim is None:
        embedding = positive_int("embedding_length")
        attention_heads = positive_int("attention.head_count")
        if embedding and attention_heads and embedding % attention_heads == 0:
            head_dim = embedding // attention_heads
    return {
        "format": "GGUF", "version": version, "tensor_count": tensor_count,
        "architecture": architecture, "layers": layers, "kv_heads": kv_heads,
        "head_dim": head_dim, "trained_context_length": positive_int("context_length"),
        "metadata_bytes_read": header_bytes_read,
        "source": "GGUF header metadata",
        "limitations": [
            "Trained context length is model metadata, not the runtime's active context setting.",
            "KV cache element types, runtime buffers, GPU offload, and actual residency are not inferred.",
            "Only architecture fields explicitly present or safely derivable from the header are returned.",
        ],
    }
