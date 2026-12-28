"""Checks for pairwise performance reports, including ambiguous results."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import unittest

from audit import replay_bulk, replay_stability
from head_to_head import elapsed_label, pair_label, report, wall_median

RESULTS = Path(__file__).parent / "results"


class HeadToHead(unittest.TestCase):
    def test_strict_verdicts_require_agreement(self):
        for a, b, expected in (("loss", "loss", "Blood"), ("win", "win", "Vela"),
                               ("inconclusive", "inconclusive", "inconclusive"),
                               ("win", "inconclusive", "changed"), ("loss", "win", "changed")):
            self.assertEqual(pair_label(a, b, "Blood"), expected)

    def test_symmetric_elapsed_margin(self):
        self.assertEqual(elapsed_label([0.97] * 4, "Blood"), "Vela")
        self.assertEqual(elapsed_label([1 / 0.97] * 4, "Blood"), "Blood")
        for ratios in ([0.96, 0.96, 0.96, 1.01], [1.01] * 4, [1.0] * 4):
            self.assertEqual(elapsed_label(ratios, "Blood"), "close or mixed")

    def test_rival_isolation(self):
        for rival, leads, other in (("blood", 37, "Rust"), ("rust", 37, "versus Blood")):
            with redirect_stdout(io.StringIO()) as output:
                report(RESULTS / "v0.6-workers", rival)
            text = output.getvalue()
            self.assertIn(f"Across all four runs Vela led on {leads},", text)
            self.assertNotIn(other, text)
            self.assertEqual(text.count("| `"), 41)

    def test_elapsed_uses_raw_batch_samples(self):
        data = json.loads((RESULTS / "v0.6-workers/pool.json").read_bytes())
        case = next(iter(data["cases"].values()))
        wall_median(case, "blood")
        case["requests_per_batch"] += 1
        with self.assertRaisesRegex(ValueError, "elapsed median"):
            wall_median(case, "blood")

    def test_bulk_inputs_and_order(self):
        root = RESULTS / "v0.6-bulk"
        first = json.loads((root / "bulk.json").read_bytes())
        repeat = json.loads((root / "bulk-repeat.json").read_bytes())
        replay_bulk(first, repeat)
        sample = repeat["cases"]["expenses-4096"]["samples"][0]
        sample["order"].reverse()
        with self.assertRaisesRegex(ValueError, "measurement order"):
            replay_bulk(first, repeat)
        sample["order"].reverse()
        sample["results"]["blood"]["database_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "database size"):
            replay_bulk(first, repeat)

    def test_bulk_diagnostics_require_original_binaries(self):
        root = RESULTS / "v0.6-bulk"
        extra = json.loads((root / "bulk-pairs.json").read_bytes())
        original = json.loads((root / "versions.json").read_bytes())
        names = ("expenses", "tcp")
        replay_stability(extra, original, names)
        extra["cases"]["expenses"]["binary_sha256"]["previous"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "expenses stability binaries"):
            replay_stability(extra, original, names)


if __name__ == "__main__":
    unittest.main()
