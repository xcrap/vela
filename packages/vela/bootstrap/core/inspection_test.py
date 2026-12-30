"""Exercise human-readable inspection using only the standalone Linux tools."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


class Inspection(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        self.entry = self.directory / "main.vel"
        self.entry.write_text("""import tools
fn local() -> u64 { return tools.read(tools.input) }
fn main() { print(local()) }
""")
        (self.directory / "tools.vel").write_text("""// café☕
// Public items: read,
//   available
const input = 9
fn read(value: u64) -> u64 { return value }
fn available() {}
fn internal() {}
""")

    def inspect(self, cmd, *args, status=0):
        p = subprocess.run(["sh", ROOT / "packages/vela/bootstrap/core/hosted.sh",
                            cmd, self.entry, "--self-hosted", *args],
                           env=dict(os.environ, VELA_DRIVER="self-hosted"),
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, status, p.stderr)
        return p

    def test_map(self):
        result = self.inspect("map").stdout
        self.assertIn("  imports tools\n", result)
        self.assertIn("main.vel:2:4  fn local() -> u64", result)
        self.assertIn("  calls tools.read\n", result)
        self.assertIn("  called by main\n", result)
        self.assertIn("  uses constants tools.input\n", result)
        self.assertIn("tools.vel:4:7  const tools.input = 9", result)
        self.assertIn("tools.vel:5:4  fn tools.read(value: u64) -> u64", result)
        self.assertIn("fn tools.internal()", result)
        symbol = self.inspect("map", "--symbol", "tools.read").stdout
        self.assertIn("  impact local, main\n", symbol)
        self.assertNotIn("fn local()", symbol)
        report = json.loads(self.inspect("map", "--symbol", "tools.read", "--json").stdout)
        self.assertIn(report["symbol"]["signature"], symbol)
        self.assertEqual(report["impact"], ["local", "main"])

    def test_brief(self):
        result = self.inspect("brief").stdout
        self.assertIn("fn local() -> u64  // line 2", result)
        self.assertIn("  used by main", result)
        self.assertIn("fn tools.read(value: u64) -> u64", result)
        self.assertIn("const tools.input = 9", result)
        self.assertIn("fn tools.available()", result)
        self.assertNotIn("tools.internal", result)
        self.assertNotIn("impact", result)

    def test_control_characters(self):
        self.entry = self.directory / "Olá\u202e\x1b[2J.vel"
        self.entry.write_text('fn main() { print("Olá") }\n')
        for command in ("map", "brief"):
            result = self.inspect(command).stdout
            self.assertIn("Olá", result)
            self.assertNotIn("\x1b", result)
            self.assertNotIn("\u202e", result)

    def test_errors_without_partial_output(self):
        unknown = self.inspect("map", "--symbol", "absent", status=1)
        self.assertIn("unknown symbol", unknown.stderr)
        self.assertEqual(unknown.stdout, "")
        self.inspect("map", "--limit", "3", status=1)
        self.entry.write_text("fn main() { print(missing) }")
        for command in ("brief", "map"):
            result = self.inspect(command, status=1)
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)


if __name__ == "__main__":
    unittest.main()
