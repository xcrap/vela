"""Run loops that combine values into variables on the device and compare them with the CPU.

    python3 -B packages/vela/bootstrap/gpu/combine_test.py

plan_test.py checks which of these loops the planner accepts. Here a thread
with a fault must never add to a result, and a failed dispatch must leave the
variables as they were, whatever other threads have already combined.
"""
import itertools
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from metal import environment, needs_device
import plan_test

ROOT = Path(__file__).resolve().parents[4]
# Around the widths of a SIMD group and a thread group. The bridge cuts a loop
# into pieces only while it does not know its speed, so the largest comes first.
SIZES = (300007, 0, 1, 2, 31, 32, 33, 64, 65, 1000, 4103)
STARTS = (0, 1, 12345678901, 2**32 - 1, 2**63, 2**64 - 1)
# What plan_test.py does not have: grids, all operations at once, and a loop
# of unknown length, which the bridge cuts into pieces.
MORE = {
    "pieces": ("t = start", "for i in 0..n { x = w[i] & 7\n while x > 0 { t = t + w[i] * x\n x = x - 1 } }", "t"),
    "before a continue": ("t = start", "for i in 0..n { t = t + w[i]\n if a[i] & u32(1) == u32(0) { continue }\n t = t + 5 }", "t"),
    "grid": ("t = start", "for y in 0..n / 50 { for x in 0..50 { t = t + w[y * 50 + x] * 3 } }", "t"),
    "grid with a row": ("t = start", "for y in 0..n / 50 { row = y * 50\n for x in 1..49 { if x == y { continue }\n t = t ^ w[row + x] } }", "t"),
    "eight": ("t = start\nc1 = 1\nc2 = ~0\nc3 = 0\nc4 = 9\nm1 = u32(5)\nm2 = ~0\nm3 = 0",
              "for i in 0..n { t = t + w[i]\n c1 = c1 - u64(a[i])\n c2 = c2 & w[i]\n c3 = c3 | w[i] & 1048561\n c4 = c4 ^ w[i]\n"
              " if a[i] > m1 { m1 = a[i] }\n if u64(a[i]) < m2 { m2 = u64(a[i]) }\n if w[i] >> 40 > m3 { m3 = w[i] >> 40 } }",
              "t ^ c1 * 3 ^ c2 * 5 ^ c3 * 7 ^ c4 * 9 ^ u64(m1) * 11 ^ m2 * 13 ^ m3 * 15"),
}
FILL = """fn fill(mut a: u32[], mut w: u64[]) {
    x = 88172645463325252
    i = 0
    while i < a.len {
        x = x ^ (x << 13)
        x = x ^ (x >> 7)
        x = x ^ (x << 17)
        w[i] = x
        a[i] = u32(x >> 30 & 4294967295)
        i = i + 1
    }
}
"""
# The element at argument 1 is spoiled in every second step.
SPOILED = FILL + """fn work(a: u32[], w: u64[], f: f32[], far: u64[], start: u64, mut out: u32[]) -> u64 {
    total = start
    count = 7
    least = ~0
    for i in 0..a.len {
        total = total + w[i]
        LOOP
        if u64(a[i]) < least { least = u64(a[i]) }
    }
    return total ^ count * 3 ^ least * 5
}
fn main() {
    given = scan.integer(arg(1), 0)
    at = u64(given.value)
    a = u32s(300007)
    w = array(a.len)
    f = f32s(a.len)
    far = array(a.len)
    out = u32s(a.len)
    fill(mut a, mut w)
    i = 0
    while i < a.len {
        f[i] = f32(f64(w[i] & 1023)) - f32(511.5)
        far[i] = w[i] % a.len
        i = i + 1
    }
    good = f[at]
    total = 1
    for step in 0..6 {
        f[at] = good
        far[at] = 0
        if step & 1 == 1 {
            SPOIL
        }
        total = work(a, w, f, far, total, mut out)
        print(total + u64(out[300006]))
    }
}
"""
FAULTS = (
    ("fault", "if f[i] + f32(1.0) > f32(2.0) { count = count + 1 }"),
    # The fault waits while the thread goes on to the next step.
    ("skipped", "x = f[i] + f32(1.0)\n if i & 1 == 0 { continue }\n if x > f32(2.0) { count = count + 1 }"),
    # The store tests only the faults of the threads that get there.
    ("skipped_store", "x = f[i] + f32(1.0)\n if i & 1 == 0 { continue }\n out[i] = f32Bits(x)\n count = count + 1"),
    ("nested", "x = f32(0.0)\n for j in 0..3 { x = x + f[i]\n if j == 1 { break } }\n if x > f32(2.0) { count = count + 1 }"),
)
TRAPS = (
    ("bounds", "count = count + w[far[i]]", "far[at] = a.len"),
    ("bounds_skipped", "x = w[far[i]]\n if i & 1 == 0 { continue }\n count = count + x", "far[at] = ~0"),
    ("bounds_store", "x = w[far[i]]\n if i & 1 == 0 { continue }\n out[i] = u32(x & 65535)\n count = count + x", "far[at] = a.len"),
    ("divisor", "count = count + w[i] / (far[i] + 1)", "far[at] = ~0"),
    ("narrow", "count = count + u64(u32(far[i]))", "far[at] = 4294967296"),
)
TRACE = re.compile(r"^vela-gpu: .*\n", re.M)


