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

    def test_map_module(self):
        text = self.inspect("map", "--module", "tools").stdout
        self.assertIn("fn tools.internal()", text)
        self.assertIn("  called by local\n", text)
        self.assertNotIn("fn local()", text)
        whole = json.loads(self.inspect("map", "--json").stdout)
        tools = json.loads(self.inspect("map", "--module", "tools", "--json").stdout)
        self.assertEqual(tools["modules"], whole["modules"][1:])
        self.assertEqual(tools["symbols"], whole["symbols"][2:])
        self.assertEqual(tools["total"], 4)
        self.assertNotIn("next", tools)
        for offset in range(5):
            page = json.loads(self.inspect("map", "--limit", "0", "--json", "--offset",
                                           str(offset), "--module", "tools").stdout)
            self.assertEqual(page["total"], 4)
            self.assertEqual(page["symbols"], tools["symbols"][offset:offset + 1])
            self.assertEqual(page.get("next"), offset + 1 if offset < 3 else None)
        entry = json.loads(self.inspect("map", "--module", "main", "--offset", "1", "--json").stdout)
        self.assertEqual(entry["symbols"], whole["symbols"][1:2])
        self.assertEqual(entry["modules"], whole["modules"][:1])

    def test_map_module_errors(self):
        unknown = json.loads(self.inspect("map", "--module", "tool", "--json", status=1).stdout)
        self.assertEqual(unknown["code"], "unknown_module")
        for args in (("--offset", "1", "--json"), ("--module", "tools", "--offset", "1"),
                     ("--module", "tools", "--symbol", "local"),
                     ("--module", "tools", "--module", "main"),
                     ("--module", "tools", "--offset", "-1", "--json"),
                     ("--module", "tools", "--offset", str(2**64), "--json")):
            self.assertEqual(self.inspect("map", *args, status=1).stdout, "")

    def test_brief(self):
        result = self.inspect("brief").stdout
        self.assertIn("fn local() -> u64  // line 2", result)
        self.assertIn("  used by main", result)
        self.assertIn("fn tools.read(value: u64) -> u64", result)
        self.assertIn("const tools.input = 9", result)
        self.assertIn("fn tools.available()", result)
        self.assertNotIn("tools.internal", result)
        self.assertNotIn("impact", result)

    def test_brief_selections(self):
        module = self.inspect("brief", "--module", "tools").stdout
        self.assertIn("fn tools.available()", module)
        self.assertNotIn("fn local(", module)
        self.assertNotIn("tools.internal", module)
        self.assertNotIn("tools.input", module)
        selected = self.inspect("brief", "--symbol", "local").stdout
        self.assertIn("used by main", selected)
        self.assertIn("# uses", selected)
        self.assertIn("const tools.input = 9", selected)
        self.assertIn("fn tools.read(", selected)
        self.assertNotIn("tools.available", selected)
        self.assertNotIn("impact", selected)
        entry = self.entry
        self.entry = self.directory / "tools.vel"
        focused = self.inspect("brief", "--symbol", "read", "--entry", entry).stdout
        self.assertIn("fn read(", focused)
        self.assertIn(f"used by local ({entry}:2)", focused)
        self.assertNotIn("available", focused)
        overview = self.inspect("brief", "--entry", entry).stdout
        self.assertIn("fn internal()", overview)
        self.assertNotIn("fn local(", overview)
        self.assertIn("used by local", overview)

    def test_brief_dependencies(self):
        (self.directory / "types.vel").write_text("""// Public: get
enum Color { Red }
struct Item { value: Color }
fn get() -> Item { return Item(Color.Red) }
fn private() {}
""")
        (self.directory / "middle.vel").write_text("import types\nfn point() -> types.Item { return types.get() }\n")
        self.entry.write_text("import middle\nimport hex\nfn main() { p = middle.point() }\n")
        for selection in (("--module", "types"), ("--module", "middle"), ("--symbol", "main")):
            out = self.inspect("brief", *selection).stdout
            self.assertIn("struct types.Item", out)
            self.assertIn("enum types.Color", out)
            self.assertNotIn("private", out)
        self.assertIn("fn hex.encode(", self.inspect("brief", "--module", "hex").stdout)
        self.assertIn("fn hex.decode(", self.inspect("brief", "--symbol", "hex.decode").stdout)

    def test_brief_package_entry(self):
        package = self.directory / "packages" / "tools"
        package.mkdir(parents=True)
        helper = package / "tools.vel"
        (self.directory / "tools.vel").rename(helper)
        entry = self.entry
        self.entry = helper
        text = self.inspect("brief", "--entry", entry, "--symbol", "read").stdout
        self.assertIn(f"used by local ({entry}:2)", text)
        self.entry = self.directory / "alias.vel"
        self.entry.symlink_to(helper)
        self.assertIn("does not import", self.inspect("brief", "--entry", entry, status=1).stderr)

    def test_brief_errors(self):
        other = self.directory / "other.vel"
        other.write_text("fn other() {}")
        for options in (("--symbol", "missing"), ("--module", "missing"), ("--entry", other),
                        ("--symbol", "local", "--module", "tools"), ("--symbol",),
                        ("--entry", self.entry, "--entry", self.entry), ("--offset", "1")):
            result = self.inspect("brief", *options, status=1)
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)

    def test_check_linked_programs_without_running_adapters(self):
        for sample in ("native/main.vel", "transport/main.vel", "async/providers.vel"):
            with self.subTest(sample=sample):
                self.entry = ROOT / "examples" / sample
                self.assertTrue(json.loads(self.inspect("check", "--json").stdout)["ok"])
                self.assertIn("OK", self.inspect("check").stdout)
                self.assertIn("fn main()", self.inspect("brief").stdout)
                self.assertTrue(json.loads(self.inspect("map", "--json").stdout)["ok"])
                self.inspect("build", "-o", self.directory / "program", status=1)
                self.assertFalse((self.directory / "program").exists())

    def test_native_contracts(self):
        for source, code in (
            ("extern fn main()", "extern_link"),
            ("extern fn bad() -> bool", "extern_type"),
            ("extern fn bad(n: f64)", "extern_type"),
            ("extern fn bad(b: Socket)", "extern_type"),
            ("extern fn bad(a: u64[], mut b: u64[])\nfn f(mut x: u64[]) { bad(x, mut x) }", "borrow_conflict"),
            ("extern fn bad(mut a: u8[])\nfn f(a: u8[]) { bad(mut a) }", "read_only"),
            ('fn g(i: u64) {}\nfn f() { g() }', "arity"),
            ('fn g() {}\nfn f() { g(1) }', "arity"),
            ('import scan\nfn f() { n = scan.integer("1") }', "arity"),
            ('import scan\nfn f() { n = scan.integer("1", 0, 3) }', "arity"),
            ('import sqlite\nfn f() { sqlite.exec("x")? }', "arity"),
            ('import sqlite\nfn f() { sqlite.scan("x", "q", "", "", "", "", "")? }', "arity"),
            ('import sqlite\nfn f() { sqlite.query("x", 123)? }', "type_mismatch"),
        ):
            with self.subTest(source=source):
                self.entry.write_text(source)
                report = json.loads(self.inspect("check", "--json", status=1).stdout)
                self.assertEqual(report["code"], code, report)
                self.assertEqual(report["file"], str(self.entry))
        self.entry.write_text('fn main() { sqlite_query("x", "q")? }')
        self.inspect("check", "--json", status=1)
        self.entry.write_text('import sqlite\nfn main() { sqlite.batch("x", "q", "", "", "", "")? }')
        self.assertIn("OK", self.inspect("check").stdout)
        self.inspect("asm", status=1)
        self.entry.write_text("extern fn label(s: string) -> string\nfn main() { print(label(arg(1))) }")
        self.assertIn("extern fn label", self.inspect("map").stdout)
        self.inspect("asm", status=1)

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
