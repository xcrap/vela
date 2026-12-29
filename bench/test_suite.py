"""Check orchestration without building workers or taking timings."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import suite


class Suite(unittest.TestCase):
    def test_display_network_and_three_way_reports(self):
        with patch.object(sys, "path", sys.path.copy()):
            apps = runpy.run_path(str(suite.ROOT / "apps/bench.py"))
        for name in ("http", "http-patch", "tcp", "fanout", "ledger"):
            with self.subTest(name=name):
                langs = apps["THREE_WAY"] if name == "ledger" else apps["LANGS"]
                case = {"builds": {lang: {"build_wall_ns": 10, "executable_bytes": 100}
                                   for lang in langs}, "vs": {"blood": {"verdict": "loss"}}}
                for metric in ("cpu_ns", "wall_ns", "peak_rss_bytes"):
                    case[metric] = {lang: {"median": 1000} for lang in langs}
                report = {"cases": {name: case}, "strict_pass": False}
                if name == "ledger":
                    report["languages"] = langs
                with redirect_stdout(io.StringIO()) as output:
                    apps["display"](report)
                lines = output.getvalue().splitlines()
                self.assertEqual([line.split()[1] for line in lines if line.startswith(name)], list(langs))
                self.assertTrue(lines[-1].endswith("FAIL"))

    def test_repeats_keep_worker_counts_and_report_a_miss(self):
        names = []

        def run(command, cwd, **options):
            path = Path(command[command.index("--json") + 1])
            self.assertEqual(cwd, suite.ROOT)
            self.assertFalse(path.exists())
            names.append(path.stem)
            if "bench/upstream/full/run.py" in command:
                self.assertTrue(options["check"])
                path.write_text(json.dumps({"cases": list(range(41))}))
                return subprocess.CompletedProcess(command, 0)
            if "packages/vela-web/bench/run.py" in command:
                workers = {"web": "1", "pool": "4"}[path.stem.split("-")[0]]
                self.assertEqual(command[command.index("--workers") + 1], workers)
                self.assertIn("--strict", command)
            # A miss in the second server run must affect the overall verdict,
            # while allowing the remaining independent comparisons to finish.
            passed = path.stem != "web-repeat"
            path.write_text(json.dumps({"strict_pass": passed}))
            return subprocess.CompletedProcess(command, 0 if passed else 2)

        with tempfile.TemporaryDirectory() as work:
            args = ["suite", str(Path(work) / "results"), "--repeat-apps", "--repeat-full", "--repeat-web"]
            with patch.object(sys, "argv", args), patch.object(subprocess, "run", run), redirect_stdout(io.StringIO()):
                self.assertEqual(suite.main(), 2)
        self.assertEqual(names, ["kernels", "apps", "http", "structured", "tcp", "fanout", "upstream", "extra", "web", "pool",
                                 "repeat", "upstream-repeat", "apps-repeat", "http-repeat", "structured-repeat", "tcp-repeat", "fanout-repeat",
                                 "web-repeat", "pool-repeat", "full", "full-repeat"])

    def test_invalid_exit_cannot_count_as_a_performance_miss(self):
        with tempfile.TemporaryDirectory() as work, redirect_stdout(io.StringIO()):
            folder = Path(work)
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 2)):
                with self.assertRaisesRegex(ValueError, "failed"):
                    suite.measure(folder, "missing", "tool")
                (folder / "bad.json").write_text('{"strict_pass": true}')
                with self.assertRaisesRegex(ValueError, "disagree"):
                    suite.measure(folder, "bad", "tool")


if __name__ == "__main__":
    unittest.main()
