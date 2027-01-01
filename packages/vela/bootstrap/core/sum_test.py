"""Cross-check guarded reductions against the ordinary standalone loop."""
import unittest

import optimize_test
from toolchain import X86


class Sums(optimize_test.Optimizer):
    def test_ranges_views_wrap_and_tails(self):
        if X86:
            # The SIMD prefix must leave less than a block for the scalar tail.
            runtime = self.runtime.read_text()
            for kind, width in (("words", 8), ("bytes", 64)):
                label = f".Ksum_{kind}:\n"
                runtime = runtime.replace(label, label + f"cmp x1, #{width}\nb.hs vc_trap\n")
            self.runtime.write_text(runtime)
        _, asm, output = self.verify("""
fn fold(a: u64[], b: u8[], lo: u64, hi: u64, seed: u64) {
    total = seed
    for i in lo..hi { total = total + a[i] }
    print(total)
    for i in lo..hi { total = b[i] + total }
    print(total)
    for x in a { total = x + total }
    for y in b { total = total + y }
    print(total)
}
fn main() {
    a = array(137)
    b = heap(140)
    for i in 0..a.len {
        a[i] = ~i * 11400714819323198485
        b[i + 1] = (255 - i * 7) & 255
    }
    for n in 0..138 {
        fold(a, view(b, 1, n), 0, n, ~n)
        fold(a, b, 3, n, ~n)
    }
    fold(a, b, ~0, 0, 41)
    total = 17
    for i in 2..b.len { total = total + b[i] }
    print(total)
}
""")
        self.assertEqual(asm.count("bl .Ksum_words"), 2)
        self.assertEqual(asm.count("bl .Ksum_bytes"), 3)
        self.assertEqual(len(output.splitlines()), 277 * 3 + 1)

    def test_dead_cursor_keeps_no_mapping_alive(self):
        # The owner stays valid across a second allocation. Only the
        # temporary end pointer from the helper should be cleared.
        _, asm, output = self.verify("""
fn total(data: u8[]) -> u64 {
    sum = 0
    for b in data { sum = sum + b }
    return sum
}
fn main() {
    a = heap(1048591)
    a[0] = 77
    a[a.len - 1] = 129
    print(total(a))
    b = heap(a.len)
    print(total(b))
    print(total(a))
    v = array(19)
    v[0] = 4
    s = 0
    for n in v { s = s + n }
    print(s)
}
""")
        self.assertEqual(output, "206\n0\n206\n4\n")
        for kind in ("bytes", "words"):
            call = f"bl .Ksum_{kind}\n"
            self.assertIn(call, asm)
            self.assertEqual(asm.count(call), asm.count(call + "mov x2, #0\n"))

    def test_shared_numeric_and_byte_views(self):
        _, asm, output = self.verify("""
fn fold(a: u64[], b: u8[]) {
    total = 31
    for i in 1..a.len { total = a[i] + total }
    print(total)
    for x in a { total = total + x }
    for y in b { total = total + y }
    print(total)
}
fn main() {
    a = array(143)
    b = heap(143)
    for i in 0..a.len {
        a[i] = i * 11400714819323198485
        b[i] = (255 - i * 7) & 255
    }
    for n in 0..138 {
        fold(view(view(a, 1, 142), 4, n), view(b, 3, n))
    }
}
""")
        self.assertEqual(asm.count("bl .Ksum_words"), 2)
        self.assertEqual(asm.count("bl .Ksum_bytes"), 1)
        self.assertEqual(len(output.splitlines()), 276)

    def test_overlapping_views_and_live_locals(self):
        _, asm, output = self.verify("""
fn combine(a: u8[], b: u8[], seed: u64) -> u64 {
    left = seed
    right = ~seed
    for i in 0..a.len { left = left + a[i] }
    for i in 0..b.len { right = right + b[i] }
    return left + right
}
fn main() {
    a = heap(132)
    for i in 0..a.len { a[i] = i }
    print(combine(view(a, 1, 128), view(a, 3, 129), 18446744073709551600))
}
""")
        self.assertEqual(asm.count("bl .Ksum_bytes"), 2)
        self.assertEqual(int(output), sum(range(1, 129)) + sum(range(3, 132)) - 1)

    def test_long_word_sums_across_dispatch_and_tail_boundaries(self):
        _, asm, output = self.verify("""
fn main() {
    a = array(8300)
    for i in 0..a.len { a[i] = ~i * 11400714819323198485 }
    for start in 0..4 {
        for n in 8190..8226 {
            total = ~n
            for i in start..start + n { total = total + a[i] }
            print(total)
        }
    }
}
""")
        self.assertIn("bl .Ksum_words", asm)
        self.assertEqual(len(output.splitlines()), 144)

    def test_checked_fallback(self):
        for kind, setup, arg, stop in (
            ("u64", "array(17)", "a", "~0"),
            ("u64", "array(17)", "view(a, 2, 12)", "13"),
            ("u8", "heap(99)", "view(a, 2, 65)", "66"),
        ):
            with self.subTest(kind=kind):
                _, asm, output = self.verify(f"""
fn fold(a: {kind}[], end: u64) {{
    total = 31
    for i in 1..end {{ total = total + a[i] }}
    print(total)
}}
fn main() {{
    a = {setup}
    print(5)
    fold({arg}, {stop})
}}
""", failure=True)
                self.assertIn("bl .Ksum_", asm)
                self.assertEqual(output, "5\n")

    def test_reject_other_effects_loads_and_updates(self):
        _, asm, output = self.verify("""
fn main() {
    a = array(5)
    total = 0
    other = 3
    for i in 0..5 {
        a[i] = i
        total = total + a[i]
    }
    for i in 0..5 { other = total + a[i] }
    for i in 1..6 { total = total + a[i - 1] }
    for i in 0..5 { total = total - a[i] }
    for i in 0..5 {
        if i == 2 { break }
        total = total + a[i]
    }
    print(total)
    print(other)
}
""")
        self.assertNotIn("bl .Ksum_", asm)
        self.assertEqual(output, "11\n14\n")


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(Sums(name) for name in vars(Sums) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
