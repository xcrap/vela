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


BUFFERS = """
fn sum(data: u8[], words: u64[], n: u64) -> Result<u64> {
    if n > words.len { return failure("short input") }
    total = data.len
    for i in 0..data.len { total = total + data[i] }
    for i in 0..n { total = total + words[i] }
    return success(total)
}

fn signed(words: u64[], delta: i64) -> i64 { return i64(words.len) + delta }

fn checked(n: u64) -> Result<u64> {
    if n == 0 { return failure("zero") }
    return success(n)
}
"""

BUFFER_CALLER = r"""
#include "libmath.h"
#include <assert.h>
#include <pthread.h>
#include <sys/mman.h>
#include <unistd.h>

static void *worker(void *unused) {
    const uint64_t weights[] = {7, 11, 13};
    const uint8_t bytes[] = {0, 255, 0, 1};
    for (int i = 0; i < 1000; i++) {
        uint64_t value = 0;
        assert(vela_sum(bytes, 4, weights, 3, 2, &value) == VELA_EXPORT_OK && value == 278);
        assert(vela_offset(-4, 9) == -13);
        assert(vela_checked(0, &value) == VELA_EXPORT_FAILURE && value == 278);
    }
    return NULL;
}

int main(void) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    uint8_t *base = mmap(NULL, page * 2, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    assert(base != MAP_FAILED);
    assert(mprotect(base, page, PROT_NONE) == 0);
    uint8_t *data = base + page;
    data[0] = 9;
    assert(mprotect(data, page, PROT_READ) == 0);
    const uint64_t *words = (const uint64_t *)data;
    uint64_t v = 99;
    int64_t s = 0;
    // The guard page forbids a read before a caller's first element.
    assert(vela_signed(words, 1, -3, &s) == VELA_EXPORT_OK && s == -2);
    assert(vela_sum(data, 1, words, 1, 1, &v) == VELA_EXPORT_OK && v == 19);
    assert(vela_sum(NULL, 0, NULL, 0, 0, &v) == VELA_EXPORT_OK && v == 0);
    assert(vela_checked(UINT64_MAX, &v) == VELA_EXPORT_OK && v == UINT64_MAX);
    assert(vela_sum(data, 1, words, 1, 2, &v) == VELA_EXPORT_FAILURE);
    assert(vela_sum(NULL, 1, words, 1, 1, &v) == VELA_EXPORT_INVALID_ARGUMENT);
    assert(vela_sum(data, 1, NULL, 1, 1, &v) == VELA_EXPORT_INVALID_ARGUMENT);
    assert(vela_sum(base, 1, words, 1, 1, NULL) == VELA_EXPORT_INVALID_ARGUMENT);
    // An invalid second array must be rejected before copying the first.
    assert(vela_sum(base, 1, words, 1UL << 23, 1, &v) == VELA_EXPORT_INVALID_ARGUMENT);
    assert(vela_sum(data, (1UL << 30) + 1, words, 1, 1, &v) == VELA_EXPORT_INVALID_ARGUMENT);
    assert(vela_sum(data, SIZE_MAX, NULL, 0, 0, &v) == VELA_EXPORT_INVALID_ARGUMENT);
    assert(v == UINT64_MAX);
    assert(munmap(base, page * 2) == 0);

    pthread_t threads[4];
    for (int i = 0; i < 4; i++) assert(!pthread_create(&threads[i], NULL, worker, NULL));
    for (int i = 0; i < 4; i++) assert(!pthread_join(threads[i], NULL));
}
"""

SWIFT_CALLER = """
let bytes: [UInt8] = [65, 0, 255]
let words: [UInt64] = [4, 7]
var out: UInt64 = 0
let status = bytes.withUnsafeBufferPointer { b in
    words.withUnsafeBufferPointer { w in
        vela_sum(b.baseAddress, b.count, w.baseAddress, w.count, 2, &out)
    }
}
precondition(status == VELA_EXPORT_OK && out == 334)
precondition(vela_checked(0, &out) == VELA_EXPORT_FAILURE && out == 334)
precondition(vela_sum(nil, 1, nil, 0, 0, &out) == VELA_EXPORT_INVALID_ARGUMENT)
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

    def test_c_buffers_and_results(self):
        self.source.write_text(SOURCE + BUFFERS)
        self.build("sum", "signed", "checked", "offset")
        caller = self.work / "buffers.c"
        caller.write_text(BUFFER_CALLER)
        exe = self.work / "buffers"
        args = ["cc", "-std=gnu11", "-Werror", "-pthread", caller, self.output]
        if LINUX:
            args.extend(["-Xlinker", "-T", "-Xlinker", self.output.with_suffix(".ld")])
        subprocess.run([*args, "-o", exe], cwd=self.work, check=True, timeout=60)
        subprocess.run([exe], cwd=self.work, check=True, timeout=30)

    @unittest.skipUnless(HOST == ("Darwin", "arm64"), "requires Swift on Apple Silicon")
    def test_swift_caller(self):
        self.source.write_text(BUFFERS)
        self.build("sum", "checked")
        caller = self.work / "caller.swift"
        caller.write_text(SWIFT_CALLER)
        exe = self.work / "caller"
        subprocess.run(["swiftc", "-import-objc-header", self.output.with_suffix(".h"),
                        caller, self.output, "-o", exe], cwd=self.work, check=True, timeout=120)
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
            "fn value(mut x: u8[]) -> u64 { return x.len }",
            "fn value(mut x: u64[]) -> u64 { return x.len }",
            "fn value(x: u8[], y: u64[], z: u8[]) -> u64 { return x.len }",
            "fn value(a: u64, b: u64, c: u64, d: u64, e: u64, f: u64) -> Result<u64> { return success(f) }",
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
