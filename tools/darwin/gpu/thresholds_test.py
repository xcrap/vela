#!/usr/bin/env python3
"""Tests of thresholds.py with an invented GPU. They need no device and do not
take the timing lock."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import thresholds
from thresholds import metal


class Turn(contextlib.nullcontext):
    def close(self):
        pass


class Invented:
    """Times of a CPU and a device in nanoseconds, from simple formulas."""

    def __init__(self, cpu, fixed, each, limit=None, group=lambda most: 1):
        self.cpu, self.fixed, self.each, self.group = cpu, fixed, each, group
        self.calls, self.limit, self.known = [], limit, False

    def __call__(self, program, kind, size, steps, reps, rest, **settings):
        if self.limit is not None and len(self.calls) >= self.limit:
            raise KeyboardInterrupt
        self.calls.append((program.name, kind, size, steps, str(settings)))
        work = size * steps * 10
        time = work * self.cpu
        if settings["VELA_GPU"] == "force":
            time = (self.fixed + work * self.each) * self.group(int(settings.get("VELA_GPU_GROUP", 256)))
        ready = 5e6 if self.known else 90e6
        self.known = self.known or settings["VELA_GPU"] == "force"
        return {"setup": time + ready, "samples": [time] * (reps + 1), "result": f"{kind} {size}", "work": work,
                "gpu": [time] * reps, "clock": [{"mhz": 338}] * reps}


class Flow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def results(self, launch, *names):
        said = io.StringIO()
        forget = mock.patch.object(thresholds, "forget_shaders", lambda: setattr(launch, "known", False))
        with forget, contextlib.redirect_stdout(said):
            parts = thresholds.parts(thresholds.Runs(self.folder, launch, Turn()), 12)
            for name in names or parts:
                parts[name]()
        return [line.removeprefix("RESULT ") for line in said.getvalue().splitlines() if line.startswith("RESULT")]

    def test_equal_times_change_nothing(self):
        found = self.results(Invented(0.2, 0, 0.2), "single", "base", "step", "idle", "groups")
        self.assertEqual(len(found), len(thresholds.LADDERS) - 1)
        self.assertTrue(all(line.endswith("stays") for line in found), found)

    def test_thresholds_follow_the_times(self):
        # Level at 1, at 14 and at 100 million operations.
        for fixed, base, single in ((2e5, "2,000,000", "1,000,000"), (2.8e6, "16,000,000", "16,000,000"),
                                    (2e7, "32,000,000", "16,000,000")):
            with self.subTest(fixed):
                self.setUp()
                found = self.results(Invented(0.2, fixed, 0.0001), "single", "base")
                self.assertEqual(found[:2], [f"single: 4,000,000 becomes {single}", f"batch base: 8,000,000 becomes {base}"])

    def test_a_gain_below_the_limit_changes_nothing(self):
        # Level at 12 million, so the CPU gains 6% in the middle of 8 to 16.
        self.assertEqual(self.results(Invented(0.2, 2.4e6, 0.0001), "single"), ["single: 4,000,000 becomes 8,000,000"])

    def test_waiting(self):
        # It costs the most where the CPU is fast and the device no faster. If
        # the CPU is very slow, it always pays.
        for cpu, device, wanted in ((0.02, 0.02, "becomes 0.0625 from 20 ms"), (0.25, 0.1, "stays"), (10, 0, "becomes 1 from 20 ms")):
            with self.subTest(wanted):
                self.setUp()
                self.assertEqual(self.results(Invented(cpu, 0, device), "wait"), [f"wait: 0.25 from 20 ms {wanted}"])

    def test_groups(self):
        better = Invented(1, 0, 1, group=lambda most: {128: 0.8, 64: 0.79}.get(most, 1))
        self.assertEqual(self.results(better, "groups"), ["groups: 256 becomes 128"])

    def test_the_clock_does_not_decide_about_groups(self):
        slow = {"gpu": [9, 340, 340, 340], "clock": [{"mhz": 338}] * 4}
        fast = {"gpu": [9, 170, 170, 170], "clock": [{"mhz": 338}, {}, {"mhz": 676}, {"mhz": 676}]}
        self.assertEqual(thresholds.against(fast, slow), 1)
        self.assertEqual(thresholds.against(fast | {"gpu": [9, 85, 85, 85]}, slow), 0.5)
        self.assertEqual(thresholds.against(fast | {"clock": []}, slow), 1)

    def test_an_interrupted_run_goes_on(self):
        whole = Invented(0.2, 2e5, 0.0001)
        expected = self.results(whole)
        self.setUp()
        first = Invented(0.2, 2e5, 0.0001, limit=700)
        with self.assertRaises(KeyboardInterrupt):
            self.results(first)
        with (self.folder / "runs.jsonl").open("a") as file:
            file.write('{"key": ["single')
        second = Invented(0.2, 2e5, 0.0001)
        self.assertEqual(self.results(second), expected)
        # A pair of setups starts again from its beginning, nothing else does.
        self.assertLessEqual(len(first.calls) + len(second.calls), len(whole.calls) + 2)
        self.assertEqual(self.results(Invented(0, 0, 0, limit=0)), expected)


class Shaders(unittest.TestCase):
    def test_only_the_shaders_of_this_process_are_forgotten(self):
        with tempfile.TemporaryDirectory() as name:
            every = Path(name)
            mine, other = f"{os.environ[metal.CACHE]}/com.apple.metal/1/a.data", "com.apple.metal/1/a.data"
            library = f"{os.environ[metal.CACHE]}/com.apple.metalfe/1/a.data"
            with mock.patch.object(metal, "caches", lambda: every):
                thresholds.forget_shaders()  # nothing to forget
                for file in (mine, other, library):
                    (every / file).parent.mkdir(parents=True)
                    (every / file).touch()
                thresholds.forget_shaders()
            self.assertEqual([(every / file).exists() for file in (mine, other, library)], [False, True, True])

    def test_the_folder_belongs_to_this_process(self):
        self.assertEqual(thresholds.shaders().parent.name, f"local.vela.tests.{os.getpid()}")

    def test_the_cache_of_other_programs_is_never_emptied(self):
        for name in ("", ".", "com.example.other"):
            with mock.patch.dict(os.environ, {thresholds.metal.CACHE: name}), mock.patch.object(thresholds.shutil, "rmtree") as remove:
                with self.assertRaises(RuntimeError):
                    thresholds.forget_shaders()
                remove.assert_not_called()


class Launch(unittest.TestCase):
    """The output of a program, here written by a shell script."""

    def launch(self, script, kind="one", mode="force"):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        program = Path(folder.name) / "program"
        program.write_text("#!/bin/sh\n" + script)
        program.chmod(0o755)
        blind = mock.Mock(reader=None, between=lambda marks: [])
        with mock.patch.object(thresholds.measure.clock, "shared", lambda: blind):
            return thresholds.launch(program, kind, 64, 1, 2, 0, VELA_GPU=mode)

    OFFER = "echo 'vela-gpu: offer place=count work=640' >&2\n"
    TIMES = "echo setup 900; echo sample 50; echo sample 40; echo 77\n"

    def test_reads_times_and_trace(self):
        line = "echo 'vela-gpu: dispatch kernel=vela_k1 place={} n=64 gpu_ns={} wall_ns=9 zero_copy=1 copied_bytes=0' >&2\n"
        script = line.format("main", 5) + "".join(self.OFFER + line.format("count", t) for t in (30, 20, 10)) + self.TIMES
        run = self.launch(script)
        self.assertEqual((run["setup"], run["samples"], run["result"], run["work"], run["gpu"]), (900, [50, 40], "77", 640, [20, 10]))
        self.assertIsNone(self.launch(self.TIMES, mode="off")["work"])

    def test_a_run_on_the_cpu_prints_nothing_for_an_offer(self):
        script = self.TIMES + "echo ${VELA_GPU_TRACE-quiet} ${VELA_GPU_WORK-quiet}\n"
        self.assertEqual(self.launch(script, mode="off")["result"], "quiet quiet")
        device = "echo 'vela-gpu: dispatch kernel=vela_k1 place=count gpu_ns=7' >&2\n" * 3
        self.assertEqual(self.launch(self.OFFER + device + script)["result"], "1 1")

    def test_useless_runs_stop_the_measurement(self):
        fallback = "echo 'vela-gpu: fallback kernel=vela_k1 place=count reason=command code=2' >&2\n"
        for script, reason in ((self.OFFER + fallback + self.TIMES, "stay on the device"), (self.TIMES, "did not offer"),
                               (self.OFFER + self.TIMES, "3 times, but 0 times on the device"),
                               ("exit 70", "ended with 70"), ("exec sleep 5", "took longer")):
            with self.subTest(reason), mock.patch.object(thresholds, "LONGEST", 1), \
                    self.assertRaisesRegex(thresholds.Stopped, reason):
                self.launch(script)

    def test_a_batch_that_never_opened(self):
        offer = "echo 'vela-gpu: offer place=walk work=640' >&2\n"
        for what, accepted in (("batch place=walk steps=10 dispatches=20 gpu_ns=7", True),
                               ("dispatch kernel=vela_k1 place=walk n=64 gpu_ns=7", False)):
            script = offer + f"echo 'vela-gpu: {what} wall_ns=9' >&2\n" * 3 + self.TIMES
            with self.subTest(what):
                if accepted:
                    self.assertEqual(self.launch(script, "walk")["gpu"], [7, 7])
                else:
                    self.assertRaises(thresholds.Stopped, self.launch, script, "walk")


if __name__ == "__main__":
    unittest.main()
