"""Check the upstream CPU plans without building or timing any worker."""
from collections import Counter
from contextlib import redirect_stdout
import io
from itertools import permutations
import unittest
from unittest.mock import patch

from upstream import run as upstream


class Scheduling(unittest.TestCase):
    def exercise(self, languages):
        # C and PHP are deliberately faster. They have no part in the strict verdict.
        cost = dict(vela=100, rust=120, blood=135, c=60, php=50)
        workers = {key: object() for key in languages}

        def reply(worker, name, lang, offset, n, answer, calls):
            self.assertIs(worker, workers[lang])
            self.assertEqual((offset, n, answer), (0, 4_000_000, 42))
            return cost[lang] * calls, (cost[lang] + 1) * calls

        with patch.object(upstream, "request", side_effect=reply):
            cases = upstream.measure(workers, dict.fromkeys(upstream.ROWS, 42))
        with redirect_stdout(io.StringIO()):
            self.assertTrue(upstream.summarize(cases, languages))
        self.assertEqual(len(cases), 3)
        for case in cases.values():
            orders = [sample["order"] for sample in case["samples"]]
            self.assertEqual(len(orders), 24)
            actual = Counter(tuple(k for k in order if k != "php") for order in orders)
            self.assertEqual(actual, Counter(permutations(("vela", "blood", "rust", "c"))))
            self.assertEqual(set(case["calls"]), set(languages))
            self.assertEqual(set(case["vs"]), {"rust", "blood"})
            self.assertEqual(set(case["cpu_ns"]), set(languages))
            if "php" in languages:
                self.assertEqual(Counter(order.index("php") for order in orders), {0: 12, 4: 12})
            else:
                self.assertTrue(all(len(order) == 4 for order in orders))

    def test_native(self):
        self.exercise(upstream.NATIVE)

    def test_with_php(self):
        self.exercise(upstream.ALL)


if __name__ == "__main__":
    unittest.main()
