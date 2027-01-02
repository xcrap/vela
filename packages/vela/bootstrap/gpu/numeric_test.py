"""Check what Vela computes on the CPU and that Metal computes the same bits.

The semantics come first. Every line of semantics.md names a case below, and
both lists must agree. The Metal comparison then runs the same operations on
the device. VELA_NUMERIC_CASES raises the number of cases per operation, and
4294967296 covers every f32 value in the unary group.
"""
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

from metal import environment, needs_device

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CASES = int(os.getenv("VELA_NUMERIC_CASES", "8000000"))


def f32(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


# Call the helpers of prelude.vel by the names that numeric_probe.m uses.
ADAPTER = """
static uint vela_odd(float x) { uint trap = 0; vela_take(as_type<uint>(x), trap); return trap != 0; }
static float vela_u64_f32(ulong n) { return vela_float(n); }
static float vela_i64_f32(long n) { return vela_float(n); }
static long vela_sdiv(long a, long b) { return vela_divide(a, b, 0u); }
static long vela_smod(long a, long b) { return vela_remainder(a, b, 0u); }
static long vela_f32_i64(float x) { return vela_long(as_type<uint>(x)); }
static ulong vela_f32_u64(float x) { return vela_ulong(as_type<uint>(x)); }
static uint vela_f32_quiet(uint bits) { return vela_quiet(bits); }
"""
NAN = 0x7FC00000
TOP = 2**64
LOW = -2**63

# Name, a function body returning a value, parameter types, then arguments and
# results. Arguments are integers. An f32 travels as its bits in both directions.
VALUES = [
    ("add_wraps", "u64", "a + b", "u64", [((TOP - 1, 2), 1)]),
    ("sub_wraps", "u64", "a - b", "u64", [((3, 5), TOP - 2)]),
    ("mul_wraps", "u64", "a * b", "u64", [((TOP - 1, TOP - 1), 1), ((2**33, 2**33), 0)]),
    ("u32_wraps", "u32", "(a + b) * b - a", "u32", [((2**32 - 1, 7), 43), ((1, 2), 5)]),
    ("u32_not", "u32", "~a + b", "u32", [((0, 0), 2**32 - 1)]),
    ("shift_left", "u64", "a << b", "u64", [((3, 63), 2**63), ((3, 64), 3), ((3, 65), 6), ((3, TOP - 1), 2**63)]),
    ("shift_right", "u64", "a >> b", "u64", [((TOP - 1, 63), 1), ((TOP - 1, 64), TOP - 1), ((TOP - 1, 65), 2**63 - 1)]),
    ("shift_signed", "i64", "a >> u64(b)", "i64", [((-100, 1), -50), ((-100, 63), -1), ((-100, 64), -100), ((-100, 65), -50)]),
    ("u32_shift_left", "u32", "a << u64(b)", "u32", [((3, 31), 2**31), ((3, 32), 3), ((3, 33), 6), ((3, 64), 3)]),
    ("u32_shift_right", "u32", "a >> u64(b)", "u32", [((2**32 - 1, 31), 1), ((2**32 - 1, 32), 2**32 - 1), ((2**32 - 1, 33), 2**31 - 1)]),
    ("divide_signed", "i64", "a / b", "i64", [((-7, 3), -2), ((7, -3), -2), ((LOW, -1), LOW)]),
    ("remainder_signed", "i64", "a % b", "i64", [((-7, 3), -1), ((7, -3), 1), ((LOW, -1), 0)]),
    ("order_signed", "bool", "a < b", "i64", [((-1, 0), True), ((LOW, 2**63 - 1), True)]),
    ("order_unsigned", "bool", "a < b", "u64", [((TOP - 1, 0), False)]),
    ("float_underflow", "f32", "a * b", "f32", [((0x00800000, f32(0.5)), 0x00400000), ((1, f32(0.5)), 0), ((3, f32(0.5)), 2)]),
    ("float_overflow", "f32", "a * b", "f32", [((0x7F7FFFFF, f32(2.0)), 0x7F800000)]),
    ("float_zero_sign", "f32", "a + b", "f32", [((1 << 31, 1 << 31), 1 << 31), ((1 << 31, 0), 0), ((f32(1.0), f32(-1.0)), 0)]),
    ("float_invalid", "f32", "a - b", "f32", [((0x7F800000, 0x7F800000), NAN)]),
    ("float_nan_payload", "f32", "a + b", "f32", [((0x7FA12345, f32(1.0)), 0x7FE12345), ((f32(1.0), 0xFFA12345), 0xFFE12345), ((0x7FC00001, 0x7FC00002), 0x7FC00001)]),
    ("float_negate", "f32", "-a", "f32", [((0, 0), 1 << 31), ((0x7FA12345, 0), 0xFFA12345), ((1, 0), 0x80000001)]),
    ("float_no_fusing", "f32", "a * a + b", "f32", [((0x3F800001, f32(-1.0)), 0x34800000)]),
    ("float_root", "f32", "sqrt(a)", "f32", [((f32(2.0), 0), 0x3FB504F3), ((1 << 31, 0), 1 << 31), ((f32(-1.0), 0), NAN), ((1, 0), 0x1A3504F3)]),
    ("float_less", "bool", "a < b", "f32", [((NAN, 0), False), ((0, NAN), False), ((0, 1), True), ((1 << 31, 0), False)]),
    ("float_less_equal", "bool", "a <= b", "f32", [((NAN, 0), False), ((0, NAN), False), ((1 << 31, 0), True)]),
    ("float_greater", "bool", "a > b", "f32", [((NAN, 0), False), ((0, NAN), False), ((1, 0), True)]),
    ("float_greater_equal", "bool", "a >= b", "f32", [((NAN, 0), False), ((0, NAN), False)]),
    ("float_equal", "bool", "a == b", "f32", [((NAN, NAN), False), ((1 << 31, 0), True), ((1, 0), False)]),
    ("float_not_equal", "bool", "a != b", "f32", [((NAN, NAN), True), ((1 << 31, 0), False)]),
    ("float_not_less", "bool", "!(a < b)", "f32", [((NAN, 0), True)]),
    ("float_to_u64", "u64", "u64(f64(a))", "f32", [((f32(-5.5), 0), 0), ((f32(5.9), 0), 5), ((f32(1e30), 0), TOP - 1), ((NAN, 0), 0), ((1, 0), 0)]),
    ("float_to_i64", "i64", "i64(f64(a))", "f32", [((f32(-5.9), 0), -5), ((f32(1e30), 0), 2**63 - 1), ((f32(-1e30), 0), LOW), ((NAN, 0), 0)]),
    ("u64_to_float", "f32", "f32(f64(a + b))", "u64", [((2**24 + 1, 0), 0x4B800000), ((2**60 + 2**36, 1), 0x5D800000), ((TOP - 1, 0), 0x5F800000)]),
    ("i64_to_float", "f32", "f32(f64(a + b))", "i64", [((-2**60 - 2**36, -1), 0xDD800000), ((LOW, 0), 0xDF000000)]),
    ("float_widened", "f32", "f32(f64(a))", "f32", [((0x7FA12345, 0), 0x7FE12345), ((1, 0), 1)]),
    ("float_through_f64", "f32", "f32(f64(a) / f64(b))", "f32", [((f32(1.0), f32(3.0)), 0x3EAAAAAB)]),
]

# Name, a statement and what it prints to stderr. Every one exits with 70.
# zero, one and three are only known at run time. words, bytes, packed and
# floats are arrays of three zeros.
TRAPS = [
    ("trap_index", "print(words[three])", "index 3, length 3\n"),
    ("trap_index_before_value", "words[three] = u64(u32(1 << (40 + zero)))", "index 3, length 3\n"),
    ("trap_index_wrapped", "print(words[zero - 1])", "index 18446744073709551615, length 3\n"),
    ("trap_byte", "bytes[0] = 255 + one", "byte exceeds 255\n"),
    ("trap_u32", "packed[0] = u32((1 << 32) + zero)", "u32 out of range\n"),
    ("trap_divide", "print(5 / zero)", "division by zero\n"),
    ("trap_remainder", "print(5 % zero)", "division by zero\n"),
    ("trap_divide_signed", "print(i64(5) / i64(zero))", "division by zero\n"),
    ("trap_divide_u32", "print(u32(5) / packed[0])", "division by zero\n"),
    ("trap_divide_float", "print(f32(1.0) / floats32[0])", "division by zero\n"),
    ("trap_divide_minus_zero", "print(f32(1.0) / (-floats32[0]))", "division by zero\n"),
    ("trap_view", "show(view(words, one, three))", "array view out of bounds\n"),
]

# Name, statements and what they print.
LOOPS = [
    ("range_end_once", "n = 2\nfor i in 0..n { n = n + 1 }\nprint(n)", "4"),
    ("range_reversed", "count = 0\nfor i in three..one { count = count + 1 }\nprint(count)", "0"),
    ("and_skips_right", "print(three < words.len && words[three] > 0)", "false"),
    ("or_skips_right", "print(three >= words.len || words[three] > 0)", "true"),
    ("store_before_trap", "for i in 0..2 { words[i] = 7 }\nprint(words[0] + words[1] + words[2])", "14"),
]


def literal(kind, n):
    if kind == "i64":
        return f"(i64({n}))" if n >= 0 else ("((i64(1) << 63))" if n == LOW else f"(-{-n})")
    if kind == "u32":
        return f"u32({n})"
    return f"f32FromBits(u32({n}))" if kind == "f32" else str(n)


def semantics_program():
    lines = ["fn show(a: u64[]) { print(a.len) }"]
    main = ["which = arg(1)", "words = array(3)", "bytes = heap(3)", "packed = u32s(3)", "floats32 = f32s(3)",
            "zero = words[0]", "one = zero + 1", "three = words.len"]
    expected = []
    for name, result, body, kind, cases in VALUES:
        lines.append(f"fn {name}(a: {kind}, b: {kind}) -> {result} {{ return {body} }}")
        for args, want in cases:
            call = f"{name}({', '.join(literal(kind, n) for n in args)})"
            if result == "f32":
                call = f"u64(f32Bits({call}))"
            elif result == "u32":
                call = f"u64({call})"
            main.append(f'if which == "values" {{ print("{name} " + {"truth" if result == "bool" else "text"}({call})) }}')
            expected.append(f"{name} {str(want).lower()}")
    lines.append('fn truth(x: bool) -> string {\nif x { return "true" }\nreturn "false"\n}')
    for name, body, _ in TRAPS:
        main.append(f'if which == "{name}" {{ {body} }}')
    for name, body, _ in LOOPS:
        main.append(f'if which == "{name}" {{\n{body}\n}}')
    return "\n".join(lines) + "\nfn main() {\n" + "\n".join(main) + "\n}\n", expected


class Semantics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        source, cls.expected = semantics_program()
        path = Path(directory.name) / "semantics.vel"
        cls.program = path.with_suffix("")
        path.write_text(source)
        built = subprocess.run([ROOT / "vela", "build", path, "-o", cls.program], cwd=ROOT, env=environment(),
                               capture_output=True, text=True, timeout=120)
        if built.returncode:
            raise AssertionError(built.stdout + built.stderr)

    def run_case(self, name):
        return subprocess.run([self.program, name], capture_output=True, text=True, timeout=20)

    def test_values(self):
        result = self.run_case("values")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout.splitlines(), self.expected)

    def test_traps(self):
        for name, _, message in TRAPS:
            with self.subTest(name):
                result = self.run_case(name)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (70, "", message))

    def test_loops(self):
        for name, _, want in LOOPS:
            with self.subTest(name):
                result = self.run_case(name)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, want + "\n", ""))

    def test_table_names_every_case(self):
        # The tables of these three sections. Later ones may name kernels and their times.
        sections = re.split(r"^## (.+)\n", (HERE / "semantics.md").read_text(), flags=re.M)
        titles = sections[1::2]
        self.assertEqual(titles[:3], ["Values", "Traps", "Loops"])
        named = re.findall(r"^\| `(\w+)` \|", "".join(sections[2:7:2]), re.M)
        self.assertEqual(named, [row[0] for row in VALUES + TRAPS + LOOPS])


