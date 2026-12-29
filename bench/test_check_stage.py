"""Mutation checks for the recorded compiler and notebook comparisons."""
import json
from pathlib import Path
import unittest

from audit import replay_web_versions
from check_stage import paired, replay_compiler, replay_compiler_runs

SNAPSHOT = Path(__file__).parent / "results/v0.6-compiler"


def load(name, folder=SNAPSHOT, stage="stage1"):
    # Relabel only the driver keys and order entries in memory. All historical
    # inputs, outputs and measurements stay unchanged.
    text = (folder / (name + ".json")).read_text()
    return json.loads(text.replace('"stage1"', f'"{stage}"'))


class Stage(unittest.TestCase):
    def test_stage2_and_invalid_drivers(self):
        programs = load("programs")
        data = load("compiler", stage="stage2")
        replay_compiler(data, programs)
        for stage in ("stage3", "current"):
            with self.subTest(stage=stage), self.assertRaises(ValueError):
                replay_compiler(load("compiler", stage=stage), programs)
        data["driver_sha256"]["stage1"] = "0" * 64
        with self.assertRaises(ValueError):
            replay_compiler(data, programs)

    def test_stage2_sample_identity(self):
        data = load("compiler", stage="stage2")
        sample = data["cases"][0]["samples"][0]
        sample["results"]["stage1"] = sample["results"].pop("stage2")
        with self.assertRaisesRegex(ValueError, "compiler sample"):
            replay_compiler(data, load("programs"))

    def test_stage2_rebuilds(self):
        folder = SNAPSHOT.with_name("v0.6-native")
        reports = {key: load(key, folder, "stage2")
                   for key in ("compiler", "previous", "previous-repeat", "programs")}

        replay_compiler_runs(reports.__getitem__)
        for key in ("previous", "previous-repeat"):
            reports[key] = load(key, folder)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "compiler stage"):
                replay_compiler_runs(reports.__getitem__)
            reports[key] = load(key, folder, "stage2")
        reports["previous-repeat"]["driver_sha256"]["stage2"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "same rebuilt"):
            replay_compiler_runs(reports.__getitem__)

    def test_build_identity(self):
        data = load("compiler")
        programs = load("programs")
        replay_compiler(data, programs)
        data["driver_sha256"]["stage1"] = data["driver_sha256"]["seed"]
        with self.assertRaisesRegex(ValueError, "distinct compiler builds"):
            replay_compiler(data, programs)

    def test_assembly(self):
        data = load("compiler")
        case = next(c for c in data["cases"] if c["mode"] == "asm")
        case["output_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "compiled output"):
            replay_compiler(data, load("programs"))

    def test_order_and_timing(self):
        data = load("compiler")
        first = data["cases"][0]["samples"][0]
        first["order"].reverse()
        with self.assertRaisesRegex(ValueError, "compiler order"):
            replay_compiler(data, load("programs"))
        first["order"].reverse()
        first["results"]["stage1"]["wall_ns"] = 0
        with self.assertRaisesRegex(ValueError, "compiler times"):
            replay_compiler(data, load("programs"))

    def test_worker_count_and_binary(self):
        initial, repeat = load("web-last"), load("web-last-recheck")
        servers = [load("web-repeat"), load("pool-repeat")]
        replay_web_versions(repeat, servers, initial)
        repeat["cases"]["4"]["samples"][0]["results"]["current"]["worker_cpu_ns"].pop()
        with self.assertRaisesRegex(ValueError, "web version CPU"):
            replay_web_versions(repeat, servers, initial)
        repeat = load("web-last-recheck")
        repeat["binary_sha256"]["current"] = initial["binary_sha256"]["previous"]
        with self.assertRaisesRegex(ValueError, "web recheck binaries"):
            replay_web_versions(repeat, servers, initial)

    def test_near_tie_remains_inconclusive(self):
        case = load("web-last")["cases"]["4"]
        for s in case["samples"]:
            s["results"]["current"]["cpu_ns"] = 0.99 * s["results"]["previous"]["cpu_ns"]
        self.assertEqual(paired(case)["verdict"], "inconclusive")


if __name__ == "__main__":
    unittest.main()
