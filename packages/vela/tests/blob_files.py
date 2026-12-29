"""Checked whole-file binary I/O in the ordinary and managed runtimes."""
import json
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

COPY = """
struct Packet { body: Blob }

fn load(path: string) -> Result<Blob> {
    return readBlob(path)
}

fn main() {
    original = load(arg(1))?
    packet = Packet(original)
    writeBlob(arg(2), packet.body)?
    if readBlob(arg(2))? != original { fail("round trip") }
    text = readFile(arg(2))
    print(text.ok)
    print(original.len)
}
"""
# A reachable HTTP function selects the hosted assembly runtime. No network I/O.
MANAGED = "import http\n" + COPY.replace("fn main() {", """fn main() {
    if arg(1) == "" { print(http.statusCode(arg(1))) }""")
TARGET = "aarch64-linux-freestanding"


class BlobFiles(NativeCase):
    def round_trips(self, exe):
        source = self.base / "São Miguel.bin"
        dest = self.base / "out.bin"
        cases = [(bytes(range(256)) * 129 + b"\0\xff", False), (b"\x80", False), (b"", True),
                 (b"\0", False), (b"abc\0\xff", False), ("Açores".encode(), True)]
        for data, valid_text in cases:
            with self.subTest(length=len(data), valid_text=valid_text):
                source.write_bytes(data)
                result = self.run_cmd(exe, source, dest)
                self.assertEqual(result.stdout, f"{str(valid_text).lower()}\n{len(data)}\n")
                self.assertEqual(dest.read_bytes(), data)
        # A non-seekable input needs multiple reads and allocation growth.
        data = bytes(range(256)) * 257
        result = subprocess.run([exe, "/dev/stdin", dest], input=data, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(dest.read_bytes(), data)
        missing = self.base / "missing"
        for src, dst, bad in [(missing, dest, missing), (self.base, dest, self.base),
                              (source, self.base, self.base)]:
            err = self.run_cmd(exe, src, dst, status=1).stderr
            self.assertIn(str(bad), err)
        self.assertEqual(dest.read_bytes(), data)

        # The file opens successfully, then the child hits its file size limit.
        # Suppress the signal so the runtime must report a short write or flush.
        source.write_bytes(data)
        partial = self.base / "partial"
        result = self.run_cmd("sh", "-c", 'trap "" XFSZ && ulimit -f 1 && exec "$@"',
                              "limited-copy", exe, source, partial, status=1)
        self.assertIn(str(partial), result.stderr)
        self.assertLess(partial.stat().st_size, len(data))

    def test_example(self):
        src = VELA.parent / "examples" / "blob_copy.vel"
        data = bytes(range(256))
        (self.base / "original").write_bytes(data)
        result = self.run_cmd(VELA, "run", src, "--", "original", "copy")
        self.assertEqual(result.stdout, "256\n")
        self.assertEqual((self.base / "copy").read_bytes(), data)

    def test_builtins_in_imported_module(self):
        # Both name resolvers must leave built-ins unqualified in dependencies.
        (self.base / "storage.vel").write_text("""
fn copy(src: string, dst: string) -> Result {
    return writeBlob(dst, readBlob(src)?)
}
""")
        exe = self.build('import storage\nfn main() { storage.copy("src", "dst")? }')
        data = b"\0\x80\xff"
        (self.base / "src").write_bytes(data)
        self.run_cmd(exe)
        self.assertEqual((self.base / "dst").read_bytes(), data)

    def test_round_trip(self):
        self.round_trips(self.build(COPY))
        graph = json.loads(self.run_cmd(VELA, "map", "example.vel", "--json").stdout)
        main = next(item for item in graph["symbols"] if item["name"] == "main")
        self.assertTrue({"readBlob", "writeBlob"}.issubset(main["builtins"]))

    def test_managed_round_trip(self):
        self.round_trips(self.build(MANAGED))

    @unittest.skipUnless(platform.machine() == "aarch64" or shutil.which("ld.lld")
                         or Path("/opt/homebrew/opt/lld@22/bin/ld.lld").is_file(), "needs ld.lld")
    def test_static_round_trip(self):
        src = self.base / "copy.vel"
        src.write_text(COPY)
        exe = self.base / "copy"
        self.run_cmd(VELA, "build", src, "--target", TARGET, "-o", exe)
        self.assertIn(b"_vx_read_blob", exe.read_bytes())
        self.assertEqual(exe.read_bytes()[18:20], b"\xb7\0")  # EM_AARCH64
        if sys.platform == "linux" and platform.machine() == "aarch64":
            self.round_trips(exe)

    def test_fallible_results_and_text_boundary(self):
        exe = self.build("""
fn main() {
    data = [0, 255, 65]
    writeBlob("data", freeze(data))?
    old = readBlob("data")
    saved = old
    old = readBlob("missing")
    empty = old.value
    if old.ok || old.error == "" || empty.len != 0 { fail("bad read result") }
    text = readFile("data")
    if text.ok { fail("binary as text") }
    failed = writeBlob(".", saved.value)
    if failed.ok || failed.error == "" { fail("bad write result") }
    writeBlob("copy", readBlob("data")?)?
    writeFile("data", "Pico")?
    if readFile("data")? != "Pico" { fail("text round trip") }
    writeBlob("saved", saved.value)?
}
""")
        self.run_cmd(exe)
        for file in ("copy", "saved"):
            self.assertEqual((self.base / file).read_bytes(), b"\0\xffA")

    def test_suggest_binary_builtins(self):
        for name in ("readBlob", "writeBlob"):
            (self.base / "typo.vel").write_text('fn main() { ' + name + 'b("file") }')
            result = self.run_cmd(VELA, "check", "typo.vel", "--json", status=1)
            err = json.loads(result.stdout)
            self.assertEqual(err["code"], "unknown_function")
            self.assertIn(name, err["hint"])

    def test_diagnostics(self):
        for body, code in [
            ('readBlob("x")', "unused_result"),
            ('writeBlob("x", b)', "unused_result"),
            ('writeBlob("x", "text")?', "type_mismatch"),
            ('writeFile("x", b)?', "type_mismatch"),
            ('writeBlob("x", mut b)?', "borrow_mode"),
            ('writeBlob("x")?', "arity"),
            ('readBlob(42)?', "type_mismatch"),
            ('b[0] = 9', "read_only"),
        ]:
            with self.subTest(body=body):
                (self.base / "bad.vel").write_text('fn main() {\nb = readBlob("in")?\n' + body + '\n}')
                result = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(result.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
