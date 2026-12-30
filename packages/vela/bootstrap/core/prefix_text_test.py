"""Scoped literal prefixes and decimal digits in standalone programs."""
import subprocess
import unittest

import optimize_test
from toolchain import BIN


class PrefixText(optimize_test.Optimizer):
    def test_widths_utf8_and_limits(self):
        for prefix in ("", "é\\t", "abcde", "abcdefghij", "0123456789abcdef", "0123456789abcdefg"):
            with self.subTest(prefix=prefix):
                base, asm, output = self.verify("""
fn main() {
    b = bytes(16384)
    for i in 0..3 {
        s = "PREFIX" + text(i - 1)
        print(s.len)
        print(s[s.len - 1])
        print(contains(s, "PREFIX0"))
    }
}
""".replace("PREFIX", prefix))
                size = len(prefix.replace("\\t", "\t").encode())
                first = "false" if prefix else "true"
                self.assertEqual(output, f"{size + 20}\n53\n{first}\n{size + 1}\n48\ntrue\n{size + 1}\n49\nfalse\n")
                for code in (base, asm):
                    self.assertEqual("bl vc_local_number\n" in code, size <= 16)
                    self.assertEqual("bl vc_plus\n" in code, size > 16)

    def test_dictionary_keys_survive_reuse_and_growth(self):
        _, asm, output = self.verify("""
fn add(mut d: dict, i: u64) {
    key = "N/" + text(i)
    d[key] = d[key] + 1
}
fn main() {
    d = dict()
    for i in 0..1200 { add(mut d, i % 100) }
    print(d.len)
    for i in 0..d.len {
        print(keyAt(d, i))
        print(valueAt(d, i))
    }
}
""")
        self.assertIn("bl vc_set_local\n", asm)
        self.assertNotIn("bl vc_plus\n", asm)
        self.assertEqual(output, "100\n" + "".join(f"N/{i}\n12\n" for i in range(100)))

    def test_escape_capture_alias_and_reassignment(self):
        _, asm, output = self.verify("""
fn call(f: scoped fn() -> string) -> string { return f() }
fn name(i: u64) -> string {
    s = "x" + text(i)
    return call(fn[s]() { return s })
}
fn main() {
    a = "y" + text(7)
    b = a
    c = "z" + text(8)
    c = "!"
    d = "t" + text(9) + "?"
    m = dict()
    m[b] = 15
    print(name(3))
    print(keyAt(m, 0))
    print(c)
    print(d)
}
""")
        self.assertNotIn("bl vc_local_number\n", asm)
        self.assertEqual(output, "x3\ny7\n!\nt9?\n")

    def test_shadowed_contains(self):
        _, asm, output = self.verify("""
fn pick(a: string, b: string) -> string { return a }
fn borrow(contains: fn(string, string) -> string) -> string {
    key = "a" + text(7)
    return contains(key, "b")
}
fn main() { print(borrow(pick)) }
""")
        self.assertNotIn("bl vc_local_number\n", asm)
        self.assertEqual(output, "a7\n")

    def test_nested_dictionary_write(self):
        _, asm, output = self.verify("""
fn grow(mut d: dict) -> u64 {
    for i in 0..80 {
        k = text(i)
        d[k] = i
    }
    return 32
}
fn main() {
    d = dict()
    s = "new" + text(1)
    d[s] = grow(mut d)
    print(keyAt(d, 80))
    print(d["new1"])
    print(d["55"])
}
""")
        self.assertEqual(asm.count("bl vc_set_local\n"), 2)
        self.assertEqual(output, "new1\n32\n55\n")

    def test_exits_and_argument_order(self):
        _, asm, output = self.verify("""
fn number(i: u64) -> Result<u64> {
    print(i)
    if i == 3 { return failure("bad") }
    return success(i)
}
fn run() -> Result<u64> {
    outer = "!" + text(42)
    for i in 0..8 {
        s = "-" + text(number(i)?)
        if i == 1 { continue }
        print(s[1])
    }
    return success(outer.len)
}
fn main() {
    r = run()
    print(r.error)
}
""")
        self.assertEqual(asm.count("bl vc_local_number\n"), 2)
        self.assertEqual(output, "0\n48\n1\n2\n50\n3\nbad\n")

    def test_bounds_and_diagnostics(self):
        _, asm, _ = self.verify('fn main() { s = "é" + text(9)\nprint(s[s.len]) }', failure=True)
        self.assertIn("bl vc_local_number\n", asm)
        self.assertIn("b.hs .Lbounds", asm)
        source = self.work / "bad.vel"
        for code, error in (
            ('s = "é" + text(true)', "unsupported conversion to text"),
            ('s = "é" + text(1) + false', "type_mismatch"),
            ('s = "é" + text(1)\nb = bytes(16385)', "buffer_limit"),
        ):
            source.write_text("fn main() { " + code + " }")
            with self.assertRaises(subprocess.CalledProcessError) as failed:
                subprocess.run([*optimize_test.RUN, BIN / "vela-core", "--inspect-json", source],
                               capture_output=True, check=True, timeout=30)
            self.assertIn(error, failed.exception.stderr.decode())


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(PrefixText(name) for name in vars(PrefixText) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
