import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evo_experiments.artifact_acquisition import (
    AcquisitionError,
    acquire_artifact_manifest,
    build_acquisition_manifest,
    manifest_digest,
    validate_manifest,
    _AllowlistedRedirectHandler,
)


REVISION = "a" * 40


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _report():
    files = [
        ("Qwen4-35B-A3B-Q4_K_M-00001-of-00002.gguf", b"first-shard"),
        ("Qwen4-35B-A3B-Q4_K_M-00002-of-00002.gguf", b"second-shard"),
    ]
    artifacts = [
        {"path": name, "size_bytes": len(data), "lfs_sha256": "sha256:" + _sha(data)}
        for name, data in files
    ]
    return {
        "repositories": [{
            "repository": "ggml-org/Qwen4-35B-A3B-GGUF",
            "revision": REVISION,
            "artifacts": artifacts,
        }],
        "quantization_sets": [{
            "repository": "ggml-org/Qwen4-35B-A3B-GGUF",
            "revision": REVISION,
            "quantization": "Q4_K_M",
            "shard_paths": [name for name, _ in files],
            "total_size_bytes": sum(len(data) for _, data in files),
            "set_completeness": "unknown",
            "disk_assessment": "disk_candidate",
            "disk_reserve_bytes": 0,
        }],
    }, files


class _Response:
    def __init__(self, data):
        self._stream = io.BytesIO(data)
        self.status = 200
        self.headers = {}

    def read(self, size=-1):
        return self._stream.read(size)

    def getcode(self):
        return self.status

    def close(self):
        self._stream.close()


