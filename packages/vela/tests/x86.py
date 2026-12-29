"""Run the Linux x86-64 ABI across the Vela, C and Python boundary."""
import ctypes as c
import math
from pathlib import Path
import platform
import random
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA
from crashes import Crashes as CrashCases
from numbers import Numbers as NumberCases, bits


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86(NativeCase):
    def test_native_elf_and_symbols(self):
        exe = self.build('''
fn pipe(a: u64) -> u64 { return a + 1 }
fn open(a: u64) -> u64 { return a + 2 }
fn main() {
    label = arg(1)
    print(pipe(open(label.len)))
    print("São \\"Pico\\" %s")
}
''')
        header = exe.read_bytes()[:20]
        self.assertEqual(header[:6], b"\x7fELF\x02\x01")
        self.assertEqual(header[18:20], b"\x3e\0")  # EM_X86_64
        self.assertEqual(self.run_cmd(exe, "abc").stdout, '6\nSão "Pico" %s\n')

    def test_empty_storage(self):
        exe = self.build("""
fn size(buf: u8[]) -> u64 { return buf.len }
fn main() {
    nothing = []
    print(size(nothing))
}
""")
        self.assertEqual(self.run_cmd(exe).stdout, "0\n")

    def library(self, source):
        path = self.base / "abi.vel"
        path.write_text(source)
        self.run_cmd(VELA, "check", path, "--json")
        self.run_cmd(VELA, "asm", path, "-o", "abi.s")
        self.run_cmd("cc", "-shared", "abi.s", "-o", "abi.so")
        return c.CDLL(str(self.base / "abi.so"))

    def test_sysv_words(self):
        lib = self.library("""
struct Out { q: i64, r: i64, right: i64, left: u64, product: u64 }
fn words(a: i64, b: i64, n: u64, c: u64, d: u64, e: u64, f: u64, g: u64) -> Out {
    return Out(a / b, a % b, a >> n, u64(a) << n, c*d + e*f + g)
}
fn signed(bits: u64) -> i64 { return i64(fromBits(bits)) }
fn unsigned(bits: u64) -> u64 { return u64(fromBits(bits)) }
""")
        word = c.c_uint64

        # A five-word return takes a hidden pointer in the first register.
        class Out(c.Structure):
            _fields_ = [(name, word) for name in "qrslp"]

        words = getattr(lib, "vx_user.words")
        words.argtypes, words.restype = [word]*8, Out
        rng = random.Random(730)
        mask = 2**64 - 1
        for a, b in [(-2**63, -1), (-2**63, 1), (2**63 - 1, -3)] + [
                (c.c_int64(rng.getrandbits(64)).value, c.c_int64(rng.getrandbits(64)).value or 1)
                for _ in range(512)]:
            n, x, y, z, t, u = [rng.getrandbits(64) for _ in range(6)]
            q = abs(a)//abs(b) * (-1 if (a < 0) != (b < 0) else 1)
            expected = (q, a - b*q, a >> (n & 63), a << (n & 63), x*y + z*t + u)
            got = words(a, b, n, x, y, z, t, u)
            self.assertEqual(tuple(getattr(got, key) for key in "qrslp"),
                             tuple(i & mask for i in expected))
        for name, lo, hi in (("signed", -2**63, 2**63-1), ("unsigned", 0, mask)):
            convert = getattr(lib, "vx_user." + name)
            convert.argtypes, convert.restype = [word], word
            for bits, expected in ((0x7ff8000000000001, 0), (0x7ff0000000000000, hi),
                                   (0xfff0000000000000, lo), (0x4008000000000000, 3)):
                self.assertEqual(convert(bits), expected & mask)

    def test_unsigned_width_and_select(self):
        lib = self.library("""
fn quotient(a: u64, b: u64) -> u64 { return a / b }
fn remainder(a: u64, b: u64) -> u64 { return a % b }
fn selectNext(a: u64, b: u64, flag: u64) -> u64 {
    x = a
    if flag & 1 == 0 { x = b } else { x = a + 1 }
    return x
}
""")
        quotient, remainder, select = (getattr(lib, "vx_user." + name)
                                       for name in ("quotient", "remainder", "selectNext"))
        for fn, n in ((quotient, 2), (remainder, 2), (select, 3)):
            fn.argtypes, fn.restype = [c.c_uint64] * n, c.c_uint64
        mask = 2**64 - 1
        edges = (0, 1, 2, 3, 2**32-1, 2**32, 2**32+1, 2**63, mask)
        rng = random.Random(351)
        pairs = [(a, b) for a in edges for b in edges]
        for width in (32, 64):
            pairs.extend((rng.getrandbits(width), rng.getrandbits(k))
                         for k in (8, 32, 64) for _ in range(128))
        for a, b in pairs:
            if b:
                self.assertEqual((quotient(a, b), remainder(a, b)), divmod(a, b), (a, b))
            self.assertEqual(select(a, b, mask), (a + 1) & mask)
            self.assertEqual(select(a, b, mask - 1), b)

    def test_unsigned_zero_guards(self):
        exe = self.build("""fn main() {
    input = arg(1)
    n = input.len
    if arg(2) == "" { print(7 / n) }
    else { print(0xffff_ffff_ffff_ffff % n) }
}
""")
        for args, line in (((), 4), (("", "rem"), 5)):
            result = self.run_cmd(exe, *args, status=70)
            self.assertIn("division by zero", result.stderr)
            self.assertIn(f"example.vel:{line}:", result.stderr)

    def test_float_locals_and_word_boundaries(self):
        lib = self.library("""
fn accumulate(x: f64, n: u64) -> f64 {
    level = -0.0
    for i in 0..n { level = level * 0.75 + x }
    return level * 0.5
}
fn copied(x: f64, n: u64) -> u64 {
    level = x
    for i in 0..n { level = level * 0.75 + x }
    other = level
    if n == 1 { level = 1.0 }
    return floatBits(other)
}
""")
        # A floating-point argument and return cross the ABI as raw words.
        acc, copied = (getattr(lib, "vx_user." + name) for name in ("accumulate", "copied"))
        for fn in (acc, copied):
            fn.argtypes, fn.restype = [c.c_uint64] * 2, c.c_uint64
        rng = random.Random(104)
        inputs = [0, 1 << 63, 1, (1 << 52) - 1, 1 << 52, bits(math.inf), bits(-math.inf),
                  0x7ff800000000003a, 0x7ff0000000000001]
        inputs.extend(rng.getrandbits(64) for _ in range(128))
        for raw in inputs:
            x = struct.unpack("d", struct.pack("Q", raw))[0]
            for n in (0, 1, 2, 17):
                local, other = -0.0, x
                for _ in range(n):
                    local = local * 0.75 + x
                    other = other * 0.75 + x
                self.assertEqual(acc(raw, n), bits(local * 0.5), (raw, n))
                self.assertEqual(copied(raw, n), bits(other) if n else raw, (raw, n))

    def test_json_scan_bounds(self):
        source = Path(__file__).resolve().parents[2] / "vela-json/tests/scan_bounds.c"
        self.run_cmd("cc", "-O3", "-march=native", "-fno-strict-aliasing", source, "-o", "json_bounds")
        self.run_cmd("./json_bounds")

    def runtime_targets(self):
        macros = self.run_cmd("cc", "-march=native", "-dM", "-E", "-x", "c", "/dev/null").stdout
        targets = [("-march=native",)]
        if "__AVX512F__" in macros:
            targets.append(("-march=native", "-mno-avx512f"))
        if "__AVX2__" in macros:
            targets.append(("-march=x86-64",))
        return macros, targets

    def test_hex_and_byte_sum(self):
        source = Path(__file__).with_name("x86_hex.c")
        _, targets = self.runtime_targets()
        for flags in targets:
            with self.subTest(flags=flags):
                self.run_cmd("cc", "-O3", *flags, "-fno-strict-aliasing", source, "-o", "hex")
                self.run_cmd("./hex")

    def test_byte_scans(self):
        source = Path(__file__).with_name("byte_scans.c")
        self.run_cmd("cc", "-O3", "-march=native", "-fno-strict-aliasing", source, "-o", "scans")
        self.run_cmd("./scans")

    def test_hosted_runtime(self):
        source = Path(__file__).with_name("x86_runtime.c")
        macros, targets = self.runtime_targets()
        for flags in targets:
            with self.subTest(flags=flags):
                self.run_cmd("cc", "-O3", *flags, "-fno-strict-aliasing", "-S", source, "-o", "runtime.s")
                self.run_cmd("cc", "runtime.s", "-o", "runtime")
                self.run_cmd("./runtime")
                if flags == ("-march=native",) and "__AVX512F__" in macros:
                    assembly = (self.base / "runtime.s").read_text()
                    body = assembly.split("vx_sum_words:", 1)[1].split(".size", 1)[0]
                    self.assertRegex(body, r"\bvpaddq\b.*%zmm")


def load_tests(loader, tests, pattern):
    suite = loader.loadTestsFromTestCase(X86)
    for cls, cases in (
        (CrashCases, ("exact_line", "each_inline_check", "wide_read", "unicode_columns",
                      "boundaries_and_extremes", "inlined_callee", "file_names_cannot_control_the_terminal")),
        (NumberCases, ("byte_literal_expressions", "signed_float_text_and_records", "zero_guards")),
    ):
        for case in cases:
            suite.addTest(cls("test_" + case))
    return suite


if __name__ == "__main__":
    unittest.main(verbosity=2)
