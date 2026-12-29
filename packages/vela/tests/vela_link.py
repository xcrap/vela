"""Bootstrap the Vela linker once, then build in a tool-free directory."""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

from hosted_http import ROOT, VELA, audit


@unittest.skipUnless(sys.platform == "linux", "Linux AArch64 ELF")
class VelaLink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        tools = cls.work / "bin"
        tools.mkdir()
        cls.runner = []
        if platform.machine() != "aarch64":
            qemu = shutil.which("qemu-aarch64")
            if not qemu:
                raise unittest.SkipTest("cross-host linker execution requires qemu-aarch64")
            (tools / "qemu-aarch64").symlink_to(Path(qemu).resolve())
            cls.runner = ["qemu-aarch64"]

        # The seed and first assembler are prepared outside the isolation
        # boundary. Neither executable has its checkout beside it below.
        subprocess.run([VELA, "bootstrap-link"], cwd=ROOT, check=True, timeout=240)
        cls.driver = cls.work / "compiler"
        cls.linker = cls.work / "assembler"
        shutil.copy2(ROOT / ".build/vela-linux", cls.driver)
        shutil.copy2(ROOT / ".build/vela-link", cls.linker)
        cls.env = dict(os.environ, PATH=str(tools), VELA_LINKER=str(cls.linker), TMPDIR=str(cls.work))

    def execute(self, *args, status=0):
        result = subprocess.run(args, cwd=self.work, env=self.env, text=True,
                                capture_output=True, timeout=120)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def build(self, source, name):
        binary = self.work / name
        self.execute(self.driver, "build", source, "--no-foreign", "-o", binary)
        audit(self, binary)
        return binary

    def test_ordinary_launcher_uses_installed_linker(self):
        # The launcher has an installed linker after setUpClass. A plain
        # build must work without any system assembler, linker or compiler.
        source = self.work / "ordinary.vel"
        source.write_text('import http\nfn main() { print(http.responseBody("200 11\\r\\nContent-Length: 4\\r\\n\\r\\nbody")) }')
        out = self.work / "ordinary"
        denied = self.work / "denied"
        denied.mkdir()
        for tool in ("cc", "rustc", "cargo", "gcc", "clang", "as", "ld", "zig",
                     "aarch64-linux-gnu-as", "aarch64-linux-gnu-ld", "aarch64-linux-gnu-gcc"):
            path = denied / tool
            path.write_text('#!/bin/sh\necho "unexpected tool $0" >&2\nexit 1\n')
            path.chmod(0o700)
        env = os.environ.copy()
        env.pop("VELA_LINKER", None)
        env["PATH"] = str(denied) + os.pathsep + env["PATH"]
        run = subprocess.run([VELA, "build", source, "-o", out], cwd=self.work,
                             env=env, capture_output=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        audit(self, out)
        self.assertEqual(self.execute(*self.runner, out).stdout, "body\n")

    def test_instruction_words(self):
        audit(self, self.linker)
        source = ROOT / "packages/vela/native/test_encode.vel"
        binary = self.build(source, "encoding")
        self.assertEqual(self.execute(*self.runner, binary).stdout, "AArch64 encoding checks passed\n")

    def test_detached_hosted_http(self):
        source = self.work / "client.vel"
        source.write_text(r'''import http
fn main() {
    reply = "200 11\r\nContent-Length: 4\r\n\r\n" + arg(1)
    print(http.responseBody(reply))
}
''')
        app = self.build(source, "client")
        self.assertEqual(self.execute(*self.runner, app, "Vela").stdout, "Vela\n")
        self.assertEqual(app.read_bytes(), self.build(source, "again").read_bytes())

    def test_invalid_assembly(self):
        source = self.work / "bad.s"
        out = self.work / "failed"
        for program, message in (
            ("_start:\n    b missing", "undefined assembly symbol"),
            ("_start:\n    bl 1f", "undefined assembly symbol"),
            ("_start:\n    nop\n_start:\n    ret", "duplicate assembly symbol"),
            ("different:\n    ret", "missing text entry"),
            ("_start:\n    lsl x0, x1, #64", "unsupported instruction"),
            ("_start:\n    .byte 256", "literal does not fit"),
        ):
            with self.subTest(program=program):
                source.write_text(".text\n" + program + "\n")
                result = self.execute(*self.runner, self.linker, source, "-o", out, status=1)
                self.assertIn(message, result.stderr)
                self.assertFalse(out.exists())

    def test_split_relocations_and_local_labels(self):
        source = self.work / "labels.s"
        source.write_text(r""".macro address reg, sym
    adrp \reg, \sym
    add \reg, \reg, :lo12:\sym
.endm
.bss
.p2align 3
storage:
    .skip 8
.section .rodata
    .byte 0
message:
    .ascii "ok\n"
.text
_start:
vx_linux_entry:
    adrp x9, storage
    ldr x10, [x9, :lo12:storage]
    cbnz x10, 2f
    mov x10, #2
1:  subs x10, x10, #1
    b.ne 1b
    address x1, message
    mov x0, #1
    mov x2, #3
    mov x8, #64
    svc #0
    b 1f
2:  brk #0
1:  mov x0, #0
    mov x8, #93
    svc #0
""")
        out = self.work / "labels"
        self.execute(*self.runner, self.linker, source, "-o", out)
        audit(self, out)
        out.chmod(0o700)
        self.assertEqual(self.execute(*self.runner, out).stdout, "ok\n")


if __name__ == "__main__":
    unittest.main()
