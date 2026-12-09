import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from evo_core.model_browser_api import (
    DEFAULT_PROBE_PORTS,
    build_model_browser_api,
    fetch_huggingface_search,
    probe_local_model_servers,
    scan_model_inventory,
)


def _write(path: Path, content: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


class _Response:
    def __init__(self, payload, url):
        self._payload = payload
        self._url = url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def geturl(self):
        return self._url

    def read(self, size=-1):
        return self._payload[:size]


def _opener_factory(payload):
    def request_json(url, timeout=0):
        return _Response(payload, url)
    return request_json


class InventoryScanTests(unittest.TestCase):
    def test_finds_basalt_pack_gguf_set_and_safetensors_repo_on_real_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = _write(root / "dest" / "jesdga--Qwen4-35B-A3B-Basalt"
                          / "6c7102b35b5ab96076652f771ad25fb6df8d5062"
                          / "Qwen4-35B-A3B-NVFP4.basalt", "p" * 10)
            gguf_dir = root / "dest" / "Qwen3-8B-GGUF"
            _write(gguf_dir / "model-00001-of-00002.gguf", "g" * 7)
            _write(gguf_dir / "model-00002-of-00002.gguf", "g" * 5)
            st_dir = root / "dest" / "all-MiniLM-L6-v2"
            _write(st_dir / "config.json", "{}")
            _write(st_dir / "model.safetensors", "s" * 9)
            report = scan_model_inventory(roots=[{"path": str(root / "dest"),
                                                  "label": "Evo acquisition destination"}])
            items = {item["name"]: item for item in report["items"]}
            self.assertIn("Qwen4-35B-A3B-NVFP4", items)
            self.assertEqual(items["Qwen4-35B-A3B-NVFP4"]["format"], "basalt")
            self.assertEqual(items["Qwen4-35B-A3B-NVFP4"]["path"], str(pack))
            self.assertEqual(items["Qwen4-35B-A3B-NVFP4"]["size_bytes"], 10)
            self.assertEqual(items["Qwen3-8B-GGUF"]["format"], "gguf")
            self.assertEqual(items["Qwen3-8B-GGUF"]["files"], 2)
            self.assertEqual(items["Qwen3-8B-GGUF"]["size_bytes"], 12)
            self.assertEqual(items["all-MiniLM-L6-v2"]["format"], "safetensors")
            self.assertEqual(report["scanned_roots"][0]["status"], "scanned")
            self.assertEqual(report["scanned_roots"][0]["found"], 3)

    def test_hf_cache_reports_populated_snapshots_and_skips_empty_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp)
            live = hub / "models--Qwen--Qwen3-8B-GGUF" / "snapshots" / "abc123"
            _write(live / "model-00001.gguf", "g" * 6)
            _write(live / "config.json", "{}")
            empty = hub / "models--axolotl-ai-co--Qwen3.8-Flash-Next-GGUF"
            (empty / "snapshots").mkdir(parents=True)
            report = scan_model_inventory(roots=[{"path": str(hub),
                                                  "label": "Hugging Face cache"}])
            names = [item["name"] for item in report["items"]]
            self.assertIn("Qwen/Qwen3-8B-GGUF", names)
            self.assertNotIn("axolotl-ai-co/Qwen3.8-Flash-Next-GGUF", names)
            item = next(i for i in report["items"] if i["name"] == "Qwen/Qwen3-8B-GGUF")
            self.assertEqual(item["format"], "gguf")
            self.assertEqual(item["size_bytes"], 6)

    def test_ollama_manifests_are_reported_with_tag_and_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = Path(tmp)
            manifest = models / "manifests" / "registry.ollama.ai" / "library" / "nomic-embed-text" / "latest"
            _write(manifest, json.dumps({"layers": [{"digest": "sha256:x", "size": 1234}]}))
            report = scan_model_inventory(roots=[{"path": str(models),
                                                  "label": "Ollama models"}])
            self.assertEqual(len(report["items"]), 1)
            item = report["items"][0]
            self.assertEqual(item["name"], "library/nomic-embed-text:latest")
            self.assertEqual(item["format"], "ollama")
            self.assertEqual(item["size_bytes"], 1234)
    def test_profile_record_directories_and_single_model_files_are_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = sqlite3.connect(":memory:")
            connection.execute("CREATE TABLE runtime_profiles (id TEXT, model_file TEXT)")
            lone = _write(Path(tmp) / "manual" / "Qwen4-35B-A3B-NVFP4.basalt", "b" * 4)
            dir_model = _write(Path(tmp) / "records" / "SomeModel" / "model.safetensors", "s" * 3)
            _write(Path(tmp) / "records" / "SomeModel" / "config.json", "{}")
            connection.execute("INSERT INTO runtime_profiles VALUES ('p1', ?)", (str(lone),))
            connection.execute("INSERT INTO runtime_profiles VALUES ('p2', ?)", (str(dir_model),))
            connection.commit()
            roots = [{"path": str(Path(tmp) / "empty"), "label": "Evo acquisition destination"}]
            report = scan_model_inventory(roots=roots, profile_model_files=[
                str(lone), str(dir_model), str(Path(tmp) / "gone" / "x.basalt")])
            names = {item["name"] for item in report["items"]}
            self.assertIn("Qwen4-35B-A3B-NVFP4", names)
            self.assertIn("SomeModel", names)
            labels = {item["root_label"] for item in report["items"]}
            self.assertIn("Runtime profile record", labels)

    def test_symlinked_directories_are_not_traversed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = _write(Path(tmp) / "outside" / "secret.gguf", "g" * 8)
            (root / "dest").mkdir()
            (root / "dest" / "link").symlink_to(Path(tmp) / "outside", target_is_directory=True)
            report = scan_model_inventory(roots=[{"path": str(root / "dest"),
                                                  "label": "Evo acquisition destination"}])
            self.assertEqual(report["items"], [])
            self.assertTrue(outside.is_file())

    def test_missing_roots_are_reported_honestly_not_as_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = scan_model_inventory(roots=[
                {"path": str(Path(tmp) / "nowhere"), "label": "Evo acquisition destination"}])
            self.assertEqual(report["items"], [])
            root_entry = report["scanned_roots"][0]
            self.assertEqual(root_entry["status"], "missing")
            self.assertIn("not present", root_entry["note"])

    def test_scan_policy_is_stated_in_the_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = scan_model_inventory(roots=[{"path": tmp, "label": "x"}])
            self.assertIn("Read-only", report["scan_policy"])
            self.assertIn("no content hashing", report["scan_policy"])


