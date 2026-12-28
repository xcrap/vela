"""Isolated test workspace for native packages."""
from pathlib import Path
import subprocess
import tempfile
import unittest

VELA = Path(__file__).resolve().parents[1] / "vela"


class NativeCase(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)

    def build(self, source):
        path = self.base / "example.vel"
        path.write_text(source)
        program = self.base / "program"
        self.run_cmd(VELA, "build", path, "-o", program)
        return program

    def run_cmd(self, *args, status=0):
        p = subprocess.run(args, cwd=self.base, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, status, (p.stdout, p.stderr))
        return p
