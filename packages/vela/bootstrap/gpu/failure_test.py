"""Break the device on purpose and compare with a build that never had one.

failure_program.vel holds the scenarios. It is compiled once as usual and once
with --with-gpu and VELA_GPU_TEST=1, which adds the failure points of the
bridge. Apart from trace lines, both programs must print the same output and
messages and exit with the same status.
"""
from collections import Counter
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
SOURCE = HERE / "failure_program.vel"
COPIED = "1000"        # elements, small enough to travel in a copy
SHARED = "100003"      # the pages of the array itself
LARGE = "2500001"      # the device saves the old contents
SIZES = (COPIED, SHARED, LARGE)
RUNTIME = re.compile(r"^vela-gpu: .*\n?", re.M)


def build(output, *options, **variables):
    return subprocess.run([ROOT / "vela", "build", SOURCE, *options, "-o", output], cwd=ROOT, env=dict(clean(), **variables),
                          capture_output=True, text=True, timeout=240)


def clean():
    return {k: v for k, v in os.environ.items() if not k.startswith("VELA_GPU")}


@needs_device(but=("test_every_scenario_without_a_device", "test_switched_off", "test_variables_never_enable_the_gpu"))
class Failures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        cls.cpu, cls.gpu = cls.directory / "cpu", cls.directory / "gpu"
        for output, options in ((cls.cpu, ()), (cls.gpu, ("--with-gpu",))):
            made = build(output, *options, VELA_GPU_TEST="1")
            if made.returncode:
                raise AssertionError(made.stdout + made.stderr)
        cls.expected = {}

    @staticmethod
    def start(program, scenario, size, **variables):
        return subprocess.run([program, scenario, size], capture_output=True, text=True, timeout=120, env=dict(clean(), **variables))

    def reference(self, scenario, size):
        key = scenario, size
        if key not in self.expected:
            done = self.start(self.cpu, scenario, size)
            self.expected[key] = done.returncode, done.stdout, done.stderr
        return self.expected[key]

    def same(self, scenario, size, mode="force", **variables):
        """Compare with the ordinary build. Return dispatches and fallback reasons."""
        done = self.start(self.gpu, scenario, size, VELA_GPU=mode, VELA_GPU_TRACE="1", **variables)
        got = done.returncode, done.stdout, RUNTIME.sub("", done.stderr)
        self.assertEqual(got, self.reference(scenario, size), done.stderr)
        # Count the scenario's loops, not the ones that prepare its arrays.
        self.trace = done.stderr
        return Counter(re.findall(r"^vela-gpu: (dispatch|fallback .* reason=\w+)", done.stderr, re.M)), done

    def reasons(self, counts):
        return {re.search(r"reason=(\w+)", key)[1] for key in counts if key != "dispatch"}

    def dispatched(self, place):
        return len(re.findall(rf"^vela-gpu: dispatch .* place={place} ", self.trace, re.M))

    def test_every_size_runs_on_the_device(self):
        for size in SIZES:
            with self.subTest(size=size):
                counts, _ = self.same("rounds", size)
                self.assertEqual((self.dispatched("stir"), self.dispatched("scale"), self.reasons(counts)), (4, 4, set()))

    def test_trap_in_the_last_element(self):
        codes = {"index": 1, "divide": 2, "zero": 2, "narrow": 3, "byte": 3}
        places = {"index": "lookup", "divide": "divide", "zero": "reciprocal", "narrow": "narrow", "byte": "store"}
        for scenario, code in codes.items():
            for size in SIZES:
                with self.subTest(scenario=scenario, size=size):
                    self.same(scenario, size)
                    self.assertEqual(self.reference(scenario, size)[0], 70)
                    self.assertRegex(self.trace, rf"fallback kernel=\w+ place={places[scenario]} reason=fault code={code}\n")
                    self.assertIn("vela-gpu: summary ", self.trace)

    def test_cpu_replays_original_values(self):
        # The last element becomes subnormal, or is a NaN with a payload.
        for scenario in ("subnormal", "nan"):
            for size in SIZES:
                with self.subTest(scenario=scenario, size=size):
                    self.same(scenario, size)
                    self.assertEqual(len(re.findall(r"place=halve reason=fault code=4\n", self.trace)), 3)

    def test_injected_failures(self):
        expected = {"device": "device", "queue": "device", "library": "library", "pipeline": "pipeline", "buffer": "memory",
                    "encoder": "command", "command": "command", "fault": "fault", "copy": "memory", "snapshot": "memory"}
        for point, reason in expected.items():
            for size in SIZES:
                for count in ("", ":2", ":0"):
                    if (point, size) in (("copy", SHARED), ("copy", LARGE), ("snapshot", COPIED)):
                        continue  # this size never gets there
                    with self.subTest(point=point + count, size=size):
                        counts, _ = self.same("rounds", size, VELA_GPU_FAIL=point + count)
                        # The device, queue and library are opened only once.
                        if count != ":2" or point not in ("device", "queue", "library"):
                            self.assertEqual(self.reasons(counts), {reason}, self.trace)

    def test_every_scenario_without_a_device(self):
        # These two points need no GPU, so a Mac without one runs them as well.
        scenarios = ("rounds", "subnormal", "nan", "batches", "stopped", "neighbours", "recycled", "workers", "fail", "late",
                     "divide", "index", "narrow", "byte", "zero")
        for scenario in scenarios:
            for size in (COPIED, SHARED):  # the third size only matters to a device
                for point in ("device:0", "family:0"):
                    with self.subTest(scenario=scenario, size=size, point=point):
                        counts, _ = self.same(scenario, size, VELA_GPU_FAIL=point)
                        self.assertNotIn("dispatch", counts)
                        self.assertEqual(self.reasons(counts) - {"fork"}, {"device"}, self.trace)

    def batched(self):
        """The steps and dispatches of each completed batch."""
        return [(int(a), int(b)) for a, b in re.findall(r"^vela-gpu: batch .*\bsteps=(\d+) dispatches=(\d+) ", self.trace, re.M)]

    def test_batches_without_a_failure(self):
        for size in SIZES:
            with self.subTest(size=size):
                counts, _ = self.same("batches", size)
                self.assertEqual((self.batched(), self.reasons(counts)), ([(40, 120)] * 3, set()))
                self.same("stopped", size)
                self.assertEqual(self.reference("stopped", size)[0], 1)
                self.assertEqual(self.batched(), [(40, 120)] * 2)
                self.assertIn("kernel=batch place=turns reason=abandoned", self.trace)

    def test_injected_failures_in_batches(self):
        # A batch of 120 loops fills several command buffers, and the fifth
        # failure point lies beyond the first batch for most of them.
        expected = {"device": "device", "queue": "device", "library": "library", "pipeline": "pipeline", "buffer": "memory",
                    "encoder": "command", "command": "command", "fault": "fault", "copy": "memory", "snapshot": "memory"}
        for point, reason in expected.items():
            for size in (COPIED, SHARED):
                for count in ("", ":2", ":5", ":0"):
                    with self.subTest(point=point + count, size=size):
                        counts, _ = self.same("batches", size, VELA_GPU_FAIL=point + count)
                        found = self.reasons(counts)
                        self.assertLessEqual(found, {reason}, self.trace)
                        if count == ":0" and (point, size) not in (("copy", SHARED), ("snapshot", COPIED)):
                            self.assertEqual((found, self.batched()), ({reason}, []), self.trace)
                        if not found:
                            self.assertEqual(self.batched(), [(40, 120)] * 3)
                        self.same("stopped", size, VELA_GPU_FAIL=point + count)

    def test_lost_copies_in_batches(self):
        for point in ("save:0", "save:2", "snapshot:0", "wrap:0", "wrap:2", "command:3", "fault:2"):
            with self.subTest(point=point):
                self.same("batches", LARGE, VELA_GPU_FAIL=point)

    def test_require_after_a_failed_batch(self):
        # A failed batch is no failure yet, since each loop may still run on
        # the device by itself. Only a loop that fails as well ends the run.
        # After an error of the command buffer no batch is tried again.
        for point, completed in (("buffer", 2), ("fault", 2), ("fault:2", 2), ("encoder", 0), ("command:3", 0)):
            with self.subTest(point=point):
                self.same("batches", SHARED, mode="require", VELA_GPU_FAIL=point)
                self.assertEqual(self.batched(), [(40, 120)] * completed)
                self.assertEqual(self.dispatched("turns"), 120 * (3 - completed))
                self.assertRegex(self.trace, r"fallback kernel=batch place=turns reason=\w+")
        for point in ("buffer:0", "encoder:0", "command:0", "fault:0", "pipeline:0"):
            with self.subTest(point=point):
                done = self.start(self.gpu, "batches", SHARED, VELA_GPU="require", VELA_GPU_FAIL=point)
                self.assertEqual((done.returncode, done.stdout), (70, "batches\n"), done.stderr)
                self.assertIn("VELA_GPU=require, but the loop in turns ", done.stderr)

    def test_failed_wrapper_falls_back_to_a_copy(self):
        counts, _ = self.same("rounds", SHARED, VELA_GPU_FAIL="wrap:0")
        self.assertEqual(self.reasons(counts), set())
        self.assertEqual(self.dispatched("stir"), 4)
        self.assertNotRegex(self.trace, r"zero_copy=[1-9]")

    def test_lost_snapshot_is_taken_again(self):
        # The CPU saves the arrays itself before the kernel may start. Only
        # one point can fail at a time, so the fault is a real one.
        self.same("subnormal", LARGE, VELA_GPU_FAIL="save:0")
        self.same("rounds", LARGE, VELA_GPU_FAIL="save:0")

    def test_require_refuses_to_replay(self):
        for point in ("device", "library", "pipeline", "buffer", "encoder", "command", "fault"):
            with self.subTest(point=point):
                done = self.start(self.gpu, "rounds", SHARED, VELA_GPU="require", VELA_GPU_FAIL=point)
                self.assertEqual(done.returncode, 70, done.stderr)
                self.assertEqual(done.stdout, "rounds\n")
                self.assertRegex(done.stderr, r"(?m)^vela-gpu: ")
        self.same("rounds", SHARED, mode="require")

    def test_program_that_stops_after_a_dispatch(self):
        for scenario, status in (("fail", 1), ("late", 70)):
            for size in (COPIED, SHARED):
                with self.subTest(scenario=scenario, size=size):
                    self.same(scenario, size)
                    self.assertEqual(self.reference(scenario, size)[0], status)
                    self.assertEqual(self.dispatched("stir"), 4)
                    self.assertIn("vela-gpu: summary ", self.trace)

    def test_forked_workers(self):
        for size in SIZES[:2]:
            with self.subTest(size=size):
                counts, _ = self.same("workers", size)
                self.assertEqual(self.reasons(counts), {"fork"})
                # Once before the workers start and once after they end.
                self.assertEqual(self.dispatched("stir"), 2)

    def test_reused_addresses(self):
        for size in (COPIED, "262000"):
            with self.subTest(size=size):
                self.same("recycled", size)
                self.assertEqual(self.dispatched("stir"), 40)

    def test_neighbours_keep_their_values(self):
        for size in ("64", COPIED, "16383", SHARED, "262143", "262144"):
            with self.subTest(size=size):
                self.same("neighbours", size)
                self.assertEqual(self.dispatched("middle"), 1)

    def test_switched_off(self):
        counts, _ = self.same("rounds", SHARED, mode="off")
        self.assertEqual(self.reasons(counts), {"off"})
        done = self.start(self.gpu, "rounds", COPIED, VELA_GPU="sometimes")
        self.assertEqual((done.returncode, done.stdout), (70, ""))

    def test_many_processes_at_once(self):
        with ThreadPoolExecutor(4) as pool:
            runs = list(pool.map(lambda _: self.start(self.gpu, "rounds", SHARED, VELA_GPU="require"), range(12)))
        for done in runs:
            self.assertEqual((done.returncode, done.stdout, done.stderr), self.reference("rounds", SHARED))

    def test_silent_without_a_trace(self):
        done = self.start(self.gpu, "nan", SHARED, VELA_GPU="force")
        self.assertEqual((done.returncode, done.stdout, done.stderr), self.reference("nan", SHARED))

    def test_variables_never_enable_the_gpu(self):
        plain = self.directory / "plain"
        self.assertEqual(build(plain).returncode, 0)
        self.assertEqual(plain.read_bytes(), self.cpu.read_bytes())
        linked = subprocess.run(["otool", "-L", self.cpu], capture_output=True, text=True, check=True).stdout
        self.assertNotIn("Metal", linked)
        done = self.start(self.cpu, "rounds", COPIED, VELA_GPU="require", VELA_GPU_TRACE="1")
        self.assertEqual((done.returncode, done.stdout, done.stderr), self.reference("rounds", COPIED))


if __name__ == "__main__":
    unittest.main()
