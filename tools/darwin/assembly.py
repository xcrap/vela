"""Independent assembly reference for tests and native benchmark objects."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "packages/vela/bootstrap/core"
# Kernels of the runtime, then those of the standard JSON module.
NATIVE = (ROOT / "tools/darwin/native", ROOT / "packages/vela-json/src/arm64")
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
# Print sends a text and its line feed with one call to abi.s.
LINE = """.Kline:
    stp x0, x30, [sp, #-16]!
    ldur x2, [x1, #-8]
    bl .Kwrite
    ldp x0, x30, [sp], #16
    adrp x1, .Klf
    add x1, x1, :lo12:.Klf
    mov x2, #1
.Kwrite:
    cbz x2, .Kwritten
    mov x9, x0
.Kwrite_more:
    mov x0, x9
    mov x8, #64
    svc #0
    cmn x0, #4
    b.eq .Kwrite_more
    cmp x0, #0
    b.le .Kwrite_full
    add x1, x1, x0
    subs x2, x2, x0
    b.ne .Kwrite_more
    ret
// A nonblocking pipe or terminal is full. Wait for room, as a blocking one
// does, and write again. The eight bytes at sp + 32 are one pollfd.
.Kwrite_full:
    cmn x0, #11
    b.ne .Kwrite_failed
    stp x1, x2, [sp, #-48]!
    stp x3, x4, [sp, #16]
    mov x3, #4
    add x3, x9, x3, lsl #32
    str x3, [sp, #32]
    add x0, sp, #32
    mov x1, #1
    mov x2, #0
    mov x3, #0
    mov x4, #8
    mov x8, #73
    svc #0
    ldp x3, x4, [sp, #16]
    ldp x1, x2, [sp], #48
    cmn x0, #4
    b.eq .Kwrite_more
    tbnz x0, #63, .Kwrite_full
    b .Kwrite_more
"""
DARWIN_LINE = """.Kline:
    ldur x2, [x1, #-8]
    mov x9, x0
    mov x8, #512
    svc #0
    cbnz x0, .Kwrite_failed
"""
CALL = """    stp x29, x30, [sp, #-16]!
    bl _vela_darwin_syscall
    ldp x29, x30, [sp], #16"""
# utf8.s takes ranges of at least 19 bytes in hosted programs. Shorter ones
# keep the scalar loops below. Match the lines that set up their registers,
# because utf8.s relies on them. The bootstrap tools stay entirely scalar.
# Source packages copy files by name. One without utf8.s keeps every scalar
# loop, which gives the same answers.
UTF8 = Path(__file__).with_name("utf8.s")
KERNEL_UTF8 = (
    ("""// surrogate code points and scalars above U+10FFFF.
.Kvalidate:
    cbz x11, .Kstring
    ldrb w12, [x10], #1
""", """// surrogate code points and scalars above U+10FFFF.
.Kvalidate:
    cmp x11, #19
    b.hs .Utext
.Kvalidate_byte:
    cbz x11, .Kstring
    ldrb w12, [x10], #1
"""),
    ("    b.lo .Kvalidate\n", "    b.lo .Kvalidate_byte\n"),
    ("    b .Kvalidate\n", "    b .Kvalidate_byte\n"),
)
VALUES_UTF8 = (("""    mov x2, x1
    mov x1, x0
    mov x3, x2
.Vlead:
    cbz x3, .Vcopy_result
    ldrb w4, [x0], #1
""", """    mov x2, x1
    mov x1, x0
    mov x3, x2
    cmp x2, #19
    b.hs .Uas_text
.Vlead:
    cbz x3, .Vcopy_result
    ldrb w4, [x0], #1
"""), ("""    ldur x3, [x0, #-8]
    b .Vlead
""", """    ldur x3, [x0, #-8]
    cmp x3, #19
    b.lo .Vlead
    mov x1, x0
    mov x2, x3
    mov x12, #1
    bl .Uvalidate
    cbz x0, .Vtext_error
    mov x2, x1
    b .Vowned_ready
"""))
# services.s reads files straight into their final storage and writes them
# with fewer calls. A write to a pipe nobody reads yet comes back here.
READ = ((".Fread_start:\n    mov x1, #0\n", ".Fread_start:\n    b Lread_file\n    mov x1, #0\n"),
        ("vc_write_file:\n", "vc_write_file:\n    b Lwrite_file\nLwrite_shared:\n"))
# services.s adds long runs of bytes with vector instructions.
SUM = ((".Ksum_bytes:\n", ".Ksum_bytes:\n    cmp x1, #16\n    b.lo .Ksum_bytes_tail\n    b Lsum_bytes\n.Ksum_bytes_tail:\n"),)
# The loader reserves this name for scan.utf8. Its Vela body still handles
# short and invalid ranges, as it does in the x86-64 linker.
SCAN_UTF8 = "\nuser_9600_scan_utf8:\n"
SCAN_UTF8_ENTRY = SCAN_UTF8 + """    sub x11, x2, x1
    cmp x11, #19
    b.lo .Uscan_body
    mov x14, x30
    bl .Uscan
    mov x30, x14
    cbz x13, .Uscan_body
    ret
.Uscan_body:
"""


def replace(text, edits):
    for before, after in edits:
        if text.count(before) != 1:
            raise ValueError("unexpected validation or file code in the shared runtime")
        text = text.replace(before, after)
    return text


def vector_utf8(profile):
    return profile == "hosted" and UTF8.is_file()


def runtime(profile):
    kernel = (CORE / "kernel.s").read_text()
    values = (CORE / "values.s").read_text()
    if vector_utf8(profile):
        kernel = replace(kernel, KERNEL_UTF8)
        values = replace(values, VALUES_UTF8)
    for before, after in (
        (".globl _start\n_start:", ".globl _main\n_main:"),
        ("    mov x10, sp", ENTRY),
        ("    add x9, x9, x0, lsl #3\n    ldr x10, [x9, #8]", ARG),
        (LINE, DARWIN_LINE),
    ):
        if kernel.count(before) != 1:
            raise ValueError("unexpected kernel entry, argument or print code")
        kernel = kernel.replace(before, after)
    yield (CORE / (profile + ".s")).read_text()
    yield kernel
    for name in ("collections", "io"):
        yield (CORE / (name + ".s")).read_text()
    yield values
    checks = (CORE / "checks.s").read_text()
    yield replace(checks, SUM) if profile == "hosted" else checks
    if vector_utf8(profile):
        yield UTF8.read_text()
    if profile == "hosted":
        yield replace((CORE / "files.s").read_text(), READ)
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
        # A push reads a count that an earlier push has just stored. Apple cores
        # pass that word on faster to a single load than to a pair load.
        elif op == "ldp x2, x12, [x0]":
            yield "    ldr x2, [x0]\n    ldr x12, [x0, #8]"
        elif op == "stp x18, x19, [sp, #144]":
            yield "    stp xzr, x19, [sp, #144]"
        elif op == "ldp x18, x19, [sp, #144]":
            yield "    ldp xzr, x19, [sp, #144]"
        elif not op.startswith(".") and ":lo12:" in op:
            yield re.sub(r':lo12:([.\w]+)', r'\1@PAGEOFF', line)
        else:
            yield line


def native_kernels():
    return [path for folder in NATIVE for path in sorted(folder.glob("*.s"))]


def shared_macros(text):
    """Tell whether a file holds macros for kernels, and nothing else."""
    if not text.startswith("// macros\n"):
        return False
    inside = False
    for line in text.split("\n"):
        if line.startswith("// hook "):
            raise ValueError("native macros cannot have a hook")
        opening = line.startswith(".macro ")
        if inside:
            if opening:
                raise ValueError("nested native macro")
            inside = line != ".endm"
        elif opening:
            inside = True
        elif line and not line.startswith("//"):
            raise ValueError("expected a native macro")
    if inside:
        raise ValueError("unterminated native macro")
    return True


def attach(source, kernels):
    """Branch from each served function to its kernel and append what is used.

    Calls of a runtime routine such as vc_contains go to its kernel instead.
    """
    if not kernels or "\n.Lmanaged_pair_scans:\n" not in source:
        return source
    texts = [path.read_text() for path in kernels]
    shared = [text for text in texts if shared_macros(text)]
    plans = [(text, re.findall(r"^// hook (user_9600_\w+|vc_\w+) (\.\w+)$", text, re.M))
             for text in texts if text not in shared]
    targets = {name: entry for _, hooks in plans for name, entry in hooks}
    found = {name for name in targets if f"\n{name}:\n" in "\n" + source}
    source = re.sub(r"^(user_\w+):\n", lambda m: m[0] + f"    b {targets[m[1]]}\n{targets[m[1]]}_vela:\n"
                    if m[1] in found else m[0], source, flags=re.M)
    calls = {name for name in targets if name.startswith("vc_") and f"\nbl {name}\n" in source}
    source = re.sub(r"^bl (vc_\w+)$", lambda m: f"bl {targets[m[1]]}" if m[1] in calls else m[0], source, flags=re.M)
    used = found | calls
    if used:
        source += "".join("\n".join(apple(text)) for text in shared)
    for text, hooks in plans:
        if any(name in used for name, _ in hooks):
            source += "\n".join(apple(text)) + ".text\n"
            # A kernel of a runtime routine falls back to the routine itself.
            source += "".join(f"{entry}_body:\n    b {name if name.startswith('vc_') else entry + '_vela'}\n"
                              for name, entry in hooks if name in found or name.startswith("vc_"))
            missing = "".join(f"{entry}_body:\n" for name, entry in hooks
                              if name not in found and not name.startswith("vc_"))
            if missing:
                source += missing + "    b vc_trap\n"
    return source


def listing(source, profile="compiler"):
    # Never rewrite user literals. Only the handwritten runtime uses ELF syntax.
    prefix = ""
    if profile == "hosted":
        prefix = DESCRIPTORS.read_text() + "\n" + Path(__file__).with_name("services.s").read_text()
        if vector_utf8(profile) and "\n.Lmanaged_pair_scans:\n" in source and SCAN_UTF8 in source:
            source = replace(source, ((SCAN_UTF8, SCAN_UTF8_ENTRY),))
        if vector_utf8(profile):
            source = attach(source, native_kernels())
    return prefix + "\n" + "\n".join(apple("\n".join(runtime(profile)))) + "\n" + source
