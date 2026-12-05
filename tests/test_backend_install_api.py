import io
import os
from pathlib import Path
import stat
import tarfile
import tempfile
import unittest
import zipfile

from evo_core.backend_install_api import _extract_archive, _safe_component


ELF_X86_64 = b"\x7fELF" + bytes([2, 1]) + bytes(12) + (62).to_bytes(2, "little")


class BackendInstallArchiveTests(unittest.TestCase):
    def test_safe_component_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            _safe_component("../release")

    def test_extracts_one_executable_x86_64_llama_server_from_zip(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "backend.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                info = zipfile.ZipInfo("llama-bin/llama-server")
                info.external_attr = (stat.S_IFREG | 0o755) << 16
                bundle.writestr(info, ELF_X86_64)
            destination = Path(root) / "payload"
            relative, total, count = _extract_archive(archive, destination)
            binary = destination / relative
            self.assertEqual(relative, "llama-bin/llama-server")
            self.assertTrue(os.access(binary, os.X_OK))
            self.assertEqual(total, len(ELF_X86_64))
            self.assertEqual(count, 1)

    def test_extracts_executable_from_tar_gz(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "backend.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                info = tarfile.TarInfo("bin/llama-server")
                info.size = len(ELF_X86_64)
                info.mode = 0o755
                bundle.addfile(info, io.BytesIO(ELF_X86_64))
            relative, _, _ = _extract_archive(archive, Path(root) / "payload")
            self.assertEqual(relative, "bin/llama-server")

    def test_rejects_tar_path_traversal(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "unsafe.tar"
            with tarfile.open(archive, "w") as bundle:
                info = tarfile.TarInfo("../escape")
                info.size = 1
                bundle.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(ValueError):
                _extract_archive(archive, Path(root) / "payload")

    def test_rejects_tar_symbolic_links(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "unsafe.tar"
            with tarfile.open(archive, "w") as bundle:
                info = tarfile.TarInfo("llama-server")
                info.type = tarfile.SYMTYPE
                info.linkname = "/etc/passwd"
                bundle.addfile(info)
            with self.assertRaises(ValueError):
                _extract_archive(archive, Path(root) / "payload")

    def test_rejects_non_x86_64_or_non_executable_payload(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root) / "backend.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("llama-server", b"not an ELF executable")
            with self.assertRaises(ValueError):
                _extract_archive(archive, Path(root) / "payload")


if __name__ == "__main__":
    unittest.main()
