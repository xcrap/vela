"""Exercise core type checking, argument passing, ownership and result lowering."""
import unittest

import test as bootstrap


class Lowering(bootstrap.Core):
    def run_body(self, body, status=0):
        source = self.work / "sample.vel"
        source.write_text(body)
        program = self.compile(self.core, source, "sample")
        return self.invoke(program, status=status)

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
