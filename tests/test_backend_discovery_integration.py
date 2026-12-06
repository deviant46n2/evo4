import tempfile
import unittest

from evo_experiments.model_discovery import build_discovery_report


class BackendDiscoveryIntegrationTests(unittest.TestCase):
    def test_qwen4_gguf_discovery_compares_strata_and_llama_without_guessing(self):
        hf_payload = {
            "sha": "revision-123",
            "cardData": {"license": "apache-2.0"},
            "siblings": [{
                "rfilename": "Qwen4-35B-A3B-Q4_K_M.gguf",
                "size": 1024,
                "lfs": {"sha256": "a" * 64, "size": 1024},
            }],
        }

        def hf_request(url):
            return hf_payload, None

        def github_request(url):
            repository = url.split("/repos/", 1)[1].split("/releases", 1)[0]
            strata_engine = {
                "name": "strata-q4-lite-0.1.74-linux-x86_64-cuda-cuda13.tar.gz",
                "size": 613187917,
                "digest": "sha256:" + "d" * 64,
                "browser_download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.26/strata-q4-lite-0.1.74-linux-x86_64-cuda-cuda13.tar.gz",
            }
            strata_control = {
                "name": "strata-control-0.1.75.0-linux-x86_64.tar.gz",
                "size": 96526237,
                "digest": "sha256:" + "e" * 64,
                "browser_download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.28/strata-control-0.1.75.0-linux-x86_64.tar.gz",
            }
            strata_feed = {
                "name": "strata-feed.json",
                "size": 58553,
                "digest": "sha256:" + "f" * 64,
                "browser_download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.28/strata-feed.json",
            }
            strata_feed_sig = {
                "name": "strata-feed.json.sig",
                "size": 151,
                "digest": "sha256:" + "1" * 64,
                "browser_download_url": "https://github.com/Niko1221/Strata/releases/download/v0.2.28/strata-feed.json.sig",
            }
            tag = "v-test"
            releases = [{
                "tag_name": "v0.2.28",
                "name": "latest Control and signed feed",
                "html_url": "https://github.com/Niko1221/Strata/releases/tag/v0.2.28",
                "published_at": "2026-12-05T00:00:00Z",
                "prerelease": False,
                "draft": False,
                "assets": [strata_control, strata_feed, strata_feed_sig],
            }, {
                "tag_name": "v0.2.26",
                "name": "Qwen4 engine release",
                "html_url": "https://github.com/Niko1221/Strata/releases/tag/v0.2.26",
                "published_at": "2026-12-04T00:00:00Z",
                "prerelease": False,
                "draft": False,
                "assets": [strata_engine],
            }]
            return releases if repository == "Niko1221/Strata" else [{
                "tag_name": tag,
                "name": "test release",
                "html_url": "https://github.com/" + repository + "/releases/tag/" + tag,
                "published_at": "2026-12-05T00:00:00Z",
                "prerelease": False,
                "draft": False,
                "assets": [],
            }]

        with tempfile.TemporaryDirectory() as destination:
            report = build_discovery_report(
                destination_path=destination,
                repositories=("unsloth/Qwen4-35B-A3B-GGUF",),
                request_json=hf_request,
                backend_request_json=github_request,
                backend_candidates=[],
                disk_reserve_bytes=0,
            )

        self.assertEqual(
            {item["repository"] for item in report["backend_catalog"]},
            {"ggml-org/llama.cpp", "Niko1221/Strata", "jesdga95/basalt"},
        )
        self.assertEqual(len(report["backend_assessments"]), 1)
        assessment = report["backend_assessments"][0]["assessment"]
        self.assertEqual(assessment["model_identity"]["architecture"], "qwen4-35b-a3b")
        self.assertEqual(assessment["model_identity"]["repository"], "unsloth/qwen4-35b-a3b-gguf")
        self.assertEqual(assessment["model_identity"]["quantization"], "q4-k-m")
        self.assertEqual(
            {item["backend_id"] for item in assessment["candidates"]},
            {"llama.cpp", "strata", "basalt"},
        )
        statuses = {item["backend_id"]: item["status"] for item in assessment["candidates"]}
        self.assertEqual(statuses, {"llama.cpp": "unknown", "strata": "unknown", "basalt": "unsupported"})
        self.assertEqual(assessment["recommendation"]["status"], "preferred_validation_candidate")
        self.assertEqual(assessment["recommendation"]["backend_id"], "strata")
        strata = next(item for item in assessment["candidates"] if item["backend_id"] == "strata")
        self.assertEqual(strata["release_assets"][0]["engine_asset"]["engine_version"], "0.1.74")
        self.assertEqual(strata["release_assets"][0]["engine_asset"]["gguf_entrypoint"], "strata")
        self.assertEqual(strata["release_assets"][0]["control_asset"]["control_version"], "0.1.75.0")
        self.assertEqual(strata["release_assets"][0]["control_asset"]["release_tag"], "v0.2.28")
        self.assertEqual(strata["release_assets"][0]["feed_asset"]["release_tag"], "v0.2.28")
        self.assertEqual(
            strata["release_assets"][0]["installability"],
            "requires_signed_feed_content_and_component_manifest_verification",
        )
        self.assertFalse(assessment["deployment_eligible"])
        self.assertFalse(assessment["safety"]["downloads_performed"])


if __name__ == "__main__":
    unittest.main()
