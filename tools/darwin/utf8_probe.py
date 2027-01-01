"""Assemble the scalar and vector UTF-8 routines side by side for tests and timing.

The old routines come from the untouched shared runtime. The new ones come from
the text that assembly.py gives a hosted program, so a missing hook fails here.
"""
import os
from pathlib import Path
import subprocess

import assembly

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FLAGS = ["-arch", "arm64", "-O2", "-Wall", "-Werror"]
SCAN = """import scan
fn main() {
    data = heap(4)
    if scan.utf8(data, 0, data.len) { print("valid") }
}
"""
# The exits of the scalar loops. Copying the text is not part of the check.
# Building the Result always overwrites x9 and x10, so do the same here.
EXITS = """
.Kstring:
    mov x0, #1
    ret
.Vcopy_result:
    ldp x29, x30, [sp], #16
    mov x9, #0
    mov x10, #0
    mov x0, #1
    ret
vc_failure:
    mov x9, #0
    mov x10, #0
    mov x0, #0
    ret
.Kbad_index:
    brk #1
.section .rodata
.Vbad_text:
    .byte 0
.text
"""
# Each entry receives C arguments. text takes a raw range. as_text and scan
# take the descriptor of a tagged view or the address of a plain buffer.
SETUP = {
    "text": "    mov x10, x0\n    mov x11, x1\n    mov x2, x1\n    mov x1, x0\n",
    "as_text": "",
    "scan": "",
    "core": "    mov x12, x2\n    mov x2, x1\n    mov x1, x0\n",
}
TARGET = {"text": ".Kvalidate", "as_text": "vc_as_text", "scan": "user_9600_scan_utf8",
          "core": ".Uvalidate"}
SAVED = [f"x{r}, x{r + 1}" for r in range(19, 29, 2)] + [f"d{r}, d{r + 1}" for r in range(8, 16, 2)]


def between(text, start, end):
    if text.count(start) != 1:
        raise ValueError("cannot find " + start.strip())
    first = text.index(start)
    return text[first:text.index(end, first)]


def shims(prefix, name):
    """Return a plain call, and one that records every register it leaves."""
    label = f"_{prefix}_{name}"
    call = SETUP[name] + f"    bl {TARGET[name]}\n"
    yield (f".globl {label}\n{label}:\n    stp x29, x30, [sp, #-16]!\n{call}"
           "    ldp x29, x30, [sp], #16\n    ret\n")
    yield f".globl {label}_registers\n{label}_registers:\n    stp x29, x30, [sp, #-176]!\n"
    for i, pair in enumerate(SAVED):
        yield f"    stp {pair}, [sp, #{16 + 16 * i}]\n"
    # x3 points to the recorded state, which starts with known contents.
    yield "    str x3, [sp, #160]\n    mov x9, sp\n    str x9, [x3, #248]\n    mov x17, x3\n"
    for r in range(0, 32, 2):
        yield f"    ldp q{r}, q{r + 1}, [x17, #{256 + 16 * r}]\n"
    for r in [*range(3, 17), *range(19, 30)]:
        yield f"    ldr x{r}, [x17, #{8 * r}]\n"
    yield "    ldr x17, [x17, #136]\n" + call
    yield "    stp x16, x17, [sp, #-16]!\n    ldr x17, [sp, #176]\n"
    for r in [*range(0, 16), *range(19, 30)]:
        yield f"    str x{r}, [x17, #{8 * r}]\n"
    yield "    ldp x9, x10, [sp], #16\n    stp x9, x10, [x17, #128]\n"
    yield "    mov x9, sp\n    str x9, [x17, #240]\n"
    for r in range(0, 32, 2):
        yield f"    stp q{r}, q{r + 1}, [x17, #{256 + 16 * r}]\n"
    for i, pair in enumerate(SAVED):
        yield f"    ldp {pair}, [sp, #{16 + 16 * i}]\n"
    yield "    ldp x29, x30, [sp], #176\n    ret\n"


def scan_listing(work):
    """Compile scan.utf8 with the standalone compiler and return its listing."""
    source = Path(work) / "scan.vel"
    source.write_text(SCAN)
    return subprocess.check_output([ROOT / "vela", "asm", source, "--self-hosted"],
                                   cwd=ROOT, env=dict(os.environ, VELA_DRIVER="self-hosted")).decode()


def body(listing):
    start = "\nuser_9600_scan_utf8:\n"
    tail = listing[listing.index(start) + len(start):]
    # A function ends where the next one starts, or with the listing.
    ends = [tail.find(mark) for mark in ("\nuser_", "\nvc_main:", "\n.Lmanaged_pair_scans:")]
    return start + tail[:min([at for at in ends if at >= 0], default=len(tail))] + "\n"


def objects(work):
    """Assemble old.o and new.o below work and return their paths."""
    source = scan_listing(work)
    hooked = assembly.listing(source, "hosted")
    old = "\n".join((assembly.CORE / name).read_text() for name in ("kernel.s", "values.s", "checks.s"))
    new = "\n".join(assembly.runtime("hosted"))
    paths = []
    for prefix, runtime, scan in (("old", old, source), ("new", new, hooked)):
        parts = [".text\n", between(runtime, "\n.Kvalidate:\n", ".Kinput_error:"),
                 between(runtime, "\nvc_byte_data:\n", "// view(data"),
                 between(runtime, "\nvc_as_text:\n", "// Byte vectors use"),
                 between(runtime, "\nvc_byte_at:\n", "// The optimizer proves"), EXITS]
        names = ["text", "as_text", "scan"]
        if prefix == "new":
            if ".Uvalidate:" not in runtime or ".Uscan_body:" not in scan:
                raise ValueError("assembly.py does not use utf8.s in hosted programs")
            parts.append(assembly.UTF8.read_text())
            names.append("core")
        parts.extend("".join(shims(prefix, name)) for name in names)
        listing = Path(work) / (prefix + ".s")
        listing.write_text("\n".join(assembly.apple("\n".join(parts))) + body(scan))
        paths.append(listing.with_suffix(".o"))
        subprocess.run(["/usr/bin/clang", *FLAGS, "-c", listing, "-o", paths[-1]], check=True)
    return paths


def program(work, name):
    """Link a C harness from this directory with both routines."""
    out = Path(work) / Path(name).stem
    subprocess.run(["/usr/bin/clang", *FLAGS, HERE / name, *objects(work), "-o", out], check=True)
    return out
