"""Loop ownership checks in the standalone Vela compiler."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


class Iteration(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name)

    def reject(self, source, code):
        path = self.work / "invalid.vel"
        before, after = source.split("@")
        path.write_text(before + after)
        result = subprocess.run([ROOT / "vela", "check", path, "--self-hosted", "--json"],
                                cwd=ROOT, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(result.stdout, result.stderr)
        error = json.loads(result.stdout)
        self.assertEqual(error["code"], code)
        self.assertEqual(error["line"], before.count("\n") + 1)
        self.assertEqual(error["column"], len(before.rsplit("\n", 1)[-1]) + 1)

    def test_exclusive_source_hidden_through_nested_control_flow(self):
        for value in ("[1]", "heap(2)", "array(1)", "floats(1)", "vector()", "byteVector()"):
            with self.subTest(value=value):
                self.reject(f"""fn main() {{
    data = {value}
    for mut item in data {{
        if true {{ print(@data[0]) }}
    }}
}}""", "borrow_conflict")
        for body in ("read(@data)", "read(view(@data, 0, 1))", "for x in @data {}",
                     "while true { print(@data.len) }", "edit(mut @data)", "@data[0] = 3"):
            with self.subTest(body=body):
                self.reject("""fn read(b: u8[]) {}
fn edit(mut b: u8[]) {}
fn main() {
    data = heap(1)
    for mut item in data { """ + body + " }\n}", "borrow_conflict")

    def test_shared_source_and_element_are_read_only(self):
        for prefix, value in (("", '"Pico"'), ("buf = heap(2)\n", "freeze(buf)")):
            with self.subTest(value=value):
                self.reject(f"""fn main() {{
    {prefix}data = {value}
    for x in data {{
        for y in data {{ print(y) }}
        @data = {value}
    }}
}}""", "read_only")
        self.reject('fn main() { a = stringVector()\n@for mut s in a { s = "" } }', "read_only")
        self.reject('fn main() { a = heap(1)\nfor b in a { @b = 3 } }', "read_only")
        self.reject('fn f(a: vector) { @for mut x in a {} }', "read_only")
        self.reject('fn main() { a = heap(1)\nfor b in a { @for mut x in a {} } }', "read_only")

    def test_restore_after_loop_and_closure(self):
        path = self.work / "valid.vel"
        path.write_text("""
fn call(f: scoped fn() -> u64) -> u64 { return f() }
fn main() {
    data = [1, 2, 3]
    for mut x in data {
        x = x + call(fn[]() {
            data = [2]
            return data[0]
        })
        if x == 3 { continue }
        break
    }
    for a in data {
        for b in data {
            print(a + b + data[2])
            break
        }
        break
    }
    data[2] = 5
    print(data[2])
    s = "hello"
    for b in s {
        print(s.len)
        break
    }
    s = "ok"
    print(s)
}
""")
        run = subprocess.run([ROOT / "vela", "run", path, "--self-hosted"],
                             cwd=ROOT, capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, b"9\n5\n5\nok\n")

    def test_returned_vectors_and_literals(self):
        path = self.work / "sequences.vel"
        path.write_text("""
fn words() -> stringVector { return ["one", "two"] }
fn values(mut calls: vector) -> vector {
    push(mut calls, 1)
    v = vector()
    push(mut v, 300)
    other = move v
    return move other
}
fn bytesOut() -> byteVector {
    v = byteVector()
    push(mut v, "a")
    return move v
}
fn main() {
    for word in ["a", "b",] { print(word) }
    for word in words() { print(word) }
    for n in [0, 255] { print(n) }
    calls = vector()
    for n in values(mut calls) { print(n) }
    print(calls.len)
    data = bytesOut()
    push(mut data, 98)
    print(data[0])
    print(data[1])
}
""")
        run = subprocess.run([ROOT / "vela", "run", path, "--self-hosted"],
                             cwd=ROOT, capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, b"a\nb\none\ntwo\n0\n255\n300\n1\n97\n98\n")

    def test_vector_results_own_their_values(self):
        for kind, first, second in (("vector", "317", "21"), ("byteVector", "65", "97"),
                                    ("stringVector", '"oak"', '"fir"')):
            with self.subTest(kind=kind):
                path = self.work / "results.vel"
                path.write_text(f"""
fn saved(v: {kind}, ok: bool) -> Result<{kind}> {{
    if ok {{ return success(v) }}
    return failure("missing")
}}
fn relay(v: {kind}, ok: bool) -> Result<{kind}> {{
    x = saved(v, ok)?
    return success(x)
}}
fn main() {{
    v = {kind}()
    push(mut v, {first})
    a = relay(v, true)
    v[0] = {second}
    b = a.value
    b[0] = {second}
    c = a?
    print(c[0])
    for x in relay(v, true)? {{ print(x) }}
    missing = relay(v, false)
    print(missing.error)
    d = missing.value
    push(mut d, {first})
    print(missing.value.len)
}}
""")
                run = subprocess.run([ROOT / "vela", "run", path, "--self-hosted"],
                                     cwd=ROOT, capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout.splitlines(), [first.strip('"'), second.strip('"'), "missing", "0"])

    def test_sequence_ownership_and_byte_ranges(self):
        for kind in ("vector", "stringVector", "byteVector"):
            for value in ("v", "move v", "(v)"):
                with self.subTest(kind=kind, value=value):
                    path = self.work / "borrow.vel"
                    path.write_text(f"fn escape(mut v: {kind}) -> {kind} {{ return {value} }}")
                    result = subprocess.run([ROOT / "vela", "check", path, "--self-hosted", "--json"],
                                            cwd=ROOT, capture_output=True, timeout=60)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertFalse(json.loads(result.stdout)["ok"])
        self.reject('fn main() { items = ["a", @1] }', "type_mismatch")
        self.reject("fn main() { data = [1, @256] }", "invalid_constant")
        self.reject("const big = 300\nfn main() { data = [@big] }", "invalid_constant")
        self.reject("fn main() { v = vector()\nfor x in @(v) { push(mut v, 3) } }", "borrow_conflict")
        path = self.work / "dynamic.vel"
        path.write_text("fn main() { size = 256\ndata = [0, 1, size]\nprint(data[2]) }")
        run = subprocess.run([ROOT / "vela", "run", path, "--self-hosted"],
                             cwd=ROOT, capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 70, run.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
