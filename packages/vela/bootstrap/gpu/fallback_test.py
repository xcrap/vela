"""Without a usable GPU, a flagged program must behave like the ordinary one.

    python3 -B packages/vela/bootstrap/gpu/fallback_test.py

Every program of examples/gpu is built both ways. On a Mac without a usable
device (cases a and c of metal.py) the bridge itself refuses. On any
other Mac, a test build gives it the same two reasons.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
EXAMPLES = ROOT / "examples/gpu"
sys.path.insert(0, str(EXAMPLES / "image"))
from image_test import case, size_of  # noqa: E402
import metal  # noqa: E402

# A run replaces FILE with a path and compares what the program wrote there.
FILE = "FILE"
DRAWN = [case("mandelbrot", 300, 200, 0, 0, 60), case("blurRows", 300, 300, 1, 3, 1, 4), case("over", 4096, 1, 1, 7)]
PROGRAMS = {
    "image/main.vel": [("640", "480"), ("101", "67", FILE), ("0", "3"), ("x", "1")],
    "image/image_probe.vel": [(FILE, str(sum(map(size_of, DRAWN))), *DRAWN), ("mismatch",), ("shape",)],
    "matrix/main.vel": [("1000003", "300", "257", "311"), ("x",), ("16777216",)],
    "matrix/results.vel": [(FILE, "100003", "127", "129", "131")],
    "particles/main.vel": [("drift", "200000", "5"), ("bodies", "2048", "3", FILE), ("tumble", "3001", "9"), ("unknown",)],
}
FALLBACK = re.compile(r"^vela-gpu: fallback kernel=\S+ place=\S+ reason=(\S+) code=\d+(?: detail=(\S+))?$", re.M)


def unsupported(device):
    return f"unsupported device {device}, which lacks Apple7"


def refusals():
    """Each way to lose the device on this Mac, as variables and the text that names the reason."""
    mac = metal.mac()
    if mac.case == "a":
        return [({}, "no Metal device")]
    if mac.case == "c":
        # The bridge looks at the system first.
        return [({}, "macOS 15 or later is required" if "macOS 15" in mac.reason else unsupported(mac.device))]
    return [({"VELA_GPU_FAIL": "device"}, "no Metal device"), ({"VELA_GPU_FAIL": "family"}, unsupported(mac.device))]


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "requires Apple Silicon")
class Fallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name)
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith("VELA_GPU")}
        # Only a test build has failure points. Elsewhere use the real thing.
        flagged = {"VELA_GPU_TEST": "1"} if metal.mac().case == "b" else {}
        cls.ordinary = {}

        def build(job):
            name, options, variables = job
            output = cls.path("gpu" if options else "cpu", name)
            done = subprocess.run([ROOT / "vela", "build", EXAMPLES / name, *options, "-o", output], cwd=ROOT,
                                  env={**cls.env, **variables}, capture_output=True, text=True, timeout=300)
            if done.returncode:
                raise AssertionError(f"{name} {options}: {done.stdout}{done.stderr}")

        with ThreadPoolExecutor(3) as pool:
            list(pool.map(build, [(name, *kind) for name in PROGRAMS for kind in (((), {}), (("--with-gpu",), flagged))]))

    @classmethod
    def path(cls, kind, name):
        return cls.work / (kind + "-" + name.replace("/", "-").removesuffix(".vel"))

    def start(self, kind, name, args, **variables):
        file = self.work / "written"
        file.unlink(missing_ok=True)
        done = subprocess.run([self.path(kind, name), *(str(file) if arg == FILE else arg for arg in args)], cwd=self.work,
                              env={**self.env, **variables}, capture_output=True, text=True, timeout=300)
        return (done.returncode, done.stdout, done.stderr, file.read_bytes() if file.exists() else None)

    def each(self, check):
        """Check every run of every program against its ordinary result, once for each refusal."""
        for name, runs in PROGRAMS.items():
            for args in runs:
                if (name, args) not in self.ordinary:
                    self.ordinary[name, args] = self.start("cpu", name, args)
                for variables, reason in refusals():
                    with self.subTest(program=name, args=args, reason=reason):
                        check(name, args, variables, reason, self.ordinary[name, args])

    def offered(self, name, args, variables):
        """The result in force mode without trace lines, and the reason of each fallback."""
        status, out, errors, file = self.start("gpu", name, args, VELA_GPU="force", VELA_GPU_TRACE="1", **variables)
        self.assertNotRegex(errors, r"(?m)^vela-gpu: (dispatch|batch) ")
        return (status, out, re.sub(r"(?m)^vela-gpu: .*\n?", "", errors), file), FALLBACK.findall(errors)

    def test_default_and_off(self):
        def check(name, args, variables, reason, want):
            self.assertEqual(self.start("gpu", name, args, **variables), want)
            self.assertEqual(self.start("gpu", name, args, VELA_GPU="off", **variables), want)

        self.each(check)

    def test_trace_names_the_reason(self):
        named = set()

        def check(name, args, variables, reason, want):
            got, fallbacks = self.offered(name, args, variables)
            self.assertEqual(got, want)
            self.assertLessEqual(set(fallbacks), {("device", reason.replace(" ", "_"))})
            if fallbacks:
                named.add((name, reason))

        self.each(check)
        self.assertEqual(named, {(name, reason) for name in PROGRAMS for _, reason in refusals()},
                         "a program never offered a loop to the device")

    def test_require_stops_the_program(self):
        def check(name, args, variables, reason, want):
            got = self.start("gpu", name, args, VELA_GPU="require", **variables)
            if not self.offered(name, args, variables)[1]:
                self.assertEqual(got, want)  # it ended before its first loop
                return
            self.assertEqual(got[0], 70)
            self.assertTrue(want[1].startswith(got[1]), got[1])
            self.assertRegex(got[2], r"\Avela-gpu: VELA_GPU=require, but the loop in \S+ \(\S+\) "
                                     rf"did not complete on the device: device 0, {re.escape(reason)}\n\Z")

        self.each(check)


if __name__ == "__main__":
    unittest.main()
