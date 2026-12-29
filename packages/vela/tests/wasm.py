"""Build standalone Vela libraries and instantiate them with a real Wasm engine."""
from pathlib import Path
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

TARGET = "wasm32-unknown-unknown"


class Wasm(NativeCase):
    def setUp(self):
        super().setUp()
        self.src = self.base / "library.vel"
        self.out = self.base / "library.wasm"
        self.cmd = (VELA, "build", self.src, "--target", TARGET)

    def library(self, source, checks):
        self.src.write_text(source)
        self.run_cmd(VELA, "check", self.src, "--json")
        self.run_cmd(*self.cmd, "-o", self.out)
        self.assertEqual(self.out.read_bytes()[:8], b"\0asm\1\0\0\0")
        self.assertFalse(self.out.stat().st_mode & 0o111)
        if not shutil.which("node"):
            self.skipTest("Install Node.js to execute the generated WebAssembly")
        self.run_cmd("node", "-e", """
            const assert = require("node:assert/strict")
            const bytes = require("node:fs").readFileSync(process.argv[1])
            assert(WebAssembly.validate(bytes))
            const mod = new WebAssembly.Module(bytes)
            assert.deepEqual(WebAssembly.Module.imports(mod), [])
            const lib = new WebAssembly.Instance(mod).exports
            const trap = fn => assert.throws(fn, WebAssembly.RuntimeError)
        """ + checks, self.out)

    def test_library(self):
        (self.base / "helper.vel").write_text("""
            fn gcd(a: u64, b: u64) -> u64 {
                x = a
                y = b
                while y != 0 {
                    z = x % y
                    x = y
                    y = z
                }
                return x
            }
            fn unused() { print("unreachable from this library") }
        """)
        source = """
            import helper
            fn close(x: u64, y: u64) -> u64 { return helper.gcd(x, y) }
            fn fib(n: u64) -> u64 {
                if n < 2 { return n }
                return fib(n - 1) + fib(n - 2)
            }
            fn main() { fib(2) }
        """
        self.library(source, """
            assert.deepEqual(WebAssembly.Module.exports(mod), ["close", "fib", "main"]
                .map(name => ({ name, kind: "function" })))
            assert.equal(lib.close(56n, 42n), 14n)
            assert.equal(lib.close(5n, 0n), 5n)
            assert.equal(lib.fib(12n), 144n)
            assert.equal(lib.main(), undefined)
        """)
        first = self.out.read_bytes()
        self.run_cmd(*self.cmd, "-o", self.out)
        self.assertEqual(first, self.out.read_bytes())

    def test_words(self):
        self.library("""
            fn mix(a: u64, b: u64) -> u64 { return (a + b) * (a - b) ^ (~a | (b & 255)) }
            fn shift(a: u64, n: u64) -> u64 { return (a >> n) | (a << (64 - n)) }
            fn count(a: u64) -> u64 { return popcount(a) }
            fn lt(a: u64, b: u64) -> bool { return a < b }
            fn div(a: u64, b: u64) -> u64 { return a / b }
            fn mod(a: u64, b: u64) -> u64 { return a % b }
            fn signed(a: i64, b: i64) -> i64 { return a / b }
            fn rem(a: i64, b: i64) -> i64 { return a % b }
            fn arith(a: i64, b: u64) -> i64 { return a >> b }
            fn min() -> i64 { return -9223372036854775808 }
            fn max() -> u64 { return 0xffff_ffff_ffff_ffff }
        """, """
            const s = x => BigInt.asIntN(64, x), u = x => BigInt.asUintN(64, x)
            const values = [0n, 1n, 63n, 64n, 65n, 255n, (1n<<63n)-1n, 1n<<63n, (1n<<64n)-1n]
            assert.equal(lib.min(), -(1n << 63n))
            assert.equal(lib.max(), -1n)
            assert.equal(lib.count(-1n), 64n)
            for (const a of values) for (const b of values) {
                const n = b & 63n
                assert.equal(lib.mix(a,b), s((a+b)*(a-b) ^ (~a | (b & 255n))))
                assert.equal(lib.shift(a,b), s((a>>n) | (a<<(64n-n))))
                assert.equal(lib.arith(a,b), s(a)>>n)
                assert.equal(lib.lt(a,b), +(a < b))
                if (b === 0n) {
                    for (const fn of [lib.div, lib.mod, lib.signed, lib.rem]) trap(() => fn(a,b))
                    continue
                }
                assert.equal(u(lib.div(a,b)), a/b)
                assert.equal(u(lib.mod(a,b)), a%b)
                assert.equal(lib.signed(a,b), s(s(a)/s(b)))
                assert.equal(lib.rem(a,b), s(a)%s(b))
            }
        """)

    def test_loop_exits(self):
        self.library("""
            fn total(stop: u64) -> u64 {
                sum = 0
                for i in 0..stop {
                    if i % 2 == 0 { continue }
                    if i == 7 { break }
                    n = 0
                    while n < i {
                        n = n + 1
                        if n == 1 { continue }
                        if n == 4 { break }
                        sum = sum + n
                    }
                }
                return sum
            }
        """, """
            for (let n = 0n; n < 16n; n++) {
                assert.equal(lib.total(n), n <= 3n ? 0n : n <= 5n ? 5n : 10n)
            }
        """)

    def test_control_flow(self):
        self.library("""
            fn safe(x: u64) -> bool { return x != 0 && 12 / x > 1 }
            fn accept(ok: bool, n: u64) -> bool { return !ok || safe(n) }
            fn nested(n: u64, skip: bool) -> u64 {
                total = 0
                end = n
                for i in 0..end {
                    end = 0
                    j = 0
                    while j < i {
                        if skip && j % 3 == 0 {
                            total = total + i
                        } else if j == 4 {
                            total = total + 48 / j
                        } else {
                            total = total + j
                        }
                        j = j + 1
                    }
                }
                return total
            }
            fn repeat(n: u64) -> u64 {
                x = 1
                for i in 0..n { x = x * 3 + 5 }
                return x
            }
            enum Level { Low, Medium, High }
            fn level(n: u64) -> u64 {
                match Level(n) {
                    Low, High { return 9 }
                    Medium { return 6 }
                }
            }
        """, """
            assert.equal(lib.accept(0, 0n), 1)
            assert.equal(lib.accept(2, 0n), 0)
            assert.equal(lib.accept(1, 3n), 1)
            assert.equal(lib.accept(1, 7n), 0)
            for (const skip of [0, 1]) for (let n = 0; n < 130; ++n) {
                let total = 0, x = 1n
                for (let i = 0; i < n; ++i) {
                    x = BigInt.asIntN(64, x*3n+5n)
                    for (let j = 0; j < i; ++j)
                        total += skip && j%3 === 0 ? i : j === 4 ? 12 : j
                }
                assert.equal(lib.nested(BigInt(n), skip), BigInt(total))
                assert.equal(lib.repeat(BigInt(n)), x)
            }
            assert.deepEqual([0n, 1n, 2n].map(lib.level), [9n, 6n, 9n])
            trap(() => lib.level(3n))
        """)

    def test_large_indices(self):
        # Exercise multi-byte LEB lengths, function indices and local numbers.
        values = [0, 63, 64, 127, 128, 8191, 8192, -64, -65, -8192, -8193]
        words = [values[i % len(values)] for i in range(140)]
        source = "".join(f"fn v{i}() -> u64 {{ return {n % 2**64} }}\n"
                         for i, n in enumerate(words))
        params = ", ".join(f"x{i}: u64" for i in range(len(words)))
        args = ", ".join(f"v{i}()" for i in range(len(words)))
        source += f"fn wide({params}) -> u64 {{ return x0 + x139 }}\n"
        source += f"fn callWide() -> u64 {{ return wide({args}) }}"
        self.library(source, f"""
            const expected = {words}
            assert.equal(lib.callWide(), BigInt(expected[0]+expected[139]))
            expected.forEach((value,i) => assert.equal(lib["v"+i](), BigInt(value)))
        """)

    def test_checked_imports(self):
        source = self.base / "helper.vel"
        self.src.write_text("import helper\nfn outside() { helper.inside() }")
        for code, error in [
            ("fn inside() { print(1) }", "wasm_unsupported"),
            ("fn inside() {}\nfn unused() -> u64 { return false }", "type_mismatch"),
        ]:
            with self.subTest(code=code):
                source.write_text(code)
                result = self.run_cmd(*self.cmd, "-o", self.out, status=1)
                self.assertIn(f"[{error}]", result.stderr)
                self.assertIn("helper.vel:", result.stderr)
                self.assertFalse(self.out.exists())

    def test_numeric_conversions(self):
        self.library("""
            fn norm(a: f64, b: f64) -> f64 { return sqrt(a * a + b * b) }
            fn frac(a: i64, b: f64) -> f64 { return f64(a) / b }
            fn toWord(a: f64) -> u64 { return u64(a) }
            fn toSigned(a: f64) -> i64 { return i64(a) }
            fn positive(a: u64) -> bool { return f64(a) > 0.0 }
            fn same(a: f64) -> bool { return a == a }
            fn bits(a: u64) -> u64 { return floatBits(fromBits(a)) }
        """, """
            assert.equal(lib.norm(3, 4), 5)
            assert.equal(lib.frac(-3n, 2), -1.5)
            for (const zero of [0, -0]) trap(() => lib.frac(1n, zero))
            assert.equal(lib.toWord(NaN), 0n)
            assert.equal(lib.toWord(-1.5), 0n)
            assert.equal(lib.toWord(Infinity), -1n)
            assert.equal(lib.toSigned(-1.75), -1n)
            assert.equal(lib.toSigned(-Infinity), -(1n<<63n))
            assert.equal(lib.positive(-1n), 1)
            assert.equal(lib.same(NaN), 0)
            assert.equal(lib.bits(-1n), -1n)
        """)

    def test_rejections_preserve_destination(self):
        self.out.write_bytes(b"keep")
        for code, error in [
            ("fn bad() -> bool { return 1 }", "type_mismatch"),
            ("fn bad() -> u64 { return 6 / 0 }", "invalid_constant"),
            ("fn bad(data: u8[]) -> u64 { return data.len }", "wasm_type"),
            ("fn bad() -> string { return \"no\" }", "wasm_type"),
            ("extern fn system(n: u64) -> u64", "wasm_extern"),
            ("fn bad() { print(1) }", "wasm_unsupported"),
            ("fn bad() { data = heap(6) }", "wasm_unsupported"),
            ("const answer = 42", "wasm_export"),
        ]:
            with self.subTest(code=code):
                self.src.write_text(code)
                result = self.run_cmd(*self.cmd, "-o", self.out, status=1)
                self.assertIn(f"[{error}]", result.stderr)
                self.assertIn("library.vel:1:", result.stderr)
                self.assertEqual(self.out.read_bytes(), b"keep")

    def test_driver_options(self):
        self.src.write_text("fn answer() -> u64 { return 42 }")
        for options, message in [
            ([], "explicit -o"),
            (["--native", "none", "-o", self.out], "--native"),
            (["--sysroot", "/", "-o", self.out], "--sysroot"),
            (["-o", self.src], "source"),
        ]:
            result = self.run_cmd(*self.cmd, *options, status=1)
            self.assertIn(message, result.stderr)
        self.out.symlink_to(self.src)
        result = self.run_cmd(*self.cmd, "-o", self.out, status=1)
        self.assertIn("regular file", result.stderr)
        self.assertEqual(self.src.read_text(), "fn answer() -> u64 { return 42 }")


if __name__ == "__main__":
    unittest.main(verbosity=2)
