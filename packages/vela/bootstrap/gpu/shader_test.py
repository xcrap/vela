"""Run generated Metal on the device and compare every element with the CPU.

The programs are ordinary Vela. testing/fixture.vel plans each k_ and c_
function, testing/device.m runs the kernels, and the same source compiled by
./vela gives the expected values. Each thread reports its own fault here, so
one bad element hides no other.
"""
import itertools
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import tempfile
import unittest

GPU = Path(__file__).resolve().parent
ROOT = GPU.parents[3]
MODULES = ["scanner", "declarations", "types", "syntax", "literals", "tree", "core/decimal",
           "gpu/program", "gpu/typing", "gpu/shader", "gpu/prelude", "gpu/table", "gpu/testing/fixture"]
BOUNDS, DIVIDE, RANGE, FLOAT = 1, 2, 3, 4
TOP = 2**64 - 1
CODES = {"u8[]": ("B", 1), "u32[]": ("I", 4), "f32[]": ("I", 4), "u64[]": ("Q", 8)}
MAKERS = {"u8[]": "heap", "u32[]": "u32s", "f32[]": "f32s", "u64[]": "array"}


def run(command, **options):
    done = subprocess.run([str(part) for part in command], capture_output=True, timeout=300, **options)
    if done.returncode:
        raise AssertionError(f"{command[0]} failed\n{done.stdout.decode()}{done.stderr.decode()}")
    return done.stdout


def pack(kind, values):
    code, _ = CODES[kind]
    return struct.pack(f"<{len(values)}{code}", *values)


class Program:
    """One Vela source, built for the CPU and for the device."""
    fixture = None
    work = None

    @classmethod
    def prepare(cls):
        if cls.fixture is None:
            cls.work = tempfile.TemporaryDirectory()
            tool = Path(cls.work.name) / "tool"
            tool.mkdir()
            for name in MODULES:
                shutil.copy(GPU.parent / f"{name}.vel", tool)
            run([ROOT / "vela", "build", tool / "fixture.vel", "-o", tool / "fixture"])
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
        run([ROOT / "vela", "build", program, "-o", self.cpu])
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

    def on_device(self, name, values, threads, first=0, inner=(0, 0)):
        head = struct.pack("<5Q", self.order.index(name), first, threads, *inner)
        data = run([self.device], input=head + self.request(name, values))
        count = threads * (inner[1] if inner != (0, 0) else 1)
        faults = struct.unpack(f"<{count}I", data[:4*count])
        return list(faults), self.outputs(name, values, data[4*count:])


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
            ("quiet", "f32", "f32", "f32(f64(a[i]))"), ("negate_twice", "f32", "f32", "-(-a[i])"), ("root", "f32", "f32", "sqrt(a[i])")):
        lines.append(f"fn k_{kind}(a: {source}[], mut out: {target}[]) {{\n    for i in 0..a.len {{ out[i] = {body} }}\n}}")
    return "\n".join(lines) + "\n"


class Scalars(unittest.TestCase):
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
                tiny = arithmetic and want[i] & 0x7fffffff <= 0x00800000
                self.assertTrue(any(map(odd, operands)) or (arithmetic and odd(want[i])) or tiny, shown + " but faults")
        self.assertIn(0, faults)
        return faults

    def test_float_arithmetic(self):
        a, b = pairs(FLOATS, real, 20000)
        for name in ("add", "sub", "mul"):
            with self.subTest(name):
                self.judge("k_f32_" + name, [a, b])
        some = [(x, y) for x, y in zip(a, b) if y & 0x7fffffff]
        self.judge("k_f32_div", [[x for x, _ in some], [y for _, y in some]])
        self.judge("k_root", [FLOATS + [real() for _ in range(20000)]])

    def test_float_division_by_either_zero(self):
        for zero in (0, 0x80000000):
            faults, _ = self.program.on_device("k_f32_div", [[0x3f800000, 0, 0x7f800000], [zero] * 3, [0] * 3], 3)
            self.assertEqual(faults, [DIVIDE] * 3)
            self.program.on_cpu("k_f32_div", [[0x3f800000], [zero], [0]], status=70)

    def test_float_comparisons(self):
        a, b = pairs(FLOATS, real, 8000)
        for name in COMPARE:
            with self.subTest(name):
                faults = self.judge("k_f32_" + name, [a, b], arithmetic=False)
                self.assertEqual([f != 0 for f in faults], [odd(x) or odd(y) for x, y in zip(a, b)])


if __name__ == "__main__":
    unittest.main()
