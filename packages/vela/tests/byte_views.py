"""Checked zero-copy byte views passed as shared u8[] arguments."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

PROGRAM = """
import hex
import scan
struct Packet { body: Blob }
fn total(data: u8[]) -> u64 {
    sum = 0
    for b in data { sum = sum + b }
    return sum
}
fn first(data: u8[]) -> u64 { return data[0] }
fn same(a: u8[], b: u8[]) -> bool { return scan.equal(a, b) }
fn main() {
    data = heap(6)
    for i in 0..6 { data[i] = i + 1 }
    print(total(view(data, 1, 3)))
    print(total(view(data, 6, 0)))
    print(total(view(data, 0, 0)))
    print(hex.encode(view(data, 4, 2)))
    frozen = freeze(data)
    data[0] = 9
    print(total(view(frozen, 0, 6)))
    p = Packet(frozen)
    print(hex.encode(view(p.body, 5, 1)))
    out = heap(2)
    if copyBytes(mut out, 0, view(data, 2, 2), 0, 2) { print(hex.encode(out)) }
    print(same(view(data, 1, 2), view(data, 1, 2)))
    print(first(view(data, 3, 1)))
    a = arg(1)
    b = arg(2)
    start = a.len
    count = b.len
    print(total(view(data, start, count)))
}
"""


class ByteViews(NativeCase):
    def test_views_share_storage_and_check_ranges(self):
        exe = self.build(PROGRAM)
        head = "9\n0\n0\n0506\n21\n06\n0304\ntrue\n4\n"
        self.assertEqual(self.run_cmd(exe, "", "").stdout, head + "0\n")
        # Valid empty view at the end, then a short view from an offset.
        self.assertEqual(self.run_cmd(exe, "xxxxxx", "").stdout, head + "0\n")
        self.assertEqual(self.run_cmd(exe, "x", "xx").stdout, head + "5\n")
        # Start past the end, count past the end, and count that would wrap.
        for start, count in (("xxxxxxx", ""), ("xxxxx", "xx"), ("x", "xxxxxx")):
            bad = self.run_cmd(exe, start, count, status=70)
            self.assertEqual(bad.stdout, head)
            self.assertIn("byte view out of bounds", bad.stderr)

    def test_wrapping_count_traps(self):
        exe = self.build("""
fn size(data: u8[]) -> u64 { return data.len }
fn main() {
    data = heap(4)
    a = arg(1)
    print(size(view(data, a.len, 18446744073709551615)))
}
""")
        bad = self.run_cmd(exe, "xx", status=70)
        self.assertIn("byte view out of bounds", bad.stderr)

    def test_rejections(self):
        cases = {
            "keep = view(data, 0, 1)\n    print(keep.len)": "view_context",
            "print(view(data, 0, 1) == data)": "view_context",
            "fill(mut view(data, 0, 1))": "read_only",
            "frozen = freeze(view(data, 0, 1))\n    box = Box(view(data, 0, 1))": "view_context",
            "return view(data, 0, 1)": "view_context",
            "pair(view(data, 0, 1), mut data)": "borrow_conflict",
            "flip(mut data, view(data, 0, 1))": "borrow_conflict",
            "frozen = freeze(data)\n    fill(mut view(frozen, 0, 1))": "read_only",
            "print(size(view(\"text\", 0, 1)))": "buffer_argument",
            "n = 3\n    print(size(view(n, 0, 1)))": "not_buffer",
            "print(size(view(data, 0)))": "arity",
            "out = heap(4)\n    copyBytes(mut out, 0, view(out, 0, 2), 0, 2)": "borrow_conflict",
        }
        for body, code in cases.items():
            with self.subTest(code=code, body=body):
                (self.base / "bad.vel").write_text(f"""
struct Box {{ body: Blob }}
fn size(data: u8[]) -> u64 {{ return data.len }}
fn fill(mut data: u8[]) {{ data[0] = 1 }}
fn pair(a: u8[], mut b: u8[]) {{ b[0] = a[0] }}
fn flip(mut b: u8[], a: u8[]) {{ b[0] = a[0] }}
fn main() {{
    data = heap(4)
    {body}
}}
""")
                result = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(result.stdout)["code"], code, result.stdout)

    def test_returning_a_view_parameter_is_rejected(self):
        (self.base / "bad.vel").write_text("""
fn keep(data: u8[]) -> u8[] { return data }
fn main() {
    data = heap(4)
    k = keep(view(data, 0, 2))
    print(k.len)
}
""")
        result = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
        self.assertEqual(json.loads(result.stdout)["code"], "buffer_escape")

    def test_imported_view_and_float_buffer(self):
        (self.base / "helpers.vel").write_text("""
fn size(b: u8[]) -> u64 { return b.len }
fn f() -> f64 {
    b = [1, 2, 3]
    values = floats(1)
    values[0] = f64(size(view(b, 1, 1))) + 0.5
    return values[0]
}
""")
        exe = self.build("import helpers\nfn main() { print(helpers.f()) }\n")
        self.assertEqual(self.run_cmd(exe).stdout, "1.5\n")

    def test_record_named_view_keeps_precedence(self):
        exe = self.build("""
struct view { a: u64 }
fn main() { v = view(9)
    print(v.a) }
""")
        self.assertEqual(self.run_cmd(exe).stdout, "9\n")

    def test_user_function_named_view_keeps_precedence(self):
        exe = self.build("""
fn view(a: u64, b: u64, c: u64) -> u64 { return a + b + c }
fn main() { print(view(1, 2, 3)) }
""")
        self.assertEqual(self.run_cmd(exe).stdout, "6\n")


if __name__ == "__main__":
    unittest.main()
