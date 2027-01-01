"""Check the Apple Silicon integer kernels and macros beside unreadable pages."""
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/darwin"))
import assembly

KERNELS = HERE.parent / "src/arm64"
ENTRIES = """
.globl _kernel_digits
_kernel_digits:
    b .Njson_portableDigits
.globl _kernel_fixed
_kernel_fixed:
    b .Njson_portableFixed
.globl _kernel_number_end
_kernel_number_end:
    b .Njson_numberEnd
// Read results are returned through x8.
.globl _macro_integer
_macro_integer:
    mov x1, x0
    njson_integer_setup 13, 14, 15
    njson_integer 1, 2, 3, 4, 13, 14, 15, .Njson_test_more, .Njson_test_other
.Njson_test_value:
    sub x1, x1, x3
    cmp x1, x0
    b.ne .Njson_test_wrong
    stp x2, x3, [x8]
    str xzr, [x8, #16]
    ret
.Njson_test_more:
    njson_integer_more 1, 2, 3, 4, 5, 6, 13, 14, 15, .Njson_test_other
    b .Njson_test_value
.Njson_test_other:
    // The start must be recoverable.
    sub x1, x1, x3
    cmp x1, x0
    b.ne .Njson_test_wrong
    mov x3, #1
    str x3, [x8, #16]
    ret
.Njson_test_wrong:
    brk #1
.globl _macro_bytes
_macro_bytes:
    mov x7, x1
    mov x1, x0
    njson_integer_bytes 1, 7, 2, 3, 4, .Njson_test_other
    b .Njson_test_value
.globl _macro_stop
_macro_stop:
    njson_integer_stop 0, 1, .Njson_test_stop
    mov x0, #0
    ret
.Njson_test_stop:
    mov x0, #1
    ret
"""


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "requires native Apple Silicon")
class Arm64Numbers(unittest.TestCase):
    def test_guard_pages_and_every_following_byte(self):
        with tempfile.TemporaryDirectory() as work:
            listing = Path(work) / "numbers.s"
            source = "".join((KERNELS / name).read_text() for name in ("macros.s", "number.s"))
            # No call here may leave its kernel, so each Vela body is a trap.
            bodies = "".join(f"{label}_body:\n" for label in re.findall(r"^// hook \w+ (\.\w+)$", source, re.M))
            source += ENTRIES + bodies + "    brk #1\n"
            listing.write_text("\n".join(assembly.apple(source)) + "\n")
            program = Path(work) / "numbers"
            subprocess.run(["/usr/bin/clang", "-O2", "-Wall", "-Werror", HERE / "arm64_numbers.c",
                            listing, "-o", program], check=True)
            result = subprocess.run([program], capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertGreater(int(result.stdout.split()[0]), 1_000_000)


if __name__ == "__main__":
    unittest.main()
