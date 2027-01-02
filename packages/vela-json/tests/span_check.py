"""An independent check of json.hashSpans and json.hashSpansBytes. See span_check.c.

usage: span_check.py [--work DIR] [--calls N] [--seed N] [--jobs N] [--kernel FILE] [--alone | --planted]"""
import argparse
import json
import os
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "packages/vela-json/src"
CLANG = ["/usr/bin/clang", "-arch", "arm64"]
ENTRIES = ["hashSpans", "hashSpansBytes"]
MASK = (1 << 64) - 1

SAVE = "".join(f"    stp x{n}, x{n + 1}, [x16, #{8 * n}]\n" for n in range(0, 30, 2)) + """
    str x30, [x16, #240]
    mov x17, sp
    str x17, [x16, #248]
""" + "".join(f"    stp d{n}, d{n + 1}, [x16, #{256 + 8 * (n - 8)}]\n" for n in range(8, 16, 2))
VECTORS = [*range(8), *range(16, 32)]


def state(base):
    return ("".join(f"    stp x{n}, x{n + 1}, [{base}, #{8 * (n - 19)}]\n" for n in range(19, 29, 2)) +
            f"    str x29, [{base}, #80]\n" + "".join(f"    str d{n}, [{base}, #{88 + 8 * (n - 8)}]\n" for n in range(8, 16)))


# Call x0 with the arguments at x1 on the stack at x2. Every register holds
# noise from x3, and x4 and x5 get those that belong to the caller.
INVOKE = """
.text
.p2align 2
.globl _invoke
_invoke:
    stp x29, x30, [sp, #-176]!
""" + "".join(f"    stp x{n}, x{n + 1}, [sp, #{16 + 8 * (n - 19)}]\n" for n in range(19, 29, 2)) + \
    "".join(f"    stp d{n}, d{n + 1}, [sp, #{96 + 8 * (n - 8)}]\n" for n in range(8, 16, 2)) + """
    adrp x9, Lhome@PAGE
    add x9, x9, Lhome@PAGEOFF
    mov x10, sp
    stp x10, x5, [x9]
    mov x16, x0
    mov x17, x1
    mov x15, x2
    mov x14, x3
    mov x13, x4
""" + "".join(f"    ldp x{n}, x{n + 1}, [x14, #{8 * (n - 19)}]\n" for n in range(19, 29, 2)) + """
    ldr x29, [x14, #80]
""" + "".join(f"    ldp q{n}, q{n + 1}, [x14, #{96 + 16 * (n - 8)}]\n" for n in range(8, 16, 2)) + state("x13") + """
    str x15, [x13, #152]
    adr x9, Lback
    str x9, [x13, #160]
    mov sp, x15
""" + "".join(f"    ldr q{n}, [x14, #{224 + 16 * i}]\n" for i, n in enumerate(VECTORS)) + """
    ldr x9, [x14, #8]
    msr nzcv, x9
    ldp x0, x1, [x17]
    ldp x2, x3, [x17, #16]
    ldp x4, x5, [x17, #32]
    ldp x6, x7, [x17, #48]
    ldp x8, x9, [x14, #400]
    ldp x10, x11, [x14, #416]
    ldp x12, x13, [x14, #432]
    ldp x15, x17, [x14, #448]
    ldr x14, [x14, #464]
    blr x16
Lback:
    adrp x9, Lhome@PAGE
    add x9, x9, Lhome@PAGEOFF
    ldp x10, x11, [x9]
""" + state("x11") + """
    mov x12, sp
    str x12, [x11, #152]
    mov sp, x10
""" + "".join(f"    ldp x{n}, x{n + 1}, [sp, #{16 + 8 * (n - 19)}]\n" for n in range(19, 29, 2)) + \
    "".join(f"    ldp d{n}, d{n + 1}, [sp, #{96 + 8 * (n - 8)}]\n" for n in range(8, 16, 2)) + """
    ldp x29, x30, [sp], #176
    ret
// Where the kernel expects a Vela body. Note the registers, run stub() and
// leave noise in all registers that a call may change, which includes the
// upper halves of v8 to v15.
Lbody:
    stp x29, x30, [sp, #-16]!
    bl _stub
    adrp x16, _noise@PAGE
    add x16, x16, _noise@PAGEOFF
""" + "".join(f"    ldr x{n}, [x16, #{8 * n}]\n" for n in (*range(1, 16), 17)) + \
    "".join(f"    ldr q{n}, [x16, #{16 * n}]\n" for n in VECTORS) + \
    "".join(f"    ins v{n}.d[1], x{n}\n" for n in range(8, 16)) + """
    msr nzcv, x9
    ldp x29, x30, [sp], #16
    ret
.zerofill __DATA,__bss,Lhome,16,3
"""


