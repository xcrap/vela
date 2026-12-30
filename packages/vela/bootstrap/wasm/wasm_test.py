"""Exercise the Vela Wasm writer directly, with no external build tools on PATH."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
from toolchain import BIN, EMULATE, ROOT


class Library(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as work:
            subprocess.run([ROOT / "vela", "build", ROOT / "examples/wasm/math.vel",
                            "--target", "wasm32-unknown-unknown", "-o", Path(work) / "math.wasm"],
                           env=dict(os.environ, VELA_DRIVER="self-hosted"), check=True, timeout=300)
        bin_dir = ROOT / ".build/darwin-arm64" if sys.platform == "darwin" else BIN
        cls.command = [bin_dir / "vela-wasm"]
        if EMULATE:
            cls.command[:0] = [shutil.which("qemu-aarch64"), "-L", "/"]

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.source = self.root / "library.vel"
        self.output = self.root / "result.wasm"

    def compile(self, source, error=None):
        self.source.write_text(source)
        result = subprocess.run([*self.command, self.source, "-o", self.output],
                                capture_output=True, env=dict(os.environ, PATH=""), timeout=30)
        self.assertEqual(result.returncode, int(error is not None), result.stderr)
        self.assertEqual(result.stdout, b"")
        if error is not None:
            self.assertIn(f"[{error}]".encode(), result.stderr)
            self.assertFalse(self.output.exists())
        else:
            self.assertEqual(self.output.read_bytes()[:8], b"\0asm\1\0\0\0")
        return result

    def execute(self, source, checks):
        self.compile(source)
        if not shutil.which("node"):
            self.skipTest("Node.js is required for execution")
        subprocess.run(["node", "-e", """
            const assert = require("node:assert/strict")
            const wasm = require("node:fs").readFileSync(process.argv[1])
            const module = new WebAssembly.Module(wasm)
            assert.deepEqual(WebAssembly.Module.imports(module), [])
            const lib = new WebAssembly.Instance(module).exports
        """ + checks, self.output], check=True, timeout=15)

    def test_project_constants_and_enum(self):
        helper = self.root / "packages" / "helper" / "helper.vel"
        helper.parent.mkdir(parents=True)
        helper.write_text("""
import bounds
enum State { Open, Closed }
const limit = bounds.size + 2
fn scaled(x: u64) -> u64 { return x * limit }
fn unreachable() { print("excluded") }
""")
        (self.root / "bounds.vel").write_text("const size = (3 << 5) - 1")
        self.execute("""
import helper
fn scale(x: u64) -> u64 { return helper. // gap
    scaled(x) }
fn level(x: u64) -> u64 {
    match helper.State(x) {
        Open { return helper.State.len }
        Closed { return helper.limit }
    }
}
""", """
            assert.deepEqual(Object.keys(lib), ["scale", "level"])
            assert.equal(lib.scale(5n), 485n)
            assert.equal(lib.level(0n), 2n)
            assert.equal(lib.level(1n), 97n)
            assert.throws(() => lib.level(2n), WebAssembly.RuntimeError)
            assert.equal(lib.level(0n), 2n)
        """)

    def test_numeric_literals_and_traps(self):
        self.execute("""
const min = -9223372036854775808
const wrap = min / -1
fn sign() -> i64 { return wrap }
fn smallest() -> u64 { return floatBits(5e-324) }
fn bits() -> u64 { return floatBits(-0.0) }
fn rounded() -> f64 { return 9007199254740993.0 }
fn guard(n: u64, x: f64) -> bool { return n == 0 || 1.0 / x > 0.0 }
fn negate(bit: bool) -> bool { return !bit }
""", """
            assert.equal(lib.sign(), -(1n << 63n))
            assert.equal(lib.smallest(), 1n)
            assert.equal(lib.bits(), -(1n << 63n))
            assert.equal(lib.rounded(), 9007199254740992)
            assert.equal(lib.guard(0n, -0), 1)
            assert.throws(() => lib.guard(1n, -0), WebAssembly.RuntimeError)
            assert.equal(lib.guard(1n, 2), 1)
            assert.equal(lib.negate(-43), 0)
        """)

    def test_invalid_scalars(self):
        for source, code in (
            ("fn f() -> u64 { return 8 / (3 - 3) }", "invalid_constant"),
            ("const z = 0\nfn f() -> u64 { return 1 % z }", "invalid_constant"),
            ("fn f() -> f64 { return 2.0 / -0.0 }", "invalid_constant"),
            ("fn f() -> i64 { return 9223372036854775808 }", "integer_overflow"),
            ("fn f(x: u64) -> i64 { return x }", "type_mismatch"),
            ("fn f() { for i in 0..10 { i = 3 } }", "read_only"),
            ("fn f() -> u64 { if true { return 1 } }", "missing_return"),
            ("fn f() {}\nfn f() {}", "duplicate"),
            ("fn f() { break }", "outside_loop"),
            ("fn f() { return\nf() }", "unreachable"),
            ("fn f() { while true { break\nf() } }", "unreachable"),
            ("fn f() { while true { continue\nf() } }", "unreachable"),
            ("fn f() { f(1) }", "arity"),
            ("fn print() {}", "reserved"),
            ("enum E { A, B }\nfn f(x: u64) { match E(x) { A {} } }", "missing_case"),
            ("const x = 1\nfn f(x: u64) {}", "shadow"),
            ("fn f() -> u64 { return 1 }\nfn bad() { unknown() }", "unknown_function"),
        ):
            with self.subTest(source=source):
                self.compile(source, code)

    def test_missing_and_cyclic_imports(self):
        self.compile("import missing\nfn f() {}", "module")
        helper = self.root / "helper.vel"
        helper.write_text("import again\nfn g() {}")
        (self.root / "again.vel").write_text("import helper\nfn g() {}")
        self.compile("import helper\nfn f() {}", "import_cycle")
        helper.write_text("fn unused() -> u64 { return false }")
        result = self.compile("import helper\nfn f() {}", "type_mismatch")
        self.assertIn(b"helper.vel:1:", result.stderr)

    def test_local_boundary(self):
        bindings = "".join(f"a{i} = {i}\n" for i in range(50000))
        self.compile("fn wide() {\n" + bindings + "extra = 1\n}", "wasm_limit")
        self.execute("fn wide() -> u64 {\n" + bindings + "return a49999\n}", """
            assert.equal(lib.wide(), 49999n)
        """)

    def test_block_bindings_and_loop_jumps(self):
        self.execute("""
enum Index { Zero, One, Two }
fn sum(n: u64) -> u64 {
    total = 0
    for i in 0..n {
        match Index(i % Index.len) {
            Zero { continue }
            One { local = 1
                  total = total + local }
            else { if i > 5 { break } }
        }
        local = i
        total = total + local
    }
    return total
}
""", """
            for (let n = 0; n < 24; n++) {
                let total = 0
                for (let i = 0; i < n; ++i) {
                    if (i % 3 === 0) continue
                    if (i % 3 === 1) total++
                    else if (i > 5) break
                    total += i
                }
                assert.equal(lib.sum(BigInt(n)), BigInt(total))
            }
        """)

    def test_parameter_boundary(self):
        params = ", ".join(f"x{i}: u64" for i in range(1000))
        self.compile(f"fn many({params}, extra: u64) -> u64 {{ return extra }}", "wasm_limit")
        self.execute(f"fn many({params}) -> u64 {{ return x999 }}", """
            assert.equal(lib.many(...Array.from({length: 1000}, (_, i) => BigInt(i))), 999n)
        """)


if __name__ == "__main__":
    unittest.main(verbosity=2)
