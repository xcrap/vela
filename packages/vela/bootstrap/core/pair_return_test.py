"""Two-word Vela returns with scalar and optimized standalone code."""
import unittest

import optimize_test
from toolchain import BIN, ROOT


PAIR = "struct Pair { x: u64, y: u64 }\n"


class PairReturn(optimize_test.Optimizer):
    def test_result_pair_uses_local_storage(self):
        base, asm, output = self.verify(PAIR + """
fn get(n: u64) -> Result<Pair> {
    if n == 0 { return failure("zero") }
    return success(Pair(n + 1, n + 2))
}
fn main() {
    sum = 0
    for i in 0..50000 {
        r = get(i)
        if r.ok {
            p = r.value
            if i == 1 { continue }
            sum = sum + p.x + p.y
        }
    }
    print(sum)
}
""")
        self.assertEqual(output, "2500099992\n")
        for code in (base, asm):
            self.assertNotIn("bl vc_array\n", code)
            self.assertNotIn("bl vc_success\n", code)
            self.assertNotIn("bl vc_box_pair_result\n", code)
            self.assertIn("bl vc_pair_failure\n", code)

    def test_result_pair_defaults_escapes_and_propagation(self):
        _, _, output = self.verify(PAIR + """
struct Container { pair: Pair, n: u64 }
fn get(n: u64) -> Result<Pair> {
    if n == 0 { return failure("") }
    return success(Pair(n, n + 1))
}
fn forward(n: u64) -> Result<Pair> { return get(n) }
fn call(f: fn(u64) -> Result<Pair>, n: u64) -> Result<Pair> { return f(n) }
fn retry(n: u64) -> Result<Pair> {
    p = get(n)?
    return success(p)
}
fn leak(n: u64) -> Container {
    result = get(n)
    return Container(result.value, 3)
}
fn main() {
    bad = retry(0)
    print(bad.ok)
    print(bad.error)
    print(bad.value.x)
    a = get(8)
    b = a
    a = failure("changed")
    print(b.value.y)
    print(a.value.y)
    c = call(forward, 10)
    print(c.value.y)
    copy = c.value
    copy.y = 90
    print(c.value.y)
    print(copy.y)
    box = leak(12)
    d = retry(20)
    print(d.value.x)
    print(box.pair.x)
}
""")
        self.assertEqual(output, "false\noperation failed\n0\n9\n0\n11\n11\n90\n20\n12\n")

    def test_recursive_and_early_returns(self):
        base, asm, output = self.verify(PAIR + """
fn descend(n: u64, x: u64) -> Pair {
    if n == 0 { return Pair(x + 1, x + 2) }
    inner = descend(n - 1, x)
    if inner.x > 9 { return inner }
    return Pair(inner.x + 1, inner.y + n)
}
fn main() {
    a = descend(14, 3)
    print(a.x)
    print(a.y)
    b = descend(0, ~0)
    print(b.x)
    print(b.y)
}
""")
        for code in (base, asm):
            self.assertNotIn("bl vc_array\n", code)
            self.assertIn("bl user_9600_descend\nstp x0, x1,", code)
        self.assertEqual(output, "10\n26\n0\n1\n")

    def test_callbacks_and_wide_arguments(self):
        _, asm, output = self.verify(PAIR + """
fn make(x: u64) -> Pair { return Pair(x, x * 2) }
fn call(f: fn(u64) -> Pair) -> Pair { return f(7) }
fn scopedCall(f: scoped fn(u64) -> Pair) -> Pair { return f(8) }
fn wide(a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64,
        h: u64, i: u64, j: u64, k: u64, l: u64, m: u64) -> Pair {
    return Pair(a, m)
}
fn main() {
    a = call(make)
    print(a.x)
    print(a.y)
    bias = 12
    b = scopedCall(fn[bias](x) { return Pair(bias + x, bias - x) })
    print(b.x)
    print(b.y)
    c = wide(1,2,3,4,5,6,7,8,9,10,11,12,13)
    print(c.x)
    print(c.y)
}
""")
        self.assertNotIn("bl vc_array\n", asm)
        self.assertEqual(output, "7\n14\n20\n4\n1\n13\n")

    def test_copy_and_escape(self):
        _, asm, output = self.verify(PAIR + """
struct Box { child: Pair, n: u64 }
struct Name { label: string, n: u64 }
fn make(x: u64) -> Pair { return Pair(x, x + 1) }
fn identity(p: Pair) -> Pair { return p }
fn wrap(x: u64) -> Result<Pair> { return success(make(x)) }
fn nested(x: u64) -> Box { return Box(make(x), x) }
fn name() -> Name { return Name("label", 5) }
fn main() {
    p = make(10)
    q = p
    p.x = 11
    print(q.x)
    print(p.x)
    p = identity(make(12))
    print(p.y)
    r = wrap(20)
    s = r.value
    s.x = 21
    print(r.value.x)
    b = nested(30)
    print(b.child.y)
    n = name()
    print(n.label)
    parenthesized = (make(40))
    print(parenthesized.x)
}
""")
        self.assertIn("bl vc_array\n", asm)
        self.assertEqual(output, "10\n11\n13\n20\n31\nlabel\n40\n")

    def test_loop_cleanup_and_propagation(self):
        _, asm, output = self.verify(PAIR + """
fn make(x: u64) -> Pair { return Pair(x, x + 1) }
fn check(bad: bool) -> Result<u64> {
    if bad { return failure("bad") }
    return success(1)
}
fn run(bad: bool) -> Result<u64> {
    total = 0
    for i in 0..50 {
        p = make(i)
        digits = text(i)
        if i == 0 { continue }
        if i == 4 { break }
        p.y = p.y + check(bad)?
        total = total + p.y + digits.len
    }
    return success(total)
}
fn main() {
    a = run(false)
    print(a.value)
    b = run(true)
    print(b.error)
}
""")
        self.assertNotIn("bl vc_array\n", asm)
        self.assertEqual(output, "15\nbad\n")

    def test_scanner_registers_and_fallbacks(self):
        source = self.work / "main.vel"
        source.write_text("""
import scan
fn main() {
    a = scan.integer("-120!", 0)
    print(u64(a.value))
    print(a.end)
    b = scan.integer("9223372036854775808", 0)
    print(b.end)
    data = [49, 50, 51, 120]
    c = scan.unsigned(data, 0, 3)
    print(c.value)
    print(c.ok)
    d = scan.unsigned(data, 0, 4)
    print(d.ok)
}
""")
        flat = self.tool(BIN / "vela-bundle", ROOT, source).decode()
        _, asm, output = self.verify(flat)
        self.assertIn(".Lmanaged_pair_scans:", asm)
        self.assertEqual(output, "18446744073709551496\n4\n0\n123\ntrue\nfalse\n")


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(PairReturn(name) for name in vars(PairReturn) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
