"""Run generated Metal on the device and compare every element with the CPU.

The programs are ordinary Vela. testing/fixture.vel plans each k_ and c_
function, testing/device.m runs the kernels, and the same source compiled by
./vela gives the expected values. Each thread reports its own fault here, so
one bad element hides no other.
"""
import itertools
import os
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import tempfile
import unittest

from metal import environment, needs_device, start_again

GPU = Path(__file__).resolve().parent
ROOT = GPU.parents[3]
MODULES = ["scanner", "declarations", "types", "syntax", "literals", "tree", "affine", "core/decimal",
           "gpu/program", "gpu/typing", "gpu/indices", "gpu/spelling", "gpu/budget", "gpu/facts",
           "gpu/expressions", "gpu/statements", "gpu/reduce", "gpu/combine", "gpu/scatter", "gpu/tables", "gpu/updates", "gpu/weights",
           "gpu/ranges", "gpu/linear", "gpu/bounds", "gpu/values", "gpu/quick", "gpu/libraries", "gpu/shader", "gpu/prelude", "gpu/table", "gpu/testing/fixture"]
BOUNDS, DIVIDE, RANGE, FLOAT, LONG = 1, 2, 3, 4, 5
TOP = 2**64 - 1
CODES = {"u8[]": ("B", 1), "u32[]": ("I", 4), "f32[]": ("I", 4), "u64[]": ("Q", 8)}
MAKERS = {"u8[]": "heap", "u32[]": "u32s", "f32[]": "f32s", "u64[]": "array"}


def run(command, **options):
    done = start_again(lambda: subprocess.run([str(part) for part in command], capture_output=True, timeout=300, **options))
    if done.returncode:
        raise AssertionError(f"{command[0]} failed\n{done.stdout.decode()}{done.stderr.decode()}")
    return done.stdout


def pack(kind, values):
    code, _ = CODES[kind]
    return struct.pack(f"<{len(values)}{code}", *values)


class Comparison(unittest.TestCase):
    """Report the first differences of long lists instead of a complete diff."""
    def setUp(self):
        self.addTypeEqualityFunc(list, self.same_lists)

    def same_lists(self, got, want, msg=None):
        if got == want:
            return
        places = [i for i, (x, y) in enumerate(zip(got, want)) if x != y]
        first = ", ".join(f"[{i}] {got[i]!r:.400} != {want[i]!r:.400}" for i in places[:4])
        self.fail(f"{msg or 'lists'}: lengths {len(got)} and {len(want)}, {len(places)} differences, {first}")


class Program:
    """One Vela source, built for the CPU and for the device."""
    fixture = None
    work = None
    floats = False  # whether quick versions may use f32

    @classmethod
    def prepare(cls):
        if cls.fixture is None:
            cls.work = tempfile.TemporaryDirectory()
            tool = Path(cls.work.name) / "tool"
            tool.mkdir()
            for name in MODULES:
                shutil.copy(GPU.parent / f"{name}.vel", tool)
            # QUICK_FLOATS=1 tests the quick versions of f32 code before they are on.
            if os.environ.get("QUICK_FLOATS"):
                values = tool / "values.vel"
                values.write_text(values.read_text().replace("fn floatsReady() -> bool { return false }", "fn floatsReady() -> bool { return true }"))
            run([ROOT / "vela", "build", tool / "fixture.vel", "-o", tool / "fixture"], env=environment())
            cls.floats = "fn floatsReady() -> bool { return true }" in (tool / "values.vel").read_text()
            cls.fixture = tool / "fixture"

    def __init__(self, source):
        self.prepare()
        self.root = Path(tempfile.mkdtemp(dir=self.work.name))
        self.kernels = {}
        for name, inputs in re.findall(r"^fn ([kc]_\w+)\((.*?)\)", source, re.M):
            self.kernels[name] = [(part.split(":")[0].split()[-1], part.split(":")[1].strip(), "mut " in part)
                                  for part in inputs.split(",")]
        self.order = list(self.kernels)
        program = self.root / "program.vel"
        program.write_text(source + self.driver())
        self.cpu = self.root / "cpu"
        self.metal = self.root / "program.metal"
        table = self.root / "table.s"
        run([ROOT / "vela", "build", program, "-o", self.cpu], env=environment())
        run([self.fixture, program, self.metal, table])
        run(["/usr/bin/as", table, "-o", self.root / "table.o"])
        self.device = self.root / "device"
        run(["clang", "-O1", "-fobjc-arc", "-Wall", "-Werror", "-I", ROOT / "tools/darwin/gpu", GPU / "testing/device.m",
             self.root / "table.o", "-framework", "Metal", "-framework", "Foundation", "-o", self.device])

    def driver(self):
        """A main that reads the arguments of one kernel and writes its arrays."""
        lines = ["""
fn wordAt(data: u8[], at: u64, size: u64) -> u64 {
    w = 0
    for j in 0..size { w = w | (data[at+j] << (8*j)) }
    return w
}
fn keepWord(mut data: u8[], at: u64, size: u64, w: u64) {
    for j in 0..size { data[at+j] = (w >> (8*j)) & 255 }
}
fn main() {
    data = thaw(readBlob(arg(2))?)
    at = 0
    used = 0
    kept = heap(data.len)"""]
        for name, parameters in self.kernels.items():
            lines.append(f'    if arg(1) == "{name}" {{')
            call = []
            for key, kind, mutable in parameters:
                lines.append(f"        w_{key} = wordAt(data, at, 8)\n        at = at + 8")
                call.append(("mut " if mutable else "") + "p_" + key)
                if kind in CODES:
                    size = CODES[kind][1]
                    item = {"u8[]": "w", "u64[]": "w", "u32[]": "u32(w)", "f32[]": "f32FromBits(u32(w))"}[kind]
                    lines.append(f"""        p_{key} = {MAKERS[kind]}(w_{key})
        for i in 0..w_{key} {{
            w = wordAt(data, at + i*{size}, {size})
            p_{key}[i] = {item}
        }}
        at = at + w_{key}*{size}""")
                else:
                    value = {"u64": "W", "i64": "i64(W)", "u32": "u32(W)", "f32": "f32FromBits(u32(W))", "bool": "W != 0"}[kind]
                    lines.append(f"        p_{key} = " + value.replace("W", "w_" + key))
            lines.append(f"        {name}({', '.join(call)})")
            for key, kind, mutable in parameters:
                if mutable:
                    size = CODES[kind][1]
                    item = {"u8[]": "V", "u64[]": "V", "u32[]": "u64(V)", "f32[]": "u64(f32Bits(V))"}[kind]
                    lines.append(f"""        for i in 0..w_{key} {{ keepWord(mut kept, used + i*{size}, {size}, {item.replace("V", f"p_{key}[i]")}) }}
        used = used + w_{key}*{size}""")
            lines.append("    }")
        lines.append("""    done = heap(used)
    for i in 0..used { done[i] = kept[i] }
    writeBlob(arg(3), freeze(done))?
}
""")
        return "\n".join(lines)

    def request(self, name, values):
        data = b""
        assert len(values) == len(self.kernels[name]), name
        for (_, kind, _), value in zip(self.kernels[name], values):
            if kind in CODES:
                data += struct.pack("<Q", len(value)) + pack(kind, value)
            else:
                data += struct.pack("<Q", value)
        return data

    def outputs(self, name, values, data):
        results = []
        for (_, kind, mutable), value in zip(self.kernels[name], values):
            if mutable:
                size = len(value) * CODES[kind][1]
                results.append(list(struct.unpack(f"<{len(value)}{CODES[kind][0]}", data[:size])))
                data = data[size:]
        assert data == b""
        return results

    def on_cpu(self, name, values, status=0):
        given = self.root / "input"
        answer = self.root / "output"
        given.write_bytes(self.request(name, values))
        done = subprocess.run([self.cpu, name, given, answer], capture_output=True, timeout=60)
        if done.returncode != status:
            raise AssertionError(f"{name} exited {done.returncode}: {done.stderr.decode()}")
        return self.outputs(name, values, answer.read_bytes()) if status == 0 else None

    def on_device(self, name, values, threads, first=0, inner=(0, 0), version=None):
        head = struct.pack("<5Q", self.order.index(name), first, threads, *inner)
        mode = [version] if isinstance(version, str) else version or []
        data = run([self.device, *mode], input=head + self.request(name, values))
        count = threads * (inner[1] if inner != (0, 0) else 1)
        faults = struct.unpack(f"<{count}I", data[:4*count])
        return list(faults), self.outputs(name, values, data[4*count:])

    def unfinished(self, name, values, threads, first=0, inner=(0, 0)):
        """How many threads run the checked version. With two dimensions, whether any does."""
        if f"quick_k{self.order.index(name)}(args" not in self.metal.read_text():
            return threads
        head = struct.pack("<5Q", self.order.index(name), first, threads, *inner)
        count = threads * (inner[1] if inner != (0, 0) else 1)
        data = run([self.device, "quick"], input=head + self.request(name, values))
        return struct.unpack(f"<{count}I", data[:4*count]).count(99)


