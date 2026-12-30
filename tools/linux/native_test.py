"""Public standalone driver tests for trusted objects, C sources and SQLite."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
DECODER = ROOT / "examples/native"
SQL = ROOT / "packages/vela-sqlite/src/linux-x86_64.s"


class Native(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="native, path ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.link = self.work / "decode.link"
        self.src = DECODER / "main.vel"
        self.output = self.work / "program"
        self.env = dict(os.environ, VELA_DRIVER="self-hosted")

    def without_cc(self):
        tools = self.work / "tools"
        tools.mkdir()
        for tool in ("sh", "cat", "chmod", "cmp", "cp", "dirname", "flock", "grep",
                     "head", "ln", "mkdir", "mktemp", "mv", "rm", "sha256sum",
                     "tail", "touch", "uname", "as", "ld", "python3"):
            (tools / tool).symlink_to(Path(shutil.which(tool)).resolve())
        self.env["PATH"] = str(tools)

    def vela(self, *args, ok=True):
        result = subprocess.run([ROOT / "vela", *args], env=self.env,
                                cwd=self.work, capture_output=True, timeout=90)
        self.assertEqual(result.returncode == 0, ok, (args, result.stderr[-500:]))
        return result.stdout if ok else result.stderr

    def adapter(self, asm):
        obj = self.work / "user object.o"
        source = asm + '\n.section .note.GNU-stack,"",@progbits\n'
        subprocess.run(["as", "--64", "-o", obj], check=True, input=source.encode())
        self.link.write_text(f"input {obj.name}\n")
        return obj

    def inspect(self):
        image = subprocess.check_output(["readelf", "-hlrdW", self.output], text=True)
        self.assertIn("DYN", image)
        self.assertNotIn("RWE", image)
        self.assertNotIn("TEXTREL", image)
        return image

    def test_objects_and_archives(self):
        self.without_cc()
        obj = self.adapter("""
            .text
            .globl vx_ext_decode
            vx_ext_decode:
                jmp vx_ok
        """)
        archive = self.work / "decode.a"
        subprocess.run(["ar", "rcs", archive, obj], check=True)
        for item in (obj, archive):
            with self.subTest(item=item):
                self.link.write_text(f"include .\ninput {item.name}\n")
                self.vela("build", self.src, "--native", self.link, "-o", self.output)
                self.assertEqual(subprocess.check_output([self.output]), b"Pico\n")
                image = self.inspect()
                for dependency in ("INTERP", "NEEDED", "R_X86_64_"):
                    self.assertNotIn(dependency, image)
                self.vela("build", self.src, "--native", self.link, "-o", item, ok=False)

    def test_object_needing_initialization(self):
        self.without_cc()
        # There are no undefined foreign symbols. The constructor still
        # needs relocation and must run before the first Vela call.
        self.adapter("""
            .section .init_array,"aw"
            .quad init
            .bss
            initialized: .long 0
            .text
            init:
                movl $1, initialized(%rip)
                ret
            .globl vx_ext_decode
            vx_ext_decode:
                cmpl $1, initialized(%rip)
                jne 1f
                jmp vx_ok
            1:  ud2
        """)
        self.vela("build", self.src, "--native", self.link, "-o", self.output)
        self.assertIn("INTERP", self.inspect())
        self.assertEqual(subprocess.check_output([self.output]), b"Pico\n")

    def test_object_using_host_library(self):
        self.without_cc()
        self.adapter("""
            .text
            .globl vx_ext_log
            vx_ext_log:
                jmp puts@PLT
        """)
        app = self.work / "app.vel"
        app.write_text('extern fn log(s: string)\nfn main() { log(arg(1)) }')
        self.vela("build", app, "--native", self.link, "-o", self.output)
        self.assertIn("libc.so.6", self.inspect())
        # stdout is buffered on a pipe. Normal libc exit must flush it.
        self.assertEqual(subprocess.check_output([self.output, "Olá"]), "Olá\n".encode())

    @unittest.skipUnless(shutil.which("cc"), "an explicit .c input needs a C compiler")
    def test_explicit(self):
        shutil.copyfile(DECODER / "decode.c", self.work / "input file.c")
        self.link.write_bytes(b" # linked explicitly\r\ninclude .\r\n input input file.c\nlibrary m")
        self.vela("build", self.src, "--native", self.link, "-o", self.output)
        self.assertEqual(subprocess.check_output([self.output]), b"Pico\n")
        self.vela("run", self.src, ok=False)
        self.vela("run", self.src, "--no-foreign", "--native", self.link, ok=False)
        self.assertEqual(self.vela("run", self.src, "--self-hosted", "--native", self.link), b"Pico\n")

    def test_protect_inputs(self):
        src = self.work / "decode.c"
        shutil.copyfile(DECODER / "decode.c", src)
        self.link.write_text("input decode.c\n")
        for path in (self.link, src):
            copy = path.read_bytes()
            self.vela("build", self.src, "--native", self.link, "-o", path, ok=False)
            self.assertEqual(path.read_bytes(), copy)

    def test_bad_manifest_keeps_output(self):
        self.output.write_bytes(b"keep")
        for line in ("include .", "# comment", "input", "input missing.c", "library ../x",
                     "library m -o", "option -o", "include decode.link", "input decode.link"):
            self.link.write_text(line)
            self.vela("build", self.src, "--native", self.link, "-o", self.output, ok=False)
            self.assertEqual(self.output.read_bytes(), b"keep")

    @unittest.skipUnless(SQL.is_file(), "the SQLite submodule is absent")
    def test_sqlite(self):
        self.without_cc()
        app = self.work / "app.vel"
        app.write_text('import sqlite\nfn main() { print(sqlite.query(":memory:", "SELECT ? AS x", "Pico")?) }')
        self.vela("build", app, "--no-foreign", "-o", self.output, ok=False)
        self.assertFalse(self.output.exists())
        for options in ([], ["--self-hosted"]):
            self.assertIn(b"Pico", self.vela("run", app, *options))
        self.vela("build", app, "-o", self.output)
        self.assertIn("libsqlite3.so.0", self.inspect())


if __name__ == "__main__":
    unittest.main()
