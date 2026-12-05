"""Bounded, read-only extraction of architecture metadata from GGUF headers."""
from pathlib import Path
import re
import struct

MAX_HEADER_BYTES = 16 * 1024 * 1024
MAX_STRING_BYTES = 1024 * 1024
MAX_METADATA_ENTRIES = 100_000
MAX_ARRAY_ITEMS = 1_000_000
MAX_TENSORS = 100_000
_TENSOR_TYPES = {
    0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 4: "Q4_2_REMOVED", 5: "Q4_3_REMOVED",
    6: "Q5_0", 7: "Q5_1", 8: "Q8_0", 9: "Q8_1", 10: "Q2_K",
    11: "Q3_K", 12: "Q4_K", 13: "Q5_K", 14: "Q6_K", 15: "Q8_K",
    16: "IQ2_XXS", 17: "IQ2_XS", 18: "IQ3_XXS", 19: "IQ1_S",
    20: "IQ4_NL", 21: "IQ3_S", 22: "IQ2_S", 23: "IQ4_XS",
    24: "I8", 25: "I16", 26: "I32", 27: "I64", 28: "F64",
    29: "IQ1_M", 30: "BF16",
    31: "Q4_0_4_4_REMOVED", 32: "Q4_0_4_8_REMOVED", 33: "Q4_0_8_8_REMOVED",
    34: "TQ1_0", 35: "TQ2_0",
    36: "IQ4_NL_4_4_REMOVED", 37: "IQ4_NL_4_8_REMOVED", 38: "IQ4_NL_8_8_REMOVED",
    39: "MXFP4", 40: "NVFP4", 41: "Q1_0", 42: "Q2_0", 43: "F8_E4M3",
}

