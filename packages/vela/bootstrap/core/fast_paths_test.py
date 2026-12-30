"""Cross-check native compare consumers and the byte scanner ABI."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import arena_test
from toolchain import EMULATE, ROOT


class FastPaths(unittest.TestCase):
    probe = arena_test.Arena.probe

    def test_compare_consumers(self):
        # Compare flags can have a second consumer, or an earlier jump can
        # bypass CMP and arrive directly at its CSET or conditional branch.
        lines = []
        for i, cond in enumerate("eq ne hs lo mi pl vs vc hi ls ge lt gt le".split()):
            for j, (a, b) in enumerate(((0, 0), (0, 1), (2, 1), (0x8000, 1), (0, 0x8000))):
                name = f".compare{i}_{j}"
                lines.extend((f"mov x3, #{a}", f"mov x4, #{b}", "lsl x3, x3, #48",
                              "lsl x4, x4, #48", "cmp x3, x4", f"cset x0, {cond}",
                              f"cset x1, {cond}", "cmp x0, x1", "b.ne vc_trap",
                              "cmp x3, x4", f"b.{cond} {name}_yes", "cbnz x0, vc_trap",
                              f"b {name}_skip", name + "_yes:", "cbz x0, vc_trap",
                              name + "_skip:", "cmp x3, x4", f"b {name}_use",
                              "cmp x4, x3", name + "_use:", f"cset x0, {cond}",
                              "cmp x0, x1", "b.ne vc_trap"))
        self.assertEqual(self.probe("\n".join(lines)), b"")

    def test_bytes_and_tagged_views(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            src, app = folder / "main.vel", folder / "app"
            src.write_text("""
import scan
fn check(a: u8[], b: u8[], start: u64, n: u64) {
    if !scan.equal(a, b) || !scan.equal(b, a) { fail("equal") }
    if scan.find(a, 0, "aba") != start { fail("first") }
    if scan.find(a, start + 1, "aba") != start + 2 { fail("overlap") }
    if scan.find(a, ~0, "aba") != n { fail("past end") }
    if scan.find(a, n, "") != n { fail("empty") }
    if scan.find(a, 0, "abc") != n { fail("miss") }
    if scan.find(a, 0, "a") != start { fail("single") }
    hit = scan.unsigned(a, start + 5, n)
    if !hit.ok || hit.value != 98765 { fail("digits") }
    miss = scan.unsigned(a, start + 5, n + 1)
    if miss.ok { fail("range") }
}
fn main() {
    for i in 0..65 {
        n = i + 10
        a = heap(n)
        b = heap(n + 2)
        word = "ababa98765"
        for j in 0..word.len {
            a[i+j] = word[j]
            b[i+j+1] = word[j]
        }
        check(a, view(b, 1, n), i, n)
        check(view(b, 1, n), a, i, n)
        c = heap(n)
        for k in 0..n { c[k] = a[k] }
        for k in 0..n {
            c[k] = c[k] ^ 128
            if scan.equal(a, c) { fail("different") }
            c[k] = a[k]
        }
        if !scan.equal(a, c) || scan.equal(a, b) { fail("length") }
    }
    print("ok")
}
""")
            subprocess.run([ROOT / "vela", "build", src, "--self-hosted", "-o", app],
                           check=True, timeout=90, cwd=ROOT)
            run = ["qemu-aarch64", "-L", "/"] if EMULATE else []
            self.assertEqual(subprocess.check_output([*run, app], timeout=20), b"ok\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
