"""Conservative spelling repairs in the Vela recovery pass."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "packages/vela/tests"))
from diagnostics import apply
from fixes import KINDS, main


class Spelling(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name).resolve()
        self.entry = self.work / "main.vel"

    def vela(self, *args, status):
        p = subprocess.run([ROOT / "vela", *args], cwd=self.work, capture_output=True,
                           timeout=60, env=dict(os.environ, VELA_DRIVER="reference", VELA_INCREMENTAL="0"))
        self.assertEqual(p.returncode, status, p.stdout + p.stderr)
        return p.stdout

    def inspect(self, source):
        self.entry.write_bytes(source.encode())
        report = json.loads(self.vela("check", "main.vel", "--json", status=1))
        self.assertFalse(report["ok"])
        self.assertEqual(self.entry.read_bytes(), source.encode())
        self.assertTrue(report["diagnostics"])
        return report["diagnostics"]

    def test_exact_edits(self):
        for kind in ("swapped letters", "doubled letter", "letter case", "function name",
                     "field name", "type name", "case name"):
            for end in ("\n", "\r\n"):
                with self.subTest(kind=kind, end=end):
                    noise = "// Maß 🌊 漢字\n"
                    old, new = ((noise + s + noise).replace("\n", end) for s in KINDS[kind])
                    rows = self.inspect(old)
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(apply(old, rows), new)
                    self.vela("fix", "main.vel", "--write", status=0)
                    self.assertEqual(self.entry.read_bytes(), new.encode())
                    self.assertTrue(json.loads(self.vela("check", "main.vel", "--json", status=0))["ok"])

    def test_active_scope(self):
        for source, wrong, right in (
            (main("address = 1\n  if true { print(adress) }"), "adress", "address"),
            ("fn f(counter: u64) -> u64 { return conuter }\n" + main("print(f(2))"), "conuter", "counter"),
            ("struct Entry { height: u64 }\nfn f(p: Entry) -> u64 { return p.hieght }\n" +
             main("print(f(Entry(2)))"), "hieght", "height"),
        ):
            with self.subTest(source=source):
                self.assertEqual(apply(source, self.inspect(source)), source.replace(wrong, right))

    def test_uncertain_names_stay_unchanged(self):
        for source in (
            # A second candidate differs by one edit or two, including a
            # plausible alternative which is not an allowed repair itself.
            main("counter = 1\n  conutre = 2\n  print(conuter)"),
            main("counter = 1\n  conutor = 2\n  print(conuter)"),
            main("counter = 1\n  conutax = 2\n  print(conuter)"),
            main("rowCount = 1\n  rowCOunt = 2\n  print(rowcount)"),
            # Repeated spellings anywhere in the input, even outside code.
            main("counter = 1\n  print(conuter)\n  print(conuter)"),
            main('counter = 1\n  print("conuter")\n  print(conuter)'),
            main("counter = 1\n  print(conuter) // conuter"),
            main("counter = 1\n  print(conuter)", "struct P { conuter: u64 }\n"),
            main("counter = 1\n  print(conuter)", "fn f(counter: u64) { print(counter) }\n"),
            # Out of scope, wrong receiver or a separate name.
            main("if true { counter = 1 }\n  print(conuter)"),
            main("print(conuter)\n  counter = 1"),
            main("counter = 1\n  print(Counter)"),
            main("count = 1\n  print(cuont)"),
            main("swapxy = 1\n  print(swapyx)"),
            main("p = P(1)\n  print(p.hieght)", "struct P { width: u64 }\nstruct Q { height: u64 }\n"),
            main("print(u64(A.Shraed))", "enum A { Other }\nenum B { Shared }\n"),
            main("print(popcuont(5))"),
            main("print(mesaure())", "fn measure(n: u64) -> u64 { return n }\n"),
            main("counter = conuter\n  print(counter)"),
        ):
            with self.subTest(source=source):
                rows = self.inspect(source)
                self.assertFalse(any("fix" in r for r in rows), rows)
                self.vela("fix", "main.vel", "--write", status=1)
                self.assertEqual(self.entry.read_bytes(), source.encode())


if __name__ == "__main__":
    unittest.main(verbosity=2)
