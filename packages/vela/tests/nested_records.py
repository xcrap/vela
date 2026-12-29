"""Nested value records: flat layout, field chains, copies and limits."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

HERE = Path(__file__).resolve().parent


class NestedRecords(NativeCase):
    def test_value_semantics(self):
        source = (HERE / "nested_records" / "main.vel").read_text()
        out = self.run_cmd(self.build(source)).stdout.split()
        self.assertEqual(out, ["-2", "5", "11", "1", "lid", "7", "7", "4"])

    def test_owned_fields_around_nested(self):
        # Strings before and after the nested words keep correct cleanup.
        source = """
struct Pair { a: u64, b: u64 }
struct Row { head: string, pair: Pair, tail: string }
fn grow(r: Row, n: u64) -> Row {
    c = r
    c.pair.b = c.pair.b + n
    c.tail = c.tail + "!"
    return c
}
fn main() {
    r = Row("h", Pair(1, 2), "t")
    for i in 0..1000 { r = grow(r, i) }
    print(r.pair.b)
    t = r.tail
    print(t.len)
    print(r.head)
    s = r
    s.pair = Pair(9, 9)
    print(r.pair.a + s.pair.a)
}
"""
        out = self.run_cmd(self.build(source)).stdout.split()
        self.assertEqual(out, ["499502", "1001", "h", "10"])

    def diagnostic(self, source):
        path = self.base / "bad.vel"
        path.write_text(source)
        p = self.run_cmd(VELA, "check", path, "--json", status=1)
        return json.loads(p.stdout)

    def test_rejected_layouts(self):
        cases = [
            ("struct In { s: string }\nstruct Bad { p: In }\nfn main() {}\n", "nested_record", 2),
            ("struct A { x: u64 }\nstruct B { a: A }\nstruct Bad { b: B }\nfn main() {}\n", "nested_record", 3),
            ("struct Bad { p: Bad }\nfn main() {}\n", "nested_record", 1),
            ("struct Bad { p: Missing }\nfn main() {}\n", "field_type", 1),
            ("struct A { x0: u64, x1: u64, x2: u64, x3: u64, x4: u64 }\n"
             "struct Bad { a: A, b: A }\nfn main() {}\n", "field_limit", 2),
        ]
        for source, code, line in cases:
            with self.subTest(code=code, source=source):
                d = self.diagnostic(source)
                self.assertEqual((d["code"], d["line"]), (code, line), d)

    def test_deeper_chain_and_wrong_member(self):
        base = "struct P { x: u64 }\nstruct B { p: P }\nfn main() {\n    b = B(P(1))\n"
        d = self.diagnostic(base + "    print(b.p.y)\n}\n")
        self.assertEqual((d["code"], d["line"]), ("unknown_field", 5), d)
        d = self.diagnostic(base + "    print(b.q.x)\n}\n")
        self.assertEqual((d["code"], d["line"]), ("unknown_field", 5), d)
        d = self.diagnostic(base + "    print(b.p.x.y)\n}\n")
        # The parser stops a chain after two dots.
        self.assertEqual(d["code"], "syntax_error", d)
        d = self.diagnostic(base + "    b.p = 3\n}\n")
        self.assertEqual(d["code"], "type_mismatch", d)

    def test_read_only_parameter(self):
        d = self.diagnostic("struct P { x: u64 }\nstruct B { p: P }\n"
                            "fn f(b: B) {\n    b.p.x = 2\n}\nfn main() { f(B(P(1))) }\n")
        self.assertEqual(d["code"], "read_only", d)


if __name__ == "__main__":
    unittest.main()
