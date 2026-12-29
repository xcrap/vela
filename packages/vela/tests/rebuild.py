"""Reproduce the module cycle with a blocked Rust compiler and a real linker."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages/vela/bootstrap"))
import cycle
import host


class Rebuild(unittest.TestCase):
    def test_bad_cache_does_not_replace_output(self):
        with tempfile.TemporaryDirectory() as name:
            build = Path(name)
            old = build / "vela-rebuilt"
            old.write_bytes(b"previous")
            with self.assertRaises(FileNotFoundError):
                cycle.rebuild(build)
            with patch.object(host, "validate", side_effect=[None, ValueError("changed")]):
                with patch.object(cycle, "build_again", return_value=build / "candidate"):
                    with self.assertRaisesRegex(ValueError, "changed"):
                        cycle.rebuild(build)
            self.assertEqual(old.read_bytes(), b"previous")

    def test_changed_object_invalidates_cache(self):
        with tempfile.TemporaryDirectory() as name, patch.object(host, "sources", return_value={}):
            folder = Path(name)
            for item in (*host.ARTIFACTS, "driver", "vela_host.d"):
                (folder / item).touch()
            driver = folder / "driver"
            host.record(folder, driver, {})
            host.validate(folder, driver)
            (folder / "entry.o").write_bytes(b"other object")
            with self.assertRaisesRegex(ValueError, "entry.o"):
                host.validate(folder, driver)

    def test_install_waits_for_rebuild(self):
        import fcntl
        with tempfile.TemporaryDirectory() as name:
            build = Path(name)
            with host.lock(build):
                with (build / "vela-host.lock").open("a") as stream:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with (build / "vela-host.lock").open("a") as stream:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_snapshot_precedes_runtime_compilation(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            with patch.object(host, "sources", return_value={"core.c": "before"}):
                host.snapshot(folder)
            with patch.object(host, "sources", return_value={"core.c": "after"}):
                with self.assertRaisesRegex(ValueError, "changed"):
                    host.record(folder, folder / "driver", host.initial(folder))

    def test_staging_through_directory_alias(self):
        with tempfile.TemporaryDirectory() as name:
            base = Path(name)
            folder = base / "stage" / "host"
            folder.mkdir(parents=True)
            alias = base / "alias"
            alias.symlink_to(folder.parent, target_is_directory=True)
            for item in (*host.ARTIFACTS, "driver"):
                (folder / item).touch()
            (folder / "vela_host.d").write_text(str(alias / "core.s") + ":\n")
            with patch.object(host, "sources", return_value={}):
                host.record(alias / "host", folder / "driver", {})

    def test_no_rustc(self):
        with tempfile.TemporaryDirectory() as name:
            marker = Path(name) / "rust-invoked"
            rust = Path(name) / "rustc"
            rust.write_text('#!/bin/sh\ntouch "$MARKER"\nexit 99\n')
            rust.chmod(0o700)
            env = {**os.environ, "PATH": name + os.pathsep + os.environ["PATH"],
                   "MARKER": str(marker), "VELA_STAGE": "2"}
            subprocess.run([ROOT / "vela", "rebuild"], env=env, cwd=name, check=True)
            self.assertFalse(marker.exists())
            built = ROOT / ".build/vela-rebuilt"
            original = ROOT / ".build/vela-stage2"
            for cmd in (["check", "examples/islands/main.vel", "--json"],
                        ["asm", "packages/vela/bootstrap/driver.vel"]):
                a, b = [subprocess.check_output([exe, *cmd], cwd=ROOT, env=env)
                        for exe in (original, built)]
                self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
