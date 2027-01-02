"""Check what a trial on a GPU without Apple7 lets pass, and that nothing else does.

    python3 -B packages/vela/bootstrap/gpu/trial_test.py
"""
import contextlib
import io
import os
import subprocess
import unittest
from unittest import mock

import metal

# The first two lines come from GitHub's virtual GPU, the others from VELA_GPU_FAIL.
HANG = ("vela-gpu: fallback kernel=batch place=turns reason=command code=2 "
        "detail=Caused_GPU_Hang_Error_(00000003:kIOGPUCommandBufferCallbackErrorHang)\n")
COMPILER = "vela-gpu: fallback kernel=vela_k13 place=turns reason=pipeline code=2 detail=Compilation_failed\n"
INJECTED = "vela-gpu: fallback kernel=batch place=turns reason=memory code=0\nvela-gpu: fallback kernel=vela_k1 place=turns reason=command code=0\n"


class Trial(unittest.TestCase):
    def in_mode(self, trial, call):
        """Return the result of the call and what it prints."""
        said = io.StringIO()
        with mock.patch.dict(os.environ, {"GPU_TRIAL": "1" if trial else "0"}), contextlib.redirect_stdout(said):
            return call(), said.getvalue()

    def test_only_a_trial_accepts_failures_of_the_device(self):
        for trace, reasons in ((HANG, {"command"}), (INJECTED + COMPILER + HANG, {"pipeline", "command"}), (INJECTED, set())):
            with self.subTest(trace):
                found, said = self.in_mode(True, lambda: metal.own_failures(trace))
                self.assertEqual((found, metal.ITSELF in said), (reasons, bool(reasons)))
                self.assertEqual(self.in_mode(False, lambda: metal.own_failures(trace)), (set(), ""))

    def start(self, trial, *ends):
        """Start a program that ends like this, one end for each start."""
        left = [subprocess.CompletedProcess("device", status, b"", message) for status, message in ends]
        done, said = self.in_mode(trial, lambda: metal.start_again(lambda: left.pop(0)))
        return done.returncode, len(ends) - len(left), metal.ITSELF in said

    def test_a_missing_pipeline_gets_one_more_start(self):
        missing, good = (1, b"device: no pipeline\n"), (0, b"")
        self.assertEqual(self.start(True, missing, good), (0, 2, True))
        self.assertEqual(self.start(True, missing, missing, good), (1, 2, True))
        self.assertEqual(self.start(True, (1, b"device: short request\n"), good), (1, 1, False))
        self.assertEqual(self.start(False, missing, good), (1, 1, False))


if __name__ == "__main__":
    unittest.main()