class HfSearchTests(unittest.TestCase):
    _HARDWARE = {
        "gpu_name": "Test GPU", "gpu_memory_total_mib": 24_000,
        "gpu_memory_used_mib": 4_000, "ram_total_bytes": 64 << 30,
        "ram_available_bytes": 32 << 30, "sampled_at": "2026-12-08T00:00:00+00:00",
    }

    def test_parses_results_and_computes_weight_only_fit_estimates(self):
        payload = json.dumps([
            {"id": "Qwen/Qwen4-35B-A3B", "downloads": 155_467, "likes": 900,
             "tags": ["transformers", "qwen4"],
             "safetensors": {"parameters": {"BF16": 56_823_261_808}, "total": 56_823_261_843}},
            {"id": "ggml-org/Qwen4-35B-A3B-GGUF", "downloads": 100, "likes": 5,
             "tags": ["gguf"]},
        ]).encode()
        result = fetch_huggingface_search(
            "qwen4", limit=5, request_json=_opener_factory(payload),
            hardware=dict(self._HARDWARE))
        first = result["results"][0]
        self.assertEqual(first["id"], "Qwen/Qwen4-35B-A3B")
        self.assertEqual(first["params_total"], 56_823_261_843)
        estimate = first["fit_estimate"]
        self.assertEqual(estimate["basis"], "weights_only_estimate")
        # 56.8B params: Q4 ~34 GB vs 20 GiB free VRAM + 32 GiB RAM -> offload verdict.
        self.assertEqual(estimate["verdict"], "fits_with_offload")
        self.assertGreater(estimate["q4_weight_bytes"], 0)
        gguf_row = result["results"][1]
        self.assertEqual(gguf_row["fit_estimate"]["verdict"], "unknown")
        self.assertIn("GGUF", gguf_row["fit_estimate"]["note"])

    def test_unreachable_network_is_an_explicit_error_not_an_empty_list(self):
        def failing(url, timeout=0):
            raise OSError("network down")
        with self.assertRaises(Exception) as ctx:
            fetch_huggingface_search("llama", request_json=failing,
                                     hardware=dict(self._HARDWARE))
        self.assertIn("unreachable", str(ctx.exception).lower())

    def test_empty_query_is_rejected(self):
        with self.assertRaises(ValueError):
            fetch_huggingface_search("   ", request_json=_opener_factory(b"[]"),
                                     hardware=dict(self._HARDWARE))
