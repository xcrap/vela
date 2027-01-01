"""Check the Apple Silicon record kernel beside unreadable pages."""
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/darwin"))
import assembly

KERNELS = HERE.parent / "src/arm64"
# Every register that a function must preserve holds a known value.
ENTRIES = """
// A Vela body may change every register that a caller has to save.
.macro test_body function
    stp x29, x30, [sp, #-16]!
    bl \\function
    ldp x29, x30, [sp], #16
    .irp r, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17
    mov x\\r, #-3
    .endr
    .irp r, 0, 1, 2, 3, 4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31
    fmov d\\r, x17
    .endr
    ret
.endm
.Njson_portableRepeat_body:
    test_body _body_repeat
.Njson_portableScan_body:
    test_body _body_scan
.Njson_portableRepeats_body:
    b _body_repeats
.globl _kernel_repeats
_kernel_repeats:
    stp x29, x30, [sp, #-176]!
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    stp d8, d9, [sp, #96]
    stp d10, d11, [sp, #112]
    stp d12, d13, [sp, #128]
    stp d14, d15, [sp, #144]
    mov x29, sp
    .irp r, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28
    mov x\\r, #(1000 + \\r)
    .endr
    .irp r, 8, 9, 10, 11, 12, 13, 14, 15
    fmov d\\r, x\\()2\\()0
    .endr
    bl .Njson_portableRepeats
    mov x9, sp
    cmp x9, x29
    b.ne .Njson_test_changed
    .irp r, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28
    cmp x\\r, #(1000 + \\r)
    b.ne .Njson_test_changed
    .endr
    .irp r, 8, 9, 10, 11, 12, 13, 14, 15
    fmov x9, d\\r
    cmp x9, x20
    b.ne .Njson_test_changed
    .endr
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp d8, d9, [sp, #96]
    ldp d10, d11, [sp, #112]
    ldp d12, d13, [sp, #128]
    ldp d14, d15, [sp, #144]
    ldp x29, x30, [sp], #176
    ret
.Njson_test_changed:
    brk #1
"""


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "requires native Apple Silicon")
class Arm64Rows(unittest.TestCase):
    def test_against_model_beside_guard_pages(self):
        rounds = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].isdigit() else "60000"
        with tempfile.TemporaryDirectory() as work:
            listing = Path(work) / "rows.s"
            source = "".join((KERNELS / name).read_text() for name in ("macros.s", "row.s"))
            listing.write_text("\n".join(assembly.apple(source + ENTRIES)) + "\n")
            program = Path(work) / "rows"
            subprocess.run(["/usr/bin/clang", "-O2", "-Wall", "-Werror", "-Wno-format",
                            HERE / "arm64_rows.c", listing, "-o", program], check=True)
            result = subprocess.run([program, rounds], capture_output=True, text=True, errors="replace")
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            print(result.stdout, end="")
            rows, slow, refused, stops = (int(word) for word in result.stdout.split() if word.isdigit())
            # Most records must take the vector path, and some of each other kind.
            self.assertGreater(rows, 5 * slow)
            self.assertTrue(slow and refused and stops)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