WORDS = sorted({0, 1, 2, 3, 5, 7, 10, 31, 32, 33, 63, 64, 65, 127, 255, 256, 1000, 2**31 - 1, 2**31, 2**32 - 1, 2**32,
                2**32 + 1, 2**53 - 1, 2**53, 2**53 + 1, 2**62, 2**63 - 1, 2**63, 2**63 + 1, TOP - 255, TOP - 6, TOP - 1, TOP})
HALVES = sorted({w & 0xffffffff for w in WORDS} | {0x7fffffff, 0x80000000, 0xfffffffe, 0xffff, 0x10000})
SIZES = [0, 1, 2, 0x12345, 0x7ffffe, 0x7fffff, 0x800000, 0x800001, 0xffffff, 0x1000000, 0x0d000000, 0x1f800000, 0x20000000, 0x33800000, 0x34000000,
         0x3effffff, 0x3f000000, 0x3f7fffff, 0x3f800000, 0x3f800001, 0x40000000, 0x40400000, 0x42fe0000, 0x437f0000, 0x4b000000, 0x4b7fffff,
         0x4b800000, 0x4b800001, 0x4effffff, 0x4f000000, 0x4f800000, 0x5effffff, 0x5f000000, 0x5f7fffff, 0x5f800000, 0x60000000,
         0x7f000000, 0x7f7fffff, 0x7f800000, 0x7f800001, 0x7fbfffff, 0x7fc00000, 0x7fffffff]
FLOATS = SIZES + [size | 0x80000000 for size in SIZES]
rng = random.Random(20270101)


def word():
    return rng.getrandbits(64) >> rng.choice((0, 0, 1, 11, 32, 33, 48, 60))


def half():
    return rng.getrandbits(32) >> rng.choice((0, 0, 1, 8, 16, 28))


def real():
    """Bits of an f32, most of them close enough to others to interact."""
    if rng.random() < 0.2:
        return rng.getrandbits(32)
    return rng.getrandbits(1) << 31 | rng.choice((rng.randrange(1, 40), rng.randrange(100, 160))) << 23 | rng.getrandbits(23)


def pairs(edges, make, extra=4000):
    both = list(itertools.product(edges, edges)) + [(make(), make()) for _ in range(extra)]
    return [a for a, _ in both], [b for _, b in both]


def tiny(bits):
    return 0 < bits & 0x7fffffff < 0x00800000


def odd(bits):
    """Whether the device may not touch this f32, which is subnormal or NaN."""
    size = bits & 0x7fffffff
    return 0 < size < 0x00800000 or size > 0x7f800000


INTEGER = {"add": "+", "sub": "-", "mul": "*", "and": "&", "or": "|", "xor": "^", "shl": "<<", "shr": ">>", "div": "/", "rem": "%"}
COMPARE = {"lt": "<", "gt": ">", "le": "<=", "ge": ">=", "eq": "==", "ne": "!="}


