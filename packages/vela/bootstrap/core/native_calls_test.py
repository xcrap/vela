"""Check the explicit native boundary and its Linux C bridge."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from toolchain import BIN, EMULATE, ROOT, X86


class NativeCalls(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.entry = self.work / "main.vel"
        self.flat = self.work / "combined.vel"
        self.runner = [shutil.which("qemu-aarch64"), "-L", "/"] if EMULATE else []

    def invoke(self, tool, *args, status=0):
        proc = subprocess.run([*self.runner, BIN / tool, *args], capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(proc.returncode, status, (args, proc.stderr[-1000:]))
        return proc.stdout

    def emit(self, source, mode="--native", status=0):
        self.entry.write_text(source)
        self.flat.write_text(self.invoke("vela-bundle", mode, ROOT, self.entry))
        return self.invoke("vela-core", "--native", self.flat, status=status)

    def test_native(self):
        (self.work / "helper.vel").write_text("""
extern fn transform(input: u8[], mut output: u8[], mode: u64) -> u64
extern fn count(path: string) -> Result<u64>
extern fn title(path: string) -> Result
extern fn fill(buffer: u64[], mut scratch: u64[])
""")
        assembly = self.emit("""
import helper
fn main() {
    a = [0,1,2]
    b = heap(8)
    print(helper.transform(view(a, 1, 2), mut b, 7))
    print(helper.count("abc")?)
    print(helper.title("xyz")?)
    x = array(8)
    y = array(4)
    helper.fill(x, mut y)
}
""")
        for label in ("vx_native_ubBu_transform", "vx_native_cs_count",
                      "vx_native_rs_title", "vx_native_vwW_fill"):
            self.assertEqual(assembly.count(label + ":"), 1)
            self.assertIn(label + ":\nb " + label + "\n", assembly)
            self.assertIn("bl " + label + "\n", assembly)
        for mode in ("--hosted", "--inspect", "--sqlite"):
            self.invoke("vela-bundle", mode, ROOT, self.entry, status=1)
        self.invoke("vela-core", "--hosted", self.flat, status=1)

    @unittest.skipUnless(X86 and sys.platform == "linux" and shutil.which("cc"),
                         "the C bridge requires native x86-64 Linux")
    def test_round_trip(self):
        # The seventh scalar and the expanded buffer, string and offset
        # cross the SysV register boundary. Read back the mutated storage.
        listing = self.emit("""
extern fn wide(a: u64,b: u64,c: u64,d: u64,e: u64,f: u64,g: u64, mut data: u8[], key: string, offset: u64) -> Result
extern fn make() -> u8[]
extern fn sumPair(input: u8[]) -> Result<u64>
fn main() {
    data = make()
    print(data.len)
    print(wide(1,2,3,4,5,6,7,mut data,"label" + text(8),2)?)
    print(data[2])
    print(sumPair(view(data, 0, 2))?)
    badCount = sumPair(data)
    print(badCount.error)
    badOffset = wide(1,2,3,4,5,6,7,mut data,"bad",3)
    print(badOffset.error)
}
""")
        asm = self.work / "main.s"
        asm.write_text(listing)
        kernel = self.work / "runtime.s"
        with kernel.open("wb") as stream:
            subprocess.run(["sh", Path(__file__).with_name("runtime.sh")], check=True, stdout=stream)
        image = self.work / "main.elf"
        self.invoke("vela-core-link", asm, "-o", image, "--kernel", kernel)
        obj = self.work / "main.o"
        tools = ROOT / "tools/linux"
        subprocess.run([sys.executable, "-B", tools / "bridge.py", image, obj, "--main"], check=True)
        adapter = self.work / "adapter.c"
        adapter.write_text("""
