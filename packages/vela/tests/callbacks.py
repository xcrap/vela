"""Noncapturing functions use the same checked arguments as direct calls."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Callbacks(NativeCase):
    def test_standalone_preserves_indirect_calls(self):
        exe = self.build("""
fn detachedExport() { print("unused-export-sentinel") }
// This callback needs a distinct linker symbol from the system read().
fn read() -> string { return "present" }
fn invoke(next: fn() -> string) -> string { return next() }
fn main() { print(invoke(read)) }
""")
        self.assertEqual(self.run_cmd(exe).stdout, "present\n")
        self.assertNotIn(b"unused-export-sentinel", exe.read_bytes())
        # Native callers can reference an export that main never invokes.
        self.assertIn("detachedExport:", self.run_cmd(VELA, "asm", "example.vel").stdout)

    def test_imports_forwarding_and_map(self):
        (self.base / "router.vel").write_text("""
struct Response { body: string, status: u64 }
fn echo(request: string) -> Result<Response> {
    if request == "" { return failure("empty") }
    return success(Response("ok " + request, 200))
}
fn dispatch(handle: fn(string) -> Result<Response>, request: string) -> Result<Response> {
    return handle(request)
}
fn local() -> Result<Response> { return dispatch(echo, "local") }
""")
        exe = self.build("""
import router
fn route(next: fn(string) -> Result<router.Response>, src: string) -> Result {
    response = router.dispatch(next, src)?
    return success(response.body + " " + text(response.status))
}
fn main() {
    local = router.local()?
    print(local.body)
    for i in 0..500 {
        line = route(router.echo, "name" + text(i))?
        if i == 499 { print(line) }
    }
    print(route(router.echo, "")?)
}
""")
        out = self.run_cmd(exe, status=1)
        self.assertEqual((out.stdout, out.stderr), ("ok local\nok name499 200\n", "empty\n"))
        graph = json.loads(self.run_cmd(VELA, "map", "example.vel", "--json").stdout)
        symbols = {item["name"]: item for item in graph["symbols"]}
        self.assertEqual(symbols["router.echo"]["callers"], ["main", "router.local"])
        self.assertEqual(symbols["route"]["parameters"][0]["type"], "fn(string) -> Result<router.Response>")
        self.assertEqual(symbols["route"]["types"], ["router.Response"])
        self.assertFalse(symbols["router.dispatch"]["builtins"])

    def test_module_local_handler_and_same_named_import(self):
        (self.base / "lib.vel").write_text('fn call() -> string { return "source" }\n')
        (self.base / "app.vel").write_text("""
import lib
fn call() -> string { return "hidden" }
fn dispatch(call: fn(u64) -> u64, step: scoped fn(u64) -> u64) -> string {
    return lib.call() + text(call(step(2)))
}
""")
        exe = self.build("""
import app
fn twice(n: u64) -> u64 { return n * 2 }
fn main() { print(app.dispatch(twice, twice)) }
""")
        self.assertEqual(self.run_cmd(exe).stdout, "source8\n")

    def test_stack_mutation_and_owned_buffer(self):
        exe = self.build("""
struct Row { a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64, h: u64 }
fn fill(row: Row, mut out: u8[]) {
    out[0] = row.h + out.len
}
fn create(n: u64) -> u8[] {
    data = heap(n)
    return move data
}
fn apply(row: Row, handler: fn(Row, mut u8[]), make: fn(u64) -> u8[]) {
    data = make(3)
    handler(row, mut data)
    print(data[0])
}
fn main() { apply(Row(1,2,3,4,5,6,7,8), fill, create) }
""")
        self.assertEqual(self.run_cmd(exe).stdout, "11\n")

    def test_bad_arguments(self):
        for source, code in [
            ('fn f(cb: fn(u64)) {}\nfn h(i: string) {}\nfn g() { f(h) }', "type_mismatch"),
            ('fn f(cb: fn()) {}\nfn g() { f(1) }', "callback_type"),
            ('fn f(cb: fn()) {}\nfn main() { f(main) }', "callback_target"),
            ('fn f(cb: fn()) {}\nextern fn host()\nfn g() { f(host) }', "callback_target"),
            ('fn f(cb: fn(u8[])) {}\nfn h(mut a: u8[]) {}\nfn g() { f(h) }', "type_mismatch"),
            ('fn f(cb: fn(mut u64)) {}', "parameter"),
            ('fn f(cb: fn(mut u8[], u8[]), mut b: u8[]) { cb(mut b, b) }', "borrow_conflict"),
            ('fn f(cb: fn(mut u8[]), b: u8[]) { cb(mut b) }', "read_only"),
            ('fn f(cb: fn()) { print(cb) }', "callback_value"),
            ('fn f(cb: fn()) {}\nfn g() { f(unknown) }', "unknown_function"),
            ('fn f(cb: fn()) {}\nfn g() { f(absent.handler) }', "unknown_module"),
            ('fn f(cb: fn() -> Result) { cb() }', "unused_result"),
        ]:
            with self.subTest(source=source):
                (self.base / "bad.vel").write_text(source)
                out = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(out.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
