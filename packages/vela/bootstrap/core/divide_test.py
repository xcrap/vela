"""Cross-check literal divisors against the ordinary standalone divide."""
import random
import unittest

import optimize_test


class LiteralDivision(unittest.TestCase):
    setUp = optimize_test.Optimizer.setUp
    verify = optimize_test.Optimizer.verify
    tool = optimize_test.Optimizer.tool

    def test_unsigned(self):
        randoms = random.Random(901)
        divisors = sorted({1, 3, 5, 7, 9, 10, 11, 13, 19, 37, 100, 1000, 65535,
                           *(1 << i for i in range(16)),
                           *(randoms.randrange(1, 65536) for _ in range(48))})
        top = (1 << 64) - 1
        values = [0, 1, 7, (1 << 63) - 1, 1 << 63, top - 1, top]
        values.extend(randoms.getrandbits(64) for _ in range(24))
        calls = "".join(f"    check({n})\n" for n in values)
        # Keep each program below the compiler's input and branch limits.
        for start in range(0, len(divisors), 24):
            group = divisors[start:start+24]
            body = "".join(f"    print(x / {d})\n    print(x % {d})\n" for d in group)
            _, asm, output = self.verify(f"fn check(x: u64) {{\n{body}}}\nfn main() {{\n{calls}}}\n")
            self.assertNotIn("bl vc_nonzero1", asm)
            self.assertNotIn("udiv x2", asm)
            self.assertIn("umulh x2", asm)
            expected = [v for n in values for d in group for v in divmod(n, d)]
            self.assertEqual(list(map(int, output.split())), expected)

    def test_signed(self):
        divisors = [1 << i for i in range(16)]
        vals = [0, 1, 7, 8, 9, 1234567, 2**63 - 1, 2**63, 2**63 + 1,
                2**64 - 9, 2**64 - 8, 2**64 - 7, 2**64 - 1]
        body = "".join(f"    print(u64(x / i64({d})))\n    print(u64(x % i64({d})))\n" for d in divisors)
        calls = "".join(f"    check(i64({n}))\n" for n in vals)
        _, asm, output = self.verify(f"fn check(x: i64) {{\n{body}}}\nfn main() {{\n{calls}}}\n")
        self.assertIn("asr x2, x0, #63", asm)
        self.assertNotIn("sdiv x2", asm)
        expected = []
        for n in vals:
            x = n if n < 2**63 else n - 2**64
            for d in divisors:
                q = abs(x) // d * (-1 if x < 0 else 1)
                expected.extend([q % 2**64, (x - d * q) % 2**64])
        self.assertEqual(list(map(int, output.split())), expected)

    def test_guard_and_fallback(self):
        _, asm, output = self.verify("""
fn run(x: u64, d: u64) {
    print(x / d)
    print(x / 65536)
    print(x / 65537)
    print(u64(i64(x) / i64(3)))
}
fn main() { run(~0, 2) }
""")
        self.assertEqual(asm.count("bl vc_nonzero1"), 4)
        self.assertEqual(list(map(int, output.split())), [(2**64-1)//d for d in (2, 65536, 65537)] + [0])
        for expr in ("7 / 0", "7 % 0", "u64(i64(7) / i64(0))"):
            _, asm, _ = self.verify(f"fn main() {{ print({expr}) }}\n", failure=True)
            self.assertIn("bl vc_nonzero1", asm)


if __name__ == "__main__":
    unittest.main(verbosity=2)
