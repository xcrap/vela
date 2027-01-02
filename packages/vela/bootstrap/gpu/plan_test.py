"""Check which loops the GPU planner selects, why it refuses others and how it rewrites a program.

    python3 -B packages/vela/bootstrap/gpu/plan_test.py

Nothing here needs a GPU except the last class, which compares the output of
a flagged build with that of an ordinary one.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import itertools
import platform
import random
import re
import subprocess
import sys
import tempfile
import unittest

from metal import environment, mac, uses_device

ROOT = Path(__file__).resolve().parents[4]
TOOLS = ROOT / ".build/darwin-arm64"
WRAPPER = re.compile(r"if (?:(?!if )[^\n])*?!vx_gpu_\d+\([^\n]*?\) \{ (?=for )")
LINE = re.compile(r"(\d+) (accepted|refused|inner) (vela_k\d+|-) (\w+):(\d+) (.+)")


def without_wrappers(text):
    """Undo everything but the added braces without trusting any offset."""
    tail = [m.start() for m in re.finditer(r"\nfn gpuSpan\d+\(a: u64, b: u64\)", text)]
    text = re.sub(r"\ngpuTotals\d+ = array\(\d+\)\n(gpuTotals\d+\[\d+\] = \S+\n)*", "", text[:tail[-1]])
    text = re.sub(r" \} else \{\n(.*\bgpuTotals\d+\[.*\n)+\}", " }", text)
    return WRAPPER.sub("", text)


def same_except_braces(new, old, count):
    """new is old with " }" added in count places."""
    i = j = 0
    while j < len(new):
        if i < len(old) and new[j] == old[i]:
            i, j = i + 1, j + 1
        elif new[j:j + 2] == " }":
            j, count = j + 2, count - 1
        elif new[j - 1:j + 1] == " }":
            # The comparison took the added space for one of the source.
            i, j, count = i - 1, j + 1, count - 1
        else:
            return False
    return i == len(old) and count == 0


class Plan:
    def __init__(self, path, source, rewritten, assembly, report):
        self.source, self.rewritten, self.assembly = source, rewritten, assembly
        self.path = path
        self.report = [LINE.fullmatch(line) for line in report.splitlines()]
        if None in self.report:
            raise AssertionError("unexpected report\n" + report)
        self.loops = [(m[4], m[2], m[6]) for m in self.report]
        self.kernels = sum(m[2] == "accepted" for m in self.report)
        for m in self.report:
            at, line = int(m[1]), int(m[5])
            if source[at:at + 4] != b"for " or source[:at].count(b"\n") + 1 != line:
                raise AssertionError(f"wrong place in {m[0]}")
            if (m[3] == "-") != (m[2] == "refused"):
                raise AssertionError(f"wrong kernel in {m[0]}")

    def records(self):
        """Flags, fixed_ns, operation_ns and table of each record. Versions with tables are the last ones."""
        text = self.assembly.decode()
        found = [tuple(map(int, record)) for record in re.findall(r"\.quad \d+, [12], (\d+)\n\s*\.quad (\d+), (\d+)\n\s*\.quad (\d+)\n", text)]
        ordinary = len(found) - len(re.findall(r'"vela_k\d+_table', text))
        first = [record for record in found[:ordinary] if record[3]]
        if [record[3] for record in first] != list(range(ordinary, len(found))) or found[ordinary:] != first:
            raise AssertionError(f"records that do not belong together: {found}")
        return found


def run_planner(work, source, *names):
    """Plan a flattened program in bytes. Like the compiler, the tool never replaces a file."""
    work = Path(tempfile.mkdtemp(dir=work))
    (work / "program.vel").write_bytes(source)
    outputs = [work / name for name in ("out.vel", "out.s", "out.report")]
    done = subprocess.run([TOOLS / "vela-gpu", work / "program.vel", *outputs, *names], capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise AssertionError(f"planner failed: {done.stdout}{done.stderr}")
    return Plan(outputs[0], source, outputs[0].read_bytes(), outputs[1].read_bytes(), outputs[2].read_text())


def compiles(path, mode):
    done = subprocess.run([TOOLS / "vela-core", "--darwin", mode, path], capture_output=True, text=True, timeout=120)
    return "" if done.returncode == 0 else done.stderr or "failed"


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "requires Apple Silicon")
class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "start.vel"
            path.write_text("fn main() {\n    a = u32s(100)\n    for i in 0..a.len { a[i] = u32(i) * u32(3) }\n}\n")
            subprocess.run([ROOT / "vela", "build", path, "--with-gpu"], check=True, capture_output=True, env=environment())

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()

    def bundle(self, source, **modules):
        for name, text in modules.items():
            (self.work / f"{name}.vel").write_bytes(text.encode())
        entry = self.work / "entry.vel"
        entry.write_bytes(source.encode())
        done = subprocess.run([TOOLS / "vela-bundle", "--hosted", ROOT, entry], capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def check(self, flat):
        """Plan a flattened program and test everything that always holds."""
        (self.work / "ordinary.vel").write_bytes(flat)
        self.assertEqual(compiles(self.work / "ordinary.vel", "--hosted"), "", "the test program is invalid")
        plan = run_planner(self.work, flat)
        if plan.kernels == 0:
            self.assertEqual(plan.rewritten, flat)
            self.assertEqual(plan.assembly, b"")
            return plan
        self.assertEqual(compiles(plan.path, "--gpu"), "", plan.rewritten.decode())
        kept = without_wrappers(plan.rewritten.decode())
        if not same_except_braces(kept, flat.decode(), plan.kernels):
            self.fail("the rewritten program lost or changed text\n" + kept[:2000])
        return plan

    def plan(self, source, **modules):
        return self.check(self.bundle(source, **modules))

    def body(self, loop, parameters="a: u32[], b: u32[], n: u64, k: u64, mut out: u32[]", before="", top=""):
        return self.plan(f"{top}\nfn work({parameters}) {{\n{before}\n{loop}\n}}\nfn main() {{ print(1) }}\n")


class Accepted(Case):
    def accepted(self, loop, dimensions="one dimension", kernels=1, **options):
        plan = self.body(loop, **options)
        self.assertEqual(plan.kernels, kernels, plan.loops)
        loops = [loop for loop in plan.loops if loop[0] == "work"]
        self.assertEqual(loops[0][1], "accepted", plan.loops)
        self.assertIn(dimensions, loops[0][2])
        text = plan.rewritten.decode()
        return WRAPPER.search(text)[0], plan

    def test_element_wise(self):
        call, _ = self.accepted("for i in 0..a.len { out[i] = a[i] * u32(3) + b[i] }")
        self.assertRegex(call, r"^if a\.len == 0 \|\| !vx_gpu_0\(.*, 0, a\.len, a, b, mut out\) \{ $")

    def test_ranges_and_offsets(self):
        for index in ("i", "i + k", "k + i", "i - k", "n - 1 - i", "i + k * 2 + n / 3", "(i) + (k << 2)"):
            with self.subTest(index=index):
                call, _ = self.accepted(f"for i in k..n {{ out[{index}] = a[i] * u32(3) }}")
                # Adding an invariant maps different indices to different ones.
                self.assertRegex(call, r"^if n <= k \|\| !vx_gpu_0\(")

    def test_strides_have_conditions(self):
        call, _ = self.accepted("for i in 0..n { out[i * k] = a[i] * u32(3) }")
        self.assertRegex(call, r"n == 0 \|\| k == 0 \|\| gpuTimes\d+\(n, k\) == ~0 \|\| !vx_gpu_0")
        call, _ = self.accepted("for i in 0..n { out[i * 4 + 3] = a[i] * u32(3) }")
        self.assertRegex(call, r"n == 0 \|\| gpuTimes\d+\(n, 4\) == ~0 \|\| !vx_gpu_0")
        call, _ = self.accepted("for i in 0..n { out[i << 2] = a[i] * u32(3) }")
        self.assertRegex(call, r"gpuTimes\d+\(n, 4\) == ~0")

    def test_two_dimensions(self):
        call, _ = self.accepted(
            "for y in 0..n { for x in 0..k { out[y * k + x] = a[x * n + y] + u32(1) } }", "two dimensions")
        self.assertRegex(call, r"n == 0 \|\| k == 0 \|\| gpuTimes\d+\(k, n\) == ~0 \|\| !vx_gpu_0\(.*, 0, n, 0, k, ")
        self.assertNotIn(">", call)

    def test_two_dimensions_with_row_locals(self):
        self.accepted("for y in 0..n {\n row = y * k\n for x in 0..k { at = row + x\n out[at] = a[at] + u32(1) }\n}", "two dimensions")

    def test_two_dimensions_inside_a_border(self):
        call, _ = self.accepted(
            "for y in 1..n - 1 { for x in 1..k - 1 { out[y * k + x] = a[y * k + x - 1] + u32(1) } }", "two dimensions")
        self.assertIn("(k - 1) > k ||", call)

    def test_two_dimensions_with_channels(self):
        call, _ = self.accepted(
            "for y in 0..n { for x in 0..k { out[(y * k + x) * 4 + 2] = a[y * k + x] + u32(1) } }", "two dimensions")
        self.assertRegex(call, r"gpuTimes\d+\(4, k\) > gpuTimes\d+\(4, k\)")

    def test_column_order(self):
        call, _ = self.accepted("for x in 0..k { for y in 0..n { out[y * k + x] = a[y * k + x] + u32(1) } }", "two dimensions")
        self.assertRegex(call, r"k == 0 \|\| n == 0 \|\| gpuTimes\d+\(k, n\) == ~0")

    def test_inner_sequential_loops(self):
        call, plan = self.accepted("""
for i in 0..out.len {
    sum = u32(0)
    for j in 0..n {
        if b[j] == u32(7) { continue }
        if b[j] > u32(1000) { break }
        sum = sum + a[i * n + j] * b[j]
    }
    while sum > u32(1000) { sum = sum / u32(3) }
    out[i] = sum
}""")
        self.assertEqual([loop[1] for loop in plan.loops], ["accepted", "inner"])
        # The estimate grows with the inner range.
        self.assertRegex(call, r"gpuWork\d+\(gpuTimes\d+\(out\.len, gpuPlus\d+\(\d+, gpuTimes\d+\(n, \d+\)\)\)\)")

    def test_conditional_stores_and_branches(self):
        self.accepted("""
for i in 0..n {
    value = a[i]
    if value > u32(9) { value = value - u32(9)
    } else if value == u32(0) { continue }
    if (value & u32(1)) == u32(0) { out[i] = value } else { out[i] = ~value }
}""")

    def test_store_then_load_at_the_same_index(self):
        self.accepted("for i in 0..n {\n out[i] = out[i] + a[i]\n at = i\n if out[at] > u32(5) { out[i] = u32(5) }\n}")

    def test_many_arrays(self):
        call, _ = self.accepted(
            "for i in 0..a.len { a[i] = a[i] * c[i]\n b[i] = b[i] + a[i]\n d[i] = f32(0.5) * c[i] }",
            parameters="mut a: f32[], mut b: f32[], c: f32[], mut d: f32[]")
        self.assertIn("mut a, c, mut b, mut d)", call)

    def test_loops_over_elements(self):
        for t in ("u8", "u32", "f32", "u64"):
            with self.subTest(t=t):
                one = {"u8": "1", "u64": "1", "u32": "u32(1)", "f32": "f32(1.0)"}[t]
                call, _ = self.accepted(f"for mut x in data {{ if x > {one} {{ x = x / k - {one} }} }}",
                                        parameters=f"mut data: {t}[], k: {t if t != 'u8' else 'u64'}")
                self.assertRegex(call, r"^if data\.len == 0 \|\| !vx_gpu_0\(gpuWork\d+\(gpuTimes\d+\(data\.len, \d+\)\), "
                                       r"0, data\.len, mut data, k\) \{ $")

    def test_every_element_type(self):
        _, plan = self.accepted(
            "for i in 0..n { bytes8[i] = words[i] & 255\n words[i] = bytes8[i] + u64(small[i])\n"
            " small[i] = u32(u64(s + 1) & 7)\n f[i] = f[i] * f32(f64(i)) + g }",
            parameters="mut bytes8: u8[], mut words: u64[], mut small: u32[], mut f: f32[], n: u64, s: i64, g: f32")
        self.assertIn("mut a3: u64[], mut a4: u8[], mut a5: u32[], a6: i64, mut a7: f32[], a8: f32) -> bool", plan.rewritten.decode())

    def test_functions(self):
        self.accepted("for i in 0..n { out[i] = mix(a[i], clamp(i, k)) }", top="""
fn clamp(x: u64, high: u64) -> u64 {
    if x > high { return high }
    return x
}
fn mix(x: u32, y: u64) -> u32 {
    value = x
    for i in 0..3 { value = value * u32(31) + u32(clamp(y, 255)) }
    return value
}""")

    def test_builtins_flags_and_continue(self):
        call, _ = self.accepted("""
