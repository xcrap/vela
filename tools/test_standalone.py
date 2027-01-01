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
                # The Metal bridge is the only foreign source, for --with-gpu alone.
                if Path("vela/tools/darwin/gpu") not in path.parents:
                    self.assertNotIn(path.suffix, (".rs", ".c", ".h", ".m"))
                self.assertFalse(path.name.startswith("Cargo."))
                out = work / path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(archive.extractfile(item).read())
                out.chmod(item.mode)

        root = work / "vela"
        tools = work / "bin"
        tools.mkdir()
        for name in ("cargo", "rustc", "cc", "gcc", "clang", "python", "python3"):
            path = tools / name
            path.write_text('#!/bin/sh\necho "$0" >> "$HOME/unexpected"\nexit 1\n')
            path.chmod(0o755)
        env = dict(PATH=str(tools), HOME=str(work))
        if sys.platform == "linux":
            for tool in TOOLS:
                (tools / tool).symlink_to(shutil.which(tool))
        else:
            env["PATH"] += os.pathsep + "/usr/bin:/bin:/usr/sbin:/sbin"

        def invoke(*args):
            result = subprocess.run([root / "vela", *args], env=env, cwd=work, text=True,
                                    capture_output=True, timeout=300)
            self.assertFalse((work / "unexpected").exists())
            self.assertEqual(result.returncode, 0, (args, result.stderr))
            return result.stdout

        self.assertIn("Islands passed", invoke("test"))
        if sys.platform == "darwin":
            # The blocked Clang on PATH proves that this needs none.
            self.assertFalse(list((root / ".build").rglob("bridge-*")))
        usage = invoke("--help")
        self.assertIn("--with-gpu", usage)
        self.assertIn("vela library", usage)
        self.assertIn("--rename FIELD=KEY", usage)
        self.assertIn("--omit-empty FIELD", usage)
        for path in ("docs/library.md", "tools/library/build.sh", "tools/library/exports.vel", "tools/library/entries.vel",
                     "tools/library/darwin.sh", "tools/darwin/bench_entry.s"):
            self.assertTrue((root / path).is_file(), path)
        self.assertEqual(invoke("run", root / "examples/providers/check.vel"), "1250\n")
        self.assertIn("Shortest failure has 3 actions.", invoke("run", root / "examples/properties/main.vel"))
        trace = invoke("run", root / "examples/double_booking.vel")
        self.assertIn("0 --[A checks]--> 1 --[B checks]--> 3 --[A books]--> 7 --[B books]--> 15", trace)
        self.assertIn("8 reachable states", trace)
        race = invoke("run", root / "examples/async/race.vel").splitlines()
        self.assertIn(race, [
            ["In order: 4, 8", "Cancelled task 0", "First result: 8"],
            ["In order: 4, 8", "Cancelled task 1", "First result: 4"],
        ])
        self.assertIn("places.describe", invoke("map", root / "examples/islands/main.vel",
                                                "--module", "places"))
        env["VELA_DRIVER"] = "reference"
        invoke("rebuild")
        del env["VELA_DRIVER"]  # Stage selection alone activates the Vela reference.
        for stage in ("0", "1", "2"):
            env["VELA_STAGE"] = stage
            self.assertIn("Pico rises", invoke("run", root / "examples/islands/main.vel"))
        invoke("build", root / "examples/wasm/math.vel", "--target", "wasm32-unknown-unknown",
               "-o", work / "out.wasm")
        self.assertEqual((work / "out.wasm").read_bytes()[:4], b"\0asm")
        del env["VELA_STAGE"]
        # Only the optional JSON generator below needs Python.
        tests = work / "test suite"
        tests.mkdir()
        (tests / "test_text.vel").write_text(
            'import builder\nfn main() { out = byteVector(8)\n'
            'builder.appendU64(mut out, 42)\n'
            'if builder.finish(out)? != "42" { fail("builder") } }\n')
        self.assertIn("passed  ", invoke("test", "--changed", tests))
        self.assertIn("unchanged  ", invoke("test", "--changed", tests))
        (tools / "python3").unlink()
        (tools / "python3").symlink_to(sys.executable)
        (tests / "model.vel").write_text("struct Item { count: u64, title: string }\n")
        codec = tests / "codec.vel"
        invoke("derive", "json", tests / "model.vel", "--record", "Item", "-o", codec,
               "--rename", "count=item-count", "--omit-empty", "title")
        self.assertIn("fn decode(", codec.read_text())
        self.assertIn("OK", invoke("check", codec))
        if sys.platform == "linux" and platform.machine() == "x86_64":
            # Build the cross-target executable without an emulator or
            # system linker. Its runtime is exercised by freestanding_test.
            target = work / "arm64"
            invoke("build", root / "examples/freestanding/main.vel", "--target",
                   "aarch64-linux-freestanding", "-o", target)
            self.assertEqual(target.read_bytes()[16:20], b"\x02\0\xb7\0")
            for tool in ("as", "ld"):
                (tools / tool).symlink_to(shutil.which(tool))
            sql = work / "sql.vel"
            sql.write_text('import sqlite\nfn main() { print(sqlite.query(":memory:", "select ? as v", "Pico")?) }\n')
            self.assertEqual(invoke("run", sql), '[{"v":"Pico"}]\n')
            extended = work / "native.tgz"
            subprocess.run([sys.executable, "-B", ROOT / "tools/standalone.py", "--with-native", extended],
                           check=True)
            with tarfile.open(extended) as archive:
                for item in archive:
                    dest = work / item.name
                    if not dest.exists():
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(archive.extractfile(item).read())
            env["PATH"] = os.environ["PATH"]
            example = root / "examples/native"
            self.assertEqual(invoke("run", example / "main.vel", "--native", example / "vela.link"),
                             "Pico\n")


if __name__ == "__main__":
    unittest.main()
