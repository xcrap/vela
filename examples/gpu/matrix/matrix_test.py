#!/usr/bin/env python3
"""Compare every element of the matrix example with an independent C program.

The flagged build runs too when this checkout accepts --with-gpu. Its trace has
to show which functions completed on the device. Equal output alone could come
from the CPU loop.
"""
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
VELA = ROOT / "vela"

# Elements, rows, inner and columns. Zero and one are boundary cases, the odd
# sizes leave a partial vector and a partial thread group behind.
SIZES = [
    (0, 0, 0, 0), (1, 1, 1, 1), (5, 0, 3, 4), (6, 3, 0, 4), (7, 3, 4, 0),
    (2, 1, 9, 1), (17, 7, 1, 5), (63, 13, 17, 11), (1025, 33, 65, 31),
    (100003, 127, 129, 131), (1 << 20, 300, 257, 311),
]
# The functions of linear.vel with one offered loop each.
KERNELS = {"multiply", "scaleAdd", "timesVector", "product", "transpose", "productWords"}


def run(*args, status=0, **env):
    p = subprocess.run(args, capture_output=True, text=True, timeout=120, env={**os.environ, **env})
    if p.returncode != status:
        raise AssertionError(f"{args} returned {p.returncode}\n{p.stdout}{p.stderr}")
    return p


def sections(size):
    elements, rows, inner, cols = size
    return [("multiply", elements), ("scaleAdd", elements), ("unusual", elements),
            ("timesVector", rows), ("product", rows * cols), ("transpose", rows * inner),
            ("productWords", rows * cols)]


def trace(stderr, word):
    """The fields of each `vela-gpu: WORD key=value ...` line."""
    lines = re.findall(rf"^vela-gpu: {word} (.*)$", stderr, re.M)
    return [dict(field.split("=", 1) for field in line.split()) for line in lines]


class Matrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.base = Path(work.name)
        cls.oracle = cls.base / "oracle"
        run("cc", "-std=c11", "-O2", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror",
            HERE / "oracle.c", "-o", cls.oracle)
        for name in ("results", "main"):
            run(VELA, "build", HERE / f"{name}.vel", "-o", cls.base / name)
        cls.gpu = cls.flagged("results") and cls.flagged("main")

    @classmethod
    def flagged(cls, name):
        """Build with --with-gpu. Only a toolchain without the option may skip."""
        args = [VELA, "build", HERE / f"{name}.vel", "--with-gpu", "-o", cls.base / f"{name}-gpu"]
        p = subprocess.run(args, capture_output=True, text=True, timeout=300)
        if p.returncode and "Unsupported Vela command or options" in p.stderr:
            return False
        if p.returncode:
            raise AssertionError(f"flagged build failed\n{p.stdout}{p.stderr}")
        return True

    def compare(self, program, size, **env):
        want, got = self.base / "want", self.base / "got"
        got.unlink(missing_ok=True)
        run(self.oracle, want, *map(str, size))
        p = run(self.base / program, got, *map(str, size), **env)
        want, got = want.read_bytes(), got.read_bytes()
        self.assertEqual(len(got), 4 * sum(n for _, n in sections(size)))
        if want != got:
            at = next(i for i in range(0, len(want), 4) if want[i:i + 4] != got[i:i + 4])
            index = at // 4
            for name, n in sections(size):
                if index < n:
                    break
                index -= n
            words = [struct.unpack_from("<I", data, at)[0] for data in (want, got)]
            self.fail("%s %s: %s[%d] should be %08x, got %08x" % (program, size, name, index, *words))
        return p.stderr

    def test_every_element_on_the_cpu(self):
        for size in SIZES:
            with self.subTest(size=size):
                self.assertEqual(self.compare("results", size), "")

    def test_the_comparison_measures_these_loops(self):
        for name in ("linear.vel", "inputs.vel"):
            copy = ROOT / "bench/gpu/matrix/vela" / name
            self.assertEqual(copy.read_text(), (HERE / name).read_text(), copy)

    def test_bad_sizes_stop_the_program(self):
        for args, status in ((["x"], 1), (["5", "-1"], 1), (["16777216"], 70)):
            with self.subTest(args=args):
                run(self.base / "main", *args, status=status)

    def test_every_element_on_the_device(self):
        if not self.gpu:
            self.skipTest("this checkout does not accept --with-gpu yet")
        for size in SIZES:
            with self.subTest(size=size):
                stderr = self.compare("results-gpu", size, VELA_GPU="force", VELA_GPU_TRACE="1")
                if min(size) < 30:
                    continue
                done = {line["place"] for line in trace(stderr, "dispatch") if int(line["gpu_ns"]) > 0}
                self.assertEqual(KERNELS - done, set(), stderr)
                # multiply runs a second time with a NaN and subnormal numbers.
                lost = [line["place"] for line in trace(stderr, "fallback")]
                self.assertEqual(lost, ["multiply"], stderr)

    def test_the_flag_keeps_the_output(self):
        if not self.gpu:
            self.skipTest("this checkout does not accept --with-gpu yet")
        args = ["100003", "127", "129", "131"]
        plain = run(self.base / "main", *args).stdout
        for mode in ("off", "force"):
            with self.subTest(mode=mode):
                p = run(self.base / "main-gpu", *args, VELA_GPU=mode, VELA_GPU_TRACE="1")
                self.assertEqual(p.stdout, plain)
                self.assertEqual(bool(trace(p.stderr, "dispatch")), mode == "force", p.stderr)


if __name__ == "__main__":
    unittest.main(argv=sys.argv, verbosity=2)