for i in 0..a.len {
    if a[i] == u32(5) { continue }
    if on { a[i] = u32(popcount(u64(a[i]))) + f32Bits(f32FromBits(a[i]) * f[i]) }
    w[i] = u64(f64(f[i])) + u64(i64(f64(f[i])))
}""", parameters="mut a: u32[], f: f32[], on: bool, mut w: u64[]")
        self.assertIn("mut a, on, f, mut w)", call)

    def test_record_fields_and_constants(self):
        call, _ = self.accepted("for i in 0..box.size { out[i] = a[i] * box.gain + u32(bias) }",
                                parameters="box: Box, a: u32[], mut out: u32[]",
                                top="const bias = 12\nstruct Box { size: u64\n gain: u32 }")
        self.assertIn(", 0, box.size, a, box.gain, mut out)", call)

    def test_exact_f64_passes_through(self):
        self.accepted("for i in 0..out.len { out[i] = f32(f64(i)) * f32(-0.25) + sqrt(f32(f64(i64(i)))) }",
                      parameters="mut out: f32[]")


    def test_interleaved_stores(self):
        call, _ = self.accepted("for i in 0..n { at = k + i * 3\n out[at] = a[i] + u32(1)\n out[at + 1] = a[i]\n out[2 + at] = b[i] }")
        self.assertRegex(call, r"n == 0 \|\| gpuTimes\d+\(n, 3\) == ~0 \|\| !vx_gpu_0")
        call, _ = self.accepted("for i in 0..n { out[i * k + 2] = a[i] + u32(1)\n out[i * k] = a[i] }")
        self.assertRegex(call, r"k == 0 \|\| gpuTimes\d+\(n, k\) == ~0 \|\| k <= 2 \|\| !vx_gpu_0")
        call, _ = self.accepted("for y in 0..n { for x in 0..k { p = y * k + x\n out[p * 4] = a[p] + u32(1)\n out[(y * k + x) * 4 + 3] = a[p] } }",
                                "two dimensions")
        call, _ = self.accepted("for y in 0..n { for x in 0..9 { out[y * k + x * 2] = a[x] + u32(1)\n out[y * k + x * 2 + 1] = a[x] } }",
                                "two dimensions")
        self.assertIn("gpuTimes", call)
        # Rows of 9 pairs start at any distance from 18 on, also an odd one.
        self.assertNotIn("%", call)

    def test_loads_within_the_block(self):
        self.accepted("for i in 0..n { out[2 * i] = a[i] + u32(1)\n out[2 * i + 1] = out[2 * i] * out[1 + i + i - 0 * k] }")


class Work(Case):
    """The estimate in front of the call decides between the CPU and the device."""

    def factor(self, loop):
        plan = self.body(loop)
        self.assertEqual(plan.kernels, 1, plan.loops)
        text = re.sub(r"(gpu[A-Z][a-z]+)\d+", r"\1", plan.rewritten.decode())
        # The factor beside the range is the cost of one iteration.
        return int(re.search(r"gpuWork\(gpuTimes\((?:n|gpuTimes\(n, k\)), (\d+)\)\)", text)[1])

    def test_jumping_accesses_weigh_more(self):
        near = self.factor("for i in 0..n { out[i] = a[i] + u32(1) }")
        self.assertEqual(near, 3)
        for loop in ("for i in 0..n { out[i] = a[i * k] }", "for i in 0..n { out[i] = a[i * 9 + 1] }",
                     "for i in 0..n { out[i] = a[u64(b[i])] }", "for i in 0..n { p = u64(b[i]) & 255\n out[i] = a[p + 1] }",
                     "for i in 0..n { out[i << 4] = a[i] }", "for y in 0..n { for x in 0..k { out[y * k + x] = a[x * n + y] } }"):
            with self.subTest(loop=loop):
                self.assertGreaterEqual(self.factor(loop), near + 7)
        for loop in ("for i in 0..n { out[i] = a[k - i + 3] + a[k * 9] }", "for i in 0..n { out[i * 4 + 1] = a[i * 4 + 2] }",
                     "for y in 0..n { for x in 0..k { out[y * k + x] = a[y * k + x] } }"):
            with self.subTest(loop=loop):
                self.assertLess(self.factor(loop), 12)

    def test_inner_loop_decides(self):
        # The same element expression runs along a row or down a column.
        text = []
        for index in ("i * n + j", "j * n + i"):
            plan = self.body(f"for i in 0..n {{ s = u32(0)\n for j in 0..n {{ s = s + a[{index}] }}\n out[i] = s }}")
            text.append(int(re.search(r"gpuTimes\d+\(n, (\d+)\)", plan.rewritten.decode())[1]))
        self.assertGreaterEqual(text[1], text[0] + 7)

    def test_variable_that_the_body_changes(self):
        def step(update, start="i"):
            plan = self.body(f"for i in 0..n {{ t = {start}\n s = u32(0)\n for j in 0..k {{ s = s + a[t]\n {update} }}\n out[i] = s }}")
            self.assertEqual(plan.kernels, 1, plan.loops)
            return int(re.search(r"gpuTimes\d+\(k, (\d+)\)", plan.rewritten.decode())[1])
        near = step("t = t + 1")
        self.assertEqual(near, 4)
        for update in ("t = t - 1", "t = t + 8", "if j == 3 { t = t + 2 }"):
            with self.subTest(update):
                # The branch and its comparison are two operations.
                self.assertLessEqual(step(update), near + 2)
        for update in ("t = t + 9", "t = t + k", "t = t * 2", "t = 7 - t", "t = j * 2"):
            with self.subTest(update):
                self.assertGreaterEqual(step(update), near + 7)
        # A chain through memory pays for the jump of both loads.
        self.assertEqual(step("t = u64(a[t])"), 1 + 8 + 1 + 8 + 1)
        # Where it starts says nothing about its steps.
        self.assertEqual(step("t = t + 1", start="u64(b[i])"), near)

    def test_element_as_an_index(self):
        # a[u64(x)] jumps like a[u64(b[j])], and the length of b sets the steps.
        def step(element):
            plan = self.body(f"for i in 0..n {{ s = u32(0)\n for x in b {{ s = s + {element} }}\n out[i] = s }}")
            self.assertEqual(plan.kernels, 1, plan.loops)
            return int(re.search(r"gpuTimes\d+\(b.len, (\d+)\)", plan.rewritten.decode())[1])
        near = step("x")
        for element in ("a[u64(x)]", "a[u64(x) + 3]", "a[u64(x >> 4) % k]"):
            with self.subTest(element):
                self.assertGreaterEqual(step(element), near + 8)
        # The element stays the same in a loop inside.
        plan = self.body("for i in 0..n { s = u32(0)\n for x in b { for j in 0..k { s = s + a[u64(x) + j] } }\n out[i] = s }")
        self.assertRegex(plan.rewritten.decode(), r"gpuTimes\d+\(k, 5\)")

    def test_lookup_without_arithmetic(self):
        self.assertGreater(self.factor("for i in 0..n { out[i] = a[u64(b[i])] }"), 8)


class Weights(dict):
    """The times of weights.vel, as in Weights()["far()"]."""
    def __missing__(self, call):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.vel"
            (path.parent / "weights.vel").write_bytes((ROOT / "packages/vela/bootstrap/gpu/weights.vel").read_bytes())
            path.write_text(f"import weights\nfn main() {{ print(weights.{call}) }}\n")
            self[call] = int(subprocess.check_output([ROOT / "vela", "run", path], stderr=subprocess.DEVNULL, cwd=ROOT, env=environment()))
        return self[call]


TIME = Weights()


class Bounded(Case):
    """Flag 16 promises that a loop has no more operations than its estimate."""

    LIMIT = "fn limit(start: u64) -> u64 {\n x = start\n while x > 100 { x = x / 3 }\n return x\n}"
    SHORT = "fn short(start: u64) -> u64 {\n x = start\n for k in 0..9 { x = x * 3 + k }\n return x\n}"
    # 20,000 steps three times in a row are more than 1 << 40 operations.
    LONG = "fn long(start: u64) -> u64 {\n x = start\n for a in 0..20000 { for b in 0..20000 { for c in 0..20000 { x = x * 3 + c } } }\n return x\n}"

    def times(self, loop, **options):
        """Return flag 16, fixed_ns and operation_ns of each kernel."""
        plan = self.body(loop, **options)
        found = plan.records()[:plan.kernels]
        self.assertGreater(plan.kernels, 0, plan.loops)
        return [(flags & 16, fixed, rate) for flags, fixed, rate, _ in found]

    def flags(self, loop, **options):
        return [flag for flag, _, _ in self.times(loop, **options)]

    def test_known_work(self):
        for loop in (
            "for i in 0..n { out[i] = a[i] * u32(3) }",
            "for y in 0..n { for x in 0..k { out[y * k + x] = a[x] * u32(y) } }",
            "for i in 0..n { s = u32(0)\n for j in 0..k { s = s + a[j] }\n out[i] = s }",
            "for i in 0..n { s = u32(0)\n for j in k..n { if j == 9 { break }\n s = s + a[j] }\n out[i] = s }",
            "for i in 0..n { s = u32(0)\n for x in a { s = s * u32(3) + x }\n out[i] = s }",
            "for i in 0..n { if a[i] > u32(9) { out[i] = a[i] * u32(3) } else { out[i] = u32(1) } }",
            "for i in 0..n { out[i] = u32(short(i) & 255) }",
        ):
            with self.subTest(loop):
                self.assertEqual(self.flags(loop, top=self.SHORT), [16])
        # Every operation that runs once per step is in the factor.
        plan = self.body("for i in 0..n { s = u32(0)\n for j in 0..9 { if flag { s = s + a[j] } }\n out[i] = s }",
                         parameters="a: u32[], n: u64, flag: bool, mut out: u32[]")
        self.assertRegex(plan.rewritten.decode(), r"gpuTimes\d+\(n, 37\)")
        plan = self.body("for i in 0..n { s = u32(0)\n for j in 0..k * 2 + 1 { s = s + a[j] }\n out[i] = s }")
        self.assertRegex(plan.rewritten.decode(), r"gpuPlus\d+\(3, gpuTimes\d+\(\(\(k \* 2\) \+ 1\), 3\)\)")

    def test_unknown_work(self):
        for loop in (
            "for i in 0..n { x = a[i]\n while x > u32(9) { x = x / u32(3) }\n out[i] = x }",
            "for i in 0..n { s = u32(0)\n for j in 0..u64(b[i]) { s = s + a[j] }\n out[i] = s }",
            "for i in 0..n { s = u32(0)\n end = u64(b[i])\n for j in 0..end { s = s + a[j] }\n out[i] = s }",
            "for i in 0..n { s = u32(0)\n for j in 0..i { s = s + a[j] }\n out[i] = s }",
            "for i in 0..n { s = u32(0)\n for j in i..n { s = s + a[j] }\n out[i] = s }",
            "for y in 0..n { for x in 0..k { s = u32(0)\n for j in 0..x { s = s + a[j] }\n out[y * k + x] = s } }",
            "for i in 0..n { out[i] = u32(limit(i)) }",
            "for i in 0..n { if i == 9 { out[i] = u32(limit(i)) } else { out[i] = a[i] * u32(3) } }",
            # Known, but at its limit.
            "for i in 0..n { out[i] = u32(long(i) & 255) }",
            "for i in 0..n { s = u32(0)\n for p in 0..3000000 { for q in 0..3000000 { s = s + a[q & 7] } }\n out[i] = s }",
            "for i in 0..n { s = u32(0)\n for j in 0..k { for p in 0..3000000 { for q in 0..3000000 { s = s + a[q & 7] } } }\n out[i] = s }",
        ):
            with self.subTest(loop):
                self.assertEqual(self.flags(loop, top=self.LIMIT + "\n" + self.LONG), [0])

    def test_division(self):
        # A slow operation takes long, but it is still one operation.
        half = "const page = 4096\nfn half(x: u64) -> u64 { return x / 2 }\nfn part(x: u64, y: u64) -> u64 { return x / y }\nfn outer(x: u64) -> u64 { return part(x, 3) }"
        wide = "a: u32[], b: u32[], w: u64[], z: i64, n: u64, k: u64, mut out: u32[], mut sums: u64[]"
        slow, quick = TIME["division(1, 0, true)"], TIME["division(24, 0, false)"]
        for least, most, loops in (
            (slow, slow + 500, ("sums[i] = w[i] / k", "sums[i] = w[i] % k", "sums[i] = 7 / (w[i] | 1)", "sums[i] = u64(i64(w[i]) / z)",
                "sums[i] = w[i] / 3", "sums[i] = w[i] % 1000003", "sums[i] = u64(i64(w[i]) / 3)", "m = 7\n sums[i] = w[i] / m",
                # The shader makes no shift of these, nor of a divisor with a name.
                "sums[i] = u64(z / -2)", "sums[i] = u64(z % -256)", "sums[i] = u64(z / i64(9223372036854775808))", "m = 4096\n sums[i] = w[i] / m",
                "sums[i] = part(w[i], 8)", "m = i64(4096)\n sums[i] = u64(z / m)",
                "sums[i] = w[i] / 18446744073709551615", "sums[i] = part(w[i], 3)", "sums[i] = outer(w[i])",
                "if i == 9 { sums[i] = w[i] / k } else { sums[i] = 1 }", "sums[i] = w[i] / (k & 7 | 8)")),
            (0, 300, ("sums[i] = w[i] / 8", "sums[i] = w[i] % 65536", "sums[i] = w[i] / 1", "sums[i] = half(w[i])", "sums[i] = w[i] / page")),
            (TIME["division(2, 256, false)"], 500, ("sums[i] = u64(i64(w[i]) / 256)", "sums[i] = u64(i64(w[i]) % 2)", "sums[i] = u64(i64(w[i]) / i64(4096))", "sums[i] = u64(z / i64(page))")),
            (quick, quick + 200, ("out[i] = a[i] / u32(k & 255 | 256)", "out[i] = a[i] % b[i]")),
            (TIME["division(24, 7, false)"], quick + 100, ("out[i] = a[i] / u32(7)", "out[i] = a[i] % u32(1000003)")),
            (2 * slow, 2 * slow + 500, ("sums[i] = w[i] / k + w[i] / 3", "sums[i] = part(part(w[i], 7), k | 1)")),
        ):
            for body in loops:
                with self.subTest(body):
                    # Without an inner loop the time is always known and small.
                    (flag, fixed, rate), = self.times(f"for i in 0..n {{ {body} }}", top=half, parameters=wide)
                    self.assertEqual((flag, rate), (16, 0))
                    self.assertGreaterEqual(fixed, least)
                    self.assertLess(fixed, most)

    def longest(self, loop, n, k, **options):
        """What the two numbers allow for one of n iterations, each array with 100 elements."""
        (_, fixed, rate), = self.times(loop, **options)
        source = re.sub(r"(gpu[A-Z][a-z]+)\d+", r"\1", self.body(loop, **options).rewritten.decode())
        work = re.search(r"!vx_gpu_0\((.*?), 0, n, ", source)[1].replace("a.len", "100").replace("w.len", "100")
        names = {"gpuWork": int, "gpuTimes": int.__mul__, "gpuPlus": int.__add__}
        return [fixed + eval(work, {"n": x, "k": y, **names}) / x * rate for x, y in zip(n, k)]

    def test_conversion(self):
        """From 64 bits to f32 the device rounds in several steps, unless a u64 is certain to be below 2^53."""
        parameters = "a: u32[], w: u64[], z: i64, n: u64, k: u64, mut out: f32[]"
        few, many, short = TIME["conversion(1, 3, false)"], TIME["conversion(1, 3, true)"], TIME["conversion(24, 3, false)"]
        self.assertGreater(few, 2 * short)
        for large in ("false", "true"): self.assertGreater(TIME[f"conversion(2, 3, {large})"], TIME[f"conversion(1, 3, {large})"])
        for value, slow in (("w[i]", True), ("i", True), ("w[i] + 1", True), ("w[i] >> 10", True), ("w[i] & k", True), ("u64(a[i]) * w[i]", True),
                            ("w[i] >> 11", False), ("w[i] & 1048575", False), ("w[i] % 1000", False), ("u64(a[i])", False), ("i64(w[i])", True), ("z", True)):
            with self.subTest(value):
                (_, fixed, _), = self.times(f"for i in 0..n {{ out[i] = f32(f64({value})) }}", parameters=parameters)
                one, = self.times(f"for i in 0..n {{ v = {value}\n out[i] = f32(f64(v)) }}", parameters=parameters)
                self.assertEqual(one[1], fixed)
                # The load takes up to 128 and the store 50. The remainder is a
                # slow operation itself.
                if slow: self.assertGreaterEqual(fixed, few)
                elif "%" not in value: self.assertLess(fixed, 128 + 50 + short + 60)
                line = f"out[i] = f32(f64({value}))\n " * 60
                (_, fixed, _), = self.times(f"for i in 0..n {{ {line} }}", parameters=parameters)
                if slow: self.assertGreaterEqual(fixed, 60 * many)
        # The same inside a function, which cannot know its argument.
        top = "fn real(x: u64) -> f32 { return f32(f64(x)) }"
        (_, fixed, _), = self.times("for i in 0..n { out[i] = real(w[i] & 7) }", top=top, parameters=parameters)
        self.assertGreaterEqual(fixed, few)

    def test_longest_iteration(self):
        """No iteration takes longer than the two numbers say, and where the
        text promises it they are exact. The times here are worked out by hand."""
        far, turn = TIME["far()"], TIME["turn()"]
        near, add = TIME["near(4, false)"], TIME["simple(24, false)"]
        row = turn + near + add
        # A body with a jump or a division of 64 bits is always a large one.
        lookup = turn + TIME["conversion(24, 1, true)"] + TIME["near(4, true)"] + far + TIME["simple(24, true)"]
        divided = TIME["division(1, 3, true)"] + TIME["simple(1, true)"] + TIME["conversion(1, 24, true)"] + TIME["near(8, true)"] + TIME["simple(24, true)"]
        parameters = "a: u32[], b: u32[], w: u64[], n: u64, k: u64, mut out: u32[]"
        sizes = list(itertools.product((1, 1000, 1000000), repeat=2))
        for body, real, exact in (
            ("s = a[i] + b[i]", lambda n, k: 2 * near + add, True),
            ("for j in 0..k { s = s + a[j] }", lambda n, k: far + k * row, True),
            ("for j in 0..k { s = s + a[u64(b[j])] }", lambda n, k: far + k * lookup, True),
            ("for x in a { s = s + x }", lambda n, k: far + 100 * row, True),
            ("for j in 0..k { s = s + a[j] }\n for j in 0..n { s = s + b[j] }", lambda n, k: 2 * far + (k + n) * row, True),
            ("for j in 0..k { for m in 0..n { s = s + a[m] } }", lambda n, k: k * (turn + far + n * row), False),
            ("for j in 0..k { s = s + a[j] }\n for j in 0..n { s = s + a[u64(b[j])] }", lambda n, k: 2 * far + k * row + n * lookup, False),
            # A fixed number of steps keeps the division out of the rate.
            ("for j in 0..9 { s = s + u32(w[j] / 3 & 7)\n for m in 0..n { s = s + a[m] } }", lambda n, k: far + 9 * (turn + divided + far + n * row), True),
            ("for j in 0..k { s = s + u32(w[j] / 3 & 7)\n for m in 0..n { s = s + a[m] } }", lambda n, k: far + k * (turn + divided + far + n * row), False),
        ):
            loop = f"for i in 0..n {{ s = u32(0)\n {body}\n out[i] = s }}"
            self.assertEqual(self.flags(loop, parameters=parameters), [16])
            for (n, k), bound in zip(sizes, self.longest(loop, *zip(*sizes), parameters=parameters)):
                with self.subTest(body, n=n, k=k):
                    self.assertGreaterEqual(bound, real(n, k) + near)
                    # One operation more per turn is the rounding of the rate.
                    if exact: self.assertLess(bound, real(n, k) * 1.25 + 400)

    ANYWHERE = "a: u32[], w: u64[], n: u64, k: u64, mut out: u32[], mut moved: u64[]"

    def test_inner_loops_that_start_anywhere(self):
        """The first load of an inner loop jumps, even if the next ones are neighbors."""
        far, row = TIME["far()"], TIME["near(4, false)"]
        one, = self.longest("for i in 0..n { s = u32(0)\n for j in 0..k * 2 { s = s + a[j] }\n out[i] = s }", [1000], [1000], parameters=self.ANYWHERE)
        self.assertLess(one, 1000 * far / 4)
        place = "fn place(p: u64) -> u64 { return p * 2654435761 }"
        few = "for j in 0..2 { s = s + a[q + j] }"
        for body, entries in (
            (f"for p in 0..k {{ q = (p * 2654435761) % n\n {few} }}", 1000),
            (f"for p in 0..k {{ q = w[p]\n {few} }}", 1000),
            (f"for p in 0..k {{ q = place(p) % n\n {few} }}", 1000),
            (f"for p in 0..k {{ q = p * k\n {few} }}", 1000),
            (f"for q in w {{ {few} }}", 100),
            ("for p in 0..k { for j in w[p]..w[p] + 2 { s = s + a[j] } }", 1000),
            ("for p in 0..k { q = w[p]\n for x in 0..2 { s = s + a[q]\n q = q + 1 } }", 1000),
            ("for p in 0..k { q = w[p]\n e = q + 2\n while q < e { s = s + a[q]\n q = q + 1 } }", 1000),
            (f"q = i\n m = 0\n while m < k {{ q = (q * 69069) % n\n {few}\n m = m + 1 }}", 16),
            (f"for p in 0..k {{ for r in 0..k {{ q = (p * 7919 + r * 104729) % n\n {few} }} }}", 1000000),
            (f"for p in 0..k {{ for r in 0..3 {{ q = w[p * 3 + r]\n {few} }} }}", 3000),
            (f"for p in 0..k {{ q = w[p]\n if q > 7 {{ {few} }} else {{ for j in 0..3 {{ s = s + a[j] }} }} }}", 1000),
        ):
            with self.subTest(body):
                bound, = self.longest(f"for i in 0..n {{ s = u32(0)\n {body}\n out[i] = s }}", [1000], [1000], parameters=self.ANYWHERE, top=place)
                self.assertGreaterEqual(bound, entries * (far + 2 * row))

    def test_steps_between_loads(self):
        far = TIME["far()"]
        for body in ("s = s + a[j * 512]", "s = s + a[j * 8 * 8 * 8]", "s = s + a[j << 3 << 3]", "t = 8\n s = s + a[j * t * t]", "s = s + a[j * k]",
                     "s = s + a[j * 8 + j * 8 + j * 8 + j * 8]", "q = j * 8\n r = q + q\n s = s + a[r + r]", "s = s + a[j * j]", "s = s + a[n / (j + 1)]",
                     "s = s + a[w[j]]", "s = s + a[w[3] + w[j & 1]]", "s = s + a[p]\n p = p + 8\n p = p + 24", "s = s + a[p]\n if s > u32(9) { p = p + 100 }",
                     "s = s + a[p]\n for m in 0..100 { p = p + 1 }", "s = s + a[p]\n while p & 63 != 0 { p = p + 1 }\n p = p + 1",
                     "s = s + a[p]\n p = w[p]", "s = s + a[p]\n p = p * 3", "s = s + a[p]\n p = j * 99", "s = s + a[p]\n p = n - p",
                     "q = w[j]\n s = s + a[q]\n q = q + 1\n s = s + a[q]", "s = s + a[moved[i]]\n moved[i] = moved[i] * 69069 % n"):
            with self.subTest(body):
                bound, = self.longest(f"for i in 0..n {{ s = u32(0)\n p = i\n for j in 0..k {{ {body} }}\n out[i] = s }}", [1000], [1000], parameters=self.ANYWHERE)
                self.assertGreaterEqual(bound, 1000 * far)
        for body in ("s = s + a[j]", "s = s + a[i * k + j]", "s = s + a[j + 7]", "s = s + a[k - 1 - j]", "s = s + a[j & 63]", "s = s + a[j ^ 5]", "s = s + a[j >> 3]",
                     "t = j + 1\n s = s + a[t]", "s = s + a[p]\n p = p + 1", "s = s + a[p]\n if s > u32(9) { p = p - 1 }", "s = s + a[w[i]]", "s = s + a[j * 2]"):
            with self.subTest(body):
                bound, = self.longest(f"for i in 0..n {{ s = u32(0)\n p = i\n for j in 0..k {{ {body} }}\n out[i] = s }}", [1000], [1000], parameters=self.ANYWHERE)
                self.assertLess(bound, 1000 * far / 4)
        # Between, the time follows the bytes of a step and not its elements.
        for array, index, least in (("a", "j * 2", 120), ("a", "j * 4", 250), ("a", "j * 8", 500), ("w", "j", 120), ("w", "j * 2", 240), ("w", "j * 4", 370),
                                    ("w", "j * 6", 580), ("w", "j * 8", 860), ("a", "j * 16", 900), ("w", "j * 2 + j * 2", 370)):
            with self.subTest(array, index=index):
                bound, = self.longest(f"for i in 0..n {{ s = u32(0)\n for j in 0..k {{ s = s + u32({array}[{index}] & 7) }}\n out[i] = s }}".replace("& 7", "& u32(7)" if array == "a" else "& 7"),
                                      [1000], [1000], parameters=self.ANYWHERE)
                self.assertGreaterEqual(bound, 1000 * least)
        for large in ("false", "true"):
            times = [TIME[f"near({bytes}, {large})"] for bytes in (0, 1, 4, 8, 16, 32, 63, 64, 4096)]
            self.assertEqual(times, sorted(times))
            self.assertEqual(times[-2:], [far, far])

    def test_large_body(self):
        """Nearly every operation takes longer in a large body."""
        parameters = "f: f32[], g: f32[], n: u64, k: u64, mut out: f32[]"
        small, large, limit = TIME["product(25, false)"], TIME["product(25, true)"], TIME["small()"]
        few, many = limit // small * 3 // 4, limit // small + 1
        chain = lambda count: "x = f[i]\n " + "\n ".join(["x = x * g[i] * x"] * (count // 2))
        fixed = lambda body, **options: self.times(f"for i in 0..n {{ {body}\n out[i] = x }}", parameters=parameters, **options)[0]
        self.assertLess(fixed(chain(few // 2))[1], limit)
        self.assertGreaterEqual(fixed(chain(2 * many))[1], 2 * many * large)
        # The compiler may turn a loop with few steps into copies of its body,
        # and a call into the statements of the function.
        self.assertGreaterEqual(fixed(f"x = f[i]\n for j in 0..{2 * many} {{ x = x * x }}")[1], 2 * many * large)
        power = "fn power(y: f32) -> f32 {\n x = y\n " + "\n ".join(["x = x * x"] * many) + "\n return x\n}"
        self.assertGreaterEqual(fixed("x = power(f[i])", top=power)[1], many * large)
        # A large loop leaves the body around it small, and the other way round.
        body = lambda inner, outer: f"x = f[i]\n for j in 0..k {{ {inner} }}\n {outer}"
        line = "\n ".join(["x = x * x"] * many)
        one = "x = x * x"
        _, before, quick = fixed(body(one, one))
        _, after, slow = fixed(body(line, one))
        self.assertEqual(before, after)
        # Each turn has one operation more than its products.
        self.assertGreaterEqual(slow * (many + 1), many * large)
        self.assertLess(quick * 2, small + TIME["turn()"] + 2)
        self.assertEqual(fixed(body(one, line))[2], quick)

    def test_range_that_depends_on_the_iteration(self):
        # Work divided by iterations would be an average here. So such a range
        # has no known length, and each thread pays for its own steps.
        for body in ("for j in 0..i { s = s + a[j] }", "for j in i..n { s = s + a[j] }", "for j in 0..n - i { s = s + a[j] }",
                     "for j in 0..i * i { s = s + a[j & 7] }", "m = i / 2\n for j in 0..m { s = s + a[j] }",
                     "for j in 0..i { for m in 0..j { s = s + a[m] } }", "for j in 0..i { for m in 0..i { s = s + a[m] } }",
                     "for j in 0..k { for m in 0..j { s = s + a[m] } }", "for j in 0..i { for m in 0..k { s = s + a[m] } }"):
            for head, index in (("for i in 0..n", "i"), ("for i in 0..1000", "i")):
                with self.subTest(body, head=head):
                    self.assertEqual(self.flags(f"{head} {{ s = u32(0)\n {body}\n out[{index}] = s }}"), [0])
        for body in ("for j in 0..x { s = s + a[j] }", "for j in 0..y { s = s + a[j] }", "for j in 0..x { for m in 0..y { s = s + a[m] } }"):
            with self.subTest(body):
                self.assertEqual(self.flags(f"for y in 0..n {{ for x in 0..k {{ s = u32(0)\n {body}\n out[y * k + x] = s }} }}"), [0])

    def test_threads_that_meet(self):
        shared, parameters = TIME["update(24)"], "a: u32[], w: u64[], n: u64, k: u64, mut out: u32[], mut wide: u64[]"
        for body, least in (
            ("out[w[i] % 7] = out[w[i] % 7] + u32(1)", TIME["division(1, 7, true)"] + shared),
            ("out[k] = out[k] + a[i]\n out[i & 7] = out[i & 7] - u32(1)", 2 * shared),
            ("wide[i & 7] = wide[i & 7] ^ w[i]", TIME["update(1)"]),
            ("total = total + w[i]", TIME["combination()"]),
            ("total = total + w[i]\n if a[i] > most { most = a[i] }", 2 * TIME["combination()"]),
        ):
            with self.subTest(body):
                (flag, fixed, rate), = self.times(f"total = 0\n most = u32(0)\n for i in 0..n {{ {body} }}\n print(total)\n print(most)", parameters=parameters)
                self.assertEqual((flag, rate), (16, 0))
                self.assertGreater(fixed, least)
                self.assertLess(fixed, least + 400)
        (flag, _, rate), = self.times("for i in 0..n { for j in 0..k { out[j] = out[j] + a[i] }\n out[0] = out[0] + u32(1) }", parameters=parameters)
        self.assertEqual(flag, 16)
        self.assertGreaterEqual(rate, shared // 6)

    def test_same_budget_as_the_bridge(self):
        header = (ROOT / "tools/darwin/gpu/vela_gpu.h").read_text()
        self.assertEqual(int(re.search(r"VELA_GPU_THREAD_NS = (\d+)", header)[1]), TIME["budget()"])

    def test_time_at_its_limit(self):
        # Neither sums nor products wrap to a small time.
        most = TIME["limit()"]
        for body in ("for p in 0..4294967295 { for q in 0..4294967295 { s = s + a[q & 7] } }",
                     "for p in 0..4294967295 { for q in 0..4294967295 { for r in 0..4294967295 { s = s + a[u64(b[r & 7])] } } }",
                     "for p in 0..999999999999999999 { s = s + a[p & 7] }\n for p in 0..999999999999999999 { s = s + a[p & 7] }"):
            with self.subTest(body):
                (_, fixed, rate), = self.times(f"for i in 0..n {{ s = u32(0)\n {body}\n out[i] = s }}")
                self.assertEqual((fixed, rate), (most, 0))
        (flag, fixed, rate), = self.times("for i in 0..n { s = u32(0)\n for j in 0..k { for p in 0..4294967295 { for q in 0..4294967295 { s = s + a[q & 7] } } }\n out[i] = s }")
        self.assertEqual((flag, rate), (0, most))
        # The estimate has a longer number as text, which saturates in the program.
        (_, _, rate), = self.times("for i in 0..n { s = u32(0)\n for p in 0..18446744073709551615 { s = s + a[p & 7] }\n out[i] = s }")
        self.assertGreater(rate, 0)
        self.assertEqual(self.times("for i in 0..n { out[i] = u32(long(i) & 255) }", top=self.LONG)[0][1], most)

    @uses_device
    def test_lengths_that_wrap(self):
        # Each loop ends after a few steps, which the estimate cannot know. A
        # product of 2^32 and 2^32 that wrapped would be zero and look harmless.
        source = self.work / "lengths.vel"
        source.write_text("""