def scalar_source():
    lines = []
    for name, op in INTEGER.items():
        count = "b[i]" if name in ("shl", "shr") else "i64(b[i])"
        lines.append(f"fn k_u64_{name}(a: u64[], b: u64[], mut out: u64[]) {{\n    for i in 0..a.len {{ out[i] = a[i] {op} b[i] }}\n}}")
        lines.append(f"fn k_i64_{name}(a: u64[], b: u64[], mut out: u64[]) {{\n    for i in 0..a.len {{ out[i] = u64(i64(a[i]) {op} {count}) }}\n}}")
        count = "u64(b[i])" if name in ("shl", "shr") else "b[i]"
        lines.append(f"fn k_u32_{name}(a: u32[], b: u32[], mut out: u32[]) {{\n    for i in 0..a.len {{ out[i] = a[i] {op} {count} }}\n}}")
    for name, op in COMPARE.items():
        for kind, wrap in (("u64", "W"), ("i64", "i64(W)"), ("u32", "W"), ("f32", "W")):
            array = "u64[]" if kind in ("u64", "i64") else kind + "[]"
            test = f"{wrap.replace('W', 'a[i]')} {op} {wrap.replace('W', 'b[i]')}"
            lines.append(f"fn k_{kind}_{name}(a: {array}, b: {array}, mut out: u32[]) {{\n    for i in 0..a.len {{\n"
                         f"        hit = {test}\n        if hit {{ out[i] = u32(1) }} else {{ out[i] = u32(2) }}\n    }}\n}}")
    for name in ("add", "sub", "mul", "div"):
        lines.append(f"fn k_f32_{name}(a: f32[], b: f32[], mut out: f32[]) {{\n    for i in 0..a.len {{ out[i] = a[i] {INTEGER[name]} b[i] }}\n}}")
        lines.append(f"fn k_f64_{name}(a: f32[], b: f32[], mut out: f32[]) {{\n    for i in 0..a.len {{ out[i] = f32(f64(a[i]) {INTEGER[name]} f64(b[i])) }}\n}}")
    for kind, array, body in (
            ("u64_not", "u64", "~a[i]"), ("u64_count", "u64", "popcount(a[i])"), ("u64_shl3", "u64", "a[i] << 67"),
            ("u64_div255", "u64", "a[i] / 255"), ("u64_rem10", "u64", "a[i] % 10"),
            ("i64_not", "u64", "u64(~i64(a[i]))"), ("i64_neg", "u64", "u64(-i64(a[i]))"), ("i64_div3", "u64", "u64(i64(a[i]) / 3)"),
            ("i64_divless", "u64", "u64(i64(a[i]) / i64(0 - 1))"), ("i64_remless", "u64", "u64(i64(a[i]) % -7)"),
            ("i64_shr65", "u64", "u64(i64(a[i]) >> 65)"), ("i64_mix", "u64", "u64((i64(a[i]) * -3 + 5) ^ (i64(a[i]) << 7))"),
            ("u64_masked", "u64", "u64(u32(a[i] & 0xffffffff)) + u64(u32(a[i] >> 32))")):
        lines.append(f"fn k_{kind}(a: {array}[], mut out: u64[]) {{\n    for i in 0..a.len {{ out[i] = {body} }}\n}}")
    for kind, source, target, body in (
            ("u32_not", "u32", "u32", "~a[i]"), ("u32_less", "u32", "u32", "u32(7) - a[i]"), ("u32_wide", "u32", "u64", "u64(a[i]) * u64(a[i])"),
            ("narrow", "u64", "u32", "u32(a[i])"), ("byte", "u64", "u8", "a[i]"), ("byte_low", "u64", "u8", "a[i] & 255"),
            ("from_u64", "u64", "f32", "f32(f64(a[i]))"), ("from_i64", "u64", "f32", "f32(f64(i64(a[i])))"),
            ("from_u32", "u32", "f32", "f32(f64(u64(a[i])))"), ("to_u64", "f32", "u64", "u64(f64(a[i]))"),
            ("to_i64", "f32", "u64", "u64(i64(f64(a[i])))"), ("copy", "f32", "f32", "a[i]"), ("negate", "f32", "f32", "-a[i]"),
            ("bits", "f32", "u32", "f32Bits(a[i])"), ("unbits", "u32", "f32", "f32FromBits(a[i])"), ("same", "f32", "f32", "f32(a[i])"),
            ("quiet", "f32", "f32", "f32(f64(a[i]))"), ("negate_twice", "f32", "f32", "-(-a[i])"), ("root", "f32", "f32", "sqrt(a[i])"),
            ("wide_root", "f32", "f32", "f32(sqrt(f64(a[i])))"), ("wide_half", "f32", "f32", "f32(0.5 * f64(-a[i]))"),
            ("wide_bits", "f32", "u32", "f32Bits(f32(f64(a[i]) + 1.5))"), ("wide_negative", "f32", "f32", "-f32(f64(a[i]) - f64(f32(3.0)))")):
        lines.append(f"fn k_{kind}(a: {source}[], mut out: {target}[]) {{\n    for i in 0..a.len {{ out[i] = {body} }}\n}}")
    return "\n".join(lines) + "\n"


