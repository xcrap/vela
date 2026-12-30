"""Test on-demand Mac verification in isolation, with no SSH connections or timers."""
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest
import zipfile
from unittest.mock import Mock, patch

import mac_queue as queue
import verify_mac as mac


LAUNCHER = Path(__file__).resolve().parents[1] / "tools/mac-cloud.sh"


class MacQueue(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        Path(".build").mkdir()
        self.args = type("Args", (), dict(cloud="test", ssh_config=None))
        self.revision = "a" * 40
        self.job = self.revision + " " + "1" * 32

    def test_legacy_cli_does_not_hide_compatible_app(self):
        def script(path, body):
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
            path.chmod(0o700)

        script("bin/uname", 'echo "Darwin arm64"')
        script("bin/codex", 'echo "Usage: codex tcp-tunnel [OPTIONS] --target <TARGET>"')
        script("bin/ssh-keygen", 'exit 0')
        script("Applications/Codex.app/Contents/Resources/codex", 'echo " --environment-id <ENVIRONMENT_ID>"')
        script("tools/verify-mac.sh", """
            test "$VELA_CODEX_CLI" = "$HOME/Applications/Codex.app/Contents/Resources/codex"
            test "$2" = ccarenv_b64_MiXeD
            test "$5" = --watch
            grep -q 'StrictHostKeyChecking yes' "$4"
            grep -q -e '--environment-id %n' "$4"
        """)
        shutil.copy(LAUNCHER, "tools/mac-cloud.sh")
        Path(".build/mac-cloud.target").write_text("ccarenv_b64_MiXeD sample\n")
        env = dict(os.environ, HOME=str(Path.cwd()), PATH=f"{Path.cwd()}/bin:" + os.environ["PATH"])
        subprocess.run(["sh", "tools/mac-cloud.sh", "--watch"], check=True, env=env)

    def test_archive_delivery(self):
        source = Path("Vela mac $(touch marker).zip")
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("STATUS.md", "Example")
        original = subprocess.run
        def receiver(cmd, **kwargs):
            self.assertNotIn(str(source), cmd[-1])
            self.assertIn("BatchMode=yes", cmd)
            self.assertEqual(kwargs["timeout"], 60)
            script = cmd[-1].replace("/workspace/vela", str(Path.cwd()))
            if partial:
                kwargs["input"] = kwargs["input"][:-3]
            return original(["sh", "-c", script], **kwargs)
        with patch.object(subprocess, "run", side_effect=receiver):
            partial = False
            queue.send_zip(self.args, source)
            partial = True
            with self.assertRaises(subprocess.CalledProcessError):
                queue.send_zip(self.args, source)
        dest, = Path(".build/mac-inbox").iterdir()
        self.assertEqual(dest.read_bytes(), source.read_bytes())
        self.assertEqual(dest.stat().st_mode & 0o077, 0)
        self.assertFalse(Path("marker").exists())
        with patch.object(subprocess, "run") as process:
            process.return_value.stdout = b"unconfirmed"
            with self.assertRaisesRegex(ValueError, "checksum"):
                queue.send_zip(self.args, source)
            source.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "archive"):
                queue.send_zip(self.args, source)
            process.assert_called_once()

    def test_explicit_repeat_is_distinct(self):
        with patch.object(queue, "head", return_value=self.revision), \
             patch.object(subprocess, "check_output", return_value=self.revision + " refs/heads/main"):
            queue.request()
            path = Path(".build/mac-inbox/request")
            first = path.read_bytes()
            queue.request()
            self.assertNotEqual(first, path.read_bytes())
        with patch.object(subprocess, "run") as run:
            run.return_value.stdout = first
            self.assertEqual(queue.pending(self.args).split()[0], self.revision)
            for raw in (b"main", first + b"\n", b"do anything\n", first.upper()):
                run.return_value.stdout = raw
                with self.assertRaises(ValueError):
                    queue.pending(self.args)

    def test_checkout_is_isolated_and_pinned(self):
        # A local repository substitutes for GitHub. No Mac project files
        # are overwritten, even if main advances while a request waits.
        root = Path.cwd()
        repo = root / "repo"
        repo.mkdir()
        def git(*args):
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        git("init", "--initial-branch=main")
        (repo / "marker").write_text("published")
        git("add", "marker")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "test")
        (root / "marker").write_text("local")
        with patch.object(queue, "REPO", repo.as_uri()):
            with self.assertRaisesRegex(ValueError, "no longer matches"):
                with queue.checkout(self.revision):
                    self.fail("stale revision ran")
            with queue.checkout(queue.head(repo)):
                scratch = Path.cwd()
                self.assertNotEqual(scratch, root)
                self.assertEqual(Path("marker").read_text(), "published")
        self.assertEqual(Path.cwd(), root)
        self.assertEqual(Path("marker").read_text(), "local")
        self.assertFalse(scratch.exists())

    def test_resend_then_deduplicate_across_restarts(self):
        run = Mock(return_value=(2, False))
        resend = Mock(side_effect=[True, False, True, True])
        with patch.object(queue, "pending", return_value=self.job), \
             patch.object(subprocess, "Popen"), patch.object(queue.time, "sleep") as pause:
            pause.side_effect = [None, None, KeyboardInterrupt, KeyboardInterrupt]
            for _ in range(2):
                with self.assertRaises(KeyboardInterrupt):
                    queue.watch(self.args, run, resend)
        run.assert_called_once_with(self.args, self.revision)
        self.assertEqual(resend.call_count, 4)
        self.assertEqual(Path(".build/mac-cloud.last").read_text().strip(), self.job)

    def test_unrecognized_summary_never_sent(self):
        folder = Path(".build/verify-mac.example")
        folder.mkdir()
        (folder / "summary.txt").write_text("unrelated file")
        with patch.object(mac, "deliver") as deliver:
            self.assertTrue(mac.resend(self.args, optional=True))
            with self.assertRaises(ValueError):
                mac.resend(self.args)
            deliver.assert_not_called()


if __name__ == "__main__":
    unittest.main()