fn work(m: u64, a: u32[], mut out: u32[]) {
    for i in 0..out.len {
        s = u32(0)
        for j in 0..m {
            if j == 2 { break }
            for p in 0..m {
                if p == 3 { break }
                s = s * u32(3) + a[i] + u32(p)
            }
        }
        out[i] = s
    }
}
fn main() {
    a = u32s(3000)
    for i in 0..a.len { a[i] = u32(i * 7) }
    out = u32s(3000)
    m = 2147483648
    for turn in 0..34 {
        work(m - 1, a, mut out)
        work(m, a, mut out)
        work(m + 1, a, mut out)
        if m < 1 << 63 { m = m * 2 }
    }
    print(out[2999])
}
""")
        outputs = []
        for name, flags in (("plain", []), ("device", ["--with-gpu"])):
            subprocess.run([ROOT / "vela", "build", source, *flags, "-o", self.work / name], check=True, capture_output=True, env=environment())
            outputs.append(subprocess.run([self.work / name], capture_output=True, text=True, timeout=60, env=environment(VELA_GPU_TRACE="1")))
        plain, device = outputs
        self.assertEqual((device.stdout, device.returncode), (plain.stdout, 0))
        self.assertIn("place=work reason=cost code=0 detail=long_iterations", device.stderr)
        # All 102 calls and the loop in main.
        self.assertRegex(device.stderr, r"dispatches=0 fallbacks=103\b")

    def test_shared_function(self):
        # The cost of a function is remembered, and so is whether it is known.
        for name, want in (("limit", 0), ("short", 16), ("outer", 0), ("long", 0)):
            top = "\n".join((self.LIMIT, self.SHORT, self.LONG, "fn outer(x: u64) -> u64 { return limit(x) + 1 }"))
            loop = f"for i in 0..n {{ out[i] = u32({name}(i) & 255) }}"
            with self.subTest(name):
                self.assertEqual(self.flags(f"{loop}\n for i in 0..n {{ out[i] = a[i] * u32(5) }}\n {loop}", top=top), [want, 16, want])
        # A caller with unknown work does not make its other functions unknown.
        mixed = "for i in 0..n { x = i\n while x > 9 { x = x / 3 }\n out[i] = u32(short(x) & 255) }"
        self.assertEqual(self.flags(f"{mixed}\n for i in 0..n {{ out[i] = u32(short(i) & 255) }}", top=self.SHORT), [0, 16])


class Linear(Case):
    """The planner marks a kernel whose only inner loop the optimizer shortens.

    Both must read a loop in the same way. So this compares the mark with the
    code that the optimizer writes for the CPU loop of the same program. It
    fails as soon as affine.vel accepts something else or takes another number
    of turns at once. Loops without a mark run as they did before there were
    any, and those in MISSED are the known ones that should have one.
    """

    YES = ("t = t * 6364136223846793005 + p", "t = K * t + p", "t = (t) * 5 + p", "t = (t + p) * 5", "t = t * 3\n u = u + t",
           "t = t + u\n u = u + p\n p = p * 7", "s = s * 3 + h", "q = t * 3\n t = q + 1", "t = t * 65536 + 4294967296",
           "t = 4 * 5 + t", "t = u64(t) * 3 + p", "t = u64(s) * 3 + 1", "t = u64(c) + t", "t = p", "t = 5", "t = t" + 9 * " + 1")
    NO = ("t = t * K + p", "t = t * 5 + (p)", "t = t * 5 + j", "t = t * 5 + u64(p)", "t = t * 5 + u64(c)", "t = u64(c + c) + t", "t = t * p", "t = p + t * 3", "t = t ^ 5", "t = (t << 3) + p",
          "t = t + u\n u = u + p\n p = p * 7\n s = s + h", "t = t * 3 + 1\n if t > 5 { t = 3 }", "t = t * 3 + 1\n continue",
          "t = t" + 10 * " + 1", "t = t * 6364136223846793005 + 6364136223846793005\n u = u * 6364136223846793005 + 1")
    MISSED = ("t = u64(u32(9)) + t", "t = three(p) + t", "for k in 0..m { t = t * 3 + 1 }")

    def mark(self, flags):
        """Operations in a turn and outside of the loop, where the bridge looks for them."""
        header = (ROOT / "tools/darwin/gpu/vela_gpu.h").read_text()
        turn, outside = (int(re.search(rf"VELA_GPU_{name}_SHIFT = (\d+)", header)[1]) for name in ("TURN", "OUTSIDE"))
        self.assertEqual(flags & 0xff & ~49, 0, "a flag that the planner does not use here")
        return flags >> turn & 255, flags >> outside

    def compare(self, loops):
        """The marks of loops and the numbers of turns in their CPU code."""
        text = "const K = 6364136223846793005\nfn three(a: u64) -> u64 { return a * 3 }\n"
        text += "fn long(a: u64) -> u64 {\nx = a\nfor k in 0..40000 { x = x / 3 + k }\nreturn x\n}\n"
        for i, loop in enumerate(loops):
            text += (f"fn body{i}(mut x: u64[], m: u64, h: i64, c: u32) {{\nfor i in 0..x.len {{\np = x[i]\nt = p\nu = p + 1\ns = i64(p)\n"
                     f"{loop}\nx[i] = t + u + u64(s)\n}}\n}}\n")
        plan = self.plan(text + "fn main() { print(1) }\n")
        self.assertEqual(plan.kernels, len(loops), plan.loops)
        marks = [self.mark(flags) for flags, _, _, _ in plan.records()[:plan.kernels]]
        base = subprocess.run([TOOLS / "vela-core", "--darwin", "--gpu", plan.path], capture_output=True, check=True, timeout=120)
        (plan.path.parent / "base.s").write_bytes(base.stdout)
        done = subprocess.run([TOOLS / "vela-optimize", plan.path.parent / "base.s"], capture_output=True, text=True, check=True, timeout=120)
        parts = re.split(r"(?m)^user_\d+_body(\d+):$", done.stdout)
        turns = {int(i): re.findall(r"cmp x2, #(\d+)\nb\.lo \.Lscalar", code) for i, code in zip(parts[1::2], parts[2::2])}
        self.assertEqual(len(turns), len(loops))
        return [(marks[i], turns[i]) for i in range(len(loops))]

    def same(self, bodies):
        bridge = (ROOT / "tools/darwin/gpu/bridge.m").read_text()
        once = re.search(r"TURNS_AT_ONCE = (\d+);", bridge)[1]
        found = self.compare([f"for j in 0..m {{ {body} }}" for body in bodies])
        for body, ((turn, _), code) in zip(bodies, found):
            with self.subTest(body):
                self.assertEqual(code, [once] if turn else [])
        return [turn != 0 for (turn, _), _ in found]

    def test_chosen_loops(self):
        self.assertEqual(self.same(self.YES + self.NO), [True] * len(self.YES) + [False] * len(self.NO))
        for (turn, _), code in self.compare([f"for j in 0..m {{ {body} }}" for body in self.MISSED]):
            self.assertEqual((turn, len(code)), (0, 1))

    def test_random_loops(self):
        pick = random.Random(7)

        def number():
            return str(pick.choice((0, 1, 5, 65535, 65536, 1 << 32, (1 << 48) + 1, pick.getrandbits(64), pick.getrandbits(20))))

        def value(depth):
            kind = pick.random()
            if depth == 0 or kind < 0.2:
                return pick.choice(("t", "t", "u", "u", "p", "p", number(), number(), "K", "j", "'a'") if kind < 0.02 else ("t", "u", "p", number()))
            right = value(0) if kind < 0.95 else f"({value(depth - 1)})"
            left = value(depth - 1)
            if pick.random() < 0.1:
                left = f"u64({left})"
            elif pick.random() < 0.03:
                right = f"u64({right})"
            return f"{f'({left})' if ' ' in left else left} {'^' if kind > 0.99 else pick.choice('++-*')} {right}"

        bodies = ["\n ".join(f"{pick.choice('ttup')} = {value(pick.randint(1, 3))}" for _ in range(pick.randint(1, 3))) for _ in range(480)]
        marked = sum((self.same(bodies[i:i + 40]) for i in range(0, len(bodies), 40)), [])
        self.assertGreater(min(marked.count(True), marked.count(False)), 60)

    def test_operations(self):
        # Operations in a turn and outside of the loop, also if the estimate
        # knows the number of turns. A loop that is not alone has no mark.
        for loop, mark in {
            "for j in 0..m { t = t * 3 + p }": (3, 7),
            "for j in 0..100 { t = t * 3 + p }": (3, 7),
            "for j in 3..u64(h) { t = t * 3 + p }": (3, 8),
            "if p > 3 { for j in 0..m { t = t * 3 + p } }": (3, 9),
            # More operations outside than the flags can hold.
            "t = long(p)\n for j in 0..m { t = t * 3 + p }": (0, 0),
            "for j in 0..m { t = t * 3 + p }\n for j in 0..m { u = u * 3 + 1 }": (0, 0),
            "for j in 0..m { for k in 0..m { t = t * 3 + p } }": (0, 0),
            "for j in 0..m { t = t * 3 + p }\n for j in 0..m { u = u ^ t }": (0, 0),
            "for j in 0..m { u = u ^ t }\n for j in 0..m { t = t * 3 + p }": (0, 0),
            "for j in 0..m { u = u ^ t\n for k in 0..m { t = t * 3 + p } }": (0, 0),
            "j = 0\n while j < m { t = t * 3 + p\n j = j + 1 }": (0, 0),
            "q = 0\n while q < m { q = q + 1 }\n for j in 0..m { t = t * 3 + p }": (0, 0),
        }.items():
            with self.subTest(loop):
                (found, _), = self.compare([loop])
                self.assertEqual(found, mark)
        # The flags of a loop over two dimensions count its own inner loop.
        plan = self.body("for y in 0..n { for x in 0..k { t = u64(a[y])\n for j in 0..n { t = t * 3 + 1 }\n out[y * k + x] = u32(t & 255) } }")
        self.assertEqual([self.mark(flags)[0] for flags, _, _, _ in plan.records()], [3])

    def test_the_bridge_reads_the_mark(self):
        # The same estimate for both, and only the first needs no device to refuse.
        text = "".join(f"fn {name}(mut x: u64[], m: u64) {{\nfor i in 0..x.len {{\np = x[i]\nt = p\nfor j in 0..m {{ t = t * 5 + {value} }}\nx[i] = t\n}}\n}}\n"
                       for name, value in (("steps", "p"), ("almost", "j")))
        # A turn less, and the CPU makes each of them. Every row counts.
        text += "fn grid(mut x: u64[], m: u64) {\nfor y in 0..256 {\nfor i in 0..256 {\np = x[y * 256 + i]\nt = p\nfor j in 0..m { t = t * 5 + p }\nx[y * 256 + i] = t\n}\n}\n}\n"
        entry = self.work / "marked.vel"
        entry.write_text(text + "fn main() {\nx = array(65536)\nsteps(mut x, 64)\nalmost(mut x, 64)\ngrid(mut x, 63)\nprint(text(x[9]))\n}\n")
        subprocess.run([ROOT / "vela", "build", entry, "--with-gpu", "-o", self.work / "marked"], check=True, capture_output=True, env=environment())
        traced = subprocess.run([self.work / "marked"], capture_output=True, text=True, check=True, env=environment(VELA_GPU_TRACE="1")).stderr
        self.assertRegex(traced, r"fallback kernel=\S+ place=steps reason=cost code=0 detail=linear_steps\n")
        self.assertNotIn("place=almost reason=cost", traced)
        self.assertNotIn("place=grid reason=cost", traced)
        self.assertRegex(traced, r"kernel=\S+ place=grid ")


class Largest(Case):
    """The largest value of an expression decides which checks a kernel needs."""

    def checked(self, value):
        plan = self.body(f"for i in 0..n {{ small[i] = {value} }}", parameters="a: u32[], w: u64[], n: u64, mut small: u8[]")
        self.assertEqual(plan.kernels, 1, plan.loops)
        return b"> 255" in plan.assembly

    def test_shifts(self):
        for value in ("w[i] >> 56", "w[i] >> 63", "w[i] >> 40 >> 16", "u64(a[i] >> 24)"):
            with self.subTest(value):
                self.assertFalse(self.checked(value))
        # The count wraps, at 32 for u32 and at 64 for u64.
        for value in ("w[i] >> 55", "w[i] >> 64", "w[i] >> n", "u64(a[i] >> 32)", "u64(a[i] >> 56)", "u64(a[i] >> 23)"):
            with self.subTest(value):
                self.assertTrue(self.checked(value))


class Refused(Case):
    def refused(self, reason, loop, **options):
        plan = self.body(loop, **options)
        self.assertEqual(plan.kernels, 0, plan.loops)
        self.assertIn(reason, plan.loops[0][2])

    def test_dependent_iterations(self):
        for reason, loop in {
            "assigns sum, which is declared outside": "sum = u32(0)\nfor i in 0..n { sum = sum * u32(3) + a[i] }",
            "uses elements of out that other": "for i in 0..n { out[i] = out[i + 1] * u32(2) }",
            "uses elements of out that": "for i in 1..n { out[i] = out[i - 1] * u32(2) }",
            "reads elements of out": "for i in 1..n { out[i] = out[i * 2] * u32(2) }",
            "uses elements of out that other iterations may store": "for i in 0..n { out[i] = a[i] + u32(1)\n out[i + 1] = a[i] }",
            "uses elements of out": "for i in 0..n { out[i * 3] = a[i] + u32(1)\n out[i * 3 + 3] = a[i] }",
            "stores to its own elements of out": "for i in 0..n { out[i * 3] = a[i] + u32(1)\n out[i * 3 + u64(a[i])] = a[i] }",
            "cannot prove that each iteration stores to its own element of out": "for i in 0..n { out[i / 2] = a[i] + u32(1) }",
            "several iterations store to the same element of out": "for i in 0..n { out[k] = a[i] + u32(1) }",
            "updates sum from one step": "for y in 0..n {\n sum = u32(0)\n for x in 0..k { sum = sum + a[x]\n out[y * k + x] = sum }\n}",
        }.items():
            with self.subTest(reason=reason):
                self.refused(reason, loop)
        for index in ("i % 5", "i * i", "u64(a[i])", "i & 7", "i * 0", "i ^ k", "i + i", "i - i", "i >> 1", "j"):
            with self.subTest(index=index):
                plan = self.body(f"for i in 0..n {{ j = a.len\n if a[i] > u32(3) {{ j = i }}\n out[{index}] = a[i] + u32(j & 3) }}")
                self.assertEqual(plan.kernels, 0, plan.loops)

    def test_elements_are_not_indices(self):
        # Equal elements would store to the same place.
        for loop in ("for x in w { out[x] = u32(x) + u32(1) }", "for mut x in w { x = x + 1\n out[x] = u32(7) * a[x] }",
                     "for x in w { for y in 0..k { out[x * k + y] = u32(y) + u32(1) } }",
                     "for y in 0..n { for x in w { out[y * k + x] = u32(y) + u32(1) } }"):
            with self.subTest(loop=loop):
                plan = self.body(loop, parameters="a: u32[], mut w: u64[], n: u64, k: u64, mut out: u32[]")
                self.assertNotEqual(plan.loops[0][1], "accepted", plan.loops)
                self.assertFalse(re.search("!vx_gpu_\\d+[^\n]*for x in w", plan.rewritten.decode()))
        self.refused("stores nothing", "for x in a { y = x * u32(3) }")
        self.refused("several iterations store to the same element of out", "for x in name { out[k] = u32(x) + u32(1) }",
                     parameters="name: string, k: u64, mut out: u32[]")

    def test_two_dimensional_conflicts(self):
        for index in ("y + x", "y * k", "x", "y * k + x * k", "y * x", "y * k + x + x", "y * k + (x & 3)"):
            with self.subTest(index=index):
                plan = self.body(f"for y in 0..n {{ for x in 0..k {{ out[{index}] = a[x] + u32(1) }} }}")
                self.assertNotIn("two dimensions", plan.loops[0][2])

    def test_control_flow(self):
        self.refused("leaves the loop early with break", "for i in 0..n { if a[i] == u32(0) { break }\n out[i] = a[i] + u32(1) }")
        self.refused("returns from inside the loop", "for i in 0..n { if a[i] == u32(0) { return }\n out[i] = a[i] + u32(1) }")

    def test_effects(self):
        for reason, body in {
            "calls print": "print(i)",
            "calls fail": 'if i > 9 { fail("no") }',
            "calls note, which calls print": "out[i] = note(i)",
            "calls spin, which is recursive": "out[i] = spin(i)",
            "calls first, which takes u32[]": "out[i] = first(a)",
            "creates the array t in each iteration": "t = u32s(4)\n out[i] = t[0] + u32(1)",
            "creates p, which is a record": "p = Pair(i, i)\n out[i] = u32(p.x)",
            "creates s, which is a string": 's = "x"\n out[i] = u32(s.len)',
            "uses v, which is a vector": "out[i] = u32(v[i])",
            "uses d, which is a dict": 'out[i] = u32(d[text(i)])',
            "calculates x with f64": "x = f64(i) * 0.5\n out[i] = u32(u64(x))",
            "calculates with f64": "out[i] = u32(u64(f64(i) * 0.5))",
            "calculates with f64, which Apple GPUs do not have": "out[i] = u32(u64(wide[i]))",
            "uses an enum": "if tone == Tone.Low { out[i] = u32(7) * a[i] }",
        }.items():
            with self.subTest(reason=reason):
                plan = self.plan(f"""
