"""The block masks for \\uXXXX in stream.s, compared with a byte by byte model.

A code that the masks wrongly keep only costs time, so no document shows it.
Here the macro has to leave out exactly the codes that unicode_masks.c does.
"""
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools/darwin"))
import assembly

KERNELS = HERE.parent / "src/arm64"
APPLE = sys.platform == "darwin" and platform.machine() == "arm64"
# void NAME(const uint8_t *text, struct state *, struct result *)
ENTRY = """
.globl _NAME
_NAME:
    stp x19, x30, [sp, #-48]!
    stp x20, x21, [sp, #16]
    stp x22, x23, [sp, #32]
    mov x21, x0
    mov x22, x1
    mov x23, x2
    adrp x1, .Njson_stream_classes
    add x1, x1, :lo12:.Njson_stream_classes
    njson_block_setup x1
    adrp x1, .Njson_stream_unicode_classes
    add x1, x1, :lo12:.Njson_stream_unicode_classes
    ldp q20, q21, [x1]
    movi v22.2d, #0
    mov x1, #0
    mov x5, #0xaaaaaaaaaaaaaaaa
    mov x30, #0
    ldp x6, x7, [x22]
    ldr x8, [x22, #16]
    njson_block_classify x21, x9, x10, x11, x12
    ESCAPES
    njson_sparse_tokens
    and x8, x8, #0x8000000000000000
    stp x6, x7, [x22]
    str x8, [x22, #16]
    uaddlv h0, v22.8b
    fmov w14, s0
    stp x10, x30, [x23]
    stp x1, x14, [x23, #16]
    ldp x20, x21, [sp, #16]
    ldp x22, x23, [sp, #32]
    ldp x19, x30, [sp], #48
    ret
"""


@unittest.skipUnless(APPLE, "Apple Silicon kernels")
class UnicodeMasks(unittest.TestCase):
    def check(self, stream):
        tables = re.search(r"^\.Njson_stream_classes:\n.*?(?=^\.Njson_stream_filter_bits:)", stream, re.S | re.M)[0]
        macros = [re.search(rf"^\.macro {name}\n.*?^\.endm\n", stream, re.S | re.M)[0] for name in ("stream_unicode_classify", "stream_unicode_escapes")]
        source = "".join([(KERNELS / "macros.s").read_text(), "\n.section .rodata\n.p2align 4\n", tables, "\n.text\n.p2align 2\n", *macros,
                          ENTRY.replace("NAME", "new_block").replace("ESCAPES", "stream_unicode_escapes"),
                          ENTRY.replace("NAME", "old_block").replace("ESCAPES", "njson_sparse_escapes x1")])
        with tempfile.TemporaryDirectory() as folder:
            listing, program = Path(folder) / "masks.s", Path(folder) / "masks"
            listing.write_text("\n".join(assembly.apple(source)) + "\n")
            subprocess.run(["clang", "-O2", "-Wall", "-Werror", "-mcpu=apple-m1", HERE / "unicode_masks.c", listing, "-o", program], check=True)
            return subprocess.run([program], capture_output=True, text=True, timeout=300)

    def test_against_the_model(self):
        """Every code at all 64 places, every byte at each place of a code,
        and mixtures. Blocks compared and codes left out, for each part."""
        done = self.check((KERNELS / "stream.s").read_text())
        self.assertEqual((done.returncode, done.stdout), (0, EXPECTED), done.stderr)

    def test_the_model_notices_wrong_masks(self):
        """A surrogate behind another escape of the same block loses its
        offset only in the first five places, and the digit f is no digit."""
        stream = (KERNELS / "stream.s").read_text()
        for right, wrong in (("    orr x16, x16, x17, lsr #3\n", "    lsr x17, x17, #3\n    and x17, x17, #0xffffffffffffffe0\n    orr x16, x16, x17\n"),
                             ("    .byte 128, 34, 34, 34, 42, 162, 34, 0,", "    .byte 128, 34, 34, 34, 42, 162, 0, 0,")):
            self.assertEqual(stream.count(right), 1)
            done = self.check(stream.replace(right, wrong))
            self.assertEqual((done.returncode, done.stdout[:10]), (1, "different:"), done.stderr)


# The valid codes with a digit other than 0 and 5 number 63,472. They go
# behind another escape at 57 places, in small and large digits.
EXPECTED = f"""codes {65536 * 64 * 4} {63472 * 57 * 2}
bytes {256 * 6 * 64 * 8} 1366614
parts {18 ** 3 * 64 * 8} 307888
blocks 8000000 3797246
"""

if __name__ == "__main__":
    unittest.main()
