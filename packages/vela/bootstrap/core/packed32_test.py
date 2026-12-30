"""Exercise packed lanes through the standalone driver and native backends."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


class Packed32(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "lanes.vel"

    def invoke(self, source, command="run", status=0):
        self.path.write_text(source)
        args = [ROOT / "vela", command, self.path, "--self-hosted"]
        if command == "check":
            args.append("--json")
        result = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=90, text=True)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result

    def test_packed_storage_iteration_and_ownership(self):
        source = """
fn make(n: u64) -> u32[] {
    a = u32s(n)
    for i in 0..n { a[i] = u32(i) }
    return move a
}
fn adjust(mut a: u32[], mut b: f32[]) {
    for mut n in a { n = n + u32(2) }
    for i in 0..b.len { b[i] = f32(f64(u64(a[i]))) }
    for mut x in b { x = x * f32(0.5) }
}
fn total(a: f32[]) -> f32 {
    x = f32(0.0)
    for y in a { x = x + y }
    return x
}
fn main() {
    a = make(5)
    b = f32s(5)
    print(total(b))
    adjust(mut a, mut b)
    print(total(b))
    c = move a
    print(c.len)
    print(c[4])
    print(b[1])
    empty = f32s(0)
    print(empty.len)
}
"""
        self.assertTrue(json.loads(self.invoke(source, "check").stdout)["ok"])
        self.assertEqual(self.invoke(source).stdout, "0\n10\n5\n6\n1.5\n0\n")
        asm = self.invoke(source, "asm").stdout
        for line in ("bl vc_array32", "lsl #2", "ldr w0, [x0]", "str w0, [x1]",
                     "fcvt s0, d0", "fcvt d0, s0", "fmul s0, s0, s1"):
            self.assertIn(line, asm)

    def test_scalar_precision_and_payloads(self):
        source = """
struct Pair { n: u32, x: f32 }
fn wrap(n: u32, x: f32) -> Pair { return Pair(n, x) }
fn read(x: f32) -> Result<f32> { return success(x) }
fn main() {
    pair = wrap(u32(0xffffffff), f32(16777217.0))
    n = pair.n
    x = pair.x
    print(n + u32(1))
    print(~u32(0))
    print((n << 33) >> 1)
    print(u32(15) / u32(4))
    print(u32(15) % u32(4))
    print(f32Bits(x))
    print(f32Bits((x + f32(1.0)) - x))
    print(f32Bits(f32(1.0) / f32(3.0)))
    print(sqrt(f32(4.0)))
    data = f32s(3)
    data[0] = -f32(0.0)
    data[1] = f32FromBits(u32(0x7fa12345))
    data[2] = f32FromBits(u32(1))
    for value in data {
        result = read(value)
        print(u64(f32Bits(result.value)))
    }
    print(data[0] == f32(0.0))
    print(data[1] != data[1])
    print(data[1] >= data[0])
    print(data[1] <= data[2])
    print(data[2] > data[0])
    print(f32Bits(f32(f64(data[2]))))
}
"""
        expected = [0, 0xffffffff, 0x7fffffff, 3, 3, 0x4b800000, 0, 0x3eaaaaab, 2,
                    0x80000000, 0x7fa12345, 1, "true", "true", "false", "false", "true", 1]
        self.assertEqual(self.invoke(source).stdout.splitlines(), list(map(str, expected)))

    def test_views_and_record_snapshots(self):
        source = """
struct Buffer { offsets: u32[], samples: f32[] }
fn save(a: u32[], b: f32[]) -> Buffer {
    print(a.len)
    print(b[1])
    for n in a { print(n) }
    for x in b { print(x) }
    return Buffer(a, b)
}
fn main() {
    a = u32s(6)
    b = f32s(6)
    for i in 0..6 {
        a[i] = u32(10 + i)
        b[i] = f32(f64(i) + 0.5)
    }
    rec = save(view(view(a, 1, 5), 1, 3), view(b, 3, 2))
    print(rec.offsets.len)
    a[2] = u32(30)
    b[3] = f32(8.0)
    offsets = rec.offsets
    samples = rec.samples
    print(offsets[0])
    print(samples[0])
    offsets[1] = u32(40)
    samples[1] = f32(9.0)
    other = rec.offsets
    original = rec.samples
    print(other[1])
    print(original[1])
}
"""
        result = self.invoke(source)
        self.assertEqual(result.stdout, "3\n4.5\n12\n13\n14\n3.5\n4.5\n3\n12\n3.5\n13\n4.5\n")

    def test_reject_implicit_conversion_and_invalid_loans(self):
        cases = [
            ("fn main() { a = f32s(1)\na[0] = 1.0 }", "type_mismatch"),
            ("fn main() { a = u32s(1)\na[0] = u32(1) + u32(2)\na[0] = 2 }", "type_mismatch"),
            ("fn f(a: f32[]) { a[0] = f32(1.0) }", "read_only"),
            ("fn f(x: u32[], mut y: u32[]) {}\nfn main() { a = u32s(2)\nf(a, mut a) }",
             "borrow_conflict"),
            ("fn main() { a = f32s(1)\nfor mut x in a { x = a[0] } }", "borrow_conflict"),
            ("fn f(x: u32[], mut y: u32[]) {}\nfn main() { a = u32s(2)\nf(view(a, 0, 1), mut a) }",
             "borrow_conflict"),
            ("fn f(x: u32[]) {}\nfn main() { a = f32s(2)\nf(view(a, 0, 1)) }", "type_mismatch"),
            ("fn main() { print(u32(4294967296)) }", "integer_range"),
            ("fn main() { print(u32(0xffffffffffffffff)) }", "integer_range"),
        ]
        for source, code in cases:
            with self.subTest(source=source):
                result = self.invoke(source, "check", status=1)
                self.assertEqual(json.loads(result.stdout)["code"], code)

    def test_dynamic_checks(self):
        source = "fn f(a: f32[]) { print(a.len) }\nfn main() { a = f32s(2)\nf(view(a, 1, 2)) }"
        self.assertIn("array view out of bounds", self.invoke(source, status=70).stderr)
        for body, message in (
                ("a = f32s(2)\nprint(a[2])", "index 2, length 2"),
                ("a = u32s(0)\na[0] = u32(1)", "index 0, length 0"),
                ("n = 4294967296\nprint(u32(n))", "u32 out of range"),
                ("print(f32(1.0) / -f32(0.0))", ""),
                ("print(u32(1) / u32(0))", ""),
                ("a = f32s(1 << 62)", "")):
            with self.subTest(body=body):
                result = self.invoke("fn main() {\n" + body + "\n}", status=70)
                if message:
                    self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
