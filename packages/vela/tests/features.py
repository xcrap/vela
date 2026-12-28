"""Language-level positive, negative and runtime coverage for Vela 0.2."""
from pathlib import Path
import json
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"


class Features(unittest.TestCase):
    def setUp(self):
        target = tempfile.TemporaryDirectory()
        self.addCleanup(target.cleanup)
        self.path = Path(target.name) / "main.vel"

    def run_source(self, program, status=0):
        self.path.write_text(textwrap.dedent(program), encoding="utf-8")
        p = subprocess.run([VELA, "run", self.path], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, status, p.stderr)
        return p.stdout if not status else p.stderr

    def reject(self, source, code):
        self.path.write_text(source)
        p = subprocess.run([VELA, "check", self.path, "--json"], capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 1, (p.stdout, p.stderr))
        diag = json.loads(p.stdout)
        self.assertEqual(diag["code"], code, diag)
        self.assertGreater(diag["line"], 0)

    def test_islands_project(self):
        result = subprocess.check_output([VELA, "run", ROOT / "examples/islands/main.vel"], text=True)
        self.assertEqual(result, "Pico rises to 2351 m\nDistinct bytes: 14\n")

    def test_text_semantics(self):
        out = self.run_source("""
            fn greet(place: string) -> string {
                return "Bem-vindo a " + place + "!"
            }
            fn main() {
                name = "São Miguel"
                print(greet(name))
                print(name.len)
                print(name[1])
                print(greet(name) == "Bem-vindo a São Miguel!")
                print("🌊" != "🌊")
                print(contains(name, "ã"))
                print(contains("", ""))
                print(contains("", "x"))
                print(contains(name, "longer than the haystack"))
                print("100% %s " + text(0))
                sum = 0
                for b in name { sum = sum + b }
                print(sum)
            }
        """)
        data = "São Miguel".encode()
        self.assertEqual(out, f"Bem-vindo a São Miguel!\n{len(data)}\n{data[1]}\ntrue\nfalse\ntrue\ntrue\nfalse\nfalse\n100% %s 0\n{sum(data)}\n")

    def test_wide_value_return(self):
        result = self.run_source("""
            struct Row {
                first: u64, name: string, a: u64, flag: bool
                b: u64, c: u64, last: string, count: u64
            }
            fn create(n: u64) -> Row {
                return Row(n, "n" + text(n), 3, true, 5, 6, "end " + text(n), 8)
            }
            fn update(source: Row) -> Row {
                value = source
                value.name = value.last + value.name
                value.count = value.first + value.a + value.b + value.c + value.count
                return value
            }
            fn main() {
                row = create(11)
                final = update(row)
                print(row.name)
                print(final.name)
                print(final.count)
                print(final.flag)
                print(final.last)
            }
        """)
        self.assertEqual(result, "n11\nend 11n11\n33\ntrue\nend 11\n")

    def test_stack_arguments_and_nested_calls(self):
        actual = self.run_source("""
            struct Query { a: string, b: string, c: string, d: string, e: string, f: string }
            fn where(q: Query, key: string, op: string, value: string) -> string {
                return q.a + key + op + value
            }
            fn nested(n: u64, q: Query, other: Query, mut buf: u8[], x: f64) -> u64 {
                if n != 0 { return nested(n-1, other, q, mut buf, x + 1.0) }
                buf[1] = buf.len
                print(where(q, other.b, "=", text(buf[1])))
                return u64(x)
            }
            fn main() {
                q = Query("WHERE ", "", "", "", "", "")
                other = Query("", "id" + text(7), "", "", "", "")
                data = [1,2,3]
                print(nested(4, q, other, mut data, 2.0))
                print(data[1])
                print(other.b)
            }
        """)
        self.assertEqual(actual, "WHERE id7=3\n6\n3\nid7\n")

    def test_stack_arguments_with_leaf_spills(self):
        params = ", ".join(f"x{i}: u64" for i in range(32))
        args = ", ".join(f"seed + {i}" for i in range(32))
        terms = " + ".join(f"x{i} * {i}" for i in range(32))
        actual = self.run_source(f"""
            fn total({params}) -> u64 {{
                result = {terms}
                return result
            }}
            fn main() {{
                temp = arg(1)
                seed = temp.len
                print(total({args}))
            }}
        """)
        self.assertEqual(actual, f"{sum(i*i for i in range(32))}\n")

    def test_dynamic_heap(self):
        result = self.run_source("""
            fn mark(mut buf: u8[]) {
                buf[0] = 9
                buf[buf.len - 1] = 3
            }
            fn main() {
                size = 200_000
                data = heap(size)
                size = 1
                print(data.len)
                print(data[100_000])
                mark(mut data)
                copy = move data
                print(copy[0] + copy[copy.len - 1])
                empty = heap(0)
                print(empty.len)
            }
        """)
        self.assertEqual(result, "200000\n0\n12\n0\n")

    def test_runtime_traps(self):
        for fault, message in [
            ('s = "Pico"\nprint(s[4])', "byte index out of bounds"),
            ('buf = heap(0)\nbuf[0] = 0', "byte index out of bounds"),
            ('n = 0 - 1\nbuf = heap(n)', "buffer is too large"),
            ('buf = heap(1)\nn = 256\nbuf[0] = n', "byte exceeds 255"),
        ]:
            with self.subTest(fault=fault):
                self.assertIn(message, self.run_source("fn main() {\n" + fault + "\n}", 70))

    def test_invalid_programs(self):
        for code, source in [
            ("type_mismatch", 'fn f() { print("X" + 1) }'),
            ("type_mismatch", 'fn f() { b = heap("a") }'),
            ("type_mismatch", 'fn f() { print(contains(3, "r")) }'),
            ("type_mismatch", 'fn f() -> string { return true }'),
            ("type_mismatch", 'struct P { x: u64 }\nfn f() { p = P("a") }'),
            ("type_mismatch", 'struct P { x: u64 }\nfn f() { p = P(1)\np.x = false }'),
            ("arity", 'struct P { x: u64 }\nfn f() { p = P(1,2) }'),
            ("unknown_field", 'struct P { x: u64 }\nfn f() { p = P(1)\nprint(p.y) }'),
            ("field_type", 'struct P { storage: u8[] }'),
            ("field_limit", 'struct Empty {}'),
            ("duplicate_field", 'struct P { x: u64, x: bool }'),
            ("reserved_field", 'struct P { len: u64 }'),
            ("duplicate", 'struct P { x: u64 }\nfn P() {}'),
            ("unknown_type", 'fn f(p: Missing) {}'),
            ("read_only", 'struct P { x: u64 }\nfn f(p: P) { p.x = 3 }'),
            ("read_only", 'fn f(s: string) { for mut b in s { b = 1 } }'),
            ("read_only", 'fn f() { s = "x"\nfor b in s { s = "y" } }'),
            ("use_after_move", 'fn f() { p = heap(7)\nq = move p\nprint(p.len) }'),
            ("buffer_copy", 'fn f() { p = heap(7)\nq = p }'),
            ("parameter_limit", 'fn f(' + ','.join(f'p{i}: u64' for i in range(2049)) + ') {}'),
        ]:
            with self.subTest(source=source):
                self.reject(source, code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