enum Tone {{ Low, High }}
struct Pair {{ x: u64
 y: u64 }}
fn note(x: u64) -> u32 {{
    print(x)
    return u32(1)
}}
fn spin(x: u64) -> u32 {{
    if x == 0 {{ return u32(0) }}
    return spin(x - 1)
}}
fn first(x: u32[]) -> u32 {{ return x[0] }}
fn work(a: u32[], name: string, v: vector, d: dict, wide: f64[], tone: Tone, n: u64, mut out: u32[]) {{
    for i in 0..n {{
        {body}
    }}
}}
fn main() {{ print(1) }}
""")
                self.assertEqual(plan.kernels, 0, plan.loops)
                self.assertTrue(plan.loops[0][2].startswith(reason) or reason == "uses an enum" and "enum" in plan.loops[0][2], plan.loops)

    def test_bounds(self):
        top = "fn size(x: u64) -> u64 {\n print(x)\n return x\n}"
        for end in ("size(n)", "u64(a[0])", "n / k", "n % k"):
            with self.subTest(end=end):
                self.refused("has a bound that may trap", f"for i in 0..{end} {{ out[i] = a[i] + u32(1) }}", top=top)

    def test_not_worth_it(self):
        self.refused("has only 63 iterations", "for i in 1..64 { out[i] = a[i] + u32(1) }")
        self.refused("only moves values", "for i in 0..n { out[i] = a[i] }")
        self.refused("stores nothing", "for i in 0..n { x = a[i] + u32(1) }")

    def test_closures(self):
        plan = self.plan("""
fn each(f: scoped fn(mut u32[])) {
    out = u32s(100)
    f(mut out)
}
fn main() {
    k = u32(3)
    each(fn[k](mut out) { for i in 0..out.len { out[i] = out[i] * k } })
}
""")
        self.assertEqual(plan.loops, [("main", "refused", "is inside a closure")])


class Word:
    """A u64 with the operators of the conditions and indices below."""

    def __init__(self, n):
        self.n = n % 2**64

    def __add__(self, other): return Word(self.n + other.n)
    def __sub__(self, other): return Word(self.n - other.n)
    def __mul__(self, other): return Word(self.n * other.n)
    def __mod__(self, other): return Word(self.n % other.n)
    def __lshift__(self, other): return Word(self.n << other.n % 64)
    def __invert__(self): return Word(~self.n)
    def __eq__(self, other): return self.n == other.n
    def __ne__(self, other): return self.n != other.n
    def __le__(self, other): return self.n <= other.n
    def __gt__(self, other): return self.n > other.n


def python(text):
    """Compile an expression whose operands are all parenthesized."""
    text = re.sub(r"(?<![\w])(\d+)", r"Word(\1)", text)
    return compile(text.replace("||", "or"), "condition", "eval")


class Proof(Case):
    """Search for two iterations that touch the same element although the loop was accepted."""

    def index(self, pick, two):
        # Each pattern is often provable, sometimes wrong and sometimes
        # right only for some values of p, q and w.
        scale = pick.choice(["1", "2", "3", "4", "p", "(p * 2)", "(w * 3)"])
        if two:
            base = pick.choice([f"(((y * w) + x) * {scale})", f"((y * {scale}) + (x * {pick.choice(['1', '2', '3', 'p'])}))",
                                f"(((y * {scale}) * w) + (x * {scale}))", f"((x * {scale}) + y)", f"((y * w) - x)",
                                f"((y * {scale}) + (x * {scale}))", "(((q - y) * w) + (x << 1))"])
        else:
            base = pick.choice([f"(i * {scale})", f"(i * {scale})", "(q - i)", "(i << 1)", f"((q - i) * {scale})",
                                f"((i * {scale}) * w)", f"((i * 2) + (i * {scale}))"])
        if pick.random() < 0.5:
            base = pick.choice([f"({base} + q)", f"(q + {base})", f"({base} - p)", f"({base} + (p * w))"])
        return base

    def shifted(self, pick, base):
        other = f"{pick.choice('+-')} {pick.choice([0, 1, 1, 2, 2, 3, 4, 2**64 - 1])}"
        if "i * 3" in base and pick.random() < 0.3:
            return f"({base.replace('(i * 3)', '((i + i) + i)')} {other})"
        return f"({base} {other})"

    def test_random_indices(self):
        pick = random.Random(5)
        cases, source = [], ""
        for number in range(700):
            two = pick.random() < 0.5
            base = self.index(pick, two)
            stores = [base] + [self.shifted(pick, base) for _ in range(pick.choice([0, 1, 1, 2]))]
            loads = [self.shifted(pick, base) for _ in range(pick.choice([0, 0, 0, 1]))]
            ends = [pick.choice(["n", "m", "w", "70"]) for _ in range(2 if two else 1)]
            pick.shuffle(stores)
            body = "".join(f" v = v + out[{x}]\n" for x in loads) + "".join(f" out[{x}] = v\n v = v * u32(3)\n" for x in stores)
            head = f"for y in 0..{ends[0]} {{ for x in 0..{ends[1]} {{" if two else f"for i in 0..{ends[0]} {{"
            source += (f"fn work{number}(n: u64, m: u64, p: u64, q: u64, w: u64, mut out: u32[]) {{\n"
                       f"{head} v = u32(7)\n{body} }}{' }' if two else ''}\n}}\n")
            cases.append((two, stores, loads, ends))
        plan = self.check((source + "fn main() { print(1) }\n").encode())
        text = plan.rewritten.decode()
        extreme = [0, 1, 2, 3, 4, 5, 6, 7, 9, 12, 2**32, 2**62, 2**63, 2**63 + 1, 2**64 - 1, 2**64 - 2, 2**64 // 3 + 1, 2**64 // 6 + 1]
        accepted = open_cases = 0
        for line in plan.report:
            function, kernel, shape = line[4], line[3], line[6]
            # A loop over y can be a step loop around a planned loop over x.
            if line[2] != "accepted" or "dimension" not in shape:
                continue
            accepted += 1
            two, stores, loads, ends = cases[int(function[4:])]
            body = text[text.index(f"fn {function}("):]
            header = body[:body.index(f"!vx_gpu_{kernel[6:]}(")]
            guard = header[header.rindex("if ") + 3:].rstrip().removesuffix("||") or "1 == 0"
            guard = python(re.sub(r"gpuTimes\d+", "times", guard))
            outer_only = two and shape == "one dimension"
            touched = [(python(x), True) for x in stores] + [(python(x), False) for x in loads]
            for _ in range(160):
                values = {name: Word(pick.choice(extreme)) for name in "npqwm"}
                scope = {**values, "Word": Word, "times": lambda a, b: Word(min(a.n * b.n, 2**64 - 1))}
                # An inner loop that was planned alone has one value of y.
                if outer_only:
                    scope["y"] = Word(pick.choice([0, 1, 2, 5]))
                if eval(guard, scope):
                    continue
                open_cases += 1
                spans = [70 if end == "70" else values[end].n for end in ends]
                # A few iterations from both ends of a long range are enough
                # to meet small differences and those near 2^64.
                near = [sorted({t for t in [*range(7), *range(span - 7, span)] if 0 <= t < span}) for span in spans]
                owner = {}
                if two and not outer_only:
                    threads = [{"y": Word(y), "x": Word(x)} for y in near[0] for x in near[1]]
                elif two:
                    threads = [{"x": Word(x)} for x in near[1]]
                else:
                    threads = [{"i": Word(i)} for i in near[0]]
                for thread, step in enumerate(threads):
                    for code, store in touched:
                        element = eval(code, scope, step).n
                        before = owner.setdefault(element, (thread, store))
                        if before[0] != thread and (before[1] or store):
                            self.fail(f"{function}: {cases[int(function[4:])]} {({k: v.n for k, v in values.items()})}")
                        if store:
                            owner[element] = (thread, True)
        # The search means nothing if the conditions never let a case through.
        self.assertGreater(accepted, 150)
        self.assertGreater(open_cases, 3000)


class Batch(Case):
    """Loops over time steps that wait for the device once."""

    TOP = """