class ArtifactAcquisitionTests(unittest.TestCase):
    def test_builds_pinned_manifest_with_verified_shard_sequence(self):
        report, files = _report()
        manifest = build_acquisition_manifest(report)
        self.assertEqual(manifest["revision"], REVISION)
        self.assertEqual(manifest["artifact_count"], 2)
        self.assertEqual(manifest["completeness"], "numbered_shard_sequence_verified")
        self.assertEqual(manifest["total_size_bytes"], sum(len(data) for _, data in files))
        self.assertTrue(validate_manifest(manifest))

    def test_builds_manifest_for_the_inkling_gguf_repository(self):
        # User directive 2026-12-09: acquisition must work for Evo-reviewed
        # repositories beyond Qwen4 — Inkling-2-Mini GGUF is the testing
        # target. The manifest boundary stays identical: pinned revision,
        # numbered shard sequence, LFS checksums.
        files = [
            ("Inkling-2-Mini-Q4_K_M-00001-of-00002.gguf", b"inkling-first"),
            ("Inkling-2-Mini-Q4_K_M-00002-of-00002.gguf", b"inkling-second"),
        ]
        report = {
            "repositories": [{
                "repository": "unsloth/Inkling-2-Mini-GGUF",
                "revision": REVISION,
                "artifacts": [
                    {"path": name, "size_bytes": len(data),
                     "lfs_sha256": "sha256:" + _sha(data)}
                    for name, data in files
                ],
            }],
            "quantization_sets": [{
                "repository": "unsloth/Inkling-2-Mini-GGUF",
                "revision": REVISION,
                "quantization": "Q4_K_M",
                "shard_paths": [name for name, _ in files],
                "total_size_bytes": sum(len(data) for _, data in files),
                "set_completeness": "unknown",
                "disk_assessment": "disk_candidate",
                "disk_reserve_bytes": 0,
            }],
        }
        manifest = build_acquisition_manifest(
            report, quantization="Q4_K_M", repository="unsloth/Inkling-2-Mini-GGUF")
        self.assertEqual(manifest["repository"], "unsloth/Inkling-2-Mini-GGUF")
        self.assertEqual(manifest["artifact_count"], 2)
        self.assertTrue(validate_manifest(manifest))

    def test_manifest_accepts_any_valid_repository_and_rejects_malformed_ids(self):
        # Owner decision 2026-12-09: acquisition covers any Hugging Face
        # repository, not a reviewed shortlist. The boundary is now the
        # owner/name id format plus the manifest's own verifiable-identity
        # requirements — the explicit approval gate stays binding.
        files = [
            ("Some-Model-Q4_K_M-00001-of-00002.gguf", b"any-first"),
            ("Some-Model-Q4_K_M-00002-of-00002.gguf", b"any-second"),
        ]
        report = {
            "repositories": [{
                "repository": "community/some-model-GGUF",
                "revision": REVISION,
                "artifacts": [
                    {"path": name, "size_bytes": len(data),
                     "lfs_sha256": "sha256:" + _sha(data)}
                    for name, data in files
                ],
            }],
            "quantization_sets": [{
                "repository": "community/some-model-GGUF",
                "revision": REVISION,
                "quantization": "Q4_K_M",
                "shard_paths": [name for name, _ in files],
                "total_size_bytes": sum(len(data) for _, data in files),
                "set_completeness": "unknown",
                "disk_assessment": "disk_candidate",
                "disk_reserve_bytes": 0,
            }],
        }
        manifest = build_acquisition_manifest(
            report, quantization="Q4_K_M", repository="community/some-model-GGUF")
        self.assertEqual(manifest["repository"], "community/some-model-GGUF")
        self.assertTrue(validate_manifest(manifest))
        for malformed in ("no-slash", "a/b/c", "own er/name", "own/name?x", "own/../name"):
            with self.subTest(repository=malformed):
                with self.assertRaises(AcquisitionError):
                    build_acquisition_manifest(report, quantization="Q4_K_M",
                                               repository=malformed)

    def test_accepts_prefixed_and_bare_sha256_lfs_identifiers(self):
        report, _ = _report()
        manifest = build_acquisition_manifest(report)
        self.assertEqual(manifest["artifacts"][0]["sha256"], _sha(b"first-shard"))
        report["repositories"][0]["artifacts"][0]["lfs_sha256"] = _sha(b"first-shard")
        manifest = build_acquisition_manifest(report)
        self.assertEqual(manifest["artifacts"][0]["sha256"], _sha(b"first-shard"))

    def test_manifest_rejects_untrusted_url_authority_and_components(self):
        report, _ = _report()
        manifest = build_acquisition_manifest(report)
        original = manifest["artifacts"][0]["url"]
        path = original.split("?", 1)[0]
        malicious_urls = (
            original.replace("https://huggingface.co/", "https://attacker@huggingface.co/"),
            original.replace("https://huggingface.co/", "https://huggingface.co:8443/"),
            original + "&redirect=https://attacker.invalid/",
            path + "#fragment",
            path + "?download=false",
        )
        for url in malicious_urls:
            with self.subTest(url=url):
                candidate = dict(manifest)
                candidate["artifacts"] = [dict(item) for item in manifest["artifacts"]]
                candidate["artifacts"][0]["url"] = url
                candidate["manifest_sha256"] = manifest_digest(candidate)
                with self.assertRaises(AcquisitionError):
                    validate_manifest(candidate)

    def test_manifest_rejects_unknown_or_insufficient_disk_assessment(self):
        for status in ("unknown", "insufficient_headroom", None):
            report, _ = _report()
            if status is None:
                report["quantization_sets"][0].pop("disk_assessment")
            else:
                report["quantization_sets"][0]["disk_assessment"] = status
            with self.subTest(status=status):
                with self.assertRaises(AcquisitionError):
                    build_acquisition_manifest(report)

    def test_download_rechecks_free_space_and_preserves_manifest_reserve(self):
        from types import SimpleNamespace
        report, _ = _report()
        report["quantization_sets"][0]["disk_reserve_bytes"] = 100
        manifest = build_acquisition_manifest(report)
        calls = []
        with tempfile.TemporaryDirectory() as root, patch(
            "evo_experiments.artifact_acquisition.shutil.disk_usage",
            return_value=SimpleNamespace(free=100),
        ):
            with self.assertRaisesRegex(AcquisitionError, "Insufficient free disk space"):
                acquire_artifact_manifest(
                    manifest, root, approved=True,
                    approved_manifest_sha256=manifest["manifest_sha256"],
                    approved_destination=root,
                    open_url=lambda request: calls.append(request),
                )
            self.assertEqual(calls, [])
            self.assertFalse((Path(root) / "ggml-org--Qwen4-35B-A3B-GGUF" / REVISION).exists())

    def test_manifest_requires_quantization_revision_and_aggregate_to_match(self):
        report, _ = _report()
        report["quantization_sets"][0]["revision"] = "b" * 40
        with self.assertRaises(AcquisitionError):
            build_acquisition_manifest(report)
        report, _ = _report()
        report["quantization_sets"][0]["total_size_bytes"] += 1
        with self.assertRaises(AcquisitionError):
            build_acquisition_manifest(report)

    def test_manifest_rejects_duplicate_repository_metadata_paths(self):
        report, _ = _report()
        report["repositories"][0]["artifacts"].append(
            dict(report["repositories"][0]["artifacts"][0])
        )
        with self.assertRaises(AcquisitionError):
            build_acquisition_manifest(report)

    def test_redirect_handler_rejects_authority_spoofing(self):
        handler = _AllowlistedRedirectHandler()
        request = __import__("urllib.request", fromlist=["Request"]).Request(
            "https://huggingface.co/model"
        )
        rejected = (
            "https://attacker@cdn-lfs.huggingface.co/file",
            "https://cdn-lfs.huggingface.co:8443/file",
            "http://cdn-lfs.huggingface.co/file",
            "https://cdn-lfs.huggingface.co/file#fragment",
        )
        for url in rejected:
            with self.subTest(url=url):
                with self.assertRaises(AcquisitionError):
                    handler.redirect_request(request, None, 302, "Found", {}, url)

    def test_manifest_rejects_missing_checksum(self):
        report, _ = _report()
        report["repositories"][0]["artifacts"][0]["lfs_sha256"] = None
        with self.assertRaises(AcquisitionError):
            build_acquisition_manifest(report)

    def test_manifest_rejects_incomplete_shard_sequence(self):
        report, _ = _report()
        report["quantization_sets"][0]["shard_paths"].pop()
        report["quantization_sets"][0]["total_size_bytes"] = len(b"first-shard")
        with self.assertRaises(AcquisitionError):
            build_acquisition_manifest(report)

    def test_manifest_digest_detects_mutation(self):
        report, _ = _report()
        manifest = build_acquisition_manifest(report)
        manifest["artifacts"][0]["size_bytes"] += 1
        with self.assertRaises(AcquisitionError):
            validate_manifest(manifest)

    def test_download_requires_exact_manifest_and_destination_approval(self):
        report, _ = _report()
        manifest = build_acquisition_manifest(report)
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(AcquisitionError):
                acquire_artifact_manifest(
                    manifest, root, approved=True,
                    approved_manifest_sha256="0" * 64,
                    approved_destination=root,
                )
            with self.assertRaises(AcquisitionError):
                acquire_artifact_manifest(
                    manifest, root, approved=True,
                    approved_manifest_sha256=manifest["manifest_sha256"],
                    approved_destination=str(Path(root) / "other"),
                )

    def test_download_verifies_and_atomically_promotes_complete_set(self):
        report, files = _report()
        manifest = build_acquisition_manifest(report)
        payloads = {name: data for name, data in files}
        calls = []

        def open_url(request):
            name = Path(request.full_url.split("?")[0]).name
            calls.append(name)
            return _Response(payloads[name])

        with tempfile.TemporaryDirectory() as root:
            result = acquire_artifact_manifest(
                manifest, root, approved=True,
                approved_manifest_sha256=manifest["manifest_sha256"],
                approved_destination=root, open_url=open_url,
            )
            final = Path(result["destination"])
            self.assertTrue(final.is_dir())
            self.assertEqual(result["status"], "acquired_and_verified")
            self.assertEqual(result["artifact_count"], 2)
            for name, data in files:
                self.assertEqual((final / name).read_bytes(), data)
            self.assertFalse((Path(root) / ".evo-staging" / manifest["manifest_sha256"]).exists())
            self.assertEqual(len(calls), 2)

    def test_resumes_partial_artifact_with_validated_content_range(self):
        report, files = _report()
        manifest = build_acquisition_manifest(report)
        first_name, first_data = files[0]
        calls = []

        def open_url(request):
            name = Path(request.full_url.split("?")[0]).name
            if name == first_name:
                calls.append(request.headers.get("Range"))
                self.assertEqual(request.headers.get("Range"), "bytes=5-")
                response = _Response(first_data[5:])
                response.status = 206
                response.headers = {"Content-Range": f"bytes 5-{len(first_data) - 1}/{len(first_data)}"}
                return response
            calls.append(request.headers.get("Range"))
            return _Response(files[1][1])

        with tempfile.TemporaryDirectory() as root:
            staging = Path(root) / ".evo-staging" / manifest["manifest_sha256"]
            partial = staging / (first_name + ".part")
            partial.parent.mkdir(parents=True)
            partial.write_bytes(first_data[:5])
            result = acquire_artifact_manifest(
                manifest, root, approved=True,
                approved_manifest_sha256=manifest["manifest_sha256"],
                approved_destination=root, open_url=open_url,
            )
            final = Path(result["destination"])
            self.assertEqual((final / first_name).read_bytes(), first_data)
            self.assertEqual(calls, ["bytes=5-", None])

    def test_existing_revision_is_never_overwritten(self):
        report, _ = _report()
        manifest = build_acquisition_manifest(report)
        with tempfile.TemporaryDirectory() as root:
            final = Path(root) / "ggml-org--Qwen4-35B-A3B-GGUF" / REVISION
            final.mkdir(parents=True)
            marker = final / "keep.txt"
            marker.write_text("preserve", encoding="utf-8")
            with self.assertRaises(AcquisitionError):
                acquire_artifact_manifest(
                    manifest, root, approved=True,
                    approved_manifest_sha256=manifest["manifest_sha256"],
                    approved_destination=root,
                )
            self.assertEqual(marker.read_text(encoding="utf-8"), "preserve")

    def test_checksum_failure_does_not_promote(self):
        report, files = _report()
        manifest = build_acquisition_manifest(report)
        payloads = {name: data + b"-corrupt" for name, data in files}

        def open_url(request):
            return _Response(payloads[Path(request.full_url.split("?")[0]).name])

        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(AcquisitionError):
                acquire_artifact_manifest(
                    manifest, root, approved=True,
                    approved_manifest_sha256=manifest["manifest_sha256"],
                    approved_destination=root, open_url=open_url,
                )
            final = Path(root) / "ggml-org--Qwen4-35B-A3B-GGUF" / REVISION
            self.assertFalse(final.exists())

    def test_approval_is_bound_to_manifest_digest(self):
        report, _ = _report()
        manifest = build_acquisition_manifest(report)
        self.assertEqual(manifest["manifest_sha256"], manifest_digest(manifest))


if __name__ == "__main__":
    unittest.main()
