"""Negative replay tests against an immutable historical run."""
import json
from pathlib import Path
import unittest

from audit import replay_cpu, replay_full, replay_jobs, replay_versions

BASE = Path(__file__).parent / "results/v0.5-wire"


def fixture(name):
    return json.loads((BASE / f"{name}.json").read_bytes())


class Audit(unittest.TestCase):
    def test_worker_and_version_samples(self):
        folder = BASE.parent / "v0.6-preview"
        jobs = json.loads((folder / "jobs.json").read_bytes())
        self.assertEqual(replay_jobs(jobs), 24)
        jobs["pool_faster_pairs"] += 1
        with self.assertRaisesRegex(ValueError, "worker faster pairs"):
            replay_jobs(jobs)
        versions = json.loads((folder / "versions.json").read_bytes())
        self.assertEqual(list(replay_versions(versions).values()), ["inconclusive"] * 10)
        versions["cases"]["tcp"]["samples"][0]["order"].reverse()
        with self.assertRaisesRegex(ValueError, "tcp version order"):
            replay_versions(versions)

    def test_strict_verdicts(self):
        for name, count, rounds, targets in (("kernels", 13, 24, 2), ("web", 1, 24, 2),
                                              ("apps", 6, 30, 4), ("upstream", 3, 24, 2)):
            with self.subTest(name=name):
                report = fixture(name)
                plan = (count, rounds, targets)
                self.assertEqual(len(replay_cpu(report, *plan)), count * 2)
                case = next(iter(report["cases"].values()))
                case["vs"]["blood"]["paired_faster"] += 1
                with self.assertRaises(ValueError):
                    replay_cpu(report, *plan)

    def test_lowered_threshold(self):
        report = fixture("apps")
        report["minimum_fraction"] = 0.01
        with self.assertRaisesRegex(ValueError, "margin"):
            replay_cpu(report, 6, 30, 4)

    def test_changed_wall_median_checksum_and_order(self):
        report = fixture("full")
        self.assertEqual(len(replay_full(report)), 34)
        for key in ("median", "checksum", "order"):
            with self.subTest(key=key):
                report = fixture("full")
                case = report["cases"]["hashmap"]
                if key == "order":
                    case["samples"][1]["order"] = case["samples"][0]["order"]
                elif key == "checksum":
                    case["checksum"] = "0"
                else:
                    case["median_ns"]["vela"] = 1
                with self.assertRaises(ValueError):
                    replay_full(report)


if __name__ == "__main__":
    unittest.main()