fn push1(x: f32[], dt: f32, mut v: f32[]) {
    n = x.len
    if v.len != n { fail("lengths differ") }
    for i in 0..n { v[i] = v[i] - x[i] * dt }
}
fn move1(v: f32[], dt: f32, mut x: f32[]) {
    if x.len == 0 { return }
    for i in 0..x.len { x[i] = x[i] + v[i] * dt }
}
fn both(mut x: f32[], mut v: f32[], dt: f32) {
    half = dt * f32(0.5)
    push1(x, half, mut v)
    move1(v, dt, mut x)
}
fn speak(mut x: f32[]) {
    for i in 0..x.len { x[i] = x[i] * f32(0.5) }
    print("done")
}
fn pick(mut x: f32[]) -> u64 {
    for i in 0..x.len { x[i] = x[i] * f32(0.5) }
    return 1
}
fn again(n: u64, mut x: f32[]) {
    for i in 0..x.len { x[i] = x[i] * f32(0.5) }
    if n > 0 { again(n - 1, mut x) }
}
fn plain(mut x: f32[]) { x[0] = f32(1.0) }
"""
    PARAMETERS = "n: u64, steps: u64, dt: f32, wide: f64, name: string, mut x: f32[], mut v: f32[]"
    LOOP = "for i in 0..x.len { x[i] = x[i] + v[i] * dt }"

    def step(self, body, before="", head="for step in 0..steps"):
        plan = self.body(f"{head} {{\n{body}\n}}", parameters=self.PARAMETERS, before=before, top=self.TOP)
        decision, reason = [loop[1:] for loop in plan.loops if loop[0] == "work"][before.count("for ")]
        return plan, decision, reason

    def copies(self, plan, name):
        text = plan.rewritten.decode()
        return re.findall(rf"^fn ({name}\d+)(\(.*?)^}}$", text, re.M | re.S)

    def test_bound_that_may_trap(self):
        # The grid runs at once with the number of rows in a local.
        for before, loop, after in (
            ("", "for y in 0..a.len / k { for x in 0..k { out[y * k + x] = a[y * k + x] * u32(3) } }", ""),
            ("t = k", "for y in 0..a.len / k { for x in 0..k { t = t + u64(a[y * k + x]) * 3 } }", "print(t)"),
        ):
            with self.subTest(loop):
                plan = self.body(loop + "\n" + after, parameters="a: u32[], k: u64, mut out: u32[]", before=before)
                self.assertEqual([loop[1:] for loop in plan.loops], [
                    ("refused", "has a bound that may trap or have an effect. Assign it to a local before the loop"), ("accepted", "one dimension")])
                plan = self.body(loop.replace("a.len / k", "rows") + "\n" + after, parameters="a: u32[], k: u64, mut out: u32[]",
                                 before=before + "\nrows = a.len / k")
                self.assertEqual(plan.loops[0][1:], ("accepted", "two dimensions"))

    def test_accepted(self):
        for body in {
            self.LOOP: "inline",
            "both(mut x, mut v, dt)": "through two levels of calls",
            "push1(x, dt, mut v)\n move1(v, dt, mut x)": "two calls",
            f"scale = f32(f64(step)) * dt\n if step == 3 {{ continue }}\n if step > n {{ break }}\n push1(x, scale, mut v)\n {self.LOOP}": "scalars",
            f"if x.len != v.len {{\n fail(\"no\") }} else if step & 1 == 0 {{ {self.LOOP} }} else {{ both(mut x, mut v, dt) }}": "branches",
            f"k = u32(step & 255)\n m = n / 3 + n % 7\n if m > 2 && f64(m) * wide > 1.5 {{ {self.LOOP} }}": "safe arithmetic",
        }:
            with self.subTest(body=body):
                plan, decision, reason = self.step(body)
                self.assertEqual((decision, reason), ("accepted", "waits for the device once, after the last step"), plan.loops)
                text = plan.rewritten.decode()
                self.assertRegex(text, r"if !vx_gpu_\d+\(gpuWork\d+\(gpuTimes\d+\(gpuSpan\d+\(0, steps\), gpuCost\d+\(.*\)\)\), 0, steps, .*\) "
                                       r"\|\| !vx_gpu_\d+\(0, 0, gpuBatch\d+\(.*\)\) \{ for step")
                runs, prices = self.copies(plan, "gpuBatch"), self.copies(plan, "gpuCost")
                self.assertTrue(runs and len(runs) == len(prices))
                for _, copy in runs + prices:
                    # A copy must not do anything that END could not undo.
                    self.assertNotRegex(copy, r"fail|print|\w\[(?!\])")
                for _, copy in prices:
                    self.assertNotIn("vx_gpu", copy)

    def test_arrays_have_the_role_of_all_their_uses(self):
        plan, _, _ = self.step("push1(x, dt, mut v)")
        begin = re.search(r"0, steps, (.*?)\) \|\|", plan.rewritten.decode())[1]
        self.assertEqual(sorted(begin.split(", ")), ["mut v", "x"])
        plan, _, _ = self.step("both(mut x, mut v, dt)")
        begin = re.search(r"0, steps, (.*?)\) \|\|", plan.rewritten.decode())[1]
        self.assertEqual(sorted(begin.split(", ")), ["mut v", "mut x"])

    def test_refused(self):
        for reason, body, before in (
            ("reads an element of x between its loops", f"{self.LOOP}\n if x[0] > f32(1.0) {{ break }}", ""),
            ("reads an element of v between its loops", f"both(mut x, mut v, v[1])\n {self.LOOP}", ""),
            ("stores an element of x between its loops", f"{self.LOOP}\n x[0] = f32(0.0)", ""),
            ("changes time, which outlives the loop", f"{self.LOOP}\n time = time + dt", "time = dt"),
            ("calls print", f"{self.LOOP}\n print(step)", ""),
            ("calls fail", f'{self.LOOP}\n fail("always")', ""),
            ("calls speak, which calls print", "speak(mut x)", ""),
            ("calls pick between its loops", f"{self.LOOP}\n got = pick(mut x)", ""),
            ("calls again, which calls again, which is recursive", "again(3, mut x)", ""),
            ("calls plain, which stores an element of x", f"{self.LOOP}\n plain(mut x)", ""),
            ("passes something other than a whole array to push1", "push1(view(x, 0, n), dt, mut v)", ""),
            ("divides between its loops, which could trap", f"{self.LOOP}\n k = n / step", ""),
            ("converts to u32 between its loops", f"{self.LOOP}\n k = u32(step)", ""),
            ("creates t in every step", f"{self.LOOP}\n t = f32s(4)", ""),
            ("returns from a step", f"{self.LOOP}\n if step > n {{ return }}", ""),
            ("uses name, which is a string", f"{self.LOOP}\n if name == \"x\" {{ continue }}", ""),
            ("has an inner loop that stays on the CPU", f"{self.LOOP}\n for i in 1..x.len {{ x[i] = x[i - 1] * dt }}", ""),
            ("has an inner loop that stays on the CPU", f"{self.LOOP}\n k = step\n while k > 3 {{ k = k - 1 }}", ""),
        ):
            with self.subTest(reason=reason):
                plan, decision, text = self.step(body, before)
                self.assertEqual(decision, "refused", plan.loops)
                self.assertIn("waits for the device in every step, because it " + reason, text)
                self.assertNotIn("gpuBatch", plan.rewritten.decode())

    def test_only_the_innermost_step_loop(self):
        plan = self.body(f"for round in 0..n {{ for step in 0..steps {{ {self.LOOP} }} }}", parameters=self.PARAMETERS, top=self.TOP)
        mine = [loop[1:] for loop in plan.loops if loop[0] == "work"]
        self.assertEqual([decision for decision, _ in mine], ["refused", "accepted", "accepted"])

    def test_copies_are_valid_programs(self):
        # Each function or loop once led to a copy that the compiler rejected.
        for name, functions, step in (
            ("reads a mut array", "fn kick(mut a: u32[], mut c: u32[]) { for i in 0..a.len { c[i] = c[i] + a[i] * u32(3) } }",
             "kick(mut a, mut c)"),
            ("ignores a mut array", "fn idle(mut a: u32[], mut c: u32[]) { for i in 0..a.len { a[i] = a[i] * u32(3) } }",
             "idle(mut a, mut c)"),
            ("passes it on", "fn kick(mut a: u32[], mut c: u32[]) { for i in 0..a.len { c[i] = c[i] + a[i] * u32(3) } }\n"
             "fn both(mut a: u32[], mut c: u32[]) { kick(mut a, mut c)\n kick(mut a, mut c) }", "both(mut a, mut c)"),
            ("ends with return", "fn bump(mut a: u32[]) { for i in 0..a.len { a[i] = a[i] * u32(3) + u32(1) }\n return }", "bump(mut a)"),
            ("returns from both branches", "fn bump(mut a: u32[], k: u64) { if k > 2 {\n return } else {\n"
             " for i in 0..a.len { a[i] = a[i] * u32(3) + u32(1) }\n return } }", "bump(mut a, step)"),
            ("fails or returns", "fn bump(mut a: u32[], k: u64) { for i in 0..a.len { a[i] = a[i] * u32(3) + u32(1) }\n"
             ' if k > 20 { fail("never") } else { return } }', "bump(mut a, step)"),
            ("step that fails or goes on", "fn bump(mut a: u32[]) { for i in 0..a.len { a[i] = a[i] * u32(3) + u32(1) } }",
             'bump(mut a)\n if step > 20 { fail("never") } else { bump(mut a) }\n continue'),
            ("more statements than usual", "fn bump(mut a: u32[], k: u32) { for i in 0..a.len { a[i] = a[i] * k + u32(1) } }",
             "\n".join(f"if step > {i} {{ bump(mut a, u32({i})) }}" for i in range(1, 700))),
        ):
            with self.subTest(name):
                flat = self.bundle(functions + "\nfn main() {\n a = u32s(400)\n c = u32s(400)\n for step in 0..6 {\n" + step +
                                   "\n }\n print(u64(a[9]) + u64(c[9]))\n}\n")
                plan = self.check(flat)
                self.assertEqual([loop[2] for loop in plan.loops if loop[0] == "main"], ["waits for the device once, after the last step"])

    def test_statements_after_a_failing_check(self):
        # In a copy both branches return, so nothing could follow them.
        flat = self.bundle("fn bump(mut a: u32[], k: u64) { for i in 0..a.len { a[i] = a[i] + u32(5) * a[i] }\n if k > 20 { fail(\"never\") } else {\n if k > 30 { fail(\"never\") } else { fail(\"now\") } }\n"
                           " for i in 0..a.len { a[i] = a[i] * u32(3) + u32(1) } }\n"
                           "fn main() {\n a = u32s(400)\n for step in 0..6 { bump(mut a, step) }\n print(u64(a[9]))\n}\n")
        plan = self.check(flat)
        self.assertIn("has statements after a check that always leaves", [loop[2] for loop in plan.loops if loop[0] == "main"][0])

    def test_one_copy_serves_several_loops(self):
        plan = self.body("for step in 0..steps { both(mut x, mut v, dt) }\n for step in 1..steps { both(mut x, mut v, dt) }",
                         parameters=self.PARAMETERS, top=self.TOP)
        # Two step loops, and both, push1 and move1 once.
        self.assertEqual(len(self.copies(plan, "gpuBatch")), 5)
        self.assertEqual(plan.rewritten.decode().count("extern fn vx_gpu_"), 7 + 2)


class Skipped(Case):
    """What a loop evaluates on the CPU must not get lost when a kernel has nothing to do.

    Each case is a loop beside a large one, within a step loop that becomes a
    batch and on its own. zero and two hold 0 and 2, and a has four elements."""

    CASES = {
        # Rows are left, so the CPU evaluates what stands between the headers.
        "trap before empty columns": "for y in 0..100 { t = a[y] + u32(1)\n for x in 0..zero { out[y * zero + x] = t * u32(3) } }",
        "trap before reversed columns": "for y in 0..100 { t = a[y] + u32(1)\n for x in 5..two { out[y * two + x] = t * u32(3) } }",
        "conversion before empty columns": "for y in 0..100 { t = u32(4294967200 + y)\n for x in 0..zero { out[y * zero + x] = t * u32(3) } }",
        "division before empty columns": "for y in 0..100 { t = u32(1) / a[y & 3]\n for x in 0..zero { out[y * zero + x] = t * u32(3) } }",
        "trap in the last row": "for y in 0..5 { t = a[y] + u32(1)\n for x in 0..zero { out[y * zero + x] = t * u32(3) } }",
        "trap in a called function": "nest(a, zero, mut out)",
        "empty columns without a trap": "for y in 0..100 { t = a[y & 3] + u32(1)\n for x in 0..zero { out[y * zero + x] = t * u32(3) } }",
        # Nothing at all is evaluated.
        "no rows": "for y in 0..zero { t = a[y + 9] + u32(1)\n for x in 0..100 { out[y * 100 + x] = t * u32(3) } }",
        "reversed rows": "for y in 5..two { t = a[y + 9] + u32(1)\n for x in 0..100 { out[y * 100 + x] = t * u32(3) } }",
        "no rows and no columns": "for y in 0..zero { t = a[y + 9] + u32(1)\n for x in 0..zero { out[y * zero + x] = t * u32(3) } }",
        "no iterations": "for i in 9..two { out[i] = a[i] * u32(3) }",
        # These nests have one dimension, and a thread runs the inner loop.
        "trap in the inner range": "for y in 0..100 { t = u32(y)\n for x in 0..u64(a[y]) { out[y] = out[y] + t * u32(3) } }",
        "columns empty in some rows": "for y in 0..100 { t = a[y / 20] + u32(1)\n for x in 0..(y & 1) * zero { out[y] = out[y] + t * u32(3) } }",
        "store before empty columns": "for y in 0..100 { out[y] = a[y] * u32(5)\n for x in 0..zero { out[y] = out[y] * u32(3) } }",
        "store that cannot fit": "for y in 0..100 { small[y] = u64(a[y & 3]) + 200 + y\n for x in 0..zero { small[y] = 1 } }",
        # The range itself traps before any iteration.
        "trap in a range": "for i in 0..u64(a[two + 2]) { out[i] = a[i] * u32(3) }",
        "division in a range": "for i in 0..100 / zero { out[i] = out[i] * u32(3) }",
        "trap in the outer range": "for y in 0..u64(a[two + 2]) { for x in 0..zero { out[y * zero + x] = u32(x) * u32(3) } }",
        # The estimate of the work names the same values as the range.
        "estimate with a zero": "for y in 0..100 { s = u32(0)\n for x in 0..zero * two { s = s + a[x] * u32(3) }\n out[y] = a[y] + s * u32(2) }",
        "zero stride": "for i in 0..100 { out[i * zero] = a[i] * u32(3) }",
    }
    LOST = list(CASES)[:6]
    TOP = """fn nest(a: u32[], columns: u64, mut out: u32[]) {
    for y in 0..100 {
        t = a[y] + u32(1)
        for x in 0..columns { out[y * columns + x] = t * u32(3) }
    }
}
"""

    def program(self, steps):
        text = self.TOP + "fn work(name: string, zero: u64, two: u64, mut a: u32[], mut small: u8[], mut out: u32[]) {\n"
        for name, loop in self.CASES.items():
            big = f"for i in 0..out.len {{ out[i] = out[i] * u32(3) + u32(i & 7) }}\n{loop}"
            if steps:
                big = f"for step in 0..30 {{\n{big}\n}}"
            text += f'if name == "{name}" {{\n{big}\n}}\n'
        return text + ("}\nfn main() {\n a = u32s(4)\n small = bytes(100)\n out = u32s(4000000)\n zero = u64(a[0])\n"
                       " work(arg(1), zero, zero + 2, mut a, mut small, mut out)\n print(u64(out[9]) + u64(small[9]))\n}\n")

    def test_batches_give_up(self):
        # Without a device: only empty rows may skip a kernel.
        plan = self.plan(self.program(True))
        offers = [line.strip() for line in plan.rewritten.decode().splitlines() if "!vx_gpu_" in line and line.endswith("{ return 0 }")]
        self.assertGreater(len(offers), len(self.CASES))
        for offer in offers:
            skipped = re.match(r"if !\((.*?)\) && \(", offer)
            self.assertNotIn("||", skipped[1] if skipped else "")
        for start in ("if zero == 0 || ", "if two <= 5 || ", "if !(zero == 0) && (zero == 0 || ", "if !(two <= 5) && ("):
            self.assertTrue(any(offer.startswith(start) for offer in offers), start)

    def test_same_ending_as_the_cpu(self):
        for steps in (True, False):
            source = self.work / f"steps{steps}.vel"
            source.write_text(self.program(steps))
            built = []
            for flag in ((), ("--with-gpu",)):
                built.append(self.work / f"steps{steps}{len(flag)}")
                done = subprocess.run([ROOT / "vela", "build", source, *flag, "-o", built[-1]], capture_output=True, text=True, env=environment())
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            for name in self.CASES:
                want = subprocess.run([built[0], name], capture_output=True, text=True, timeout=120, env=environment())
                if name in self.LOST:
                    self.assertEqual(want.returncode, 70, name)
                for mode in (None, "force"):
                    settings = {**environment(), "VELA_GPU_TRACE": "1", **({"VELA_GPU": mode} if mode else {})}
                    with self.subTest(name, steps=steps, mode=mode):
                        got = subprocess.run([built[1], name], capture_output=True, text=True, timeout=120, env=settings)
                        errors = re.sub(r"^vela-gpu: .*\n", "", got.stderr, flags=re.M)
                        self.assertEqual((got.stdout, errors, got.returncode), (want.stdout, want.stderr, want.returncode))
                        self.assertIn("vela-gpu: ", got.stderr)


IDENTITY = {1: 0, 2: 0, 3: 0, 4: ~0, 5: ~0, 6: 0}


def imitated(plan):
    """Replace every kernel by a Vela function that does what README.md asks of the device.

    One thread runs per iteration, the last one first. Each starts its own
    variables at the identity and combines them with the slots at its end."""
    text = plan.rewritten.decode()
    declarations = {m[1]: m[2] for m in re.finditer(r"^extern fn vx_gpu_(\d+)\((.*)\) -> bool\n", text, re.M)}
    text = re.sub(r"^extern fn .*\n", "", text, flags=re.M)
    # The package loader adds its own functions again.
    text = re.sub(r"^fn scan_coreSigned.*?^(?=fn gpuSpan)", "", text, flags=re.M | re.S)
    for m in plan.report:
        if m[2] != "accepted":
            continue
        k, start = m[3][6:], int(m[1])
        loop = plan.source[start:].decode()
        header = re.match(r"for (mut )?(\w+) in ([^{]*?) ?\{", loop)
        depth, end = 0, header.end() - 1
        while True:
            depth += {"{": 1, "}": -1}.get(loop[end], 0)
            end += 1
            if depth == 0:
                break
        body, variable = loop[header.end():end - 1], header[2]
        call = text[text.index(f"!vx_gpu_{k}("):]
        call = call[call.index("(") + 1:call.index(") { for ")]
        types = [part.rsplit(": ", 1)[1] for part in declarations[k].split(", ")]
        names = call.split(", ")[-(len(types) - 3):]
        slots = re.search(r"gpuTotals\d+", call)
        parameters = ["a0: u64", "a1: u64", "a2: u64"] + [f"{name}: {kind}" for name, kind in zip(names, types[3:])]
        before, after = "", ""
        if slots:
            merged = text[text.index(f"!vx_gpu_{k}("):]
            merged = merged[merged.index(" } else {\n") + 10:]
            for j, line in enumerate(merged[:merged.index("\n}")].splitlines()):
                # total = total + u32(gpuTotals7[0] & 4294967295), or a choice
                name = re.match(r"(?:if .* \{ )?(\w+) = ", line)[1]
                sign = re.match(r"\w+ = \w+ (.) ", line)
                least = re.match(r"if .* < ", line)
                kind = "u32" if "u32(" in line else "i64" if "i64(" in line else "u64"
                first = "~0" if least or sign and sign[1] == "&" else "0"
                if kind == "u32" and first == "~0":
                    first = "4294967295"
                before += f"{name} = {kind}({first})\n"
                value, slot = f"u64({name})", f"{slots[0]}[{j}]"
                if sign:
                    after += f"{slot} = {slot} {sign[1]} {value}\n"
                else:
                    after += f"if {value} {'<' if least else '>'} {slot} {{ {slot} = {value} }}\n"
        inside = f"for {variable} in a1 + thread..a1 + thread + 1 {{{body}}}"
        if " in " in header[0] and ".." not in header[3]:
            inside = f"{variable} = {header[3]}[a1 + thread]\nfor once in 0..1 {{{body}}}"
        text += (f"fn vx_gpu_{k}({', '.join(parameters)}) -> bool {{\nfor backwards in 0..a2 - a1 {{\nthread = a2 - a1 - 1 - backwards\n"
                 f"{before}{inside}\n{after}}}\nreturn true\n}}\n")
    return text


class Reduction(Case):
    """Loops that combine values into integers from outside."""

    PARAMETERS = "a: u32[], w: u64[], f: f32[], n: u64, k: u64, mut out: u32[], start: u64"
    TOP = "fn mixed(x: u64) -> u64 { return x * 2654435761 + (x >> 7) }"

    def reduced(self, before, loop, after=""):
        return self.body(loop + "\n" + after, parameters=self.PARAMETERS, before=before, top=self.TOP)

    # The start value, its loop, and how to print the result.
    LOOPS = {
        "sum": ("t = start", "for i in 0..n { t = t + w[i] * 3 }", "t"),
        "elements": ("t = start", "for x in w { t = t + x * 3 }", "t"),
        "u32 sum": ("t = u32(start & 4294967295)", "for i in 0..n { t = t + a[i] * u32(3) }", "u64(t)"),
        "i64 sum": ("t = i64(start)", "for i in 0..n { t = t + i64(w[i]) * 3 }", "t"),
        "i64 difference": ("t = i64(start)", "for i in 0..n { t = t - i64(w[i]) + 2 }", "t"),
        "u32 difference": ("t = u32(start & 4294967295)", "for i in 0..n { t = t - a[i] }", "u64(t)"),
        "chain": ("t = start", "for i in 0..n { t = t + w[i] - u64(a[i]) + i }", "t"),
        "right side": ("t = start", "for i in 0..n { t = w[i] + t }", "t"),
        "or": ("t = start", "for i in 0..n { t = t | (w[i] & 1048560) }", "t"),
        "xor": ("t = start", "for i in 0..n { t = t ^ mixed(w[i]) }", "t"),
        "and": ("t = start", "for i in 0..n { t = t & (w[i] | 65535) }", "t"),
        "u32 and": ("t = u32(start & 4294967295)", "for i in 0..n { t = t & (a[i] | u32(255)) }", "u64(t)"),
        "i64 and": ("t = i64(start)", "for i in 0..n { t = t & (i64(w[i]) | 255) }", "t"),
        "u32 max": ("t = u32(start & 4294967295)", "for i in 0..n { if a[i] > t { t = a[i] } }", "u64(t)"),
        "u32 min": ("t = u32(start & 4294967295)", "for i in 0..n { if a[i] < t { t = a[i] } }", "u64(t)"),
        "other order": ("t = u32(start & 4294967295)", "for i in 0..n { if t <= a[i] { t = a[i] } }", "u64(t)"),
        "u64 min": ("t = start", "for i in 0..n { x = u64(a[i]) + 1 & 4294967295\n if x < t { t = x } }", "t"),
        "u64 max": ("t = start", "for i in 0..n { x = w[i] % 1000003\n if t < x { t = x } }", "t"),
        "u64 max of a shift": ("t = start", "for i in 0..n { if w[i] >> 40 > t { t = w[i] >> 40 } }", "t"),
        "u64 min of few": ("t = start", "for i in 0..n { if w[i] & 1023 == 5 { if u64(a[i]) < t { t = u64(a[i]) } } }", "t"),
        "none": ("t = start", "for i in 0..n { if w[i] == 1 { if u64(a[i]) / 2 < t { t = u64(a[i]) / 2 } } }", "t"),
        "count": ("t = start", "for i in 0..n { if a[i] & u32(3) != u32(1) { continue }\n t = t + 1 }", "t"),
        "nested": ("t = start", "for i in 0..n { for j in 0..3 { if j == 2 { break }\n t = t + w[i] * j } }", "t"),
        "two places": ("t = start", "for i in 0..n { if i & 1 == 0 { t = t + w[i] } else { t = t - i } }", "t"),
        "several": ("t = start\nu = u32(7)\nv = u32(9)", "for i in 0..n { t = t + w[i]\n if a[i] > u { u = a[i] }\n v = v ^ a[i] }", "t + u64(u) * 3 + u64(v)"),
        "with a store": ("t = start", "for i in 0..n { out[i] = a[i] + u32(1)\n t = t + w[i] }", "t + u64(out[n / 2])"),
    }

    def program(self, name):
        before, loop, result = self.LOOPS[name]
        return (f"{self.TOP}\nfn work({self.PARAMETERS}) {{\n{before}\n{loop}\nprint({result})\n}}\n"
                "fn main() {\n for size in 1..4 {\n n = size * size * 300\n a = u32s(n)\n w = array(n)\n f = f32s(n)\n out = u32s(n)\n x = 88172645463325252\n"
                " i = 0\n while i < n {\n x = x ^ (x << 13)\n x = x ^ (x >> 7)\n x = x ^ (x << 17)\n w[i] = x\n a[i] = u32(x >> 30 & 4294967295)\n i = i + 1 }\n"
                " work(a, w, f, n, 3, mut out, 0)\n work(a, w, f, n, 3, mut out, 12345678901)\n work(a, w, f, n, 3, mut out, ~0)\n"
                " work(a, w, f, 0, 3, mut out, 4294967296 * size) }\n}\n")

    def output(self, text):
        source, binary = self.work / "run.vel", self.work / f"run{len(list(self.work.iterdir()))}"
        source.write_text(text)
        done = subprocess.run([ROOT / "vela", "build", source, "-o", binary], capture_output=True, text=True, env=environment())
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr + text)
        ran = subprocess.run([binary], capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return ran.stdout

    def test_same_result_in_another_order(self):
        for name in self.LOOPS:
            if name == "with a store":
                continue
            with self.subTest(name):
                source = self.program(name)
                plan = self.check(self.bundle(source))
                mine = [loop for loop in plan.loops if loop[0] == "work" and loop[1] != "inner"]
                self.assertEqual([loop[1] for loop in mine], ["accepted"], plan.loops)
                self.assertEqual(self.output(imitated(plan)), self.output(source))

    def test_refused(self):
        uses = "uses t while combining values into it, so an iteration can depend on the one before"
        order = "assigns t, which is declared outside the loop, so an iteration can depend on the one before"
        u64, u32, f32 = "t = start", "t = u32(1)", "t = f32(0.0)"
        for before, body, reason in (
            (u32, "if a[i] > t { t = a[i] } else { out[i] = u32(1) }", order),
            (u32, "if a[i] > t { t = a[i]\n out[i] = u32(1) }", order),
            (u32 + "\nm = 0", "if a[i] > t { t = a[i]\n m = m + 1 }", order),
            (u32, "if out[i] > t { out[i] = u32(0)\n t = out[i] }", order),
            (u32, "if a[i] > t { t = a[i] + u32(1) }", order),
            (u32, "if a[i] > t { t = a[k] }", order),
            (u32, "if a[i] > t && i > k { t = a[i] }", "compares a value with t beside another condition"),
            (u32, "if !(a[i] < t) { t = a[i] }", order),
            (u32, "if a[i] != t { t = a[i] }", order),
            (u32, "if a[i] > u32(3) { t = a[i] }", order),
            (u64, "t = w[i] - t", order),
            (u64, "t = t * 3 + w[i]", order),
            (u64, "t = (t ^ w[i]) + 1", order),
            (u64, "t = w[i]", order),
            (u64, "t = t << 1", order),
            (u64, "t = t + t", uses),
            (u64, "t = t + mixed(t)", uses),
            (u64, "t = t + (w[i] - t)", uses),
            (u64, "t = t + 1\n out[i] = a[t % n]", uses),
            (u64, "t = t + w[i]\n out[i] = u32(t & 7)", uses),
            (u64, "out[i] = u32(t & 7)\n t = t + w[i]", uses),
            (u64, "t = t + w[i]\n for j in 0..t { out[i] = out[i] + u32(1) }", order),
            (u64, "while t < k { t = t + 1 }", uses),
            (u64, "if t > k { out[i] = u32(1) }\n t = t + 1", uses),
            (u64, "x = t\n t = t + x", uses),
            (u64, "t = t + 1\n if u64(a[i]) < t { t = u64(a[i]) }", "combines values into t in two different ways"),
            (u64, "t = t + 1\n t = t ^ w[i]", "combines values into t in two different ways"),
            (u64 + "\nu = start", "t = t + u\n u = u + w[i]", uses.replace("t while", "u while")),
            (u64, "if w[i] < t { t = w[i] }", "certain to be below 2^32"),
            (u64, "x = u64(a[i]) - 1\n if x < t { t = x }", "certain to be below 2^32"),
            (u64, "if u64(a[i]) + 1 > t { t = u64(a[i]) + 1 }", "certain to be below 2^32"),
            ("t = i64(3)", "if i64(w[i]) > t { t = i64(w[i]) }", "compares i64 values with t"),
            ("t = u32(9)", "if a[i] < t && w[i] > k { t = a[i] }", "compares a value with t beside another condition. Put the comparison with t into an if"),
            ("t = u32(9)", "if w[i] > k && t < a[i] { t = a[i] }", "compares a value with t beside another condition"),
            ("t = u32(9)", "if w[i] > k && a[i] > u32(3) { t = a[i] }", order),
            ("t = u32(9)", "if a[i] < t || w[i] > k { t = a[i] }", order),
            (f32, "t = t + f[i]", "adds up f32 values in t, and their sum depends on the order"),
            (f32, "if f[i] > t { t = f[i] }", "compares f32 values with t, which the device can do only for integers"),
            ("t = 0.5", "t = t + 1.5", "adds up f64 values in t"),
            ("t = false", "if a[i] == u32(3) { t = true }", order),
        ):
            with self.subTest(body=body):
                plan = self.reduced(before, f"for i in 0..n {{ {body} }}", "print(t)")
                self.assertEqual(plan.loops[0][1], "refused", plan.loops)
                self.assertIn(reason, plan.loops[0][2])
        plan = self.reduced("t = start", "for i in 0..t { t = t + w[i] }")
        self.assertIn(uses, plan.loops[0][2])

    def test_grid(self):
        # Before the inner loop every thread of a row would add the value again.
        plan = self.reduced("t = start", "for y in 0..n { t = t + w[y]\n for x in 0..k { out[y * k + x] = a[x] * u32(3) } }", "print(t)")
        self.assertNotIn("two dimensions", plan.loops[0][2])
        plan = self.reduced("t = start", "for y in 0..n { for x in 0..k { t = t + u64(a[y * k + x]) } }", "print(t)")
        self.assertEqual(plan.loops[0][1:], ("accepted", "two dimensions"))

    def test_element_of_a_loop(self):
        # Each assignment to x also stores to the array.
        plan = self.reduced("d = array(n)", "for mut x in d { for i in 0..n { x = x + w[i] }\n print(k) }")
        self.assertEqual(plan.loops[1][1], "refused", plan.loops)

    def test_slots(self):
        plan = self.reduced("t = start\nu = u32(7)", "for i in 0..n { t = t & w[i]\n if a[i] < u { u = a[i] } }", "print(t)\nprint(u)")
        text = re.sub(r"(gpuTotals)\d+", r"\1", plan.rewritten.decode())
        self.assertIn("\ngpuTotals = array(2)\ngpuTotals[0] = ~0\ngpuTotals[1] = 4294967295\nif n == 0 || ", text)
        self.assertIn(" } else {\nt = t & gpuTotals[0]\nif u32(gpuTotals[1] & 4294967295) < u { u = u32(gpuTotals[1] & 4294967295) }\n}", text)
        self.assertRegex(text, r"w, a, mut gpuTotals\) \{ for i|a, w, mut gpuTotals\) \{ for i")

    def test_batch_waits_for_the_value(self):
        plan = self.reduced("t = start", "for step in 0..k { for i in 0..n { t = t + w[i] }\n for i in 0..n { out[i] = a[i] + u32(1) } }", "print(t)")
        self.assertIn("waits for the device in every step, because it needs the value of t in every step", plan.loops[0][2])


ROUNDED = "fn roundingReady() -> bool { return true }" in (Path(__file__).resolve().parent / "legal.vel").read_text()


class Rounding(Case):
    """One f64 operation that is rounded to f32 at once equals the f32 operation."""

    def decision(self, value):
        plan = self.body(f"for i in 0..n {{ r[i] = {value} }}", parameters="n: u64, d: f64, f: f32[], g: f32[], k: u32[], mut r: f32[]")
        return plan.loops[0][1:]

    @unittest.skipUnless(ROUNDED, "the shader does not write such operations yet")
    def test_accepted(self):
        for value in ("f32(f64(f[i]) * f64(g[i]))", "f32(f64(f[i]) + 0.5)", "f32(3.0 / f64(f[i]))", "f32(sqrt(f64(f[i])))",
                      "f32(f64(f[i] * f[i]) - f64(g[i]))", "f32(f64(f[i]) - 0.0)", "f32(f64(f32(f64(f[i]) * 0.25)) + f64(g[i]))"):
            with self.subTest(value):
                self.assertEqual(self.decision(value)[0], "accepted")

    def test_refused(self):
        for value in ("f32(f64(f[i]) * f64(g[i]) + f64(f[i]))", "f32(f64(f[i]) * 0.1)", "f32(f64(f[i]) * d)", "f32(f64(u64(k[i])) * f64(f[i]))",
                      "f32(f64(i) / f64(f[i]))", "f32(sqrt(f64(f[i]) + 1.0))", "f32(f64(f[i]) * 1e-40)", "f32(f64(f[i]) * 1e300)",
                      "f32(f64(f[i]) + 16777217.0)", "f32(f64(f[i]) * f64(g[i]) * 2.0)"):
            with self.subTest(value):
                decision, reason = self.decision(value)
                self.assertEqual(decision, "refused")
                self.assertIn("calculates with f64", reason)

    def test_integers_that_an_f64_does_not_hold(self):
        # An ordinary build rounds them twice, first to f64. Up to 2^53 once is enough.
        for limit, helper in ((1 << 53, 0), ((1 << 53) + 1, 1)):
            with self.subTest(limit):
                plan = self.body(f"for i in 0..n {{ r[i] = f32(f64(w[i] % {limit})) }}", parameters="n: u64, w: u64[], mut r: f32[]")
                self.assertEqual(plan.loops[0][1], "accepted")
                self.assertEqual(plan.assembly.count(b"(vela_float("), helper)


class Updates(Case):
    """Stores that combine a value with an element that iterations may share."""

    PARAMETERS = "a: u32[], w: u64[], n: u64, k: u64, mut bins: u32[], mut wide: u64[], mut small: u8[], mut g: f32[], mut out: u32[]"

    def planned(self, loop, **options):
        return self.body(loop, parameters=self.PARAMETERS, **options)

    def flags(self, plan):
        return [flags for flags, _, _, _ in plan.records()[:plan.kernels]]

    def test_accepted(self):
        for loop, calls in {
            "for i in 0..n { bins[w[i] % k] = bins[w[i] % k] + u32(1) }": 1,
            "for i in 0..n { j = w[i] % bins.len\n bins[j] = a[i] + bins[j] - u32(2) }": 1,
            "for i in 0..n { bins[k] = bins[k] + a[i] }": 1,
            "for i in 0..n { bins[i & 7] = bins[i & 7] ^ a[i] }": 1,
            "for i in 0..n { wide[w[i] >> 6] = wide[w[i] >> 6] | (1 << (w[i] & 63)) }": 1,
            "for i in 0..n { bins[w[i]] = bins[w[i]] + u32(1)\n bins[i] = bins[i] - a[i] }": 2,
            "for x in a { bins[u64(x)] = bins[u64(x)] + u32(1) }": 1,
            "for i in 0..n { wide[u64(a[i])] = wide[u64(a[i])] + 1 }": 1,
            "for i in 0..n { j = w[i] % k\n wide[j] = w[i] + wide[j] - 7 }": 1,
        }.items():
            with self.subTest(loop):
                plan = self.planned(loop)
                name = "wide" if "wide" in loop else "bins"
                self.assertEqual(plan.loops, [("work", "accepted", f"one dimension, first saves a copy of {name} because iterations may share its elements")])
                text = plan.assembly.decode()
                self.assertEqual(len(re.findall(r'^\s*\.ascii " *vela_change_(?!halves)', text, re.M)), calls)
                # The bridge saves an array that is read and changed.
                self.assertRegex(plan.rewritten.decode(), rf"!vx_gpu_0\(.*, mut {name}[,)]")
                self.assertEqual([flag & ~1 for flag in self.flags(plan)], [16])
                self.assertEqual(len(plan.records()), 2)

    def test_tables(self):
        # The bridge learns from the roles which arrays need a table.
        def roles(plan):
            return [int(role) & 16 for role in re.search(r"Lvela_gpu_roles0:\n\s*\.byte ([\d, ]+)", plan.assembly.decode())[1].split(", ")]
        plan = self.planned("for i in 0..n { bins[w[i]] = bins[w[i]] + u32(1)\n out[i] = a[i] * u32(3)\n wide[w[i]] = wide[w[i]] + 1 }")
        self.assertEqual(sum(roles(plan)), 32)
        # Iterations of these would have to share the budget of a thread.
        for loop in ("for i in 0..n { for j in 0..w[i] { bins[j] = bins[j] + u32(1) } }",
                     "for i in 0..n { j = w[i]\n while j > k { j = j >> 1 }\n bins[j] = bins[j] + u32(1) }"):
            with self.subTest(loop):
                plan = self.planned(loop)
                self.assertEqual([table for _, _, _, table in plan.records()], [0])
                self.assertEqual(sum(roles(plan)), 0)
        # Each record holds the index of its own version, and that one its own.
        plan = self.planned("for i in 0..n { bins[w[i]] = bins[w[i]] + u32(1) }\nfor i in 0..n { wide[w[i]] = wide[w[i]] + 1 }")
        self.assertEqual([table for _, _, _, table in plan.records()], [2, 3, 2, 3])
        # A thread holds back one change for each update, and at most 40.
        for count, tables in ((40, [1, 1]), (41, [0])):
            plan = self.planned("for i in 0..n { " + "\n ".join(f"bins[w[i] + {at}] = bins[w[i] + {at}] + u32(1)" for at in range(count)) + " }")
            self.assertEqual([table for _, _, _, table in plan.records()], tables)
        # Nothing else has this version.
        plan = self.planned("for i in 0..n { bins[i] = bins[i] + a[i] }")
        self.assertEqual([table for _, _, _, table in plan.records()], [0])

    def test_estimate(self):
        plan = self.planned("for i in 0..n { bins[w[i]] = bins[w[i]] + u32(1) }")
        # The update counts 4, and its index counts once.
        self.assertRegex(plan.rewritten.decode(), r"gpuTimes\d+\(n, 5\)")

    def test_grid(self):
        plan = self.planned("for y in 0..n { for x in 0..k { j = u64(a[y * k + x] & u32(255))\n bins[j] = bins[j] + u32(1) } }")
        self.assertRegex(plan.loops[0][2], "^two dimensions, first saves")
        # Every thread of a grid would repeat an update before the inner loop.
        plan = self.planned("for y in 0..n { bins[y & 7] = bins[y & 7] + u32(1)\n for x in 0..k { bins[x] = bins[x] + a[x] } }")
        self.assertRegex(plan.loops[0][2], "^one dimension, first saves")
        plan = self.planned("for y in 0..n { bins[y & 7] = bins[y & 7] + u32(1)\n for x in 0..k { out[y * k + x] = a[x] * u32(3) } }")
        self.assertIn("cannot prove that each iteration stores to its own element of", plan.loops[0][2])
        # The steps commute as well, so they are only more rows.
        plan = self.planned("for step in 0..9 { for i in 0..n { bins[w[i]] = bins[w[i]] + u32(1) } }")
        self.assertRegex(plan.loops[0][2], "^two dimensions, first saves")

    def test_own_elements_need_no_update(self):
        # With a proof, a plain store is faster and needs no atomic operation.
        for loop in ("for i in 0..n { bins[i] = bins[i] + a[i] }", "for i in 0..n { bins[i * k] = bins[i * k] + a[i] }"):
            with self.subTest(loop):
                plan = self.planned(loop)
                self.assertEqual(plan.loops, [("work", "accepted", "one dimension")])
                self.assertNotIn(b"vela_change", plan.assembly)
        # The attempt with the outer loop leaves no mark on the inner one.
        plan = self.planned("for y in 0..n { for x in 0..k { bins[x] = bins[x] + a[x] }\n print(y) }")
        self.assertEqual([loop[1] for loop in plan.loops], ["refused", "accepted"])
        self.assertNotIn(b"vela_change", plan.assembly)
        plan = self.planned("for y in 0..n { for x in 0..k { bins[x] = bins[x] + a[x] }\n small[y] = small[0] }")
        self.assertEqual([loop[1] for loop in plan.loops], ["refused", "accepted"])
        self.assertNotIn(b"vela_change", plan.assembly)

    def test_refused(self):
        unproved = "cannot prove that each iteration stores to its own element of bins"
        for loop, reason in {
            "j = w[i]\n bins[j] = bins[j] + u32(1)\n out[i] = bins[i]": "uses bins while combining values with its elements",
            "j = w[i]\n out[i] = bins[j]\n bins[j] = bins[j] + u32(1)": "uses bins while combining values with its elements",
            "j = w[i]\n bins[j] = bins[j] + bins[0]": "uses bins while combining values with its elements",
            "j = u64(bins[i])\n bins[j] = bins[j] + u32(1)": "uses bins while combining values with its elements",
            "j = w[i]\n if bins[j] < u32(9) { bins[j] = bins[j] + u32(1) }": "uses bins while combining values with its elements",
            "j = w[i]\n bins[j] = bins[j] + u32(1)\n bins[j] = bins[j] | a[i]": "combines values with elements of bins in two different ways",
            "j = w[i]\n bins[j] = bins[j] + u32(1)\n bins[i] = u32(0)": unproved,
            "j = w[i]\n bins[j] = bins[j + 1] + u32(1)": unproved,
            "j = w[i]\n bins[j] = bins[i] + u32(1)": unproved,
            "j = w[i]\n bins[j] = a[i] - bins[j]": unproved,
            "j = w[i]\n bins[j] = a[i] - (bins[j] + u32(1))": unproved,
            "j = w[i]\n bins[j] = bins[j] * u32(3)": unproved,
            "j = w[i]\n bins[j] = (bins[j] + u32(1)) * u32(3)": unproved,
            "j = w[i]\n bins[j] = (bins[j] ^ a[i]) + u32(1)": unproved,
            "j = w[i]\n bins[j] = bins[j] + bins[j]": "uses bins while combining values with its elements",
            "j = w[i]\n if a[i] > bins[j] { bins[j] = a[i] }": unproved,
            # Something between the two places could tell them apart. First the
            # index changes, by itself or through an array.
            "j = w[i]\n x = bins[j]\n if a[i] > u32(3) { j = 7 }\n bins[j] = x + u32(1)": unproved,
            "x = bins[small[i]]\n small[i] = 7\n bins[small[i]] = x + u32(1)": unproved,
            # Another update could mean the same element.
            "j = w[i]\n l = w[i + 1]\n x = bins[j]\n y = bins[l]\n bins[j] = x + u32(1)\n bins[l] = y + u32(1)": unproved,
            "j = w[i]\n x = bins[j]\n bins[i & 7] = bins[i & 7] + u32(1)\n bins[j] = x + u32(1)": unproved,
            # The store runs several times, or not at all after a load that may trap.
            "j = w[i]\n x = bins[j]\n for m in 0..k { bins[j] = x + u32(1) }": unproved,
            "j = w[i]\n x = bins[j]\n if a[i] > u32(3) { bins[j] = x + u32(1) }": unproved,
            "j = w[i]\n x = bins[j]\n if a[i] > u32(3) { continue }\n bins[j] = x + u32(1)": unproved,
            # The value is used elsewhere, or is not the one read.
            "j = w[i]\n x = bins[j]\n out[i] = x\n bins[j] = x + u32(1)": unproved,
            "j = w[i]\n x = bins[j]\n bins[j] = x + x": unproved,
            "j = w[i]\n x = bins[j]\n x = x + u32(1)\n bins[j] = x + u32(1)": unproved,
            "j = w[i]\n x = bins[j]\n bins[j] = a[i] - x": unproved,
            # Read once, but it has another value by then.
            "j = w[i]\n x = bins[j]\n x = a[i]\n bins[j] = x + u32(1)": unproved,
            "j = w[i]\n x = bins[j]\n if a[i] > u32(3) { x = a[i] }\n bins[j] = x + u32(1)": unproved,
            "j = w[i]\n x = bins[j] * u32(3)\n bins[j] = x + u32(1)": unproved,
            "j = w[i]\n x = bins[i]\n bins[j] = x + u32(1)": unproved,
            "j = w[i]\n x = bins[j]\n j = j + 1\n bins[j] = x + u32(1)": unproved,
            "j = w[i]\n small[j] = u64(u32(small[j]) + u32(1)) & 255": "cannot prove that each iteration stores to its own element of small",
            "j = w[i]\n small[j] = small[j] | 1": "which the device cannot do for u8[]. Use u32[]",
            "j = w[i]\n g[j] = g[j] + f32(1.0)": "adds up f32 values in elements of g, and their sum depends on the order",
        }.items():
            with self.subTest(loop):
                plan = self.planned(f"for i in 0..n {{ {loop} }}")
                self.assertEqual(plan.loops[0][1], "refused", plan.loops)
                self.assertIn(reason, plan.loops[0][2])
                self.assertEqual(plan.kernels, 0, plan.loops)

    def test_waits_in_a_batch(self):
        plan = self.planned("for step in 0..9 { for i in 0..n { bins[w[i]] = bins[w[i]] + u32(1) }\n for i in 0..n { out[i] = out[i] * u32(3) } }")
        self.assertEqual(plan.loops[0][1:], ("refused", "waits for the device in every step, because it combines values with shared elements of an array"))
        self.assertEqual([loop[1] for loop in plan.loops[1:]], ["accepted", "accepted"])


class Lengths(Case):
    """The length of a string is a number that the loop cannot change."""

    PARAMETERS = "name: string, other: string, names: stringVector, a: u32[], n: u64, mut out: u32[]"
    SHARED = ("for i in 0..n { out[i] = a[i] * u32(3) + u32(name.len) }",
              "for i in 0..n { out[i + name.len] = a[i] * u32(3) + u32(other.len) }",
              "for i in 0..n { out[i * name.len] = a[i] * u32(3) }",
              "for i in name.len..n { out[i] = a[i] * u32(3) }",
              "for i in 0..name.len * 1000 { out[i] = a[i] * u32(3) }",
              "for i in 0..n { for k in 0..name.len { out[i] = out[i] + a[i] * u32(k) } }",
              "for y in 0..n { for x in 0..name.len { out[y * name.len + x] = a[x] * u32(y) } }")

    def lengths(self, loop, before=""):
        return self.body(loop, parameters=self.PARAMETERS, before=before)

    def test_accepted(self):
        for loop in self.SHARED:
            with self.subTest(loop):
                plan = self.lengths(loop)
                self.assertEqual(plan.loops[0][1], "accepted", plan.loops)
                call = re.search(r"!vx_gpu_0\((.*?)\) \{ for", plan.rewritten.decode())[1]
                self.assertIn("name.len", call)
                # The kernel gets the number, never the string.
                self.assertNotRegex(call, r"\bname\b(?!\.len)|\bother\b(?!\.len)")
        plan = self.lengths("for s in names { for i in 0..n { out[i] = out[i] * u32(3) + u32(s.len) } }")
        self.assertEqual([loop[1] for loop in plan.loops], ["refused", "accepted"])
        # Each dispatch evaluates the length again.
        plan = self.lengths('for step in 0..3 { s = s + "x"\n for i in 0..n { out[i] = out[i] * u32(3) + u32(s.len) } }', before="s = name")
        self.assertEqual([loop[1] for loop in plan.loops], ["refused", "accepted"])

    def test_refused(self):
        for reason, loop, before in (
            ("assigns s, which is declared outside", 'for i in 0..n { out[i] = a[i] + u32(s.len)\n s = "xy" }', "s = name"),
            ("assigns s, which is declared outside", 'for i in 0..n { out[i] = a[i] + u32(s.len)\n if i == 9 { s = other } }', "s = name"),
            ("assigns s, which is declared outside", 'for i in 0..n { s = s + "x"\n out[i] = a[i] + u32(s.len) }', "s = name"),
            ("creates s, which is a string", "for i in 0..n { s = text(i)\n out[i] = a[i] + u32(s.len) }", ""),
            ("uses names, which is a vector", "for i in 0..n { out[i] = a[i] + u32(names.len) }", ""),
        ):
            with self.subTest(loop):
                plan = self.lengths(loop, before)
                self.assertEqual(plan.kernels, 0, plan.loops)
                self.assertIn(reason, plan.loops[0][2])

    def test_waits_in_a_batch(self):
        plan = self.lengths("for step in 0..9 { for i in 0..n { out[i] = out[i] * u32(3) + u32(name.len) } }")
        self.assertIn("uses name.len. Copy it into a local before the loop", plan.loops[0][2])
        plan = self.lengths("size = u32(name.len)\n for step in 0..9 { for i in 0..n { out[i] = out[i] * u32(3) + size } }")
        self.assertEqual(plan.loops[0][2], "waits for the device once, after the last step")

    @uses_device
    def test_same_result_as_the_cpu(self):
        source = self.work / "lengths.vel"
        loops = "\n".join(self.SHARED)
        source.write_text(f"""