def table(name, labels):
    return f"\n.data\n.p2align 3\n.globl _{name}_table\n_{name}_table:\n" + "".join(f"    .quad {x}\n" for x in labels)


def alone(source):
    source = re.sub(r"(?m)^(\s*adrp\s+\w+,\s*)([.\w]+)", r"\1\2@PAGE", source)
    source = re.sub(r":lo12:([.\w]+)", r"\1@PAGEOFF", source).replace(".section .rodata", ".section __TEXT,__const")
    hooks = re.findall(r"(?m)^// hook user_9600_json_(\w+) (\.\w+)$", source)
    numbers = {"hashSpans": 0, "hashSpansBytes": 1, "hashDecode": 2}
    for name, label in hooks:
        source += f"\n{label}_body:\n"
        if name in numbers:
            source += f"    adrp x16, _seen@PAGE\n    add x16, x16, _seen@PAGEOFF\n{SAVE}    mov x6, #{numbers[name]}\n    b Lbody\n"
        else:
            source += "    brk #1\n"
    labels = dict(hooks)
    return source + INVOKE + table("kernel", [labels[n] for n in ENTRIES])


PROGRAM = """import json
import scan
fn main() {
    doc = readFile(arg(1))?
    raw = readBlob(arg(1))?
    wide = heap(raw.len + 5)
    for i in 0..raw.len { wide[i + 3] = raw[i] }
    cases = readBlob(arg(2))?
    i = 0
    while i < cases.len {
        used = scan.little64(cases, i)
        seed = scan.little64(cases, i + 8)
        factor = scan.little64(cases, i + 16)
        i = i + 24
        spans = array(used + 3)
        for k in 0..used { spans[k] = scan.little64(cases, i + 8 * k) }
        i = i + 8 * used
        spans[used] = 5
        spans[used + 1] = ~0
        a = array(2)
        b = array(2)
        c = array(2)
        json.hashSpans(doc, mut spans, used, seed, factor, mut a)
        json.hashSpansBytes(raw, mut spans, used, seed, factor, mut b)
        json.hashSpansBytes(view(wide, 3, raw.len), mut spans, used, seed, factor, mut c)
        print(text(a[0]) + " " + text(a[1]) + " " + text(b[0]) + " " + text(b[1]) + " " + text(c[0]) + " " + text(c[1]))
    }
}
"""


def run(*command, **more):
    p = subprocess.run([str(x) for x in command], capture_output=True, text=True, **more)
    if p.returncode:
        raise SystemExit(f"{command[0]} failed:\n{p.stdout[-3000:]}\n{p.stderr[-3000:]}")
    return p.stdout


