#!/usr/bin/env python3
"""Tests of batches.py with an invented GPU. They need no device and do not
take the timing lock."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

import batches
import thresholds
from thresholds_test import Invented, Turn


class Base(unittest.TestCase):
    def result(self, launch):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            batches.judge(thresholds.Runs(Path(folder.name), launch, Turn()), 12)
        return said.getvalue().splitlines()[-1]

    def test_the_base_follows_the_times(self):
        # The CPU needs 0.2 ns for an operation. At 5.7 million that is 1.2 ms
        # for 10 steps and 1.8 ms for 100. The device needs `fixed` ns for both.
        for fixed, answer in ((1e5, "becomes 4,000,000"), (4e6, "stays"), (1.7e6, "stays")):
            with self.subTest(fixed):
                self.assertEqual(self.result(Invented(0.2, fixed, 0.0001)), f"RESULT batch base: 8,000,000 {answer}")

    def test_one_bad_kind_keeps_the_base(self):
        good, bad = Invented(0.2, 1e5, 0.0001), Invented(0.2, 6e6, 0.0001)
        self.assertTrue(self.result(lambda program, kind, *rest, **settings: (bad if kind == "tumble" else good)(
            program, kind, *rest, **settings)).endswith("stays"))

    def test_loops_that_just_qualify_must_not_lose(self):
        def rows(edge, gap):
            return {batches.EDGE: {"a": [edge] * 12}, batches.GAP: {"a": [gap] * 12}}
        self.assertTrue(batches.decide(rows(1.05, 0.8)))
        self.assertFalse(batches.decide(rows(1.2, 0.8)))
        self.assertFalse(batches.decide(rows(1.05, 0.95)))

    def test_sizes(self):
        def work(n, square, line):
            return square * n * n + line * n
        for square, line, n in ((0, 27, 21000), (23, 40, 54), (23, 40, 130)):
            with self.subTest(square=square, n=n):
                probes = (work(k * batches.PROBE, square, line) for k in (1, 2))
                self.assertEqual(batches.size(*probes, work(n, square, line)), n)


if __name__ == "__main__":
    unittest.main()
