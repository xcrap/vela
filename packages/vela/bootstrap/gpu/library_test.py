"""Check that only loops in the user's own modules can run on the GPU.

    python3 -B packages/vela/bootstrap/gpu/library_test.py

The library includes key exchange, ciphers and signatures. None of that may
reach a device buffer, and no program should compile kernels for it. The
tests read the kernel table and the Metal source from the executables.
"""
import re
import struct
import subprocess
import unittest

from flag_test import ROOT, TOOLS, Case

HTTP = (ROOT / "packages/vela-http/src/http.vel").is_file()
FILL = "fn %s(mut a: u32[], k: u32) {\n    for i in 0..a.len { a[i] = u32(i) * k + u32(1) }\n}\n"
MAIN = "fn main() {\n    a = u32s(100000)\n%s    print(u64(a[7]))\n}\n"
GET = 'fn get() {\n    r = http.get("http://localhost:1/")\n    print(r.ok)\n}\n'
# The planner would accept a loop of the net module here without the list.
NET = (ROOT / "examples/net/workers.vel").read_text()


RECORD = 72  # bytes of a record in vela_gpu.h


class Image:
    """The symbols and mapped bytes of a 64-bit Mach-O executable."""

    def __init__(self, path):
        self.data = path.read_bytes()
        magic, _, _, _, count, _, _, _ = struct.unpack_from("<8I", self.data)
        assert magic == 0xFEEDFACF
        self.segments, self.symbols, at = [], {}, 32
        for _ in range(count):
            command, size = struct.unpack_from("<2I", self.data, at)
            if command == 0x19:
                self.segments.append(struct.unpack_from("<4Q", self.data, at + 24))
            elif command == 2:
                symbols, number, strings, _ = struct.unpack_from("<4I", self.data, at + 8)
                for i in range(number):
                    name, _, _, _, value = struct.unpack_from("<IBBHQ", self.data, symbols + 16 * i)
                    self.symbols[self.text(strings + name)] = value
            at += size
        self.base = next(address for address, _, offset, size in self.segments if offset == 0 and size)

    def text(self, at):
        return self.data[at:self.data.index(b"\0", at)].decode()

    def offset(self, address):
        # A chained fixup stores the distance from the image in the low bits.
        address &= (1 << 36) - 1
        if address < self.base:
            address += self.base
        return next(address - start + offset for start, _, offset, size in self.segments if start <= address < start + size)

    def kernels(self):
        """Kernel names with their Vela functions, and the Metal source."""
        if "_vela_gpu_kernel_count" not in self.symbols:
            return [], ""
        count, = struct.unpack_from("<Q", self.data, self.offset(self.symbols["_vela_gpu_kernel_count"]))
        table, found = self.offset(self.symbols["_vela_gpu_kernels"]), []
        for i in range(count):
            name, place = struct.unpack_from("<2Q", self.data, table + RECORD * i)
            found.append((self.text(self.offset(name)), self.text(self.offset(place))))
        return found, self.text(self.offset(self.symbols["_vela_gpu_source"]))


class Library(Case):
    def places(self, name, **files):
        """The functions that own a kernel in a flagged executable."""
        for file, text in files.items():
            self.write(f"{file}.vel", text)
        self.vela("build", name, "--with-gpu", "-o", "out")
        kernels, source = Image(self.work / "out").kernels()
        # The Metal source holds these kernels and no other.
        self.assertEqual(re.findall(r"(?m)^kernel void (\w+)\(", source), [name for name, _ in kernels])
        return [place for _, place in kernels]

    def with_loop(self):
        call = "fn main() {\n    a = u32s(100000)\n    fill(mut a, u32(3))\n    print(u64(a[7]))\n"
        return NET.replace("fn main() {\n", FILL % "fill" + call)

    @unittest.skipUnless(HTTP, "packages/vela-http is not checked out")
    def test_http(self):
        entry = "import http\n" + GET + FILL % "fill" + MAIN % "    fill(mut a, u32(3))\n    get()\n"
        self.assertEqual(self.places("entry.vel", entry=entry), ["fill"])
        # A program without loops of its own stays an ordinary executable.
        self.assertEqual(self.places("plain.vel", plain="import http\n" + GET + "fn main() { get() }\n"), [])
        self.assertNotIn("Metal", self.libraries(self.work / "out"))

    @unittest.skipUnless(HTTP, "packages/vela-http is not checked out")
    def test_origin_decides(self):
        # The same file name is the user's as an entry. Beside an entry that
        # imports http, the import means the library and the file is unused.
        use = "    fill(mut a, u32(3))\n"
        self.assertEqual(self.places("http.vel", http=FILL % "fill" + MAIN % use), ["fill"])
        self.assertEqual(self.places("entry.vel", entry="import http\n" + GET + MAIN % "    get()\n"), [])

    def test_runtime_modules(self):
        self.assertEqual(self.places("entry.vel", entry=self.with_loop()), ["fill"])
        self.assertEqual(self.places("plain.vel", plain=NET), [])

    def test_project_modules(self):
        # Names close to a library module, and a package of the project.
        package = self.work / "packages/tiles"
        package.mkdir(parents=True)
        (package / "tiles.vel").write_text(FILL % "fill")
        calls = "".join(f"    {m}.fill(mut a, u32(3))\n" for m in ("https", "netx", "tiles"))
        entry = "import https\nimport netx\nimport tiles\n" + MAIN % calls
        found = self.places("entry.vel", entry=entry, https=FILL % "fill", netx=FILL % "fill")
        self.assertEqual(sorted(found), ["https_fill", "netx_fill", "tiles_fill"])
        # The loader refuses names that could pass for the library's.
        for name in ("json_fill", "net_private_fill", "http_fill"):
            entry = self.write("entry.vel", FILL % name + MAIN % f"    {name}(mut a, u32(3))\n")
            self.assertIn(f"reserved identifier {name}", self.vela("build", entry, "--with-gpu", status=1).stderr)

    def test_list_fails_closed(self):
        entry = self.write("entry.vel", self.with_loop())
        self.vela("explain", entry, "--with-gpu")  # refresh the tools
        loader = [TOOLS / "vela-bundle"]
        program = self.write("program.vel", subprocess.check_output([*loader, "--gpu", ROOT, entry], text=True))
        names = subprocess.check_output([*loader, "--names", ROOT, entry], text=True)
        self.assertEqual(names.splitlines(), [f"{name} {name}" for name in ("handle", "fill", "main")])
        self.write("names", names)
        self.write("empty", "")
        self.write("library", "net_private\nnet_private_socketRemember2\nfil\nfill2\nx fill\n")
        for k, (listed, status, count) in enumerate((("names", 0, 1), ("empty", 0, 0), ("library", 0, 0),
                                                     ("missing", 1, None), (".", 1, None))):
            out = [self.work / f"{name}{k}" for name in ("vel", "s", "report")]
            done = subprocess.run([TOOLS / "vela-gpu", program, *out, listed], cwd=self.work, capture_output=True,
                                  text=True)
            self.assertEqual(done.returncode, status, done.stderr)
            if status:
                self.assertFalse(any(path.exists() for path in out))
                continue
            self.assertEqual(out[0].read_text().count("extern fn vx_gpu_"), count, listed)
            self.assertNotIn("net_private", out[2].read_text())
        # Without the argument the tool still plans every function.
        out = [self.work / f"all.{name}" for name in ("vel", "s", "report")]
        subprocess.run([TOOLS / "vela-gpu", program, *out], check=True)
        self.assertRegex(out[2].read_text(), r" accepted vela_k\d+ net_private_")


if __name__ == "__main__":
    unittest.main()
