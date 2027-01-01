"""Checks flate's checksums and decompression against zlib and their Vela bodies."""
import os
from pathlib import Path
import platform
import random
import re
import subprocess
import tempfile
import unittest
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUNTIME = ROOT / "packages/vela/src/runtime"
NATIVE = ROOT / "tools/darwin/native"
APPLE = platform.system() == "Darwin" and platform.machine() == "arm64"


def run(*argv, **options):
    done = subprocess.run([str(a) for a in argv], capture_output=True, **options)
    if done.returncode:
        raise AssertionError(f"{argv} exited with {done.returncode}\n" + (done.stdout + done.stderr).decode(errors="replace")[-3000:])
    return done.stdout


def apple_syntax(path):
    """The relocation syntax that assembly.vel rewrites when it links a kernel."""
    text = re.sub(r"(?m)^( *adrp x\d+, [.\w]+)", r"\1@PAGE", path.read_text())
    return re.sub(r":lo12:([.\w]+)", r"\1@PAGEOFF", text).replace(".section .rodata", ".section __TEXT,__const")


class Checksums(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.work = Path(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    @unittest.skipUnless(APPLE, "kernels exist only on Apple Silicon")
    def test_kernels_beside_unmapped_pages(self):
        source = self.work / "kernel.s"
        source.write_text(apple_syntax(NATIVE / "checksum.s") + "".join(
            f".globl _kernel_{name}\n.p2align 2\n_kernel_{name}:\n    b .N{name}\n.N{name}_body:\n    brk #1\n"
            for name in ("crc32", "adler32")))
        run("/usr/bin/clang", "-O2", HERE / "io_checksum.c", source, "-lz", "-o", self.work / "kernel")
        self.assertEqual(run(self.work / "kernel"), b"ok 3\n")

    def test_bodies_kernels_and_zlib_agree(self):
        # No hook names this copy, so it always runs the Vela bodies.
        (self.work / "plain.vel").write_text((RUNTIME / "checksum.vel").read_text())
        (self.work / "main.vel").write_text("""import flate
import plain
fn main() {
    data = readBlob(arg(1))?
    starts = [0, 1, 2, 3, 4, 5]
    for which in starts {
        start = which
        if which == 2 { start = ~0 }
        if which == 3 { start = 1 << 63 }
        if which == 4 { start = 0xfff1fff1 }
        if which == 5 { start = 0xffffffff00000001 }
        for n in 0..data.len + 1 {
            if n > 300 && n % 977 != 0 && n != data.len { continue }
            for at in 0..3 {
                if at > data.len - n { break }
                crc = plain.crc32(view(data, at, n), start)
                adler = plain.adler32(view(data, at, n), start)
                if flate.crc32(view(data, at, n), start) != crc { fail("crc32 differs for " + text(n)) }
                if flate.adler32(view(data, at, n), start) != adler { fail("adler32 differs for " + text(n)) }
                // Any split continues from the running value.
                cut = n / 3
                if flate.crc32(view(data, at + cut, n - cut), flate.crc32(view(data, at, cut), start)) != crc { fail("crc32 split") }
                if flate.adler32(view(data, at + cut, n - cut), flate.adler32(view(data, at, cut), start)) != adler { fail("adler32 split") }
            }
        }
        print(flate.crc32(data, start))
        print(flate.adler32(data, start))
    }
    // Private helpers are callable with any word.
    for i in 0..256 { if flate.sumShift(i) != plain.sumShift(i) { fail("sumShift") } }
    print(flate.sumShift(~0) == plain.sumShift(~0))
}
""")
        run(ROOT / "vela", "build", self.work / "main.vel", "-o", self.work / "main")
        rng = random.Random(8)
        for data in (b"", b"a", bytes(5000), b"\xff" * 5000, rng.randbytes(9001)):
            path = self.work / "data"
            path.write_bytes(data)
            got = run(self.work / "main", path).split()
            self.assertEqual(got.pop(), b"true")
            for i, start in enumerate((0, 1, 2**64 - 1, 2**63, 0xfff1fff1, 0xffffffff00000001)):
                low = start & 0xffffffff
                a, b = (low & 65535) % 65521, (low >> 16) % 65521
                self.assertEqual(int(got[2 * i]), zlib.crc32(data, low))
                self.assertEqual(int(got[2 * i + 1]), zlib.adler32(data, b << 16 | a))


if __name__ == "__main__":
    unittest.main()
