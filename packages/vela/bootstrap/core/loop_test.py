"""Compare guarded buffer loops against the standalone scalar emitter."""
import unittest

import optimize_test


class BufferLoops(optimize_test.Optimizer):
    def test_pointer_step_through_continue_and_break(self):
        _, asm, output = self.verify("""
fn change(mut a: u64[], start: u64, stop: u64) {
    for i in start..stop {
        j = i * 3
        v = a[j]
        if v == 0 { continue }
        if i64(v) < 0 { break }
        a[j + 2] = v
    }
}
fn main() {
    a = array(18)
    a[0] = 2
    a[3] = 9
    a[9] = 23
    a[12] = ~0
    a[15] = 41
    change(mut a, 1, 6)
    change(mut a, ~0, 0)
    for i in 0..6 { print(a[i * 3 + 2]) }
}
""")
        self.assertIn("add x2, x2, #24\nsub x3, x3, #1\ncbnz x3, .Lrow", asm)
        self.assertEqual(output, "0\n9\n0\n23\n0\n0\n")

    def test_direct_store_of_index_still_needs_the_counter(self):
        _, asm, output = self.verify("""
fn main() {
    a = array(6)
    for i in 0..3 {
        j = i * 2
        a[j] = i
        a[j + 1] = j
    }
    for v in a { print(v) }
}
""")
        self.assertIn("b.lo .Lchecked", asm)
        self.assertNotIn("cbnz x3, .Lrow", asm)
        self.assertEqual(output, "0\n0\n1\n2\n2\n4\n")

    def test_strided_updates_and_nonzero_start(self):
        _, asm, output = self.verify("""
fn update(mut a: u64[], start: u64, stop: u64) {
    for i in start..stop {
        j = i * 3
        v = a[j + 2] + i
        if i == 2 { continue }
        if i == 3 { v = ~v }
        a[j] = v
        a[j + 1] = a[j] + 1
        a[j + 2] = v
    }
}
fn main() {
    a = array(15)
    update(mut a, 1, 5)
    update(mut a, 1, 5)
    update(mut a, ~0, ~0)
    for x in a { print(x) }
}
""")
        self.assertIn("b.lo .Lchecked", asm)
        self.assertIn("ldr x0, [x2, #16]", asm)
        self.assertIn("str x0, [x2, #16]", asm)
        self.assertEqual(len(output.splitlines()), 15)

    def test_float_updates_and_partial_last_row(self):
        _, asm, output = self.verify("""
fn run(mut a: f64[], n: u64) {
    for i in 0..n {
        a[i] = a[i] + 1.25
    }
}
fn main() {
    a = floats(3)
    run(mut a, 3)
    run(mut a, 0)
    print(floatBits(a[2]) == floatBits(1.25))
    b = array(4)
    for i in 0..2 {
        j = i * 3
        b[j] = b[j] + 1
    }
    print(b[3])
}
""")
        self.assertEqual(asm.count("b.lo .Lchecked"), 2)
        self.assertIn("add x2, x2, #8\nsub x3, x3, #1", asm)
        self.assertEqual(output, "true\n1\n")

    def test_wrapped_indices_and_early_break(self):
        _, asm, output = self.verify("""
fn run(mut a: u64[], start: u64, stop: u64) {
    j = 17
    for i in start..stop {
        j = i * 2
        if a[j] != 0 { break }
        a[j + 1] = a[j + 1] + 1
        a[j] = 1
    }
    print(j)
}
fn main() {
    a = array(4)
    run(mut a, 9223372036854775808, 9223372036854775809)
    run(mut a, 0, 2)
    run(mut a, 2, 1)
    print(a[1])
}
""")
        self.assertIn("b.lo .Lchecked", asm)
        self.assertNotIn("cbnz x3, .Lrow", asm)
        self.assertEqual(output, "0\n0\n17\n1\n")

    def test_short_buffer_and_wrapping_limit(self):
        for stop in ("3", "9223372036854775808"):
            with self.subTest(stop=stop):
                _, asm, _ = self.verify("""
fn main() {
    a = array(3)
    for i in 0..""" + stop + """ {
        j = i * 2
        a[j] = a[j + 1]
    }
}
""", failure=True)
                self.assertIn("b.lo .Lchecked", asm)

    def test_mutated_base_and_out_of_stride_offsets_stay_checked(self):
        for body in ("j = j + 1", "x = a[j + 2]"):
            with self.subTest(body=body):
                _, asm, _ = self.verify("""
fn main() {
    a = array(4)
    for i in 0..2 {
        j = i * 2
        """ + body + """
        a[j] = a[j + 1]
    }
}
""", failure=True)
                self.assertNotIn(".Lchecked", asm)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(BufferLoops(name) for name in vars(BufferLoops) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
