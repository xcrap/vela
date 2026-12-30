"""Build a static library with the real CLI and consume it from plain C."""
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
HOST = platform.system(), platform.machine()
LINUX = HOST == ("Linux", "x86_64")
SUFFIXES = (".a", ".h", ".ld") if LINUX else (".a", ".h")

SOURCE = """import helper

fn answer() -> u64 { return helper.increment(41) }

fn offset(x: i64, n: u64) -> i64 { return x - i64(n) }

fn combine(a: u64, b: i64, c: u64, d: i64, e: u64, f: i64) -> u64 {
    return a + u64(b) * 2 + c * 3 + u64(d) * 4 + e * 5 + u64(f) * 6
}

fn hidden(x: u64) -> u64 { return x }
"""

CALLER = r"""
#include "libmath.h"
#include "libmath.h"
#include <assert.h>

typedef uint64_t (*combine_fn)(uint64_t, int64_t, uint64_t, int64_t, uint64_t, int64_t);
_Static_assert(_Generic(&vela_combine, combine_fn: 1, default: 0), "combine signature");
_Static_assert(_Generic(&vela_offset, int64_t (*)(int64_t, uint64_t): 1, default: 0), "offset signature");
_Static_assert(_Generic(&vela_answer, uint64_t (*)(void): 1, default: 0), "answer signature");

int main(void) {
    assert(vela_answer() == 42);
    assert(vela_offset(-4, 9) == -13);
    assert(vela_combine(1, -2, 3, -4, 5, -6) == UINT64_MAX - 20);
    assert(vela_offset(INT64_MIN, 0) == INT64_MIN);
    assert(vela_combine(UINT64_MAX, 0, 0, 0, 0, 0) == UINT64_MAX);
    assert(vela_answer() == 42);
    return 0;
}
"""


@unittest.skipUnless(LINUX or HOST == ("Darwin", "arm64"), "requires a native library target")
class Library(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve() / "native library"
        self.work.mkdir()
        self.source = self.work / "math.vel"
        self.output = self.work / "libmath.a"
        self.source.write_text(SOURCE)
        (self.work / "helper.vel").write_text("fn increment(x: u64) -> u64 { return x + 1 }\n")

    def build(self, *exports, reject=False):
        cmd = [ROOT / "vela", "library", self.source]
        for name in exports:
            cmd.extend(["--export", name])
        cmd.extend(["-o", self.output])
        env = dict(os.environ, VELA_DRIVER="self-hosted")
        proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        detail = (cmd, proc.stdout, proc.stderr)
        if reject:
            self.assertGreater(proc.returncode, 0, detail)
            self.assertTrue(proc.stderr.strip(), detail)
        else:
            self.assertEqual(proc.returncode, 0, detail)

    def test_c_caller(self):
        self.build("offset", "answer", "combine")
        header = self.output.with_suffix(".h").read_text()
        self.assertNotIn("vela_hidden", header)
        self.assertNotIn("vela_increment", header)
        self.assertEqual(self.output.read_bytes()[:8], b"!<arch>\n")
        caller = self.work / "caller.c"
        caller.write_text(CALLER)
        exe = self.work / "caller"
        cmd = ["cc", "-std=c11", "-Werror", "-Wstrict-prototypes", caller, self.output]
        if LINUX:
            script = self.output.with_suffix(".ld")
            self.assertTrue(script.is_file())
            cmd.extend(["-Xlinker", "-T", "-Xlinker", script])
        subprocess.run([*cmd, "-o", exe], cwd=self.work, check=True, timeout=60)
        subprocess.run([exe], cwd=self.work, check=True, timeout=10)

    def test_reject_invalid_exports(self):
        for names in ((), ("missing",), ("answer", "missing"), ("answer", "answer"),
                      ("helper.increment",), ("increment",)):
            with self.subTest(names=names):
                self.build(*names, reject=True)
                self.assert_no_outputs()

    def test_reject_unsupported_signatures(self):
        for definition in (
            "fn main() {}\nfn value() -> u64 { return 1 }",
            "fn value() {}",
            "fn value(x: string) -> u64 { return x.len }",
            "fn value(x: u64) -> bool { return x == 0 }",
            "fn value(x: f64) -> f64 { return x }",
            "fn value(mut x: u64) -> u64 { return x }",
            "fn value(a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64) -> u64 { return g }",
        ):
            with self.subTest(definition=definition):
                self.source.write_text(definition + "\n")
                self.build("value", reject=True)
                self.assert_no_outputs()

    def test_reject_invalid_body(self):
        # A valid declaration alone is insufficient to publish a header.
        self.source.write_text("fn value(x: u64) -> u64 { return unknown(x) }\n")
        self.build("value", reject=True)
        self.assert_no_outputs()

    def assert_no_outputs(self, except_path=None):
        for suffix in SUFFIXES:
            path = self.output.with_suffix(suffix)
            if path != except_path:
                self.assertFalse(os.path.lexists(path), path)

    def test_preserve_existing_artifacts(self):
        for suffix in SUFFIXES:
            with self.subTest(suffix=suffix):
                existing = self.output.with_suffix(suffix)
                existing.write_bytes(b"keep this file")
                self.build("answer", reject=True)
                self.assertEqual(existing.read_bytes(), b"keep this file")
                self.assert_no_outputs(existing)
                existing.unlink()

    def test_preserve_dangling_symlink(self):
        target = self.work / "missing"
        header = self.output.with_suffix(".h")
        header.symlink_to(target)
        self.build("answer", reject=True)
        self.assertEqual(Path(os.readlink(header)), target)
        self.assertFalse(target.exists())
        self.assert_no_outputs(header)


if __name__ == "__main__":
    unittest.main(verbosity=2)
