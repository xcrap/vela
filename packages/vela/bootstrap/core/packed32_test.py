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

    def test_numeric_fields_lend_without_copying(self):
        source = """
struct Mesh { indices: u32[], heights: f32[], counts: u64[], weights: f64[] }
fn read(a: u32[], b: f32[], c: u64[], d: f64[]) {
    print(a[0])
    print(b[1])
    print(c[1])
    print(d[0])
}
fn forward(m: Mesh) {
    read(m.indices, m.heights, m.counts, m.weights)
    read(view(m.indices, 1, 1), view(m.heights, 1, 2),
         view(view(m.counts, 1, 2), 0, 2), view(m.weights, 1, 1))
}
fn main() {
    a = u32s(3)
    b = f32s(3)
    c = array(3)
    d = floats(3)
    for i in 0..3 {
        a[i] = u32(10 + i)
        b[i] = f32(f64(i) + 0.5)
        c[i] = 20 + i
        d[i] = f64(i) + 1.5
    }
    m = Mesh(a, b, c, d)
    forward(m)
}
"""
        self.assertEqual(self.invoke(source).stdout, "10\n1.5\n21\n1.5\n11\n2.5\n22\n2.5\n")
        # Only the constructor snapshots its inputs. Calls borrow all four fields.
        asm = self.invoke(source, "asm").stdout
        self.assertEqual(asm.count("bl vc_array32_clone"), 2)
        self.assertEqual(asm.count("bl vc_array_clone"), 2)

    def test_reject_mutable_and_mismatched_field_loans(self):
        for kind in ("u32", "f32", "u64", "f64"):
            for call in ("edit(mut row.a)", "read(row.b)", "read(view(row.b, 0, 0))"):
                with self.subTest(kind=kind, call=call):
                    source = f"""
struct Row {{ a: {kind}[], b: u8[] }}
fn edit(mut data: {kind}[]) {{}}
fn read(data: {kind}[]) {{}}
fn bad(row: Row) {{ {call} }}
"""
                    result = json.loads(self.invoke(source, "check", status=1).stdout)
                    if call.startswith("edit"):
                        self.assertEqual(result["code"], "read_only")
                        self.assertIn("Assign the field to a local", result["message"])
                    else:
                        self.assertEqual(result["code"], "type_mismatch")

    def test_numeric_views_need_a_shared_argument(self):
        for constructor in ("u32s", "f32s", "array", "floats"):
            with self.subTest(constructor=constructor):
                source = f"fn main() {{ a = {constructor}(1)\nv = view(a, 0, 1) }}"
                result = json.loads(self.invoke(source, "check", status=1).stdout)
                self.assertEqual(result["code"], "view_context")
                self.assertIn("shared array arguments", result["message"])

    def test_numeric_views_respect_shadowing(self):
        source = """
fn read(a: u32[]) { print(a.len) }
fn bad(view: fn(u32[], u64, u64) -> u64) {
    a = u32s(1)
    read(view(a, 0, 1))
}
"""
        result = json.loads(self.invoke(source, "check", status=1).stdout)
        self.assertEqual(result["code"], "buffer_argument")
        self.assertIn("shadowed", result["message"])
        source = """
fn read(a: u32[]) { print(a.len) }
fn main() {
    view = u32s(2)
    read(view)
}
"""
        self.assertEqual(self.invoke(source).stdout, "2\n")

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
                ("print(f32(1.0) / -f32(0.0))", "division by zero"),
                ("print(u32(1) / u32(0))", "division by zero"),
                ("a = f32s(1 << 62)", "array length 4611686018427387904, limit 16777215")):
            with self.subTest(body=body):
                result = self.invoke("fn main() {\n" + body + "\n}", status=70)
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
