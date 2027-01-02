"""Run loops that end just before and just after the budget of their thread.

Search for the longest iteration that the device completes, for loops that
spend the budget in different ways. Then compare a few turns around it with the
ordinary build, where the long iteration is the first or the last of many.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from differential_test import TRACE, build
from metal import environment, needs_device

HERE = Path(__file__).resolve().parent
TOO_LONG = "reason=fault code=5 detail=an_iteration_ran_too_long"
LOOPS = ("one", "three", "nested", "called", "range", "skips", "steps", "each", "window", "quotients", "counts", "total")


class Edge(unittest.TestCase):
    @needs_device()
    def test_both_sides_of_the_budget(self):
        source = (HERE / "edge_program.vel").read_text()
        with tempfile.TemporaryDirectory(prefix="vela-gpu-edge-") as directory:
            self.cpu, _ = build(source, Path(directory) / "cpu")
            self.gpu, _ = build(source, Path(directory) / "gpu", gpu="pieces")
            for name in LOOPS:
                with self.subTest(name):
                    fits, ends = 16, 1 << 23
                    while ends - fits > 1:
                        middle = (fits + ends) // 2
                        if self.too_long(name, 40, 17, middle):
                            ends = middle
                        else:
                            fits = middle
                    self.assertGreater(fits, 1000)
                    # A skipped turn costs as much as a full one, so the limit of
                    # skips depends on the values by a few turns.
                    near = 8 if name == "skips" else 1
                    for n, at in ((1, 0), (33000, 0), (33000, 32999)):
                        for pieces in ({}, {"VELA_GPU_PIECE_NS": "1000"}):
                            self.assertFalse(self.too_long(name, n, at, fits - near, **pieces))
                            self.assertEqual(self.too_long(name, n, at, fits, **pieces) and name != "skips", False)
                            self.assertTrue(self.too_long(name, n, at, fits + near, **pieces))

    def too_long(self, *arguments, **variables):
        """Compare both builds, and say whether an iteration ran out of its budget."""
        arguments = list(map(str, arguments))
        want = subprocess.run([self.cpu, *arguments], capture_output=True, text=True, timeout=120, env=environment())
        got = subprocess.run([self.gpu, *arguments], capture_output=True, text=True, timeout=120,
                             env=environment(VELA_GPU="force", VELA_GPU_TRACE="1", **variables))
        self.assertEqual((got.stdout, TRACE.sub("", got.stderr), got.returncode), (want.stdout, want.stderr, 0), (arguments, variables))
        trace = [line for line in got.stderr.splitlines() if f"place={arguments[0]} " in line]
        self.assertTrue(any(re.match("vela-gpu: (dispatch|batch) ", line) for line in trace), trace)
        self.assertEqual([line for line in trace if "reason=" in line and TOO_LONG not in line], [])
        return any(TOO_LONG in line for line in trace)


if __name__ == "__main__":
    unittest.main()
