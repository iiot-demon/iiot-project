"""Orchestration tests with a simulated terminal, Docker daemon and SSH."""
import os
import pathlib
import pty
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class LauncherTests(unittest.TestCase):
    def launch(self, *args, script="up.sh", **env):
        if os.geteuid() == 0:
            self.skipTest("Run as a non-root application user")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for entry in ("up.sh", "secure/up.sh"):
                (root / entry).parent.mkdir(exist_ok=True)
                shutil.copyfile(ROOT / entry, root / entry)
            for name in ("infra", "cloud", "devices"):
                layer = root / ("iiot-lab-" + name)
                for sub in (".git", "insecure", "secure", "simulation"):
                    (layer / sub).mkdir(parents=True)
                (layer / "simulation/modbus_tls.py").touch()
                (layer / "secure/lifecycle.sh").write_text(f'echo "{name} $*" >> "$LOG"\n')
                (layer / "secure/check-pki.py").write_text(
                    "import os,sys\nsys.exit(int(os.environ.get('BAD_CERT',0)))")
            for key in ("infra/temperature-modbus", "cloud/cloud-broker"):
                folder = root / "pki" / key
                folder.mkdir(parents=True)
                (folder / "ca.pem").write_text("test CA")
            scripts = {
                "git": 'case "$*" in *rev-parse*) echo 0123456789abcdef0123456789abcdef01234567;; esac',
                "ansible-playbook": """
                    echo "$PWD $*" >> "$LOG"
                    case "$*" in *"up.yaml -K") if [ "$PWD" = "$BASE/iiot-lab-cloud/insecure" ] && [ -n "$FAIL_CLOUD" ]; then exit 19; fi;; esac
                """,
                "ssh": """
                    echo "ssh $*" >> "$LOG"
                    case "$*" in *"stack.sh prepare"*) if [ -n "$FAIL_PI" ]; then exit 7; fi;; esac
                """,
                "docker": """
                    case "$*" in
                      *iiot.pki-generation*) if [ -n "$SECURED" ]; then echo device; fi;;
                      *iiot-ot-simulation*) echo device;;
                      *iiot-cloud-s1*) if [ -z "$SECURED" ]; then echo broker; fi;;
                    esac
                """,
            }
            for name, body in scripts.items():
                target = root / name
                target.write_text("#!/bin/sh\n" + body + "\n")
                target.chmod(0o755)
            log = root / "log"
            master, slave = pty.openpty()
            try:
                result = subprocess.run(
                    ["bash", str(root / script), *args], stdin=slave, capture_output=True,
                    text=True, timeout=15, env={**os.environ, "PATH": tmp + ":" + os.environ["PATH"],
                    "LOG": str(log), "BASE": tmp, "IIOT_PKI_HOME": str(root / "pki"), **env})
            finally:
                os.close(master)
                os.close(slave)
            return result, log.read_text() if log.exists() else ""

    def ordered(self, log, *parts):
        for part in parts:
            self.assertIn(part, log)
            log = log.split(part, 1)[1]

    def test_prepare_only(self):
        result, calls = self.launch("prepare")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.ordered(calls, "prepare.yaml", "StrictHostKeyChecking=yes", "yhwach@192.168.10.1", "bash stack.sh prepare")
        self.assertNotIn("up.yaml", calls)

    def test_default_insecure(self):
        result, calls = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.ordered(calls, "prepare.yaml", "stack.sh prepare insecure",
                     "iiot-lab-infra/insecure up.yaml -K", "iiot-lab-cloud/insecure up.yaml -K",
                     "stack.sh insecure", "iiot-lab-cloud/insecure verify-live.yaml\n")
        self.assertNotIn("rollback", calls)

    def test_secure_switch(self):
        result, calls = self.launch("secure")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.ordered(calls, "stack.sh prepare secure", "stack.sh network", "ot/playbooks/down.yaml",
                     "cloud/playbooks/down.yaml\n", "network/debian-up.yaml -K", "cloud preflight", "infra preflight",
                     "stack.sh preflight", "cloud up", "infra up", "stack.sh up", "stack.sh live",
                     "infra verify", "stack.sh verify", "cloud verify")
        self.assertNotIn("insecure up.yaml", calls)
        self.assertNotIn("sudo docker", calls)

    def test_reapply_secure_with_legacy_command(self):
        result, calls = self.launch("--gateway-host", "pi.local", script="secure/up.sh", SECURED="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.ordered(calls, "yhwach@pi.local", "stack.sh network", "infra down", "debian-up.yaml -K")
        self.assertNotIn("ot/playbooks/down.yaml", calls)

    def test_fail_before_cutover(self):
        for failure in ({"BAD_CERT": "1"}, {"FAIL_PI": "1"}):
            result, calls = self.launch("secure", **failure)
            self.assertNotEqual(result.returncode, 0)
            for action in ("down.yaml", "stack.sh network", "cloud up"):
                self.assertNotIn(action, calls)

    def test_stop_on_cloud_failure(self):
        result, calls = self.launch(FAIL_CLOUD="1")
        self.assertEqual(result.returncode, 19)
        self.assertIn("stopped at cloud", result.stderr)
        self.assertNotIn("stack.sh insecure", calls)

    def test_verify_only(self):
        result, calls = self.launch("verify")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.ordered(calls, "debian-verify.yaml", "stack.sh live", "cloud verify")
        self.assertNotIn("prepare.yaml", calls)
        self.assertNotIn("down.yaml", calls)

    def test_reject_remote_shell_injection(self):
        result, calls = self.launch("secure", "--gateway-repo", "bad'; id")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(calls)

    def test_rollback_does_not_start_plaintext(self):
        result, calls = self.launch("rollback")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.ordered(calls, "stack.sh rollback", "infra down", "cloud down")
        self.assertNotIn("stack.sh insecure", calls)

    def test_gateway_update_uses_bundled_pin_and_refuses_edits(self):
        if os.geteuid() == 0:
            self.skipTest("Run as a non-root application user")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            local, remote = root / "iiot-lab-gateway", root / "pi"
            def git(repo, *args):
                return subprocess.check_output(["git", "-C", str(repo), "-c", "user.name=fixture",
                    "-c", "user.email=fixture@example.org", *args], text=True).strip()
            for repo in (root, local):
                repo.mkdir(exist_ok=True)
                git(repo, "init", "-q")
            (local / "stage").write_text("before")
            git(local, "add", "stage")
            git(local, "commit", "-qm", "before")
            git(root, "clone", "-q", str(local), str(remote))
            (local / "stage").write_text("prepared")
            git(local, "commit", "-qam", "after")
            pin = git(local, "rev-parse", "HEAD")
            git(root, "update-index", "--add", "--cacheinfo", "160000," + pin + ",iiot-lab-gateway")
            git(root, "commit", "-qm", "pin")
            shutil.copyfile(ROOT / "up.sh", root / "up.sh")
            for name in ("docker", "ansible-playbook", "ssh"):
                tool = root / name
                tool.write_text('#!/bin/bash\n' + ('exec sh -c "${!#}"\n' if name == 'ssh' else 'exit 1\n'))
                tool.chmod(0o755)
            trace = root / "git.trace"
            def update():
                trace.write_text("")
                master, slave = pty.openpty()
                try:
                    return subprocess.run(["bash", str(root / "up.sh"), "update-pi", "--gateway-repo", "pi"],
                        stdin=slave, capture_output=True, timeout=15, text=True,
                        env={**os.environ, "PATH": tmp + ":" + os.environ["PATH"], "GIT_TRACE": str(trace)})
                finally:
                    os.close(master)
                    os.close(slave)
            (remote / "stage").write_text("my edits")
            result = update()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Pi has tracked edits", result.stderr)
            self.assertNotIn("bundle create", trace.read_text())
            self.assertEqual((remote / "stage").read_text(), "my edits")
            (remote / "stage").write_text("before")
            for attempt in range(2):
                result = update()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(git(remote, "rev-parse", "HEAD"), pin)
                self.assertEqual("bundle create" in trace.read_text(), attempt == 0)
            # A merged gateway main includes the pin even with local deletions.
            git(remote, "switch", "-qc", "pi-main")
            git(remote, "commit", "-qm", "newer", "--allow-empty")
            newer = git(remote, "rev-parse", "HEAD")
            (remote / "stage").unlink()
            result = update()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("already contains", result.stdout)
            self.assertNotIn("bundle create", trace.read_text())
            self.assertEqual(git(remote, "rev-parse", "HEAD"), newer)
            self.assertEqual(git(remote, "branch", "--show-current"), "pi-main")
            self.assertFalse((remote / "stage").exists())