@needs_device()
class Metal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        cls.probe = cls.directory / "probe"
        subprocess.run(["clang", "-O2", "-fobjc-arc", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror", HERE / "numeric_probe.m",
                        "-framework", "Metal", "-framework", "Foundation", "-o", cls.probe], check=True, timeout=120)
        cls.prelude = (HERE / "numeric_prelude.metal").read_text()

    def compare(self, group, cases, prelude=None):
        path = self.directory / "prelude.metal"
        path.write_text(prelude or self.prelude)
        result = subprocess.run([self.probe, path, group, str(cases)], capture_output=True, text=True, timeout=900)
        self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
        return result

    def test_every_group(self):
        for group in ("unary", "binary", "shape", "convert", "integer"):
            with self.subTest(group):
                result = self.compare(group, CASES)
                self.assertEqual(result.returncode, 0, result.stdout)

    def test_helpers_of_generated_shaders(self):
        # Ask the module that vela-gpu uses for the text of every helper.
        (self.directory / "prelude.vel").write_text((HERE / "prelude.vel").read_text())
        printer = self.directory / "helpers.vel"
        printer.write_text("import prelude\nfn main() {\n    print(prelude.header())\n"
                           "    for id in 0..prelude.count() { print(prelude.code(id)) }\n}\n")
        made = subprocess.run([ROOT / "vela", "run", printer], cwd=ROOT, env=environment(), capture_output=True, text=True, timeout=120)
        self.assertEqual(made.returncode, 0, made.stderr)
        for group in ("unary", "binary", "shape", "convert", "integer"):
            with self.subTest(group):
                result = self.compare(group, CASES, made.stdout + ADAPTER)
                self.assertEqual(result.returncode, 0, result.stdout)

    # The comparison must notice each mistake that a shader could make.
    def mistake(self, group, old, new, operation):
        broken = self.prelude.replace(old, new)
        self.assertNotEqual(broken, self.prelude)
        result = self.compare(group, 1, broken)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertRegex(result.stdout, rf"(?m)^FAIL {operation} ")

    def test_notices_fused_multiply_add(self):
        self.mistake("shape", "#pragma METAL fp contract(off)", "", "product_plus_at_once")

    def test_notices_flushed_results(self):
        self.mistake("binary", "uint(fabs(r) < 0x1p-126f) & uint(x != 0.0f) & uint(y != 0.0f)", "0u", "mul")

    def test_notices_flushed_operands(self):
        self.mistake("binary", "uint(m - 1u < 0x007fffffu)", "0u", "compare")

    def test_notices_subnormal_constants(self):
        self.mistake("shape", "fabs(r) < 0x1p-126f", "r == 0.0f", "constant_tiny_plus")

    def test_notices_single_rounding(self):
        self.mistake("convert", "if (n >> 53 == 0) return float(n);", "return float(n);", "u64_to_f64_to_f32")


if __name__ == "__main__":
    unittest.main()
