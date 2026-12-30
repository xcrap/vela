"""Exercise validation with synthetic reports and no benchmark processes."""
from contextlib import redirect_stdout, redirect_stderr
import copy
import io
from itertools import permutations
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from replay_native import APPS, LANGS, STEPS, replay, summarize
from run import ALPHA, PREFLIGHT, compare, stats
from upstream.full import run as full
from upstream.full.build import REV, setup


ENV = {"architecture": "x86_64", "os": "Linux test fixture"}


def apps():
    times = dict(vela=100, blood=50, rust=100)
    samples = [dict(round=i, order=order, results={k: dict(cpu_ns=v, wall_ns=v+1, peak_rss_bytes=1024)
                                                 for k, v in times.items()})
               for i, order in enumerate(list(permutations(LANGS)) * 5)]
    verdicts = {k: compare([100] * 30, [times[k]] * 30, 0.05 / 24) for k in LANGS[1:]}
    case = dict(samples=samples, vs=verdicts, builds={k: dict(sha256=k) for k in LANGS},
                input_sha256="input", input_bytes=42, output="output")
    for metric in ("cpu_ns", "wall_ns", "peak_rss_bytes"):
        case[metric] = {k: stats([s["results"][k][metric] for s in samples]) for k in LANGS}
    return dict(time_utc="first", environment=ENV, strict_pass=False, strict_languages=LANGS[1:],
                languages=LANGS, primary_clock="child_user_plus_system_cpu_ns", rounds=30,
                minimum_fraction=0.03, per_comparison_alpha=0.05 / 24,
                cases={k: dict(copy.deepcopy(case), preflight_cases=n) for k, n in APPS.items()})


