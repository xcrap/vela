"""Exercise the Vela x86-64 native bridge and the native string ABI."""
import ctypes
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest

import bridge
import native

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "packages/vela/bootstrap/core"
LINKER = ROOT / ".build/x86_64/vela-core-link"

# Tiny checked-dialect fixture. The first call uses all six integer
# registers. The other direction deliberately crosses the register limit.
PROGRAM = """
.text
user_9600_six:
    add x0, x0, x1
    add x0, x0, x2
    add x0, x0, x3
    add x0, x0, x4
    add x0, x0, x5
    ret
user_9600_array:
    ldur x1, [x0, #-8]
    ldr x0, [x0]
    add x0, x0, x1
    ret
vc_main:
    stp x29, x30, [sp, #-16]!
    mov x0, #1
    bl vc_arg
    bl vx_native_rs_copy
    cbnz x1, vc_trap
    bl vc_print
    mov x0, #2
    bl vc_arg
    bl vx_native_rs_copy
    cbz x1, vc_trap
    mov x0, x1
    bl vc_print
    mov x0, #4
    mov x1, #2
    mov x2, #17
    mov x3, #19
    mov x4, #23
    mov x5, #91
    mov x6, #52
    mov x7, #84
    bl vx_native_cuuuuuuuu_check
    cbnz x1, vc_trap
    cmp x0, #27
    b.ne vc_trap
    bl vx_native_b_get
    bl vc_print
    ldp x29, x30, [sp], #16
    ret
vx_native_rs_copy:
    b vx_native_rs_copy
vx_native_cuuuuuuuu_check:
    b vx_native_cuuuuuuuu_check
vx_native_b_get:
    b vx_native_b_get
"""

HOST = """
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include "vela.h"
typedef uint64_t word;
vx_result vx_ext_copy(const char *s) {
    if (!strcmp(s,"err")) return vx_error("error");
    return vx_ok(s, vx_len(s));
}
vx_count vx_ext_check(word a, word b, word c, word d, word e, word f, word g, word h) {
    assert(a==4 && b==2 && c==17 && d==19 && e==23 && f==91 && g==52 && h==84);
    return (vx_count){27, vx_ok("",0).error};
}
vx_buffer vx_ext_get(void) {
    printf("flushed");
    uint8_t *p = malloc(7);
    memcpy(p, "buffer!", 7);
    return (vx_buffer){p, 7};
}
#ifdef LIBRARY
extern word six(word,word,word,word,word,word) __asm__("vx_user.six");
extern word array(const word *, word) __asm__("vx_user.array");
int main(void) {
    // Reject a truncated codepoint, overlong encoding, surrogate, NUL and
    // a scalar outside the Unicode range even without any vector headers.
    const char *invalid[] = {"\\xf0\\x9f", "\\xc0\\x80", "\\xed\\xa0\\x80", "", "\\xf4\\x90\\x80\\x80"};
    size_t sizes[] = {2, 2, 3, 1, 4};
    for (size_t i = 0; i < 5; i++) {
        vx_result r = vx_ok(invalid[i], sizes[i]);
        assert(vx_len(r.error));
        vx_release(r.error);
    }
    word v[] = {2, 58, 60};
    assert(six(1,2,3,4,5,6) == 21);
    assert(array(&v[1], 2) == 60);
    assert(six(23,1,7,9,0,10) == 50);
}
#endif
"""


@unittest.skipUnless((platform.system(), platform.machine()) == ('Linux', 'x86_64'),
                     "requires native Linux x86-64")
