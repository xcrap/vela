"""Compare every element of the image operations with an independent C program.

The same cases run in an ordinary build and in a --with-gpu build, where trace
lines must show that the device did the work.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "packages/vela/bootstrap/gpu"))
from metal import environment, mac, uses_device  # noqa: E402

NAMES = ["premultiply", "grayscale", "lumaPlane", "adjust", "over", "blurRows",
         "blurColumns", "sobel", "convolve", "mandelbrot", "testCard", "histogram", "recolor"]
OP = {name: n for n, name in enumerate(NAMES)}


def case(name, width, height, start=0, seed=1, *extra):
    extra = (list(extra) + [0] * 4)[:4]
    return ",".join(map(str, [OP[name], width, height, start, seed, *extra]))


def defaults(name):
    """Parameters in the order of image_probe.vel."""
    return {"adjust": [(0, 256), (12, 320), (-70, 100), (300, -512)],
            "blurRows": [(1, 1), (1, 4), (0, 3)], "blurColumns": [(1, 1), (1, 4), (0, 3)],
            "convolve": [(0, 0, 1, 0), (0, 0, 9, 128)], "mandelbrot": [(60,)]}.get(name, [()])


def point_cases():
    """Operations without neighbors, around every power of two up to 4,096."""
    out = []
    lengths = sorted({n for k in range(13) for n in (2**k - 1, 2**k, 2**k + 1)})
    for name in ["premultiply", "grayscale", "lumaPlane", "adjust", "over"]:
        for i, n in enumerate(lengths):
            extra = defaults(name)[i % len(defaults(name))]
            out.append(case(name, n, 1, 0, n + 1, *extra))
            out.append(case(name, n, 1, 1 + i % 5, n + 2, *extra))
        # Seed 0 pairs all 256 channel values with all 256 alphas.
        for start in (0, 1):
            out.append(case(name, 256, 256, start, 0, *defaults(name)[-1]))
    return out


def grid_cases():
    out = []
    sizes = [(0, 0), (0, 5), (5, 0), (1, 1), (1, 17), (17, 1), (2, 2), (3, 5), (13, 7),
             (31, 33), (64, 64), (65, 63), (127, 9), (129, 130)]
    for name in ["blurRows", "blurColumns", "sobel", "convolve", "mandelbrot", "testCard"]:
        for i, (w, h) in enumerate(sizes):
            for extra in defaults(name):
                for start in ([0, 1 + i % 7] if name not in ("mandelbrot", "testCard") else [0]):
                    out.append(case(name, w, h, start, 3 + i, *extra))
    out += [case("blurRows", 20, 3, 0, 5, 0, 128), case("blurColumns", 3, 20, 0, 5, 1, 8),
            case("blurRows", 9, 9, 2, 5, 0, 0), case("mandelbrot", 700, 500, 0, 0, 300)]
    return out


def color_cases():
    """Images for the counters. The number after the seed says how many different
    pixels there are, and 0 stands for random ones. With few different values the
    most threads meet at one counter."""
    out = []
    sizes = [(0, 0), (1, 1), (13, 7), (199, 1), (200, 1), (201, 1), (64, 64), (640, 480)]
    for name in ["histogram", "recolor"]:
        for colors in (1, 2, 12, 14, 16, 0):
            for i, (w, h) in enumerate(sizes):
                out.append(case(name, w, h, [0, 3][i % 2], 20 + i, colors))
        out.append(case(name, 256, 256, 0, 0))
        out.append(case(name, 1500, 1100, 0, 9, 14))
    return out


def size_of(spec):
    op, w, h = map(int, spec.split(",")[:3])
    if op == OP["histogram"]:
        return 4 * (w * h + 768)
    words = w * h * (3 if op == OP["over"] else 1 if op in (9, 10) else 2)
    return 4 * (words + (25 if op == OP["convolve"] else 0))


class ImageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="vela-image-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.env = environment()
        subprocess.run(["clang", "-O2", "-ffp-contract=off", HERE / "oracle.c", "-o",
                        cls.tmp / "oracle"], check=True)
        cls.probe = cls.build("image_probe.vel", "probe")
        cls.example = cls.build("main.vel", "example")
        cls.counter = cls.build("histogram.vel", "counter")

    @classmethod
    def build(cls, source, name, *flags):
        out = cls.tmp / name
        r = subprocess.run([ROOT / "vela", "build", HERE / source, *flags, "-o", out],
                           capture_output=True, text=True, env=cls.env)
        if r.returncode or not out.exists():
            raise AssertionError(f"build of {source} {flags} failed\n{r.stdout}{r.stderr}")
        return out

    def check(self, program, cases, **env):
        """Run the cases in groups and return what the program wrote to stderr."""
        errors = []
        for at in range(0, len(cases), 40):
            group = cases[at:at + 40]
            data = self.tmp / "data"
            data.unlink(missing_ok=True)
            r = subprocess.run([program, data, str(sum(map(size_of, group))), *group],
                               capture_output=True, text=True, env={**self.env, **env})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            o = subprocess.run([self.tmp / "oracle", "check", data, *group],
                               capture_output=True, text=True)
            self.assertEqual(o.returncode, 0, o.stderr)
            errors.append(r.stderr)
        return "".join(errors)

    def pipeline(self, program, mode="pipeline", **env):
        """Compare the printed lines of a runnable example with the oracle's."""
        errors = []
        for size in [(0, 3), (1, 1), (1, 40), (40, 1), (101, 67), (320, 200)]:
            size = list(map(str, size))
            want = subprocess.run([self.tmp / "oracle", mode, *size], check=True,
                                  capture_output=True, text=True).stdout
            got = subprocess.run([program, *size], capture_output=True, text=True,
                                 env={**self.env, **env})
            self.assertEqual((got.returncode, got.stdout), (0, want), got.stderr)
            errors.append(got.stderr)
        return "".join(errors)

    def refusals(self, program, **env):
        for mode, message in [("mismatch", "pixel count mismatch"), ("shape", "image size mismatch")]:
            r = subprocess.run([program, mode], capture_output=True, text=True,
                               env={**self.env, **env})
            self.assertEqual(r.returncode, 1)
            self.assertIn(message, r.stderr)

    def test_points(self):
        self.check(self.probe, point_cases())

    def test_neighbors(self):
        self.check(self.probe, grid_cases())

    def test_colors(self):
        self.check(self.probe, color_cases())

    def test_stretched_example(self):
        self.pipeline(self.counter, "stretch")

    def test_example(self):
        self.pipeline(self.example)

    def test_benchmark_runs_the_same_module(self):
        copy = ROOT / "bench/gpu/image/vela/pixels.vel"
        self.assertEqual(copy.read_bytes(), (HERE / "pixels.vel").read_bytes())

    def test_refused_sizes(self):
        self.refusals(self.probe)

    def test_written_image(self):
        out = self.tmp / "card.ppm"
        subprocess.run([self.example, "7", "5", out], check=True, stdout=subprocess.DEVNULL)
        data = out.read_bytes()
        self.assertTrue(data.startswith(b"P6\n7 5\n255\n"))
        self.assertEqual(len(data), len(b"P6\n7 5\n255\n") + 7 * 5 * 3)

    def test_ordinary_build_has_no_metal(self):
        libraries = subprocess.run(["otool", "-L", self.example], check=True,
                                   capture_output=True, text=True).stdout
        self.assertNotIn("Metal", libraries)

    @uses_device
    def test_device(self):
        probe = self.build("image_probe.vel", "gpu-probe", "--with-gpu")
        example = self.build("main.vel", "gpu-example", "--with-gpu")
        counter = self.build("histogram.vel", "gpu-counter", "--with-gpu")
        cases = point_cases() + grid_cases() + color_cases()
        # The flagged program must also be right when it never uses the device.
        self.assertNotIn("vela-gpu: dispatch", self.check(probe, cases, VELA_GPU="off", VELA_GPU_TRACE="1"))
        if mac().reason:
            self.skipTest("compared on the CPU only, " + mac().reason)
        trace = self.check(probe, cases, VELA_GPU="require", VELA_GPU_TRACE="1")
        trace += self.pipeline(example, VELA_GPU="require", VELA_GPU_TRACE="1")
        trace += self.pipeline(counter, "stretch", VELA_GPU="require", VELA_GPU_TRACE="1")
        self.refusals(probe, VELA_GPU="require")
        self.assertNotIn("vela-gpu: fallback", trace)
        places = re.findall(r"^vela-gpu: dispatch .*?\bplace=(\S+)", trace, re.M)
        ran = {name for name in NAMES if any(re.search(rf"(^|\W|_){name}$", p) for p in places)}
        print("\non the device:", ", ".join(sorted(ran)) or "nothing")
        self.assertEqual(ran, set(NAMES))


if __name__ == "__main__":
    unittest.main()
