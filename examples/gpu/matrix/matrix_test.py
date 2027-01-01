#!/usr/bin/env python3
"""Compare every element of the matrix example with an independent C program.

The trace of the flagged build has to show which functions completed on the
device. Equal output alone could come from the CPU loop.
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
sys.path.insert(0, str(ROOT / "packages/vela/bootstrap/gpu"))
from metal import mac, needs_device  # noqa: E402

# Elements, rows, inner and columns. Zero and one are boundary cases, the odd
# sizes leave a partial vector and a partial thread group behind.
SIZES = [
    (0, 0, 0, 0), (1, 1, 1, 1), (5, 0, 3, 4), (6, 3, 0, 4), (7, 3, 4, 0),
    (2, 1, 9, 1), (17, 7, 1, 5), (63, 13, 17, 11), (1025, 33, 65, 31),
    (100003, 127, 129, 131), (131071, 40, 50, 60), (262147, 64, 64, 64), (524289, 31, 200, 33),
    (1 << 20, 300, 257, 311),
]
# Without VELA_GPU, the first size is too small for the device. In the second one
# the matrix products are long enough to wait for the shader compiler.
SMALL, LARGE = (1025, 33, 65, 31), (1000003, 700, 640, 720)
# The functions of linear.vel with one offered loop each. A trace names them with
# the module in front.
KERNELS = {"linear_" + name for name in
           ("multiply", "scaleAdd", "timesVector", "product", "transpose", "productWords")}


def run(*args, status=0, **env):
    inherited = {k: v for k, v in os.environ.items() if not k.startswith("VELA_GPU")}
    p = subprocess.run(args, capture_output=True, text=True, timeout=300, env={**inherited, **env})
    if p.returncode != status:
        raise AssertionError(f"{args} returned {p.returncode}\n{p.stdout}{p.stderr}")
    return p


def sections(size):
    elements, rows, inner, cols = size
    return [("multiply", elements), ("scaleAdd", elements), ("unusual", elements),
            ("timesVector", rows), ("product", rows * cols), ("transpose", rows * inner),
            ("productWords", rows * cols), ("multiply views", max(elements - 3, 0)),
            ("product view", max(rows - 1, 0) * cols), ("timesVector views", max(rows - 1, 0))]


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

    def flagged(self, name):
        """Build with --with-gpu once."""
        program = f"{name}-gpu"
        if not (self.base / program).exists():
            run(VELA, "build", HERE / f"{name}.vel", "--with-gpu", "-o", self.base / program)
        return program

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

    def test_every_element_without_the_device(self):
        program = self.flagged("results")
        for size in SIZES:
            with self.subTest(size=size):
                stderr = self.compare(program, size, VELA_GPU="off", VELA_GPU_TRACE="1")
                self.assertEqual(trace(stderr, "dispatch"), [], stderr)

    @needs_device()
    def test_every_element_on_the_device(self):
        program = self.flagged("results")
        for size in SIZES:
            with self.subTest(size=size):
                stderr = self.compare(program, size, VELA_GPU="force", VELA_GPU_TRACE="1")
                if min(size) < 30:
                    continue
                done = {line["place"] for line in trace(stderr, "dispatch") if int(line["gpu_ns"]) > 0}
                self.assertEqual(KERNELS - done, set(), stderr)
                # The calls with views differ from the others in their element count.
                counts = {(line["place"], int(line["n"])) for line in trace(stderr, "dispatch")}
                elements, rows, _, cols = size
                views = {("linear_multiply", elements - 3), ("linear_product", (rows - 1) * cols),
                         ("linear_timesVector", rows - 1)}
                self.assertEqual(views - counts, set(), stderr)
                # multiply runs a second time with a NaN and subnormal numbers.
                lost = [line["place"] for line in trace(stderr, "fallback")]
                self.assertEqual(lost, ["linear_multiply"], stderr)

    @needs_device()
    def test_the_default_mode_on_both_sides_of_the_threshold(self):
        program = self.flagged("results")
        stderr = self.compare(program, SMALL, VELA_GPU_TRACE="1")
        self.assertEqual(trace(stderr, "dispatch"), [], stderr)
        self.assertEqual({line["reason"] for line in trace(stderr, "fallback")}, {"cost"}, stderr)
        stderr = self.compare(program, LARGE, VELA_GPU_TRACE="1")
        done = {line["place"] for line in trace(stderr, "dispatch") if int(line["gpu_ns"]) > 0}
        self.assertLessEqual({"linear_product", "linear_productWords"}, done, stderr)

    def test_the_flag_keeps_the_output(self):
        program = self.flagged("main")
        args = ["100003", "127", "129", "131"]
        plain = run(self.base / "main", *args).stdout
        for mode in ("off", "force"):
            with self.subTest(mode=mode):
                p = run(self.base / program, *args, VELA_GPU=mode, VELA_GPU_TRACE="1")
                self.assertEqual(p.stdout, plain)
                self.assertEqual(bool(trace(p.stderr, "dispatch")), mode == "force" and not mac().reason, p.stderr)


if __name__ == "__main__":
    unittest.main(argv=sys.argv, verbosity=2)
