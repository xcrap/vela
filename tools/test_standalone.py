"""Reproduce the Rust-free source distribution and exercise the unpacked CLI."""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("sh cat chmod cmp cp dirname flock grep head ln mkdir mktemp mv rm "
         "sha256sum tail touch uname").split()


class Distribution(unittest.TestCase):
    def test_archive(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        work = Path(temp.name) / "standalone compiler"
        work.mkdir()
        one, two = work / "one.tgz", work / "two.tgz"
        for path in (one, two):
            subprocess.run([sys.executable, "-B", ROOT / "tools/standalone.py", path], check=True)
        self.assertEqual(one.read_bytes(), two.read_bytes())
        with tarfile.open(one) as archive:
            for item in archive:
                path = Path(item.name)
                self.assertEqual(path.parts[0], "vela")
                self.assertTrue(item.isfile())
                self.assertFalse({"..", ".git", ".build"}.intersection(path.parts))
                self.assertNotEqual(path.suffix, ".rs")
                self.assertFalse(path.name.startswith("Cargo."))
                out = work / path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(archive.extractfile(item).read())
                out.chmod(item.mode)

        root = work / "vela"
        tools = work / "bin"
        tools.mkdir()
        for name in ("cargo", "rustc"):
            path = tools / name
            path.write_text('#!/bin/sh\necho "$0" >> "$HOME/unexpected"\nexit 1\n')
            path.chmod(0o755)
        env = dict(PATH=str(tools), HOME=str(work))
        if sys.platform == "linux":
            for tool in TOOLS:
                (tools / tool).symlink_to(shutil.which(tool))
        else:
            env["PATH"] += os.pathsep + os.environ["PATH"]

        def invoke(*args):
            result = subprocess.run([root / "vela", *args], env=env, cwd=work, text=True,
                                    capture_output=True, timeout=300)
            self.assertFalse((work / "unexpected").exists())
            self.assertEqual(result.returncode, 0, (args, result.stderr))
            return result.stdout

        self.assertIn("Islands passed", invoke("test"))
        self.assertIn("places.describe", invoke("map", root / "examples/islands/main.vel",
                                                "--module", "places"))
        if sys.platform == "linux" and platform.machine() == "x86_64":
            env["PATH"] += os.pathsep + os.environ["PATH"]
            example = root / "examples/native"
            self.assertEqual(invoke("run", example / "main.vel", "--native", example / "vela.link"),
                             "Pico\n")


if __name__ == "__main__":
    unittest.main()
