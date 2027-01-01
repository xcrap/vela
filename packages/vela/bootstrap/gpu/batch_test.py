"""Loops over time steps must behave like the ordinary program, however their
dispatches are grouped.

batch_program.vel holds the scenarios. Each one runs in an ordinary build and in
one made with --with-gpu, with the device forced and turned off. Output,
messages and exit status must be equal. The expected way out of every scenario
is listed here too, so a scenario that stops doing what its name says fails
instead of passing quietly.

When the bridge can keep several dispatches in flight, a scenario also has to
show whether it used that, as listed under BATCHED and WAITING.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = HERE / "batch_program.vel"
RUNTIME = re.compile(r"^vela-gpu: .*\n?", re.M)
COPIED, SHARED, LARGE = 1000, 300007, 2500001
COUNTS = (0, 1, 2, 3, 100)          # steps
PLACES = (0, 3, 7)                  # the step that goes wrong
WRONG_STEPS = 9                     # leaves room for a check one step later

# Every step loop that fulfils the conditions in the design of batches.
BATCHED = ("inline", "call", "alternate", "thereAndBack", "grow", "phases", "nested", "groups",
           "sameTwice", "mixed", "twice", "fromView")
# The CPU reads, prints, allocates or carries a value from one step to the next.
WAITING = ("readBetween", "stopEarly", "printBetween", "border", "clock", "fresh", "prefix")

# What the ordinary program does when step AT goes wrong.
TRAP, FAIL = 70, 1
WRONG = {
    "fadeInline": (0, ""), "fadeCall": (0, ""),
    # The subnormal number comes first, but it is no error. The check is.
    "fadeStopInline": (FAIL, "stopped"), "fadeStopCall": (FAIL, "stopped in call"),
    "trapInline": (TRAP, ""), "trapCall": (TRAP, ""),
    # The division by zero comes one step before the check would fail.
    "trapStopInline": (TRAP, ""), "trapStopCall": (TRAP, ""),
    # No device fault at all. A second run of finished steps would trap.
    "stopInline": (FAIL, "stopped"), "stopCall": (FAIL, "stopped in call"),
    "splitCheck": (FAIL, "stopped between loops"),
    "reach": (TRAP, "index {last}, length {last}"), "twoTraps": (TRAP, "index {last}, length {last}"),
    "outgrow": (TRAP, "u32 out of range"),
}
# Repeating the finished steps would end these with a trap instead.
SEPARATING = ("stopInline", "stopCall", "splitCheck")


def clean():
    return {k: v for k, v in os.environ.items() if not k.startswith("VELA_GPU")}


class Batches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.cpu, cls.gpu = (Path(directory.name) / name for name in ("cpu", "gpu"))
        for output, options in ((cls.cpu, ()), (cls.gpu, ("--with-gpu",))):
            made = subprocess.run([ROOT / "vela", "build", SOURCE, *options, "-o", output], cwd=ROOT, env=clean(),
                                  capture_output=True, text=True, timeout=240)
            if made.returncode:
                raise AssertionError(made.stdout + made.stderr)
        cls.expected = {}
        probe = cls.start(cls.gpu, "inline", COPIED, 1, 0, VELA_GPU="force", VELA_GPU_TRACE="1")
        if "reason=device" in probe.stderr:
            raise unittest.SkipTest("no Metal device")

    @staticmethod
    def start(program, scenario, n, steps, at, **variables):
        return subprocess.run([program, scenario, str(n), str(steps), str(at)], capture_output=True, text=True,
                              timeout=180, env=dict(clean(), **variables))

    def compare(self, case, modes=("force",)):
        """Run one case in every build. Return its end, the problems and the last trace."""
        want = self.start(self.cpu, *case)
        end = want.returncode, want.stdout, want.stderr
        problems = []
        for mode in modes:
            got = self.start(self.gpu, *case, VELA_GPU=mode, VELA_GPU_TRACE="1")
            if (got.returncode, got.stdout, RUNTIME.sub("", got.stderr)) != end:
                problems.append(f"{mode}: expected {end}, got {got.returncode, got.stdout} {got.stderr[-1500:]}")
        return end, problems, got.stderr

    def run_all(self, cases, check=lambda case, end, trace: None):
        with ThreadPoolExecutor(3) as pool:
            for case, (end, problems, trace) in zip(cases, pool.map(self.compare, cases)):
                with self.subTest(scenario=case[0], n=case[1], steps=case[2], at=case[3]):
                    self.assertEqual(problems, [])
                    check(case, end, trace)

    def test_device_turned_off(self):
        for case in [(name, COPIED, 3, 0) for name in (*BATCHED, *WAITING)] + [(name, COPIED, WRONG_STEPS, 3) for name in WRONG]:
            with self.subTest(scenario=case[0]):
                _, problems, trace = self.compare(case, ("off",))
                self.assertEqual(problems, [])
                self.assertNotRegex(trace, r"(?m)^vela-gpu: (dispatch|batch) ")

    def survived(self, case, end, trace):
        self.assertEqual((end[0], end[2]), (0, ""))
        if case[2] and not case[0] == "prefix":
            self.assertRegex(trace, r"(?m)^vela-gpu: (dispatch|batch) ", "nothing ran on the device")

    def test_every_number_of_steps(self):
        self.run_all([(name, COPIED, steps, 0) for name in (*BATCHED, *WAITING) for steps in COUNTS], self.survived)

    def test_arrays_in_shared_pages(self):
        cases = [(name, SHARED, 3, 0) for name in (*BATCHED, *WAITING)]
        cases += [(name, LARGE, 2, 0) for name in ("inline", "call", "alternate", "readBetween")]
        self.run_all(cases, self.survived)

    def test_more_steps_than_elements(self):
        # Shrinking ranges wrap below zero once the step passes the length.
        self.run_all([("shrink", 5, 5, 0), ("inline", 1, 40, 0), ("call", 3, 1000, 0), ("alternate", 3, 65, 0)], self.survived)
        self.run_all([("shrink", 5, 8, 0)], lambda case, end, trace: self.assertEqual(end[0], TRAP, end))
        self.run_all([("grow", 5, 8, 0)], lambda case, end, trace: self.assertEqual(end[0], TRAP, end))

    def test_empty_arrays(self):
        self.run_all([(name, 0, 3, 0) for name in ("inline", "call", "phases", "mixed")],
                     lambda case, end, trace: self.assertEqual((end[0], end[2]), (0, "")))
        # These two index an empty array, which has to stop them.
        self.run_all([(name, 0, 3, 0) for name in ("grow", "thereAndBack")],
                     lambda case, end, trace: self.assertEqual(end[0], TRAP, end))

    def went_wrong(self, case, end, trace):
        scenario, n, _, at = case
        status, message = WRONG[scenario]
        self.assertEqual(end[0], status, end)
        self.assertEqual(end[2].strip(), message.format(last=n + at - 1))
        self.assertTrue(end[1].startswith("ready\n"))

    def test_first_middle_and_last_step_goes_wrong(self):
        self.run_all([(name, COPIED, WRONG_STEPS, at) for name in WRONG for at in PLACES], self.went_wrong)

    def test_wrong_steps_in_shared_pages(self):
        self.run_all([(name, SHARED, WRONG_STEPS, 3) for name in WRONG], self.went_wrong)

    def test_finished_steps_are_not_applied_twice(self):
        # Without these ends, the scenarios could not tell the two cases apart.
        # The divisor is 2 after the finished steps, so two more steps trap.
        for name in SEPARATING:
            at = 3
            with self.subTest(scenario=name):
                self.assertEqual(self.start(self.cpu, name, COPIED, 8, at).returncode, FAIL)
        twice = self.start(self.cpu, "trapInline", COPIED, 8, 1)
        self.assertEqual(twice.returncode, TRAP, "a divisor of 2 must survive one step only")

    def test_batches_are_used_where_allowed(self):
        steps = 20
        traces = {name: self.start(self.gpu, name, SHARED, steps, 0, VELA_GPU="require", VELA_GPU_TRACE="1").stderr
                  for name in BATCHED}
        if not any("vela-gpu: batch " in trace for trace in traces.values()):
            self.skipTest("no step loop runs as a batch yet")
        for name, trace in traces.items():
            with self.subTest(scenario=name):
                self.assertRegex(trace, rf"(?m)^vela-gpu: batch .*\bsteps={steps}\b.*\bgpu_ns=[1-9]")
        for name in WAITING:
            with self.subTest(scenario=name):
                trace = self.start(self.gpu, name, SHARED, steps, 0, VELA_GPU="force", VELA_GPU_TRACE="1").stderr
                self.assertNotRegex(trace, r"(?m)^vela-gpu: batch ")


if __name__ == "__main__":
    unittest.main()