# (elements per block, bytes per block) for GGML tensor encodings whose
# storage layouts are stable and explicitly known here. Unknown/new encodings
# remain unestimated rather than being guessed.
_TENSOR_BLOCK_LAYOUTS = {
    0: (1, 4), 1: (1, 2), 2: (32, 18), 3: (32, 20),
    6: (32, 22), 7: (32, 24), 8: (32, 34), 9: (32, 36),
    10: (256, 84), 11: (256, 110), 12: (256, 144),
    13: (256, 176), 14: (256, 210), 15: (256, 292),
    16: (256, 66), 17: (256, 74), 18: (256, 98),
    19: (256, 50), 20: (32, 18), 21: (256, 110),
    22: (256, 82), 23: (256, 136), 24: (1, 1),
    25: (1, 2), 26: (1, 4), 27: (1, 8), 28: (1, 8),
    29: (256, 56), 30: (1, 2), 34: (256, 54), 35: (256, 66),
    39: (32, 17), 40: (64, 36), 41: (128, 18),
    42: (64, 18), 43: (1, 1),
}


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
                "expert_count", "expert_used_count", "expert_shared_count",
                "expert_feed_forward_length",
            }
            wanted_keys = {"split.no", "split.count", "split.tensors.count"}
            for _ in range(metadata_count):
                key = reader.string()
                value_type = reader.unpack("I")
                if key == "general.alignment" and value_type != 4:
                    raise ValueError("GGUF general.alignment must use the UINT32 metadata type")
                suffix = key.split(".", 1)[-1]
                value = reader.value(value_type)
                if key in {"general.architecture", "general.alignment"} or key in wanted_keys or suffix in wanted_suffixes:
                    metadata[key] = value
            if tensor_count > MAX_TENSORS:
                raise ValueError("GGUF tensor count exceeds the inspection limit")
            alignment = metadata.get("general.alignment", 32)
            if type(alignment) is not int or alignment < 8 or alignment % 8 != 0 or alignment & (alignment - 1):
                raise ValueError("GGUF general.alignment must be a power of two and a multiple of 8")
            tensor_types = {}
            parameter_count = 0
            tensor_payload_bytes = 0
            tensor_payload_parameter_count = 0
            unsupported_tensor_types = set()
            tensor_names = []
            layer_payloads = {}
            shared_tensor_payload_bytes = 0
            shared_payload_complete = True
            expert_tensor_payload_bytes = 0
            expert_payload_complete = True
            for _ in range(tensor_count):
                tensor_name = reader.string()
                tensor_names.append(tensor_name)
                dimensions = reader.unpack("I")
                if not 1 <= dimensions <= 8:
                    raise ValueError("GGUF tensor has an invalid dimension count")
                shape = [reader.unpack("Q") for _ in range(dimensions)]
                if any(dimension <= 0 for dimension in shape):
                    raise ValueError("GGUF tensor has an invalid dimension")
                tensor_type = reader.unpack("I")
                tensor_offset = reader.unpack("Q")  # Relative to the aligned tensor data section.
                if tensor_offset % alignment:
                    raise ValueError("GGUF tensor data offset is not aligned to general.alignment")
                parameters = 1
                for dimension in shape:
                    parameters *= dimension
                    if parameters > (1 << 63) - 1:
                        raise ValueError("GGUF tensor parameter count exceeds the inspection limit")
                parameter_count += parameters
                if parameter_count > (1 << 63) - 1:
                    raise ValueError("GGUF model parameter count exceeds the inspection limit")
                item = tensor_types.setdefault(tensor_type, {
                    "tensor_count": 0, "parameter_count": 0,
                    "payload_bytes": 0, "payload_complete": True,
                })
                item["tensor_count"] += 1
                item["parameter_count"] += parameters
                layer_match = re.search(r"(?:^|\.)blk\.(\d+)\.", tensor_name)
                layer_index = int(layer_match.group(1)) if layer_match else None
                is_expert_tensor = "exps" in tensor_name.casefold() or "expert" in tensor_name.casefold()
                layer_item = None
                if layer_index is not None:
                    layer_item = layer_payloads.setdefault(layer_index, {
                        "tensor_count": 0, "payload_bytes": 0,
                        "expert_payload_bytes": 0, "non_expert_payload_bytes": 0,
                        "payload_complete": True,
                    })
                    layer_item["tensor_count"] += 1
                layout = _TENSOR_BLOCK_LAYOUTS.get(tensor_type)
                # Quantized rows must each contain whole blocks; total element
                # divisibility alone would accept invalid row shapes.
                if layout is None or shape[0] % layout[0] != 0:
                    item["payload_complete"] = False
                    unsupported_tensor_types.add(tensor_type)
                    if layer_item is not None:
                        layer_item["payload_complete"] = False
                    else:
                        shared_payload_complete = False
                    if is_expert_tensor:
                        expert_payload_complete = False
                else:
                    payload_bytes = (parameters // layout[0]) * layout[1]
                    if payload_bytes > (1 << 63) - 1 or tensor_payload_bytes + payload_bytes > (1 << 63) - 1:
                        raise ValueError("GGUF tensor payload size exceeds the inspection limit")
                    item["payload_bytes"] += payload_bytes
                    tensor_payload_bytes += payload_bytes
                    tensor_payload_parameter_count += parameters
                    if layer_item is not None:
                        layer_item["payload_bytes"] += payload_bytes
                        if is_expert_tensor:
                            layer_item["expert_payload_bytes"] += payload_bytes
                        else:
                            layer_item["non_expert_payload_bytes"] += payload_bytes
                    else:
                        shared_tensor_payload_bytes += payload_bytes
                    if is_expert_tensor:
                        expert_tensor_payload_bytes += payload_bytes
            header_bytes_read = stream.tell()
            tensor_data_offset = ((header_bytes_read + alignment - 1) // alignment) * alignment if tensor_count else None
            if tensor_count and tensor_data_offset > file_size:
                raise ValueError("GGUF tensor data section begins beyond the end of the file")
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
    type_inventory = []
    for tensor_type, counts in sorted(
        tensor_types.items(), key=lambda pair: pair[1]["parameter_count"], reverse=True
    )[:16]:
        type_inventory.append({
            "type": _TENSOR_TYPES.get(tensor_type, f"TYPE_{tensor_type}"),
            "tensor_count": counts["tensor_count"],
            "parameter_count": counts["parameter_count"],
            "payload_bytes": counts["payload_bytes"] if counts["payload_complete"] else None,
            "parameter_share_percent": round(
                counts["parameter_count"] / parameter_count * 100, 2
            ) if parameter_count else None,
        })
    return {
        "format": "GGUF", "version": version, "tensor_count": tensor_count,
        "file_size_bytes": file_size, "parameter_count": parameter_count,
        "tensor_names": tensor_names,
        "split_no": metadata.get("split.no"),
        "split_count": metadata.get("split.count"),
        "tensor_payload_bytes": tensor_payload_bytes,
        "tensor_payload_complete": not unsupported_tensor_types,
        "tensor_payload_parameter_coverage_percent": round(
            tensor_payload_parameter_count / parameter_count * 100, 2
        ) if parameter_count else None,
        "unsupported_tensor_types": [
            _TENSOR_TYPES.get(tensor_type, f"TYPE_{tensor_type}")
            for tensor_type in sorted(unsupported_tensor_types)
        ],
        "tensor_types": type_inventory,
        "layer_payloads": [
            {"layer": layer, **values}
            for layer, values in sorted(layer_payloads.items())
        ],
        "layer_payloads_complete": all(item["payload_complete"] for item in layer_payloads.values()),
        "shared_tensor_payload_bytes": shared_tensor_payload_bytes if shared_payload_complete else None,
        "expert_tensor_payload_bytes": expert_tensor_payload_bytes if expert_payload_complete else None,
        "architecture": architecture, "layers": layers, "kv_heads": kv_heads,
        "head_dim": head_dim, "trained_context_length": positive_int("context_length"),
        "expert_count": positive_int("expert_count"),
        "expert_used_count": positive_int("expert_used_count"),
        "expert_shared_count": positive_int("expert_shared_count"),
        "expert_feed_forward_length": positive_int("expert_feed_forward_length"),
        "metadata_bytes_read": header_bytes_read,
        "alignment_bytes": alignment,
        "tensor_data_offset_bytes": tensor_data_offset,
        "tensor_data_section_bytes": file_size - tensor_data_offset if tensor_data_offset is not None else None,
        "source": "GGUF header metadata",
        "limitations": [
            "Trained context length is model metadata, not the runtime's active context setting.",
            "KV cache element types, runtime buffers, GPU offload, and actual residency are not inferred.",
            "Tensor payload bytes are calculated only for explicitly supported GGML block layouts; unknown encodings or non-divisible block shapes remain unestimated.",
            "Tensor payload totals exclude inter-tensor alignment padding, metadata, runtime buffers, and allocator overhead; they are not resident VRAM estimates.",
            "Tensor type names are reported from known GGML type identifiers; unknown identifiers remain numeric labels.",
            "Only architecture fields explicitly present or safely derivable from the header are returned.",
        ],
    }


def inspect_gguf_set(paths):
    """Aggregate a complete, metadata-consistent GGUF shard set without loading tensor data."""
    candidates = [Path(value).expanduser().resolve(strict=True) for value in paths]
    if not candidates or len(candidates) > 256 or len(set(candidates)) != len(candidates):
        raise ValueError("A unique GGUF shard set containing 1-256 files is required")
    inspected = [inspect_gguf(path) for path in candidates]
    if len(inspected) == 1:
        item = inspected[0]
        declared_count = item.get("split_count")
        declared_no = item.get("split_no")
        if declared_count not in (None, 1) or declared_no not in (None, 0):
            raise ValueError("The selected GGUF file declares that it belongs to a multi-file shard set")
        item.pop("tensor_names", None)
        item["shard_count"] = 1
        item["shard_files"] = [str(candidates[0])]
        return item

    expected_count = len(inspected)
    first = inspected[0]
    identity_keys = (
        "version", "architecture", "layers", "kv_heads", "head_dim",
        "trained_context_length", "expert_count", "expert_used_count",
        "expert_shared_count", "expert_feed_forward_length",
    )
    for item in inspected:
        if any(item.get(key) != first.get(key) for key in identity_keys):
            raise ValueError("GGUF shards disagree on architecture or model dimensions")
        if item.get("split_count") != expected_count or not isinstance(item.get("split_no"), int):
            raise ValueError("GGUF shard metadata does not declare the complete selected shard count")
    shard_numbers = [item["split_no"] for item in inspected]
    if sorted(shard_numbers) != list(range(expected_count)):
        raise ValueError("GGUF shard numbers are missing, duplicated, or outside the declared set")
    if any(item.get("tensor_payload_complete") is not True for item in inspected):
        raise ValueError("At least one GGUF shard contains unsupported tensor encodings")
    seen_names = set()
    combined_layers = {}
    combined = {
        "tensor_count": 0, "parameter_count": 0, "tensor_payload_bytes": 0,
        "shared_tensor_payload_bytes": 0, "expert_tensor_payload_bytes": 0,
        "unsupported_tensor_types": set(), "file_size_bytes": 0,
    }
    for item in inspected:
        names = item.get("tensor_names")
        if not isinstance(names, list) or len(names) != item.get("tensor_count"):
            raise ValueError("A GGUF shard has incomplete tensor identity metadata")
        if any(name in seen_names for name in names):
            raise ValueError("GGUF shard set contains duplicate tensor names")
        seen_names.update(names)
        combined["tensor_count"] += item["tensor_count"]
        combined["parameter_count"] += item["parameter_count"]
        combined["tensor_payload_bytes"] += item["tensor_payload_bytes"]
        combined["shared_tensor_payload_bytes"] += item["shared_tensor_payload_bytes"]
        combined["expert_tensor_payload_bytes"] += item["expert_tensor_payload_bytes"]
        combined["file_size_bytes"] += item["file_size_bytes"]
        combined["unsupported_tensor_types"].update(item.get("unsupported_tensor_types", []))
        for layer in item.get("layer_payloads", []):
            index = layer["layer"]
            target = combined_layers.setdefault(index, {
                "layer": index, "tensor_count": 0, "payload_bytes": 0,
                "expert_payload_bytes": 0, "non_expert_payload_bytes": 0,
                "payload_complete": True,
            })
            target["tensor_count"] += layer["tensor_count"]
            target["payload_bytes"] += layer["payload_bytes"]
            target["expert_payload_bytes"] += layer["expert_payload_bytes"]
            target["non_expert_payload_bytes"] += layer["non_expert_payload_bytes"]
            target["payload_complete"] = target["payload_complete"] and layer["payload_complete"]
    if sorted(combined_layers) != list(range(first["layers"])):
        raise ValueError("GGUF shard set does not contain complete tensor payloads for every transformer layer")
    return {
        **first,
        "tensor_count": combined["tensor_count"],
        "parameter_count": combined["parameter_count"],
        "tensor_payload_bytes": combined["tensor_payload_bytes"],
        "tensor_payload_complete": True,
        "shared_tensor_payload_bytes": combined["shared_tensor_payload_bytes"],
        "expert_tensor_payload_bytes": combined["expert_tensor_payload_bytes"],
        "file_size_bytes": combined["file_size_bytes"],
        "unsupported_tensor_types": sorted(combined["unsupported_tensor_types"]),
        "layer_payloads": [combined_layers[index] for index in sorted(combined_layers)],
        "layer_payloads_complete": all(item["payload_complete"] for item in combined_layers.values()),
        "shard_count": expected_count,
        "shard_files": [str(path) for _, path in sorted(zip(shard_numbers, candidates))],
        "tensor_names": None,
        "source": "aggregated GGUF shard headers",
        "limitations": list(first.get("limitations", [])) + [
            "Per-layer tensor payloads were aggregated across every shard after validating split numbering, metadata identity, and unique tensor names."
        ],
    }