def forms():
    """A program that runs every loop at every size and from every start."""
    loops = {**plan_test.Reduction.LOOPS, **MORE}
    parameters, text, calls = plan_test.Reduction.PARAMETERS, [plan_test.Reduction.TOP, FILL], []
    for at, (before, loop, result) in enumerate(loops.values()):
        shown = result.replace("out[n / 2]", "out[0]")
        text.append(f"fn work{at}({parameters}) {{\n{before}\n{loop}\nprint({shown})\n}}")
        calls += [f"work{at}(a, w, f, n, 3, mut out, {start})" for start in STARTS]
    sizes = "\n".join(f"one({size})" for size in SIZES)
    text.append("fn one(n: u64) {\na = u32s(n)\nw = array(n)\nf = f32s(n)\nout = u32s(n + 1)\nfill(mut a, mut w)\n"
                + "\n".join(calls) + f"\n}}\nfn main() {{\n{sizes}\n}}\n")
    return "\n".join(text)


class Programs(unittest.TestCase):
    """Build a program twice and compare its runs. updates_test.py uses it too."""
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name)

    def build(self, name, source, **variables):
        """Return the ordinary and the flagged program."""
        path = self.work / f"{name}.vel"
        path.write_text(source)
        programs = []
        for flags in ([], ["--with-gpu"]):
            programs.append(self.work / f"{name}{len(flags)}")
            done = subprocess.run([ROOT / "vela", "build", path, *flags, "-o", programs[-1]], capture_output=True, text=True,
                                  env=environment(**variables), timeout=300)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return programs

    def run_one(self, program, *arguments, **variables):
        return subprocess.run([program, *map(str, arguments)], capture_output=True, text=True, timeout=120, env=environment(**variables))

    def same(self, programs, *arguments, **variables):
        """Compare the two programs and return the trace."""
        want = self.run_one(programs[0], *arguments)
        got = self.run_one(programs[1], *arguments, **{"VELA_GPU": "force", "VELA_GPU_TRACE": "1", **variables})
        ours, theirs = ((run.returncode, run.stdout, errors) for run, errors in ((got, TRACE.sub("", got.stderr)), (want, want.stderr)))
        if ours != theirs:
            # unittest would take minutes to show how thousands of lines differ.
            lines = itertools.zip_longest(*("\n".join(map(str, run)).split("\n") for run in (ours, theirs)))
            at, (one, other) = next((at, pair) for at, pair in enumerate(lines) if pair[0] != pair[1])
            self.fail(f"line {at} differs, where line 0 is the status: {one!r} != {other!r}\n{arguments} {variables}\n{got.stderr}")
        return got.stderr