def compiled(work, kernel):
    env = dict(os.environ, VELA_DRIVER="self-hosted")
    (work / "program.vel").write_text(PROGRAM)
    run(ROOT / "vela", "asm", work / "program.vel", "-o", work / "listing.s", env=env)
    driver = ROOT / ".build/darwin-arm64/vela-darwin"
    (work / "abi.s").write_text(".set VELA_HOSTED, 1\n" + (ROOT / "tools/darwin/abi.s").read_text())
    run(*CLANG, "-c", "abi.s", "-o", "abi.o", cwd=work)
    # Put the kernel under test in the place of hash.s.
    (work / "kernel").mkdir(exist_ok=True)
    (work / "kernel/hash.s").write_bytes(Path(kernel).read_bytes())
    kernels = [work / "kernel/hash.s" if p.name == "hash.s" else p for p in sorted((PACKAGE / "arm64").glob("*.s"))]
    for prefix, mode in (("k", "vector"), ("v", "scalar")):
        text = run(driver, "render", ROOT, "library", mode)
        text += run(driver, "program", work / "listing.s", mode, *kernels)
        for name in ENTRIES:
            attached = re.search(rf"(?m)^user_9600_json_{name}:\n    b \.N", text) is not None
            if attached != (prefix == "k"):
                raise SystemExit(f"{prefix}: the kernel of {name} is not as expected")
        text += table(prefix, [f"user_9600_json_{n}" for n in ENTRIES])
        (work / f"{prefix}.s").write_text(text)
        (work / f"{prefix}.exports").write_text(f"_{prefix}_table\n")
        run(*CLANG, "-c", f"{prefix}.s", "-o", f"{prefix}0.o", cwd=work)
        run(*CLANG, "-r", "-nostdlib", f"-Wl,-exported_symbols_list,{prefix}.exports", f"{prefix}0.o", "abi.o", "-o", f"{prefix}.o", cwd=work)


def build(work, kernel, only=False):
    kernel = Path(kernel).resolve()
    (work / "alone.s").write_text(alone(kernel.read_text()))
    if only:
        (work / "empty.s").write_text(table("k", ["0", "0"]) + table("v", ["0", "0"]))
        objects = ["empty.s"]
    else:
        compiled(work, kernel)
        objects = ["k.o", "v.o"]
    # Where the tables lie in the frame of the lanes.
    source, sets = kernel.read_text(), {}
    for name, value in re.findall(r"(?m)^\.set \.Njson_hash_(\w+), ([^/\n]+)", source):
        sets[name] = eval(re.sub(r"\.Njson_hash_(\w+)", lambda m: str(sets[m[1]]), value))
    saved = int(re.search(r"stp x29, x30, \[sp, #-(\d+)\]!\n    mov x29, sp\n", source)[1])
    places = [f"-DSAVED={saved}", f"-DLOOP={int('.Njson_hash_few:' in source)}", *(f"-D{n}={sets[n]}" for n in ("FRAME", "POWERS", "STARTS"))]
    run(*CLANG, *places, "-O2", "-Wall", "-Wextra", "-Werror", "-mcpu=apple-m1", Path(__file__).with_suffix(".c"), "alone.s", *objects,
        "-o", "span_check", cwd=work)
    return work / "span_check"


