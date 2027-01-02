"""Check that generated Metal asks for nothing that Metal leaves undefined.
undefined.py explains the rules.

    python3 -B packages/vela/bootstrap/gpu/undefined_test.py

This reads text and runs the helper functions on the CPU. It needs no GPU.
order_test.py applies the same rules to every program that it writes.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import math
import platform
import re
import struct
import subprocess
import tempfile
import unittest

import order_test
import undefined
from plan_test import ROOT, TOOLS, environment

HERE = Path(__file__).resolve().parent
NEEDED = unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "requires Apple Silicon")
LOWEST = -2**63
# The budget of a thread, see budget.vel.
WHOLE = int(re.search(r"fn budget\(\) -> u64 \{ return (\d+) \}", (HERE / "weights.vel").read_text())[1])
TYPES = {"u64": ("ulong", 64, "w[i]", "k", "big[i] = {}"),
         "i64": ("long", 64, "i64(w[i])", "s", "big[i] = u64({})"),
         "u32": ("uint", 32, "a[i]", "q", "out[i] = {}")}
PARAMETERS = "w: u64[], a: u32[], b: u8[], f: f32[], k: u64, s: i64, q: u32, x: f32, mut big: u64[], mut out: u32[]"


def operations():
    """A statement for every operation with an edge that Metal leaves open, and
    what the reader has to find in its kernel."""
    for name, (metal, width, element, scalar, store) in TYPES.items():
        for op in ("<<", ">>"):
            # The bits of a signed number move left as those of an unsigned one.
            kind = "ulong" if (name, op) == ("i64", "<<") else metal
            for left in (element, scalar):
                for count in ("k", "i", "(i * k + 1)", "w[i]", "u64(a[i])"):
                    yield store.format(f"{left} {op} {count}"), f"{kind} {op} count"
                for count in (0, width - 1, width, width + 9, 64, 200):
                    yield store.format(f"{left} {op} {count}"), f"{kind} {op} literal"
        for op, helper in (("/", "vela_divide"), ("%", "vela_remainder")):
            divisors = {"u64": ["k", "w[i]", "(k | 1)"], "u32": ["q", "a[i]", "(q | u32(1))"],
                        "i64": ["s", "i64(w[i])", "i64(k | 1)", "-1", "i64(-1)", "-3", str(LOWEST), "-s"]}[name]
            for divisor in divisors:
                for left in (element, scalar):
                    yield store.format(f"{left} {op} {divisor}"), f"{helper} {metal}"
            seven = "u32(7)" if name == "u32" else "7"
            yield store.format(f"{element} {op} {seven}"), f"{metal} {op} literal"
        # Sums and products of signed numbers use the unsigned type, too.
        kind = metal.replace("long", "ulong") if name == "i64" else metal
        for op in "+-*":
            yield store.format(f"{element} {op} {scalar}"), f"{kind} {op}"
    for op in "+-*":
        yield f"if s {op} 1 > s {{ out[i] = q }}", f"ulong {op}"
        yield f"t = i64(0)\n    for j in 0..3 {{ t = t {op} s }}\n    big[i] = u64(t)", f"ulong {op}"
    yield "big[i] = u64(-s)", "ulong -"
    yield "big[i] = u64(-(i64(w[i]) * s))", "ulong *"
    yield f"big[i] = u64({LOWEST} - i64(w[i]))", "ulong -"
    yield "big[i] = b[i] * b[i] - b[i]", "ulong *"
    yield "big[i] = b[i] << 40", "ulong << literal"
    yield "big[i] = u64(f64(f[i]))", "vela_ulong uint"
    yield "big[i] = u64(i64(f64(f[i])))", "vela_long uint"
    yield "big[i] = u64(f64(f[i] * x)) + u64(i64(f64(x)))", "vela_ulong uint"


HEAD = "kernel void vela_k0(constant ulong *args [[buffer(0)]], device uint *v_a [[buffer(2)]], uint at [[thread_position_in_grid]])\n{\n"
NAMES = "    const ulong v_n = args[1];\n    const long v_s = long(args[2]);\n    const uint v_q = uint(args[3]);\n    const float v_x = 1.5f;\n    const uint zero = uint(args[4]);\n    ulong v_t = 0ul;\n"
HELPERS = ("#include <metal_stdlib>\n" + "template <typename T> static T vela_divide(T a, T b) { return a / b; }\n"
           "static long vela_divide(long a, long b) { return b == -1 ? 0l : a / b; }\nstatic ulong vela_ulong(uint bits) { return 0; }\n"
           + "".join(f"static {kind} vela_{name}({kind} a, {kind} b, uint zero{trap}) {{ return a; }}\n"
                     for name in ("divide", "remainder") for kind in ("uint", "ulong", "long") for trap in ("", ", thread uint &trap")))


class Reader(unittest.TestCase):
    """The rules on small texts, which needs neither the compiler nor a Mac."""
    def problems(self, line):
        return undefined.problems(HELPERS + HEAD + NAMES + f"    {line}\n}}\n")

    def test_accepted(self):
        for line in ("v_t = v_n << (v_t & 63ul);", "v_t = v_n >> 63;", "v_a[at ^ zero] = v_q << (v_n & 31ul);", "v_a[3] = v_a[v_a[3] ^ zero] >> 31;",
                     "v_t = ulong(v_s >> (v_n & 63ul));", "v_t = ulong(v_s) * ulong(v_s) - 5ul;", "v_t = ulong(vela_divide(v_s, -1l));",
                     "v_t = ulong(v_s / 3l);", "v_a[at ^ zero] = vela_divide(v_q, v_a[at ^ zero], zero, v_q);", "v_t = vela_ulong(as_type<uint>(v_x));", "v_t = v_n % 7ul;",
                     "if (v_s > -3l && !(v_x < -v_x)) { v_t = 0ul - ulong(v_s); } else { return; }", "const long v_y = long(0x8000000000000000ul);",
                     "for (ulong v_j = 0, end1 = v_n; v_j < end1; v_j++) { if (v_j == 3ul) { continue; } v_t = v_t ^ v_j; }",
                     "v_a[at ^ zero] = 4294967295u - v_q;", "v_t = ulong(-9223372036854775807l);"):
            with self.subTest(line):
                self.assertEqual(self.problems(line), [])

    def test_refused(self):
        for line, what in {
                "v_t = v_n << v_t;": "64 bits", "v_t = v_n >> 64;": "64 bits", "v_t = v_n << (v_t & 127ul);": "64 bits", "v_t = v_n << (v_t | 63ul);": "64 bits",
                "v_a[at ^ zero] = v_q << (v_n & 63ul);": "32 bits", "v_a[at ^ zero] = v_a[at ^ zero] >> 32;": "32 bits", "v_a[at ^ zero] = uint(v_n) >> (v_n & 63ul);": "32 bits",
                "v_t = ulong(v_q << (v_n & 63ul));": "32 bits", "v_t = ulong(v_s >> v_n);": "64 bits", "v_t = ulong(v_s << 3);": "signed number left",
                "v_t = ulong(v_s + 1l);": "calculates + with signed", "if (v_s - 1l > v_s) { return; }": "calculates - with signed",
                "v_t = ulong(v_s * v_s);": "calculates * with signed", "v_t = ulong(-v_s);": "negates", "for (long v_j = 0l; v_j < v_s; v_j++) { v_t = 1ul; }": "counts",
                "v_t = ulong(v_s / v_s);": "zero or -1", "v_t = ulong(v_s / -1l);": "zero or -1", "v_t = ulong(v_s % -1l);": "zero or -1",
                "v_t = v_n / v_t;": "may be zero", "v_t = v_n % 0ul;": "may be zero", "v_t = ulong(v_x);": "float into an integer", "v_t = v_x;": "float into an integer",
                "v_a[at ^ zero] = uint(v_x * 2.0f);": "float into an integer", "v_t = ulong(9223372036854775808l);": "does not fit", "v_a[at ^ zero] = 4294967296u;": "does not fit"}.items():
            with self.subTest(line):
                found = self.problems(line)
                self.assertEqual(len(found), 1, found)
                self.assertIn(what, found[0])

    def test_addresses(self):
        loads = "static uint vela_load(const device uint *data, ulong i, ulong size, thread uint &trap) { return 0; }\n"
        def problems(line):
            return undefined.problems(HELPERS + loads + HEAD + NAMES + f"    uint trap = 0;\n    {line}\n}}\n")

        for line in ("v_a[v_n ^ zero] = 1u;", "v_a[(v_n - ulong(v_q)) ^ zero] = 1u;", "v_a[3ul] = 1u;", "v_a[at ^ zero] = 1u;", "v_a[((v_q + 5u) - at) ^ zero] = 1u;", "v_a[3u] = 1u;", "const uint at1 = (v_q - 1u) ^ zero; v_a[at1] = 1u;",
                     "const ulong at1 = (v_n - 1ul) ^ zero; v_a[at1] = 1u;", "const ulong at1 = 3ul; v_a[at1] = 1u;", "v_a[at ^ zero] = vela_load(v_a, (v_n - 1ul) ^ zero, v_n, trap);", "v_a[at ^ zero] = vela_load(v_a, 3ul, v_n, trap);",
                     "v_a[at ^ zero] = vela_load(v_a, v_n ^ zero, v_n - 1ul, trap);", "v_t = v_n - 1ul; v_a[at ^ zero] = uint(v_t);"):
            with self.subTest(line):
                self.assertEqual(problems(line), [])
        for line in ("v_a[v_n] = 1u;", "v_a[v_n - ulong(v_q)] = 1u;", "v_a[at ^ zero] = v_a[(v_n - 1ul) - ulong(v_q)];", "v_a[(v_n ^ zero) + 1ul] = 1u;", "v_a[v_n ^ 3ul] = 1u;",
                     "v_a[v_n * 18446744073709551615ul] = 1u;", "const ulong at1 = v_n - ulong(v_q); if (at1 >= v_n) { return; } v_a[at1] = 1u;",
                     "ulong v_u = v_n ^ zero; v_a[v_u] = 1u;", "const ulong v_u = 3ul; v_a[v_u + v_n] = 1u;", "for (ulong v_j = 0ul; v_j < v_n; v_j++) { v_a[v_j] = 1u; }",
                     "v_a[at ^ zero] = vela_load(v_a, v_n - ulong(v_q), v_n, trap);", "v_a[v_q > 3u ? v_n : v_n ^ zero] = 1u;",
                     "v_a[at] = 1u;", "v_a[v_q] = 1u;", "v_a[(v_q + 5u) - at] = 1u;", "v_a[uint(v_n) ^ 1u] = 1u;", "v_a[at ^ zero] = vela_load(v_a, at, v_n, trap);", "const uint at1 = v_q - 1u; v_a[at1] = 1u;"):
            with self.subTest(line):
                found = problems(line)
                self.assertEqual(len(found), 1, found)
                self.assertIn("shows an address how", found[0])

    def test_helpers_that_divide(self):
        """A helper without a trap word needs a proof that its divisor is not zero. It handles -1."""
        def problems(line, name="quick_k0", at="uint2 at"):
            head = f"static bool {name}(constant ulong *args, device ulong *v_a, {at})\n{{\n    const uint zero = uint(args[9]);\n    uint trap = 0;\n"
            names = ("    const ulong v_w = args[5];\n    const ulong end_i = args[2];\n    if (v_w > 1000ul) return false;\n    if (end_i > 1000ul) return false;\n"
                     "    if (args[4] > 1000ul) return false;\n    const uint v_n = uint(v_w);\n    const long v_s = long(v_a[3]);\n")
            return undefined.problems(f"{HELPERS}{head}{names}    {line}\n    return true;\n}}\n")

        by, row = "v_a[3] = ulong(vela_divide(7u, v_n, zero));", "const uint v_i = uint(args[1]) + at.y;\n"
        for line in ("v_a[3] = vela_divide(v_w, 7ul, zero);", "v_a[3] = ulong(vela_divide(v_s, -1l, zero));", "v_a[3] = ulong(vela_remainder(v_s, -5l, zero));", "v_a[3] = ulong(vela_divide(v_s, long(0x8000000000000000ul), zero));", "v_a[3] = vela_remainder(7ul, v_w + 1ul, zero);",
                     "v_a[3] = vela_divide(7ul, v_w, zero, trap);", "v_a[3] = ulong(vela_remainder(7u, (v_n & 255u) + 1u, zero));", "if (v_w < 1ul) return false;\n v_a[3] = vela_divide(7ul, v_w, zero);",
                     f"if (v_n > 0u) {{ {by} }}", f"if ((v_s > 3l) && (v_n != 0u)) {{ {by} }}", f"if (((v_n > 0u) && (v_s > 3l)) && (v_s < 9l)) {{ {by} }}",
                     "if ((v_n > 0u) && (vela_divide(7u, v_n, zero) > 1u)) { v_a[3] = 1ul; }", "if (((v_n > 2u) && (v_s > 3l)) && (vela_remainder(7u, v_n, zero) > 1u)) { v_a[3] = 1ul; }",
                     row + "v_a[3] = ulong(vela_divide(7u, v_i + 1u, zero));", "const uint v_j = uint(args[3]) + at.x;\n v_a[3] = ulong(vela_divide(7u, v_j + 1u, zero));"):
            with self.subTest(line):
                self.assertEqual(problems(line), [])
        for line in ("v_a[3] = vela_divide(v_w, 0ul, zero);", "v_a[3] = ulong(vela_divide(v_s, 0l, zero));", "v_a[3] = vela_divide(7ul, v_w, zero);",
                     "v_a[3] = ulong(vela_remainder(7u, v_n & 255u, zero));", "if (v_w < 0ul) return false;\n v_a[3] = vela_divide(7ul, v_w, zero);", by,
                     f"if (v_n > 0u) {{ v_a[3] = 1ul; }} else {{ {by} }}", f"if (v_n > 0u) {{ v_a[3] = 1ul; }} {by}", f"if ((v_s > 3l) && (v_n > 0u)) {{ v_a[3] = 1ul; }} else {{ {by} }}",
                     f"if ((v_s > 3l) || (v_n > 0u)) {{ {by} }}", f"if (((v_s > 3l) || (v_n > 0u)) && (v_s > 4l)) {{ {by} }}", f"if (!(v_n > 0u)) {{ {by} }}",
                     "if ((vela_divide(7u, v_n, zero) > 1u) && (v_n > 0u)) { v_a[3] = 1ul; }", "if ((v_n > 0u) || (vela_divide(7u, v_n, zero) > 1u)) { v_a[3] = 1ul; }",
                     row + "v_a[3] = ulong(vela_divide(7u, v_i, zero));", "const uint v_i = uint(args[1]) + at.x;\n v_a[3] = ulong(vela_divide(7u, v_i + 1u, zero));",
                     "const uint v_k = uint(args[7]) + at.x;\n v_a[3] = ulong(vela_divide(7u, v_k + 1u, zero));"):
            with self.subTest(line):
                found = problems(line)
                self.assertEqual(len(found), 1, found)
                self.assertIn("divides by what may be zero", found[0])
        # Only a quick version has tests at its start.
        self.assertEqual(len(problems(f"if (v_n > 0u) {{ {by} }}", name="other")), 1)

    def test_shifts_that_divide(self):
        helper = "static long vela_shift_divide(long a, uint n) { return a; }\n"
        for line, what in {"v_t = ulong(vela_shift_divide(v_s, 1u));": None, "v_t = ulong(vela_shift_divide(long(v_n), 62u));": None,
                           "v_t = ulong(vela_shift_divide(v_s, 0u));": "a count", "v_t = ulong(vela_shift_divide(v_s, 63u));": "a count", "v_t = ulong(vela_shift_divide(v_s, v_q));": "a count",
                           "v_t = ulong(vela_shift_divide(v_n, 8u));": "without a sign", "v_t = ulong(vela_shift_divide(v_q, 8u));": "without a sign"}.items():
            with self.subTest(line):
                found = undefined.problems(HELPERS + helper + HEAD + NAMES + f"    {line}\n}}\n")
                self.assertEqual(len(found), 0 if what is None else 1, found)
                self.assertIn(what or "", "".join(found))

    def test_addresses_in_helpers(self):
        """Every call hides the index that it gives to these helpers."""
        change = "static void vela_change_add(device uint *a, ulong at, uint value) { BODY }\n"
        halves = "static void vela_change_halves(device atomic_uint *halves, ulong value) { BODY }\n"
        load = "template <typename T> static T vela_load(const device T *data, ulong i, ulong size, thread uint &trap) { BODY }\n"
        kept = "static uint vela_kept(const device uint *data, ulong i) { BODY }\n"
        table = "static void vela_table_add_wide(threadgroup atomic_uint *table, uint at, ulong value) { BODY }\n"
        hold = table.replace("BODY", "") + "static void vela_hold_add_wide(threadgroup atomic_uint *table, thread uint &last, thread ulong &held, uint at, ulong value) { BODY }\n"
        for head, body, whole in ((table, "f(table + at, 1u);", True), (table, "f(table + 2 * at, 1u); f(table + 2 * at + 1, 1u);", True), (table, "f(table + 2 * at - 1, 1u);", False),
                                  (table, "f(table + (at + 1u - 1u), 1u);", False), (table, "f(table + 4 * at, 1u);", False), (table, "f(table + value, 1u);", False),
                                  (hold, "if (last != ~0u) vela_table_add_wide(table, last, held);", True), (hold, "vela_table_add_wide(table, last - 1u, held);", False), (hold, "f(table + at, held);", False),
                                  (change, "f((device atomic_uint *)(a + 2 * at), value);", False), (load, "return data[i];", True), (load, "return data[3];", True), (load, "return data[size];", False), (load, "return data[i - 1ul];", False),
                                  (load, "return data[uint(i)];", False), (load, "return *(data + i);", True), (load, "return *(data + i - 1ul);", False), (load, "return *(i + data);", False),
                                  (load, "return *data;", False), (load, "if (i > 3) { return 0; } return data[i + i];", False), (kept, "return data[i];", False),
                                  (change, "f((device atomic_uint *)(a + at), value);", True), (change, "f((device atomic_uint *)(a + value), at);", False),
                                  (change, "f((device atomic_uint *)(a + (at - 0ul)), value);", False), (change, "device atomic_uint *halves = (device atomic_uint *)(a + at); f(halves + 1, value);", True),
                                  (change, "device atomic_uint *halves = (device atomic_uint *)(a + at); f(halves + (2ul - value), value);", False),
                                  (halves, "f(halves, 1u); f(halves + 1, uint(value));", True), (halves, "f(halves + value, 1u);", False), (halves, "f(halves - 1, 1u);", False)):
            with self.subTest(head[:40] + body):
                found = undefined.problems("#include <metal_stdlib>\n" + head.replace("BODY", body) + HEAD + "}\n")
                self.assertEqual(len(found), 0 if whole else 1, found)

    def test_zero(self):
        """What a kernel gives to a function as the zero, and where it comes from."""
        called = "static ulong vela_rest(ulong a, ulong b, uint zero) { return 0; }\nstatic ulong f_g(ulong v_x, uint zero)\n{\n    return vela_rest(v_x, 7ul, zero);\n}\n"
        start = NAMES.index("    const uint zero")
        for zero, line, whole in (("uint(args[4])", "v_t = f_g(v_n, zero);", True), ("uint(args[4])", "v_t = f_g(v_n, 0u);", False), ("uint(args[4])", "v_t = f_g(v_n, v_q);", False),
                                  ("uint(args[4])", "v_t = f_g(v_n, zero ^ zero);", False), ("uint(args[4])", "v_t = f_g(f_g(v_n, 0u), zero);", False), ("uint(args[4])", "v_t = vela_rest(v_n, 3ul, 0u);", False),
                                  ("0u", "v_t = f_g(v_n, zero);", False), ("uint(args[4] - args[4])", "v_t = f_g(v_n, zero);", False)):
            with self.subTest(line, zero=zero):
                names = NAMES[:start] + f"    const uint zero = {zero};\n    ulong v_t = 0ul;\n"
                found = undefined.problems("#include <metal_stdlib>\n" + called + HEAD + names + f"    {line}\n}}\n")
                self.assertEqual(len(found), 0 if whole else 1, found)

    def test_limits_from_the_start(self):
        """What the quick version may calculate with signed numbers."""
        def read(*lines, name="quick_k0"):
            head = f"static bool {name}(constant ulong *args, device ulong *v_a, uint at)\n{{\n    const uint zero = uint(args[9]);\n"
            near = "static int vela_near(ulong n, thread uint &low) { return 0; }\n"
            return undefined.read(near + head + "".join(f"    {line}\n" for line in (*lines, "return true;")) + "}\n")

        small, size = "if (args[4] + 1048576ul > 2097152ul) return false;", "if (end_i > 1073741824ul) return false;"
        s, end, low = "const int v_s = int(args[4]);", "const ulong end_i = args[2];", "uint low = 1u;"
        positive = "if (end_i < 1ul) return false;"
        for lines in ((small, s, "v_a[at ^ zero] = ulong(long(-v_s));"), (small, s, "v_a[at ^ zero] = ulong(v_s * 2047);"), (small, s, "v_a[at ^ zero] = ulong(long(v_s) * long(v_s));"),
                      (small, s, low, "v_a[at ^ zero] = ulong(long(vela_near(v_a[at ^ zero], low)) * long(v_s));"), (small, s, "const int v_t = v_s - 5;", "v_a[at ^ zero] = ulong(v_t * 2);"),
                      (end, size, "v_a[at ^ zero] = 7ul / (end_i + 1ul);"), (end, size, "const uint v_n = uint(end_i) + 1u;", "v_a[at ^ zero] = 7ul % v_n;"),
                      (end, size, positive, "v_a[at ^ zero] = 7ul / end_i;"), (end, positive, size, "v_a[at ^ zero] = 7ul % uint(end_i);")):
            with self.subTest(lines):
                found = read(*lines)
                self.assertEqual((found.problems, found.proofs), ([], []))
                self.assertNotEqual(read(*lines, name="other").problems, [])
        for line in ("int(long(v_a[at ^ zero]) >> 63)", "int(long(v_a[at ^ zero]) >> 32)", "int(long(v_a[at ^ zero]) % 2147483648l)", "int(long(v_a[at ^ zero]) / 4294967296l)", "-int(v_a[at ^ zero] >> 33)"):
            with self.subTest(line):
                self.assertEqual(read(f"v_a[at ^ zero] = ulong({line});").problems, [])
        for lines in ((end, "v_a[at ^ zero] = ulong(uint(end_i));"), (end, size.replace("1073741824", "4294967296"), "v_a[at ^ zero] = ulong(uint(end_i));"),
                      (end, size, positive.replace("1ul", "0ul"), "v_a[at ^ zero] = 7ul / end_i;"), ("v_a[at ^ zero] = ulong(int(long(v_a[at ^ zero]) >> 31));",), ("v_a[at ^ zero] = ulong(int(long(v_a[at ^ zero]) / 4294967295l));",), ("v_a[at ^ zero] = ulong(int(v_a[at ^ zero] >> 32));",), (s,), (s, small), (small, "v_a[at ^ zero] = ulong(-long(args[3]));"), (small, s, "v_a[at ^ zero] = ulong(v_s * 2048);"), (small, s, "v_a[at ^ zero] = ulong(v_s * v_s);"), (small.replace("1048576", "2147483648"), s, "v_a[at ^ zero] = ulong(-v_s);"),
                      (small, s, "v_a[at ^ zero] = ulong(7 / v_s);"), (small, s, "v_a[at ^ zero] = 7ul / ulong(v_s + 1048577 - 1);"), (end, "v_a[at ^ zero] = 7ul / (end_i + 1ul);"),
                      (end, size, "v_a[at ^ zero] = 7ul / (end_i - 1ul);"), (end, size, "if (at > 3u) {", "const ulong end_i = v_a[at ^ zero];", "v_a[at ^ zero] = 7ul / (end_i + 1ul);", "}"),
                      (end, "if (at > 3u) {", size, "}", "v_a[at ^ zero] = 7ul / (end_i + 1ul);")):
            with self.subTest(lines):
                self.assertEqual(len(read(*lines).problems), 1)
        # A condition helps inside of its branch and nowhere else.
        n, division = "const uint v_n = uint(end_i);", "v_a[at ^ zero] = 7ul / ulong(v_n);"
        for lines, whole in ((("if (v_n > 0u) {", division, "}"), True), (("if (v_n != 0u) {", division, "}"), True), (("if (v_n > 3u) {", "if (at > 5u) {", division, "}", "}"), True),
                             (("if (v_n > 0u) {", "v_a[at ^ zero] = 1ul;", "} else {", division, "}"), False), (("if (v_n > 0u) {", "v_a[at ^ zero] = 1ul;", "}", division), False),
                             (("if (at > 0u) {", division, "}"), False), (("if (v_n != 1u) {", division, "}"), False), (("if (v_n > 0u || at > 3u) {", division, "}"), False),
                             (("if (v_n > 0u) {", "const uint v_n = uint(v_a[at ^ zero]) & 3u;", division, "}"), False), (("while (v_n > 0u) {", division, "}"), False)):
            with self.subTest(lines):
                found = read(end, size, n, *lines)
                self.assertEqual(len(found.problems), 0 if whole else 1)
                self.assertNotEqual(read(end, size, n, *lines, name="other").problems, [])
        # The reader does not follow what changes.
        for lines in ((small, s, "int v_t = 0;", "for (uint v_j = 0u; v_j < 3u; v_j++) {", "v_t = v_t + v_s;", "}"),
                      ("ulong v_x = args[2];", size.replace("end_i", "v_x"), "v_x = v_a[at ^ zero];", "v_a[at ^ zero] = 7ul / (v_x + 1ul);"),
                      ("uint v_t = 9u;", "while (v_t != 0u) {", "v_t = 7u % v_t;", "}")):
            with self.subTest(lines):
                found = read(*lines)
                self.assertEqual((found.problems, len(found.proofs)), ([], 1))
                self.assertNotEqual(read(*lines, name="other").problems, [])

    def test_results(self):
        for body, whole in {"return v_x;": True, "if (v_x == 0ul) { return 1ul; } else { v_x = 3ul; return v_x; }": True,
                            "while (trap == 0) { return 1ul; }": False, "if (v_x == 0ul) { return 1ul; }": False,
                            "if (v_x == 0ul) { return 1ul; } else { v_x = 3ul; }": False, "v_x = 3ul;": False}.items():
            with self.subTest(body):
                found = undefined.problems(f"static ulong f_g(ulong v_x, thread uint &trap)\n{{\n    {body}\n}}\n")
                self.assertEqual([text.split(": ")[1] for text in found], [] if whole else ["may end without a result"])

    def test_unknown_text(self):
        for line in ("v_t = clamp(v_t, 0ul, 3ul);", "v_t = v_u;", "v_a = v_a - 1;", "goto next;", "half v_h = 1.0h;", "v_t = vela_ulong(v_n, v_n);", "v_t <<= 3;", "v_t = v_n << v_x;", "ulong v_u;"):
            with self.subTest(line):
                self.assertRaises(undefined.Unknown, self.problems, line)


def written(work, source):
    """The Metal for a program, by way of the planner that a build uses."""
    with tempfile.TemporaryDirectory(dir=work) as directory:
        program, *outputs = (Path(directory) / name for name in ("program.vel", "flat.vel", "out.vel", "out.s", "out.report"))
        program.write_text(source)
        outputs[0].write_bytes(subprocess.run([TOOLS / "vela-bundle", "--hosted", ROOT, program], check=True, capture_output=True).stdout)
        subprocess.run([TOOLS / "vela-gpu", *outputs], check=True, capture_output=True)
        return order_test.metal(outputs[2].read_bytes())


def prepare(case):
    directory = tempfile.TemporaryDirectory()
    case.addClassCleanup(directory.cleanup)
    case.work = Path(directory.name).resolve()
    start = case.work / "start.vel"
    start.write_text("fn main() {\n    a = u32s(100)\n    for i in 0..a.len { a[i] = u32(i) * u32(3) }\n}\n")
    # This also builds the planner, which the tests run directly.
    subprocess.run([ROOT / "vela", "build", start, "--with-gpu", "-o", case.work / "start"], check=True, capture_output=True, env=environment())


def swapped(text, name, op):
    """Write the calls of a helper that divides as plain divisions."""
    while (at := text.find(name + "(")) >= 0:
        depth, end, commas = 0, at + len(name), []
        while True:
            depth += (text[end] == "(") - (text[end] == ")")
            if depth == 1 and text[end] == ",":
                commas.append(end)
            if depth == 0:
                break
            end += 1
        last = commas[1] if len(commas) > 1 else end
        text = text[:at] + "(" + text[at + len(name) + 1:commas[0]] + f" {op}" + text[commas[0] + 1:last] + ")" + text[end + 1:]
    return text


@NEEDED
class Operations(unittest.TestCase):
    """Every operation by itself, so that none of them is missing by chance."""
    @classmethod
    def setUpClass(cls):
        prepare(cls)
        cls.operations = list(operations())
        functions = [f"fn work{i}({PARAMETERS}) {{\nfor i in 0..w.len {{\n    {line}\n}}\n}}\n" for i, (line, _) in enumerate(cls.operations)]
        cls.source = written(cls.work, "".join(functions) + "fn main() {}\n")
        kernels = re.findall(r"^// work(\d+)\n(kernel void (\w+)\(.*?^}\n)", cls.source, re.M | re.S)
        # A kernel without the call of its quick version, which stands for itself.
        cls.kernels = {int(i): (name, re.sub(r"\n    if \(quick_k.*", "", text)) for i, text, name in kernels}
        cls.quick = {name.replace("quick_", "vela_"): text for text, name in re.findall(r"^(static bool (quick_k\w+)\(.*?^}\n)", cls.source, re.M | re.S)}
        cls.helpers = cls.source[:cls.source.index("\n// work")] + "\n"

    def test_guarded(self):
        self.assertEqual(undefined.problems(self.source), [])
        seen = undefined.read(self.source).seen
        for i, (line, wanted) in enumerate(self.operations):
            with self.subTest(line):
                self.assertIn(i, self.kernels, "no kernel")
                self.assertGreater(seen[self.kernels[i][0]][wanted], 0, f"no {wanted} in {dict(seen[self.kernels[i][0]])}")

    def test_header(self):
        # The bridge asks for both as well, so nothing else would miss them here.
        for line in ("#pragma METAL fp math_mode(safe)\n", "#pragma METAL fp contract(off)\n"):
            self.assertIn(line, self.source[:self.source.index("static ")])

    def test_the_reader_misses_no_guard_that_is_taken_out(self):
        taken = {"vela": 0, "quick": 0}
        for i, (line, wanted) in enumerate(self.operations):
            name, checked = self.kernels[i]
            for version, text in (("vela", checked), ("quick", self.quick.get(name, ""))):
                # What keeps signed numbers small in the quick version is a test at its start.
                signed = version == "quick" and wanted in ("ulong +", "ulong -", "ulong *")
                start = [re.sub(r"\n    if \(args\[\d+\] \+ .*", "", text)] if signed else self.without(wanted, text)
                for changed in start:
                    if version == "quick" and changed == text:
                        continue  # It needed no guard.
                    taken[version] += 1
                    with self.subTest(line, changed=changed):
                        self.assertNotEqual(changed, text)
                        self.assertNotEqual(undefined.problems(self.helpers + changed), [])
        self.assertGreater(taken["vela"], 150)
        self.assertGreater(taken["quick"], 60)

    def without(self, wanted, text):
        """The text without the guard of an operation."""
        if wanted.endswith("count"):
            return [re.sub(r" & (31|63)ul\)", ")", text), re.sub(r" & (31|63)ul\)", lambda m: f" & {2 * int(m[1]) + 1}ul)", text)]
        if wanted.startswith("vela_divide"):
            return [swapped(text, "vela_divide", "/")]
        if wanted.startswith("vela_remainder"):
            return [swapped(text, "vela_remainder", "%")]
        if wanted.startswith(("vela_ulong", "vela_long")):
            return [re.sub(r"vela_(ulong|long)\(", r"\1(1.0f * ", text)]
        if wanted in ("ulong +", "ulong -", "ulong *") and "v_s" in text:
            return [re.sub(r"\bulong\b", "long", re.sub(r"(\d)ul\b", r"\1l", re.sub(r"ulong\((v_s|v_t)\)", r"\1", text)))]
        return []


# Enough of Metal's library for the helpers. as_type copies bits, clz and ctz
# are defined for zero, and there is only one thread.
LIBRARY = """
#include <atomic>
#include <bit>
#include <cmath>
typedef unsigned char uchar;
typedef unsigned int uint;
typedef unsigned long ulong;
#define device
#define thread
#define constant
namespace metal {
using std::abs;
using std::memory_order_relaxed;
typedef std::atomic<uint> atomic_uint;
struct uint2 { uint low, high; uint2(uint a, uint b) : low(a), high(b) {} };
template <typename T, typename F> T as_type(F x) { return std::bit_cast<T>(x); }
inline ulong clz(ulong x) { return x == 0 ? 64 : __builtin_clzl(x); }
inline uint min(uint x, uint y) { return x < y ? x : y; }
inline uint subsat(uint x, uint y) { return x > y ? x - y : 0; }
inline uint ctz(uint x) { return x == 0 ? 32 : __builtin_ctz(x); }
inline void atomic_store_explicit(atomic_uint *to, uint x, std::memory_order) { *to = x; }
namespace precise { using std::sqrt; }
}
"""
# Call every helper with the edges, or all pairs of them, and print the bits of
# the results.
CALLS = """
#include <cstdio>
static const ulong words[] = {WORDS};
static const ulong factors[] = {FACTORS};
static const uint floats[] = {FLOATS}, divisors[] = {DIVISORS};
static const uint shares[] = {1, 3, 2048, WHOLE - 1, WHOLE}, budgets[] = {0, 1, 2, 1000, 8192, WHOLE - 1, WHOLE};
template <typename T> static void integers(const char *name) {
    for (ulong x : factors) for (ulong y : factors) {
        const T a = T(x), b = T(y);
        uint zero = 0, rest = 0;
        const T first = vela_divide(a, b, 0u, zero), second = vela_remainder(a, b, 0u, rest);
        printf("%s %lu %lu %lu %lu %u %u\\n", name, ulong(a), ulong(b), ulong(first), ulong(second), zero, rest);
        if (b != 0 && (first != vela_divide(a, b, 0u) || second != vela_remainder(a, b, 0u))) return;
    }
}
int main() {
    integers<ulong>("ulong");
    integers<long>("long");
    integers<uint>("uint");
    for (ulong x : words) {
        uint trap = 0, other = 0;
        const uint small = vela_narrow(x, trap);
        const float a = vela_float(x), b = vela_float(long(x));
        const ulong loaded = vela_load(words, x, 3, other);
        printf("word %lu %u %u %u %u %lu %u %lu %ld\\n", x, small, trap, as_type<uint>(a), as_type<uint>(b), loaded, other, vela_apart(x), vela_apart(long(x)));
        uint low = 5;
        const int near = vela_near(x, low);
        printf("near %lu %d %u\\n", x, near, low);
        for (uint n = 1; n < 63; n++) printf("shift %lu %u %lu %lu\\n", x, n, ulong(vela_shift_divide(long(x), n)), ulong(vela_shift_remainder(long(x), n)));
    }
    for (uint x : floats) {
        uint trap = 0;
        vela_take(x, trap);
        printf("float %u %lu %ld %u %u\\n", x, vela_ulong(x), vela_long(x), vela_quiet(x), trap);
        uint low = ~0u, other = ~0u, nan = ~0u, unsure = ~0u;
        const uint same = as_type<uint>(vela_kept(as_type<float>(x), low)), copy = as_type<uint>(vela_kept(x, other));
        const uint bits = vela_bits(as_type<float>(x), nan), compared = as_type<uint>(vela_sure(as_type<float>(x), unsure));
        printf("rank %u %u %u %u %d %d %u %d %u %d\\n", x, vela_rank(as_type<float>(x)), same, copy, low >= vela_enough, other >= vela_enough,
            bits, nan >= vela_enough, compared, unsure >= vela_enough);
        for (uint y : divisors) {
            uint zero = 0, small = ~0u;
            const float r = vela_quotient(as_type<float>(x), as_type<float>(y), zero, small);
            printf("quotient %u %u %u %u %d\\n", x, y, r != r ? NAN_BITS : as_type<uint>(r), zero, small >= vela_enough);
        }
        for (uint y : floats) {
            const float a = as_type<float>(x), b = as_type<float>(y);
            vela_add(a, b, trap), vela_sub(a, b, trap), vela_mul(a, b, trap), vela_div(a, b, trap), vela_sqrt(a, trap);
        }
    }
    for (uint each : shares) for (uint left : budgets) {
        uint rest = left;
        const bool enough = vela_turn(each, rest);
        printf("turn %u %u %d %u\\n", each, left, enough, rest);
        for (ulong from : factors) for (ulong to : factors) {
            uint after = left;
            const ulong end = vela_span(from, to, each, after);
            printf("span %u %u %lu %lu %lu %u\\n", each, left, from, to, end, after);
        }
    }
    for (uint trap = 0; trap < 16; trap++) {
        atomic_uint fault{0};
        vela_report(&fault, trap);
        printf("report %u %u\\n", trap, uint(fault));
    }
}
"""
EVERY = f"""fn work({PARAMETERS}) {{
for i in 0..w.len {{
    less = f[i] < x
    big[i] = (w[i] / k + w[i] % k) ^ u64(s / i64(k) + s % i64(k)) ^ u64(f64(x)) ^ u64(i64(f64(x))) ^ u64(s / 256) ^ u64(s % 256)
    out[i] = f32Bits(sqrt(f[i] + x) - f[i] * x / f32(f64(w[i])) * f32(f64(s))) ^ u32(w[i])
    f[i] = f32(f64(f[i]))
    t = 0
    for j in 0..i / k {{ t = t + j * k }}
    while t % 7 != 3 {{ t = t + 1 }}
    if less {{ t = t + 1 }}
    big[i] = big[i] + t
}}
}}
fn near({PARAMETERS}) {{ for i in 0..w.len {{ big[i] = u64(i64(w[i]) * s) }} }}
fn far({PARAMETERS}) {{
for i in 0..w.len {{
    t = 0
    for j in 0..w[i] % 3 {{ t = t + w[w.len - 1 - j] }}
    big[i] = t
}}
}}
fn main() {{}}
""".replace("f: f32[]", "mut f: f32[]")


def float_bits(x):
    """The bits of a number that was rounded to f64 and then to f32."""
    return struct.unpack("<I", struct.pack("<f", float(x)))[0]


def float_bits_near(x):
    """The same with an infinity for a number that is too large."""
    try:
        return float_bits(x)
    except OverflowError:
        return float_bits(math.copysign(math.inf, x))


def truncated(bits, low, high):
    x = struct.unpack("<f", struct.pack("<I", bits))[0]
    return 0 if math.isnan(x) else low if x <= low else high if x >= high else int(x)


@NEEDED
class Helpers(unittest.TestCase):
    """Run the helpers on the CPU, where Clang stops at anything undefined."""
    @classmethod
    def setUpClass(cls):
        prepare(cls)
        source = written(cls.work, EVERY)
        cls.text = source[:source.index("\n// work")] + "\n"

        def edges(powers, *others):
            return sorted({(sign * x + d) % 2**64 for x in (0, *others, *(1 << i for i in powers)) for sign in (1, -1) for d in (-1, 0, 1)})

        cls.words = edges(range(64), 3 << 52, 5 << 53, 2**60 + 2**36)
        cls.factors = edges((2, 7, 31, 32, 62, 63), 10)
        sizes = [0, 1, 0x7FFFFF, 0x7F800000, 0x7F800001, 0x7FC00000, 0x7FFFFFFF, *((126 + i << 23) + d for i in range(0, 129) for d in (-1, 0, 1, 0x555555))]
        cls.floats = sorted({x | sign for x in sizes for sign in (0, 1 << 31)})
        # 2^-51 appears as a quotient, and so do its neighbors.
        cls.divisors = [float_bits(sign * x) for sign in (1, -1) for x in (0.0, 1.0, 1.5, 0.75, 3.0, 2.0**51, 2.0**76, 2.0**127, 2.0**-126, 2.0**-149, math.inf, math.nan)]

    def run_helpers(self, text):
        with tempfile.TemporaryDirectory(dir=self.work) as directory:
            (Path(directory) / "metal_stdlib").write_text(LIBRARY)
            code = Path(directory) / "helpers.cpp"
            calls = CALLS
            for name, numbers in {"WORDS": self.words, "FACTORS": self.factors, "FLOATS": self.floats, "DIVISORS": self.divisors, "WHOLE": [WHOLE], "NAN_BITS": [0x7FC00000]}.items():
                calls = calls.replace(name, ", ".join(f"{x}ul" for x in numbers))
            code.write_text(text + calls)
            program = Path(directory) / "helpers"
            subprocess.run(["/usr/bin/clang++", "-std=c++20", "-O1", "-Wno-unknown-pragmas", "-fsanitize=undefined,float-cast-overflow",
                            "-fno-sanitize-recover=all", "-I", directory, code, "-o", program], check=True, capture_output=True, text=True)
            return subprocess.run([program], capture_output=True, text=True)

    def test_every_helper_runs(self):
        named = set(re.findall(r"^(?:template <typename T> )?static \w+ (vela_\w+)\(", self.text, re.M))
        known = set(re.findall(r"static \w+ (vela_\w+)\(|static T \" \+ name", (HERE / "prelude.vel").read_text())) - {""}
        self.assertEqual(named, (known | set(re.findall(r'return "(vela_\w+)"', (HERE / "prelude.vel").read_text()))))
        for name in named:
            self.assertIn(name + "(", CALLS)

    def test_results(self):
        done = self.run_helpers(self.text)
        self.assertEqual(done.stderr, "")
        self.assertEqual(done.returncode, 0)
        lines = [line.split() for line in done.stdout.splitlines()]
        self.assertEqual(len(lines), (3 + 5 * 7) * len(self.factors)**2 + 5 * 7 + (2 + 62) * len(self.words) + (2 + len(self.divisors)) * len(self.floats) + 16)

        def signed(x):
            return x - 2**64 if x >> 63 else x

        for kind, *numbers in lines:
            numbers = [int(x) for x in numbers]
            if kind in ("ulong", "uint", "long"):
                a, b, *got = numbers
                if b == 0:
                    want = [0, 0, 2, 2]
                else:
                    if kind == "long":
                        a, b = signed(a), signed(b)
                    quotient = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
                    want = [quotient % 2**64, (a - quotient * b) % 2**64, 0, 0]
            elif kind == "word":
                x, *got = numbers
                fits = x < 2**32
                want = [x % 2**32, 0 if fits else 4, float_bits(x), float_bits(signed(x)), self.words[x] if x < 3 else 0, 0 if x < 3 else 1, x, signed(x)]
            elif kind == "near":
                x, *got = numbers
                low, high = undefined.LIMITS["vela_near"]
                want = [signed(x), 5] if low <= signed(x) <= high else [0, 0]
            elif kind == "shift":
                x, n, *got = numbers
                quotient = abs(signed(x)) >> n if signed(x) >= 0 else -(abs(signed(x)) >> n)
                want = [quotient % 2**64, (signed(x) - (quotient << n)) % 2**64]
            elif kind == "float":
                x, *got = numbers
                size = x & 0x7FFFFFFF
                want = [truncated(x, 0, 2**64 - 1), truncated(x, LOWEST, 2**63 - 1), x | 0x400000 if size > 0x7F800000 else x,
                        8 if 0 < size < 0x800000 or size > 0x7F800000 else 0]
            elif kind == "rank":
                # Only a number between zero and 2^-51 is not enough, and only the bits or a comparison of a NaN.
                x, *got = numbers
                fine = not 0 < x & 0x7FFFFFFF < 0x26000000
                number = x & 0x7FFFFFFF <= 0x7F800000
                want = [(2 * x - 1) % 2**32, x, x, fine, fine, x, number, x, number]
            elif kind == "quotient":
                x, y, *got = numbers
                a, b = (struct.unpack("<f", struct.pack("<I", w))[0] for w in (x, y))
                if b == 0:
                    want = [0, 2, 1]
                else:
                    r = 0x7FC00000 if math.isnan(a) or math.isnan(b) or math.isinf(a) and math.isinf(b) else float_bits_near(a / b)
                    # A result that is zero must come from a zero.
                    want = [r, 0, r & 0x7FFFFFFF >= 0x26000000 or a == 0]
            elif kind == "turn":
                each, left, *got = numbers
                want = [int(left > each), max(left - each, 0)]
            elif kind == "span":
                each, left, start, end, *got = numbers
                cost = max(end - start, 0) * each
                want = [0, 0] if cost > left else [end, left - cost]
            else:
                trap, *got = numbers
                want = [0 if trap == 0 else (trap & -trap).bit_length()]
            self.assertEqual(got, want, (kind, numbers))

    def test_a_missing_guard_is_noticed(self):
        guards = {
            "b == -1 ? long(0ul - ulong(a)) : ": "", "b == -1 ? 0l : ": "", "if (b == 0) { trap |= 2u; return 0; }": "",
            "if (n >> 53 == 0) return float(n);": "", "-vela_float(0ul - ulong(n))": "-vela_float(ulong(-n))",
            "if (power > 190u) return ~0ul;": "", "if (power > 189u) return": "if (power > 250u) return"}
        for guard in guards:
            self.assertIn(guard, self.text)
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(lambda guard: self.run_helpers(self.text.replace(guard, guards[guard])), guards))
        for guard, done in zip(guards, results):
            with self.subTest(guard):
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("runtime error: ", done.stderr)


if __name__ == "__main__":
    unittest.main()
