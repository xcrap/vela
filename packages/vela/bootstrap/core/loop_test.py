"""Compare guarded buffer loops against the standalone scalar emitter."""
import unittest

import optimize_test


class BufferLoops(optimize_test.Optimizer):
    def test_completed_row_releases_array(self):
        # There is room for one array at a time. Even a cursor one word
        # past the last element points into the block's aligned padding.
        self.runtime.write_text(self.runtime.read_text().replace(".skip 234881024", ".skip 70000"))
        _, asm, output = self.verify("""
fn fill(n: u64) -> u64 {
    values = array(n * 2)
    count = 0
    for i in 0..n {
        at = i * 2
        values[at] = count
        count = count + 1
        values[at + 1] = count
    }
    sum = 0
    for x in values { sum = sum ^ x }
    return sum
}
fn main() {
    a = fill(4096)
    b = array(8192)
    print(a + b[1])
}
""")
        self.assertIn("cbnz x3, .Lrow", asm)
        self.assertEqual(output, "4096\n")

    def test_move_after_row_break_keeps_array_live(self):
        # A matching request triggers a collection. Only the returned
        # owner is needed to keep the partly filled array reachable.
        _, asm, output = self.verify("""
fn make(n: u64) -> u64[] {
    values = array(n * 2)
    count = 0
    for i in 0..n {
        at = i * 2
        count = count + 1
        values[at] = count
        if count == 5 { break }
        values[at + 1] = count
    }
    return move values
}
fn main() {
    a = make(32768)
    b = array(65536)
    b[8] = 17
    print(a[7])
    print(a[8])
    print(a[9])
    print(b[8])
}
""")
        self.assertIn("b .Lend_rows", asm)
        self.assertEqual(output, "4\n5\n0\n17\n")

    def test_swap_checked_row(self):
        base, _, output = self.verify("""
fn choose(mut row: vector) -> u64 {
    push(mut row, 17)
    return row.len - 1
}
fn main() {
    a = vectors(2)
    row = vector(1)
    push(mut row, 3)
    swapRow(mut a[choose(mut row)], mut row)
    print(row.len)
    swapRow(mut a[1], mut row)
    print(pop(mut row))
    print(pop(mut row))
    b = byteVectors(1)
    bytesRow = byteVector(1)
    push(mut bytesRow, 255)
    swapRow(mut b[0], mut bytesRow)
    print(bytesRow.len)
    c = stringVectors(1)
    names = stringVector()
    push(mut names, "first")
    swapRow(mut c[0], mut names)
    swapRow(mut c[0], mut names)
    print(pop(mut names))
}
""")
        self.assertEqual(output, "0\n17\n3\n0\nfirst\n")
        self.assertEqual(base.count("bl vc_vector_slot\nldr x1, [sp], #16\nldr x0, [x0]\nmov x1, x0"), 5)
        for size, index in ((0, "0"), (1, "1"), (1, "~0")):
            self.verify(f"""
fn main() {{
    a = vectors({size})
    row = vector()
    swapRow(mut a[{index}], mut row)
}}
""", failure=True)

    def test_string_iteration_and_byte_views(self):
        base, asm, output = self.verify("""
fn textBytes(s: string) {
    for c in s {
        if c == 32 { continue }
        print(c)
    }
    total = 5
    for c in s { total = total + c }
    print(total)
}
fn subspan(b: u8[]) {
    for c in b { print(c) }
}
fn main() {
    textBytes("")
    textBytes("A é")
    b = [9, 0, 255, 7]
    subspan(view(b, 1, 2))
}
""")
        self.assertEqual(base.count("bl vc_byte_at"), 1)
        self.assertEqual(base.count("add x0, x0, x1\nldrb w0, [x0]"), 2)
        self.assertIn("bl .Ksum_bytes", asm)
        self.assertEqual(output, "5\n65\n195\n169\n466\n0\n255\n")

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

    def test_keep_record_fields_across_iterations(self):
        _, asm, output = self.verify("""
struct State { a: u64, b: u64, c: u64 }
fn run(lo: u64, hi: u64, seed: u64) {
    state = State(seed, 2, 9)
    for i in lo..hi {
        state.b = state.b + (state.a >> 2)
        state.a = state.a ^ state.b
        state.c = state.a + state.c
    }
    print(state.a)
    print(state.b)
    print(state.c)
}
fn main() {
    run(9, 8, 7)
    run(4, 4, 9)
    run(~1, ~0, 7)
    run(0, 257, ~0)
}
""")
        self.assertIn("cbnz x5, .Lfields", asm)
        self.assertEqual(output.splitlines()[:9], ["7", "2", "9", "9", "2", "9", "4", "3", "13"])

    def test_record_loop_with_observable_writes_stays_scalar(self):
        for statement in ("if i == 2 { break }", "print(a.n)", "a.n = b.n", "a.n = i",
                          "a.n = a.n / (4 - i)", "a = Cell(99)"):
            with self.subTest(statement=statement):
                _, asm, _ = self.verify("""
struct Cell { n: u64 }
fn main() {
    a = Cell(1)
    b = Cell(2)
    for i in 0..4 {
        a.n = a.n + 1
        """ + statement + """
        a.n = a.n + 2
    }
    print(a.n)
}
""")
                self.assertNotIn(".Lfields", asm)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(BufferLoops(name) for name in vars(BufferLoops) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
