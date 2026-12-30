"""Exercise core type checking, argument passing, ownership and result lowering."""
import subprocess
import unittest

import test as bootstrap


class Lowering(bootstrap.Core):
    def reject_code(self, code, body, *modules):
        source = self.work / "invalid.vel"
        source.write_text(body)
        p = subprocess.run([*self.runner, self.core, "--inspect-json", source, *modules],
                           capture_output=True, timeout=30, cwd=self.work, env=self.env)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertRegex(p.stderr.decode(), rf"^issue \d+ {code} ")

    def test_numeric_view_shadowing(self):
        # The public bundle reserves this spelling. The core itself also
        # accepts user functions and types named view.
        for named in ("fn view(a: u32[], i: u64, n: u64) -> u64 { return 7 }",
                      "struct view { item: u64 }", "enum view { only }"):
            with self.subTest(named=named):
                self.reject_code("buffer_argument", named + """
fn read(a: u32[]) { print(a.len) }
fn main() { a = u32s(1)
    read(view(a, 0, 1))
}
""")
        self.assertEqual(self.run_body("""
fn view(n: u64) -> u64 { return n + 4 }
fn main() { print(view(1)) }
"""), b"5\n")

    def test_unused_results(self):
        module = self.work / "reader.vel"
        module.write_text('fn read() -> Result { return success("ok") }')
        self.reject_code("unused_result", 'import reader\nfn main() { reader.read() }', module)
        self.reject_code("unused_result", 'fn main() { success(1) }')
        self.reject_code("unused_result", '''
fn use(f: fn() -> Result<u64>) { f() }
fn main() {}
''')
        self.assertEqual(self.run_body('''
fn get() -> Result<u64> { return success(41) }
fn main() {
    get()?
    r = get()
    print(r.value + 1)
}
'''), b"42\n")

    def test_local_storage_limit(self):
        apply = "fn one(f: scoped fn() -> u64) -> u64 { return f() }\n"
        for body in [
            "b = bytes(16385)",
            "b = bytes(16384)\nc = [42]",
            "b = bytes(16361)\nv = vector()",
            "b = bytes(16377)\none(fn[x]() { return x })",
            "b = bytes(16376)\none(fn[x]() { return x })\nc = bytes(1)",
        ]:
            with self.subTest(body=body):
                self.reject_code("buffer_limit", apply + "fn trial(x: u64) {\n" + body + "\n}")
        self.reject_code("buffer_length", "fn trial(n: u64) { b = bytes(n) }")
        # A closure body has independent local storage. Captures occupy
        # aligned words in the caller, but capture-free closures use none.
        self.assertEqual(self.run_body(apply + '''
const room = 16376
fn main() {
    a = bytes(room)
    x = 7
    print(one(fn[x]() {
        b = bytes(16384)
        return x + b.len
    }))
    print(one(fn[]() { return 42 }))
    big = heap(16385)
    print(big.len + a.len)
}
'''), b"16391\n42\n32761\n")

    def run_body(self, body, status=0):
        source = self.work / "sample.vel"
        source.write_text(body)
        program = self.compile(self.core, source, "sample")
        return self.invoke(program, status=status)

    def test_enum_values_and_match(self):
        self.assertEqual(self.run_body("""
enum Color { Red, Green, Blue }
struct Pixel { value: Color }
fn read(n: u64) -> Result<Color> {
    if n >= Color.len { return failure("invalid") }
    return success(Color(n))
}
fn render(c: Color) -> string {
    match c {
        Green, Blue { return "cool" }
        Red { return "warm" }
    }
}
fn main() {
    p = Pixel(read(2)?)
    print(render(p.value))
    p.value = Color.Red
    print(p.value == Color.Red)
    match p.value {
        Blue { print(7) }
        else { print(8) }
    }
    bad = read(Color.len)
    print(u64(bad.value))
}
"""), b"cool\ntrue\n8\n0\n")
        self.run_body("enum E { A, B }\nfn main() { print(u64(E(2))) }", status=70)
        names = ", ".join(f"C{i}" for i in range(256))
        self.assertEqual(self.run_body(f"enum E {{ {names} }}\nfn main() {{ print(u64(E.C255)) }}"), b"255\n")

    def test_enum_errors(self):
        for body in [
            "match E.A { A {} }",
            "match E.A { A,A {}\nelse {} }",
            "match E.A { C {}\nelse {} }",
            "match E.A { A, B {}\nelse {} }",
            "match true { A {}\nelse {} }",
            "x = E.C", "x = E.A == F.A", "x = E.A + E.B", "x = E(false)", "x = E.A\nx = 0",
        ]:
            with self.subTest(body=body):
                file = self.work / "invalid.vel"
                file.write_text("enum E { A, B }\nenum F { A }\nfn main() { " + body + " }")
                self.invoke(self.core, "--syntax", file)
                self.invoke(self.core, file, status=1)

    def test_scoped_forwarding(self):
        self.assertEqual(self.run_body("""
fn identity(n: u64) -> u64 { return n }
fn apply(f: scoped fn(u64) -> u64, g: scoped fn(u64) -> u64, n: u64) -> u64 {
    return f(g(n))
}
fn again(f: scoped fn(u64) -> u64, n: u64) -> u64 {
    if n == 0 { return f(0) }
    return f(n) + again(f, n - 1)
}
fn forward(f: fn(u64) -> u64) -> u64 { return apply(f, identity, 101) }
fn echo(f: scoped fn() -> string) -> string { return f() }
fn main() {
    a = 3
    b = 8
    print(apply(fn[a](x) { return x * a }, fn[b](x) { return x + b }, 1))
    print(apply(identity, fn[](x) { return x }, 9))
    print(forward(identity))
    print(again(fn[b](n) { return b + n }, 4))
    total = 0
    for i in 0..100 { total = total + apply(identity, fn[i](x) { return x + i }, 1) }
    print(total)
    s = "São " + "Miguel"
    message = echo(fn[s]() { return s })
    s = "changed"
    print(message)
}
"""), "27\n9\n101\n50\n5050\nSão Miguel\n".encode())

    def test_scoped_loans_and_stack(self):
        params = ", ".join(["u64"] * 16)
        args = ", ".join(str(i) for i in range(16))
        names = ", ".join(f"x{i}" for i in range(16))
        self.assertEqual(self.run_body(f"""
fn call(f: scoped fn({params}) -> u64) -> u64 {{ return f({args}) }}
fn apply(mut data: u8[], f: scoped fn(mut u8[]) -> u8[]) -> u8[] {{
    return f(mut data)
}}
fn main() {{
    data = [1]
    add = 41
    reply = apply(mut data, fn[add](mut buf) {{
        buf[0] = buf[0] + add
        new = heap(1)
        new[0] = buf[0] + 1
        return move new
    }})
    print(data[0])
    print(reply[0])
    print(call(fn[add]({names}) {{ return add + x0 + x1 + x14 + x15 }}))
}}
"""), b"42\n43\n71\n")

    def test_invalid_closures(self):
        prefix = """
fn one(handler: scoped fn(u64) -> u64) -> u64 { return handler(1) }
fn borrow(mut buf: u8[], f: scoped fn(mut u8[])) { f(mut buf) }
fn staticHandler(f: fn(u64) -> u64) {}
"""
        for body in [
            "fn f(x: u64) { one(fn[](a) { return a + x }) }",
            "fn f(x: u64) { one(fn[x](a) { x = 1\nreturn x }) }",
            "fn f(x: u64) { one(fn[x,x](a) { return a }) }",
            "fn f(x: u64) { one(fn[x](x) { return x }) }",
            "fn f() { one(fn[](a,b) { return a }) }",
            "fn f() { one(fn[](a) { return true }) }",
            "fn f() { one(fn[](a) {}) }",
            "fn f() { local = fn[]() {} }",
            "fn f() { staticHandler(fn[](x) { return x }) }",
            "fn f(g: scoped fn(u64) -> u64) { staticHandler(g) }",
            "fn f(g: scoped fn(u64) -> u64) { one(fn[g](x) { return x }) }",
            "fn f(buf: u8[]) { one(fn[buf](x) { return x }) }",
            "fn f(mut b: u8[]) { borrow(mut b, fn[](input) {}) }",
            "fn f() { one(fn[](x){return one(fn[](y){return y})}) }",
        ]:
            with self.subTest(body=body):
                file = self.work / "invalid.vel"
                file.write_text(prefix + body + "\nfn main() {}")
                # The production syntax parser rejects nested closure literals early.
                self.invoke(self.core, file, status=1)

    def test_owned_return_boundary(self):
        self.assertEqual(self.run_body("""
fn make() -> u8[] { return heap(2) }
fn forward(f: fn() -> u8[]) -> u8[] { return f() }
fn main() {
    b = forward(make)
    print(b.len)
}
"""), b"2\n")
        for code in [
            "b = [1]\nreturn move b", "b = bytes(4)\nreturn move b",
            "b = bytes(4)\nc = move b\nreturn move c", "return bytes(4)",
            "b = heap(1)\nreturn b", "return p", "return (p)", "return move p",
            "b = heap(1)\nfor x in b { return move b }\nreturn move b",
        ]:
            with self.subTest(code=code):
                file = self.work / "invalid.vel"
                file.write_text("fn make(mut p: u8[]) -> u8[] { " + code + " }\nfn main() {}")
                self.invoke(self.core, file, status=1)

    def test_float_literals_and_loans(self):
        self.assertEqual(self.run_body("""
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
fn main() {
    d = ramp(4)
    scale(mut d, 2.0)
    print(total(d) == 1.6e1)
    print(d[3] == 7.0)
    a = move d
    a[0] = -1.25
    print(-a[0] == 1.25)
    print(floatBits(-0.0))
    print(floatBits(4.940_656e-324))
    print(0x1e + 2)
    print(1.0E+03 > 9.99e2)
    empty = floats(0)
    print(total(empty) == 0.0)
}
"""), b"true\ntrue\ntrue\n9223372036854775808\n1\n32\ntrue\ntrue\n")
        self.run_body("fn main() { d = floats(2)\nprint(floatBits(d[2])) }", status=70)

    def test_float_errors(self):
        for body in ["d[0] = 3", "x = d[0] + 1", "for mut x in d { x = 2 }",
                     "b = freeze(d)", "sort(mut d)", "other = d", "d = floats(3)",
                     "f = 1e309", "f = 4e+", "f = 2.1e_1", "n = 0xABC_G", "n = 2_"]:
            with self.subTest(body=body):
                file = self.work / "invalid.vel"
                file.write_text("fn main() { d = floats(2)\n" + body + " }")
                self.invoke(self.core, file, status=1)

    def test_nested_value_updates(self):
        self.assertEqual(self.run_body("""
struct Point { x: i64, y: i64 }
struct Box { id: u64, point: Point, name: string }
fn shift(b: Box) -> Box {
    c = b
    c.point.x = c.point.x + 10
    return c
}
fn checked(b: Box, n: u64) -> Result<Box> {
    if n == 1 { return success(b) }
    else if n == 2 { return success(shift(b)) }
    else { return failure("unknown") }
}
fn main() {
    b = Box(7, Point(1, -2), "lid")
    p = b.point
    b.point.y = 5
    c = shift(b)
    print(u64(p.y))
    print(u64(b.point.y))
    print(u64(c.point.x))
    print(u64(b.point.x))
    print(c.name)
    c.point = Point(3, 4)
    print(u64(c.point.x + c.point.y))
    failed = checked(b, 3)
    empty = failed.value
    print(u64(empty.point.x))
    print(empty.id)
    print(empty.name)
}
"""), b"18446744073709551614\n5\n11\n1\nlid\n7\n0\n0\n\n")

    def test_nested_boundaries(self):
        self.assertEqual(self.run_body("""
struct A { x: u64, y: u64, z: u64 }
struct B { a: A, b: A, c: A }
fn main() {
    item = B(A(1, 2, 3), A(4, 5, 6), A(7, 8, 9))
    print(item.c.z)
}
"""), b"9\n")
        # Eleven three-word records exceed the flattened 32-word limit.
        fields = ", ".join(f"r{i}: A" for i in range(11))
        for body in [
            "struct A { textField: string }\nstruct B { a: A }",
            "struct A { data: Blob }\nstruct B { a: A }",
            "struct A { x: u64 }\nstruct B { a: A }\nstruct C { b: B }",
            "struct A { x: u64, y: u64, z: u64 }\nstruct B { " + fields + " }",
            "struct A { x: u64 }\nstruct B { a: A }\nfn f(b: B) { b.a.x = 2 }",
            "struct A { x: u64 }\nstruct B { a: A }\nfn f() { b = B(A(1))\nb.a.x = false }",
            "fn f(b: bool) -> u64 { if b { return 1 } }",
            "fn f(b: bool) -> u64 { if b { return 1 } else { return 2 }\nreturn 3 }",
        ]:
            with self.subTest(body=body):
                file = self.work / "invalid.vel"
                file.write_text(body + "\nfn main() {}")
                self.invoke(self.core, file, status=1)

    def test_typed_results(self):
        output = self.run_body("""
struct Reply {
    name: string, binary: Blob, x: u64, y: u64, active: bool,
    z: u64, code: u64, next: string, last: string
}
fn number(valid: bool) -> Result<u64> {
    if !valid { return failure("missing") }
    return success(41)
}
fn finish(n: u64, plus: u64) -> Result<Reply> {
    data = [1, 2]
    return success(Reply("Pico", freeze(data), 0, 0, true, 0, n + plus, "", "ok"))
}
fn relay(ok: bool) -> Result<Reply> { return finish(1, number(ok)?) }
fn main() {
    a = relay(false)
    print(a.ok)
    print(a.error)
    bad = a.value
    name = bad.name
    binary = bad.binary
    last = bad.last
    print(name.len + binary.len + bad.code + last.len)
    print(bad.active)
    good = relay(true)?
    print(good.code)
    print(good.last)
    ok = good.binary
    print(ok.len)
    split = slice("São", 0, 2)
    print(split.ok)
}
""")
        self.assertEqual(output, b"false\nmissing\n0\nfalse\n42\nok\n2\nfalse\n")

    def test_views_and_aliasing(self):
        output = self.run_body("""
fn sum(data: u8[]) -> u64 {
    total = 0
    for b in data { total = total + b }
    return total + data.len + data[0]
}
fn main() {
    raw = [0, 65, 66, 67, 68]
    data = snapshot(raw, 1, 3)?
    raw[1] = 0
    copy = thaw(data)
    print(sum(view(data, 1, 2)))
    print(copyBytes(mut copy, 1, view(data, 0, 2), 0, 2))
    print(scan_asText(copy)?)
    print(freeze(copy) != data)
    v = byteVector(1)
    push(mut v, 4)
    push(mut v, 5)
    v[1] = 6
    print(v[0] + v[1])
}
""")
        self.assertEqual(output, b"201\ntrue\nAAB\ntrue\n10\n")

    def test_wide_callback_and_stack(self):
        names = [f"n{i}" for i in range(31)]
        decl = ", ".join(f"{n}: u64" for n in names)
        args = ", ".join(str(i) for i in range(31))
        self.assertEqual(self.run_body(f"""
fn increase(n: u64) -> u64 {{ return n + 1 }}
fn wide({decl}, cb: fn(u64) -> u64) -> u64 {{
    return cb(n0 + n1 + n12 + n29 + n30)
}}
fn apply(f: fn(u64) -> u64) -> u64 {{ return wide({args}, f) }}
fn main() {{ print(100 + apply(increase)) }}
"""), b"173\n")

    def test_ownership_iteration_and_maps(self):
        output = self.run_body("""
fn main() {
    a = [1, 2, 3]
    for mut n in a {
        n = n + 4
        if n == 5 { continue }
        break
    }
    print(a[0] + a[1] + a[2])
    names = stringVector()
    push(mut names, "retained")
    copied = stringVector(names)
    clear(mut names)
    for name in copied { print(name) }
    table = wordMap(2)
    table[~0] = 9
    table[0] = 4
    moved = move table
    print(moved[~0] + moved[0])
    records = dict()
    print(internKey(mut records, "a"))
    records["a"] = 6
    print(internKey(mut records, "a") + records["a"])
}
""")
        self.assertEqual(output, b"14\nretained\n13\n0\n6\n")

    def test_invalid_programs(self):
        source = self.work / "bad.vel"
        for body in [
            "fn main() { x = 1? }",
            "fn main() { a = vector()\nb = move a\nprint(a.len) }",
            "fn main() { a = dict()\nif true { b = move a } }",
            "fn main() { a = [0]\nfor mut n in a { a[0] = n } }",
            'fn bad() -> Result<u64> { return success("1") }\nfn main() {}',
            'fn bad() -> string { return slice("a",0,1)? }\nfn main() {}',
            'fn a(s: string) {}\nfn b(f: fn(u64)) {}\nfn main() { b(a) }',
            'fn inc(mut a: u8[]) {}\nfn b(f: fn(u8[])) {}\nfn main() { b(inc) }',
            "fn main() { a = heap(1)\nb = view(a, 0, 1) }",
            "fn main() { a = heap(1)\ncopyBytes(mut a, 0, view(a, 0, 1), 0, 1) }",
            "fn x(a: u8[], mut b: u8[]) {}\nfn main() { a = heap(1)\nx(view(a,0,1), mut a) }",
            "fn x(mut a: u8[], b: u8[]) {}\nfn main() { a = heap(1)\nx(mut a, view(a,0,1)) }",
            "extern fn linuxsys_osClose(fd: u64)\nfn main() {}",
        ]:
            with self.subTest(body=body):
                source.write_text(body)
                self.invoke(self.core, "--syntax", source)
                self.invoke(self.core, source, status=1)
        for decl in ["extern fn linuxsys_osClose(fd: string)", "extern fn other()"]:
            source.write_text(decl + "\nfn main() {}")
            self.invoke(self.core, "--hosted", source, status=1)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(Lowering(name) for name in vars(Lowering) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