class Native(unittest.TestCase):
    def test_check_validates_every_worker_and_all_rows(self):
        output = subprocess.CompletedProcess([], 0, "ROW a 42 0", "")
        with patch.object(subprocess, "run", return_value=output) as call, redirect_stderr(io.StringIO()):
            full.run_one(Path(), "vela", "a", "42", check=True)
            self.assertEqual(call.call_args.kwargs["env"]["BVR_CHECK"], "1")
            with self.assertRaises(ValueError):
                full.run_one(Path(), "vela", "a", "42")
            with self.assertRaisesRegex(ValueError, "a/vela, b/vela"):
                full.verify(Path(), {"a": "43", "b": "42"}, ("vela",))

    def test_network_and_large_tokens_keep_their_own_corrections(self):
        for name, count, alpha in [("tcp", 13, 0.05 / 4), ("tokens-large", 14, 0.05 / 24)]:
            data = apps()
            data["per_comparison_alpha"] = alpha
            case = data["cases"]["tokens"]
            case["preflight_cases"] = count
            case["vs"] = {lang: compare([100] * 30, [value] * 30, alpha)
                          for lang, value in [("blood", 50), ("rust", 100)]}
            data["cases"] = {name: case}
            self.assertEqual(replay(data)[0], name)
            data["per_comparison_alpha"] = 0.05
            with self.assertRaises(ValueError):
                replay(data)

    def test_posix_process_clock_is_used_even_when_wait4_is_zero(self):
        report = apps()
        expected = replay(report)
        report["primary_clock"] = "posix_child_process_cpu_ns"
        for case in report["cases"].values():
            for sample in case["samples"]:
                for observation in sample["results"].values():
                    observation["wait4_cpu_ns"] = 0
        self.assertEqual(replay(report), expected)
        other = apps()
        other["time_utc"] = "second"
        with self.assertRaisesRegex(ValueError, "matching clocks"):
            summarize([report, other])
        report["cases"]["tokens"]["samples"][0]["results"]["blood"]["cpu_ns"] = 0
        with self.assertRaises(ValueError):
            replay(report)

    def test_strict_app_loss_and_tie(self):
        report = apps()
        kind, verdicts = replay(report)
        self.assertEqual(kind, "apps")
        self.assertEqual(verdicts["tokens", "blood"], "loss")
        self.assertEqual(verdicts["tokens", "rust"], "inconclusive")
        for error in ("threshold", "order", "strict gate", "host"):
            bad = copy.deepcopy(report)
            if error == "threshold":
                bad["per_comparison_alpha"] = 0.05 / 12
            elif error == "order":
                bad["cases"]["tokens"]["samples"][1]["order"] = LANGS
            elif error == "host":
                bad["environment"]["os"] = "macOS"
            else:
                bad["strict_pass"] = True
            with self.assertRaisesRegex(ValueError, error):
                replay(bad)

    def test_repeated_claim_requires_two_runs_and_both_rivals(self):
        report = apps()
        with self.assertRaisesRegex(ValueError, "distinct runs"):
            summarize([report, report])
        repeat = copy.deepcopy(report)
        repeat["time_utc"] = "second"
        out = io.StringIO()
        with redirect_stdout(out):
            summarize([report, repeat])
        self.assertIn("0/6", out.getvalue())
        repeat["cases"]["balance"]["output"] = "other"
        with self.assertRaisesRegex(ValueError, "balance output"):
            summarize([report, repeat])

        repeat["cases"]["balance"]["output"] = "output"
        repeat["cases"]["balance"]["builds"]["rust"]["sha256"] = "different"
        with self.assertRaisesRegex(ValueError, "balance rust binary"):
            summarize([report, repeat])

    def test_app_preflight_and_supplemental_metrics(self):
        for error in ("preflight", "wall_ns samples", "peak_rss_bytes summary"):
            report = apps()
            case = report["cases"]["tokens"]
            if error == "preflight":
                case["preflight_cases"] = 0
            elif error == "wall_ns samples":
                case["samples"][0]["results"]["rust"]["wall_ns"] = -1
            else:
                case["peak_rss_bytes"]["vela"]["median"] *= 1024
            with self.assertRaisesRegex(ValueError, error):
                replay(report)

    def test_kernel_batches_and_workload_sizes(self):
        cases = {}
        for name, n in STEPS.items():
            samples = [dict(round=i, order=order, calls=dict(vela=1, blood=2, rust=3),
                            steps=n + (i*11 + 1) % 64, seed=0x82ad92c7 + (i+1) * 0x100008007,
                            result_u64="5", cpu_ns=dict(vela=1, blood=2, rust=3),
                            wall_ns=dict(vela=2, blood=4, rust=6))
                       for i, order in enumerate(list(permutations(LANGS)) * 4)]
            lengths = [s["steps"] for s in samples]
            cases[name] = dict(samples=samples, min_steps=min(lengths), max_steps=max(lengths),
                               vs={k: compare([1]*24, [1]*24, ALPHA) for k in LANGS[1:]},
                               cpu_ns={k: stats([1]*24) for k in LANGS},
                               wall_ns={k: stats([2]*24) for k in LANGS})
        report = dict(environment=ENV, preflight_cases=PREFLIGHT, strict_pass=False, rounds=24,
                      primary_clock="cpu_ns", minimum_fraction=0.03, per_comparison_alpha=ALPHA, cases=cases)
        self.assertEqual(replay(report)[0], "kernels")
        sample = cases["fib"]["samples"][1]
        sample["steps"] -= 1
        with self.assertRaisesRegex(ValueError, "fib inputs"):
            replay(report)
        sample["steps"] += 1
        # Times per call are still equal, so a median-only replay would pass.
        for key in ("calls", "cpu_ns", "wall_ns"):
            sample[key]["blood"] *= 2
        with self.assertRaisesRegex(ValueError, "fib batches"):
            replay(report)

    def test_descriptive_tie_and_malformed_elapsed_sample(self):
        times = dict(vela=50, blood=100, rust=50)
        samples = [dict(order=order, wall_ns=times.copy()) for order in permutations(LANGS)]
        cases = {k: dict(checksum=v, median_ns=times, samples=copy.deepcopy(samples))
                 for k, v in setup().items()}
        report = dict(environment=ENV, strict_pass=None, upstream_commit=REV, orders_per_row=6,
                      samples_per_process=5, metric="median of per-process median elapsed ns", cases=cases)
        kind, verdicts = replay(report)
        self.assertEqual(kind, "elapsed")
        self.assertEqual(verdicts["hex_encode", "blood"], "lead")
        self.assertEqual(verdicts["hex_encode", "rust"], "tie")
        cases["hex_encode"]["samples"][0]["wall_ns"]["blood"] = 0
        with self.assertRaisesRegex(ValueError, "hex_encode times"):
            replay(report)


if __name__ == "__main__":
    unittest.main()