@needs_device()
class Scalars(Comparison):
    @classmethod
    def setUpClass(cls):
        cls.program = Program(scalar_source())

    def same(self, name, *inputs):
        """No fault and equal words, compared over all inputs in one dispatch."""
        n = len(inputs[0])
        values = [*inputs, [0] * n]
        faults, (got,) = self.program.on_device(name, values, n)
        (want,) = self.program.on_cpu(name, values)
        self.assertEqual(set(faults), {0}, name)
        for i in range(n):
            if got[i] != want[i]:
                self.fail(f"{name}({', '.join(hex(x[i]) for x in inputs)}) is {want[i]:#x} on the CPU and {got[i]:#x} on the device")

    def test_integer_operators(self):
        for kind, edges, make in (("u64", WORDS, word), ("i64", WORDS, word), ("u32", HALVES, half)):
            a, b = pairs(edges, make)
            for name in INTEGER:
                with self.subTest(f"{kind} {name}"):
                    right = [y or 1 for y in b] if name in ("div", "rem") else b
                    self.same(f"k_{kind}_{name}", a, right)
            for name in COMPARE:
                with self.subTest(f"{kind} {name}"):
                    self.same(f"k_{kind}_{name}", a, b)

    def test_zero_divisors_report_the_division(self):
        for kind, edges in (("u64", WORDS), ("i64", WORDS), ("u32", HALVES)):
            for name in ("div", "rem"):
                with self.subTest(f"{kind} {name}"):
                    b = [0, 1, 0, 7] * len(edges)
                    a = [edges[i // 4] for i in range(len(b))]
                    faults, _ = self.program.on_device(f"k_{kind}_{name}", [a, b, [0] * len(a)], len(a))
                    self.assertEqual(faults, [DIVIDE if y == 0 else 0 for y in b])
                    self.program.on_cpu(f"k_{kind}_{name}", [[5], [0], [0]], status=70)

    def test_integer_expressions(self):
        a = WORDS + [word() for _ in range(4000)]
        for name in ("u64_not", "u64_count", "u64_shl3", "u64_div255", "u64_rem10", "i64_not", "i64_neg", "i64_div3", "i64_divless",
                     "i64_remless", "i64_shr65", "i64_mix", "u64_masked", "byte_low"):
            with self.subTest(name):
                self.same("k_" + name, a)
        a = HALVES + [half() for _ in range(4000)]
        for name in ("u32_not", "u32_less", "u32_wide"):
            with self.subTest(name):
                self.same("k_" + name, a)

    def test_narrowing(self):
        for name, top in (("k_narrow", 2**32 - 1), ("k_byte", 255)):
            a = WORDS + [word() for _ in range(2000)]
            faults, (got,) = self.program.on_device(name, [a, [0] * len(a)], len(a))
            self.assertEqual(faults, [RANGE if x > top else 0 for x in a])
            self.same(name, [x & top for x in a])
            self.program.on_cpu(name, [[top + 1], [0]], status=70)
            # A value that does not fit must not reach the array.
            if name == "k_byte":
                self.assertEqual([g for g, x in zip(got, a) if x > top], [0] * sum(x > top for x in a))

    def test_integer_to_float(self):
        ties = [(1 << p) + (1 << q) + d for p in range(24, 64) for q in range(max(0, p - 26), p, 5) for d in (-1, 0, 1)]
        a = WORDS + [t & TOP for t in ties] + [word() for _ in range(20000)]
        self.same("k_from_u64", a)
        self.same("k_from_i64", a)
        self.same("k_from_u32", [x & 0xffffffff for x in a])

    def test_float_to_integer(self):
        a = FLOATS + [rng.getrandbits(32) for _ in range(20000)]
        a += [s << 31 | p << 23 | rng.getrandbits(23) for s in (0, 1) for p in range(120, 200) for _ in range(50)]
        self.same("k_to_u64", a)
        self.same("k_to_i64", a)

    def test_copies_keep_every_bit(self):
        a = FLOATS + [rng.getrandbits(32) for _ in range(20000)]
        for name in ("copy", "negate", "bits", "unbits", "same", "quiet", "negate_twice"):
            with self.subTest(name):
                self.same("k_" + name, a)

    def judge(self, name, inputs, arithmetic=True):
        """Equal wherever there is no fault, and no fault without a reason."""
        n = len(inputs[0])
        values = [*inputs, [0] * n]
        faults, (got,) = self.program.on_device(name, values, n)
        (want,) = self.program.on_cpu(name, values)
        for i in range(n):
            operands = [x[i] for x in inputs]
            shown = f"{name}({', '.join(hex(x) for x in operands)}) is {want[i]:#010x} on the CPU"
            if faults[i] == 0:
                self.assertEqual(got[i], want[i], f"{shown} and {got[i]:#010x} on the device")
            else:
                self.assertEqual(faults[i], FLOAT, shown)
                small = arithmetic and want[i] & 0x7fffffff <= 0x00800000
                self.assertTrue(any(map(odd, operands)) or (arithmetic and odd(want[i])) or small, shown + " but faults")
        self.assertIn(0, faults)
        return faults

    def test_float_arithmetic(self):
        a, b = pairs(FLOATS, real, 20000)
        some = [(x, y) for x, y in zip(a, b) if y & 0x7fffffff]
        # An f64 operation that is rounded back gives the same as one in f32.
        for kind in ("f32", "f64"):
            for name in ("add", "sub", "mul"):
                with self.subTest(name, kind=kind):
                    self.judge(f"k_{kind}_{name}", [a, b])
            with self.subTest("div", kind=kind):
                self.judge(f"k_{kind}_div", [[x for x, _ in some], [y for _, y in some]])
        for name in ("root", "wide_root", "wide_half", "wide_bits", "wide_negative"):
            with self.subTest(name):
                self.judge("k_" + name, [FLOATS + [real() for _ in range(20000)]])

    def test_float_division_by_either_zero(self):
        for name in ("k_f32_div", "k_f64_div"):
            for zero in (0, 0x80000000):
                faults, _ = self.program.on_device(name, [[0x3f800000, 0, 0x7f800000], [zero] * 3, [0] * 3], 3)
                self.assertEqual(faults, [DIVIDE] * 3)
                self.program.on_cpu(name, [[0x3f800000], [zero], [0]], status=70)

    def test_float_comparisons(self):
        a, b = pairs(FLOATS, real, 8000)
        for name in COMPARE:
            with self.subTest(name):
                faults = self.judge("k_f32_" + name, [a, b], arithmetic=False)
                # The device would flush the small ones. A NaN compares the same on both sides.
                for f, x, y in zip(faults, a, b):
                    if tiny(x) or tiny(y): self.assertEqual(f, FLOAT)
                    elif not (odd(x) or odd(y)): self.assertEqual(f, 0)


CONTROL = """
fn k_skipped(a: f32[], k: u64, mut b: f32[]) {
    for i in 0..b.len {
        x = a[i]
        y = f32(0.0)
        for j in 0..4 {
            if j == k {
                y = x
                continue
            }
            b[i] = f32(3.0)
        }
        if y > f32(0.0) { b[i] = f32(1.0) } else { b[i] = f32(2.0) }
    }
}

fn k_stopped(a: f32[], k: u64, mut b: f32[]) {
    for i in 0..b.len {
        x = a[i]
        y = f32(0.0)
        for j in 0..4 {
            if j == k {
                y = x
                break
            }
            b[i] = f32(3.0)
        }
        if y > f32(0.0) { b[i] = f32(1.0) } else { b[i] = f32(2.0) }
    }
}

// Only the sum after the loop makes y an operand. Inside the loop its bits
// decide about a store.
fn k_steered(a: f32[], k: u64, mut b: f32[]) {
    for i in 0..b.len {
        x = a[i]
        y = f32(0.0)
        for j in 0..4 {
            if f32Bits(y) == u32(0) && j > k { b[i] = f32(5.0) }
            if j == k {
                y = x
                continue
            }
        }
        b[i] = b[i] + y
    }
}

fn k_passed(a: f32[], data: f32[], mut b: f32[]) {
    for i in 0..b.len {
        last = a[i]
        for j in 0..3 {
            for x in data {
                if f32Bits(x) == u32(7) { continue }
                last = x
                break
            }
            if j == 1 { continue }
            b[i] = a[i]
        }
        if last > f32(0.0) { b[i] = f32(1.0) } else { b[i] = f32(2.0) }
    }
}

const limit = 7
const half = 0.5

fn gcd(a: u64, b: u64) -> u64 {
    x = a
    y = b
    while y != 0 {
        t = x % y
        x = y
        y = t
    }
    return x
}

// Endless for zero, so a made-up zero must not get this far.
fn collatz(n: u64) -> u64 {
    x = n
    steps = 0
    while x != 1 {
        if x % 2 == 0 { x = x / 2 } else { x = 3 * x + 1 }
        steps = steps + 1
    }
    return steps
}

fn pick(a: f32, b: f32, first: bool) -> f32 {
    if first { return a }
    return b
}

fn raise(x: f32, by: f32) -> f32 {
    y = x + by
    if y > f32(1.0) { return f32(1.0) }
    return y
}

fn twice(x: f32) -> f32 { return raise(raise(x, f32(half)), f32(0.1)) }

fn c_gather(a: u32[], at: u64[], mut out: u32[]) {
    for i in 0..at.len { out[i] = a[at[i]] }
}

fn c_scatter(a: u32[], at: u64[], mut out: u32[]) {
    for i in 0..a.len { out[at[i]] = a[i] }
}

fn c_guarded(a: u32[], at: u64[], mut out: u32[]) {
    for i in 0..at.len {
        j = at[i]
        if j < a.len && a[j] > u32(100) { out[i] = u32(1) }
        if j >= a.len || a[j] == u32(5) { out[i] = out[i] | u32(2) }
    }
}

fn c_collatz(a: u32[], at: u64[], mut out: u32[]) {
    for i in 0..at.len { out[i] = u32(collatz(u64(a[at[i]]))) }
}

fn c_counted(a: u32[], at: u64[], mut out: u32[]) {
    for i in 0..at.len {
        n = u32(0)
        // A failed load yields zero, which makes this range enormous.
        for j in 0..u64(a[at[i]]) - 1 { n = n + u32(j & 3) }
        out[i] = n
    }
}

fn k_nested(a: u64[], k: u64, d: i64, mut out: u64[]) {
    for i in 0..a.len {
        sum = i64(0)
        for j in i..i + a[i] % 40 {
            if j % 3 == 0 { continue }
            sum = sum + i64(j) * d - 5
            n = j
            while true {
                if n == 0 || n % limit == k { break }
                n = n - 1
            }
            sum = sum ^ i64(n)
            if u64(sum) % 11 == 3 { break }
        }
        out[i] = u64(sum)
    }
}

fn k_skip(a: u64[], k: u64, mut out: u64[]) {
    for i in 0..a.len {
        if a[i] % 3 == 0 { continue }
        out[i] = gcd(a[i], k)
        if a[i] % 5 == 0 { out[i] = 1 } else if a[i] % 7 == 0 {
            t = out[i] << 1
            out[i] = t
        } else { t = false
            if !t { out[i] = out[i] + 1 }
        }
    }
}

fn k_scalars(a: u64, b: i64, c: u32, d: f32, e: bool, mut out: u64[]) {
    for i in 0..out.len {
        r = a + i
        if b < 0 && e { r = r ^ u64(b) }
        out[i] = r + u64(c) + u64(f32Bits(d))
    }
}

fn k_pick(a: f32[], b: f32[], mut out: f32[]) {
    for i in 0..a.len {
        last = a[i]
        if i % 2 == 0 { last = -pick(b[i], last, i % 4 == 0) }
        out[i] = last
    }
}

fn k_twice(a: f32[], mut out: f32[]) {
    for i in 0..a.len { out[i] = twice(a[i]) }
}

fn k_literals(a: f32[], mut out: f32[]) {
    for i in 0..a.len {
        x = (a[i] + f32(0.1)) * f32(-2.5) - f32(1e10) / f32(3.0) + f32(16777215.0) * f32(0.0009765625)
        out[i] = x - f32(-0.0) + f32(0.30000001) * f32(1e-30)
    }
}

fn k_escape(a: f32[], b: f32[], mut out: u32[]) {
    for i in 0..a.len {
        x = f32(0.0)
        y = f32(0.0)
        n = u32(0)
        while n < u32(200) && x * x + y * y <= f32(4.0) {
            t = x * x - y * y + a[i]
            y = f32(2.0) * x * y + b[i]
            x = t
            n = n + u32(1)
        }
        out[i] = n
    }
}

fn k_product(a: f32[], b: f32[], n: u64, mut out: f32[]) {
    for y in 0..n {
        row = y * n
        for x in 0..n {
            sum = f32(0.0)
            for k in 0..n { sum = sum + a[row + k] * b[k * n + x] }
            out[row + x] = sum
        }
    }
}

fn k_window(a: u32[], wide: u64, y0: u64, y1: u64, x0: u64, x1: u64, mut out: u32[]) {
    for y in y0..y1 {
        row = y * wide
        for x in x0..x1 { out[row + x] = a[row + x] * u32(3) + u32(y) }
    }
}

fn c_marked(a: u64[], mut out: u32[]) {
    for v in a { out[v] = u32(1) }
}

fn k_scale(mut a: f32[], s: f32) {
    for mut v in a { v = v * s }
}

fn k_turn(mut a: f32[]) {
    for mut v in a { v = -v }
}

fn k_bytes(mut a: u8[]) {
    for mut v in a {
        v = v + 1
        if v < 10 { v = v * 2 }
    }
}

fn k_words(mut a: u64[]) {
    for mut v in a { v = v * v + 1 }
}

fn k_inner(a: f32[], b: u32[], mut out: f32[]) {
    for i in 0..out.len {
        sum = f32(0.0)
        for v in a { sum = sum + v }
        most = u32(0)
        for w in b {
            if w > most { most = w }
        }
        out[i] = sum + f32(f64(u64(most) + i))
    }
}
"""


@needs_device(but=("test_flags_and_source",))
class Control(Comparison):
    @classmethod
    def setUpClass(cls):
        cls.program = Program(CONTROL)

    def same(self, name, values, threads, **ranges):
        faults, got = self.program.on_device(name, values, threads, **ranges)
        self.assertEqual(set(faults), {0}, name)
        self.assertEqual(got, self.program.on_cpu(name, values), name)
        return got[0]

    def test_indices(self):
        a = [rng.choice((5, 100, 101, 7, 2**32 - 1)) for _ in range(300)]
        good = [rng.randrange(300) for _ in range(1000)]
        bad = [rng.choice((rng.randrange(300), 300, 301, 2**32, 2**32 + 5, TOP)) for _ in range(1000)]
        zeros = [0] * 1000
        self.same("c_gather", [a, good, zeros], 1000)
        faults, (got,) = self.program.on_device("c_gather", [a, bad, zeros], 1000)
        self.assertEqual(faults, [BOUNDS if j >= 300 else 0 for j in bad])
        self.assertEqual(got, [a[j] if j < 300 else 0 for j in bad])
        self.program.on_cpu("c_gather", [a, [300], [0]], status=70)
        places = list(range(300))
        rng.shuffle(places)
        self.same("c_scatter", [a, places, [0] * 300], 300)
        faults, (got,) = self.program.on_device("c_scatter", [a, [j * 2 for j in places], [0] * 300], 300)
        self.assertEqual(faults, [BOUNDS if j >= 150 else 0 for j in places])
        for i, j in enumerate(places):
            if j < 150:
                self.assertEqual(got[2 * j:2 * j + 2], [a[i], 0])
        # The left side of && and || keeps the right one from running.
        self.assertIn(3, self.same("c_guarded", [a[:1] + [5] * 299, bad, [1] * 1000], 1000))

    def test_traps_end_loops(self):
        a = [rng.randrange(1, 5000) for _ in range(300)]
        good = [rng.randrange(300) for _ in range(500)]
        bad = [j if i % 9 else 300 + i for i, j in enumerate(good)]
        for name in ("c_collatz", "c_counted"):
            with self.subTest(name):
                self.same(name, [a, good, [0] * 500], 500)
                faults, _ = self.program.on_device(name, [a, bad, [0] * 500], 500)
                self.assertEqual(faults, [BOUNDS if j >= 300 else 0 for j in bad])

    def test_checks_survive_continue_and_break(self):
        """An iteration that leaves early still reports the trap it found."""
        a = [0x3f800000, 1, 0xbf800000, 0x80000001, 0, 0x7fffff, 0x40490fdb]
        bad = [FLOAT if 0 < x & 0x7fffffff < 0x800000 else 0 for x in a]
        for name in ("k_skipped", "k_stopped", "k_steered"):
            for k in range(5):
                with self.subTest(name, k=k):
                    values = [a, k, [0x40000000] * len(a)]
                    faults, (got,) = self.program.on_device(name, values, len(a))
                    (want,) = self.program.on_cpu(name, values)
                    self.assertEqual(faults, bad if k < 4 else [0] * len(a))
                    self.assertEqual([x for x, f in zip(got, faults) if not f], [x for x, f in zip(want, faults) if not f])
                    if name == "k_steered" and k < 4:
                        # The CPU leaves these elements alone until the sum.
                        self.assertEqual([x for x, f in zip(got, faults) if f], [0x40000000] * sum(1 for f in faults if f))
        for data, fault in (([7, 0x3f800000], 0), ([7, 9], FLOAT), ([7, 7], 0)):
            with self.subTest("k_passed", data=data):
                plain = [0x3f800000, 0xbf800000]
                values = [plain, data, [0, 0]]
                faults, (got,) = self.program.on_device("k_passed", values, 2)
                (want,) = self.program.on_cpu("k_passed", values)
                if fault or data[1] == 7:
                    # x is an operand here or not, a fault is allowed either way.
                    self.assertTrue(got == want or FLOAT in faults)
                else:
                    self.assertEqual((faults, got), ([0, 0], want))

    def test_loops_and_branches(self):
        a = [word() for _ in range(3000)]
        for k in (0, 3, 6):
            self.same("k_nested", [a, k, TOP - 6 * k, [0] * 3000], 3000)
        self.same("k_skip", [a, 360360, [9] * 3000], 3000)

    def test_scalar_arguments(self):
        for values in ((5, TOP - 2, 2**32 - 1, 1, 1), (TOP, 7, 0, 0x7f800001, 0), (0, 2**63, 9, 0x80000000, 1)):
            self.same("k_scalars", [*values, [0] * 64], 64)

    def test_floats_through_functions_and_branches(self):
        a = FLOATS + [rng.getrandbits(32) for _ in range(4000)]
        b = a[::-1]
        self.same("k_pick", [a, b, [0] * len(a)], len(a))
        plain = [x for x in (real() for _ in range(6000)) if 0x35000000 < x & 0x7fffffff < 0x4b000000]
        self.same("k_twice", [plain, [0] * len(plain)], len(plain))
        self.same("k_literals", [plain, [0] * len(plain)], len(plain))
        faults, _ = self.program.on_device("k_twice", [[1, 0x7fc00000, 0x3f000000], [0] * 3], 3)
        self.assertEqual(faults, [FLOAT, FLOAT, 0])

    def test_escape_counts(self):
        def near():
            return struct.unpack("<I", struct.pack("<f", rng.uniform(-2, 1)))[0]
        a, b = [near() for _ in range(20000)], [near() for _ in range(20000)]
        counts = self.same("k_escape", [a, b, [0] * 20000], 20000)
        self.assertIn(200, counts)

    def test_two_dimensions(self):
        n = 23
        a = [struct.unpack("<I", struct.pack("<f", rng.uniform(-9, 9)))[0] for _ in range(n * n)]
        self.same("k_product", [a, a[::-1], n, [0] * (n * n)], n, inner=(0, n))
        a = [half() for _ in range(40 * 30)]
        # A window that starts away from zero in both directions.
        self.same("k_window", [a, 40, 3, 29, 7, 38, [0] * 1200], 26, first=3, inner=(7, 31))

    def test_loops_over_arrays(self):
        self.same("c_marked", [[rng.randrange(500) for _ in range(300)], [0] * 500], 300)
        faults, _ = self.program.on_device("c_marked", [[1, 500, 2], [0] * 500], 3)
        self.assertEqual(faults, [0, BOUNDS, 0])
        plain = [x for x in (real() for _ in range(3000)) if 0x35000000 < x & 0x7fffffff < 0x4b000000]
        self.same("k_scale", [plain, 0x40490fdb], len(plain))
        faults, (got,) = self.program.on_device("k_scale", [[1, 0x3f800000], 0x40000000], 2)
        self.assertEqual((faults, got), ([FLOAT, 0], [1, 0x40000000]))
        self.same("k_turn", [FLOATS], len(FLOATS))
        self.same("k_bytes", [list(range(255))], 255)
        faults, (got,) = self.program.on_device("k_bytes", [[254, 255]], 2)
        self.assertEqual((faults, got), ([0, RANGE], [255, 255]))
        self.program.on_cpu("k_bytes", [[255]], status=70)
        self.same("k_words", [WORDS], len(WORDS))
        self.same("k_inner", [plain[:200], [half() >> 9 for _ in range(50)], [0] * 100], 100)

    def test_flags_and_source(self):
        text = self.program.metal.read_text()
        self.assertIn("#pragma METAL fp contract(off)", text)
        self.assertIn("// gcd\n", text)
        # Helpers and functions appear once, however many kernels use them.
        self.assertEqual(text.count("static ulong f_gcd("), 1)
        self.assertEqual(text.count("vela_take(uint bits"), 1)
        # Kernels that cannot trap do not touch the fault word, and only they
        # lack the flag that makes the bridge prepare for a fault.
        free = {"k_scalars", "k_pick", "k_turn", "k_words"}
        table = (self.program.root / "table.s").read_text()
        records = re.findall(r"^    \.quad (\d+), (\d+), (\d+)$", table, re.M)
        self.assertEqual(len(records), len(self.program.order))
        for name, (count, dims, flags) in zip(self.program.order, records):
            plane = name in ("k_product", "k_window")
            self.assertEqual(int(dims), 1 + plane)
            self.assertEqual(int(count), 1 + 2 * int(dims) + len(self.program.kernels[name]))
            self.assertEqual(int(flags), name not in free, name)
        for name in free:
            kernel = text.split(f"// {name}\n")[1].split("\n}\n")[0]
            self.assertNotIn("trap", kernel)
            self.assertNotIn("len_", kernel)


# Metal's compiler crashes on the closed form of a 64-bit sum over counters. A
# crash also breaks the other kernels that the same program compiles.
SUMS = """
fn sumTo(n: u64) -> u64 {
    t = 0
    for j in 0..n { t = t + j }
    return t
}
fn k_sum(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i { t = t + j }
        big[i] = t
    }
}
fn k_scaled(k: u64, mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i { t = t + j * k }
        big[i] = t
    }
}
fn k_squares(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i { t = t + j * j }
        big[i] = t
    }
}
fn k_signed(mut big: u64[]) {
    for i in 0..big.len {
        t = i64(0)
        for j in 0..i { t = t - i64(j) }
        big[i] = u64(t)
    }
}
fn k_while(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        j = 0
        while j < i {
            t = t + j
            j = j + 1
        }
        big[i] = t
    }
}
fn k_called(mut big: u64[]) {
    for i in 0..big.len { big[i] = sumTo(i) }
}
fn k_masked(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..(i & 3) { t = t + j }
        big[i] = t
    }
}
fn k_left(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i {
            t = t + j
            if t > 5000 { break }
        }
        big[i] = t
    }
}
fn k_swapped(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i {
            s = t + j
            t = s
        }
        big[i] = t
    }
}
fn k_twoCounters(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        c = 1
        for j in 0..i {
            t = t + c
            c = c + 2
        }
        big[i] = t
    }
}
fn k_nested(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..(i & 31) {
            for k in 0..j { t = t + k + j }
        }
        big[i] = t
    }
}
fn k_twoSums(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        w = 0
        for j in 0..i {
            t = t + j
            w = w + t
        }
        big[i] = w
    }
}
fn k_stored(mut big: u64[]) {
    for i in 0..big.len { for j in 0..i { big[i] = big[i] + j } }
}
fn k_storedSigned(mut big: u64[]) {
    for i in 0..big.len { for j in 0..i { big[i] = u64(i64(big[i]) - i64(j)) } }
}
fn k_factor(a: u64[], mut big: u64[]) {
    for i in 0..a.len {
        t = 0
        for j in 0..i * 100 { t = t + j * a[i] }
        big[i] = t
    }
}
fn k_loads(a: u64[], mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..a.len {
            x = a[j]
            t = t + x
        }
        big[i] = t
    }
}
"""


@needs_device()
class Sums(unittest.TestCase):
    def test_sums_over_counters_compile_and_match(self):
        program = Program(SUMS)
        for name in program.order:
            with self.subTest(name):
                values = [[3 << 40, 5, TOP]] if name in ("k_loads", "k_factor") else [7 << 33] if name == "k_scaled" else []
                values += [[0] * 300]
                faults, got = program.on_device(name, values, 3 if name == "k_factor" else 300)
                self.assertEqual(set(faults), {0})
                self.assertEqual(got, program.on_cpu(name, values))

    def test_whole_program(self):
        # The planner also reads main, whose statements never occur in a kernel.
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "sum.vel"
            source.write_text("""
fn work(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i { t = t + j }
        big[i] = t
    }
}

fn main() {
    big = array(300)
    work(mut big)
    print(big[299])
}
""")
            run([ROOT / "vela", "build", source, "--with-gpu", "-o", Path(folder) / "sum"], env=environment())
            done = subprocess.run([Path(folder) / "sum"], capture_output=True, timeout=60,
                                  env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"))
            self.assertEqual(done.stdout, b"44551\n")
            self.assertRegex(done.stderr, rb"dispatches=1 fallbacks=0")


# After a fault the arrays of a batch hold anything, for example a count that
# takes hours to reach. Kernels that loop up to such a value must not start.
LIMITS = """
fn sumTo(n: u64) -> u64 {
    t = 0
    for j in 0..n { t = t + j }
    return t
}
fn k_loaded(a: u64[], mut out: u64[]) {
    for i in 0..a.len { for j in 0..a[i] { out[i] = out[i] + j } }
}
fn k_local(a: u64[], mut out: u64[]) {
    for i in 0..a.len {
        n = a[i] + 1
        for j in i..n { out[i] = out[i] + j }
    }
}
fn k_changed(a: u64[], mut out: u64[]) {
    for i in 0..a.len {
        n = 3
        if a[i] > 2 { n = a[i] }
        for j in 0..2 { for k in 0..n { out[i] = out[i] + k } }
    }
}
fn k_while(a: u64[], mut out: u64[]) {
    for i in 0..a.len {
        j = 0
        while j < a[i] { j = j + 1 }
        out[i] = j
    }
}
fn k_called(a: u64[], mut out: u64[]) {
    for i in 0..a.len { out[i] = sumTo(a[i]) }
}
fn c_plain(a: u64[], k: u64, mut out: u64[]) {
    for i in 0..a.len { out[i] = a[i] + k }
}
fn c_fixed(a: u64[], k: u64, mut out: u64[]) {
    for i in 0..a.len {
        n = k * 2
        for j in 0..n { for c in i..i + j { out[i] = out[i] + a[i] } }
        for x in a { out[i] = out[i] + x }
    }
}
"""


@needs_device()
class Limits(unittest.TestCase):
    def test_no_loop_up_to_a_stale_value(self):
        program = Program(LIMITS + re.sub(r"\b([kc])_", r"\1_batch_", LIMITS[LIMITS.index("fn k_"):]))
        for name in program.order:
            with self.subTest(name):
                values = [[4, 0, 7]] + [3] * (name[0] == "c") + [[5] * 3]
                faults, got = program.on_device(name, values, 3)
                self.assertEqual((faults, got), ([0] * 3, program.on_cpu(name, values)))
                faults, late = program.on_device(name, values, 3, version="failed")
                self.assertEqual(faults, [77] * 3)
                # Outside of a batch this keeps the threads behind one that
                # used up its budget from doing the same. A kernel without a
                # loop in it saves the read.
                self.assertEqual(late, got if name.endswith("plain") else [[5] * 3])


class Written:
    """A random function body. Every expression stays clear of CPU traps."""
    def __init__(self, number):
        self.r = random.Random(number)
        self.names = 0
        self.scope = [{"u64": ["a[i]", "i", "s"], "i64": ["t"], "u32": ["b[i]"], "f32": ["x[i]", "f"], "bool": []}]

    def known(self, kind):
        return [name for level in self.scope for name in level.get(kind, [])]

    def literal(self, kind):
        r = self.r
        if kind == "u64": return str(r.choice((0, 1, 2, 7, 63, 255, 4096, 2**32, 2**63, TOP, r.getrandbits(20))))
        if kind == "i64": return f"i64({r.choice((0, 1, 5, 2**31, 2**62, r.getrandbits(40)))})"
        if kind == "u32": return f"u32({r.choice((0, 1, 31, 255, 65535, 2**32 - 1, r.getrandbits(16)))})"
        if kind == "f32": return f"f32({r.choice(('0.5', '-1.25', '3.0', '0.1', '100.0', '-7.75'))})"
        return r.choice(("true", "false"))

    def value(self, kind, depth):
        r = self.r
        if depth == 0 or r.random() < 0.15:
            return r.choice(self.known(kind) + [self.literal(kind)])
        def sub(k): return self.value(k, depth - 1)
        if kind == "bool":
            pick = r.randrange(5)
            if pick == 0: return f"!({sub('bool')})"
            if pick == 1: return f"({sub('bool')}) {r.choice(('&&', '||', '==', '!='))} ({sub('bool')})"
            k = r.choice(("u64", "i64", "u32", "f32"))
            return f"({sub(k)}) {r.choice(('<', '>', '<=', '>=', '==', '!='))} ({sub(k)})"
        if kind == "f32":
            pick = r.randrange(7)
            if pick == 0: return f"f32(f64({sub(r.choice(('u64', 'i64')))}))"
            if pick == 1: return f"-({sub('f32')})"
            if pick == 2: return f"({sub('f32')}) / {self.literal('f32')}"
            if pick == 3: return f"mixf({sub('f32')}, {sub('f32')}, {sub('bool')})"
            return f"({sub('f32')}) {r.choice('+-*')} ({sub('f32')})"
        pick = r.randrange(12)
        if pick == 0: return f"~({sub(kind)})"
        if pick == 1 and kind != "u32": return f"{kind}({sub('i64' if kind == 'u64' else 'u64')})"
        if pick == 2: return {"u64": f"u64({sub('u32')})", "u32": f"u32(({sub('u64')}) & 0xffffffff)", "i64": f"-({sub('i64')})"}[kind]
        if pick == 3: return f"({sub(kind)}) {r.choice('/%')} (({sub(kind)}) | {kind}(1))"
        if pick == 4: return f"({sub(kind)}) {r.choice(('<<', '>>'))} ({sub('u64')})"
        if pick == 5 and kind != "u32": return f"{kind}(f64({sub('f32')}))"
        if pick == 6: return f"mix_{kind}({sub(kind)}, {sub(kind)})"
        if pick == 7 and kind == "u64": return f"popcount({sub('u64')})"
        # Without parentheses the operators keep their Vela precedence.
        if pick == 8: return f"{self.value(kind, 0)} {r.choice('+-*&|^')} {self.value(kind, 0)} {r.choice('+-*&|^')} {sub(kind)}"
        return f"({sub(kind)}) {r.choice('+-*&|^')} ({sub(kind)})"

    def block(self, depth, inside):
        pad = "    " * (len(self.scope) + 1)
        self.scope.append({})
        lines = []
        for _ in range(self.r.randrange(1, 5)):
            pick = self.r.randrange(8)
            kind = self.r.choice(("u64", "i64", "u32", "f32", "bool"))
            changeable = [n for n in self.known(kind) if n.startswith("v")]
            if pick == 0 and depth:
                lines.append(f"{pad}if {self.value('bool', 2)} {{")
                lines += self.block(depth - 1, inside)
                if self.r.random() < 0.6:
                    lines.append(f"{pad}}} else {{")
                    lines += self.block(depth - 1, inside)
                lines.append(f"{pad}}}")
            elif pick == 1 and depth:
                self.names += 1
                name = f"j{self.names}"
                lines.append(f"{pad}for {name} in {self.r.randrange(3)}..({self.value('u64', 1)}) % 6 {{")
                self.scope.append({"u64": [name]})
                lines += [line[4:] for line in self.block(depth - 1, True)]
                self.scope.pop()
                lines.append(f"{pad}}}")
            elif pick == 2 and inside:
                lines.append(f"{pad}if {self.value('bool', 1)} {{ {self.r.choice(('break', 'continue'))} }}")
            elif pick < 5 and changeable:
                lines.append(f"{pad}{self.r.choice(changeable)} = {self.value(kind, 3)}")
            else:
                self.names += 1
                value = self.value(kind, 3)
                lines.append(f"{pad}v{self.names} = {value}")
                # A bare literal keeps its own type.
                actual = "u64" if value.isdigit() else kind
                self.scope[-1].setdefault(actual, []).append(f"v{self.names}")
        self.scope.pop()
        return lines

    def function(self, name):
        kinds = ("u64", "i64", "u32", "f32")
        start = [f"        r_{k} = {self.literal(k) if k != 'u64' else 0}" for k in kinds]
        for k in kinds:
            self.scope[0][k].append(f"r_{k}")
        body = []
        for _ in range(3):
            body += self.block(2, False)
            body = body[:-1] + [body[-1]]
            k = self.r.choice(kinds)
            body.append(f"        r_{k} = {self.value(k, 3)}")
        return (f"fn {name}(a: u64[], b: u32[], x: f32[], s: u64, t: i64, f: f32, mut out: u64[], mut g: f32[]) {{\n    for i in 0..a.len {{\n" +
                "\n".join(start + body) + "\n        out[i] = r_u64 ^ u64(r_i64) ^ (u64(r_u32) << 7)\n        g[i] = r_f32\n    }\n}\n")


MIXERS = """
fn mix_u64(a: u64, b: u64) -> u64 {
    if a > b { return a - b }
    return a ^ (b >> 3)
}
fn mix_i64(a: i64, b: i64) -> i64 {
    c = a * 31
    if c < b { c = c + b }
    return c
}
fn mix_u32(a: u32, b: u32) -> u32 {
    sum = a
    for k in 0..3 { sum = sum * u32(5) + b }
    return sum
}
fn mixf(a: f32, b: f32, first: bool) -> f32 {
    if first { return a }
    return b
}
"""


@needs_device()
class RandomPrograms(Comparison):
    def test_random_functions(self):
        count = 40
        source = MIXERS + "\n".join(Written(seed).function(f"k_{seed}") for seed in range(count))
        program = Program(source)
        n = 400
        finished = 0
        for seed in range(count):
            with self.subTest(seed):
                x = [struct.unpack("<I", struct.pack("<f", rng.choice((rng.uniform(-9, 9), rng.uniform(-1e6, 1e6), float(rng.randrange(-3, 4))))))[0] for _ in range(n)]
                values = [[word() for _ in range(n)], [half() for _ in range(n)], x, word(), word(), x[0], [0] * n, [0] * n]
                name = f"k_{seed}"
                faults, (out, g) = program.on_device(name, values, n)
                want, real_want = program.on_cpu(name, values)
                # Only the range of f32 may get in the way, never an index or a divisor.
                self.assertLessEqual(set(faults), {0, FLOAT})
                for i in range(n):
                    if faults[i] == 0:
                        self.assertEqual((out[i], g[i]), (want[i], real_want[i]), f"thread {i} of {name} in {program.root}")
                        finished += 1
        self.assertGreater(finished, count * n // 2)


class Offline(unittest.TestCase):
    """Every kernel has to compile without a device. The tests above compile them
    too, but only where they can run."""
    def test_offline_compiler_accepts_the_source(self):
        # xcrun --find may find a stub that only asks to install the compiler.
        if subprocess.run(["xcrun", "metal", "--version"], capture_output=True).returncode:
            self.skipTest("the Metal toolchain is not installed")
        Program.prepare()
        sources = {"scalars": scalar_source(), "control": CONTROL, "sums": SUMS, "limits": LIMITS,
                   "random": MIXERS + "\n".join(Written(seed).function(f"k_{seed}") for seed in range(40))}
        with tempfile.TemporaryDirectory(dir=Program.work.name) as work:
            for name, source in sources.items():
                program, metal, table, air = (Path(work) / f"{name}.{end}" for end in ("vel", "metal", "s", "air"))
                program.write_text(source)
                run([Program.fixture, program, metal, table])
                self.assertIn("kernel void ", metal.read_text())
                # Random functions have unused names and compare a value with itself.
                strict = [] if name == "random" else ["-Wall", "-Werror", "-Wno-unused-function", "-Wno-unused-variable"]
                with self.subTest(name):
                    run(["xcrun", "-sdk", "macosx", "metal", *strict, "-c", metal, "-o", air])


if __name__ == "__main__":
    unittest.main()
