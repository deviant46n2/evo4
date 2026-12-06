import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evo_core.strata_backend_install import (
    StrataInstallError,
    stage_strata_components,
    verify_control_archive,
)


def _tar_bytes(files, *, symlink=None):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, data, mode in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = mode
            archive.addfile(info, io.BytesIO(data))
        if symlink:
            info = tarfile.TarInfo(symlink[0])
            info.type = tarfile.SYMTYPE
            info.linkname = symlink[1]
            archive.addfile(info)
    return output.getvalue()


class _Response:
    def __init__(self, payload):
        self.payload = io.BytesIO(payload)
        self.headers = {"Content-Length": str(len(payload))}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size=-1):
        return self.payload.read(size)

    def geturl(self):
        return "https://release-assets.githubusercontent.com/asset"


class _Opener:
    def __init__(self, payloads):
        self.payloads = payloads

    def open(self, request, timeout=0):
        url = request.full_url
        name = url.rsplit("/", 1)[-1]
        return _Response(self.payloads[name])


class StrataBackendInstallTests(unittest.TestCase):
    def setUp(self):
        self.engine = _tar_bytes([("strata", b"engine-binary-placeholder", 0o755)])
        self.control = _tar_bytes([("bin/strata", b"control-entry-placeholder", 0o755)])
        self.engine_package = {
            "version": "0.1.75.1",
            "url": "https://github.com/Niko1221/Strata/releases/download/v-test/engine.tar.gz",
            "size_bytes": len(self.engine),
            "sha256": hashlib.sha256(self.engine).hexdigest(),
            "installed_bytes": 1024,
        }
        self.control_package = {
            "version": "0.1.75.0",
            "url": "https://github.com/Niko1221/Strata/releases/download/v-test/control.tar.gz",
            "size_bytes": len(self.control),
            "sha256": hashlib.sha256(self.control).hexdigest(),
            "installed_bytes": 1024,
        }

    def test_control_archive_verifies_hash_inventory_and_entrypoint(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "control.tar.gz"
            archive.write_bytes(self.control)
            result = verify_control_archive(archive, self.control_package)
        self.assertTrue(result["verified"])
        self.assertEqual(result["entrypoint"], "bin/strata")
        self.assertFalse(result["executed"])

    def test_control_archive_rejects_links_even_when_archive_hash_matches(self):
        payload = _tar_bytes([("bin/strata", b"x", 0o755)], symlink=("bin/escape", "../../outside"))
        package = dict(self.control_package, size_bytes=len(payload),
                       sha256=hashlib.sha256(payload).hexdigest())
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "control.tar.gz"
            archive.write_bytes(payload)
            with self.assertRaisesRegex(StrataInstallError, "link or special"):
                verify_control_archive(archive, package)

    def test_control_archive_rejects_wrong_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "control.tar.gz"
            archive.write_bytes(self.control)
            package = dict(self.control_package, sha256="0" * 64)
            with self.assertRaisesRegex(StrataInstallError, "SHA-256"):
                verify_control_archive(archive, package)

    def test_stage_downloads_verifies_and_atomically_promotes_without_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "strata"
            opener = lambda: _Opener({"engine.tar.gz": self.engine, "control.tar.gz": self.control})
            with patch("evo_core.strata_backend_install.verify_q4_lite_engine_archive", return_value={
                "verified": True, "entrypoint": "strata", "file_count": 1,
                "archive_extracted": False, "installed": False, "activated": False,
            }):
                result = stage_strata_components(
                    engine_package=self.engine_package, control_package=self.control_package,
                    destination_root=root, opener_factory=opener,
                )
            destination = Path(result["destination"])
            self.assertTrue(destination.is_dir())
            self.assertTrue((destination / "engine" / "strata").is_file())
            self.assertTrue((destination / "control" / "bin" / "strata").is_file())
            self.assertTrue((destination / ".evo-strata-install.json").is_file())
            self.assertEqual(result["status"], "installed_unactivated")
            self.assertFalse(result["binary_executed"])
            self.assertFalse(result["runtime_activated"])
            self.assertFalse(result["inference_verified"])
            self.assertEqual(result["marker_sha256"], hashlib.sha256(
                (destination / ".evo-strata-install.json").read_bytes()
            ).hexdigest())

    def test_stage_refuses_to_overwrite_an_existing_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "strata"
            destination = root / "engine-0.1.75.1__control-0.1.75.0"
            destination.mkdir(parents=True)
            with self.assertRaisesRegex(StrataInstallError, "already present"):
                stage_strata_components(
                    engine_package=self.engine_package, control_package=self.control_package,
                    destination_root=root,
                )


if __name__ == "__main__":
    unittest.main()
