"""Checked f64[] buffers: element types, ownership, bounds and cleanup."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA
from lifetimes import guarded_executable


PROGRAM = """
fn total(data: f64[]) -> f64 {
    sum = 0.0
    for x in data { sum = sum + x }
    return sum
}

fn scale(mut data: f64[], k: f64) {
    for mut x in data { x = x * k }
}

fn ramp(n: u64) -> f64[] {
    data = floats(n)
    for i in 0..n { data[i] = f64(i) + 0.5 }
    return move data
}
"""


class FloatBuffers(NativeCase):
    def test_reads_writes_loans_and_moves(self):
        exe = self.build(PROGRAM + """
fn main() {
    data = ramp(4)
    scale(mut data, 2.0)
    print(total(data))
    print(data.len)
    print(data[3])
    owned = move data
    owned[0] = -1.25
    print(owned[0])
    print(floatBits(owned[1]))
    zero = floats(3)
    print(floatBits(zero[2]))
    empty = floats(0)
    print(empty.len)
    print(total(empty))
}
""")
        self.assertEqual(
            self.run_cmd(exe).stdout,
            "16\n4\n7\n-1.25\n4613937818241073152\n0\n0\n0\n",
        )

    def test_bounds_and_size_checks(self):
        cases = {
            "read": "d = floats(n)\n    print(d[n])",
            "write": "d = floats(n)\n    d[n] = 1.0",
            "empty": "d = floats(0)\n    print(d[n - n])",
            # The element count times eight would wrap a 64-bit size.
            "huge": "d = floats(0x2000000000000000 + n)\n    print(d.len)",
        }
        for name, body in cases.items():
            with self.subTest(name):
                exe = self.build(f"fn main() {{\n    a = arg(1)\n    n = a.len\n    {body}\n}}\n")
                p = self.run_cmd(exe, "abc", status=70)
                self.assertRegex(p.stderr, "out of bounds|too large")

    def test_type_and_ownership_errors(self):
        cases = {
            "d = floats(2)\nd[0] = 3": "type_mismatch",
            "d = floats(2)\nx = d[0] + 1\nprint(x)": "type_mismatch",
            "d = floats(2)\nfor mut x in d { x = 2 }": "type_mismatch",
            "w = array(2)\nprint(total(w))": "type_mismatch",
            "d = floats(2)\nb = freeze(d)\nprint(b.len)": "type_mismatch",
            "d = floats(2)\nsort(mut d)": "type_mismatch",
            "d = floats(2)\ne = move d\nprint(d[0])": "use_after_move",
            "d = floats(2)\ne = d": "buffer_copy",
            "d = floats(2)\nscale(d, 2.0)": "borrow_mode",
            "d = floats(2)\nd = floats(3)": "buffer_rebind",
        }
        for body, code in cases.items():
            with self.subTest(body):
                path = self.base / "bad.vel"
                path.write_text(PROGRAM + "fn main() {\n" + body + "\n}\n")
                data = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(data.stdout)["code"], code, data.stdout)
        path = self.base / "bad.vel"
        path.write_text("fn f(d: f64[]) { d[0] = 1.0 }\nfn main() { d = floats(2)\nf(d) }\n")
        data = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
        self.assertEqual(json.loads(data.stdout)["code"], "read_only")

    def test_every_exit_frees_once(self):
        (self.base / "trial.vel").write_text(PROGRAM + """
fn pick(n: u64) -> f64[] {
    a = ramp(n)
    if n == 2 { return floats(1) }
    b = move a
    return move b
}
fn trial(n: u64) {
    print("count " + text(n))
    for i in 0..n {
        d = pick(i)
        if d.len > 0 { print(d[d.len - 1]) }
    }
}
""")
        exe = guarded_executable(self.base)
        p = self.run_cmd(exe, "4", "0")
        self.assertEqual(p.stdout, "count 4\n0.5\n0\n2.5\n")
        self.assertEqual(json.loads(p.stderr)["calloc"], 4 + 1)
        symbols = json.loads(self.run_cmd(VELA, "map", "trial.vel", "--json").stdout)["symbols"]
        self.assertIn("fn pick(n: u64) -> f64[]", [s["signature"] for s in symbols])


if __name__ == "__main__":
    unittest.main()
