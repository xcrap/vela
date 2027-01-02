"""Try the arithmetic of ranges.vel on the CPU, without a GPU and without a kernel.

    python3 -B packages/vela/bootstrap/gpu/range_test.py

The quick version of a kernel leaves out a test where a range shows that an
index is inside its array. testing/rules.vel takes every pair of ranges between
numbers where a type or a rule changes, and looks for operands whose result is
not in the range that ranges.vel gives. Results wrap there as they do in Vela.
Conditions, names and functions are left to sanitizer_test.py.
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
           "gpu/spelling", "gpu/typing", "gpu/program", "gpu/ranges", "gpu/testing/rules")
TYPES = {"1": "u64", "2": "i64", "24": "u32"}
ANY = {"+", "-", "*", "/", "%", "&", "|", "^", "<<", ">>"}
# What ranges.vel has a rule for. Everything else gives the whole type.
RULES = {"1": ANY, "2": {"+", "-", "*", "/"}, "24": ANY}


class Rules(unittest.TestCase):
    def lines(self, change=lambda text: text):
        """What rules.vel prints, perhaps with a changed rule."""
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            for name in MODULES:
                shutil.copy(GPU.parent / f"{name}.vel", work)
            ranges, rules = work / "ranges.vel", work / "rules.vel"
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


if __name__ == "__main__":
    unittest.main()