class LocalModelServerProbeTests(unittest.TestCase):
    @staticmethod
    def _serve(handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    def test_probe_finds_a_real_openai_compatible_server_and_never_claims_ownership(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/v1/models":
                    body = json.dumps({"data": [{"id": "Qwen4-35B-A3B",
                                                 "owned_by": "basalt"}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()
            def log_message(self, *args):
                pass
        server = self._serve(Handler)
        try:
            result = probe_local_model_servers(ports=[server.server_address[1]])
            self.assertEqual(len(result["servers"]), 1)
            entry = result["servers"][0]
            self.assertEqual(entry["kind"], "openai_compatible")
            self.assertEqual(entry["model_ids"], ["Qwen4-35B-A3B"])
            self.assertFalse(entry["owned"])
            self.assertIn("not own", entry["note"].lower())
        finally:
            server.shutdown()
            server.server_close()

    def test_probe_classifies_an_ollama_endpoint(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/api/tags":
                    body = json.dumps({"models": [{"name": "nomic-embed-text",
                                                   "size": 274}]}).encode()
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()
            def log_message(self, *args):
                pass
        server = self._serve(Handler)
        try:
            result = probe_local_model_servers(ports=[server.server_address[1]])
            entry = result["servers"][0]
            self.assertEqual(entry["kind"], "ollama")
            self.assertEqual(entry["model_ids"], ["nomic-embed-text"])
        finally:
            server.shutdown()
            server.server_close()

    def test_closed_ports_are_recorded_as_closed(self):
        import socket
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        closed_port = probe.getsockname()[1]
        probe.close()
        result = probe_local_model_servers(ports=[closed_port])
        self.assertEqual(result["servers"], [])
        self.assertEqual(result["probed"][0]["state"], "closed")

    def test_default_probe_ports_cover_the_common_model_apis(self):
        self.assertIn(11434, DEFAULT_PROBE_PORTS)
        self.assertIn(8080, DEFAULT_PROBE_PORTS)
        self.assertIn(8000, DEFAULT_PROBE_PORTS)


class RouterWiringTests(unittest.TestCase):
    def test_router_serves_the_three_machine_endpoints(self):
        from fastapi import HTTPException
        with tempfile.TemporaryDirectory() as tmp:
            connection = sqlite3.connect(":memory:")
            connection.execute("CREATE TABLE runtime_profiles (id TEXT, model_file TEXT)")
            lock = threading.RLock()
            router = build_model_browser_api(
                connection, lock, home=tmp,
                default_destination=str(Path(tmp) / "dest"), probe_ports=[1])
            paths = {route.path for route in router.routes}
            self.assertIn("/api/v1/hardware/model-inventory", paths)
            self.assertIn("/api/v1/hardware/hf-search", paths)
            self.assertIn("/api/v1/hardware/local-model-servers", paths)
            endpoints = {route.path: route.endpoint for route in router.routes}
            inventory = endpoints["/api/v1/hardware/model-inventory"](
                destination=str(Path(tmp) / "dest"))
            self.assertEqual(inventory["items"], [])
            self.assertEqual(inventory["scanned_roots"][0]["status"], "missing")
            with self.assertRaises(HTTPException) as ctx:
                endpoints["/api/v1/hardware/hf-search"](q="  ", limit=12)
            self.assertEqual(ctx.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()