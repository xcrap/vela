"""Check register-only arithmetic against the unoptimized core emitter."""
import unittest

import optimize_test


class RegisterLoops(optimize_test.Optimizer):
    def test_byte_update_keeps_one_bounds_check_and_wraps(self):
        for op, expected in (("+", "3"), ("-", "253")):
            with self.subTest(op=op):
                _, asm, output = self.verify("""
fn run(n: u64, size: u64) {
    buf = heap(size)
    for i in 0..n {
        at = i & (size - 1)
        buf[at] = (buf[at] """ + op + """ 3) & 255
    }
    for value in buf { print(value) }
}
fn main() {
    run(0, 0)
    run(513, 2)
}
""")
                self.assertEqual(output.splitlines(), [expected, "0"])
                self.assertEqual(asm.count("b.hs .Lbounds"), 1)
                self.assertNotIn("bl vc_check_byte", asm)
                self.assertRegex(asm, r"sub x1, x\d+, #1\nand x0, x0, x1")

    def test_byte_update_requires_same_index_owner_and_mask(self):
        for expr in ("(a[j] + 1) & 255", "(b[i] + 1) & 255", "a[i] + 256", "(a[i] - 1) & 511"):
            with self.subTest(expr=expr):
                _, asm, _ = self.verify("""
fn main() {
    a = heap(1)
    b = heap(0)
    i = 0
    j = 1
    a[i] = """ + expr + """
    print(a[i])
}
""", failure=True)
                self.assertIn("bl vc_check_byte", asm)
        self.verify("""
fn main() {
    a = heap(3)
    for i in 0..4 {
        a[i] = (a[i] + 17) & 255
        print(a[i])
    }
}
""", failure=True)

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

    def test_converted_literals_and_signed_addends(self):
        _, asm, output = self.verify("""
fn run(x: i64, seed: i64) -> i64 {
    v = seed
    z = (x - i64(16384)) / i64(32)
    if z < i64(0) { v = v + -z }
    else { v = v + z }
    return v
}
fn main() {
    print(u64(run(i64(16383), i64(1))))
    print(u64(run(i64(16351), i64(1))))
    print(u64(run(i64(16449), i64(1))))
    print(u64(run(i64(9223372036854775808), i64(9))))
}
""")
        self.assertIn("sub x0, x0, #4, lsl #12", asm)
        self.assertIn("asr x0, x2, #5", asm)
        self.assertIn("neg x1, x1\nadd x0, x", asm)
        self.assertNotIn("mov x12, x0", asm.partition("vc_main:")[0])
        self.assertEqual(output.splitlines()[:3], ["1", "2", "3"])

    def test_loop_multiplier_and_stack_forwarding(self):
        for expr, hoist in (("x = x ^ (x >> 9)", False), ("x = x ^ i", True)):
            with self.subTest(expr=expr):
                _, asm, _ = self.verify("""
fn run(n: u64, seed: u64) -> u64 {
    x = seed
    for i in 0..n {
        x = x * 65539 + 5
        """ + expr + """
    }
    return x
}
fn main() {
    print(run(0, ~0))
    print(run(1, ~0))
    print(run(181, ~7))
}
""")
                self.assertEqual("mul x0, x0, x12" in asm, hoist)
                if hoist:
                    self.assertRegex(asm, r"movz x12, #3\nmovk x12, #1, lsl #16\n.Lrepeat")

    def test_promoted_variable_is_never_an_immediate(self):
        _, asm, output = self.verify("""
fn run(x: u64, y: u64, z: u64) {
    print(x + y * z)
    a = y
    for i in 0..5 { a = a * z + i }
    print(a)
}
fn main() {
    run(7, 19, 3)
    run(9, 23, 8)
}
""")
        self.assertNotIn("mul x0, x0, x12", asm)
        self.assertEqual(output.splitlines()[::2], ["64", "193"])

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
