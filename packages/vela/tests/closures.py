"""Checked scoped captures, forwarding, borrowing and the hidden ABI word."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Closures(NativeCase):
    def test_controller(self):
        src = VELA.parent / "examples/closures.vel"
        result = self.run_cmd(VELA, "run", src)
        self.assertEqual(result.stdout, "Pico updates\n42\nmissing route\n")
        index = json.loads(self.run_cmd(VELA, "map", src, "--json").stdout)
        symbols = {s["name"]: s for s in index["symbols"]}
        self.assertIn("scoped fn(string) -> Result<Feed>", symbols["dispatch"]["signature"])
        self.assertEqual(symbols["feed"]["calls"], ["Feed", "dispatch"])
        self.assertNotIn("handler", symbols["dispatch"]["builtins"])

    def test_module_forwarding_and_nested_calls(self):
        (self.base / "pages.vel").write_text("""
fn greet(who: string) -> string { return "Hello, " + who }
fn show(handler: fn(string) -> string) -> string { return handler("Pico") }
fn dispatch(handler: scoped fn() -> string) -> string { return handler() }
fn forward(handler: scoped fn() -> string) -> string { return dispatch(handler) }
fn title(prefix: string) -> string {
    return forward(fn[prefix]() { return prefix + show(greet) })
}
""")
        exe = self.build("""
import pages
fn main() { print(pages.title("1. ")) }
""")
        self.assertEqual(self.run_cmd(exe).stdout, "1. Hello, Pico\n")
        index = json.loads(self.run_cmd(VELA, "map", "example.vel", "--json").stdout)
        title = next(s for s in index["symbols"] if s["name"] == "pages.title")
        self.assertEqual(title["calls"], ["pages.forward", "pages.greet", "pages.show"])
        self.assertNotIn("vx_closure", json.dumps(index))

    def test_multiple_foreach_and_recursive(self):
        exe = self.build("""
fn identity(n: u64) -> u64 { return n }
fn apply(f: scoped fn(u64) -> u64, g: scoped fn(u64) -> u64, n: u64) -> u64 {
    return f(g(n))
}
fn again(f: scoped fn(u64) -> u64, n: u64) -> u64 {
    if n == 0 { return f(0) }
    return f(n) + again(f, n - 1)
}
fn forward(f: fn(u64) -> u64, n: u64) -> u64 {
    return apply(f, identity, n)
}
fn main() {
    a = 3
    b = 8
    print(apply(fn[a](x) { return x * a }, fn[b](x) { return x + b }, 1))
    print(apply(identity, fn[](x) { return x }, 9))
    print(forward(identity, 101))
    print(again(fn[b](n) { return b + n }, 4))
    total = 0
    for i in 0..100 { total = total + apply(identity, fn[i](x) { return x + i }, 1) }
    print(total)
}
""")
        self.assertEqual(self.run_cmd(exe).stdout, "27\n9\n101\n50\n5050\n")

    def test_wide_callback_and_stack_environment(self):
        exe = self.build("""
fn run(x: u64, y: u64, z: u64, p: u64, q: u64, r: u64, s: u64,
       f: scoped fn(u64,u64,u64,u64,u64,u64,u64,u64,u64) -> u64) -> u64 {
    return f(x,y,z,p,q,r,s,8,9)
}
fn main() {
    delta = i64(7)
    scale = 2.0
    active = true
    suffix = "X"
    print(run(1,2,3,4,5,6,7, fn[delta, scale, active, suffix](a,b,c,d,e,f,g,h,i) {
        if active && scale == 2.0 && suffix == "X" {
            return a+b+c+d+e+f+g+h+i+u64(delta)
        }
        return 0
    }))
}
""")
        self.assertEqual(self.run_cmd(exe).stdout, "52\n")

    def test_buffer_loans_and_owned_return(self):
        exe = self.build("""
fn apply(mut data: u8[], f: scoped fn(mut u8[]) -> u8[]) -> u8[] {
    return f(mut data)
}
fn main() {
    data = [1]
    add = 41
    reply = apply(mut data, fn[add](mut buf) {
        buf[0] = buf[0] + add
        new = heap(1)
        new[0] = buf[0] + 1
        return move new
    })
    print(data[0])
    print(reply[0])
}
""")
        self.assertEqual(self.run_cmd(exe).stdout, "42\n43\n")

    def test_explicit_captures_and_borrow_checks(self):
        prefix = """
import net
fn one(handler: scoped fn(u64) -> u64) -> u64 { return handler(1) }
fn borrow(mut buf: u8[], f: scoped fn(mut u8[])) { f(mut buf) }
fn staticHandler(f: fn(u64) -> u64) {}
"""
        for body, code in [
            ("fn f(x: u64) { one(fn[](a) { return a + x }) }", "unknown_name"),
            ("fn f(x: u64) { one(fn[x](a) { x = 1\nreturn x }) }", "read_only"),
            ("fn f(x: u64) { one(fn[x,x](a) { return x }) }", "duplicate"),
            ("fn f(x: u64) { one(fn[x](x) { return x }) }", "duplicate"),
            ("fn f() { one(fn[](a,b) { return a }) }", "arity"),
            ("fn f() { one(fn[](a) { return true }) }", "type_mismatch"),
            ("fn f() { one(fn[](a) {}) }", "missing_return"),
            ("fn f() { local = fn[]() {} }", "closure_context"),
            ("fn f() { staticHandler(fn[](x) { return x }) }", "closure_escape"),
            ("fn f(g: scoped fn(u64) -> u64) { staticHandler(g) }", "closure_escape"),
            ("fn f(g: scoped fn(u64) -> u64) { one(fn[g](x) { return g(x) }) }", "capture_type"),
            ("fn f(q: Reactor) { one(fn[q](x) { return x }) }", "capture_type"),
            ("fn f(s: Socket) { one(fn[s](x) { return x }) }", "capture_type"),
            ("fn f(buf: u8[]) { one(fn[buf](x) { return x }) }", "capture_type"),
            ("fn f(mut b: u8[]) { borrow(mut b, fn[](input) {}) }", "borrow_mode"),
            ("fn f(mut q: Reactor) { a = net.at(mut q,0,0,fn[]() {}) }", "closure_escape"),
            ("fn f(mut s: Socket, g: scoped fn(mut Socket)) { a = net.spawn(mut s,g) }",
             "closure_escape"),
            ("fn f() { one(fn[](x){return one(fn[](y){return y})}) }", "nested_closure"),
            ("fn f(x: u64) { b = bytes(16384)\none(fn[x](y){return x}) }", "buffer_limit"),
        ]:
            with self.subTest(body=body):
                (self.base / "bad.vel").write_text(prefix + body)
                out = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(out.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
