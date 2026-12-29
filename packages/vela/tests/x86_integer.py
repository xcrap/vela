"""Cross-check native signed decimal fast paths and the full runtime fallback."""
import ctypes as c
from pathlib import Path
import platform
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Integer(NativeCase):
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
