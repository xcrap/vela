"""Scoped vector rows, checked appends and transfer of row ownership."""
import json
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA
from lifetimes import HARNESS


class Rows(NativeCase):
    def test_scoped_row_access(self):
        src = """
fn append(mut values: vector, n: u64) {
    push(mut values, n)
    for i in 0..n { push(mut values, n ^ (i * 0xfffffffffffffffe)) }
}
fn digest(values: vector, again: vector) -> u64 {
    sum = 0
    for v in values { sum = sum * 7 + v }
    return sum ^ again.len
}
fn init(mut table: vectors) {
    for i in 0..table.len { append(mut table[i], i * 19) }
}
fn main() {
    data = vectors(40)
    init(mut data)
    moved = move data
    for i in 0..moved.len {
        print(digest(moved[i], moved[i]))
        tmp = vector()
        swapRow(mut moved[i], mut tmp)
        print(tmp.len)
        print(digest(moved[i], moved[i]))
    }
    empty = vectors(0)
    print(empty.len)
}
"""
        out = self.run_cmd(self.build(src)).stdout
        expected = []
        mask = (1 << 64) - 1
        for n in range(0, 40 * 19, 19):
            h = n
            for i in range(n):
                h = (h * 7 + (n ^ (i * (mask - 1)))) & mask
            expected.extend([h ^ (n + 1), n + 1, 0])
        self.assertEqual(list(map(int, out.split())), expected + [0])
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        self.assertIn("bl _vx_vector_xor_range", asm)
        graph = json.loads(self.run_cmd(VELA, "map", "example.vel", "--json").stdout)
        main = next(symbol for symbol in graph["symbols"] if symbol["name"] == "main")
        self.assertTrue({"vectors", "swapRow"}.issubset(main["builtins"]))

    def test_byte_rows_and_cleanup(self):
        source = """
fn size(data: byteVector) -> u64 { return data.len }
fn trial(n: u64) {
    table = byteVectors(4)
    for i in 0..n {
        data = byteVector(i + 1)
        for k in 0..i { push(mut data, 128 + ((i + k) & 127)) }
        for j in 0..i {
            if data[j] != 128 + ((i + j) & 127) { fail("incorrect byte") }
        }
        swapRow(mut table[i & 3], mut data)
        if i >= 4 && data.len != i - 4 { fail("wrong owner") }
        if i + 1 == n {
            print(size(table[i & 3]))
            return
        }
    }
}
"""
        (self.base / "trial.vel").write_text(source)
        asm = self.run_cmd(VELA, "asm", "trial.vel").stdout
        self.assertIn("bl _vx_vector_byte_range", asm)
        for name in ("malloc", "calloc", "free"):
            asm = re.sub(rf"\b_{name}\b", "_track_" + name, asm)
        (self.base / "trial.s").write_text(asm)
        # Empty vector payloads are NULL and may be passed to free().
        harness = HARNESS.replace("void track_free(void *ptr) {",
                                  "void track_free(void *ptr) { if (!ptr) return;")
        (self.base / "guard.c").write_text(harness)
        self.run_cmd("clang", "guard.c", "trial.s", "-o", "trial")
        result = self.run_cmd("./trial", "160", "0")
        self.assertEqual(result.stdout, "159\n")
        # byteVector(1) grows to 8. Its discarded block services byteVector(8).
        self.assertEqual(json.loads(result.stderr)["malloc"], 159)
        fixed = source.replace("byteVector(i + 1)", "byteVector(200)")
        (self.base / "trial.vel").write_text(fixed)
        asm = self.run_cmd(VELA, "asm", "trial.vel").stdout
        for name in ("malloc", "calloc", "free"):
            asm = re.sub(rf"\b_{name}\b", "_track_" + name, asm)
        (self.base / "trial.s").write_text(asm)
        self.run_cmd("clang", "guard.c", "trial.s", "-o", "trial")
        result = self.run_cmd("./trial", "160", "0")
        # Four live rows plus one fresh replacement. All five are released.
        self.assertEqual(json.loads(result.stderr)["malloc"], 5)

    def test_scaled_ranges_with_prefix_and_wrap(self):
        exe = self.build("""
fn fill(mut words: vector, mut data: byteVector, seed: u64, step: u64, n: u64) {
    for k in 7..n { push(mut words, seed ^ (k * step)) }
    for k in 7..n { push(mut data, 51 + ((seed + k) & 204)) }
}
fn main() {
    a = vector()
    b = byteVector()
    push(mut a, 555)
    push(mut b, 13)
    for n in 0..79 { fill(mut a, mut b, 0xffffffffffffffff - n, 0xfffffffffffffffd, n) }
    for item in a { print(item) }
    for item in b { print(item) }
}
""")
        pairs = [(n, k) for n in range(79) for k in range(7, n)]
        mask = 2**64 - 1
        words = [(mask - n) ^ ((k * -3) & mask) for n, k in pairs]
        data = [51 + ((mask - n + k) & 204) for n, k in pairs]
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), [555, *words, 13, *data])

    def test_row_diagnostics(self):
        path = self.base / "bad.vel"
        helpers = """
fn take(mut data: vector) {}
fn two(mut one: vector, other: vector) {}
"""
        for body, code in [
            ("fn bad(r: vectors) { take(mut r[0]) }", "read_only"),
            ("fn bad(mut r: vectors) { two(mut r[0], r[1]) }", "borrow_conflict"),
            ("fn bad(mut r: byteVectors) { take(mut r[0]) }", "type_mismatch"),
            ("fn bad(r: vectors) { copy = r[0] }", "buffer_copy"),
            ("fn bad() { r = vectors(1)\nnext = move r\nprint(r.len) }", "use_after_move"),
            ("fn bad() -> vectors { r = vectors(1)\nreturn r }", "buffer_escape"),
            ("fn bad() { r = vectors(1)\nv = vector()\nswapRow(mut r[0], v) }", "borrow_mode"),
            ("fn bad() { r = vectors(1)\nv = byteVector()\nswapRow(mut r[0], mut v) }", "type_mismatch"),
        ]:
            path.write_text(helpers + body)
            result = self.run_cmd(VELA, "check", path, "--json", status=1)
            self.assertEqual(json.loads(result.stdout)["code"], code, result.stdout)

    def test_bad_ranges_and_fallback(self):
        for body, message in [
            ("r = vectors(0)\ntake(r[0])", "row index out of bounds"),
            ("r = vectors(1)\ntake(r[0xffffffffffffffff])", "row index out of bounds"),
            ("r = vectors(0xffffffffffffffff)", "allocation failed"),
            ("b = byteVector()\nfor i in 0..5 { push(mut b, 253 + (i & 3)) }", "byte exceeds 255"),
        ]:
            exe = self.build("fn take(row: vector) {} fn main() { " + body + " }")
            self.assertIn(message, self.run_cmd(exe, status=70).stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
