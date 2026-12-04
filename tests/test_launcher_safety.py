import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "scripts" / "evo-launch.sh"


def process_start_ticks(pid):
    raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    fields = raw[raw.rfind(")") + 2:].split()
    return int(fields[19])


@unittest.skipUnless(
    hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"),
    "launcher stop safety requires Linux pidfd support",
)
class LauncherSafetyTests(unittest.TestCase):
    def test_stop_refuses_unrelated_process_referenced_by_stale_pid_file(self):
        with tempfile.TemporaryDirectory() as temporary_home:
            env = os.environ.copy()
            env["HOME"] = temporary_home
            env["EVO_LAUNCH_INSTANCE"] = "not-the-recorded-token"
            process = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                cwd=ROOT,
                env=env,
            )
            try:
                pid_dir = Path(temporary_home) / ".local" / "share" / "evo"
                pid_dir.mkdir(parents=True)
                (pid_dir / "backend.pid").write_text(
                    f"{process.pid} {process_start_ticks(process.pid)} recorded-token\n",
                    encoding="ascii",
                )
                result = subprocess.run(
                    ["bash", str(LAUNCHER), "--stop"],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(process.poll(), "launcher signalled an unrelated process")
                log = (pid_dir / "launcher.log").read_text(encoding="utf-8")
                self.assertIn("no unverified process was signalled", log)
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
