"""Checked decimal text in scalar and optimized standalone programs."""
import unittest

import optimize_test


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
