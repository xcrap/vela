"""Ownership transfer at Vela and native function return boundaries."""
import json
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA
from lifetimes import HARNESS


class OwnedBuffers(NativeCase):
    def test_return_edges(self):
        (self.base / "data.vel").write_text("""
fn build(n: u64) -> u8[] {
    outer = heap(n)
    label = "row " + text(n)
    if n == 0 { return move outer }
    if n > 3 { return build(n - 1) }
    scratch = array(n)
    if n == 1 { return heap(0) }
    scratch[0] = label.len
    outer[n - 1] = scratch[0]
    final = move outer
    return move final
}
fn indices(n: u64) -> u64[] {
    words = array(n)
    words[n - 1] = 0xffffffffffffffff
    return move words
}
""")
        (self.base / "trial.vel").write_text("""
import data
fn wrap(n: u64) -> u8[] { return data.build(n) }
fn trial(n: u64) {
    for i in 0..n {
        a = wrap(i)
        b = move a
        if b.len > 0 { print(b[b.len - 1]) }
    }
    words = data.indices(n)
    print(words[n - 1])
}
""")
        asm = self.run_cmd(VELA, "asm", "trial.vel").stdout
        for allocator in ("calloc", "free", "malloc"):
            asm = re.sub(rf"\b_{allocator}\b", "_track_" + allocator, asm)
        (self.base / "alloc.c").write_text(HARNESS)
        (self.base / "trial.s").write_text(asm)
        self.run_cmd("clang", "trial.s", "alloc.c", "-o", "trial")
        p = self.run_cmd("./trial", "8", "0")
        self.assertEqual(p.stdout, "5\n" * 6 + "18446744073709551615\n")
        self.assertEqual(json.loads(p.stderr)["calloc"], 8 + 10 + 7 + 1 + 1)
        symbols = json.loads(self.run_cmd(VELA, "map", "trial.vel", "--json").stdout)["symbols"]
        self.assertIn("fn wrap(n: u64) -> u8[]", [s["signature"] for s in symbols])

    def test_nested_scope_restores_loan_and_discards_locals(self):
        app = self.build("""
fn main() {
    a = heap(2)
    a[0] = 7
    total = 0
    if a.len == 2 {
        scratch = heap(1)
        local = move scratch
        for x in a {
            if x != 0 {
                local[0] = x + 1
                total = total + local[0]
            }
        }
    }
    a[1] = total
    local = move a
    print(local[0] + local[1])
}
""")
        self.assertEqual(self.run_cmd(app).stdout, "15\n")
        for source, code in [
            ("if true { only = 1 }\nprint(only)", "unknown_name"),
            ("data = heap(1)\nif true { taken = move data }", "move_scope"),
        ]:
            (self.base / "scope.vel").write_text("fn main() {\n" + source + "\n}")
            error = self.run_cmd(VELA, "check", "scope.vel", "--json", status=1)
            self.assertEqual(json.loads(error.stdout)["code"], code)

    def test_invalid_transfers(self):
        header = "fn get() -> u8[] { return heap(1) }\n"
        for code, error in [
            ("fn f(mut b: u8[]) -> u8[] { return move b }", "buffer_escape"),
            ("fn f(b: u8[]) -> u8[] { return move b }", "buffer_escape"),
            ("fn f() -> u8[] { b = [1]\nreturn move b }", "buffer_escape"),
            ("fn f() -> u8[] { b = bytes(4)\nreturn move b }", "buffer_escape"),
            ("fn f() -> u8[] { b = get()\nreturn b }", "buffer_escape"),
            ("fn f() -> u8[] { b = get()\nc = move b\nreturn move b }", "use_after_move"),
            ("fn f() -> u8[] { b = get()\nfor x in b { return move b }\nreturn move b }", "buffer_escape"),
            ("fn f() -> u64[] { return get() }", "type_mismatch"),
            ("fn f() { b = get()\nb = get() }", "buffer_rebind"),
            ("fn f() { get() }", "buffer_context"),
            ("fn f() { print(get()) }", "buffer_context"),
        ]:
            with self.subTest(code=code):
                (self.base / "bad.vel").write_text(header + code)
                data = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(data.stdout)["code"], error)

    def test_external_bytes(self):
        (self.base / "host.c").write_text("""
#include <stdlib.h>
#include "vela.h"
vx_buffer vx_ext_receive(uint64_t n) {
    if (!n) return (vx_buffer){NULL, 0};
    uint8_t *p = calloc(n, 1);
    if (p) p[n - 1] = 255;
    return (vx_buffer){p, n};
}
""")
        (self.base / "main.vel").write_text("""
extern fn receive(n: u64) -> u8[]
fn main() {
    label = arg(1)
    data = receive(label.len)
    print(data[0])
    print(data[data.len - 1])
    data[0] = 77
    print(data[0])
}
""")
        self.run_cmd(VELA, "asm", "main.vel", "-o", "main.s")
        self.run_cmd("clang", "-I", VELA.parent / "packages/vela/src", "main.s", "host.c", "-o", "app")
        self.assertEqual(self.run_cmd("./app", "xyz").stdout, "0\n255\n77\n")
        self.assertIn("native buffer allocation failed", self.run_cmd("./app", status=70).stderr)

    def test_preserve_bounds(self):
        app = self.build("fn empty() -> u8[] { return heap(0) }\nfn main() { b = empty()\nprint(b[0]) }")
        self.assertIn("out of bounds", self.run_cmd(app, status=70).stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
