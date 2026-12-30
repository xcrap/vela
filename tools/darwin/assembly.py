"""Adapt the shared handwritten ARM64 runtime. Vela emits its own Mach-O assembly."""

from pathlib import Path
import re

CORE = Path(__file__).resolve().parents[2] / "packages/vela/bootstrap/core"
DESCRIPTORS = CORE.parents[1] / "src/hostsys_darwin.s"
# argc and argv arrive in registers on Darwin. The collector walks up to
# .Kargs, so keep that pair on the stack for the lifetime of vc_main.
ENTRY = """    sub sp, sp, #32
    str x2, [sp, #16]
    uxtw x0, w0
    stp x0, x1, [sp]
    mov x10, sp"""
ARG = """    ldr x9, [x9, #8]
    ldr x10, [x9, x0, lsl #3]"""
CALL = """    stp x29, x30, [sp, #-16]!
    bl _vela_darwin_syscall
    ldp x29, x30, [sp], #16"""


def runtime(application):
    kernel = (CORE / "kernel.s").read_text()
    for before, after in (
        (".globl _start\n_start:", ".globl _main\n_main:"),
        ("    mov x10, sp", ENTRY),
        ("    add x9, x9, x0, lsl #3\n    ldr x10, [x9, #8]", ARG),
    ):
        if kernel.count(before) != 1:
            raise ValueError("unexpected kernel entry or argument layout")
        kernel = kernel.replace(before, after)
    yield (CORE / ("hosted.s" if application else "compiler.s")).read_text()
    yield kernel
    for name in ("collections", "io", "values", "checks"):
        yield (CORE / (name + ".s")).read_text()
    if application:
        yield (CORE / "files.s").read_text()
        # Shared Vela descriptors carry their length in the preceding word.
        # Export the same entry points that linux.sh supplies to Vela code.
        for line in (CORE / "linux.s").read_text().splitlines():
            if line.startswith("vc_os") and ":" in line:
                yield "vx_host_" + line[3:line.index(":")] + ":"
            yield line
        services = (CORE / "services.s").read_text()
        start = services.index("    ldr x10, [x9]")
        end = services.index(".Shome:", start)
        yield services[:start] + "    ldr x9, [x9, #16]\n" + services[end:]
        for name in ("reactor", "jobs", "pool"):
            yield (CORE / (name + ".s")).read_text()
    else:
        yield ".bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n"
    yield (CORE / "arena.s").read_text()


def apple(source):
    for line in source.split("\n"):
        line = line.replace(".Ksys_os", "_vx_ext_os").replace(".Linvalid", "Lhos_invalid")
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


def listing(source, application=False):
    # Never rewrite user literals. Only the handwritten runtime uses ELF syntax.
    prefix = ""
    if application:
        prefix = DESCRIPTORS.read_text() + "\n" + Path(__file__).with_name("services.s").read_text()
    return prefix + "\n" + "\n".join(apple("\n".join(runtime(application)))) + "\n" + source
