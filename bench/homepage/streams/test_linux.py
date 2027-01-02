"""Protocol and mutation checks for Linux stream comparisons."""
import copy
from fractions import Fraction
import unittest

import linux_profile
import linux_streams
import linux_verdict as verdict
import run


class Linux(unittest.TestCase):
    def test_subtraction_and_warmup(self):
        row = dict(subtract=1, passes={"vela": 4}, samples={"vela": [
            [[50, 20], [90, 60]], [[50, 35], [55, 31]]]})
        self.assertEqual(linux_streams.cost(row, "vela"), [10, -1])
        self.assertEqual(verdict.compare([10, -1], [20, 20]), "noise")
        code = linux_streams.checked_source((run.HERE / "stream.vel").read_text())
        self.assertIn("for i in 0..u64(count.value) {\n        if !scan.utf8(", code)
        self.assertEqual(code.count("walk(doc, mut stats)"), 1)
        with self.assertRaises(ValueError):
            linux_streams.checked_source("fn main() {}")

    def test_threshold_and_noise(self):
        for value, outcome in ((97, "win"), (98, "close"), (100, "noise"), (104, "loss")):
            self.assertEqual(verdict.compare([value] * 24, [100] * 24), outcome)
        self.assertEqual(verdict.compare([60, 120] * 12, [100] * 24), "noise")
        self.assertEqual(verdict.both("win", "loss"), "split")
        self.assertEqual(verdict.both("win", "noise"), "noise")

    def test_repeat_identity(self):
        names = list(run.DRIVERS)
        sample = dict(revision="r", binaries_sha256={}, source_sha256={}, inputs_sha256={},
                      commands=run.DRIVERS, clock="ns", rounds=24, tools={}, order=run.orders(names, 24),
                      rows={"input": dict(passes=2, bytes=7, stdout="ok", ns={k: [5] * 24 for k in names})})
        self.assertEqual(list(verdict.table(sample, sample))[0][-3:], ["noise"] * 3)
        for key in ("commands", "order", "binaries_sha256", "inputs_sha256", "rounds", "revision"):
            bad = copy.deepcopy(sample)
            bad[key] = None
            with self.assertRaises(ValueError):
                list(verdict.table(sample, bad))
        changed = copy.deepcopy(sample)
        changed["rows"]["input"]["ns"]["blood"].pop()
        with self.assertRaises(ValueError):
            list(verdict.table(sample, changed))

    def test_midpoints(self):
        values = list(linux_profile.coefficients())
        self.assertEqual(len(set(values)), 1024)
        for i, n in enumerate(values):
            mid = Fraction(n, 10**59)
            left, right = float(f"{n-1}e-59"), float(f"{n+1}e-59")
            self.assertEqual((Fraction(left) + Fraction(right)) / 2, mid)
            self.assertEqual(float(f"{n}e-59"), right if i % 2 else left)


if __name__ == "__main__":
    unittest.main()
