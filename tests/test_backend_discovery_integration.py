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
            return [{
                "tag_name": "v-test",
                "name": "test release",
                "html_url": "https://github.com/" + repository + "/releases/tag/v-test",
                "published_at": "2026-12-05T00:00:00Z",
                "prerelease": False,
                "draft": False,
                "assets": [],
            }]

        with tempfile.TemporaryDirectory() as destination:
            report = build_discovery_report(
                destination_path=destination,
                repositories=("Qwen/Qwen4-35B-A3B",),
                request_json=hf_request,
                backend_request_json=github_request,
                backend_candidates=[],
                disk_reserve_bytes=0,
            )

        self.assertEqual(
            {item["repository"] for item in report["backend_catalog"]},
            {"ggml-org/llama.cpp", "Niko1221/Strata"},
        )
        self.assertEqual(len(report["backend_assessments"]), 1)
        assessment = report["backend_assessments"][0]["assessment"]
        self.assertEqual(assessment["model_identity"]["architecture"], "qwen4-35b-a3b")
        self.assertEqual(assessment["model_identity"]["quantization"], "Q4_K_M")
        self.assertEqual(
            {item["backend_id"] for item in assessment["candidates"]},
            {"llama.cpp", "strata"},
        )
        self.assertTrue(all(item["status"] == "unknown" for item in assessment["candidates"]))
        self.assertEqual(assessment["recommendation"]["status"], "preferred_validation_candidate")
        self.assertEqual(assessment["recommendation"]["backend_id"], "strata")
        self.assertFalse(assessment["deployment_eligible"])
        self.assertFalse(assessment["safety"]["downloads_performed"])


if __name__ == "__main__":
    unittest.main()
