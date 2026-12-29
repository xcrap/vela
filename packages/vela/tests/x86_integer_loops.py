"""Cross-check narrow shift-add updates against wrapping scalar math."""
import ctypes as c
from pathlib import Path
import platform
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86IntegerLoops(NativeCase):
    def test_masked_updates(self):
        src = self.base / "updates.vel"
        src.write_text("""
fn narrow(n: u64, x: u64, y: u64) -> u64 {
    p = x
    v = y
    for i in 0..n {
        v = (v + 29 + (p >> 7)) & 65535
        p = p + v
    }
    return p ^ (v << 32)
}

fn byteStep(n: u64, x: u64, y: u64) -> u64 {
    p = x
    v = y
    for i in 0..n {
        v = ((p >> 17) + v) & 255
        p = p - v
    }
    return p ^ v
}

fn shared(x: u64, y: u64) -> u64 {
    t = y + (x >> 7)
    v = t & 65535
    return t ^ (v << 1)
}

fn sparse(x: u64, y: u64) -> u64 {
    return (y + (x >> 7)) & 65281
}
""")
        self.run_cmd(VELA, "check", src, "--json")
        self.run_cmd(VELA, "asm", src, "-o", "updates.s")
        self.run_cmd(VELA, "asm", src, "-o", "again.s")
        assembly = (self.base / "updates.s").read_text()
        self.assertEqual(assembly, (self.base / "again.s").read_text())
        self.run_cmd("cc", "-shared", "updates.s", "-o", "updates.so")
        lib = c.CDLL(str(self.base / "updates.so"))

        def word_function(name, arity):
            fn = getattr(lib, "vx_user." + name)
            fn.argtypes = [c.c_uint64] * arity
            fn.restype = c.c_uint64
            return fn

        narrow = word_function("narrow", 3)
        byte_step = word_function("byteStep", 3)
        shared = word_function("shared", 2)
        sparse = word_function("sparse", 2)
        top = (1 << 64) - 1
        edges = [0, 1, 255, 256, 65535, 65536, 1 << 63, top - 1, top]
        rng = random.Random(386)
        pairs = [(x, y) for x in edges for y in edges]
        pairs.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(512))
        for x, y in pairs:
            t = (y + (x >> 7)) & top
            self.assertEqual(shared(x, y), t ^ ((t & 65535) << 1))
            self.assertEqual(sparse(x, y), t & 65281)
            p, v, q, b = x, y, x, y
            for n in range(65):
                self.assertEqual(narrow(n, x, y), p ^ ((v << 32) & top))
                self.assertEqual(byte_step(n, x, y), q ^ b)
                v = (v + 29 + (p >> 7)) & 65535
                p = (p + v) & top
                b = ((q >> 17) + b) & 255
                q = (q - b) & top

        def body(name):
            return assembly.split("vx_user." + name + ":", 1)[1].split(".size", 1)[0]

        self.assertRegex(body("narrow"), r"\baddw\b")
        self.assertRegex(body("byteStep"), r"\baddb\b")
        for fallback in ("shared", "sparse"):
            self.assertNotRegex(body(fallback), r"\badd[wb]\b")

    def test_even_shift_odd_increment(self):
        src = self.base / "choose.vel"
        src.write_text("""
fn selectStep(n: u64, x: u64, step: u64) -> u64 {
    v = x
    for i in 0..n {
        if (v & 1) == 0 { v = v >> 1 }
        else { v = v * step + 1 }
    }
    return v
}

fn fixedStep(n: u64, x: u64, step: u64) -> u64 {
    v = x
    for i in 0..n {
        if (v & 1) == 0 { v = v >> 1 }
        else { v = v * 5 + 1 }
    }
    return v
}

fn otherBit(n: u64, x: u64, step: u64) -> u64 {
    v = x
    for i in 0..n {
        if (v & 2) == 0 { v = v >> 1 }
        else { v = v * step + 1 }
    }
    return v
}

fn otherShift(n: u64, x: u64, step: u64) -> u64 {
    v = x
    for i in 0..n {
        if (v & 1) == 0 { v = v >> 2 }
        else { v = v * step + 1 }
    }
    return v
}
""")
        self.run_cmd(VELA, "check", src, "--json")
        self.run_cmd(VELA, "asm", src, "-o", "choose.s")
        self.run_cmd("cc", "-shared", "choose.s", "-o", "choose.so")
        lib = c.CDLL(str(self.base / "choose.so"))
        top = (1 << 64) - 1
        assembly = (self.base / "choose.s").read_text()
        for name, mask, shift in (("selectStep", 1, 1), ("fixedStep", 1, 1),
                                  ("otherBit", 2, 1), ("otherShift", 1, 2)):
            fn = getattr(lib, "vx_user." + name)
            fn.argtypes = [c.c_uint64] * 3
            fn.restype = c.c_uint64
            for seed in [0, 1, 2, 3, 5, 1 << 63, top, top - 1]:
                for step in (0, 1, 5, 19, 1 << 63, top):
                    v = seed
                    for n in range(129):
                        self.assertEqual(fn(n, seed, step), v)
                        factor = 5 if name == "fixedStep" else step
                        v = (v * factor + 1) & top if v & mask else v >> shift
            body = assembly.split("vx_user." + name + ":", 1)[1].split(".size", 1)[0]
            self.assertEqual("adcq" in body, mask == shift == 1, body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
