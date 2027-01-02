"""Exercise opt-in Apple Silicon links. The C ownership test also runs on Linux."""
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "tools/darwin"
SDK = ROOT / "packages/vela/src"


class Ownership(unittest.TestCase):
    def test_return_values(self):
        # Substitute a heap copy for the arena so this runs without an SDK.
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            source = path / "test.c"
            source.write_text(r'''
#include <assert.h>
#include "adapter.c"
void *vx_darwin_copy(const void *p, size_t n) {
    char *result = calloc(n + 1, 1);
    return memcpy(result, p, n);
}
int main(void) {
    vx_result word = vx_ok("Pico", 4);
    vx_retain(word.value);
    vx_result result = vx_darwin_take_result(word);
    assert(!result.error && !strcmp(result.value, "Pico") && result.value != word.value);
    vx_release(word.value);
    free((void *)result.value);
    result = vx_darwin_take_result(vx_ok("\xff", 1));
    assert(!result.value && strstr(result.error, "UTF-8"));
    free((void *)result.error);
    vx_count count = vx_darwin_take_count((vx_count){42, vx_ok("", 0).error});
    assert(count.value == 42 && !count.error);
    count = vx_darwin_take_count((vx_count){0, vx_error("outside").error});
    assert(!strcmp(count.error, "outside"));
    free((void *)count.error);
    uint8_t *p = malloc(3);
    memcpy(p, "a\0b", 3);
    uint8_t *buf = vx_darwin_take_buffer((vx_buffer){p, 3});
    assert(!memcmp(buf, "a\0b", 3));
    free(buf);
}
''')
            exe = path / "test"
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-I", SDK, "-I", HERE,
                            source, "-o", exe], check=True, timeout=30)
            subprocess.run([exe], check=True, timeout=10)


@unittest.skipUnless((platform.system(), platform.machine()) == ("Darwin", "arm64"),
                     "requires Apple Silicon and the pinned UI package")
class Native(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve() / "native inputs"
        self.work.mkdir()
        self.src = self.work / "main.vel"
        self.link = self.work / "app.link"
        self.exe = self.work / "test program"
        self.env = dict(os.environ, VELA_DRIVER="default", VELA_STAGE="0")

    def invoke(self, *args, reject=False):
        proc = subprocess.run([ROOT / "vela", *args], cwd=self.work, env=self.env,
                              text=True, capture_output=True, timeout=180)
        if reject:
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr)
            return proc.stderr
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def build_run(self, *args):
        self.invoke("build", self.src, *args, "-o", self.exe)
        return subprocess.check_output([self.exe], cwd=self.work, text=True, timeout=10)

    def test_plain_c_and_sdk_reuse(self):
        example = ROOT / "examples/native"
        self.env.pop("SDKROOT", None)
        self.assertEqual(self.invoke("run", example / "main.vel", "--native", example / "vela.link"), "Pico\n")
        core = ROOT / ".build/darwin-arm64/vela-core"
        inode = core.stat().st_ino
        self.env["SDKROOT"] = subprocess.check_output(
            ["xcrun", "--sdk", "macosx", "--show-sdk-path"], text=True).strip()
        self.invoke("check", example / "main.vel")
        self.assertEqual(core.stat().st_ino, inode)

    def test_ui_sqlite(self):
        # Before the fix a completed build jumped to itself on the first query.
        self.src.write_text('''import sqlite
extern fn uiNanoseconds() -> u64
fn main() {
    if uiNanoseconds() == 0 { fail("missing UI clock") }
    print(sqlite.query(":memory:", "SELECT 1 AS n")?)
}
''')
        self.assertEqual(self.build_run("--package", "ui"), '[{"n":1}]\n')

    def test_objective_c_with_sqlite_and_ui(self):
        headers = self.work / "app headers"
        headers.mkdir()
        (headers / "greeting.h").write_text('#define GREETING @"Pico"\n')
        (self.work / "greeting file.m").write_text('''#import <Foundation/Foundation.h>
#include "vela.h"
#include "greeting.h"
vx_result vx_ext_greeting(void) {
    @autoreleasepool {
        return vx_ok(GREETING.UTF8String, [GREETING lengthOfBytesUsingEncoding:NSUTF8StringEncoding]);
    }
}
''')
        self.link.write_text("input greeting file.m\nframework Foundation\ninclude app headers\nmacos-min 12.0\n")
        self.src.write_text('''import sqlite
extern fn greeting() -> Result
extern fn uiNanoseconds() -> u64
fn main() {
    if uiNanoseconds() == 0 { fail("missing UI clock") }
    print(sqlite.query(":memory:", "SELECT ? AS name", greeting()?)?)
}
''')
        self.invoke("build", self.src, "--package", "ui", "-o", self.exe, reject=True)
        for flags in (("--native", self.link, "--package", "ui"), ("--package", "ui", "--native", self.link)):
            self.assertEqual(self.build_run(*flags), '[{"name":"Pico"}]\n')
            info = subprocess.check_output(["xcrun", "vtool", "-show-build", self.exe], text=True)
            self.assertRegex(info, r"minos\s+12\.0\b")

    def test_stack_and_owned_results(self):
        self.src.write_text('''extern fn fresh() -> u8[]
extern fn wide(a:u64, b:u64, c:u64, d:u64, e:u64, f:u64, g:u64, mut data:u8[], input:u64[]) -> Result<u64>
fn main() {
    data = fresh()
    words = array(2)
    words[1] = 14
    print(wide(1,2,3,4,5,6,7,mut data,words)?)
    print(data[2])
    short = array(0)
    result = wide(1,2,3,4,5,6,7,mut data,short)
    print(result.error)
}
''')
        (self.work / "wide.c").write_text('''#include "vela.h"
#include <stdlib.h>
vx_buffer vx_ext_fresh(void) { return (vx_buffer){calloc(3, 1), 3}; }
vx_count vx_ext_wide(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e,
                     uint64_t f, uint64_t g, uint8_t *data, uint64_t n, const uint64_t *words, uint64_t length) {
    if (n != 3 || length != 2) return (vx_count){0, vx_error("size").error};
    data[2] = a+b+c+d+e+f+g;
    return (vx_count){data[2] + words[1], NULL};
}
''')
        self.link.write_text("input wide.c\n")
        self.assertEqual(self.build_run("--native", self.link), "42\n28\nsize\n")

    def test_bad_manifest_and_missing_symbol(self):
        self.src.write_text("extern fn absent() -> u64\nfn main() { print(absent()) }\n")
        self.invoke("build", self.src, "-o", self.exe, reject=True)
        for setting in ("framework -Xlinker", "macos-min 10.1", "macos-min 12.0 -g",
                        "macos-min 12.0\nmacos-min 13.0", "input missing.m", "library m"):
            self.link.write_text(setting + "\n")
            self.invoke("build", self.src, "--native", self.link, "-o", self.exe, reject=True)
            self.assertFalse(self.exe.exists())
        self.invoke("build", self.src, "--native", self.link, "-o", self.link, reject=True)
        self.assertEqual(self.link.read_text(), "library m\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
