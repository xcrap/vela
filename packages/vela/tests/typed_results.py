"""Checked payloads, result conversions, module inspection and diagnostics."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class TypedResults(NativeCase):
    def test_import_and_map(self):
        (self.base / "catalog.vel").write_text('''
struct Island { name: string, height: u64 }
fn find(key: string) -> Result<Island> {
    if key == "" { return failure("missing") }
    return success(Island(key, 2351))
}
''')
        exe = self.build('''
import catalog
fn relay(input: Result<catalog.Island>) -> Result<catalog.Island> {
    return input
}
fn display(key: string) -> Result {
    island = relay(catalog.find(key))?
    return success(island.name + " " + text(island.height))
}
fn main() {
    print(display("Pico")?)
    print(display("")?)
}
''')
        p = self.run_cmd(exe, status=1)
        self.assertEqual((p.stdout, p.stderr), ("Pico 2351\n", "missing\n"))
        graph = json.loads(self.run_cmd(VELA, "map", "example.vel", "--json").stdout)
        symbols = {item["name"]: item for item in graph["symbols"]}
        self.assertEqual(symbols["catalog.find"]["returns"], "Result<catalog.Island>")
        self.assertEqual(symbols["relay"]["parameters"][0]["type"], "Result<catalog.Island>")
        self.assertEqual(symbols["relay"]["types"], ["catalog.Island"])
        self.assertEqual(symbols["catalog.Island"]["used_by"], ["catalog.find", "relay"])

    def test_wide_record_return_and_error_defaults(self):
        exe = self.build('''
struct Wide { a: string, b: string, c: u64, d: i64, e: bool, f: u64, g: f64, h: string }
fn big(bad: bool) -> Result<Wide> {
    if bad { return failure("bad" + text(7)) }
    return success(Wide("a" + text(1), "b" + text(2), 3, -4, true, 6, 7.5, "h" + text(8)))
}
fn cross(bad: bool) -> Result<Wide> {
    item = big(bad)?
    return success(item)
}
fn main() {
    r = cross(false)
    print(r.ok)
    item = r.value
    r = cross(true)
    print(item.a + item.b + item.h)
    print(item.c == 3 && item.d == -4 && item.e && item.f == 6 && item.g == 7.5)
    print(r.ok)
    print(r.error)
    item = r.value
    print(item.a == "" && item.b == "" && item.h == "")
    print(item.c == 0 && item.d == 0 && !item.e && item.f == 0 && item.g == 0.0)
}
''')
        self.assertEqual(self.run_cmd(exe).stdout, "true\na1b2h8\ntrue\nfalse\nbad7\ntrue\ntrue\n")

    def test_ninth_word_with_live_registers_and_spills(self):
        exe = self.build('''
struct Row { a: u64,b: u64,c: u64,d: u64,e: u64,f: u64,g: u64,h: u64 }
fn row(i: u64) -> Result<Row> {
    if i == 0 { return failure("missing " + text(i)) }
    return success(Row(i, i+1, i+2, i+3, i+4, i+5, i+6, i+7))
}
fn forward(r: Result<Row>) -> Result<Row> { return r }
fn sum(r: Row) -> u64 { return r.a+r.b+r.c+r.d+r.e+r.f+r.g+r.h }
fn main() {
    label = arg(1)
    first = forward(row(label.len))?
    second = row(label.len + 10)?
    bad = forward(row(0))
    print(bad.error)
    print(sum(first))
    print(sum(second))
    print(label)
}
''')
        self.assertEqual(self.run_cmd(exe, "Pico").stdout, "missing 0\n60\n140\nPico\n")

    def test_scalar_inference_and_context(self):
        exe = self.build('''
fn signed() -> Result<i64> { return success(42) }
fn check(value: Result<bool>) -> Result<u64> {
    if value? { return success(19) }
    return failure("")
}
fn score() -> Result<f64> { return success(-0.0) }
fn label() -> Result<string> { return success("19") }
fn main() {
    print(signed()?)
    print(floatBits(score()?))
    print(text(check(success(true))?) == label()?)
    a = success(true)
    a = failure("no")
    print(a.ok)
    print(a.value)
    b = check(a)
    print(b.error)
    c = check(failure("parameter"))
    print(c.error)
    d = check(success(false))
    print(d.error)
    print(true || a?)
}
''')
        self.assertEqual(self.run_cmd(exe).stdout,
                         f"42\n{1 << 63}\ntrue\nfalse\nfalse\nno\nparameter\noperation failed\ntrue\n")

    def test_diagnostics(self):
        for source, code in [
            ('fn f() -> Result<u64> { return success("1") }', "type_mismatch"),
            ('fn f() -> Result<bool> { return 1 }', "type_mismatch"),
            ('fn f() -> Result<u64> { return success(false) }', "type_mismatch"),
            ('fn f() -> Result<Unknown> { return failure("x") }', "unknown_type"),
            ('fn f() -> Result<absent.Item> { return failure("x") }', "unknown_module"),
            ('fn f() { success(1) }', "unused_result"),
            ('fn f() { print(success(1)) }', "print_type"),
            ('fn f() { x = success(1)? }', "propagation"),
            ('fn f() { a = success(1)\nprint(a != a) }', "type_mismatch"),
            ('fn f() { a = success(1)\nprint(a.missing) }', "unknown_field"),
            ('fn f() { a = success(1)\na = success(true) }', "type_mismatch"),
            ('fn f() { x = success(success(1)) }', "result_type"),
            ('fn f(a: Result<u8[]>) {}', "result_type"),
            ('fn f(a: Result<dict>) {}', "result_type"),
            ('fn f(a: Result<Result<bool>>) {}', "result_type"),
            ('extern fn f() -> Result<f64>', "extern_type"),
        ]:
            with self.subTest(source=source):
                (self.base / "bad.vel").write_text(source)
                error = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(error.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