fn work(name: string, other: string, a: u32[], n: u64, mut out: u32[]) {{
{loops}
}}
fn main() {{
    a = u32s(70000)
    for i in 0..a.len {{ a[i] = u32(i) * u32(40503) }}
    names = stringVector()
    push(mut names, "")
    push(mut names, "x")
    push(mut names, "P6")
    push(mut names, "gr\u00fc\u00dfe")
    push(mut names, "a longer name, 32 bytes in total")
    word = ""
    for k in 0..names.len {{
        out = u32s(70000)
        work(names[k], word, a, 2000, mut out)
        word = word + names[k]
        for i in 0..out.len {{ out[i] = out[i] * u32(5) + u32(word.len) }}
        sum = 0
        for i in 0..out.len {{ sum = sum * 31 + u64(out[i]) }}
        print(sum)
    }}
}}
""", encoding="utf-8")
        built = []
        for flag in ((), ("--with-gpu",)):
            built.append(self.work / f"lengths{len(flag)}")
            done = subprocess.run([ROOT / "vela", "build", source, *flag, "-o", built[-1]], capture_output=True, text=True, env=environment())
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        want = subprocess.run([built[0]], capture_output=True, text=True, env=environment())
        self.assertEqual((want.returncode, len(want.stdout.split())), (0, 5), want.stderr)
        for mode in ("off", "force"):
            got = subprocess.run([built[1]], capture_output=True, text=True, env={**environment(), "VELA_GPU": mode, "VELA_GPU_TRACE": "1"})
            self.assertEqual((got.returncode, got.stdout), (0, want.stdout), got.stderr)
        # Most loops run for most lengths. A zero stride stays on the CPU.
        if not mac().reason:
            self.assertGreater(len(re.findall(r"dispatch kernel=\w+ place=work", got.stderr)), 20, got.stderr)


class Bytes(Case):
    """A loop may read the bytes of a string like those of a u8[]."""

    PARAMETERS = "name: string, other: string, names: stringVector, n: u64, start: u64, mut out: u32[]"
    # The start values, the loop and the result.
    LOOPS = (
        ("t = start", "for i in 0..name.len { if name[i] == 101 { t = t + 1 } }", "t"),
        ("t = start", "for c in name { t = t + c * c }", "t"),
        ("t = start", "for i in 1..name.len { if name[i] == 32 && name[i - 1] != 32 { t = t + 1 } }", "t"),
        ("m = u32(start & 255)", "for i in 0..name.len { if u32(name[i]) > m { m = u32(name[i]) } }", "u64(m)"),
        ("t = start", "if name.len == other.len { for i in 0..name.len { if name[i] != other[i] { t = t + 1 } } }", "t"),
        ("", "for i in 0..name.len { out[i] = u32(name[i]) * u32(3) + u32(i) }", "u64(out[0])"),
        ("", "if name.len > 0 { for i in 0..n { out[i] = u32(name[i % name.len]) * u32(7) + u32(5) } }", "u64(out[n - 1])"),
    )

    def read(self, loop, before="", after=""):
        return self.body(loop + "\n" + after, parameters=self.PARAMETERS, before=before)

    def test_accepted(self):
        for before, loop, result in self.LOOPS:
            with self.subTest(loop):
                plan = self.read(loop, before, f"print({result})")
                self.assertEqual(plan.kernels, 1, plan.loops)
                self.assertRegex(plan.rewritten.decode(), r"extern fn vx_gpu_0\(.*, a\d+: string\b")
                self.assertNotRegex(plan.rewritten.decode(), r"mut a\d+: string")

    def test_checks(self):
        # The length of the same string proves an index. Another one does not.
        self.assertNotIn(b"trap |= 1u", self.read("for i in 0..name.len { out[i % n] = u32(0)\n}\nfor i in 0..name.len { out[0] = u32(0) }\n"
                                                  "for i in 0..name.len { t = t + u64(name[i]) * 3 }", "t = start", "print(t)").assembly.split(b"kernel void")[-1])
        for loop in ("for i in 0..other.len { t = t + name[i] * 3 }", "for i in 0..n { t = t + name[i] * 3 }", "for i in 0..name.len { t = t + name[i + 1] * 3 }"):
            with self.subTest(loop):
                plan = self.read(loop, "t = start", "print(t)")
                self.assertEqual(plan.kernels, 1, plan.loops)
                self.assertRegex(plan.assembly, rb"trap \|= 1u|, trap\)")

    def test_refused(self):
        for reason, loop, before in (
            ("creates s, which is a string", "for i in 0..n { s = text(i)\n out[i] = u32(s[0]) + u32(3) }", ""),
            ("assigns s, which is declared outside", 'for i in 0..n { out[i] = u32(s[0]) + u32(3)\n s = s + "x" }', "s = name"),
            ("creates s, which is a string", "for i in 0..n { s = names[i]\n out[i] = u32(s[0]) + u32(3) }", ""),
        ):
            with self.subTest(loop):
                plan = self.read(loop, before)
                self.assertEqual(plan.kernels, 0, plan.loops)
                self.assertIn(reason, plan.loops[0][2])
        plan = self.read("for step in 0..9 { for i in 0..n { out[i] = out[i] * u32(3) + u32(name[i]) } }")
        self.assertIn("uses name, which is a string", plan.loops[0][2])

    def test_same_result_as_the_cpu(self):
        work = "\n".join(f"fn work{at}({self.PARAMETERS}) {{\n{before}\n{loop}\nprint({result})\n}}" for at, (before, loop, result) in enumerate(self.LOOPS))
        calls = "\n".join(f"work{at}(name, other, names, 500, start, mut out)" for at in range(len(self.LOOPS)))
        source = self.work / "bytes.vel"
        source.write_text(f"""
{work}
fn all(name: string, other: string, start: u64) {{
    names = stringVector()
    out = u32s(200000)
    {calls}
    sum = 0
    for i in 0..out.len {{ sum = sum * 31 + u64(out[i]) }}
    print(sum)
}}
// The loop is the last place that needs the string.
fn last(n: u64) -> u64 {{
    s = text(n) + " bytes, made here, " + text(n * 7)
    t = 0
    for i in 0..s.len {{ t = t + s[i] * (i + 1) }}
    return t
}}
fn main() {{
    all("", "x", 0)
    all("a literal, seen by the device", "a Literal, seen By the device", 3)
    all("grüße", "", 18446744073709551615)
    word = "the quick  brown fox e"
    turn = 0
    while turn < 13 {{
        word = word + word
        turn = turn + 1
        // Both sides of the size from which memory is not copied.
        if turn > 10 {{ all(word, word + "", turn) }}
    }}
    for k in 0..5 {{ print(last(k * 1234567)) }}
    // The program cannot write to these pages, so they are copied at any size.
    big = "{"The quick brown fox. " * 5000}"
    t = 0
    for i in 0..big.len {{ t = t + big[i] * (i + 1) }}
    print(t)
}}
""", encoding="utf-8")
        built = []
        for flag in ((), ("--with-gpu",)):
            built.append(self.work / f"bytes{len(flag)}")
            done = subprocess.run([ROOT / "vela", "build", source, *flag, "-o", built[-1]], capture_output=True, text=True, env=environment())
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        want = subprocess.run([built[0]], capture_output=True, text=True, env=environment())
        self.assertEqual((want.returncode, len(want.stdout.split())), (0, 6 * (len(self.LOOPS) + 1) + 6), want.stderr)
        for mode in ("off", "force"):
            got = subprocess.run([built[1]], capture_output=True, text=True, env={**environment(), "VELA_GPU": mode, "VELA_GPU_TRACE": "1"})
            self.assertEqual((got.returncode, got.stdout), (0, want.stdout), got.stderr)
        if not mac().reason:
            self.assertNotIn("reason=", got.stderr)
            # An empty string has no iterations, and strings of different lengths are not compared.
            self.assertEqual(len(re.findall(r"dispatch kernel=\w+ place=(?:work\d|last)", got.stderr)), 5 * len(self.LOOPS) - 1 + 5, got.stderr)
            self.assertRegex(got.stderr, r"place=work0 n=180224 .* zero_copy=1 ")
            self.assertRegex(got.stderr, r"place=main n=105000 .* zero_copy=0 copied_bytes=105008")

    # s = s + x extends s where it stands if there is room behind it, also
    # while an older string still uses the same memory.
    GROWING = """import scan
