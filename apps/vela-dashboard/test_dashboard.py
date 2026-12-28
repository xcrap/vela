"""Dashboard checks use synthetic timings and the pinned checksum list."""
import copy
import hashlib
from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from dashboard_fixtures import APP_GROUPS, apps, kernel
from gaps import explain
from prepare import check_app_repeat, check_cpu_repeat, check_web_repeat, web_section, wins
from full_bvr import GOLDEN, LANGS, REVISION, leaders, prepare_checks, prepare_full

APP = Path(__file__).resolve().parent
ROOT = APP.parents[1]
VELA = ROOT / "vela"


def fixture(environment):
    # Synthetic process medians, deliberately out of language order.
    expected = dict(line.split("\t") for line in GOLDEN.read_text().splitlines() if not line.startswith("#"))
    samples = [{"order": order, "wall_ns": {"vela": 2300, "blood": 130000, "rust": 1000000}}
               for order in permutations(LANGS)]
    return {
        "time_utc": "2000-01-01T00:00:00+00:00", "upstream_commit": REVISION, "strict_pass": None,
        "metric": "median of per-process median elapsed ns", "orders_per_row": 6, "samples_per_process": 5,
        "environment": {
            **{name: environment[name] for name in (*LANGS, "clang")},
            "macos": environment["os"].split()[-1], "hardware": environment["cpu"],
            "source_sha256": {"sums.tsv": hashlib.sha256(GOLDEN.read_bytes()).hexdigest()},
        },
        "cases": {name: {"samples": copy.deepcopy(samples), "checksum": value,
                         "median_ns": samples[0]["wall_ns"].copy()} for name, value in expected.items()},
    }


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.native = kernel()
        self.full = fixture(self.native["environment"])

    def test_strict_gap_reasons(self):
        data = {"paired_faster": 21, "paired_slower": 0, "sign_test_p": 0.001,
                "verdict": "win", "vela_time_over_rival": 0.97}
        report = {"cases": {"app": {"vs": {"rust": data}}},
                  "minimum_fraction": 0.03, "per_comparison_alpha": 0.001}
        def summary():
            return explain(report, "app", "rust")
        self.assertEqual(summary(), "-3.00% · 21/21 · win")
        data["sign_test_p"] = 0.002
        with self.assertRaises(ValueError):
            summary()
        data["verdict"] = "inconclusive"
        self.assertTrue(summary().endswith(" · pairs"))
        data["vela_time_over_rival"] = 0.971
        self.assertTrue(summary().endswith("margin + pairs"))
        data["sign_test_p"] = 0.0001
        self.assertTrue(summary().endswith(" · margin"))
        data.update(paired_faster=0, paired_slower=21, verdict="loss", vela_time_over_rival=1.1)
        self.assertEqual(summary(), "+10.00% · 0/21 · margin + pairs")

    def test_four_runs(self):
        runs = [copy.deepcopy(self.full) for _ in range(4)]
        for i, report in enumerate(runs):
            report["time_utc"] = str(i)
            row = list(report["cases"].values())[i]
            row["median_ns"]["blood"] = 2300
            for sample in row["samples"]:
                sample["wall_ns"]["blood"] = 2300
        data = prepare_checks(self.native, *runs)
        self.assertEqual((data["led_checks"], data["led_all"]), ("39", "37"))
        with self.assertRaisesRegex(ValueError, "distinct"):
            prepare_checks(self.native, *runs[:3], runs[1])
        runs[3]["environment"]["assembly_sha256"] = "other build"
        with self.assertRaisesRegex(ValueError, "matching"):
            prepare_checks(self.native, *runs)

    def test_bad_full_inputs(self):
        for key in ("vela", "blood", "rust", "clang", "hardware", "macos"):
            altered = copy.deepcopy(self.full)
            altered["environment"][key] += " changed"
            with self.subTest(key=key), self.assertRaises(ValueError):
                prepare_full(self.native, altered)
        for key, value in (("checksum", "999"), ("samples", []),
                           ("median_ns", {k: 1 for k in LANGS})):
            altered = copy.deepcopy(self.full)
            altered["cases"]["json_parse"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                prepare_full(self.native, altered)
        del self.full["cases"]["diff_10k"]
        with self.assertRaises(ValueError):
            prepare_full(self.native, self.full)

    def test_app_repeat(self):
        for kind in APP_GROUPS:
            first, second = apps(kind), apps(kind, repeat=True)
            check_app_repeat(first, second)
            with self.assertRaises(ValueError):
                check_app_repeat(first, first)
            case = next(iter(second["cases"].values()))
            for field in case.keys() - {"vs", "cpu_ns"}:
                with self.subTest(kind=kind, field=field), self.assertRaises(ValueError):
                    original = case[field]
                    case[field] = "changed"
                    try:
                        check_app_repeat(first, second)
                    finally:
                        case[field] = original

    def test_web_and_kernel_inputs(self):
        def sample(count, name):
            row = {"workers": count, "concurrent_clients": count, "requests_per_batch": 64,
                   "fixture_rows": 1009, "output_bytes": 875, "output_sha256": "body",
                   "database_sha256": "fixture",
                   "cpu_ns": {lang: {"median": 50123} for lang in LANGS},
                   "vs": {lang: {"verdict": "inconclusive"} for lang in LANGS[1:]}}
            return {"environment": self.native["environment"], "rounds": 24, "preflight_cases": 12,
                    "primary_clock": "server process CPU per request", "cases": {name: row}}

        single = sample(1, "web_notes")
        pool = sample(4, "web_notes_4")
        group = web_section(self.native, single, pool)
        self.assertEqual(group["0"]["vela"], "0.050")
        self.assertEqual(group["inconclusive"], "4")
        for key, value in (("workers", 1), ("concurrent_clients", 1), ("database_sha256", "wrong"),
                           ("output_sha256", "wrong"), ("requests_per_batch", 1)):
            changed = copy.deepcopy(pool)
            changed["cases"]["web_notes_4"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                web_section(self.native, single, changed)
        pool.update(time_utc="first run", minimum_fraction=0.03, per_comparison_alpha=0.025)
        pool["cases"]["web_notes_4"].update(warmup_per_client=4, preflight_cases=20)
        again = copy.deepcopy(pool)
        again["time_utc"] = "second run"
        check_web_repeat(pool, again)
        again["cases"]["web_notes_4"]["output_sha256"] = "changed"
        with self.assertRaises(ValueError):
            check_web_repeat(pool, again)
        with self.assertRaises(ValueError):
            check_cpu_repeat(self.native, self.native)
        second = copy.deepcopy(self.native)
        second["time_utc"] = "new run"
        check_cpu_repeat(self.native, second)
        second["environment"]["vela_assembly_sha256"] = "other build"
        with self.assertRaises(ValueError):
            check_cpu_repeat(self.native, second)

    def test_repeated_leads(self):
        second = copy.deepcopy(self.full)
        row = next(iter(second["cases"].values()))["median_ns"]
        row["blood"] = row["vela"]
        self.assertEqual(len(leaders(self.full) & leaders(second)), 40)
        first = [{"cases": {"example": {"vs": {"blood": {"verdict": "win"},
                                                "rust": {"verdict": "inconclusive"}}}}}]
        again = copy.deepcopy(first)
        vs = again[0]["cases"]["example"]["vs"]
        vs["blood"], vs["rust"] = vs["rust"], vs["blood"]
        self.assertEqual(len(wins(first)), 1)
        self.assertFalse(wins(first) & wins(again))

    def test_network_supplements_must_repeat_together(self):
        # Reject the mismatch before opening any report files.
        cmd = [sys.executable, APP / "prepare.py", "kernel.json",
               "--apps", "apps.json", "http.json", "tcp.json",
               "--apps-repeat", "apps2.json", "http2.json"]
        result = subprocess.run(cmd, text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("repeat for every application report", result.stderr)

    def test_render(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            data, output, full = [folder / p for p in ("input.json", "report.html", "full.json")]
            full.write_text(json.dumps(self.full))
            native = folder / "kernels.json"
            native.write_text(json.dumps(self.native))
            command = [sys.executable, APP / "prepare.py", native]
            for repeat in (False, True):
                suffix = "-repeat" if repeat else ""
                command.append("--apps" + suffix)
                for kind in APP_GROUPS:
                    path = folder / f"{kind}{suffix}.json"
                    document = apps(kind, repeat)
                    if repeat and kind == "structured":
                        document["cases"]["http-patch"]["vs"]["rust"]["verdict"] = "inconclusive"
                    path.write_text(json.dumps(document))
                    command.append(path)
            old = json.loads(subprocess.check_output(command))
            repeated = copy.deepcopy(self.full)
            repeated["time_utc"] = "2000-01-01T01:00:00+00:00"
            runner_up = repeated["cases"]["json_parse"]
            runner_up["median_ns"]["rust"] = 2300
            for sample in runner_up["samples"]:
                sample["wall_ns"]["rust"] = 2300
            repeat_path = folder / "full-repeat.json"
            repeat_path.write_text(json.dumps(repeated))
            data.write_bytes(subprocess.check_output([*command, "--full", full, "--full-repeat", repeat_path]))
            report = json.loads(data.read_bytes())
            self.assertEqual(report["full"]["size"], "41")
            self.assertEqual(report.pop("full")["led_twice"], "40")
            self.assertEqual(report.pop("full_repeat")["lowest"], "40")
            self.assertEqual(report, old)
            self.assertEqual(report["apps"]["comparisons"], "20")
            self.assertEqual(report["apps"]["won_twice"], "19")
            subprocess.run([VELA, "run", APP / "main.vel", "--", data, output], check=True)
            html = output.read_text()
            self.assertLess(html.index("Command-line applications"), html.index("Vela kernels"))
            self.assertIn("Vela won 19 of 20 comparisons in both runs", html)
            self.assertIn("lowest median wall time in both runs on 40 of 41", html)
            for title in ("HTTP GET", "Binary TCP", "Four TCP streams", "HTTP PATCH"):
                self.assertEqual(html.count(f">{title}</th>"), 2)
            table = html.split("<details><summary>Blood BVR", 1)[1].split("</details>", 1)[0]
            self.assertEqual(table.count("<progress"), 41 * 3)
            self.assertEqual(table.count("<th scope='row'>"), 41)
            self.assertNotIn("class='badge", table)
            self.assertIn("0.0023", table)
            self.assertIn("lowest median on 41 of 41", table)
            for name in self.full["cases"]:
                self.assertIn(">" + name + "</th>", table)


if __name__ == "__main__":
    unittest.main(verbosity=2)
