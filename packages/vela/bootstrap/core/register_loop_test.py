"""Check register-only arithmetic against the unoptimized core emitter."""
import unittest

import optimize_test


class RegisterLoops(optimize_test.Optimizer):
    def test_field_expressions_with_wrapping_and_empty_ranges(self):
        _, asm, output = self.verify("""
struct State { a: u64, b: u64, c: u64 }
fn run(lo: u64, hi: u64, seed: u64) {
    p = State(seed, 3, 5)
    for i in lo..hi {
        p.a = (p.a - 2 + (p.b >> 3)) & 255
        p.b = p.b ^ p.a
        p.c = p.c - (p.a << 1)
        p.a = p.c
    }
    print(p.a)
    print(p.b)
    print(p.c)
}
fn main() {
    run(0, 0, 7)
    run(~0, 1, 13)
    run(~1, ~0, 0)
    run(13, 409, ~0)
}
""")
        self.assertIn("add x0, x0, x3, lsr #3\nand x2, x0, #255", asm)
        self.assertIn("eor x3, x3, x2\nsub x4, x4, x2, lsl #1\nmov x2, x4", asm)
        self.assertEqual(output.splitlines()[:6], ["7", "3", "5", "13", "3", "5"])

    def test_overlapping_sources_and_destinations(self):
        for op in ("+", "-", "*", "&", "|", "^", ">>", "<<"):
            with self.subTest(op=op):
                _, asm, _ = self.verify("""
struct Pair { x: u64, y: u64 }
fn main() {
    p = Pair(~0, 65)
    for i in 0..27 {
        p.y = p.x """ + op + """ p.y
        p.x = p.y + p.x + 3
    }
    print(p.x)
    print(p.y)
}
""")
                self.assertIn("add x0, x3, x2\nadd x2, x0, #3", asm)

    def test_nested_expressions_keep_complete_fallback(self):
        _, asm, _ = self.verify("""
struct Pair { a: u64, b: u64 }
fn main() {
    p = Pair(~0, 7)
    for i in 0..119 {
        p.a = p.a + p.b
        p.b = p.b - (p.a * (p.b + 13))
    }
    print(p.a)
    print(p.b)
}
""")
        self.assertIn("cbnz x5, .Lfields", asm)
        self.assertNotIn("add x2, x2, x3", asm)

    def test_leaf_registers_and_scaled_add(self):
        _, asm, output = self.verify("""
fn run(lo: u64, hi: u64, seed: u64) -> u64 {
    total = 0
    for i in lo..hi {
        v = (seed + i * 4294967327) & 255
        total = total ^ v
    }
    return total
}
fn main() {
    print(run(1, 0, 0))
    print(run(1, 1, 99))
    print(run(~9, ~0, ~0))
    print(run(0, 723, 44))
}
""")
        self.assertRegex(asm, r"madd x0, x(?:19|20|21), x0, x\d+")
        self.assertRegex(asm, r"add (x(?:19|20|21)), \1, #1\nmov x1, x\d+\ncmp \1, x1\nb.lo .Lrepeat")
        self.assertEqual(output.splitlines()[:2], ["0", "0"])

    def test_subtraction_and_nested_scaling(self):
        _, asm, _ = self.verify("""
fn run(a: u64, b: u64) -> u64 {
    return a - b * 119 + (b + (a ^ b) * 23)
}
fn main() {
    print(run(42, 87))
    print(run(~1, ~2))
}
""")
        self.assertNotIn("madd x0,", asm)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(RegisterLoops(name) for name in vars(RegisterLoops) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
