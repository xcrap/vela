"""The opt-in native adapter boundary keeps ordinary argument and lifetime checks."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class Adapters(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)

    def invoke(self, source, cmd="check", *args, status=0):
        path = self.directory / "main.vel"
        path.write_text(source)
        result = subprocess.run([ROOT / 'vela', cmd, path, *args], text=True, capture_output=True)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stdout

    def test_native_link(self):
        (self.directory / "codec.vel").write_text("""
extern fn replace(mut data: u8[], x: u64) -> u64
extern fn label(s: string) -> string
""")
        code = """
import codec
fn main() {
    a = [1, 2]
    print(codec.replace(mut a, 17))
    print(a[0])
    print(codec.label("name " + text(a[0])))
}
"""
        graph = json.loads(self.invoke(code, 'map', '--json'))
        replace = next(s for s in graph['symbols'] if s['name'] == 'codec.replace')
        self.assertTrue(replace['signature'].startswith('extern fn'))
        self.assertEqual(replace['callers'], ['main'])
        out = self.invoke(code, 'build', '-o', 'app', status=1)
        self.assertFalse(out)
        self.invoke(code, 'asm', '-o', self.directory / 'main.s')
        (self.directory / 'adapter.c').write_text("""
#include "vela.h"
uint64_t vx_ext_replace(uint8_t *data, uint64_t n, uint64_t x) {
    if (n) data[0] = x;
    return n;
}
const char *vx_ext_label(const char *text) {
    return vx_ok(text, vx_len(text)).value;
}
""")
        subprocess.run(["clang", "-I", ROOT / "packages/vela/src", "main.s", "adapter.c", "-o", "app"],
                       cwd=self.directory, check=True)
        self.assertEqual(subprocess.check_output([self.directory / 'app'], text=True), "2\n17\nname 17\n")

    def test_stack_buffer_and_result(self):
        # The eighth word is a pointer in x7. Its length and the next
        # two arguments must use the exact stack slots expected by Clang.
        code = """
extern fn wide(a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64,
               mut data: u8[], key: string, offset: u64) -> Result
fn main() {
    byteset = [9, 8, 7]
    print(wide(1,2,3,4,5,6,7,mut byteset,"label" + text(8),2)?)
    print(byteset[2])
    print(wide(1,2,3,4,5,6,7,mut byteset,"bad",3)?)
}
"""
        self.invoke(code, 'asm', '-o', self.directory / 'main.s')
        (self.directory / 'adapter.c').write_text("""
#include "vela.h"
vx_result vx_ext_wide(uint64_t a, uint64_t b, uint64_t c, uint64_t d,
                      uint64_t e, uint64_t f, uint64_t g, uint8_t *data,
                      uint64_t len, const char *key, uint64_t offset) {
    if (offset >= len) return vx_error("outside");
    data[offset] = a+b+c+d+e+f+g;
    return vx_ok(key, vx_len(key));
}
""")
        subprocess.run(["clang", "-I", ROOT / "packages/vela/src", "main.s", "adapter.c", "-o", "app"],
                       cwd=self.directory, check=True)
        result = subprocess.run([self.directory / 'app'], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, "label8\n28\n", "outside\n"))

    def test_reject_unsafe_boundaries(self):
        for code, error in [
            ('extern fn main()', 'extern_link'),
            ('extern fn bad() -> bool', 'extern_type'),
            ('extern fn bad(k: dict)', 'extern_type'),
            ('extern fn bad(x: f64)', 'extern_type'),
            ('extern fn f(mut a: u8[])\nfn g(a: u8[]) { f(mut a) }', 'read_only'),
            ('extern fn f(a: u64[], mut b: u64[])\nfn g(mut a: u64[]) { f(a, mut a) }', 'borrow_conflict'),
            ('extern fn f(a: u64[])\nfn g() { a = array(1)\nb = move a\nf(a) }', 'use_after_move'),
        ]:
            with self.subTest(code=code):
                result = json.loads(self.invoke(code, 'check', '--json', status=1))
                self.assertEqual(result['code'], error)
        for module in ['a', 'b']:
            (self.directory / (module + '.vel')).write_text('extern fn echo(i: u64)')
        result = self.invoke('import a\nimport b\nfn main() {}', 'check', '--json', status=1)
        self.assertEqual(json.loads(result)['code'], 'extern_duplicate')

    def test_adapter_result(self):
        code = """
extern fn lookup(key: string) -> Result
fn read(key: string) -> Result {
    record = lookup(key)?
    return success("entry " + record)
}
fn main() {
    for i in 0..1000 {
        result = read("x" + text(i))
        if i == 0 { print(result.error) }
        if i == 999 { print(result.value) }
    }
    print(read("x0")?)
}
"""
        self.invoke(code, 'asm', '-o', self.directory / 'main.s')
        (self.directory / 'adapter.c').write_text("""
#include "vela.h"
#include <string.h>
vx_result vx_ext_lookup(const char *text) {
    return strcmp(text, "x0") ? vx_ok(text, vx_len(text)) : vx_error("missing");
}
""")
        subprocess.run(["clang", "-I", ROOT / "packages/vela/src", "main.s", "adapter.c", "-o", "app"],
                       cwd=self.directory, check=True)
        result = subprocess.run([self.directory / 'app'], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (1, "missing\nentry x999\n", "missing\n"))
        discarded = "extern fn lookup() -> Result\nfn main() { lookup() }"
        result = self.invoke(discarded, "check", "--json", status=1)
        self.assertIn("result", json.loads(result)["code"])

    def test_binary64(self):
        self.assertEqual(self.invoke("""
fn pass(n: u64) -> u64 { return floatBits(fromBits(n)) }
fn main() {
    print(pass(0x7ff800000000003a))
    print(floatBits(-0.0))
    print(fromBits(0x3ff0000000000000))
}
""", 'run'), f"{0x7ff800000000003a}\n{1 << 63}\n1\n")


if __name__ == "__main__":
    unittest.main()