def python_check(work, seed):
    """Compile an ordinary program and compare its sums with Python's own decoder."""
    exe = work / "program"
    run(ROOT / "vela", "build", work / "program.vel", "-o", exe, env=dict(os.environ, VELA_DRIVER="self-hosted"))
    rng = random.Random(seed)
    letters = ["a", "b", " ", "é", "京", "🌊", '"', "\\", "/", "\b", "\f", "\n", "\r", "\t", "\x01", "\x7f", "\ud7ff", "\uffff"]
    doc, strings = bytearray(), []
    for n in [*range(71), *range(71), 141, 142, 143, 255, 256, 1000, 4079, 4080, 4081, 5000]:
        for choice in (letters[:3], letters[:6], letters, letters[9:12] + letters[:3]):
            value = "".join(rng.choice(choice) for _ in range(n))
            body = json.dumps(value, ensure_ascii=rng.random() < 0.3)[1:-1].encode()
            strings.append((len(doc) + 1, 2 * len(body) + (b"\\" in body), value.encode()))
            doc += b'"' + body + b'"' + b"," * rng.randrange(3)
    words, expected = [], []
    for k in range(131 * 8):
        seed, factor = rng.getrandbits(64), rng.getrandbits(64) | (rng.random() < 0.9)
        picks = [s for s in strings if s[1] < (60 if k % 3 else 400 if k % 2 else 20000)]
        batch = [rng.choice(picks) for _ in range(k % 131)]
        total = size = 0
        for start, shape, value in batch:
            h = seed
            for byte in value:
                h = (h ^ byte) * factor & MASK
            total += h
            size += len(value)
        words += [2 * len(batch), seed, factor] + [w for start, shape, _ in batch for w in (start, shape)]
        expected.append(" ".join([f"{total & MASK} {size}"] * 3))
    (work / "text").write_bytes(doc)
    (work / "cases").write_bytes(struct.pack(f"<{len(words)}Q", *words))
    got = run(exe, work / "text", work / "cases").splitlines()
    for k, (a, b) in enumerate(zip(got, expected)):
        if a != b:
            raise SystemExit(f"Python, case {k}: {a}, expected {b}")
    if len(got) != len(expected):
        raise SystemExit("Python: results are missing")
    print(f"ok python {len(got)} calls, each as a string, as bytes and as a view")