#include "vela.h"
#include <stdlib.h>
#include <string.h>
vx_buffer vx_ext_make(void) {
    uint8_t *p = malloc(3);
    p[0] = 9; p[1] = 8; p[2] = 7;
    return (vx_buffer){p, 3};
}
vx_result vx_ext_wide(uint64_t a, uint64_t b, uint64_t c, uint64_t d,
                      uint64_t e, uint64_t f, uint64_t g, uint8_t *data,
                      uint64_t len, const char *key, uint64_t offset) {
    if (vx_len(key) != strlen(key)) abort();
    if (offset >= len) return vx_error("outside");
    data[offset] = a+b+c+d+e+f+g;
    return vx_ok(key, vx_len(key));
}
vx_count vx_ext_sumPair(const uint8_t *data, uint64_t len) {
    if (len != 2) return (vx_count){0, vx_error("size").error};
    return (vx_count){data[0] + data[1], NULL};
}
""")
        exe = self.work / "program"
        subprocess.run(["cc", "-O2", "-I", ROOT / "packages/vela/src", obj, adapter,
                        tools / "adapters.s", "-Xlinker", "-T", "-Xlinker", str(obj) + ".ld",
                        "-lm", "-o", exe], check=True)
        result = subprocess.run([exe], capture_output=True, text=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, "3\nlabel8\n28\n17\nsize\noutside\n", ""))

    def test_sql(self):
        source = """
import sqlite
fn main() {
    print(sqlite.exec("p", "s")?)
    print(sqlite.query("p", "s", "a")?)
    print(sqlite.batch("p", "s", "a", "b", "c", "d")?)
    print(sqlite.scan("p", "s", "a", "b")?)
    print(sqlite.exec("p", "s")?)
}
"""
        assembly = self.emit(source, "--sqlite")
        self.assertEqual(assembly, self.emit(source))
        for mode, count in enumerate([2, 3, 6, 4]):
            label = f"vx_sql_{mode}_{count}"
            self.assertEqual(assembly.count(label + ":"), 1)
            self.assertIn(label + ":\nb " + label + "\n", assembly)
            self.assertEqual(assembly.count("bl " + label + "\n"), 2 if not mode else 1)
        self.invoke("vela-bundle", "--hosted", ROOT, self.entry, status=1)
        self.emit('import sqlite\nfn main() { print(sqlite.exec("p")?) }', "--sqlite", status=1)

    def test_socket_slot(self):
        listing = self.emit("""
import net
extern fn watch(mut slot: Socket, id: u64) -> Result<u64>
fn main() {
    slot = net.socket()
    print(watch(mut slot, 7)?)
}
""")
        self.assertIn("vx_native_cSu_watch:\nb vx_native_cSu_watch\n", listing)
        self.assertIn("bl vx_native_cSu_watch\n", listing)

    def test_invalid_native(self):
        for source in (
            "extern fn wrong() -> bool\nfn main() {}",
            "extern fn wrong(a: f64)\nfn main() {}",
            "extern fn watch(s: Socket)\nfn main() {}",
            "extern fn watch() -> Socket\nfn main() {}",
            "import net\nextern fn watch(mut s: Socket)\nfn main() { s = net.socket()\nwatch(s) }",
            "import net\nextern fn watch(mut s: Socket, mut t: Socket)\nfn main() { s = net.socket()\nwatch(mut s, mut s) }",
            "extern fn write(mut a: u8[], b: u8[])\nfn main() { a = [1]\nwrite(mut a, a) }",
            "extern fn emit(mut a: u8[])\nfn main() { a = [1]\nemit(a) }",
            "extern fn bad(" + ", ".join(f"x{i}: u64" for i in range(13)) + ")\nfn main() {}",
        ):
            with self.subTest(source=source):
                self.emit(source, status=1)
        for source in ("extern fn probe()", "extern fn main()", "extern fn sql_1_2()\nfn main() {}",
                       "extern fn linuxsys_osPid() -> u64\nfn main() {}"):
            with self.subTest(source=source):
                self.entry.write_text(source)
                self.invoke("vela-bundle", "--native", ROOT, self.entry, status=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