class Bridge(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name) / "link with spaces"
        self.work.mkdir()
        (self.work / 'code.s').write_text(PROGRAM)
        (self.work / 'host.c').write_text(HOST)
        with (self.work / 'runtime.s').open('wb') as out:
            subprocess.run(['sh', CORE / 'runtime.sh'], stdout=out, check=True)
        self.image = self.work / 'image'
        subprocess.run([LINKER, 'code.s', '-o', 'image', '--kernel', 'runtime.s'],
                       cwd=self.work, check=True)

    def executable(self, library=False):
        obj = self.work / 'linked.o'
        bridge.build(self.image, obj, main=not library,
                     functions=['six:uuuuuu', 'array:w'] if library else [])
        exe = self.work / 'program'
        opts = ['-DLIBRARY'] if library else []
        subprocess.run(['cc', '-O2', '-I', ROOT / 'packages/vela/src', *opts, 'host.c', obj,
                        Path(__file__).with_name('adapters.s').resolve(), '-Wl,--gc-sections',
                        '-Xlinker', '-T', '-Xlinker', str(obj)+'.ld', '-o', exe],
                       cwd=self.work, check=True)
        segments = subprocess.check_output(['readelf', '-lW', exe], text=True)
        self.assertNotIn('RWE', segments)
        return exe

    @unittest.skipUnless(shutil.which("cc"), "C caller requires cc")
    def test_application(self):
        out = subprocess.check_output([self.executable(), 'Olá', 'err'], timeout=10)
        self.assertEqual(out, "Olá\nerror\nbuffer!\nflushed".encode())

    @unittest.skipUnless(shutil.which("cc"), "C caller requires cc")
    def test_library(self):
        subprocess.run([self.executable(library=True)], check=True, timeout=10)

    def test_malformed_placeholder(self):
        data = bytearray(self.image.read_bytes())
        _, _, _, names = bridge.image(data)
        data[names['vx_native_b_get']] = 0
        self.image.write_bytes(data)
        with self.assertRaisesRegex(ValueError, 'invalid Vela native import'):
            self.executable()

    def test_text_adapters(self):
        class Result(ctypes.Structure):
            _fields_ = [("value", ctypes.c_void_p), ("error", ctypes.c_void_p)]

        def contents(ptr):
            length = ctypes.c_uint64.from_address(ptr - 8).value
            return ctypes.string_at(ptr, length + 1)

        valid = [b"", b"ascii", "\x7f\u0080\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffff".encode()]
        invalid = [b"\x00", b"a\x00b", b"\x80", b"\xc0\x80", b"\xc2", b"\xe0\x9f\xbf",
                   b"\xed\xa0\x80", b"\xf0\x8f\xbf\xbf", b"\xf4\x90\x80\x80",
                   b"\xf5\x80\x80\x80", b"\xf0\x9f\x8c", b"\xe2.\x80"]
        for mode in ("static", "host"):
            obj = self.work / (mode + ".o")
            lib = self.work / (mode + ".so")
            definitions = ["VELA_STATIC"] if mode == "static" else []
            native.assemble(Path(__file__).with_name("adapters.s"), obj, *definitions)
            libs = [] if mode == "static" else ["-l:libc.so.6"]
            subprocess.run(["ld", "-shared", "--no-undefined", obj, *libs, "-o", lib], check=True)
            api = ctypes.CDLL(str(lib))
            api.vx_utf8.argtypes = api.vx_ok.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
            api.vx_error.argtypes = [ctypes.c_char_p]
            api.vx_ok.restype = api.vx_error.restype = Result
            api.vx_retain.argtypes = api.vx_release.argtypes = [ctypes.c_void_p]
            api.vx_retain.restype = api.vx_release.restype = None
            for data in valid + invalid:
                with self.subTest(mode=mode, data=data):
                    source = ctypes.create_string_buffer(data)
                    self.assertEqual(api.vx_utf8(source, len(data)), int(data in valid))
                    pair = api.vx_ok(source, len(data))
                    source[0] = 0  # The result owns a separate copy.
                    api.vx_retain(pair.value)
                    api.vx_release(pair.value)
                    self.assertEqual(contents(pair.value), data + b"\0" if data in valid else b"\0")
                    self.assertEqual(contents(pair.error), b"\0" if data in valid
                                     else b"expected NUL-free UTF-8 text\0")
                    api.vx_release(pair.value)
                    api.vx_release(pair.error)
            for message in (None, b"", b"\xff", b"fault"):
                pair = api.vx_error(message)
                self.assertEqual(contents(pair.value), b"\0")
                self.assertEqual(contents(pair.error), b"fault\0" if message == b"fault"
                                 else b"operation failed\0")
                api.vx_release(pair.value)
                api.vx_release(pair.error)


if __name__ == "__main__":
    unittest.main()
