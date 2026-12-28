"""Black-box language tests. Run with python3 packages/vela/tests/language.py."""

import json
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest


VELA = Path(__file__).resolve().parents[3] / "vela"


class Language(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Vela tests ")
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.src = self.cwd / "São Miguel.vel"

    def invoke(self, *args, success=True):
        result = subprocess.run(
            list(map(str, args)), cwd=self.cwd, capture_output=True,
            encoding="utf-8", timeout=30,
        )
        self.assertEqual(
            result.returncode == 0, success,
            f"{result.args} exited {result.returncode}\n{result.stdout}{result.stderr}",
        )
        return result

    def program(self, source, expected):
        self.src.write_text(textwrap.dedent(source), encoding="utf-8")
        result = self.invoke(VELA, "run", self.src)
        self.assertEqual(result.stdout, expected)

    def rejected(self, source, code):
        self.src.write_text(textwrap.dedent(source), encoding="utf-8")
        result = self.invoke(VELA, "check", self.src, "--json", success=False)
        error = json.loads(result.stdout or result.stderr)
        self.assertEqual(error["code"], code, error)

    def test_driver(self):
        asm = self.cwd / "my library.s"
        exe = self.cwd / "my program"
        library = "fn triple(x: u64) -> u64 { return 3 * x }\n"
        self.src.write_text(library, encoding="utf-8")
        self.invoke(VELA, "check", self.src)
        self.invoke(VELA, "asm", self.src, "-o", asm)
        self.assertIn("_triple:", asm.read_text(encoding="utf-8"))
        self.invoke(VELA, "build", self.src, "-o", exe, success=False)
        self.assertFalse(exe.exists())
        self.src.write_text(library + "fn main() { print(triple(14)) }", encoding="utf-8")
        self.invoke(VELA, "build", self.src, "-o", exe)
        self.src.unlink()
        self.assertEqual(self.invoke(exe).stdout, "42\n")

    def test_protect_output_files(self):
        self.src.write_text("fn main() { print(7) }", encoding="utf-8")
        default = self.src.with_suffix("")
        default.write_text("#!/bin/sh\n", encoding="utf-8")
        self.invoke(VELA, "build", self.src, success=False)
        self.assertEqual(default.read_text(), "#!/bin/sh\n")
        alternate = self.cwd / "alias"
        alternate.symlink_to(self.src)
        for out in (self.src, alternate):
            self.invoke(VELA, "asm", self.src, "-o", out, success=False)
        self.assertEqual(self.src.read_text(), "fn main() { print(7) }")
        exe = self.cwd / "standalone"
        self.invoke(VELA, "build", self.src, "-o", exe)
        self.src.write_text("fn main() { print(8) }")
        self.invoke(VELA, "build", self.src, "-o", exe)
        self.assertEqual(self.invoke(exe).stdout, "8\n")

    def test_long_branches(self):
        # Force far-branch mode, exercising both the guard and loop edges.
        code = "x = x + 1\n" * 4100
        self.program("fn main() {\nx = 0\nfor i in 0..2 {\n" + code +
                     "data = [i]\nprint(data[0])\n}\nprint(x)\n}", "0\n1\n8200\n")

    def test_strings_and_comments(self):
        self.program(r'''
            // The percent sign in a literal must stay literal.
            fn main() {
                print("Olá // Vela! 100% %s 🌊") // São Miguel
                print("A\t\"B\"\\C\nD")
                print("")
            }
        ''', 'Olá // Vela! 100% %s 🌊\nA\t"B"\\C\nD\n\n')

    def test_unsigned_values_and_booleans(self):
        self.program("""
            fn show(n: u64, bits: u64) {
                print(n)
                print(n > 5 && n >= 0Xffff_ffff_ffff_ffff)
                print((n < 5) == false)
                print(n + 1)
                print(0 - n)
                print(~n)
                print(n >> bits)
                print(1 << (bits + 1))
                print(n / 10)
                print(n % 10)
                print(2 + 3 * 5 << 1)
            }
            fn main() { show(18_446_744_073_709_551_615, 63) }
        """, "18446744073709551615\ntrue\ntrue\n0\n1\n0\n1\n1\n1844674407370955161\n5\n34\n")

    def test_boolean_evaluation(self):
        self.program("""
            fn log(b: bool) -> bool {
                print("called")
                return b
            }
            fn safe(x: u64) -> bool { return x != 0 && 12 / x > 1 }
            fn main() {
                print(safe(0))
                print(safe(3))
                print(true || log(false))
                print(false && log(true))
                print(false || log(true))
                print(true && !log(true))
            }
        """, "false\ntrue\ntrue\nfalse\ncalled\ntrue\ncalled\nfalse\n")

    def test_ranges_snapshot_bounds(self):
        self.program("""
            fn sum(a: u64, b: u64) -> u64 {
                start = a
                stop = b
                total = 0
                for i in start..stop {
                    total = total + i
                    start = 10
                    stop = 1
                }
                return total
            }
            fn main() {
                print(sum(2, 6))
                print(sum(3, 3))
                print(sum(10, 1))
                count = 0
                end = 5
                for unused in 2..end {
                    end = 0
                    count = count + 1
                }
                print(count)
                for k in 4..1 { print("unreachable") }
            }
        """, "14\n0\n0\n3\n")

    def test_scopes_and_returns(self):
        self.program("""
            fn main() {
                print(firstLarge(0))
                print(firstLarge(8))
                print(factorial(10))
                x = 81
                y = 63
                while y != 0 {
                    r = x % y
                    x = y
                    y = r
                }
                r = true
                print(x)
                print(r)
            }
            fn firstLarge(n: u64) -> u64 {
                for i in 0..n {
                    if i > 2 { return i }
                }
                return 99
            }
            fn factorial(n: u64) -> u64 {
                if n == 0 { return 1 } else { return n * factorial(n - 1) }
            }
        """, "99\n3\n3628800\n9\ntrue\n")

    def test_nested_calls_and_eight_argument_words(self):
        self.program("""
            fn inc(x: u64) -> u64 { return x + 1 }
            fn combine(a: u64, b: u64, c: u64, d: u64,
                       e: u64, f: u64, g: u64, h: u64) -> u64 {
                return a * 10000000 + b * 1000000 + c * 100000 + d * 10000 +
                       e * 1000 + f * 100 + g * 10 + h
            }
            fn fill(a: u8[], x: u64, b: u8[], y: u64, mut c: u8[]) {
                c[0] = a[x] + b[y]
                c[1] = a.len + b.len + c.len
            }
            fn main() {
                print(combine(inc(0), inc(1), inc(inc(1)), inc(3),
                              inc(4), inc(5), inc(6), inc(7)))
                a = [40, 4, 17]
                c = bytes(2)
                fill(a, inc(0), a, inc(inc(0)), mut c)
                print(c[0])
                print(c[1])
            }
        """, "12345678\n21\n8\n")

    def test_mutable_byte_loop_and_zero_fill(self):
        self.program("""
            fn invert(mut pixels: u8[]) -> void {
                for mut pixel in pixels { pixel = 255 - pixel }
            }
            fn main() {
                data = [0, 0x7f, 255]
                invert(mut data)
                data[1] = data[1] + 1
                for value in data { print(value) }
                empty = []
                invert(mut empty)
                print(empty.len)
                byteset = bytes(8_193)
                print(byteset[8192])
                byteset[8192] = 123
                print(byteset[8192])
                print(data[1])
            }
        """, "255\n129\n0\n0\n0\n123\n129\n")

    def test_register_spills_survive_calls(self):
        # Live values come from separate calls and each has a different expected value.
        inputs = range(1, 29)
        body = [f"v{i} = square({i})" for i in inputs]
        body += ['print("start")', "print(square(99))"]
        body += [f"print(v{i})" for i in reversed(inputs)]
        source = "fn square(x: u64) -> u64 { return x * x }\nfn main() {\n"
        source += "\n".join(body) + "\n}"
        expected = "start\n9801\n" + "".join(f"{i * i}\n" for i in reversed(inputs))
        self.program(source, expected)

    def test_runtime_checks(self):
        # Use a function parameter to force a dynamic guard. Require a successful
        # build before running so a compile-time error cannot pass a trap test.
        cases = [
            ("print(data[n])", 2, "byte index out of bounds"),
            ("data[n] = 1", 2, "byte index out of bounds"),
            ("data[0] = n", 256, "byte exceeds 255"),
            ("extra = [n]", 256, "byte exceeds 255"),
            ("for mut b in data { b = n }", 256, "byte exceeds 255"),
            ("print(8 / n)", 0, "division by zero"),
            ("print(8 % n)", 0, "division by zero"),
        ]
        for idx, (stmt, n, message) in enumerate(cases):
            with self.subTest(stmt=stmt):
                source = f"fn f(n: u64) {{\ndata = [1, 2]\n{stmt}\n}}\nfn main() {{ f({n}) }}"
                self.src.write_text(source, encoding="utf-8")
                exe = self.cwd / f"guard{idx}"
                self.invoke(VELA, "build", self.src, "-o", exe)
                result = self.invoke(exe, success=False)
                self.assertGreater(result.returncode, 0, "a signal bypassed the guard")
                self.assertIn(message, result.stderr)

    def test_type_and_scope_errors(self):
        cases = [
            ("fn _mh_execute_header() {}", "reserved"),
            ("fn f() { x = 1\nx = false }", "type_mismatch"),
            ("fn f() { if 1 {} }", "type_mismatch"),
            ("fn f() -> bool { return 0 }", "type_mismatch"),
            ("fn f() -> u64 { if true { return 1 } }", "missing_return"),
            ("fn f() { return\nprint(0) }", "unreachable"),
            ("fn f() { if true { a = 1 }\nprint(a) }", "unknown_name"),
            ("fn f() { for i in 0..1 {}\nprint(i) }", "unknown_name"),
            ("fn f() { for i in 0..1 { i = 3 } }", "read_only"),
            ("fn f() { i = 0\nfor i in 0..1 {} }", "shadow"),
            ("fn f(a: u64) { a = 1 }", "read_only"),
            ("fn f(a: u64) {}\nfn g() { f() }", "arity"),
            ("fn f() { a = 18446744073709551616 }", "integer_overflow"),
            ("fn f() { a = 1 / 0 }", "invalid_constant"),
            ("fn f() { a = [256] }", "invalid_constant"),
            ("fn f() { a = [1]\nprint(a[1]) }", "invalid_constant"),
            ("fn f() { a = bytes(16_385) }", "buffer_limit"),
        ]
        for source, code in cases:
            with self.subTest(source=source):
                self.rejected(source, code)

    def test_zero_copy_moves(self):
        self.program("""
            fn main() {
                raw = [12, 72]
                pixels = move raw
                pixels[0] = 91
                done = move pixels
                print(done[0])
                print(done[1])
            }
        """, "91\n72\n")
        for stmt in ["print(raw[0])", "raw[0] = 1", "other = move raw", "print(raw.len)"]:
            with self.subTest(stmt=stmt):
                self.rejected("fn main() {\nraw = [1]\np = move raw\n" + stmt + "\n}", "use_after_move")
        self.rejected("fn f(mut p: u8[]) { q = move p }", "move_scope")
        self.rejected("fn main() {\np = [1]\nif true { q = move p }\n}", "move_scope")

    def test_borrow_errors(self):
        cases = [
            ("fn change(mut a: u8[], b: u8[]) {}", "change(mut p, p)", "borrow_conflict"),
            ("fn change(a: u8[], mut b: u8[]) {}", "change(p, mut p)", "borrow_conflict"),
            ("fn change(mut a: u8[], mut b: u8[]) {}", "change(mut p, mut p)", "borrow_conflict"),
            ("fn change(mut a: u8[]) {}", "change(p)", "borrow_mode"),
            ("fn read(a: u8[]) {}", "read(mut p)", "borrow_mode"),
            ("fn write_read_only(a: u8[]) { a[0] = 1 }", "", "read_only"),
            ("fn bad(a: u8[]) -> u8[] { return a }", "", "buffer_escape"),
            ("", "q = p", "buffer_copy"),
            ("", "for mut v in p { print(p[0]) }", "borrow_conflict"),
            ("", "for v in p { p[0] = 2 }", "read_only"),
            ("", "for v in p { v = 2 }", "read_only"),
        ]
        for helper, stmt, code in cases:
            with self.subTest(helper=helper, stmt=stmt):
                self.rejected(helper + "\nfn main() {\np = [1]\n" + stmt + "\n}", code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
