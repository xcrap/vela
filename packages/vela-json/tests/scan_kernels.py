"""Apple Silicon whitespace kernel and token window macros beside unreadable pages."""
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools/darwin"))
import assembly

KERNELS = HERE.parent / "src/arm64"
APPLE = sys.platform == "darwin" and platform.machine() == "arm64"
ENTRIES = """
.globl _kernel_skip
_kernel_skip:
    b .Njson_skip
.section .rodata
.p2align 4
.Njson_test_classes:
    njson_block_table
.text
.p2align 2
.globl _macro_window
_macro_window:
    adrp x9, .Njson_test_classes
    add x9, x9, :lo12:.Njson_test_classes
    njson_block_setup x9
    stp x4, x2, [sp, #-16]!
    mov x10, x4
    ldp x4, x5, [x10]
    ldp x6, x7, [x10, #16]
    ldr x8, [x10, #32]
    njson_window x0, 4, x3, x1, x2, x5, x6, x7, x8
    ldp x10, x9, [sp], #16
    stp x4, x5, [x10]
    stp x6, x7, [x10, #16]
    str x8, [x10, #32]
    sub x0, x2, x9
    lsr x0, x0, #2
    ret
"""


@unittest.skipUnless(APPLE, "Apple Silicon kernels")
class ScanKernels(unittest.TestCase):
    def check(self, scan):
        source = (KERNELS / "macros.s").read_text() + scan + ENTRIES
        with tempfile.TemporaryDirectory() as folder:
            listing, program = Path(folder) / "scan.s", Path(folder) / "scan"
            listing.write_text("\n".join(assembly.apple(source)) + "\n")
            subprocess.run(["clang", "-O2", "-Wall", "-Werror", "-mcpu=apple-m1", HERE / "scan_kernels.c", listing,
                            "-o", program], check=True)
            return subprocess.run([program], capture_output=True, text=True, timeout=120)

    def test_against_scalar_references(self):
        p = self.check((KERNELS / "scan.s").read_text())
        self.assertEqual((p.returncode, p.stdout), (0, "ok\n"), p.stderr)

    def test_reference_notices_a_wrong_kernel(self):
        """Losing the control byte test must fail, or the check proves nothing."""
        source = (KERNELS / "scan.s").read_text()
        broken = source.replace("    cbnz w5, .Njson_scan_skip_tail\n", "")
        self.assertNotEqual(source, broken)
        self.assertNotEqual(self.check(broken).returncode, 0)


if __name__ == "__main__":
    unittest.main()
