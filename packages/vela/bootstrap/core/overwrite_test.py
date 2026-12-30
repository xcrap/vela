"""Only eliminate stores proven to be overwritten before any observation."""
import unittest

import optimize_test


class Overwrite(unittest.TestCase):
    setUp = optimize_test.Optimizer.setUp
    tool = optimize_test.Optimizer.tool
    verify = optimize_test.Optimizer.verify

    def test_all_slots_and_partial_cycles(self):
        for mask, multiplier in ((0, 3), (3, 5), (11, 6), (31, 2), (63, 23), (4095, 7)):
            size = mask + 1
            period = 1 << mask.bit_length()
            spans = [(4, 1), (0, 0), (1, period), (0, period), (3, 4 + period),
                     (11, 3 * period + 17), (2**64 - 2*period - 5, 2**64 - 1)]
            calls = "".join(f"    fill({a}, {b}, {multiplier})\n" for a, b in spans)
            _, asm, output = self.verify(f"""
fn fill(lo: u64, hi: u64, stride: u64) {{
    v = array({size})
    for i in lo..hi {{ v[(i * stride) & {mask}] = i ^ 123 }}
    for item in v {{ print(item) }}
}}
fn main() {{
{calls}}}
""")
            self.assertIn("sub x0, x1, x3", asm)
            expected = []
            for lo, hi in spans:
                words = [0] * size
                for i in range(lo, hi):
                    words[(i * multiplier) & mask] = i ^ 123
                expected.extend(words)
            self.assertEqual(list(map(int, output.split())), expected)

    def test_reject_effects_and_high_bits(self):
        for body in ("v[(i >> 2) & 7] = i", "v[i & 7] = v[i & 7] + 1",
                     "v[i & 7] = i / 2", "v[i & 7] = i\nprint(i)",
                     "v[i & 7] = i\nv[0] = 77"):
            _, asm, _ = self.verify(f"""
fn main() {{
    v = array(8)
    for i in 0..43 {{ {body} }}
    for item in v {{ print(item) }}
}}
""")
            self.assertNotIn("sub x0, x1, x3", asm)

    def test_only_a_proven_pure_call_allows_skipping_stores(self):
        for effect in ("", "print(x)"):
            with self.subTest(effect=effect):
                before, asm, output = self.verify(f"""
fn call(x: u64) -> u64 {{
    {effect}
    return x
}}
fn main() {{
    v = array(8)
    for i in 0..43 {{ v[i & 7] = call(i) }}
    for item in v {{ print(item) }}
}}
""")
                self.assertIn("bl user_9600_call", before)
                self.assertEqual("bl user_9600_call" in asm, bool(effect))
                self.assertEqual("sub x0, x1, x3" in asm, not effect)
                expected = list(range(43)) if effect else []
                self.assertEqual(list(map(int, output.split())), expected + [40, 41, 42, 35, 36, 37, 38, 39])

    def test_first_fault_and_empty_range(self):
        _, asm, out = self.verify("""
fn main() {
    a = array(3)
    for i in 20..0 { a[i & 15] = i }
    print(51)
    for i in 0..100 { a[(i + 1) & 15] = i }
}
""", failure=True)
        self.assertEqual(asm.count("sub x0, x1, x3"), 2)
        self.assertEqual(out, "51\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
