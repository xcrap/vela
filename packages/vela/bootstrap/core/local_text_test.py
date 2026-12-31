"""Checked decimal text in scalar and optimized standalone programs."""
import unittest

import optimize_test
from toolchain import X86


class LocalText(optimize_test.Optimizer):
    def test_scoped_digits_and_exits(self):
        _, asm, output = self.verify("""
fn parse(bad: bool) -> Result<u64> {
    if bad { return failure("bad") }
    return success(3)
}
fn run(bad: bool) -> Result<u64> {
    outer = text(~0)
    sum = 0
    for i in 0..10 {
        inner = text(i + 100)
        if i == 2 { continue }
        if i == 5 { break }
        sum = sum + inner[2] - '0'
    }
    return success(sum + outer.len + parse(bad)?)
}
fn main() {
    a = run(false)
    print(a.value)
    b = run(true)
    print(b.error)
}
""")
        self.assertEqual(asm.count("bl vc_local_number\n"), 2)
        self.assertEqual(output, "31\nbad\n")

    def test_escape_reassignment_and_composite_values(self):
        _, asm, output = self.verify("""
fn stringify(x: u64) -> string {
    value = text(x)
    return value
}
fn main() {
    values = stringVector()
    for i in 0..3 {
        stored = text(i)
        push(mut values, stored)
    }
    a = text(9)
    a = stringify(10)
    b = text(123) + "!"
    print(values[1])
    print(a.len)
    print(b[3])
}
""")
        self.assertNotIn("bl vc_local_number\n", asm)
        self.assertEqual(output, "1\n2\n33\n")

    def test_packed_decimal_suffixes(self):
        # Exercise 0000 through 9999 in each of the four packed groups.
        # The 13-digit boundary leaves seven leading bytes in the header.
        _, asm, output = self.verify("""
fn main() {
    acc = 0
    for i in 0..10000 {
        suffix = i * 1000000000000 + ((i + 2) % 10000) * 100000000
        suffix = suffix + ((i + 3) % 10000) * 10000 + ((i + 4) % 10000)
        n = (i / 2 % 1844) * 10000000000000000 + suffix
        s = text(n)
        acc = acc * 257 + s.len
        for j in 0..s.len { acc = acc * 257 + s[j] }
    }
    print(acc)
}
""")
        self.assertIn("bl vc_local_number", asm)
        acc = 0
        for i in range(10000):
            suffix = "".join(f"{(i + d) % 10000:04d}" for d in (0, 2, 3, 4))
            digits = (str(i // 2 % 1844) + suffix).lstrip("0")
            for value in (len(digits), *digits.encode()):
                acc = (acc * 257 + value) % (1 << 64)
        self.assertEqual(output, f"{acc}\n")
        if X86:
            code = next(self.work.glob("*/final")).read_bytes()
            # Packed divide by 100 and unpack, then write the 16-digit suffix.
            self.assertTrue(bytes.fromhex("66 0f 71 d1 03 66 0f 61 c8") in code)
            self.assertTrue(bytes.fromhex("f3 0f 7f 47 f0") in code)

    def test_bounds(self):
        for index in ("s.len", "~0"):
            _, asm, _ = self.verify("""
fn main() {
    s = text(0)
    print(s[INDEX])
}
""".replace("INDEX", index), failure=True)
            self.assertIn("bl vc_local_number\n", asm)
            self.assertIn("b.hs .Lbounds", asm)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(LocalText(name) for name in vars(LocalText) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
