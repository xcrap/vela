"""Rebuild the bootstrap subset and run code with only the ARM emulator on PATH."""
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent


class Core(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.core = cls.work / "core"
        cls.link = cls.work / "link"
        shutil.copy2(ROOT / ".build/vela-core", cls.core)
        shutil.copy2(ROOT / ".build/vela-link", cls.link)
        empty = cls.work / "tools"
        empty.mkdir()
        cls.runner = []
        if platform.machine() != "aarch64":
            (empty / "qemu-aarch64").symlink_to(Path(shutil.which("qemu-aarch64")).resolve())
            cls.runner = ["qemu-aarch64"]
        cls.env = dict(os.environ, PATH=str(empty))

    def invoke(self, *args, status=0):
        proc = subprocess.run([*self.runner, *args], env=self.env, cwd=self.work,
                              capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, status, proc.stderr)
        return proc.stdout

    def compile(self, compiler, source, tag):
        output = self.work / tag
        asm = output.with_suffix(".s")
        asm.write_bytes(self.invoke(compiler, source))
        self.invoke(self.link, asm, "-o", output, "--kernel", HERE / "kernel.s")
        output.chmod(0o700)
        data = output.read_bytes()
        self.assertEqual(struct.unpack_from("<HH", data, 16), (3, 183))
        for i in range(struct.unpack_from("<H", data, 56)[0]):
            kind, flags = struct.unpack_from("<II", data, 64 + i * 56)
            self.assertNotIn(kind, (2, 3))
            self.assertNotEqual(flags & 3, 3)
        return output

    def test_self_reproduction(self):
        compiler = self.core
        for n in range(3):
            compiler = self.compile(compiler, HERE / "compiler.vel", "generation" + str(n))
            self.assertEqual(compiler.read_bytes(), self.core.read_bytes())

    def test_changed_program(self):
        program = self.work / "test.vel"
        program.write_text('''
fn sum(n: u64) -> u64 {
    if n == 0 { return 0 }
    return n + sum(n - 1)
}
fn fill(mut data: u64[], n: u64) {
    i = 0
    while i < data.len {
        data[i] = sum(i + n)
        i = i + 1
    }
}
fn main() {
    data = array(7)
    if data[6] != 0 { fail("new array") }
    fill(mut data, 4)
    if data.len == 7 || data[9] != 0 { print("São // " + text(data[6])) }
    print(18446744073709551615 + 1)
    print(18446744073709551615 % 17)
    if false && 1 / 0 == 0 { fail("short circuit") }
}
''')
        app = self.compile(self.core, program, "demo")
        self.assertEqual(self.invoke(app), "São // 55\n0\n0\n".encode())

    def test_traps_and_source_errors(self):
        path = self.work / "example.vel"
        for i, body in enumerate(("data = array(1)\nprint(data[1])", "print(4 / 0)",
                                  "x = array(18446744073709551615)\nprint(x.len)")):
            path.write_text("fn main() {\n" + body + "\n}")
            app = self.compile(self.core, path, "trap" + str(i))
            self.invoke(app, status=70)
        for sample in (b"", b"\xff", b"\xc0\x80", b"\x00", b"x" * 1048577,
                       b"fn main() { print(missing) }", b"fn main() { print(18446744073709551616) }",
                       b"fn main() { x = 1\nx = false }", b"fn main() { print(1 }",
                       b"fn a(x: u64[]) { x[0] = 4 }\nfn main() {}",
                       b"fn a(mut x: u64[]) {}\nfn b(y: u64[]) { a(mut y) }\nfn main() {}"):
            with self.subTest(sample=sample[:40]):
                path.write_bytes(sample)
                self.invoke(self.core, path, status=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