fn show(s: string) {
    out = u32s(s.len)
    for i in 0..out.len { out[i] = u32(s[i]) * u32(7) + u32(i) }
    sum = 0
    i = 0
    while i < out.len {
        sum = (sum * 31 + u64(out[i])) & 1152921504606846975
        i = i + 1
    }
    print(text(s.len) + " " + text(sum))
}
fn grown(r: u64) -> string {
    b = heap(3001)
    i = 0
    while i < b.len {
        b[i] = 97 + (i * 7 + r) % 26
        i = i + 1
    }
    made = scan.asText(freeze(b))
    return made.value
}
fn main() {
    s = ""
    for r in 0..40 {
        s = s + grown(r)
        show(s)
    }
    kept = s
    for r in 0..20 {
        s = s + "x"
        show(s)
        show(kept)
        part = slice(s, r * 500, s.len - r * 300)?
        show(part)
        kept = kept + part
    }
    show(text(18446744073709551615))
    words = stringVector()
    push(mut words, "one of several strings")
    push(mut words, s)
    for word in words { show(word) }
    b = heap(70000)
    i = 0
    while i < b.len {
        b[i] = 65 + i % 26
        i = i + 1
    }
    whole = freeze(b)
    show(scan.asText(whole)?)
    show(scan.asText(whole)?)
}
"""

    def test_growing_strings(self):
        source = self.work / "growing.vel"
        source.write_text(self.GROWING)
        built = []
        for flag in ((), ("--with-gpu",)):
            built.append(self.work / f"growing{len(flag)}")
            done = subprocess.run([ROOT / "vela", "build", source, *flag, "-o", built[-1]], capture_output=True, text=True, env=environment())
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        want = subprocess.run([built[0]], capture_output=True, text=True, env=environment())
        self.assertEqual((want.returncode, len(want.stdout.splitlines())), (0, 40 + 3 * 20 + 1 + 2 + 2), want.stderr)
        got = subprocess.run([built[1]], capture_output=True, text=True, env={**environment(), "VELA_GPU": "force", "VELA_GPU_TRACE": "1"})
        self.assertEqual((got.returncode, got.stdout), (0, want.stdout), got.stderr)
        if not mac().reason:
            self.assertNotIn("reason=", got.stderr)
            self.assertEqual(len(re.findall(r"dispatch kernel=\w+ place=show", got.stderr)), 40 + 3 * 20 + 1 + 2 + 2, got.stderr)
            self.assertRegex(got.stderr, r"place=show .* zero_copy=[12]")


class Text(Case):
    def test_text_that_looks_like_loops(self):
        plan = self.plan("""
