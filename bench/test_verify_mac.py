"""Test the Mac runner without a Mac, performance measurements or a network."""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import verify_mac as mac


class Verification(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.work)
        self.log = io.StringIO()
        for context in (redirect_stdout(self.log), redirect_stderr(self.log),
                        patch.dict(os.environ, VELA_STAGE="0"), patch.object(mac, "preflight")):
            context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)

    def simulate(self, suite=0, audit=0, complete=True, early=False):
        commands = []

        def job(cmd, **kwargs):
            commands.append((cmd[0], cmd[1], os.environ["VELA_STAGE"]))
            if "bench/suite.py" in cmd:
                self.assertIn("--repeat-full", cmd)
                if complete:
                    (self.work / "reports").mkdir()
                    (self.work / "reports/full-repeat.json").write_text("{}")
                output = "--- kernels ---\n" + "raw progress\n" * 25
                code = suite
            elif "bench/audit.py" in cmd:
                output, code = "Audit results\n", audit
            elif early and "Crashes.test_other_targets" in cmd:
                output = ("FAIL: test_other_targets\n" + "trace\n" * 30 +
                          f"AssertionError: {Path.home()}/project missing assembler\n")
                code = 1
            else:
                output, code = "seed output", 0
            return original([sys.executable, "-c", f"print({output!r}); quit({code})"], **kwargs)

        original = subprocess.Popen
        with patch.object(subprocess, "Popen", job):
            status, summary = mac.verify(self.work, self.log)
        return status, summary, commands

    def test_strict_miss_keeps_audit(self):
        code, summary, commands = self.simulate(suite=2)
        self.assertEqual(code, 2)
        self.assertIn("missed", summary)
        self.assertIn("Audit results", summary)
        self.assertIn("raw progress", self.log.getvalue())
        self.assertNotIn("raw progress", summary)
        self.assertEqual([x[-1] for x in commands], ["0", "0", "0", "2", "2"])

    def test_cross_link_failure_precedes_bootstrap(self):
        code, summary, commands = self.simulate(early=True)
        self.assertEqual((code, len(commands)), (1, 2))
        self.assertIn("FAIL: test_other_targets", summary)
        self.assertIn("missing assembler", summary)
        self.assertNotIn(str(Path.home()), summary)

    def test_incomplete_is_never_a_performance_miss(self):
        code, summary, commands = self.simulate(suite=2, complete=False)
        self.assertEqual((code, len(commands)), (1, 4))
        self.assertIn("Incomplete suite at kernels", summary)

    def test_failed_audit_overrides_suite_status(self):
        code, summary, _ = self.simulate(suite=2, audit=1)
        self.assertEqual(code, 1)
        self.assertIn("Report audit failed", summary)

    def test_success(self):
        code, summary, _ = self.simulate()
        self.assertEqual(code, 0)
        self.assertIn("Strict comparisons passed", summary)

    def test_private_summary_and_retry(self):
        profile = "vela-cloud"
        argv = ["verify_mac", "--cloud", profile]
        with patch.object(mac.platform, "system", return_value="Darwin"), \
             patch.object(mac.platform, "machine", return_value="arm64"), \
             patch.object(sys, "argv", argv), \
             patch.object(mac, "verify", return_value=(2, "Strict miss\n")) as verify, \
             patch.object(subprocess, "run") as run:
            run.side_effect = [subprocess.CompletedProcess([], 0, stdout="revision"),
                               None, subprocess.CalledProcessError(1, ["ssh"]), None]
            self.assertEqual(mac.main(), 2)
            argv.append("--resend")
            self.assertEqual(mac.main(), 0)
            self.assertEqual(verify.call_count, 1)
            final, retry = run.call_args_list[-2:]
            self.assertEqual(final, retry)
            self.assertEqual(final.args[0][-2], profile)
            data = final.kwargs["input"]
            self.assertIn(b"Strict miss", data)
            self.assertNotIn("Strict miss", final.args[0][-1])

    def test_receiver_keeps_complete_summary_on_short_write(self):
        args = type("Args", (), dict(cloud="test", ssh_config=None))
        data = "Test · $(touch should-not-exist)\n"
        with patch.object(subprocess, "run") as run:
            mac.deliver(args, "verify-mac.sample", data)
            remote = run.call_args.args[0][-1].replace("/workspace/vela", str(self.work))
        dest = self.work / ".build/mac-inbox/verify-mac.sample.txt"
        subprocess.run(["sh", "-c", remote], input=data.encode(), check=True)
        self.assertFalse((dest.parent / "should-not-exist").exists())
        self.assertEqual(dest.stat().st_mode & 0o077, 0)
        failed = subprocess.run(["sh", "-c", remote], input=b"partial")
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(dest.read_text(), data)
        self.assertEqual(list(dest.parent.iterdir()), [dest])


if __name__ == "__main__":
    unittest.main()
