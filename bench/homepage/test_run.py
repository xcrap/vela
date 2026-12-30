"""Focused checks for bench/homepage/run.py. Reads no clocks and builds nothing."""
from collections import Counter
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402


def digest(root):
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


class HomepageTest(unittest.TestCase):
    def test_fixtures_are_deterministic(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            run.generate(Path(a) / "data")
            run.generate(Path(b) / "data")
            self.assertEqual(digest(Path(a) / "data"), digest(Path(b) / "data"))

    def test_expected_covers_boundaries(self):
        with tempfile.TemporaryDirectory() as d:
            prev = os.getcwd()
            os.chdir(d)
            try:
                run.generate(Path("data"))
                want = run.expected(Path("data"), lambda n: os.path.join("data", n))
            finally:
                os.chdir(prev)
        self.assertTrue(all(want[row] for row in run.ROWS))
        # Lines with two needles count once, as grep -c does.
        self.assertNotIn(":0\n", want["folder"])
        self.assertTrue(any(l.startswith("data/source/tail.txt:1:") for l in want["source"].splitlines()))

    def test_normalize(self):
        self.assertEqual(run.normalize("folder", "./b:2\na:0\na:1\n"), ["a:1", "b:2"])
        self.assertEqual(run.normalize("filter", "2\n1\n"), ["2", "1"])

    def test_exact_scalar_results_and_duplicate_hits(self):
        self.assertFalse(run.matches("filter", "2\n1", "2\n1\n"))
        self.assertFalse(run.matches("column", "1\r\n", "1\n"))
        self.assertFalse(run.matches("source", "a:1:pub fn\na:1:pub fn\n", "a:1:pub fn\n"))

    def test_line_integrity(self):
        for row in ("source", "regex", "folder"):
            for actual in ("x", "x\r\n", "x\n\n", "x\u2028"):
                self.assertFalse(run.matches(row, actual, "x\n"))
        self.assertTrue(run.matches("source", "./b\n./a\n", "a\nb\n"))
        self.assertFalse(run.matches("regex", "b\na\n", "a\nb\n"))

    def test_balanced_rival_orders(self):
        for n in (3, 4, 5):
            orders = run.orders_for(range(n))
            pairs = Counter()
            for order in orders:
                self.assertEqual(sorted(order), list(range(n)))
                pairs.update(zip(order, order[1:]))
            self.assertEqual(len(pairs), n * (n - 1))
            self.assertEqual(len(set(pairs.values())), 1)
            for column in zip(*orders):
                self.assertEqual(Counter(column), Counter({i: len(orders) // n for i in range(n)}))

    def test_declines_to_clear_unowned_data(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            keep = data / "note"
            keep.write_text("unchanged")
            with self.assertRaises(ValueError):
                run.generate(data)
            self.assertEqual(keep.read_text(), "unchanged")

    def test_measurement_orders_and_even_median(self):
        # Exercise only the bookkeeping. These are canned answers and fake timestamps.
        commands = {name: [name] for name in ("vela", "rust", "blood")}
        ticks = [tick for n in range(1, 7) for _ in commands for tick in (0, n * 10**9)]
        response = subprocess.CompletedProcess([], 0, stdout=b"42\n", stderr=b"")
        with patch.object(run.time, "perf_counter_ns", side_effect=ticks), \
                patch.object(run, "run_cmd", return_value=response):
            result = run.measure("column", commands, ".", "42\n", 6)
        self.assertEqual(result["commands"], commands)
        self.assertEqual(len(set(result["order"])), 6)
        for name in commands:
            self.assertEqual(result["median"][name], 3.5)
            self.assertEqual(result["seconds"][name], [1, 2, 3, 4, 5, 6])

    def test_every_sample_checks_output_and_status(self):
        good = subprocess.CompletedProcess([], 0, stdout=b"42\n", stderr=b"")
        for code, output in [(0, b"wrong\n"), (1, b"42\n")]:
            bad = subprocess.CompletedProcess([], code, stdout=output, stderr=b"")
            with patch.object(run.time, "perf_counter_ns", return_value=0), \
                    patch.object(run, "run_cmd", side_effect=[good, bad]):
                with self.assertRaisesRegex(ValueError, "round 2"):
                    run.measure("column", {"vela": ["vela"]}, ".", "42\n", 2)


if __name__ == "__main__":
    unittest.main()