@needs_device()
class Combined(Programs):
    def test_every_form(self):
        loops = {**plan_test.Reduction.LOOPS, **MORE}
        trace = self.same(self.build("forms", forms()))
        self.assertNotIn("reason=fault", trace)
        for at, name in enumerate(loops):
            # A grid of less than 50 elements has no rows.
            runs = sum(size >= (50 if "grid" in name else 1) for size in SIZES) * len(STARTS)
            with self.subTest(name):
                self.assertEqual(len(re.findall(rf"^vela-gpu: dispatch .* place=work{at} ", trace, re.M)), runs)
        self.assertRegex(trace, r"n=300007 .* pieces=([2-9]|\d\d)")

    def test_largest_value_is_not_an_empty_slot(self):
        # u64 minimum: ~0 says that no thread had a value, 2^32 - 1 is one.
        programs = self.build("edge", """fn least(a: u32[], only: u64, start: u64) {
    t = start
    for i in 0..a.len { if i % 97 == only { if u64(a[i]) < t { t = u64(a[i]) } } }
    print(t)
}
fn main() {
    a = u32s(5000)
    for i in 0..a.len { a[i] = u32(4294967295) }
    for k in 0..3 {
        least(a, 96 + k, ~0)
        least(a, 96 + k, 4294967296)
        least(a, 96 + k, 7)
    }
}
""")
        self.assertEqual(self.run_one(programs[0]).stdout.split()[:3], ["4294967295", "4294967295", "7"])
        self.assertEqual(len(re.findall(r"dispatch .* place=least ", self.same(programs))), 9)

    def spoiled(self, name, loop, spoil, **variables):
        return self.build(name, "import scan\n" + SPOILED.replace("LOOP", loop).replace("SPOIL", spoil), **variables)

    def test_fault_discards_what_others_combined(self):
        # A subnormal operand is a fault on the device and ordinary on the CPU.
        tiny = "f[at] = f32FromBits(u32(5))"
        for name, loop in FAULTS:
            programs = self.spoiled(name, loop, tiny)
            for at in (0, 1, 31, 32, 150000, 300006):
                with self.subTest(name=name, at=at):
                    trace = self.same(programs, at)
                    self.assertEqual(len(re.findall(r"^vela-gpu: dispatch .* place=work ", trace, re.M)), 3, trace)
                    self.assertEqual(len(re.findall(r"^vela-gpu: fallback .* place=work reason=fault code=4", trace, re.M)), 3, trace)

    def test_trap_ends_the_program_like_the_cpu(self):
        for name, loop, spoil in TRAPS:
            programs = self.spoiled(name, loop, spoil)
            for at in (0, 32, 300006):
                with self.subTest(name=name, at=at):
                    want = self.run_one(programs[0], at)
                    self.assertNotEqual(want.returncode, 0)
                    self.assertEqual(len(want.stdout.split()), 1)
                    self.assertIn("reason=fault", self.same(programs, at))

    def test_lost_device_leaves_the_variables_alone(self):
        programs = self.spoiled("lost", "if f[i] + f32(1.0) > f32(2.0) { count = count + 1 }", "f[at] = f32(9.0)", VELA_GPU_TEST="1")
        for point in ("library", "pipeline", "buffer", "encoder", "wrap", "copy", "command", "fault",
                      "pipeline:0", "encoder:0", "command:0", "command:1", "command:2", "fault:0", "fault:1"):
            with self.subTest(point):
                self.same(programs, 5, VELA_GPU_FAIL=point)
        # A failure after the device has combined values must really happen here.
        trace = self.same(programs, 5, VELA_GPU_FAIL="command:0")
        self.assertRegex(trace, r"fallback .* place=work ")


if __name__ == "__main__":
    unittest.main()
