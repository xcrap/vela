"""Compare exact binary scale-add emission with separate IEEE operations."""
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


def bits(x):
    return struct.unpack("Q", struct.pack("d", x))[0]


def number(word):
    return struct.unpack("d", struct.pack("Q", word))[0]


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Scaled(NativeCase):
    def test_unsigned_conversion(self):
        src = self.base / "unsigned.vel"
        src.write_text("""
fn truncate(x: f64) -> u64 { return u64(x) }
fn weighted(xs: f64[], initial: f64) -> u64 {
    level = initial
    total = 0
    for sample in xs {
        level = level + (sample - level) * 0.25
        total = total + u64(level * 128.0)
    }
    return total
}
""")
        self.run_cmd(VELA, "asm", src, "-o", "unsigned.s")
        self.run_cmd("cc", "-shared", "unsigned.s", "-o", "unsigned.so")
        lib = c.CDLL(str(self.base / "unsigned.so"))
        word = c.c_uint64
        truncate = getattr(lib, "vx_user.truncate")
        truncate.argtypes, truncate.restype = [word], word
        mask = 2**64 - 1

        def reference(value):
            if not value > 0:
                return 0
            return mask if value >= 2**64 else int(value)

        rng = random.Random(3492)
        edges = [0, 1, (1 << 52) - 1, bits(math.inf), bits(math.inf) + 1,
                 bits(math.inf) - 1, 0x7ff8000012345678]
        for exponent in (0, 31, 32, 52, 53, 62, 63, 64):
            edges.extend(bits(float(1 << exponent)) + i for i in range(-2, 3))
        cases = edges + [v | (1 << 63) for v in edges]
        cases.extend(rng.getrandbits(64) for _ in range(4096))
        for value in cases:
            self.assertEqual(truncate(value), reference(number(value)), hex(value))

        weighted = getattr(lib, "vx_user.weighted")
        weighted.argtypes, weighted.restype = [c.POINTER(c.c_double), word, word], word
        samples = [rng.uniform(-1e18, 1e18) for _ in range(257)]
        data = (c.c_double * len(samples))(*samples)
        level, total = -0.0, 0
        for n in range(len(samples) + 1):
            if n:
                level += (samples[n - 1] - level) * 0.25
                total = (total + reference(level * 128.0)) & mask
            self.assertEqual(weighted(data, n, bits(-0.0)), total)

        assembly = (self.base / "unsigned.s").read_text()
        body = assembly.split("vx_user.truncate:", 1)[1].split(".size", 1)[0]
        self.assertNotRegex(body, r"\bv?u?comisd\b")

    def test_integer_difference(self):
        src = self.base / "difference.vel"
        src.write_text("""
fn approach(a: u64, y: f64) -> f64 { return y + (f64(a) - y) * 0.125 }
fn signedSample(a: i64, y: f64) -> f64 { return 0.5 * (f64(a) - y) + y }
fn increasing(a: u64, y: f64) -> f64 { return y + (f64(a) - y) * 2.0 }
""")
        self.run_cmd(VELA, "asm", src, "-o", "difference.s")
        self.run_cmd("cc", "-shared", "difference.s", "-o", "difference.so")
        lib = c.CDLL(str(self.base / "difference.so"))
        samples = [0, 1, 2, (1 << 53) - 1, 1 << 53, (1 << 63) - 1, 1 << 63, 2**64 - 1]
        rng = random.Random(901)
        for name, scale in (("approach", 0.125), ("signedSample", 0.5), ("increasing", 2.0)):
            fn = getattr(lib, "vx_user." + name)
            fn.argtypes, fn.restype = [c.c_uint64, c.c_uint64], c.c_uint64
            for raw in samples:
                x = float(c.c_int64(raw).value if name == "signedSample" else raw)
                # A zero sample can put the product halfway between subnormals.
                values = [0, 1, 3, 4, 5, 12, 1 << 52, bits(math.inf) - 1,
                          bits(math.inf), 0x7ff8000012345678]
                values += [v | (1 << 63) for v in values]
                values += [bits(x), bits(math.nextafter(x, -math.inf)),
                           bits(math.nextafter(x, math.inf))]
                values += [rng.getrandbits(64) for _ in range(512)]
                for v in values:
                    y = number(v)
                    expect = (x - y) * scale + y
                    got = fn(raw, v)
                    if math.isnan(expect):
                        self.assertTrue(math.isnan(number(got)))
                    else:
                        self.assertEqual(got, bits(expect), (name, raw, hex(v)))
        macros = self.run_cmd("cc", "-march=native", "-dM", "-E", "-x", "c", "/dev/null").stdout
        if "__FMA__" in macros:
            assembly = (self.base / "difference.s").read_text()
            body = assembly.split("vx_user.approach:", 1)[1].split(".size", 1)[0]
            self.assertRegex(body, r"\bvfmadd\d*sd\b")
            self.assertNotRegex(body, r"\bshr[qxl]?\s+\$52")

    def test_scale_add(self):
        src = self.base / "scale.vel"
        src.write_text("""
fn small(x: f64, y: f64) -> f64 { return y + x * 0.125 }
fn large(x: f64, y: f64) -> f64 { return 16.0 * x + y }
fn inexact(x: f64, y: f64) -> f64 { return x * 134217727.0 + y }
fn shared(x: f64, y: f64) -> f64 {
    p = x * 0.5
    q = p + y
    return q - p
}
fn moving(xs: f64[], initial: f64) -> f64 {
    level = initial
    for sample in xs { level = level + (sample - level) * 0.25 }
    return level
}
""")
        self.run_cmd(VELA, "asm", src, "-o", "scale.s")
        self.run_cmd("cc", "-shared", "scale.s", "-o", "scale.so")
        lib = c.CDLL(str(self.base / "scale.so"))
        word = c.c_uint64
        values = [0, 1, 4, 5, 12, bits(math.inf), 0x7ff8000012345678]
        for exponent in (1, 3, 4, 5, 1023, 2042, 2043, 2044, 2046):
            values.extend((exponent << 52) + i for i in (-1, 0, 1, (1 << 52) - 1))
        values += [v | (1 << 63) for v in values]
        pairs = [(x, y) for x in values for y in values]
        rng = random.Random(4187)
        pairs.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(4096))
        # Fusing this non-power would give -1.0 instead of +0.0.
        pairs.append((bits(134217729.0), bits(-18014398509481984.0)))
        for name, scale in (("small", 0.125), ("large", 16.0),
                            ("inexact", 134217727.0), ("shared", 0.5)):
            fn = getattr(lib, "vx_user." + name)
            fn.argtypes, fn.restype = [word, word], word
            for x, y in pairs:
                a, b = number(x), number(y)
                product = a * scale
                value = b + product if name == "small" else product + b
                if name == "shared":
                    value -= product
                result = fn(x, y)
                # A sole NaN retains its payload. The CPU may pick either
                # of two NaNs, or supply a fresh one for infinity - infinity.
                if math.isnan(value) and math.isnan(a) == math.isnan(b):
                    self.assertTrue(math.isnan(number(result)))
                else:
                    self.assertEqual(result, bits(value), (name, hex(x), hex(y)))

        moving = getattr(lib, "vx_user.moving")
        moving.argtypes, moving.restype = [c.POINTER(c.c_double), word, word], word
        samples = [rng.uniform(-1e8, 1e8) for _ in range(257)]
        data = (c.c_double * len(samples))(*samples)
        level = -0.0
        for n in range(len(samples) + 1):
            if n:
                level += (samples[n - 1] - level) * 0.25
            self.assertEqual(moving(data, n, bits(-0.0)), bits(level))

        macros = self.run_cmd("cc", "-march=native", "-dM", "-E", "-x", "c", "/dev/null").stdout
        assembly = (self.base / "scale.s").read_text()
        for name in ("small", "large", "moving", "shared", "inexact"):
            body = assembly.split("vx_user." + name + ":", 1)[1].split(".size", 1)[0]
            if "__FMA__" in macros and name in ("small", "large", "moving"):
                self.assertRegex(body, r"\bvfmadd\d*sd\b")
            else:
                self.assertNotRegex(body, r"\bvfmadd\d*sd\b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
