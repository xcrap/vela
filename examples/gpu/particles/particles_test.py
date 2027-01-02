#!/usr/bin/env python3
"""Compare every result word of the particle example with a separate C oracle."""
import array
import os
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
from metal import environment, needs_device  # noqa: E402

BENCH = ROOT / "bench/gpu/particles/vela"
COUNTS = (0, 1, 2, 63, 64, 65)
SAMPLES = (("drift", 20011, 6), ("bodies", 1031, 3), ("tumble", 20011, 6))
LANES = {"drift": ["x", "y", "z", "vx", "vy", "vz"], "tumble": ["x", "y", "vx", "vy"]}
LANES["bodies"] = LANES["drift"]
# The functions that hold each simulation, with the module in front as in the
# flattened program. A device run must show all of them.
PLACES = {"drift": ["particles_drift"], "bodies": ["particles_attract", "particles_advance"],
          "tumble": ["particles_tumble"]}

# Writes the complete state after every step. The wind and the factor for the
# sideways speeds at the start arrive as f32 bits.
DUMP = """import particles
import scan
import scene
fn number(n: u64) -> u64 {
    value = scan.integer(arg(n), 0)
    return u64(value.value)
}
fn keepWords(data: u32[], mut out: u8[], start: u64) -> u64 {
    for i in 0..data.len {
        n = u64(data[i])
        for k in 0..4 { out[start + i * 4 + k] = (n >> (k * 8)) & 255 }
    }
    return start + data.len * 4
}
fn keep(data: f32[], mut out: u8[], start: u64) -> u64 {
    for i in 0..data.len {
        n = u64(f32Bits(data[i]))
        for k in 0..4 { out[start + i * 4 + k] = (n >> (k * 8)) & 255 }
    }
    return start + data.len * 4
}
fn main() {
    count = number(2)
    steps = number(3)
    wind = f32FromBits(u32(number(5)))
    cross = f32FromBits(u32(number(6)))
    at = 0
    if arg(1) == "tumble" {
        out = heap(count * steps * 16)
        x = u32s(count)
        y = u32s(count)
        vx = u32s(count)
        vy = u32s(count)
        scene.spread(mut x, mut y, mut vx, mut vy)
        for step in 0..steps {
            particles.tumble(mut x, mut y, mut vx, mut vy, u32(1114112), u32(512), 1)
            at = keepWords(x, mut out, at)
            at = keepWords(y, mut out, at)
            at = keepWords(vx, mut out, at)
            at = keepWords(vy, mut out, at)
        }
        writeBlob(arg(4), freeze(out))?
    } else {
        out = heap(count * steps * 24)
        x = f32s(count)
        y = f32s(count)
        z = f32s(count)
        vx = f32s(count)
        vy = f32s(count)
        vz = f32s(count)
        mass = f32s(count)
        ax = f32s(count)
        ay = f32s(count)
        az = f32s(count)
        if arg(1) == "bodies" {
            scene.cloud(mut x, mut y, mut z, mut vx, mut vy, mut vz, mut mass)
        } else {
            scene.scatter(mut x, mut y, mut z, mut vx, mut vy, mut vz)
            fade = f32FromBits(u32(number(7)))
            for i in 0..count {
                vx[i] = vx[i] * fade
                vz[i] = vz[i] * fade
            }
        }
        for step in 0..steps {
            if arg(1) == "bodies" {
                particles.attract(x, y, z, mass, f32(0.0009765625), mut ax, mut ay, mut az)
                particles.advance(mut x, mut y, mut z, mut vx, mut vy, mut vz, ax, ay, az, f32(0.0078125))
            } else {
                particles.drift(mut x, mut y, mut z, mut vx, mut vy, mut vz,
                    wind, cross, f32(0.1), f32(9.8125), f32(16.0), f32(0.015625))
            }
            at = keep(x, mut out, at)
            at = keep(y, mut out, at)
            at = keep(z, mut out, at)
            at = keep(vx, mut out, at)
            at = keep(vy, mut out, at)
            at = keep(vz, mut out, at)
        }
        writeBlob(arg(4), freeze(out))?
    }
}
"""
UNEQUAL = """import particles
fn main() {
    x = u32s(4)
    y = u32s(4)
    vx = u32s(3)
    vy = u32s(4)
    particles.tumble(mut x, mut y, mut vx, mut vy, u32(0), u32(0), 1)
}
"""


def bits(value):
    return str(array.array("I", array.array("f", [value]).tobytes())[0])