// for i in 0..n { out[i] = 1 }
fn work(a: u32[], mut out: u32[]) -> string { // {
    s = "for i in 0..n { out[i] = 1 } \\" } }"
    for i in 0..a.len { // } for j in 0..9 {
        c = '}'  // '{'
        if c == '{' || c == '"' || c == '\\'' { continue } // }}}
        out[i] = a[i] * u32(c)
    } // } "
    return s + "é {"
}
fn main() { print("for i in 0..3 { }") }
""")
        self.assertEqual(plan.kernels, 1)

    def test_loops_on_one_line(self):
        plan = self.plan("fn work(k: u32, mut a: u32[]) { if a.len > 3 { for i in 0..a.len { a[i] = a[i] * k } } else "
                         "{ for i in 0..a.len { a[i] = a[i] + k } } }\nfn main() { print(1) }")
        self.assertEqual(plan.kernels, 2)

    def test_header_over_lines_and_returns(self):
        source = ("fn work(k: u32, mut a: u32[]) {\r\n    for i in 0 .. // first\r\n        a.len\r\n"
                  "    { // body\r\n        a[i] = a[i] * k\r\n    }\r\n}\r\nfn main() { print(1) }\r\n")
        self.assertEqual(self.plan(source).kernels, 1)

    def test_names(self):
        # Introduced names must differ from every name of the program, and
        # locals of sibling blocks may reuse a name with another type.
        plan = self.plan("""
const limit = 7
struct kernel { device: u64 }
fn gpuTimes40(a: u64) -> u64 { return a }
fn gpuSpan(a: u64) -> u64 { return a + limit }
fn work(a: u32[], view: u64, mut device: u32[]) {
    gpuPlus41 = u32(view & 255)
    for constant in 0..a.len {
        if a[constant] > gpuPlus41 {
            t = a[constant] + u32(1)
            device[constant] = t
        } else {
            t = constant & limit
            device[constant] = u32(t)
        }
    }
    for constant in 0..a.len {
        limit = constant + 1
        device[constant] = u32(limit & 255)
    }
}
fn main() { print(gpuSpan(gpuTimes40(1))) }
""")
        self.assertEqual(plan.kernels, 2)
        for number in range(200):
            name = f"gpuTimes{number}"
            self.assertLessEqual(len(re.findall(rf"fn {name}\(", plan.rewritten.decode())), 1)

    def test_modules(self):
        plan = self.plan("import shade\nfn main() {\n    a = u32s(100)\n    shade.fill(mut a)\n    print(u64(a[9]))\n}\n",
                         shade="const gain = 3\nfn tone(x: u64) -> u32 { return u32(x * gain & 255) }\n"
                               "fn fill(mut a: u32[]) {\n    for i in 0..a.len { a[i] = tone(i) }\n}\n")
        self.assertEqual(plan.loops, [("shade_fill", "accepted", "one dimension")])

    def test_only_listed_functions(self):
        loop = "for i in 0..a.len { a[i] = half(a[i]) + u32(1) }"
        flat = self.bundle(f"fn half(x: u32) -> u32 {{ return x / u32(2) }}\nfn key(mut a: u32[]) {{ {loop} }}\n"
                           f"fn keys(mut a: u32[]) {{ {loop} }}\nfn main() {{ print(1) }}\n")
        for text, expected in {"keys lib.keys\n": ["keys"], "main main\nkey key": ["key"], "main main\nkey": ["key"], "key\r\nkeys\r\n": ["key", "keys"], "": [],
                               "\n\n": [], " key": [], "other key\n": [], "ke y\nkeysx keys\n": []}.items():
            with self.subTest(text=text):
                (self.work / "names").write_bytes(text.encode())
                plan = run_planner(self.work, flat, self.work / "names")
                self.assertEqual([loop[0] for loop in plan.loops], expected)
                self.assertEqual(plan.kernels, len(expected))
                if not expected:
                    self.assertEqual((plan.rewritten, plan.assembly), (flat, b""))
        with self.assertRaisesRegex(AssertionError, "planner failed"):
            run_planner(self.work, flat, self.work / "missing")
        with self.assertRaisesRegex(AssertionError, "planner failed"):
            run_planner(self.work, flat, self.work)

    def test_no_loops(self):
        plan = self.plan("fn main() { print(1) }")
        self.assertEqual(plan.loops, [])


class Corpus(Case):
    def test_every_program_in_the_tree(self):
        paths = [p for d in ("examples", "apps", "bench") for p in sorted((ROOT / d).rglob("*.vel"))]
        self.assertGreater(len(paths), 50)

        def one(path):
            with tempfile.TemporaryDirectory() as work:
                work = Path(work).resolve()
                done = subprocess.run([TOOLS / "vela-bundle", "--hosted", ROOT, path], capture_output=True, timeout=120)
                if done.returncode:
                    return None  # a module without main, or a foreign adapter
                plan = run_planner(work, done.stdout)
                if plan.kernels == 0:
                    return "" if plan.rewritten == done.stdout else f"{path} changed without a kernel"
                problem = compiles(plan.path, "--gpu")
                if problem and not compiles(plan.path.parent / "program.vel", "--hosted"):
                    return f"{path}: {problem}"
                return ""

        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(one, paths))
        self.assertEqual([r for r in results if r], [])
        self.assertGreater(results.count(""), 30)


class Run(Case):
    @uses_device
    def test_cpu_path_and_device_agree(self):
        source = self.work / "shapes.vel"
        source.write_text("""
fn scale(a: u32[], k: u32, mut out: u32[]) {
    for i in 0..a.len { out[a.len - 1 - i] = a[i] * k + u32(i & 1023) }
}
fn table(w: u64, h: u64, mut out: u32[]) {
    for y in 0..h { for x in 0..w { out[y * w + x] = out[y * w + x] ^ u32((x * 31 + y * 17) & 65535) } }
}
fn spread(n: u64, step: u64, mut out: u32[]) {
    for i in 0..n { out[i * step] = out[i * step] + u32(i & 7) + u32(1) }
}
fn overlap(w: u64, h: u64, stride: u64, mut out: u32[]) {
    for y in 0..h { for x in 0..w { out[y * stride + x] = out[y * stride + x] * u32(3) + u32(x + y & 15) } }
}
fn show(a: u32[]) {
    sum = 0
    for i in 0..a.len { sum = sum * 31 + u64(a[i]) }
    print(sum)
}
fn main() {
    a = u32s(70000)
    for i in 0..a.len { a[i] = u32(i * 40503) }
    out = u32s(70000)
    scale(a, u32(7), mut out)
    show(out)
    table(200, 350, mut out)
    show(out)
    spread(10000, 7, mut out)
    overlap(200, 300, 210, mut out)
    show(out)
    // A stride of zero and rows longer than their stride store more than
    // once to an element. All of these have to stay on the CPU.
    spread(100, 0, mut out)
    overlap(200, 300, 199, mut out)
    overlap(200, 300, 0, mut out)
    show(out)
}
""")
        flagged = self.work / "flagged"
        ordinary = subprocess.run([ROOT / "vela", "run", source], capture_output=True, text=True, env=environment())
        self.assertEqual(ordinary.returncode, 0, ordinary.stderr)
        subprocess.run([ROOT / "vela", "build", source, "--with-gpu", "-o", flagged], check=True, capture_output=True, env=environment())
        for mode in ("off", "force"):
            done = subprocess.run([flagged], capture_output=True, text=True, env={**environment(), "VELA_GPU": mode, "VELA_GPU_TRACE": "1"})
            self.assertEqual((done.returncode, done.stdout), (0, ordinary.stdout), done.stderr)
        if mac().reason:
            self.skipTest("compared on the CPU only, " + mac().reason)
        places = re.findall(r"dispatch kernel=\w+ place=(\w+)", done.stderr)
        self.assertEqual(places, ["main", "scale", "table", "spread", "overlap"], done.stderr)


if __name__ == "__main__":
    unittest.main()
