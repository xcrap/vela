"""Link Apple Silicon kernels with a C program that plays the Vela bodies."""
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools/darwin"))
import assembly

KERNELS = HERE.parent / "src/arm64"
BODY = """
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
"""
# Every register that a function must preserve holds a known value.
ENTRY = """
.globl _kernel_NAME
_kernel_NAME:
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
    fmov d\\r, x20
    .endr
    bl LABEL
    mov x9, sp
    cmp x9, x29
    b.ne .Njson_test_changed_NAME
    .irp r, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28
    cmp x\\r, #(1000 + \\r)
    b.ne .Njson_test_changed_NAME
    .endr
    .irp r, 8, 9, 10, 11, 12, 13, 14, 15
    fmov x9, d\\r
    cmp x9, x20
    b.ne .Njson_test_changed_NAME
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
.Njson_test_changed_NAME:
    brk #1
"""


def build(work, program, kernels, bodies, entries):
    """Return the program linked with the kernels.

    bodies maps a Vela function to the C function that stands for its body,
    entries the name of a checked entry point to the function behind it."""
    source = "".join((KERNELS / name).read_text() for name in ("macros.s", *kernels)) + BODY
    for function, model in bodies.items():
        source += f".Njson_{function}_body:\n    test_body _{model}\n"
    if "portableScan" in bodies:
        # The scan kernel passes strings and numbers on to their own functions,
        # with its arguments unchanged. The model of its body reads both.
        for name in ("stringEnd", "numberEnd"):
            source += f"user_9600_json_{name}:\n    b .Njson_portableScan_body\n"
    for name, function in entries.items():
        source += ENTRY.replace("LABEL", ".Njson_" + function).replace("NAME", name)
    listing, output = Path(work) / "kernels.s", Path(work) / "program"
    listing.write_text("\n".join(assembly.apple(source)) + "\n")
    subprocess.run(["/usr/bin/clang", "-O2", "-Wall", "-Werror", "-Wno-format",
                    HERE / program, listing, "-o", output], check=True)
    return output
