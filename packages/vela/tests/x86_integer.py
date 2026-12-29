"""Cross-check native integer reductions and signed decimal fast paths."""
import ctypes as c
from pathlib import Path
import platform
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Integer(NativeCase):
    def test_masked_fold(self):
        src = self.base / "fold.vel"
        src.write_text("""
fn filterFold(xs: u64[], threshold: u64, salt: u64, scale: u64, seed: u64) -> u64 {
    acc = seed
    for x in xs {
        if (x & 1023) >= threshold { acc = (acc ^ (x * 13 + salt)) * scale }
    }
    return acc
}

fn signedFold(xs: u64[], threshold: u64, salt: u64, scale: u64, seed: u64) -> u64 {
    acc = seed
    for x in xs {
        if i64(x) < i64(threshold) { acc = (acc - (x ^ salt)) * scale }
    }
    return acc
}
""")
        self.run_cmd(VELA, "asm", src, "-o", "fold.s")
        self.run_cmd("cc", "-shared", "fold.s", "-o", "fold.so")
        lib = c.CDLL(str(self.base / "fold.so"))
        word = c.c_uint64
        mask = 2**64 - 1
        values = [0, 1, 1022, 1023, 1024, 1025, 2**63 - 1, 2**63, mask, mask - 1]
        xs = (word * len(values))(*values)
        seed, salt = mask - 5, 2**63 + 13
        for name in ("filterFold", "signedFold"):
            fold = getattr(lib, "vx_user." + name)
            fold.argtypes, fold.restype = [c.POINTER(word)] + [word] * 5, word
            for n in (0, 1, 7, len(values)):
                for threshold in (0, 1, 511, 1023, 1024, 2**63, mask):
                    # A zero multiplier must still act as one on skipped iterations.
                    for scale in (0, 1, 2, 31, 2**63, mask):
                        expected = seed
                        for x in values[:n]:
                            if name == "filterFold":
                                if (x & 1023) >= threshold:
                                    expected = ((expected ^ (x * 13 + salt)) * scale) & mask
                            elif c.c_int64(x).value < c.c_int64(threshold).value:
                                expected = ((expected - (x ^ salt)) * scale) & mask
                        self.assertEqual(fold(xs, n, threshold, salt, scale, seed), expected,
                                         (name, n, threshold, scale))

        # On Sapphire Rapids, GCC 14 used to merge the two selects into
        # a branch. Other targets can choose different branchless sequences.
        # Allow either conditional moves or arithmetic predicate masks.
        macros = self.run_cmd("cc", "-march=native", "-dM", "-E", "-x", "c", "/dev/null").stdout
        if "#define __GNUC__ 14\n" in macros and "__tune_sapphirerapids__" in macros:
            assembly = (self.base / "fold.s").read_text()
            for name in ("filterFold", "signedFold"):
                body = assembly.split("vx_user." + name + ":", 1)[1].split(".size", 1)[0]
                self.assertRegex(body, r"\b(cmov|set|sbb)[a-z]+\b")

    def test_short_decimal_tokens(self):
        # The scalar runtime is covered by Scanning.test_integer_prefixes.
        # Link a sentinel stub to ensure common short tokens stay inline.
        src = self.base / "scanner.vel"
        src.write_text("""
import scan
fn parse(s: string, start: u64) -> scan.Integer {
    return scan.integer(s, start)
}
""")
        self.run_cmd(VELA, "asm", src, "-o", "scanner.s")
        (self.base / "stub.c").write_text("""
#include <stdint.h>
typedef struct { uint64_t value, end; } Integer;
#ifdef __SSSE3__
unsigned packed = 1;
#else
unsigned packed;
#endif
Integer vx_scan_integer(uint64_t text, uint64_t start) {
    return (Integer){UINT64_MAX, UINT64_MAX};
}
""")
        self.run_cmd("cc", "-march=native", "-shared", "-fPIC", "scanner.s", "stub.c", "-o", "scanner.so")
        lib = c.CDLL(str(self.base / "scanner.so"))

        class Integer(c.Structure):
            _fields_ = [("value", c.c_int64), ("end", c.c_uint64)]

        parse = getattr(lib, "vx_user.parse")
        parse.argtypes, parse.restype = [c.c_void_p, c.c_uint64], Integer
        packed = c.c_uint.in_dll(lib, "packed").value

        def check(data, start, expected=None):
            # One length word before the data. There is no readable sentinel
            # in the contract, even when the last text byte is a digit.
            buf = c.create_string_buffer(len(data) + 8)
            buf.raw = len(data).to_bytes(8, "little") + data
            hit = parse(c.addressof(buf) + 8, start)
            if expected and packed:
                self.assertEqual((hit.value, hit.end), expected, (data, start))
            else:
                self.assertEqual((hit.value, hit.end), (-1, 2**64 - 1), (data, start))

        # Every non-digit, including high-bit bytes, in every stop lane.
        # Digits following the stop must never affect the prefix value.
        for sign in (b"", b"+", b"-"):
            for count in range(1, 8 - len(sign)):
                token = sign + b"0987654"[:count]
                for byte in range(256):
                    if 48 <= byte <= 57:
                        continue
                    start = byte % 16
                    data = b"." * start + token + bytes([byte]) + b"9" * (7 - len(token))
                    check(data, start, (int(token), start + len(token)))

        # The fallback handles long runs, short reads and out-of-range starts.
        for n in range(9):
            check(b"1" * n, 0)
        check(b"1" * 8, 2**64 - 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
