"""Checked growth, explicit loans, element lifetimes and range optimizations."""
from pathlib import Path
import json
import platform
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


def vector_call(operation):
    if platform.machine() == "x86_64":
        return f"call\tvx_vector_{operation}@PLT"
    prefix = "" if sys.platform == "linux" else "_"
    return f"    bl {prefix}vx_vector_{operation}\n"


class Vectors(NativeCase):
    def invoke(self, source, cmd, status=0):
        path = self.base / "case.vel"
        path.write_text(source)
        return self.run_cmd(VELA, cmd, path, *([] if cmd == "asm" else ["--json"]),
                            status=status).stdout

    def test_literal_append_growth_clear_and_early_exit(self):
        src = """
fn fill(mut data: byteVector, n: u64) {
    for i in 0..n {
        push(mut data, "abcdefgh")
        push(mut data, "π123456789")
        if data.len >= 1000 { clear(mut data) }
    }
}
fn stop(mut data: byteVector) -> u64 {
    for i in 0..7 {
        push(mut data, "0123456789ABCDEF")
        if i == 2 { return data.len }
    }
    return 0
}
fn main() {
    for n in 0..110 {
        data = byteVector(1)
        push(mut data, 42)
        fill(mut data, n)
        print(stop(mut data))
        print(data.len)
        h = 0
        for b in data { h = h * 257 + b }
        print(h)
    }
}
"""
        expected = []
        for n in range(110):
            data = b"*"
            for _ in range(n):
                data += "abcdefghπ123456789".encode()
                if len(data) >= 1000:
                    data = b""
            data += b"0123456789ABCDEF" * 3
            h = 0
            for b in data:
                h = (h * 257 + b) & ((1 << 64) - 1)
            expected.extend([len(data), len(data), h])
        self.assertEqual(list(map(int, self.run_cmd(self.build(src)).stdout.split())), expected)
        self.assertIn(vector_call("reserve"), self.invoke(src, "asm"))

    def test_loans_moves_and_iteration(self):
        src = """
fn fill(mut values: vector, mut data: byteVector, n: u64) {
    for i in 0..n {
        push(mut values, i * 7)
        push(mut data, (i + 11) & 255)
    }
}
fn check(values: vector, data: byteVector) {
    for i in 0..values.len {
        if values[i] != i * 7 + 1 || data[i] != ((i + 12) & 255) { fail("wrong value") }
    }
    sum = 0
    for v in values { sum = sum + v }
    print(sum)
}
fn main() {
    pad = bytes(3)
    values = vector(1)
    data = byteVector(pad.len)
    print(values.len)
    fill(mut values, mut data, 4097)
    for mut item in values { item = item + 1 }
    for mut byte in data { byte = (byte + 1) & 255 }
    moved = move values
    check(moved, data)
    data[2] = 17
    moved[0] = data[2]
    print(moved[0])
    print(pop(mut moved))
    print(pop(mut data))
    print(data.len)
}
"""
        out = self.run_cmd(self.build(src)).stdout
        self.assertEqual(list(map(int, out.split())), [0, sum(7*i+1 for i in range(4097)), 17, 7*4096+1, 12, 4096])
        graph = json.loads(self.invoke(src, "map"))
        fill = next(x for x in graph["symbols"] if x["name"] == "fill")
        self.assertIn("mut data: byteVector", fill["signature"])
        self.assertIn("push", fill["builtins"])

    def test_range_optimization_and_suffix(self):
        # Check every appended element, including partial tails and overflows.
        src = """
fn run(first: u64, last: u64) {
    a = vector()
    b = byteVector()
    push(mut a, 17)
    push(mut b, 7)
    for i in first..last { push(mut a, i) }
    for i in first..last { push(mut b, i & 127) }
    h = 0
    for i in 0..a.len { h = h * 257 + a[i] + b[i] }
    x = 0xffffffffffffffff
    y = 0
    for j in first..last { x = x + pop(mut a) }
    for k in first..last { y = pop(mut b) + y }
    print(h)
    print(x)
    print(y)
    print(pop(mut a))
    print(pop(mut b))
}
fn main() {
    for i in 0..134 { run(3, i) }
    run(0xffffffffffffffe0, 0xffffffffffffffff)
    run(11, 32847)
}
"""
        mask = (1 << 64) - 1
        expected = []
        for start, end in [(3, i) for i in range(134)] + [(mask - 31, mask), (11, 32847)]:
            seq = range(start, end)
            digest = 24
            for i in seq:
                digest = (digest * 257 + i + (i & 127)) & mask
            expected.extend([digest, (sum(seq) - 1) & mask, sum(i & 127 for i in seq), 17, 7])
        self.assertEqual(list(map(int, self.run_cmd(self.build(src)).stdout.split())), expected)
        asm = self.invoke(src, "asm")
        if platform.machine() == "x86_64":
            # GCC may also inline a copy of run into the entry point.
            asm = asm.split("vx_user.run:\n", 1)[1].split(".size", 1)[0]
        self.assertEqual(asm.count(vector_call("append_range")), 2)
        self.assertEqual(asm.count(vector_call("drain_sum")), 2)

    def test_side_effects_and_resize_during_assignment(self):
        src = """
fn grow(mut a: vector) -> u64 {
    for i in 0..10000 { push(mut a, i + 3) }
    return 99
}
fn main() {
    a = vector()
    push(mut a, 3)
    a[0] = grow(mut a)
    print(a[0])
    print(a.len)
    sum = 0
    for j in 0..3 {
        sum = sum + pop(mut a)
        print(a.len)
    }
    print(sum)
    print(a[1])
}
"""
        self.assertEqual(self.run_cmd(self.build(src)).stdout, "99\n10001\n10000\n9999\n9998\n30003\n3\n")
        asm = self.invoke(src, "asm")
        self.assertNotIn(vector_call("append_range"), asm)
        self.assertNotIn(vector_call("drain_sum"), asm)

    def test_runtime_checks(self):
        for body, why in [
            ("v = vector(9)\nprint(v[0])", "vector index"),
            ("v = byteVector()\nv[0] = 0", "vector index"),
            ("v = vector()\npop(mut v)", "empty vector"),
            ("v = vector()\npush(mut v, 3)\nv[0] = pop(mut v)", "vector index"),
            ("v = byteVector()\nfor i in 0..257 { push(mut v, i) }", "byte exceeds 255"),
            ("v = vector()\ns = 0\nfor i in 0..2 { s = s + pop(mut v) }", "empty vector"),
            ("v = vector()\nfor i in 0..0xffffffffffffffff { push(mut v, i) }", "too large"),
            ("n = 0xffffffffffffffff\nv = vector(n)", "too large"),
        ]:
            with self.subTest(body=body):
                exe = self.build("fn main() {\n" + body + "\n}")
                self.assertIn(why, self.run_cmd(exe, status=70).stderr)

    def test_diagnostics(self):
        for source, code in [
            ("fn f(a: vector) { push(mut a, 1) }", "read_only"),
            ("fn f(a: vector) { pop(mut a) }", "read_only"),
            ("fn f(a: byteVector) { a[0] = 9 }", "read_only"),
            ("fn f() { a = vector()\nb = move a\nprint(a.len) }", "use_after_move"),
            ("fn f() { a = vector()\nb = a }", "buffer_copy"),
            ("fn f() { a = vector()\npush(a, 0) }", "borrow_mode"),
            ("fn f() { a = vector()\npush(mut a, true) }", "type_mismatch"),
            ("fn f() { a = byteVector()\npush(mut a, 256) }", "invalid_constant"),
            ("fn f() { a = vector(0xffffffffffffffff) }", "invalid_constant"),
            ("fn f() { a = vector()\nfor x in a { push(mut a, x) } }", "read_only"),
            ("fn f() { a = vector()\nfor mut x in a { pop(mut a) } }", "borrow_conflict"),
            ("fn f(mut a: vector, b: vector) {}\nfn g() { v = vector()\nf(mut v, v) }", "borrow_conflict"),
            ("fn f(a: byteVector) {}\nfn g() { v = vector()\nf(v) }", "type_mismatch"),
            ("fn f(a: vector) -> vector { return a }", "buffer_escape"),
            ("extern fn f(mut a: vector)", "extern_type"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(json.loads(self.invoke(source, "check", 1))["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
