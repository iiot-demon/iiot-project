import os
import pathlib
import pty
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class LauncherTests(unittest.TestCase):
    def run_launcher(self, fail_cloud=False):
        if os.geteuid() == 0:
            self.skipTest("Launcher refuses root by design")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            shutil.copy2(ROOT / "up.sh", root / "up.sh")
            for layer in ("iiot-lab-infra", "iiot-lab-cloud"):
                path = root / layer / "insecure"
                path.mkdir(parents=True)
                for name in ("up.yaml", "ansible.cfg", "verify-live.yaml"):
                    (path / name).touch()
            bin_dir = root / "bin"
            bin_dir.mkdir()
            scripts = {
                "git": '#!/bin/sh\ncase "$*" in *rev-parse*) echo 0123456789abcdef0123456789abcdef01234567;; esac\n',
                "ansible-playbook": '#!/bin/sh\nlayer=$(basename "$(dirname "$PWD")")\nprintf "%s %s\\n" "$layer" "$*" >> "$LOG"\nif [ "$FAIL_CLOUD" = 1 ] && [ "$layer" = iiot-lab-cloud ] && [ "$*" = "up.yaml -K" ]; then exit 19; fi\n',
                "ssh": '#!/bin/sh\nprintf "ssh %s\\n" "$*" >> "$LOG"\n',
            }
            for name, body in scripts.items():
                target = bin_dir / name
                target.write_text(body)
                target.chmod(0o755)
            log = root / "log"
            master, slave = pty.openpty()
            try:
                result = subprocess.run(
                    ["bash", str(root / "up.sh")], stdin=slave, capture_output=True,
                    text=True, timeout=15, env={**os.environ,
                    "PATH": str(bin_dir) + ":" + os.environ["PATH"], "LOG": str(log),
                    "FAIL_CLOUD": str(int(fail_cloud))})
            finally:
                os.close(master)
                os.close(slave)
            return result, log.read_text().splitlines() if log.exists() else []

    def test_dependency_order(self):
        result, calls = self.run_launcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[:5], [
            "iiot-lab-infra up.yaml --syntax-check",
            "iiot-lab-cloud up.yaml --syntax-check",
            "iiot-lab-cloud verify-live.yaml --syntax-check",
            "iiot-lab-infra up.yaml -K",
            "iiot-lab-cloud up.yaml -K"])
        self.assertIn("StrictHostKeyChecking=yes", calls[5])
        self.assertIn("yhwach@192.168.10.1", calls[5])
        self.assertIn("ansible-playbook up.yaml -K", calls[5])
        self.assertEqual(calls[6:], ["iiot-lab-cloud verify-live.yaml"])

    def test_stops_on_cloud_failure(self):
        result, calls = self.run_launcher(fail_cloud=True)
        self.assertEqual(result.returncode, 19, result.stderr)
        self.assertIn("Stage cloud stopped", result.stderr)
        self.assertEqual(calls[-1], "iiot-lab-cloud up.yaml -K")
        self.assertFalse(any(c.startswith("ssh ") for c in calls))

if __name__ == "__main__":
    unittest.main()
