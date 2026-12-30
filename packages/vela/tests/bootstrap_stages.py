"""Refuse a mismatched rebuild and check selection without triggering a real build."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

FRONT = Path(__file__).resolve().parents[1] / "bootstrap"
sys.path.insert(0, str(FRONT))
import modules


class Stages(unittest.TestCase):
    def test_bad_assembly_cannot_reach_the_linker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scanner.s").write_text("expected")
            source = FRONT / "scanner.vel"
            def emit(driver, module, dest):
                dest.write_text("changed")
            with patch.object(modules, "SOURCES", [source]), patch.object(modules, "compile", emit), \
                    patch.object(subprocess, "run") as spawn:
                with self.assertRaisesRegex(ValueError, "scanner.vel"):
                    modules.assemble("stage1", root / "front", reference=root)
                spawn.assert_not_called()

    def test_select_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def script(name, contents):
                f = root / name
                f.write_text("#!/bin/sh\n" + contents + "\n")
                f.chmod(0o700)
            script("vela", 'test "$VELA_DRIVER:$VELA_STAGE:$1" = reference:0:bootstrap || exit 18\nexit 17')
            script("seed", "exit 0")
            for name in ("vela-bootstrap", "vela-stage2"):
                script(name, "exit 0")
            def select(stage):
                return subprocess.run(["sh", "-ec",
                    'root=$1; build=$1; driver=$1/seed; . "$2"; echo "$driver"',
                    "select", root, FRONT / "select.sh"], capture_output=True,
                    env={**os.environ, "VELA_STAGE": stage, "VELA_DRIVER": "default"}, text=True)
            for stage, expected in (("0", "seed"), ("1", "vela-bootstrap"), ("2", "vela-stage2")):
                self.assertEqual(select(stage).stdout.strip(), str(root / expected))
            self.assertNotEqual(select("3").returncode, 0)
            (root / "vela-stage2").unlink()
            self.assertEqual(select("2").returncode, 17)
            self.assertEqual(select("1").returncode, 0)


if __name__ == "__main__":
    unittest.main()
