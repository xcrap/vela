"""Loops over time steps must behave like the ordinary program, however their
dispatches are grouped.

batch_program.vel holds the scenarios. Each one runs in an ordinary build and in
one made with --with-gpu in every mode. Output, messages and exit status must be
equal. Only VELA_GPU=require may end differently, and then the trace has to name
a fallback. The expected way out of every scenario is listed here too, so a
scenario that stops doing what its name says fails instead of passing quietly.

Equal output says nothing about batches, because a program that stays on the CPU
has it too. The trace therefore has to show each batch with the expected number
of steps and dispatches, or the reason why an open batch was given up.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from metal import needs_device

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = HERE / "batch_program.vel"
RUNTIME = re.compile(r"^(vela-gpu: |VELA_GPU=require).*\n?", re.M)
BATCH = re.compile(r"^vela-gpu: batch .*\bsteps=(\d+) dispatches=(\d+) gpu_ns=(\d+)", re.M)
GIVEN_UP = re.compile(r"^vela-gpu: fallback kernel=batch .*\breason=(\S+ code=\d+)", re.M)
COPIED, SHARED, LARGE = 1000, 300007, 2500001
COUNTS = (0, 1, 2, 3, 100)          # steps
WRONG_STEPS = 9


def each(loops, runs=1):
    """RUNS batches with LOOPS dispatches in every step."""
    return lambda steps, at: [(steps, loops * steps)] * runs


# The batches of every step loop that fulfils the conditions, as pairs of steps
# and dispatches. The steps are those offered, even if the loop ends earlier.
BATCHED = {
    "inline": each(2), "call": each(2), "alternate": each(1), "thereAndBack": each(2), "phases": each(2),
    "nested": each(2, 3), "groups": each(2, 3), "sameTwice": each(3), "mixed": each(2), "twice": each(2, 2),
    "fromView": each(1), "sameSource": each(2), "overlap": each(2),
    "grow": lambda steps, at: [(steps, 2 * steps - 1)],
    "deepCall": lambda steps, at: [(steps - 3, 2 * (steps - 3))] if steps > 3 else [],
    "breakAt": lambda steps, at: [(steps, min(2 * steps, 2 * at + 1))],
    "skipAt": lambda steps, at: [(steps, sum(1 if k == at or k % 3 == 1 else 2 for k in range(steps)))],
    "leaveCall": lambda steps, at: [(steps, sum(0 if k % 4 == 3 else 1 if k == at else 2 for k in range(steps)))],
}
# In READING, an element used by the CPU is the only reason to wait. In the
# others the CPU also prints, allocates or carries a value from one step to the
# next, or the program leaves the function in the middle of the step loop.
READING = ("readGain", "readBreak", "readFail", "readArgument", "readBound", "readInCall", "writeBetween")
WAITING = (*READING, "readBetween", "stopEarly", "printBetween", "border", "clock", "fresh", "prefix", "returnAt")

# What the ordinary program does when step AT goes wrong, and why the batch ends.
TRAP, FAIL = 70, 1
BOUNDS, DIVIDE, RANGE, FLOAT, GUARD = "fault code=1", "fault code=2", "fault code=3", "fault code=4", "abandoned code=0"
WRONG = {
    "fadeInline": (0, "", {FLOAT}), "fadeCall": (0, "", {FLOAT}),
    # The subnormal number comes first, but it is no error. The check is.
    "fadeStopInline": (FAIL, "stopped", {FLOAT, GUARD}), "fadeStopCall": (FAIL, "stopped in call", {FLOAT, GUARD}),
    "trapInline": (TRAP, "", {DIVIDE}), "trapCall": (TRAP, "", {DIVIDE}),
    # The division by zero comes one step before the check would fail.
    "trapStopInline": (TRAP, "", {DIVIDE, GUARD}), "trapStopCall": (TRAP, "", {DIVIDE, GUARD}),
    # No device fault at all. A second run of finished steps would trap.
    "stopInline": (FAIL, "stopped", {GUARD}), "stopCall": (FAIL, "stopped in call", {GUARD}),
    "splitCheck": (FAIL, "stopped between loops", {GUARD}),
    "unequal": (FAIL, "glide lengths differ", {GUARD}),
    "reach": (TRAP, "index {last}, length {last}", {BOUNDS}),
    "storePast": (TRAP, "index {last}, length {last}", {BOUNDS}),
    "twoTraps": (TRAP, "index {last}, length {last}", {BOUNDS, DIVIDE}),
    "outgrow": (TRAP, "u32 out of range", {RANGE}),
    # BOUNDS or DIVIDE here means that a loop ran up to a limit left behind by a fault.
    "leftLimit": (0, "", {FLOAT}),
    "leftBreak": (0, "", {FLOAT}),
    "leftBranch": (0, "", {FLOAT}),
    "leftSkip": (0, "", {FLOAT}),
    "leftReturn": (0, "", {FLOAT}),
}
LEFT = ("leftLimit", "leftBreak", "leftBranch", "leftSkip", "leftReturn")
# These have a check in the step after AT, which also has to exist.
CHECKED_LATER = ("fadeStopInline", "fadeStopCall", "trapStopInline", "trapStopCall")
# Repeating the finished steps would end these with a trap instead.
SEPARATING = ("stopInline", "stopCall", "splitCheck")


def clean():
    return {k: v for k, v in os.environ.items() if not k.startswith("VELA_GPU")}


@needs_device(but=("test_an_element_is_reason_enough_to_wait", "test_device_turned_off",
                   "test_finished_steps_are_not_applied_twice"))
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

    @staticmethod
    def start(program, case, mode="", warm=0):
        name, n, steps, at = case
        variables = {"VELA_GPU_TRACE": "1", "VELA_GPU": mode} if mode else {"VELA_GPU_TRACE": "1"}
        return subprocess.run([program, name, str(n), str(steps), str(at), str(warm)], capture_output=True, text=True,
                              timeout=300, env=dict(clean(), **variables))

    def compare(self, case, modes, warm=0):
        """Run one case in every build. Return its end, the problems and the trace of each mode."""
        want = self.start(self.cpu, case, warm=warm)
        end = want.returncode, want.stdout, want.stderr
        problems, traces = [], {}
        for mode in modes:
            got = self.start(self.gpu, case, mode, warm)
            traces[mode] = got.stderr
            if (got.returncode, got.stdout, RUNTIME.sub("", got.stderr)) == end:
                continue
            if mode == "require" and got.returncode == TRAP and end[1].startswith(got.stdout) \
                    and "VELA_GPU=require" in got.stderr and "vela-gpu: fallback " in got.stderr:
                continue
            problems.append(f"{mode or 'default'}: expected {end}, got {got.returncode, got.stdout} {got.stderr[-1500:]}")
        return end, problems, traces

    def run_all(self, cases, check, modes=("force",)):
        with ThreadPoolExecutor(3) as pool:
            for case, (end, problems, traces) in zip(cases, pool.map(lambda case: self.compare(case, modes), cases)):
                with self.subTest(scenario=case[0], n=case[1], steps=case[2], at=case[3]):
                    self.assertEqual(problems, [])
                    check(case, end, traces)

    def survived(self, case, end, traces):
        """The program ends well, and the trace shows the batches it should have."""
        name, n, steps, at = case
        self.assertEqual((end[0], end[2]), (0, ""))
        for mode, trace in traces.items():
            self.assertNotRegex(trace, GIVEN_UP)
            batches = [(int(a), int(b)) for a, b, _ in BATCH.findall(trace)]
            if name in WAITING:
                self.assertEqual(batches, [])
                if steps and name != "prefix":
                    self.assertRegex(trace, r"(?m)^vela-gpu: dispatch ", "nothing ran on the device")
            else:
                self.assertEqual(batches, BATCHED[name](steps, at) if steps else [], trace[-1500:])
                self.assertTrue(all(int(ns) for _, loops, ns in BATCH.findall(trace) if int(loops)),
                                "a completed command buffer has a duration")

    def went_wrong(self, case, end, traces):
        """The program ends as it should, after the trace has shown why a batch was given up."""
        name, n, _, at = case
        status, message, reasons = WRONG[name]
        self.assertEqual(end[0], status, end)
        self.assertEqual(end[2].strip(), message.format(last=n + at - 1))
        self.assertTrue(end[1].startswith("start\nready\n"))
        for mode, trace in traces.items():
            given_up = GIVEN_UP.findall(trace)
            self.assertEqual(len(given_up), 1, trace[-1500:])
            self.assertIn(given_up[0], reasons)
            self.assertEqual(BATCH.findall(trace), [])

    def test_an_element_is_reason_enough_to_wait(self):
        said = subprocess.run([ROOT / "vela", "explain", SOURCE, "--with-gpu"], cwd=ROOT, env=clean(),
                              capture_output=True, text=True, timeout=240).stdout
        for name in READING:
            with self.subTest(scenario=name):
                self.assertRegex(said, rf"{name}: waits for the device in every step, because it .*(reads|stores) an element of")

    def test_device_turned_off(self):
        def check(case, end, traces):
            self.assertNotRegex(traces["off"], r"(?m)^vela-gpu: (dispatch|batch) ")

        # Nothing here needs a GPU, so a Mac without one still compares every
        # scenario with the ordinary build.
        names = (*BATCHED, *WAITING)
        cases = [(name, COPIED, steps, 1) for name in names for steps in COUNTS]
        cases += [(name, n, 3, 0) for name in names for n in (0, 1, SHARED)]
        cases += [(name, COPIED, WRONG_STEPS, at) for name in WRONG for at in (0, 4, WRONG_STEPS - 1)]
        cases += [("phases", 3, 1000, 0), ("breakAt", 2, 700, 444), ("shrink", 5, 8, 0), ("grow", 5, 8, 0)]
        self.run_all(cases, check, ("off",))

    def test_every_number_of_steps(self):
        self.run_all([(name, COPIED, steps, 1) for name in (*BATCHED, *WAITING) for steps in COUNTS], self.survived,
                     ("force", "require"))

    def test_arrays_in_shared_pages(self):
        cases = [(name, SHARED, 3, 1) for name in (*BATCHED, *WAITING)]
        cases += [(name, LARGE, 2, 0) for name in ("inline", "call", "alternate", "readBetween")]
        self.run_all(cases, self.survived)

    def test_more_steps_than_elements(self):
        self.run_all([("inline", 1, 40, 0), ("phases", 3, 1000, 0), ("alternate", 3, 65, 0), ("breakAt", 2, 700, 444)],
                     self.survived, ("force", "require"))

        # Shrinking ranges wrap below zero once the step passes the length.
        def check(status):
            return lambda case, end, traces: self.assertEqual(end[0], status, end)

        self.run_all([("shrink", 5, 5, 0)], check(0))
        self.run_all([("shrink", 5, 8, 0), ("grow", 5, 8, 0)], check(TRAP))

    def test_no_elements(self):
        def check(case, end, traces):
            self.assertEqual((end[0], end[2]), (0, ""))
            for trace in traces.values():
                self.assertTrue(all(loops == "0" for _, loops, _ in BATCH.findall(trace)))

        modes = ("", "force", "require")
        self.run_all([(name, 0, steps, 1) for name in ("inline", "call", "phases", "mixed", "sameTwice", "sameSource",
                                                      "breakAt", "skipAt", "leaveCall", "deepCall", "nested")
                      for steps in (0, 1, 9)], check, modes)
        # These index an empty array, which has to stop them.
        self.run_all([(name, 0, 3, 0) for name in ("grow", "thereAndBack", "alternate")],
                     lambda case, end, traces: self.assertEqual(end[0], TRAP, end), modes)

    def test_first_middle_and_last_step_goes_wrong(self):
        cases = [(name, COPIED, WRONG_STEPS, at) for name in WRONG
                 for at in (0, 4, WRONG_STEPS - (2 if name in CHECKED_LATER else 1))]
        cases += [(name, COPIED, 1, 0) for name in WRONG if name not in CHECKED_LATER]
        self.run_all(cases, self.went_wrong, ("force", "require"))

    def test_wrong_steps_in_shared_pages(self):
        self.run_all([(name, SHARED, WRONG_STEPS, 3) for name in WRONG], self.went_wrong)

    def test_wrong_step_after_many(self):
        # Several command buffers are finished or under way by then.
        self.run_all([(name, COPIED, 300, 250) for name in WRONG if name != "outgrow"], self.went_wrong)
        self.run_all([(name, COPIED, 1000, 999) for name in ("trapCall", "stopCall", "splitCheck", "reach", "storePast")],
                     self.went_wrong)

    def test_a_fault_ends_with_its_batch(self):
        # One loop of each program looks for an earlier fault when it starts. After
        # the batch it runs alone. If the word were still set, it would return
        # at once, and every loop would quietly fall back to the CPU.
        def check(case, end, traces):
            self.went_wrong(case, end, traces)
            trace = traces["force"]
            alone = re.findall(r"(?m)^vela-gpu: (dispatch|fallback) kernel=\S+ place=left\w+\b.*?(reason=.*)?$",
                               trace[GIVEN_UP.search(trace).end():])
            self.assertEqual(alone.count(("dispatch", "")), 3 * case[2] - 1, trace[-1500:])
            # The subnormal number is still there and ends one loop again.
            self.assertEqual([reason for kind, reason in alone if kind == "fallback"], [f"reason={FLOAT}"])

        self.run_all([(name, n, 9, at) for name in LEFT for n in (COPIED, SHARED) for at in (0, 4, 8)], check)

    def test_batches_after_a_failed_one(self):
        def check(case, end, traces):
            self.assertEqual((end[0], end[2]), (0, ""))
            self.assertEqual(GIVEN_UP.findall(traces["force"]), [FLOAT])
            self.assertEqual([(int(a), int(b)) for a, b, _ in BATCH.findall(traces["force"])], [(3, 6), (9, 18)])

        self.run_all([("recover", COPIED, 9, 3), ("recover", SHARED, 9, 8)], check)

    def test_default_mode(self):
        # The default does not wait for shaders, so harmless runs come first.
        # More of them follow if the compiler of the system is slow today.
        def late(trace, case):
            tail = trace[trace.rfind("reason=compiling"):]
            return "reason=compiling" in trace and not (BATCH.search(tail) or GIVEN_UP.search(tail))

        cases = [(name, SHARED, 20, at) for names, at in ((BATCHED, 7), (WRONG, 10)) for name in names]
        for case in cases:
            with self.subTest(scenario=case[0]):
                for warm in (2, 8, 30):
                    end, problems, traces = self.compare(case, ("",), warm)
                    self.assertEqual(problems, [])
                    if not late(traces[""], case):
                        break
                batches = [(int(a), int(b)) for a, b, _ in BATCH.findall(traces[""])]
                if case[0] in WRONG:
                    self.assertEqual(end[0], WRONG[case[0]][0])
                    self.assertIn((GIVEN_UP.findall(traces[""]) or [""])[-1], WRONG[case[0]][2], traces[""][-1500:])
                else:
                    want = BATCHED[case[0]](case[2], case[3])
                    self.assertEqual(batches[-len(want):], want, traces[""][-1500:])

    def test_finished_steps_are_not_applied_twice(self):
        # The comparison with the ordinary program is in the tests above. This
        # one shows that it can fail: the same steps applied twice end elsewhere.
        for name in SEPARATING:
            with self.subTest(scenario=name):
                self.assertEqual(self.start(self.cpu, (name, COPIED, WRONG_STEPS, 3)).returncode, FAIL)
                self.assertEqual(self.start(self.cpu, (name + "Repeated", COPIED, WRONG_STEPS, 3)).returncode, TRAP)


if __name__ == "__main__":
    unittest.main()
