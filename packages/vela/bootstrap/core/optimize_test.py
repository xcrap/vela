"""Cross-check the Vela optimizer against scalar self-hosted output."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import BIN, EMULATE

HERE = Path(__file__).resolve().parent
RUN = ["qemu-aarch64", "-L", "/"] if EMULATE else []


class Optimizer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.runtime = self.work / "runtime.s"
        self.runtime.write_bytes(subprocess.check_output(["sh", HERE / "runtime.sh"]))

    def tool(self, *args):
        return subprocess.check_output([*RUN, *args], cwd=self.work, timeout=30)

    def verify(self, code, failure=False):
        source = self.work / "fixture.vel"
        source.write_text(code)
        base = self.work / "base.s"
        final = self.work / "final.s"
        base.write_bytes(self.tool(BIN / "vela-core", "--hosted", source))
        final.write_bytes(self.tool(BIN / "vela-optimize", base))
        results = []
        for asm in (base, final):
            app = Path(tempfile.mkdtemp(dir=self.work)) / asm.stem
            self.tool(BIN / "vela-core-link", asm, "-o", app, "--kernel", self.runtime)
            app.chmod(0o700)
            proc = subprocess.run([*RUN, app], cwd=self.work, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode != 0, failure, proc.stderr)
            results.append((proc.returncode, proc.stdout, proc.stderr))
        self.assertEqual(*results)
        return base.read_text(), final.read_text(), results[0][1].decode()

    def test_wrapping_recurrences_and_tails(self):
        _, asm, output = self.verify("""
fn run(start: u64, end: u64, seed: u64) {
    a = seed
    b = 5
    for i in start..end {
        t = a + b
        a = b
        b = t
    }
    x = seed
    for i in start..end {
        x = x * 18446744073709551557 - 123456789123456789
    }
    print(a)
    print(b)
    print(x)
}
fn main() {
    for n in 0..201 {
        run(7, n, 18446744073709551615 - n)
    }
    run(18446744073709551551, 18446744073709551615, 17)
}
""")
        self.assertEqual(asm.count("b.lo .Lscalar"), 2)
        self.assertEqual(len(output.splitlines()), 606)

    def test_reject_nonlinear_cursor_and_control_flow(self):
        base, asm, _ = self.verify("""
fn run(x: u64, n: u64) -> u64 {
    acc = x
    for i in 0..n { acc = acc * acc + 7 }
    for i in 0..n { acc = acc + i }
    for i in 0..n {
        if i == 30 { continue }
        acc = acc - 1
    }
    return acc
}
fn main() { print(run(91, 178)) }
""")
        self.assertNotIn(".Lscalar", asm)
        self.assertLess(asm.count("[x29,"), base.count("[x29,"))
        self.assertLess(asm.count("str x0, [sp,"), base.count("str x0, [sp,"))

    def test_closure_and_wide_call_keep_addressable_words(self):
        _, asm, output = self.verify("""
fn call(f: scoped fn() -> u64) -> u64 { return f() }
fn sum(a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64,
       h: u64, i: u64, j: u64, k: u64, l: u64, m: u64) -> u64 {
    return a + b + c + d + e + f + g + h + i + j + k + l + m
}
fn main() {
    x = sum(1,2,3,4,5,6,7,8,9,10,11,12,13)
    print(call(fn[x]() { return x + 7 }))
}
""")
        self.assertIn("ldr x16, [x29, #1296]", asm)
        self.assertIn("add x0, x29, #", asm)
        self.assertEqual(output, "98\n")

    def test_recursion_offsets_and_stack_slots(self):
        _, _, output = self.verify("""
fn series(n: u64) -> u64 {
    if n == 0 { return 0 }
    return n + series(n - 1)
}
fn main() {
    numbers = array(100)
    for i in 0..numbers.len { numbers[i] = series(i + 1) }
    print(numbers[99])
}
""")
        self.assertEqual(output, "5050\n")

    def test_branch_from_comparison_and_live_boolean(self):
        base, asm, output = self.verify("""
fn count(n: u64) -> u64 {
    v = 0
    if i64(n) < 0 { v = 1 }
    if n >= 196608 { v = v + 2 }
    if n == 7 { v = v + 4 }
    return v
}
fn small(n: u64) -> bool { return n < 7 && n > 1 }
fn main() {
    print(count(~0))
    print(count(196607))
    print(count(196608))
    print(count(7))
    print(small(~0))
    print(small(5))
    print(small(1))
    print(0xface0000beef0000)
}
""")
        self.assertLess(asm.count("cset x0,"), base.count("cset x0,"))
        self.assertIn("tbz x0, #63, .Lcore", asm)
        self.assertIn("b.lo .Lcore", asm)
        self.assertIn("cset x0, lo\ncbz x0,", asm)
        self.assertIn("movz x1, #3, lsl #16", asm)
        self.assertEqual(output, f"3\n0\n2\n4\nfalse\ntrue\nfalse\n{0xface0000beef0000}\n")

    def test_preserve_traps(self):
        for expression in ("arr[i]", "10 / (3 - i)"):
            with self.subTest(expression=expression):
                _, asm, _ = self.verify("""
fn main() {
    arr = array(3)
    for i in 0..100 { print(""" + expression + """) }
}
""", failure=True)
                self.assertNotIn(".Lscalar", asm)


if __name__ == "__main__":
    unittest.main()
