import hashlib
import sqlite3
import threading
import unittest
from unittest.mock import patch

from evo_experiments.acquisition_workflow import (
    approve_and_run_acquisition,
    begin_acquisition, run_acquisition, request_acquisition_cancel,
    create_acquisition_preview,
    get_acquisition_job,
    initialize_acquisition_store,
)
from evo_experiments.artifact_acquisition import AcquisitionError, build_acquisition_manifest


def _manifest():
    digest = hashlib.sha256(b"tiny model").hexdigest()
    revision = "a" * 40
    path = "Qwen4-Q4_K_M.gguf"
    report = {
        "repositories": [{
            "repository": "ggml-org/Qwen4-35B-A3B-GGUF",
            "revision": revision,
            "artifacts": [{"path": path, "size_bytes": 10, "lfs_sha256": digest}],
        }],
        "quantization_sets": [{
            "repository": "ggml-org/Qwen4-35B-A3B-GGUF",
            "revision": revision,
            "quantization": "Q4_K_M",
            "shard_paths": [path],
            "total_size_bytes": 10,
            "set_completeness": "unknown",
            "disk_assessment": "disk_candidate",
            "disk_reserve_bytes": 0,
        }],
    }
    return build_acquisition_manifest(report)


class AcquisitionWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        initialize_acquisition_store(self.db, self.lock)

    def tearDown(self):
        self.db.close()

    def test_preview_persists_exact_manifest_and_does_not_create_destination(self):
        manifest = _manifest()
        destination = "/tmp/evo-acquisition-preview-not-created"
        with patch("evo_experiments.acquisition_workflow.acquire_artifact_manifest") as acquire:
            job = create_acquisition_preview(self.db, self.lock, manifest, destination)
        self.assertEqual(job["status"], "previewed")
        self.assertEqual(job["manifest_sha256"], manifest["manifest_sha256"])
        self.assertEqual(job["manifest"], manifest)
        self.assertFalse(__import__("pathlib").Path(destination).exists())
        acquire.assert_not_called()

    def test_preview_rejects_symlinked_destination_ancestor(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            base = __import__("pathlib").Path(root)
            real = base / "real"
            real.mkdir()
            link = base / "link"
            try:
                link.symlink_to(real, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("directory symlinks are unavailable")
            with self.assertRaises(AcquisitionError):
                create_acquisition_preview(
                    self.db, self.lock, _manifest(), str(link / "models")
                )

    def test_approval_requires_exact_digest_and_destination(self):
        job = create_acquisition_preview(self.db, self.lock, _manifest(), "/tmp/models")
        with self.assertRaises(AcquisitionError):
            approve_and_run_acquisition(
                self.db, self.lock, job["id"], approved=True,
                manifest_sha256="0" * 64, destination="/tmp/models",
            )
        with self.assertRaises(AcquisitionError):
            approve_and_run_acquisition(
                self.db, self.lock, job["id"], approved=True,
                manifest_sha256=job["manifest_sha256"], destination="/tmp/other",
            )
        self.assertEqual(get_acquisition_job(self.db, self.lock, job["id"])["status"], "previewed")

    def test_approval_is_one_shot_and_persists_result(self):
        job = create_acquisition_preview(self.db, self.lock, _manifest(), "/tmp/models")
        expected = {"status": "acquired_and_verified", "activation_performed": False}
        with patch("evo_experiments.acquisition_workflow.acquire_artifact_manifest", return_value=expected) as acquire:
            result = approve_and_run_acquisition(
                self.db, self.lock, job["id"], approved=True,
                manifest_sha256=job["manifest_sha256"], destination="/tmp/models",
            )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"], expected)
        acquire.assert_called_once()
        with self.assertRaises(AcquisitionError):
            approve_and_run_acquisition(
                self.db, self.lock, job["id"], approved=True,
                manifest_sha256=job["manifest_sha256"], destination="/tmp/models",
            )

    def test_failed_acquisition_is_durable_and_retryable(self):
        job = create_acquisition_preview(self.db, self.lock, _manifest(), "/tmp/models")
        with patch("evo_experiments.acquisition_workflow.acquire_artifact_manifest", side_effect=OSError("network down")):
            with self.assertRaises(OSError):
                approve_and_run_acquisition(
                    self.db, self.lock, job["id"], approved=True,
                    manifest_sha256=job["manifest_sha256"], destination="/tmp/models",
                )
        failed = get_acquisition_job(self.db, self.lock, job["id"])
        self.assertEqual(failed["status"], "failed")
        self.assertIn("network down", failed["error"])
        with patch("evo_experiments.acquisition_workflow.acquire_artifact_manifest", return_value={"status": "ok"}):
            retried = approve_and_run_acquisition(
                self.db, self.lock, job["id"], approved=True,
                manifest_sha256=job["manifest_sha256"], destination="/tmp/models",
            )
        self.assertEqual(retried["status"], "completed")

    def test_progress_is_persisted_and_completed_at_total(self):
        job = create_acquisition_preview(self.db, self.lock, _manifest(), "/tmp/models")
        manifest, destination = begin_acquisition(
            self.db, self.lock, job["id"], approved=True,
            manifest_sha256=job["manifest_sha256"], destination="/tmp/models",
        )
        def fake_acquire(*args, progress_callback=None, **kwargs):
            progress_callback(4, 10, "shard-1.gguf")
            progress_callback(10, 10, "shard-1.gguf")
            return {"status": "acquired_and_verified"}
        with patch("evo_experiments.acquisition_workflow.acquire_artifact_manifest", side_effect=fake_acquire):
            result = run_acquisition(self.db, self.lock, job["id"], manifest, destination)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["progress_bytes"], 10)
        self.assertEqual(result["total_bytes"], 10)

    def test_user_cancellation_is_durable_and_retryable(self):
        job = create_acquisition_preview(self.db, self.lock, _manifest(), "/tmp/models")
        manifest, destination = begin_acquisition(
            self.db, self.lock, job["id"], approved=True,
            manifest_sha256=job["manifest_sha256"], destination="/tmp/models",
        )
        request_acquisition_cancel(self.db, self.lock, job["id"])
        def fake_acquire(*args, progress_callback=None, **kwargs):
            progress_callback(1, 10, "shard-1.gguf")
        with patch("evo_experiments.acquisition_workflow.acquire_artifact_manifest", side_effect=fake_acquire):
            result = run_acquisition(self.db, self.lock, job["id"], manifest, destination)
        self.assertEqual(result["status"], "cancelled")
        self.assertIn("cancelled", result["error"].lower())
        retried_manifest, retried_destination = begin_acquisition(
            self.db, self.lock, job["id"], approved=True,
            manifest_sha256=job["manifest_sha256"], destination="/tmp/models",
        )
        self.assertEqual(get_acquisition_job(self.db, self.lock, job["id"])["status"], "acquiring")

    def test_startup_marks_interrupted_downloads_without_replaying_them(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            job = create_acquisition_preview(self.db, self.lock, _manifest(), root)
            with self.lock:
                self.db.execute("UPDATE model_acquisition_jobs SET status='acquiring' WHERE id=?", (job["id"],))
                self.db.commit()
            initialize_acquisition_store(self.db, self.lock)
            recovered = get_acquisition_job(self.db, self.lock, job["id"])
            self.assertEqual(recovered["status"], "interrupted")
            self.assertIsNone(recovered["result"])

    def test_startup_reconciles_fully_promoted_installation_after_crash(self):
        import tempfile
        from pathlib import Path
        manifest = _manifest()
        with tempfile.TemporaryDirectory() as root:
            job = create_acquisition_preview(self.db, self.lock, manifest, root)
            final = Path(root) / "ggml-org--Qwen4-35B-A3B-GGUF" / manifest["revision"]
            final.mkdir(parents=True)
            (final / manifest["artifacts"][0]["path"]).write_bytes(b"tiny model")
            with self.lock:
                self.db.execute("UPDATE model_acquisition_jobs SET status='acquiring' WHERE id=?", (job["id"],))
                self.db.commit()
            initialize_acquisition_store(self.db, self.lock)
            recovered = get_acquisition_job(self.db, self.lock, job["id"])
            self.assertEqual(recovered["status"], "completed")
            self.assertTrue(recovered["result"]["recovered_after_process_interruption"])
            self.assertEqual(recovered["result"]["manifest_sha256"], manifest["manifest_sha256"])

    def test_startup_does_not_adopt_corrupt_or_extra_files_in_promoted_directory(self):
        import tempfile
        from pathlib import Path
        manifest = _manifest()
        with tempfile.TemporaryDirectory() as root:
            job = create_acquisition_preview(self.db, self.lock, manifest, root)
            final = Path(root) / "ggml-org--Qwen4-35B-A3B-GGUF" / manifest["revision"]
            final.mkdir(parents=True)
            (final / manifest["artifacts"][0]["path"]).write_bytes(b"tampered")
            with self.lock:
                self.db.execute("UPDATE model_acquisition_jobs SET status='acquiring' WHERE id=?", (job["id"],))
                self.db.commit()
            initialize_acquisition_store(self.db, self.lock)
            recovered = get_acquisition_job(self.db, self.lock, job["id"])
            self.assertEqual(recovered["status"], "interrupted")
            self.assertIsNone(recovered["result"])


if __name__ == "__main__":
    unittest.main()