# Faults to plant in the kernel: a name, the text to replace and the new one.
# Each has to fail. Faults of the groups of 16, of the loop and of the tables.
PLANTED = [
    ("group: pad to 8", "    tst x15, #15\n", "    tst x15, #7\n"),
    ("group: padding not cleared", "    str q0, [sp, x15, lsl #4]\n    add x15, x15, #1\n    b .Njson_hash_short_clear\n", "    add x15, x15, #1\n    b .Njson_hash_short_clear\n"),
    ("group: 48 places taken for 64", "    cmp x15, #64\n    b.ne .Njson_hash_short_groups\n", "    cmp x15, #48\n    b.lo .Njson_hash_short_groups\n"),
    ("group: sizes of the first", "    ldr q0, [x12], #16\n    ldp q16", "    ldr q0, [x12]\n    ldp q16"),
    ("group: blocks of the first", "    ldp q14, q15, [x14, #224]\n    add x14, x14, #256\n", "    ldp q14, q15, [x14, #224]\n"),
    ("group: sum of the one before", "    hash_transpose\n    mov x5, #0\n    .irp", "    hash_transpose\n    .irp"),
    ("group: last factor", "    madd x27, x5, x24, x27\n    subs x15, x15, #16\n", "    add x27, x5, x27\n    subs x15, x15, #16\n"),
    ("group: last row", "    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15\n    movi v19.16b, #0\n    hash_lanes \\n, 20\n    hash_row\n    .endr\n    madd x27, x5, x24, x27\n    subs",
     "    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14\n    movi v19.16b, #0\n    hash_lanes \\n, 20\n    hash_row\n    .endr\n    madd x27, x5, x24, x27\n    subs"),
    ("group: start of the next size", "    movi v4.16b, #16\n    sub v0.16b, v4.16b, v0.16b\n", "    movi v4.16b, #17\n    sub v0.16b, v4.16b, v0.16b\n"),
    ("group: takes x11", "    mov x14, sp\n.Njson_hash_short_group:\n", "    mov x14, sp\n    mov x11, x14\n.Njson_hash_short_group:\n"),
    ("group: takes x17", "    mov x14, sp\n.Njson_hash_short_group:\n", "    mov x14, sp\n    mov x17, #0\n.Njson_hash_short_group:\n"),
    ("group: only the first", "    subs x15, x15, #16\n    b.ne .Njson_hash_short_group\n", "    mov x15, #0\n"),
    ("group: sums of the others lost", "    madd x27, x5, x24, x27\n    subs x15, x15, #16\n", "    mul x27, x5, x24\n    subs x15, x15, #16\n"),
    ("loop: more words than the array", "    cmp x2, x8\n    ccmp x9, #2, #0, ls\n", "    cmp x9, #2\n"),
    ("loop: short totals", "    cmp x2, x8\n    ccmp x9, #2, #0, ls\n", "    cmp x8, x2\n"),
    ("loop: one total", "    ccmp x9, #2, #0, ls\n", "    ccmp x9, #1, #0, ls\n"),
    ("loop: odd words", "    tbnz x2, #0, .Njson_hash_spans_check\n    mov x12, #0\n", "    mov x12, #0\n"),
    ("loop: no spans", "    cbz x2, .Njson_hash_few_total\n", ""),
    ("loop: size not checked", "    ccmp x16, x17, #0, hs\n    b.lo .Njson_hash_spans_check\n", "    b.lo .Njson_hash_spans_check\n"),
    ("loop: start not checked", "    ccmp x16, x17, #0, hs\n", "    cmp x16, x17\n"),
    ("loop: one byte too many", "    ccmp x16, x17, #0, hs\n", "    add x16, x16, #1\n    ccmp x16, x17, #0, hs\n"),
    ("loop: size of 32 bits", "    lsr x17, x9, #1\n    ccmp", "    lsr w17, w9, #1\n    ccmp"),
    ("loop: start of 32 bits", "    subs x16, x10, x8\n    lsr", "    mov w8, w8\n    subs x16, x10, x8\n    lsr"),
    ("loop: empty string", "    cbz x17, .Njson_hash_few_done\n    tbnz", "    tbnz"),
    ("loop: empty string has no hash", "    cbz x17, .Njson_hash_few_done\n    tbnz", "    cbnz x17, 7f\n    mov x16, #0\n    b .Njson_hash_few_done\n7:  tbnz"),
    ("loop: seed of the first", "    mov x16, x3\n    cbz x17", "    cbnz x12, 7f\n    mov x16, x3\n7:  cbz x17"),
    ("loop: totals after each string", ".Njson_hash_few_done:\n    add x12, x12, x16\n", ".Njson_hash_few_done:\n    ldr x8, [x5]\n    add x8, x8, x16\n    str x8, [x5]\n"),
    ("loop: moves the caller's spans", "    cmp x14, x15\n    b.ne .Njson_hash_few_next\n", "    cmp x14, x15\n    mov x1, x14\n    b.ne .Njson_hash_few_next\n"),
    ("loop: backslash as the last byte", "    subs x17, x17, #1\n    b.eq .Njson_hash_spans_check\n    ldrb w9, [x8], #1\n    sub x13", "    sub x17, x17, #1\n    ldrb w9, [x8], #1\n    sub x13"),
    ("loop: decoded size", "    sub x13, x13, #1\n    fmov d0, x10\n", "    fmov d0, x10\n"),
    ("loop: text size lost", "    fmov x10, d0\n", ""),
    ("loop: text size in a register of the caller", "    fmov d0, x10\n", "    fmov d8, x10\n", "    fmov x10, d0\n", "    fmov x10, d8\n"),
    ("loop: unknown letter", "    cbnz w9, .Njson_hash_few_letter\n    b .Njson_hash_spans_check\n", "    b .Njson_hash_few_letter\n"),
    ("loop: a letter stands for another", "    .byte 0, 0, 8, 0, 0, 0, 12, 0, 0, 0, 0, 0, 0, 0, 10, 0\n", "    .byte 0, 0, 8, 0, 0, 0, 11, 0, 0, 0, 0, 0, 0, 0, 10, 0\n"),
    ("loop: byte 128", "    cmp w9, #126\n", "    cmp w9, #127\n"),
    ("loop: byte zero", "    sub w9, w9, #1\n    cmp w9, #126\n    b.hi .Njson_hash_spans_check\n    add w9, w9, #1\n", "    cmp w9, #127\n    b.hi .Njson_hash_spans_check\n"),
    ("loop: byte less one", "    b.hi .Njson_hash_spans_check\n    add w9, w9, #1\n", "    b.hi .Njson_hash_spans_check\n"),
    ("loop: bytes taken for text", "    mov x11, #1\n    tbz x6, #63", "    mov x11, #0\n    tbz x6, #63"),
    ("loop: a view reaches the body as an address", ".Njson_hash_spans_other:\n    mov x0, x6\n", ".Njson_hash_spans_other:\n"),
    ("loop: the other body", "    adr x7, .Njson_hashSpansBytes_body\n", "    adr x7, .Njson_hashSpans_body\n"),
    ("loop: register of the caller", "    mov x14, x1\n    add x15", "    mov x19, x1\n    mov x14, x1\n    add x15"),
    ("loop: stack left behind", "    cbnz w9, .Njson_hash_few_letter\n    b .Njson_hash_spans_check\n", "    cbnz w9, .Njson_hash_few_letter\n    sub sp, sp, #16\n    b .Njson_hash_spans_check\n"),
    ("loop: no note of bytes for the lanes", "    str x11, [sp, #184]\n", ""),
    ("loop: jumps to the body from the lanes with their stack", "    hash_restore\n    mov x0, x6\n    br x7\n", "    mov x0, x6\n    br x7\n"),
    ("loop: escapes not decoded", "    tbnz x9, #0, .Njson_hash_few_escaped\n", ""),
    ("loop: letter read twice", "    b.eq .Njson_hash_spans_check\n    ldrb w9, [x8], #1\n", "    b.eq .Njson_hash_spans_check\n    ldrb w9, [x8]\n"),
    ("loop: size not stored", "    add x9, x9, x13\n    stp x8, x9, [x5]\n", "    add x9, x9, x13\n    str x8, [x5]\n"),
    ("loop: byte 127 goes to the body", "    cmp w9, #126\n", "    cmp w9, #125\n"),
    ("loop: text checked as bytes", "    cbz x11, .Njson_hash_few_letter\n", ""),
    ("loop: seven strings go to the body", ".set .Njson_hash_FEW, 14\n", ".set .Njson_hash_FEW, 12\n"),
    ("tables: 14 powers", "    .rept 8\n    stp x8, x9, [x12], #16\n", "    .rept 7\n    stp x8, x9, [x12], #16\n"),
    ("tables: no 16th power", "    .endr\n    str x8, [x12]\n", "    .endr\n"),
    ("tables: square of 32 bits", "    mul x10, x24, x24\n", "    mul w10, w24, w24\n"),
    ("tables: odd powers start at 1", "    mov x8, #1\n    mov x9, x24\n", "    mov x8, #1\n    mov x9, #1\n"),
    ("tables: bits 2 and 3 change places", "    .irp bit, 4, 5, 6, 7\n", "    .irp bit, 4, 5, 7, 6\n"),
    ("tables: bit 3 missing", "    .irp bit, 4, 5, 6, 7\n", "    .irp bit, 4, 5, 6\n"),
    ("tables: one place of bit 2", "    .quad 0xffffffff00000000, 0xffffffff00000000\n", "    .quad 0xffffffff00000000, 0x00ffffff00000000\n"),
    ("tables: place 0 has bit 0", "    .quad 0xff00ff00ff00ff00, 0xff00ff00ff00ff00\n", "    .quad 0xff00ff00ff00ffff, 0xff00ff00ff00ff00\n"),
    ("tables: keeps the wrong half", "    bit v0.16b, v2.16b, v\\bit\\().16b\n", "    bif v0.16b, v2.16b, v\\bit\\().16b\n"),
    ("tables: squares first", "    mul v2.16b, v0.16b, v1.16b\n    mul v1.16b, v1.16b, v1.16b\n", "    mul v1.16b, v1.16b, v1.16b\n    mul v2.16b, v0.16b, v1.16b\n"),
    ("tables: starts 32 to 63 change places", "    stp q3, q4, [x12, #32]\n", "    stp q4, q3, [x12, #32]\n"),
    ("tables: starts 48 to 63 missing", "    stp q3, q4, [x12, #32]\n", "    str q3, [x12, #32]\n"),
    ("tables: starts 16 to 31 missing", "    stp q0, q2, [x12]\n", "    str q0, [x12]\n"),
    ("tables: inverse of five bits", "    msub w9, w24, w8, w9\n    mul w8, w8, w9\n", "    msub w9, w24, w8, w9\n"),
    ("tables: top bit of the seed", "    eor w9, w23, #128\n", "    mov w9, w23\n"),
    ("tables: no zero block", "    str q0, [sp, #.Njson_hash_ZERO]\n", ""),
]


