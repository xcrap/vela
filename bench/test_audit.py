"""Negative replay tests against an immutable historical run."""
import copy
import json
import random
from pathlib import Path
import unittest

from audit import (repeated_cpu, replay_cpu, replay_full, replay_identity, replay_jobs, replay_large_tokens, replay_ports,
                   replay_stability, replay_versions, replay_web_versions)

BASE = Path(__file__).parent / "results/v0.5-wire"


def fixture(name):
    return json.loads((BASE / f"{name}.json").read_bytes())


class Audit(unittest.TestCase):
    def test_repeated_workload_requires_both_rivals_twice(self):
        first = {(case, rival): "win" for case in ("a", "b", "c") for rival in ("blood", "rust")}
        second = first.copy()
        first["a", "blood"] = second["a", "rust"] = "loss"
        second["b", "rust"] = "inconclusive"
        self.assertEqual(repeated_cpu(first, second),
                         "1/3 beat both twice · comparisons 3 changed, 3 win · missed a, b")

    def test_port_samples(self):
        folder = BASE.parent / "v0.6-workers"
        ports = json.loads((folder / "paired-ports.json").read_bytes())
        full = json.loads((folder / "full.json").read_bytes())
        earlier = json.loads((BASE.parent / "v0.6-performance/full.json").read_bytes())
        self.assertEqual(ports["versions"]["earlier"]["assembly_sha256"],
                         earlier["environment"]["assembly_sha256"])
        replay_ports(ports, full)
        for error in ("port plan", "port workloads", "port order", "current assembly"):
            with self.subTest(error=error):
                changed = copy.deepcopy(ports)
                if error == "port plan":
                    changed["seed"] += 1
                elif error == "port workloads":
                    changed["cases"] = {}
                elif error == "port order":
                    next(iter(changed["cases"].values()))["samples"][0]["order"].reverse()
                else:
                    changed["versions"]["current"]["assembly_sha256"] = "0" * 64
                with self.assertRaisesRegex(ValueError, error):
                    replay_ports(changed, full)

    def test_large_token_samples(self):
        folder = BASE.parent / "v0.6-workers"
        reports = [json.loads((folder / f"{name}.json").read_bytes())
                   for name in ("large-tokens", "large-tokens-repeat", "large-versions")]
        replay_large_tokens(*reports)
        for error in ("threshold", "input_sha256", "order", "version order"):
            with self.subTest(error=error):
                first, repeat, versions = copy.deepcopy(reports)
                if error == "threshold":
                    first["per_comparison_alpha"] = 0.05 / 4
                elif error == "input_sha256":
                    repeat["cases"]["tokens-large"]["input_sha256"] = "0" * 64
                else:
                    report = first if error == "order" else versions
                    report["cases"]["tokens-large"]["samples"][0]["order"].reverse()
                with self.assertRaisesRegex(ValueError, error):
                    replay_large_tokens(first, repeat, versions)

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

    def test_optional_expense_html(self):
        path = BASE.parent / "v0.6/versions.json"
        report = json.loads(path.read_bytes())
        original = replay_versions(report)
        extra = copy.deepcopy(report["cases"]["expenses"])
        # The supplemental pairs follow the ten existing shuffles.
        rng = random.Random(report["seed"])
        for _ in range(11):
            orders = [["previous", "current"], ["current", "previous"]] * 20
            rng.shuffle(orders)
        for sample, order in zip(extra["samples"], orders):
            sample["order"] = order
        report["expense_html"] = extra
        self.assertEqual(replay_versions(report), original)
        extra["current_faster"] += 1
        with self.assertRaisesRegex(ValueError, "expense-html version pairs"):
            replay_versions(report)

    def test_stability_uses_original_binaries(self):
        folder = BASE.parent / "v0.6-performance"
        original = json.loads((folder / "versions.json").read_bytes())
        extra = json.loads((folder / "stability.json").read_bytes())
        replay_stability(extra, original)
        extra["cases"]["fanout"]["binary_sha256"]["current"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "fanout stability binaries"):
            replay_stability(extra, original)

    def test_web_versions(self):
        folder = BASE.parent / "v0.6-performance"
        servers = [json.loads((folder / f"{name}.json").read_bytes()) for name in ("web", "pool")]
        report = json.loads((folder / "web-versions.json").read_bytes())
        replay_web_versions(report, servers)
        report["cases"]["4"]["samples"][0]["results"]["current"]["worker_cpu_ns"][1] += 1
        with self.assertRaisesRegex(ValueError, "web version CPU"):
            replay_web_versions(report, servers)

    def test_web_recheck(self):
        folder = BASE.parent / "v0.6-performance"
        servers = [json.loads((folder / f"{name}.json").read_bytes()) for name in ("web", "pool")]
        original = json.loads((folder / "web-versions.json").read_bytes())
        report = copy.deepcopy(original)
        report.update(seed=608, pairs=160)
        rng = random.Random(report["seed"])
        for workers in ("1", "4"):
            case = report["cases"][workers]
            orders = [["previous", "current"], ["current", "previous"]] * 80
            rng.shuffle(orders)
            groups = {order: [s for s in case["samples"] if s["order"][0] == order] * 4
                      for order in ("previous", "current")}
            case["samples"] = [groups[order[0]].pop() for order in orders]
            case["current_faster"] *= 4
        replay_web_versions(report, servers, original)
        with self.assertRaisesRegex(ValueError, "web version plan"):
            replay_web_versions(report, servers)
        original["binary_sha256"] = {"previous": "1" * 64, "current": "2" * 64}
        report["binary_sha256"] = original["binary_sha256"].copy()
        replay_web_versions(report, servers, original)
        report["binary_sha256"]["current"] = "3" * 64
        with self.assertRaisesRegex(ValueError, "web recheck binaries"):
            replay_web_versions(report, servers, original)
        report["binary_sha256"] = original["binary_sha256"].copy()
        report["assembly_sha256"]["previous"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "web recheck assembly"):
            replay_web_versions(report, servers, original)

    def test_elapsed_recheck(self):
        from audit import missed_leads, replay_recheck
        folder = BASE.parent / "v0.6-throughput"
        reports = [json.loads((folder / f"{name}.json").read_bytes())
                   for name in ("full", "full-repeat", "full-3", "full-4")]
        misses = missed_leads(reports)
        self.assertEqual(len(misses), 4)
        sample = copy.deepcopy(reports[0])
        sample["orders_per_row"] = 30
        sample["cases"] = {k: v for k, v in sample["cases"].items() if k in misses}
        for c in sample["cases"].values():
            c["samples"] *= 5
        replay_recheck(sample, reports)
        bad = copy.deepcopy(sample)
        bad["cases"].popitem()
        with self.assertRaisesRegex(ValueError, "missed workloads"):
            replay_recheck(bad, reports)
        bad = copy.deepcopy(sample)
        next(iter(bad["cases"].values()))["samples"].pop()
        with self.assertRaisesRegex(ValueError, "order"):
            replay_recheck(bad, reports)
        next(iter(sample["cases"].values()))["median_ns"]["vela"] += 1
        with self.assertRaisesRegex(ValueError, "medians"):
            replay_recheck(sample, reports)

    def test_kernel_builds(self):
        folder = BASE.parent / "v0.6-performance"
        report = json.loads((folder / "identity.json").read_bytes())
        replay_identity(report, folder)
        report["cases"]["bench/kernels.vel"]["before_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "before kernel assembly"):
            replay_identity(report, folder)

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
