"""Public standalone driver tests for explicit C links and SQLite."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
DECODER = ROOT / "examples/native"
SQL = ROOT / "packages/vela-sqlite/src/sqlite.c"


class Native(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="native, path ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.link = self.work / "decode.link"
        self.src = DECODER / "main.vel"
        self.output = self.work / "program"

    def vela(self, *args, ok=True):
        result = subprocess.run([ROOT / "vela", *args], env=dict(os.environ, VELA_DRIVER="self-hosted"),
                                cwd=self.work, capture_output=True, timeout=90)
        self.assertEqual(result.returncode == 0, ok, (args, result.stderr[-500:]))
        return result.stdout if ok else result.stderr

    def test_explicit(self):
        shutil.copyfile(DECODER / "decode.c", self.work / "input file.c")
        self.link.write_bytes(b" # linked explicitly\r\ninclude .\r\n input input file.c\nlibrary m")
        self.vela("build", self.src, "--native", self.link, "-o", self.output)
        self.assertEqual(subprocess.check_output([self.output]), b"Pico\n")
        self.vela("run", self.src, ok=False)
        self.vela("run", self.src, "--no-foreign", "--native", self.link, ok=False)
        self.assertEqual(self.vela("run", self.src, "--self-hosted", "--native", self.link), b"Pico\n")

    def test_protect_inputs(self):
        src = self.work / "decode.c"
        shutil.copyfile(DECODER / "decode.c", src)
        self.link.write_text("input decode.c\n")
        for path in (self.link, src):
            copy = path.read_bytes()
            self.vela("build", self.src, "--native", self.link, "-o", path, ok=False)
            self.assertEqual(path.read_bytes(), copy)

    def test_bad_manifest_keeps_output(self):
        self.output.write_bytes(b"keep")
        for line in ("include .", "# comment", "input", "input missing.c", "library ../x",
                     "library m -o", "option -o", "include decode.link", "input decode.link"):
            self.link.write_text(line)
            self.vela("build", self.src, "--native", self.link, "-o", self.output, ok=False)
            self.assertEqual(self.output.read_bytes(), b"keep")

    @unittest.skipUnless(SQL.is_file(), "the SQLite submodule is absent")
    def test_sqlite(self):
        app = self.work / "app.vel"
        app.write_text('import sqlite\nfn main() { print(sqlite.query(":memory:", "SELECT ? AS x", "Pico")?) }')
        self.vela("build", app, "--no-foreign", "-o", self.output, ok=False)
        self.assertFalse(self.output.exists())
        for options in ([], ["--self-hosted"]):
            self.assertIn(b"Pico", self.vela("run", app, *options))


if __name__ == "__main__":
    unittest.main()