def plant(work, kernel, calls, seed):
    """Every planted fault has to be found, and the kernel as it is must pass."""
    source, missed = Path(kernel).read_text(), []
    for name, *edits in [("none", "", "")] + PLANTED:
        changed = source
        for old, new in zip(edits[::2], edits[1::2]):
            if old and changed.count(old) != 1:
                raise SystemExit(f"{name}: {changed.count(old)} places for {old!r}")
            changed = changed.replace(old, new) if old else changed
        (work / "planted.s").write_text(changed)
        check, found = build(work, work / "planted.s", only=True), None
        for part, number in (("tables", 0), ("letters", 0), ("alone", calls), ("sequences", calls), ("far", calls // 10)):
            try:
                p = subprocess.run([check, part, str(seed), str(number)], capture_output=True, text=True, timeout=60)
            except subprocess.TimeoutExpired:
                found = f"{part}: does not end"
                break
            if p.returncode:
                lines = p.stdout.splitlines() or [f"status {p.returncode}"]
                found = f"{part}: {lines[0]}" + (f" | {lines[1][:60]}" if len(lines) > 1 else "")
                break
        print(f"{'found ' if found else 'passed'} {name:46} {found or ''}", flush=True)
        if (found is None) != (name == "none"):
            missed.append(name)
    print(f"{len(PLANTED)} planted, missed: {missed or 'none'}")
    return not missed


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--work", type=Path)
    options.add_argument("--calls", type=int, default=200000)
    options.add_argument("--seed", type=int, default=1)
    options.add_argument("--jobs", type=int, default=1)
    options.add_argument("--kernel", type=Path, default=PACKAGE / "arm64/hash.s")
    options.add_argument("--alone", action="store_true", help="leave out the compiled package")
    options.add_argument("--planted", action="store_true", help="plant faults in the kernel and expect to find them")
    o = options.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        work = (o.work or Path(temporary)).resolve()
        work.mkdir(parents=True, exist_ok=True)
        if o.planted:
            raise SystemExit(0 if plant(work, o.kernel, o.calls, o.seed) else 1)
        check = build(work, o.kernel, o.alone)
        parts = [("letters", 0), ("tables", 0), ("far", o.calls // 10), ("alone", o.calls), ("sequences", o.calls)] + ([] if o.alone else [("compiled", o.calls // 4), ("escapes", o.calls // 4)])
        todo = [(name, o.seed + job, calls) for job in range(o.jobs) for name, calls in parts if job == 0 or name not in ("letters", "tables", "far")]
        running, bad = [], 0
        while todo or running:
            while todo and len(running) < o.jobs:
                name, seed, calls = todo.pop(0)
                running.append(subprocess.Popen([check, name, str(seed), str(calls)], stdout=subprocess.PIPE, text=True))
            p = running.pop(0)
            said = p.communicate()[0]
            print(said, end="", flush=True)
            bad |= p.returncode != 0
            if p.returncode and not said:
                print("stopped with status", p.returncode)
        if bad:
            raise SystemExit(1)
        if not o.alone:
            python_check(work, o.seed)


if __name__ == "__main__":
    main()
