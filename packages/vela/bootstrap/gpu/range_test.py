"""Try the arithmetic of ranges.vel on the CPU, without a GPU and without a kernel.

    python3 -B packages/vela/bootstrap/gpu/range_test.py

The quick version of a kernel leaves out a test where a range shows that an
index is inside its array. testing/rules.vel takes every pair of ranges between
numbers where a type or a rule changes, and looks for operands whose result is
not in the range that ranges.vel gives. Results wrap there as they do in Vela.
Conditions, names and functions are left to sanitizer_test.py.

It also leaves out the tests for subnormal f32 numbers where two exponents show
that none can appear. testing/exponents.vel compares these rules with the f32
arithmetic of the CPU.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from metal import environment

GPU = Path(__file__).resolve().parent
ROOT = GPU.parents[3]
MODULES = ("scanner", "declarations", "types", "syntax", "literals", "tree", "core/decimal",
           "gpu/spelling", "gpu/typing", "gpu/program", "gpu/ranges")
TYPES = {"1": "u64", "2": "i64", "24": "u32"}
ANY = {"+", "-", "*", "/", "%", "&", "|", "^", "<<", ">>"}
# What ranges.vel has a rule for. Everything else gives the whole type.
RULES = {"1": ANY, "2": {"+", "-", "*", "/"}, "24": ANY}


class Rules(unittest.TestCase):
    def lines(self, change=lambda text: text, program="rules"):
        """What a program in testing prints, perhaps with a changed rule."""
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            for name in (*MODULES, f"gpu/testing/{program}"):
                shutil.copy(GPU.parent / f"{name}.vel", work)
            ranges, rules = work / "ranges.vel", work / f"{program}.vel"
            ranges.write_text(change(ranges.read_text()))
            rules.write_text(rules.read_text().replace("import gpu/", "import "))
            made = subprocess.run([ROOT / "vela", "build", rules, "-o", work / "rules"], cwd=ROOT, env=environment(), capture_output=True, text=True, timeout=300)
            self.assertEqual(made.returncode, 0, made.stderr)
            return subprocess.run([work / "rules"], check=True, capture_output=True, text=True, timeout=300).stdout.splitlines()

    def test_no_result_is_outside_of_its_range(self):
        lines = self.lines()
        self.assertEqual([line for line in lines if line.startswith("wrong")], [])
        found = {match[0]: int(match[2]) for match in (re.fullmatch(r"type (\d+) (\S+) (\d+) ranges, 0 wrong", line) for line in lines)
                 for match in [(f"{TYPES[match[1]]} {match[2]}", match[1], match[3])]}
        self.assertEqual({name for name, count in found.items() if count > 1000}, {f"{TYPES[t]} {op}" for t in RULES for op in RULES[t]})
        self.assertEqual(len(found), len(TYPES) * len(ANY))

    def test_a_wrong_rule_is_noticed(self):
        """Each change makes one rule forget that a result may wrap or round."""
        for name, old, new in (
                ("a sum that wraps", "if op == '+' && x.hi <= all.hi - y.hi {", "if op == '+' {"),
                ("a difference below zero", "if op == '-' && x.lo >= y.hi {", "if op == '-' && x.hi >= y.hi {"),
                ("a product that wraps", "x.hi <= all.hi / y.hi) {", "x.hi <= all.hi / y.hi + 1) {"),
                ("a shift that wraps", "x.hi <= all.hi >> y.hi {", "x.hi <= all.hi {"),
                ("a count beyond the width", "if y.hi > width { return Range(0, x.hi) }", ""),
                ("a divisor of zero", "if y.lo == 0 { return Range(0, x.hi) }", "if y.lo == 0 { return Range(1, x.hi) }"),
                ("a signed sum that wraps", "if op == '+' && calm {", "if op == '+' {"),
                ("a quotient of -1", "return Range(0 - far, far)", "return Range(0 - far, far - 1)")):
            with self.subTest(name):
                def change(text):
                    self.assertEqual(text.count(old), 1)
                    return text.replace(old, new)
                self.assertTrue(any(line.startswith("wrong") for line in self.lines(change)))

    def test_no_f32_is_subnormal_or_outside_of_its_exponents(self):
        lines = self.lines(program="exponents")
        self.assertEqual([line for line in lines if line.startswith("wrong")], [])
        found = {match[1]: int(match[2]) for line in lines if (match := re.fullmatch(r"exponents of (\w+) (\d+) claims, 0 wrong", line))}
        self.assertEqual(set(found), {"product", "sum", "root", "join"})
        self.assertGreater(found["product"], 5000)
        self.assertGreater(found["sum"], 2000)

    def test_a_wrong_exponent_is_noticed(self):
        for name, old, new in (
                ("subnormal products", "fn normal() -> u64 { return 4096 - 126 }", "fn normal() -> u64 { return 4096 - 127 }"),
                ("the magnitude of a product", "low = x.least + y.least - 4096", "low = x.least + y.least - 4095"),
                ("the digits of a rounded product", "if grid < low - 23 { grid = low - 23 }", "if grid < low - 22 { grid = low - 22 }"),
                ("the digits of a product", "grid = x.grid + y.grid - 4096", "grid = x.grid + y.grid - 4095"),
                ("a difference that is small", "return Fine(grid, grid)", "return Fine(spelling.least(x.least, y.least), grid)"),
                ("the digits of a sum", "grid = spelling.least(x.grid, y.grid)\n", "grid = x.grid\n"),
                ("an odd exponent under a root", "low = (x.least + 4096) / 2", "low = (x.least + 4097) / 2"),
                ("the digits of a root", "return Fine(low, low - 23)", "return Fine(low, low - 22)"),
                ("one side of a join", "return Fine(spelling.least(x.least, y.least), spelling.least(x.grid, y.grid))", "return y"),
                ("the digits of a literal", "grid = 4096 + power - 150", "grid = 4096 + power - 149")):
            with self.subTest(name):
                def change(text):
                    self.assertEqual(text.count(old), 1)
                    return text.replace(old, new)
                self.assertTrue(any(line.startswith("wrong") for line in self.lines(change, "exponents")))


if __name__ == "__main__":
    unittest.main()
