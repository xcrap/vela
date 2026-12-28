"""Compare emitted machine code against simple Python reference operations."""
import ctypes as c
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
MASK = (1 << 64) - 1
LIMITS = [0, 1, 2, 3, 5, 15, 16, 63, 64, 65, 127, 128, 129,
          255, 256, 257, 2**31 - 1, 2**32, 2**63 - 1, 2**63, MASK - 1, MASK]
PROGRAM = """
fn remTest(a: u64, b: u64) -> u64 { return a % b }
fn divTest(a: u64, b: u64) -> u64 { return a / b }
fn mix(a: u64, b: u64) -> u64 { return (a * 13 + b) ^ (a >> b) }
fn conditional(a: u64, b: u64) -> u64 {
    n = a
    if b < n { n = n + 1 }
    if i64(b) < 0 { n = n + 1 }
    if b == n { n = n + 1 }
    return n
}
fn selectTest(a: u64, b: u64) -> u64 {
    y = a
    if a & 4 == 0 { y = b + 1 } else { y = a * 5 + 1 }
    return y
}
fn twoUpdates(n: u64, a: u64, b: u64) -> u64 {
    x = a
    y = b
    for j in 2..n {
        if x < y {
            x = x + y
            y = x + 1
        } else {
            y = y - 3
            x = y + x
        }
    }
    return x ^ y
}
fn nested(n: u64, m: u64, a: u64) -> u64 {
    x = a
    for i in 0..n {
        for j in 0..m {
            x = x * 17 - i
        }
    }
    return x
}
fn matrix(n: u64, a: u64, b: u64, c: u64) -> u64 {
    x = a
    y = b
    z = c
    for i in 4..n {
        next = 29 * x + 7 * y + z
        y = x - y + 9
        x = z - 11 * x + 3
        z = next
    }
    return x ^ (y * 17) ^ z
}
fn scalar(n: u64, a: u64) -> u64 {
    x = a
    for i in 0..n { x = x * 11 + 42 }
    return x
}
fn nonLinear(n: u64, a: u64) -> u64 {
    x = a
    for i in 0..n { x = x * x + 19 }
    return x
}
"""


class MachineCode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        base = Path(temp.name)
        (base / "math.vel").write_text(PROGRAM)
        subprocess.run([ROOT / "vela", "asm", "math.vel", "-o", "math.s"],
                       cwd=base, check=True)
        subprocess.run(["/usr/bin/clang", "-dynamiclib", "math.s", "-o", "math.dylib"],
                       cwd=base, check=True)
        cls.asm = (base / "math.s").read_text()
        cls.lib = c.CDLL(str(base / "math.dylib"))
        for name, arity in [("remTest", 2), ("divTest", 2), ("mix", 2), ("selectTest", 2),
                            ("twoUpdates", 3), ("nested", 3), ("matrix", 4),
                            ("scalar", 2), ("nonLinear", 2), ("conditional", 2)]:
            fn = getattr(cls.lib, name)
            fn.argtypes = [c.c_uint64] * arity
            fn.restype = c.c_uint64

    def test_conditional_increment(self):
        body = self.asm.split("_conditional:\n", 1)[1].split(".globl", 1)[0]
        self.assertIn("csinc ", body)
        for a in LIMITS:
            for b in LIMITS:
                n = (a + (b < a)) & MASK
                n = (n + (b >= 2**63)) & MASK
                n = (n + (b == n)) & MASK
                self.assertEqual(self.lib.conditional(a, b), n, (a, b))

    def test_integer_instructions(self):
        def check(a, b):
            if b:
                self.assertEqual(self.lib.remTest(a, b), a % b, (a, b))
                self.assertEqual(self.lib.divTest(a, b), a // b, (a, b))
            self.assertEqual(self.lib.mix(a, b), ((a * 13 + b) ^ (a >> (b & 63))) & MASK)
            self.assertEqual(self.lib.selectTest(a, b), (a * 5 + 1 if a & 4 else b + 1) & MASK)
        for a in LIMITS:
            for b in LIMITS:
                check(a, b)
        rng = random.Random(2764)
        for i in range(12000):
            check(rng.getrandbits(64), rng.getrandbits(1 + i % 64))

    def test_loop_optimizations(self):
        rng = random.Random(505)
        for n in [0, 1, 2, 3, 4, 5, *range(60, 72), *range(124, 134), 191, 192, 257, 1024]:
            for _ in range(10):
                a, b, d = [rng.getrandbits(64) for _ in range(3)]
                x, y, z = a, b, d
                for _ in range(4, n):
                    x, y, z = ((z - 11*x + 3) & MASK, (x - y + 9) & MASK,
                               (29*x + 7*y + z) & MASK)
                self.assertEqual(self.lib.matrix(n, a, b, d), (x ^ (y*17) ^ z) & MASK)
                x, y = a, b
                for _ in range(2, n):
                    if x < y:
                        x = (x+y) & MASK
                        y = (x+1) & MASK
                    else:
                        y = (y-3) & MASK
                        x = (x+y) & MASK
                self.assertEqual(self.lib.twoUpdates(n, a, b), x ^ y)
                x = y = a
                for _ in range(n):
                    x = (x*11 + 42) & MASK
                    y = (y*y + 19) & MASK
                self.assertEqual(self.lib.scalar(n, a), x)
                self.assertEqual(self.lib.nonLinear(n, a), y)

    def test_nested_affine(self):
        for n in (0, 1, 7, 64):
            for m in (0, 1, 4, 63, 64, 65, 129, 256):
                x = MASK
                for i in range(n):
                    for _ in range(m):
                        x = (x*17 - i) & MASK
                self.assertEqual(self.lib.nested(n, m, MASK), x)

    def test_examples(self):
        for name, result in {"hello": "Hello, Vela!", "ownership": "10", "pixels": "255\n191\n127\n0",
                             "fibonacci": "2880067194370816120",
                             "sieve": "Primes below 10,000\n1229"}.items():
            text = subprocess.check_output([ROOT / "vela", "run", ROOT / "examples" / (name+".vel")],
                                           text=True, timeout=15)
            self.assertEqual(text, result + "\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
