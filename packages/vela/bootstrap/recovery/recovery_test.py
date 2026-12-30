"""Check Vela's recovery reports and independently validated entry-file edits."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "packages/vela/tests"))
from diagnostics import FOUR, PROGRAMS, apply
from fixes import KINDS


class Recovery(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.work = Path(project.name).resolve()
        self.entry = self.work / "main.vel"

    def vela(self, *args, status=1):
        proc = subprocess.run([ROOT / "vela", *args], cwd=self.work, capture_output=True,
                              env=dict(os.environ, VELA_DRIVER="reference", VELA_INCREMENTAL="0"),
                              timeout=120)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        return proc.stdout

    def report(self, source):
        self.entry.write_bytes(source.encode())
        data = json.loads(self.vela("check", self.entry.name, "--json"))
        self.assertIs(data["ok"], False)
        self.assertEqual(self.entry.read_bytes(), source.encode())
        return data

    def test_multiple_independent_errors(self):
        for case, (source, expected) in PROGRAMS.items():
            if expected is None:
                continue
            with self.subTest(case=case):
                report = self.report(source)
                rows = report["diagnostics"]
                self.assertIn({k: v for k, v in report.items() if k not in ("ok", "diagnostics")}, rows)
                found = []
                for row in rows:
                    fix = row.get("fix")
                    if fix:
                        pos = (fix["line"], fix["column"]) if "line" in fix else ()
                        fix = pos + (fix["remove"], fix["insert"])
                    found.append((row["line"], row["column"], row["code"], fix))
                self.assertEqual(found, expected)

    def test_preview_write_and_recheck(self):
        noise = "// Maß 🌊 ; ' /*\r\n"
        for case in ("block comment", "annotated let", "closed range near max", "step down",
                     "add mut", "move", "single quotes", "middle semicolon", "join", "float",
                     "signature mut", "swapped letters", "doubled letter", "letter case",
                     "function name", "field name", "type name", "case name"):
            with self.subTest(case=case):
                old, new = (noise + s.replace("\n", "\r\n") + noise for s in KINDS[case])
                rows = self.report(old)["diagnostics"]
                self.assertEqual(apply(old, rows), new)
                self.assertIn(b"@@", self.vela("fix", self.entry.name, status=0))
                self.assertEqual(self.entry.read_bytes(), old.encode())
                self.vela("fix", self.entry.name, "--write", status=0)
                self.assertEqual(self.entry.read_bytes(), new.encode())
                self.assertTrue(json.loads(self.vela("check", self.entry.name, "--json", status=0))["ok"])

    def test_unicode_columns_and_cap(self):
        source = 'fn main() {\r\n  print("São 🌊"); print(mistake)\r\n}\r\n'
        rows = self.report(source)["diagnostics"]
        self.assertEqual([(r["line"], r["column"]) for r in rows],
                         [(2, source.splitlines()[1].index(w)+1) for w in (";", "mistake")])
        self.assertEqual(apply(source, rows), source.replace("; ", "\r\n  "))
        source = "fn main() {\n" + "".join(f"  let v{i} = {i};\n" for i in range(40)) + "  print(bad)\n}\n"
        report = self.report(source)
        self.assertEqual(len(report["diagnostics"]), 20)
        self.assertEqual(report["omitted"], 61)
        self.assertEqual(report["diagnostics"][-1]["code"], "unknown_name")

    def test_ambiguous_edits_stay_unwritten(self):
        for body in ("n = 1\n  if true { let n = 2 }\n  print(n)",
                     "let n: u64 = 1e-1\n  print(n)",
                     "b = heap(1)\n  c = b\n  print(b[0])",
                     "for i in 0..=18446744073709551615 { print(i) }",
                     "counter = 1 // conuter\n  print(conuter)",
                     "counter = 1\n  counters = 2\n  print(conuter)"):
            with self.subTest(body=body):
                source = f"fn main() {{\n  {body}\n}}\n"
                rows = self.report(source)["diagnostics"]
                self.assertFalse(any("fix" in r for r in rows))
                self.vela("fix", self.entry.name, "--write")
                self.assertEqual(self.entry.read_text(), source)

    def test_signature_edit_requires_every_loan(self):
        declaration = "fn fill(b: u8[]) { b[0] = 4 }\n"
        for calls in ("", "fill(b)", "fill(mut b)\nfill(b)", "fill(mut b)\napply(fill)"):
            with self.subTest(calls=calls):
                source = declaration + "fn apply(f: fn(u8[])) {}\nfn main() {\nb = heap(1)\n" + calls + "\n}\n"
                rows = self.report(source)["diagnostics"]
                self.assertFalse(any("fix" in r for r in rows))
        main = "fn main() {\nb = heap(1)\nfill(mut b)\nfill(mut b)\n}\n"
        source = main + declaration
        rows = self.report(source)["diagnostics"]
        self.assertEqual(apply(source, rows), main + declaration.replace("fill(b:", "fill(mut b:"))

    def test_exact_edits_preserve_unresolved_name(self):
        rows = self.report(FOUR)["diagnostics"]
        self.assertEqual([r["code"] for r in rows if "fix" not in r], ["unknown_name"])
        self.assertIn("hint", rows[-1])
        self.vela("fix", self.entry.name, "--write")
        expected = FOUR.replace("let ", "").replace("fill(buffer)", "fill(mut buffer)").replace("= buffer", "= move buffer")
        self.assertEqual(self.entry.read_text(), expected)
        left = json.loads(self.vela("check", self.entry.name, "--json"))["diagnostics"]
        self.assertEqual([(r["line"], r["code"]) for r in left], [(11, "unknown_name")])
        self.assertIn("hint", left[0])
        self.assertNotIn("fix", left[0])

    def test_terminal_sanitizes_and_bounds_source(self):
        source = 'fn main() {\n  s = "' + "é漢" * 1000 + '\x1b[31m\u202e" + missing\n}\n'
        self.entry.write_text(source)
        proc = subprocess.run([ROOT / "vela", "check", self.entry.name], cwd=self.work,
                              env=dict(os.environ, VELA_DRIVER="reference"),
                              capture_output=True, timeout=120)
        self.assertEqual((proc.returncode, proc.stdout), (1, b""))
        message = proc.stderr.decode()
        self.assertIn("[unknown_name] undefined name 'missing'", message)
        self.assertIn("  ...", message)
        self.assertNotIn("\x1b", message)
        self.assertNotIn("\u202e", message)
        self.assertLess(len(message), 600)

    def test_sibling_and_unsupported_diagnostics_survive(self):
        sibling = self.work / "helper.vel"
        sibling.write_text("fn help() { print(unknown) }\n")
        report = self.report("import helper\nfn main() { helper.help() }\n")
        self.assertEqual(Path(report["file"]).name, "helper.vel")
        self.assertEqual(report["code"], "unknown_name")
        report = self.report("fn main() { a = heap(1)\nb = move a\nprint(a.len) }\n")
        self.assertEqual(report["code"], "use_after_move")
        self.assertNotIn("fix", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