class Particles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name)
        for name in ("particles.vel", "scene.vel", "main.vel"):
            shutil.copy(HERE / name, cls.work)
        (cls.work / "dump.vel").write_text(DUMP)
        (cls.work / "unequal.vel").write_text(UNEQUAL)
        subprocess.run(["clang", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", HERE / "oracle.c",
                        "-o", cls.work / "oracle"], check=True)
        cls.build("dump")
        cls.device = None
        cls.missing = ""

    @classmethod
    def build(cls, name, *flags, suffix=""):
        target = cls.work / (name + suffix)
        result = subprocess.run([ROOT / "vela", "build", cls.work / (name + ".vel"), *flags, "-o", target],
                                cwd=ROOT, env=environment(), capture_output=True, text=True, timeout=300)
        if result.returncode or not target.exists():
            raise AssertionError(f"build {name} {flags}: {result.stdout}{result.stderr}")
        return target

    def oracle(self, work, count, steps, *wind):
        path = self.work / "expected"
        line = subprocess.run([self.work / "oracle", work, str(count), str(steps), path, *map(str, wind)],
                              check=True, capture_output=True, text=True, timeout=120).stdout.split()
        return path.read_bytes(), int(line[0]), int(line[1])

    def dump(self, binary, work, count, steps, wind=(3.0, 1.25, 1.0), env=None):
        path = self.work / "actual"
        path.unlink(missing_ok=True)
        result = subprocess.run([binary, work, str(count), str(steps), path, *map(bits, wind)],
                                capture_output=True, text=True, timeout=120, env={**os.environ, **(env or {})})
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        return path.read_bytes(), result.stderr

    def same(self, work, count, actual, expected):
        """Name the step, array and index of the first difference."""
        if actual == expected:
            return
        a, b = array.array("I", actual), array.array("I", expected)
        self.assertEqual(len(a), len(b), f"{work} {count}: output length")
        wrong = [i for i in range(len(a)) if a[i] != b[i]]
        lanes = LANES[work]
        step, rest = divmod(wrong[0], count * len(lanes))
        lane, index = divmod(rest, count)
        self.fail(f"{work} with {count} particles: {len(wrong)} of {len(a)} words differ, first in step "
                  f"{step} at {lanes[lane]}[{index}]: {a[wrong[0]]:#010x}, expected {b[wrong[0]]:#010x}")

    def cases(self):
        for work, large, steps in SAMPLES:
            for count in (*COUNTS, large):
                yield work, count, steps

    def test_every_word_on_the_cpu(self):
        for work, count, steps in self.cases():
            with self.subTest(work=work, count=count):
                expected, _, _ = self.oracle(work, count, steps)
                actual, _ = self.dump(self.work / "dump", work, count, steps)
                self.same(work, count, actual, expected)

    def test_example_checksums(self):
        main = self.build("main")
        for work, count, steps in (("drift", 3001, 40), ("bodies", 257, 12), ("tumble", 3001, 40)):
            with self.subTest(work=work):
                _, sum_, _ = self.oracle(work, count, steps)
                result = subprocess.run([main, work, str(count), str(steps)], capture_output=True, text=True)
                self.assertEqual(result.stdout,
                                 f"{work} {count} particles {steps} steps checksum {sum_}\n")

    def test_pictures(self):
        main = self.build("main")
        path = self.work / "picture.ppm"
        header = b"P6\n1920 320\n255\n"
        for work, count, steps in (("drift", 5000, 21), ("bodies", 300, 7), ("bodies", 300, 0)):
            with self.subTest(work=work, steps=steps):
                plain = subprocess.run([main, work, str(count), str(steps)], check=True, capture_output=True).stdout
                drawn = subprocess.run([main, work, str(count), str(steps), path], check=True, capture_output=True).stdout
                self.assertEqual(plain, drawn, "drawing must not change the simulation")
                data = path.read_bytes()
                self.assertTrue(data.startswith(header))
                self.assertEqual(len(data), len(header) + 1920 * 320 * 3)
                for frame in range(6):
                    lit = sum(data[len(header) + (y * 1920 + frame * 320 + x) * 3 + 2] > 20 for y in range(320) for x in range(320))
                    self.assertGreater(lit, count / 3, f"frame {frame}")

    def run_readme(self, first, last):
        """Run some of the five commands in the guide and return what each one printed."""
        commands = re.search(r"```sh\n(\./vela run .*?)```", (HERE / "README.md").read_text(), re.S)[1].splitlines()
        self.assertEqual(len(commands), 5)
        printed = []
        for command in commands[first:last]:
            with self.subTest(command=command):
                result = subprocess.run(command, shell=True, cwd=ROOT, env=environment(),
                                        capture_output=True, text=True, timeout=300)
                self.assertEqual(result.returncode, 0, result.stderr[-2000:])
                printed.append(result.stdout)
        return printed

    def test_readme_commands(self):
        plain, flagged, _ = self.run_readme(0, 3)
        self.assertEqual(plain, flagged)

    @needs_device()
    def test_readme_commands_for_the_device(self):
        # 300 steps of 16,384 bodies would keep the CPU busy for minutes.
        self.run_readme(3, 5)

    def test_wind_prevents_subnormal_values(self):
        # 20,000 steps are more than five minutes of simulated time.
        for work, count, steps in (("drift", 200, 20000), ("bodies", 48, 2000)):
            with self.subTest(work=work):
                self.assertEqual(self.oracle(work, count, steps)[2], 0)

    def test_still_air_keeps_subnormal_bits(self):
        # Sideways speeds that have faded to about 1e-19 have subnormal squares,
        # and at 1e-39 the speeds are subnormal themselves.
        for fade in (1e-19, 1e-39):
            with self.subTest(fade=fade):
                air = (0.0, 0.0, fade)
                expected, _, tiny = self.oracle("drift", 300, 8, *air)
                self.assertGreater(tiny, 0)
                actual, _ = self.dump(self.work / "dump", "drift", 300, 8, air)
                self.same("drift", 300, actual, expected)

    def test_unequal_lengths_fail(self):
        result = subprocess.run([self.build("unequal")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("particle arrays differ in length", result.stderr)

    def test_benchmark_runs_the_same_loops(self):
        if not BENCH.exists():
            self.skipTest("no benchmark worker")
        for name in ("particles.vel", "scene.vel"):
            self.assertEqual((BENCH / name).read_text(), (HERE / name).read_text(), name)

    def test_every_word_without_the_device(self):
        binary = self.build("dump", "--with-gpu", suffix="-gpu")
        for work, count, steps in self.cases():
            with self.subTest(work=work, count=count):
                expected, _, _ = self.oracle(work, count, steps)
                actual, trace = self.dump(binary, work, count, steps, env={"VELA_GPU": "off", "VELA_GPU_TRACE": "1"})
                self.same(work, count, actual, expected)
                self.assertNotRegex(trace, r"(?m)^vela-gpu: (dispatch|batch) ")

    @needs_device()
    def test_every_word_on_the_device(self):
        binary = self.build("dump", "--with-gpu", suffix="-gpu")
        env = {"VELA_GPU": "require", "VELA_GPU_TRACE": "1"}
        for work, count, steps in self.cases():
            with self.subTest(work=work, count=count):
                expected, _, _ = self.oracle(work, count, steps)
                actual, trace = self.dump(binary, work, count, steps, env=env)
                self.same(work, count, actual, expected)
                for place in PLACES[work]:
                    lines = re.findall(rf"^vela-gpu: (?:dispatch|batch) .*\bplace={place}\b.*\bgpu_ns=([0-9]+)", trace, re.M)
                    if count:
                        self.assertEqual(len(lines), steps, f"{place}: {trace[-1500:]}")
                        self.assertTrue(all(map(int, lines)), "a completed command buffer has a duration")

        # A lost subnormal must send the step back to the CPU with intact inputs.
        for fade in (1e-19, 1e-39):
            with self.subTest(fade=fade):
                air = (0.0, 0.0, fade)
                expected, _, _ = self.oracle("drift", 300, 8, *air)
                actual, trace = self.dump(binary, "drift", 300, 8, air,
                                          env={"VELA_GPU": "force", "VELA_GPU_TRACE": "1"})
                self.same("drift", 300, actual, expected)
                self.assertEqual(len(re.findall(r"^vela-gpu: fallback .*place=particles_drift .*reason=fault code=4",
                                                trace, re.M)), 8, trace[-1500:])

    @needs_device()
    def test_step_loops_on_the_device(self):
        # main.vel reads nothing between steps, so each step loop is one batch.
        # `tumble` holds its step loop, the others call one or two functions per step.
        binary = self.build("main", "--with-gpu", suffix="-gpu")
        for work, count, place, loops in (("drift", 3001, "fall", 1), ("bodies", 257, "orbit", 2),
                                          ("tumble", 3001, "particles_tumble", 1)):
            for steps in (0, 1, 2, 3, 100):
                with self.subTest(work=work, steps=steps):
                    _, sum_, _ = self.oracle(work, count, steps)
                    result = subprocess.run([binary, work, str(count), str(steps)], capture_output=True, text=True,
                                            env={**os.environ, "VELA_GPU": "require", "VELA_GPU_TRACE": "1"})
                    self.assertEqual(result.stdout, f"{work} {count} particles {steps} steps checksum {sum_}\n",
                                     result.stderr[-1500:])
                    self.assertNotIn("vela-gpu: fallback", result.stderr)
                    batches = re.findall(r"^vela-gpu: batch place=(\S+) steps=(\d+) dispatches=(\d+) gpu_ns=[1-9]",
                                         result.stderr, re.M)
                    self.assertEqual(batches, [(place, str(steps), str(steps * loops))] if steps else [])


if __name__ == "__main__":
    unittest.main()
