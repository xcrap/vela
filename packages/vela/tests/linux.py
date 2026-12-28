"""Darwin cross-link checks. See tools/linux for executable Linux integration checks."""
import os
from pathlib import Path
import shutil
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

TARGET = "aarch64-linux-gnu"
ROOT = VELA.parent


@unittest.skipUnless(sys.platform == "darwin", "Cross-link checks run on the macOS host")
class Linux(NativeCase):
    def cross(self, source, *extra):
        if not shutil.which("zig"):
            self.skipTest("Install Zig for Linux ARM64 cross-link tests")
        out = self.base / "program"
        self.run_cmd(VELA, "build", source, "--target", TARGET, *extra, "-o", out)
        self.assertTrue(os.access(out, os.X_OK))
        data = out.read_bytes()
        self.assertEqual(data[:7], b"\x7fELF\x02\x01\x01")
        self.assertEqual(struct.unpack_from("<HH", data, 16), (3, 183))  # PIE, EM_AARCH64
        entry, base = struct.unpack_from("<QQ", data, 24)
        self.assertGreater(entry, 0)
        stride, count = struct.unpack_from("<HH", data, 54)
        segments = [struct.unpack_from("<IIQQQQQQ", data, base + i * stride) for i in range(count)]
        interp = next(p for p in segments if p[0] == 3)
        self.assertEqual(data[interp[2]:interp[2] + interp[5]], b"/lib/ld-linux-aarch64.so.1\0")
        self.assertTrue(any(p[0] == 1 and p[1] & 1 and p[3] <= entry < p[3] + p[6] for p in segments))
        self.assertFalse(any(p[0] == 0x6474e551 and p[1] & 1 for p in segments))
        return data

    def test_examples(self):
        for source in ["examples/islands/main.vel", "examples/net/main.vel", "examples/net/workers.vel",
                       "examples/handlers.vel", "apps/vela-dashboard/main.vel", "apps/vela-tokens/main.vel"]:
            with self.subTest(source=source):
                self.cross(ROOT / source)
        adapter = ROOT / "examples/native"
        self.cross(adapter / "main.vel", "--native", adapter / "vela.link")

    def test_print_and_callback_abi(self):
        path = self.base / "abi.vel"
        path.write_text("""
fn start(n: u64) -> u64 { return n * 2 }
fn run(f: fn(u64) -> u64, x: u64) -> u64 { return f(x) }
fn main() {
    print(run(start, 15))
    print(-10)
    print(1.75)
    print(text(1.75))
    print(arg(1))
    print(home())
    print(files(".")?)
}
""")
        data = self.cross(path)
        # AAPCS64 variadics use d0 for the first floating argument. Check
        # print(f64) and the snprintf call in the text conversion helper.
        self.assertIn(struct.pack("<I", 0x9e670000), data)  # fmov d0, x0
        self.assertIn(struct.pack("<I", 0xfd4003e0), data)  # ldr d0, [sp]
        self.assertIn(b"vx_user.start\0", data)
        self.assertIn(b"vx_linux_entry\0", data)

    def test_invalid_or_incomplete_sysroot(self):
        src = self.base / "query.vel"
        src.write_text('import sqlite\nfn main() { print(sqlite.query(":memory:", "select 1")?) }')
        out = self.base / "previous"
        out.write_bytes(b"keep")
        for extra, message in [
            ([], "requires --target"),
            (["--target", TARGET], "sqlite3.h"),
        ]:
            result = self.run_cmd(VELA, "build", src, *extra, "--sysroot", self.base,
                                  "-o", out, status=1)
            self.assertIn(message, result.stderr)
            self.assertEqual(out.read_bytes(), b"keep")
        headers = self.base / "usr/include"
        headers.mkdir(parents=True)
        (headers / "sqlite3.h").touch()
        result = self.run_cmd(VELA, "build", src, "--target", TARGET, "--sysroot", self.base,
                              "-o", out, status=1)
        self.assertIn("libsqlite3.so", result.stderr)
        self.assertEqual(out.read_bytes(), b"keep")

    def test_concurrent_server_dependencies_before_cargo(self):
        src = ROOT / "packages/vela-http/examples/secure.vel"
        output = self.base / "old"
        output.write_bytes(b"keep")
        headers = self.base / "usr/include"
        libs = self.base / "usr/lib"
        (headers / "curl").mkdir(parents=True)
        (headers / "openssl").mkdir()
        libs.mkdir()
        for missing in [headers / "curl/curl.h", libs / "libcurl.so",
                        headers / "openssl/sha.h", libs / "libcrypto.so"]:
            result = self.run_cmd(VELA, "build", src, "--target", TARGET, "--sysroot",
                                  self.base, "-o", output, status=1)
            self.assertIn(missing.name, result.stderr)
            self.assertEqual(output.read_bytes(), b"keep")
            missing.touch()

    def test_unsupported_target_and_missing_sysroot(self):
        out = self.base / "previous"
        out.write_bytes(b"keep")
        src = self.base / "example.vel"
        for target, code, error in [
            ("unknown", "fn main() {}", "unsupported target"),
            (TARGET, 'import http\nfn main() { print(http.get("")?) }', "libcurl HTTP client"),
            (TARGET, 'import sqlite\nfn main() { print(sqlite.query(":memory:", "select 1")?) }', "SQLite"),
        ]:
            src.write_text(code)
            result = self.run_cmd(VELA, "build", src, "--target", target, "-o", out, status=1)
            self.assertIn(error, result.stderr)
            self.assertEqual(out.read_bytes(), b"keep")
        result = self.run_cmd(VELA, "build", src, "--target", TARGET, status=1)
        self.assertIn("explicit -o", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
