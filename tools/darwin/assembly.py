"""Adapt the shared handwritten ARM64 runtime. Vela emits its own Mach-O assembly."""

from pathlib import Path
import re

CORE = Path(__file__).resolve().parents[2] / "packages/vela/bootstrap/core"
# argc and argv arrive in registers on Darwin. The collector walks up to
# .Kargs, so keep that pair on the stack for the lifetime of vc_main.
ENTRY = """    sub sp, sp, #16
    uxtw x0, w0
    stp x0, x1, [sp]
    mov x10, sp"""
ARG = """    ldr x9, [x9, #8]
    ldr x10, [x9, x0, lsl #3]"""
CALL = """    stp x29, x30, [sp, #-16]!
    bl _vela_darwin_syscall
    ldp x29, x30, [sp], #16"""


def runtime():
    kernel = (CORE / "kernel.s").read_text()
    for before, after in (
        (".globl _start\n_start:", ".globl _main\n_main:"),
        ("    mov x10, sp", ENTRY),
        ("    add x9, x9, x0, lsl #3\n    ldr x10, [x9, #8]", ARG),
    ):
        if kernel.count(before) != 1:
            raise ValueError("unexpected kernel entry or argument layout")
        kernel = kernel.replace(before, after)
    yield (CORE / "compiler.s").read_text()
    yield kernel
    for name in ("collections", "io", "values", "checks"):
        yield (CORE / (name + ".s")).read_text()
    yield ".bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n"
    yield (CORE / "arena.s").read_text()


def apple(source):
    for line in source.split("\n"):
        op = line.strip()
        if op == ".bss":
            yield ".section __DATA,__bss,zerofill"
        elif op == ".section .rodata":
            yield ".section __TEXT,__const"
        elif op.startswith("adrp "):
            yield re.sub(r'(,\s*[.\w]+)(?=\s*(?://|$))', r'\1@PAGE', line)
        elif op.startswith("svc "):
            if op != "svc #0":
                raise ValueError("unknown system call")
            yield CALL
        elif op == "stp x18, x19, [sp, #144]":
            yield "    stp xzr, x19, [sp, #144]"
        elif op == "ldp x18, x19, [sp, #144]":
            yield "    ldp xzr, x19, [sp, #144]"
        elif not op.startswith(".") and ":lo12:" in op:
            yield re.sub(r':lo12:([.\w]+)', r'\1@PAGEOFF', line)
        else:
            yield line


def listing(source):
    # Never rewrite user literals. Only the handwritten runtime uses ELF syntax.
    return "\n".join(apple("\n".join(runtime()))) + "\n" + source
