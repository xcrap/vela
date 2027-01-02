#!/usr/bin/env python3
"""Tests of rules.py with invented times. They need no device."""
import unittest

import rules


class Rules(unittest.TestCase):
    def judged(self, *ratios, rounds=12, gain=0.1):
        return rules.step({str(i): [ratio] * rounds for i, ratio in enumerate(ratios)}, gain)["passes"]

    def test_how_many_rounds_must_agree(self):
        self.assertEqual([rules.needed(n) for n in (5, 6, 10, 12, 20)], [6, 6, 9, 10, 15])
        for good, passes in ((9, False), (10, True)):
            self.assertEqual(rules.step({"a": [0.8] * good + [1.2] * (12 - good)}, 0.1)["passes"], passes)
        self.assertFalse(self.judged(0.5, rounds=9))

    def test_a_small_gain_changes_nothing(self):
        self.assertTrue(self.judged(0.89))
        self.assertFalse(self.judged(0.91))
        self.assertFalse(self.judged(0.8, gain=0.25))

    def test_no_kind_may_lose_too_much(self):
        self.assertTrue(self.judged(0.3, 1.49))
        self.assertFalse(self.judged(0.3, 1.51))

    def test_rounds_belong_together(self):
        with self.assertRaises(ValueError):
            rules.step({"a": [1.0] * 12, "b": [1.0] * 11}, 0.1)

    def test_steps_end_at_the_first_that_fails(self):
        yes, no = {"passes": True}, {"passes": False}
        for down, up, value in (([no, yes], [no, yes], 4), ([yes, no], [no, no], 2), ([yes, yes], [no, no], 1),
                                ([no, no], [yes, no], 8), ([no, no], [yes, yes], 16), ([yes, no], [yes, no], 4)):
            self.assertEqual(rules.walk([1, 2, 4, 8, 16], 2, down, up), value)
        self.assertEqual(rules.walk([4, 8], 0, [], [yes]), 8)

    def test_waiting(self):
        # 100 operations at a quarter of a nanosecond are 25 ns of patience.
        self.assertEqual(rules.waited((0.25, 0), 100, 20, 60, 5), 25)
        self.assertEqual(rules.waited((0.25, 0), 100, 26, 60, 5), 85)
        self.assertEqual(rules.waited((0, 0), 100, 26, 60, 5), 60)
        # Nobody waits for less than the least wait, even if it would help.
        self.assertEqual(rules.waited((0.25, 25), 100, 20, 60, 5), 25)
        self.assertEqual(rules.waited((0.25, 26), 100, 20, 60, 5), 60)

    def test_the_wait_counts_loops_that_wait_in_vain(self):
        # With 0.5 the large loop gets its shader after 40 ns and saves 185.
        # The small ones wait 5 ns instead of 2.5, next to 1 ns on the CPU.
        large, small = (100, 40, 200, 0), (10, 40, 1, 0)
        now, longer = (0.25, 0), (0.5, 0)
        self.assertEqual(rules.patience({"large": [large] * 12}, (now, longer), now)[0], longer)
        loops = {"large": [large] * 12, **{n: [small] * 12 for n in range(2)}}
        chosen, rows = rules.patience(loops, (now, longer), now)
        self.assertEqual((chosen, rows[longer]["passes"]), (now, False))
        # Together the loops still gain, but the small ones are now the worst.
        self.assertLess(rows[longer]["ratio"], 0.95)
        self.assertGreater(rows[longer]["worst"], rows[now]["worst"])
        # If the small ones do not wait at all, both sides gain.
        self.assertEqual(rules.patience(loops, (now, longer, (0.5, 6)), now)[0], (0.5, 6))

    def test_a_shorter_wait_can_win(self):
        loops = {"never ready": [(10, 1000, 1, 0)] * 12}
        choices = [(rate, 0) for rate in (0.125, 0.25, 0.5)]
        self.assertEqual(rules.patience(loops, choices, choices[1])[0], choices[0])
        self.assertEqual(rules.patience({"never ready": [(10, 1000, 1, 0)] * 4}, choices, choices[1])[0], choices[1])


if __name__ == "__main__":
    unittest.main()
