"""Attack the JSON kernels with malformed and boundary inputs.

The same Vela program is assembled twice: once with the native kernels from
src/arm64 attached and once without, so every function runs as a kernel and as
the portable Vela body. probe.c calls both with text and buffers against
inaccessible pages and compares results, outputs and preserved registers.
Two readers written from RFC 8259 alone, one here and one in probe.c, decide
which documents are valid and what they contain.

    python3 differential.py [TEST ...]          the bounded regression suite, or some of its tests
    python3 differential.py --long CALLS --seed N [--jobs J] [--only NAME]
    python3 differential.py --root CHECKOUT     test the kernels of another tree
"""
import argparse
import json
import math
import os
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
U64 = (1 << 64) - 1
sys.set_int_max_str_digits(0)
FNV, PRIME = 14695981039346656037, 1099511628211

# One line for each function: name, argument layout, number of results (3 is a
# text). A name missing from the sources under test is left out. probe.c
# makes up the arguments, and bends some of them out of their contract:
#   T text   B the same text as a Blob   L a view of it,
#   or an array with it
#   P position, near the given byte class
#   Q end of the string at P, Qe of its contents   E end of the value at P
#   Pi sets the top bit for a start inside a string   K key text   W literal
#   C byte at P   D depth   H seed   F factor   M 0..3   G code point
#   N small number, Nu words of spans, Na output position, Nq encoded size
# and the buffers, each between inaccessible pages:
#   O words: Of Or Op Os have documented scratch, Oe tape, Ot totals, Ox rows,
#   Oc cursor, Ok On stream columns   R small counter   S spans
#   X state, Xb with a word for json.streamBytes
#   V a vector with the plan of a row   Y byte vector   Z bytes: Zu decoded
#   text, Zx private storage of a returned text
TABLE = [
    ("skip", "T Pw", 1),
    ("digits", "T P0", 1),
    ("numberEnd", "T P0", 1),
    ("wordEnd", "T Pa W", 1),
    ("unit", "T Pu", 1),
    ("escapedEnd", "T Pe", 1),
    ("stringEnd", 'T P"', 1),
    ("keyMatches", 'T P" Q K', 1),
    ("portableAtom", "T Pa C", 1),
    ("portableScan", "T Pv D", 1),
    ("portableQuoted", 'T P"', 2),
    ("portableSize", "T", 1),
    ("portableScalar", "Z M G", 1),
    ("portableEscapeCode", "T Pe", 1),
    ("portablePrefix", "B P P N", 1),
    ("portableStringStop", "B Ps", 1),
    ("portableStringEnd", 'T B P"', 1),
    ("portableHashRun", "B Ps H F", 2),
    ("portableHashSimple", "B Ps H F R", 2),
    ("portableDigits", "T P0 H", 2),
    ("portableFixed", "T P0", 2),
    ("portableBinary", "T P0", 2),
    ("portableNumberRows", "T P[ Or", 2),
    ("portableFlat", "T P{ H F Of", 2),
    ("portableEvents", "T Oe", 1),
    ("portableRepeat", "T B P{ M Vp Op", 1),
    ("portableRepeats", "T B P{ M Vp Os O Oc", 1),
    ("portableQuote", "T", 3),
    ("portableQuoteSize", "T", 1),
    ("portableEncode", "T Nq Zx", 3),
    ("portableAppendRun", "Y T P", 1),
    ("portableAppendRange", "Y T P P", 1),
    ("portableAppendCompact", "Y T Pi E", 1),
    ("appendString", "Y T", 0),
    ("appendValue", "Y T P", 1),
    ("portableUnescape", "T Ps Qe Zu Na", 1),
    ("hashDecode", "T Ps Qe Zu Na", 1),
    ("hashEscaped", "T Ps Qe H F", 2),
    ("portableNumber", "T P0", 2),
    ("hashSpans", "T S Nu H F O2", 0),
    ("hashSpansBytes", "L S Nu H F O2", 0),
    ("stream", "T X Ok Ok On", 1),
    ("portableStream", "T X Ok Ok On", 1),
    ("streamBytes", "L Xb Ok Ok On", 1),
    ("portableStreamBytes", "L Xb Ok Ok On", 1),
    # Whole operations, written in Vela below.
    ("x_parse", "T", 1),
    ("x_index", "T", 3),
    ("x_get", "T K", 3),
    ("x_at", "T M", 3),
    ("x_unquote", 'T P" Q', 3),
    ("x_rows", "T M Ox", 1),
    ("x_array", "T M Ox", 1),
    ("x_repeat", "T P{ P{ M", 3),
    ("x_mixed", "T P{ M N", 3),
    ("x_named", "T K P{ M Ol O Oo Oc", 1),
    ("x_batch", "T K M O O", 1),
    ("x_walk", "T Ot", 1),
    ("x_utf8", "L P P", 1),
]
# Kernels that take a dictionary. An operation above reaches them instead, and
# arm64_records.py calls them with hostile arguments.
WITHIN = {"portableMixedRow": "x_mixed", "portableMixedRows": "x_mixed"}
HELPERS = """
fn x_parse(doc: string) -> u64 {
    parsed = json.parse(doc)
    if parsed.ok { return 1 }
    return 0
}

fn x_utf8(data: u8[], start: u64, stop: u64) -> u64 {
    if scan.utf8(data, start, stop) { return 1 }
    return 0
}

fn x_index(doc: string) -> string {
    fields = dict()
    fields["old"] = 7
    done = json.index(doc, mut fields)
    out = text(fields.len)
    if done.ok { out = out + "ok" }
    for i in 0..fields.len {
        key = keyAt(fields, i)
        out = out + "|" + key + "=" + text(fields[key])
    }
    return out
}

fn x_told(r: Result) -> string {
    if r.ok { return "=" + r.value }
    return "!" + r.error
}

fn x_get(doc: string, key: string) -> string { return x_told(json.get(doc, key)) }

fn x_at(doc: string, i: u64) -> string { return x_told(json.at(doc, i)) }

fn x_unquote(doc: string, start: u64, end: u64) -> string {
    part = slice(doc, start, end)
    if !part.ok { return "range" }
    return x_told(json.portableUnquote(part.value))
}

fn x_columns(mut fields: dict) {
    fields["n"] = 0
    fields["p"] = 0
    fields["x"] = 0
}

// The dictionary must come back with its keys and zeroes.
fn x_kept(fields: dict, result: u64) -> u64 {
    if fields.len != 3 || fields["n"] + fields["p"] + fields["x"] != 0 { return ~0 }
    return result
}

fn x_rows(doc: string, count: u64, mut out: u64[]) -> u64 {
    fields = dict()
    x_columns(mut fields)
    result = json.numericRows(doc, "data", count, mut fields, mut out)
    return x_kept(fields, result)
}

fn x_array(doc: string, count: u64, mut out: u64[]) -> u64 {
    fields = dict()
    x_columns(mut fields)
    result = json.portableNumericArray(doc, count, mut fields, mut out)
    return x_kept(fields, result)
}

// Learn the layout of one record and repeat it on another.
fn x_repeat(doc: string, first: u64, second: u64, count: u64) -> string {
    data = scan.asBytes(doc)
    if !data.ok || first >= doc.len || doc[first] != '{' || second >= doc.len { return "none" }
    if doc[second] != '{' { return "none" }
    fields = dict()
    fields["n"] = 1
    fields["p"] = 2
    fields["x"] = 3
    layout = array(160)
    row = array(3)
    if json.portableRecord(doc, data.value, first, count, fields, mut layout, mut row) == 0 { return "first" }
    plan = vector()
    if !json.portableLayout(data.value, layout, 3, mut plan) { return "layout" }
    for i in 0..3 { row[i] = 0 }
    end = json.portableRepeat(doc, data.value, second, count, plan, mut row)
    if end == 0 { return "0" }
    return text(end) + " " + text(row[0]) + " " + text(row[1]) + " " + text(row[2])
}

// Read records of any layout, and return a digest of their rows.
fn x_mixed(doc: string, start: u64, count: u64, most: u64) -> string {
    if start >= doc.len || doc[start] != '{' { return "none" }
    fields = dict()
    fields["n"] = 1
    fields["p"] = 2
    fields["x"] = 3
    layout = array(201)
    json.portableNames(fields, mut layout, 160)
    row = array(3)
    out = array(3 * (doc.len - start) / 2 + 3)
    cursor = array(3)
    cursor[2] = most
    if most > 30 { cursor[2] = ~0 }
    end = json.portableMixedRows(doc, start, count, fields, mut layout, mut row, mut out, mut cursor)
    sum = 0
    for i in 0..out.len { sum = (sum ^ out[i]) * 1099511628211 }
    return text(end) + " " + text(cursor[0]) + " " + text(cursor[1]) + " " + text(sum)
}

// The same with any names, one per line, and buffers of the caller's.
fn x_named(doc: string, names: string, start: u64, count: u64, mut layout: u64[], mut row: u64[], mut out: u64[], mut cursor: u64[]) -> u64 {
    fields = dict()
    from = 0
    if names.len != 0 {
        for i in 0..names.len + 1 {
            if i < names.len && names[i] != '\\n' { continue }
            name = slice(names, from, i)
            if name.ok { fields[name.value] = 0 }
            from = i + 1
        }
    }
    // Number them as portableProjection does.
    for i in 0..fields.len {
        name = keyAt(fields, i)
        fields[name] = i + 1
    }
    if layout.len >= 201 {
        for i in 160..201 { layout[i] = 0 }
        json.portableNames(fields, mut layout, 160)
    }
    return json.portableMixedRows(doc, start, count, fields, mut layout, mut row, mut out, mut cursor)
}

// One call of json.streamRows with any state, and any names, one per line.
fn x_batch(doc: string, names: string, count: u64, mut state: u64[], mut out: u64[]) -> u64 {
    fields = dict()
    from = 0
    if names.len != 0 {
        for i in 0..names.len + 1 {
            if i < names.len && names[i] != '\\n' { continue }
            name = slice(names, from, i)
            if name.ok { fields[name.value] = 0 }
            from = i + 1
        }
    }
    return json.streamRows(doc, mut state, count, mut fields, mut out)
}

fn x_walk(doc: string, mut stats: u64[]) -> u64 {
    walk(doc, mut stats)
    return 1
}
"""
SAMPLE = {"T": "s", "B": "b", "L": "view(b, 0, b.len)", "K": "s", "W": "s", "R": "mut o{}", "O": "mut o{}", "S": "mut o{}",
          "X": "mut o{}", "Z": "mut z", "V": "v", "Y": "mut y"}
# Functions that a program cannot name. Another one in the table calls them.
PRIVATE = {"portableEncode"}

# Defects that the probe must notice: name, function it damages, code that runs
# in front of the kernel (one instruction between semicolons), and the report. They show that silence means something.
PLANTED = [
    ("one_byte_past_the_end", "skip", "ldur x9, [x0, #-8]; ldrb w9, [x0, x9]", "signal"),
    ("one_byte_before_the_length", "skip", "ldurb w9, [x0, #-9]", "signal"),
    ("unchecked_offset", "stringEnd", "ldrb w9, [x0, x1]", "signal"),
    ("word_past_the_buffer", "portableNumberRows", "ldur x9, [x2, #-8]; str xzr, [x2, x9, lsl #3]", "signal|next to"),
    ("word_before_the_buffer", "portableFlat", "stur xzr, [x4, #-16]", "signal|next to"),
    ("longer_buffer", "portableEvents", "ldur x9, [x1, #-8]; add x9, x9, #1; stur x9, [x1, #-8]", "length of argument|signal|returned"),
    ("writes_to_the_text", "portableQuoted", "ldur x9, [x0, #-8]; cbz x9, 1f; strb wzr, [x0]; 1:", "wrote|returned"),
    ("saved_register", "portableDigits", "mov x19, #0", "callee-saved"),
    ("saved_vector", "portableDigits", "movi v8.2d, #0", "callee-saved"),
    ("endless_loop", "skip", "ldur x9, [x0, #-8]; cmp x1, x9; 1: b.eq 1b", "HUNG"),
    ("ignores_the_last_block", "portableStringStop", "ldur x9, [x0, #-8]; tst x9, #15; b.ne 1f; mov x0, x9; ret; 1:", "returned"),
    ("accepts_a_control_byte", "skip", "ldur x9, [x0, #-8]; cmp x1, x9; b.hs 1f; ldrb w9, [x0, x1]; cmp w9, #11; cinc x1, x1, eq; 1:", "returned"),
    ("count_after_failure", "portableHashSimple", "ldur x9, [x4, #-8]; cbz x9, 1f; ldr x9, [x4]; add x9, x9, #1; str x9, [x4]; 1:", "argument 4"),
    ("returns_instead_of_a_trap", "portableEscapeCode", "ldur x9, [x0, #-8]; cmp x1, x9; b.lo 1f; mov x0, #0; ret; 1:", "portable body trapped"),
    ("word_before_a_view", "portableStreamBytes", "and x9, x0, #0x7fffffffffffffff; ldr x9, [x9]; ldur x9, [x9, #-8]", "signal"),
    ("word_of_the_caller", "portableStreamBytes", "ldur x9, [x1, #-8]; cmp x9, #17; b.lo 1f; str xzr, [x1, #128]; 1:", r"state\[16\]"),
]

# The end of stream_number_near in stream.s. If a number begins where the kernel
# expects it, the kernel goes on from there and does not wait for the offset.
SHORTCUT = """    cmp x10, x14
    b.ne 9f
    mov x10, x14
9:  ldrb w11, [x0, x10]
"""

# u64 call(fn, args[8], result[2]). The record at sp is the process entry that
# the collector expects, then the caller's registers. Every register that a
# Vela function must preserve holds a known value during the call.
# Keep state[0], the first argument behind the text, if nothing is there yet.
TAKEN = """    ldur x17, [x1, #-8]
    cbz x17, .Ntaken{0}
    adrp x16, _k_taken@PAGE
    add x16, x16, _k_taken@PAGEOFF
    ldr x17, [x16, #8 * {0}]
    cmn x17, #1
    b.ne .Ntaken{0}
    ldr x17, [x1]
    str x17, [x16, #8 * {0}]
.Ntaken{0}:
"""
CALL = """
.text
.p2align 2
.globl _{0}_call
_{0}_call:
    sub sp, sp, #224
    stp x29, x30, [sp, #32]
    add x29, sp, #32
    stp x19, x20, [sp, #48]
    stp x21, x22, [sp, #64]
    stp x23, x24, [sp, #80]
    stp x25, x26, [sp, #96]
    stp x27, x28, [sp, #112]
    stp d8, d9, [sp, #128]
    stp d10, d11, [sp, #144]
    stp d12, d13, [sp, #160]
    stp d14, d15, [sp, #176]
    mov x9, sp
    stp x2, x9, [sp, #192]
    add x9, sp, #24
    stp xzr, x9, [sp]
    stp x9, xzr, [sp, #16]
    adrp x10, .Kargs@PAGE
    mov x9, sp
    str x9, [x10, .Kargs@PAGEOFF]
    mov x16, x0
    mov x17, x1
.irp n, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28
    mov x\\n, #(\\n * 2 + 1)
    movk x\\n, #0xa5a5, lsl #48
.endr
.irp n, 8, 9, 10, 11, 12, 13, 14, 15
    mov x9, #(\\n * 2 + 1)
    movk x9, #0x5a5a, lsl #48
    fmov d\\n, x9
.endr
    ldp x0, x1, [x17]
    ldp x2, x3, [x17, #16]
    ldp x4, x5, [x17, #32]
    ldp x6, x7, [x17, #48]
    blr x16
    mov x10, #0
    mov x11, #1
.irp n, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28
    mov x9, #(\\n * 2 + 1)
    movk x9, #0xa5a5, lsl #48
    cmp x\\n, x9
    csel x12, xzr, x11, eq
    orr x10, x10, x12
    lsl x11, x11, #1
.endr
.irp n, 8, 9, 10, 11, 12, 13, 14, 15
    mov x9, #(\\n * 2 + 1)
    movk x9, #0x5a5a, lsl #48
    fmov x12, d\\n
    cmp x12, x9
    csel x12, xzr, x11, eq
    orr x10, x10, x12
    lsl x11, x11, #1
.endr
    add x9, sp, #32
    cmp x29, x9
    csel x12, xzr, x11, eq
    orr x10, x10, x12
    lsl x11, x11, #1
    ldr x12, [x29, #168]
    mov x9, sp
    cmp x12, x9
    csel x12, xzr, x11, eq
    orr x10, x10, x12
    ldr x2, [x29, #160]
    stp x0, x1, [x2]
    mov x0, x10
    ldp d14, d15, [x29, #144]
    ldp d12, d13, [x29, #128]
    ldp d10, d11, [x29, #112]
    ldp d8, d9, [x29, #96]
    ldp x27, x28, [x29, #80]
    ldp x25, x26, [x29, #64]
    ldp x23, x24, [x29, #48]
    ldp x21, x22, [x29, #32]
    ldp x19, x20, [x29, #16]
    // Nothing may be read below sp: a signal handler uses that memory.
    mov x9, x29
    ldp x29, x30, [x9]
    add sp, x9, #192
    ret
.section __DATA,__const
.p2align 3
.globl _{0}_table
_{0}_table:
"""


def build(root, work, planted=()):
    """Assemble the program with and without kernels and link both to probe.c.
    Replace the table with planted defects if there are any."""
    root, work = Path(root), Path(work)
    package = root / "packages/vela-json/src"
    sources = (package / "json.vel").read_text() + (package / "portable.vel").read_text()
    defined = set(re.findall(r"^fn (\w+)\(", sources, re.M))
    stream = (root / "bench/homepage/streams/stream.vel").read_text()
    # An older tree may lack functions that an operation needs.
    parts = re.split(r"(?m)^(?=(?://.*\n)*fn x_)", HELPERS)
    operations = "".join(x for x in parts if not set(re.findall(r"json\.(portable\w+)\(", x)) - defined)
    if re.search(r"^fn walk\(\w+: string, data: ", stream, re.M):
        # An older tree passes the same text a second time, as bytes.
        operations = operations.replace("    walk(doc, mut stats)\n", "    data = scan.asBytes(doc)\n    if !data.ok { return 2 }\n"
                                        "    walk(doc, data.value, mut stats)\n")
    program = stream[:stream.index("\nfn main()")] + "\n" + operations
    helpers = set(re.findall(r"^fn (x_\w+)\(", operations, re.M))
    table = [e for e in TABLE if e[0] in defined or e[0] in helpers]
    kernels = "".join(p.read_text() for p in sorted((package / "arm64").glob("*.s")))
    hooked = set(re.findall(r"^// hook user_9600_json_(\w+) ", kernels, re.M))
    unknown = hooked - {name for name, _, _ in table} - {k for k, v in WITHIN.items() if v in helpers}
    if unknown:
        raise SystemExit("add these kernels to TABLE in differential.py: " + ", ".join(sorted(unknown)))
    # Name every function once so the compiler keeps it. Nothing calls reach.
    program += "\nfn reach(s: string, b: Blob, mut z: u8[], v: vector, mut y: byteVector) {\n"
    program += "".join(f"    o{i} = array(9)\n" for i in range(8))
    for i, (name, layout, results) in enumerate(table):
        if name in PRIVATE:
            continue
        args = ", ".join(SAMPLE.get(token[0], "1").format(j) for j, token in enumerate(layout.split()))
        program += f"    {f'r{i} = ' if results else ''}{name if name in helpers else 'json.' + name}({args})\n"
    program += ("}\n\nfn main() {\n    z = bytes(9)\n    v = vector()\n    y = byteVector()\n"
                "    data = readBlob(arg(2))?\n    reach(arg(1), data, mut z, v, mut y)\n}\n")
    (work / "program.vel").write_text(program)
    (work / "decimal.vel").write_bytes((root / "packages/vela/bootstrap/core/decimal.vel").read_bytes())
    env = dict(os.environ, VELA_DRIVER="self-hosted")
    made = subprocess.run([root / "vela", "asm", work / "program.vel", "-o", work / "listing.s"],
                          env=env, stderr=subprocess.PIPE, text=True)
    if made.returncode:
        raise SystemExit("cannot compile the probe program\n" + made.stderr)
    driver = root / ".build/darwin-arm64/vela-darwin"
    (work / "abi.s").write_text(".set VELA_HOSTED, 1\n" + (root / "tools/darwin/abi.s").read_text())
    clang = ["/usr/bin/clang", "-arch", "arm64"]
    subprocess.run([*clang, "-c", "abi.s", "-o", "abi.o"], cwd=work, check=True)
    for prefix, mode in (("k", "vector"), ("v", "scalar")):
        text = subprocess.check_output([driver, "render", root, "library", mode]).decode()
        text += subprocess.check_output([driver, "program", work / "listing.s", mode, *sorted((package / "arm64").glob("*.s"))]).decode()
        attached = set(re.findall(r"^user_9600_json_(\w+):\n    b \.N", text, re.M))
        if attached != (hooked if prefix == "k" else set()):
            raise SystemExit(f"{prefix}: expected kernels {sorted(hooked)}, found {sorted(attached)}")
        if prefix == "k":
            # Note where the Vela body first takes over, see kept_mode in probe.c.
            for slot, name in enumerate(("portableStream", "portableStreamBytes")):
                label = f".Njson_{name}_body:\n"
                text = text.replace(label, label + TAKEN.format(slot))
            text += "\n.data\n.p2align 3\n.globl _k_taken\n_k_taken:\n    .quad 0, 0\n"
        text += CALL.format(prefix)
        entry = {name: f"user_9600_{name if name in helpers else 'json_' + name}" for name, _, _ in table}
        text += "".join(f"    .quad {prefix == 'k' and 'Lplanted_' + name or entry[on]}\n" for name, on, _, _ in planted)
        text += "" if planted else "".join(f"    .quad {label}\n" for label in entry.values())
        if prefix == "k":
            text += ".text\n.p2align 2\n" + "".join(
                f"Lplanted_{name}:\n{code.replace('; ', chr(10))}\n    b {entry[on]}\n" for name, on, code, _ in planted)
        (work / f"{prefix}.s").write_text(text)
        (work / f"{prefix}.exports").write_text(f"_{prefix}_call\n_{prefix}_table\n" + "_k_taken\n" * (prefix == "k"))
        subprocess.run([*clang, "-c", f"{prefix}.s", "-o", f"{prefix}0.o"], cwd=work, check=True)
        subprocess.run([*clang, "-r", "-nostdlib", f"-Wl,-exported_symbols_list,{prefix}.exports",
                        f"{prefix}0.o", "abi.o", "-o", f"{prefix}.o"], cwd=work, check=True)
    if planted:
        layouts = {name: (layout, results) for name, layout, results in table}
        table = [(name, *layouts[on]) for name, on, _, _ in planted]
    rows = ", \\\n    ".join("{%s, %s, %d, %d}" % (json.dumps(n), json.dumps(a), r, n in hooked) for n, a, r in table)
    (work / "table.h").write_text(f"#define ENTRIES \\\n    {rows}\n")
    subprocess.run([*clang, "-O2", "-Wall", "-Wextra", "-Werror", "-I", work, HERE / "probe.c",
                    work / "k.o", work / "v.o", "-Wl,-stack_size,0x2000000", "-o", work / "probe"], check=True)
    return work / "probe", [name for name, _, _ in table], sorted(hooked)


# ---- The reference reader. It splits tokens with one expression, decodes
# strings with Python's own UTF-8 encoder and rounds numbers with float().
TOKEN = re.compile(rb'''[ \t\n\r]*(?:
    (?P<mark>[][{}:,])
  | "(?P<text>(?:[^"\\\x00-\x1f]++|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*+)"
  | (?P<number>-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)
  | (?P<word>true|false|null)
  | (?P<end>\Z))''', re.X)
ESCAPE = re.compile(rb'\\u([dD][89abAB]..)\\u([dD][c-fC-F]..)|\\u(....)|\\(.)', re.S)
SHORT = {b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r", b"t": b"\t"}
OBJS, ARRS, KEYS, STRS, NUMS, TRUES, FALSES, NULLS, KEY_BYTES, STR_BYTES, KEY_HASH, STR_HASH, NUM_BITS = range(13)


class Invalid(Exception):
    pass


def decode(raw):
    def one(m):
        if m[1]:
            return chr(0x10000 + ((int(m[1], 16) - 0xD800) << 10) + int(m[2], 16) - 0xDC00).encode()
        if m[3]:
            unit = int(m[3], 16)
            if unit == 0 or 0xD800 <= unit < 0xE000:
                raise Invalid
            return chr(unit).encode()
        return SHORT.get(m[4], m[4])
    return ESCAPE.sub(one, raw) if b"\\" in raw else raw


def fnv(data):
    h = FNV
    for byte in data:
        h = (h ^ byte) * PRIME & U64
    return h


class Node:
    """A value: tag, source offsets, and children or the decoded payload."""
    __slots__ = ("tag", "start", "end", "data")

    def __init__(self, tag, start):
        self.tag, self.start, self.end, self.data = tag, start, start, None


def read(doc, limit=128):
    """Return the root and the event tape, or raise Invalid."""
    if 0 in doc:
        raise Invalid
    pos, stack, tape, root = 0, [], [], None
    expect = "value"  # value, first (value or close), key, firstkey, colon, after, end
    while True:
        m = TOKEN.match(doc, pos)
        if not m:
            raise Invalid
        kind, pos = m.lastgroup, m.end()
        start = m.start(kind) - (kind == "text")
        mark = m["mark"]
        if expect == "end":
            if kind != "end":
                raise Invalid
            return root, tape
        if expect == "colon":
            if mark != b":":
                raise Invalid
            expect = "value"
            continue
        if expect == "after" and mark == b",":
            expect = "key" if stack[-1].tag == "{" else "value"
            continue
        if expect in ("after", "first", "firstkey") and mark and mark in b"]}":
            node = stack.pop()
            if ord(mark) != ord(node.tag) + 2:
                raise Invalid
            node.end = pos
            tape[node.data[1]][0] = len(node.data[0]) << 8 | ord(node.tag)
            node.data = node.data[0]
            expect = "after" if stack else "end"
            continue
        if expect == "after" or kind == "end":
            raise Invalid
        if expect in ("key", "firstkey"):
            if kind != "text":
                raise Invalid
            key = decode(m["text"])
            tape.append([len(key) << 8 | ord("k"), start])
            stack[-1].data[0].append([key, None, start])
            expect = "colon"
            continue
        if mark:
            if mark not in b"[{" or len(stack) == limit:
                raise Invalid
            node = Node(mark.decode(), start)
            node.data = ([], len(tape))
            tape.append([0, start])
        elif kind == "text":
            node = Node('"', start)
            node.data = decode(m["text"])
            tape.append([len(node.data) << 8 | ord('"'), start])
        elif kind == "number":
            node = Node("0", start)
            node.data = m["number"]
            tape.append([len(node.data) << 8 | ord("0"), start])
        else:
            node = Node(chr(m["word"][0]), start)
            tape.append([ord(node.tag), start])
        node.end = pos
        if not stack:
            root = node
        elif stack[-1].tag == "{":
            stack[-1].data[0][-1][1] = node
        else:
            stack[-1].data[0].append(node)
        if mark:
            stack.append(node)
            expect = "firstkey" if mark == b"{" else "first"
        else:
            expect = "after" if stack else "end"


def totals(root):
    """The 13 counters of the streaming benchmark, or None beyond binary64."""
    out, todo = [0] * 13, [root]
    while todo:
        node = todo.pop()
        if node.tag == "{":
            out[OBJS] += 1
            for key, child, _ in node.data:
                out[KEYS] += 1
                out[KEY_BYTES] += len(key)
                out[KEY_HASH] += fnv(key)
                todo.append(child)
        elif node.tag == "[":
            out[ARRS] += 1
            todo.extend(node.data)
        elif node.tag == '"':
            out[STRS] += 1
            out[STR_BYTES] += len(node.data)
            out[STR_HASH] += fnv(node.data)
        elif node.tag == "0":
            number = float(node.data)
            if math.isinf(number):
                return None
            out[NUMS] += 1
            out[NUM_BITS] += struct.unpack("<Q", struct.pack("<d", number))[0]
        else:
            out[{"t": TRUES, "f": FALSES, "n": NULLS}[node.tag]] += 1
    return [n & U64 for n in out]


def python_value(node):
    """The same value as json.loads, for the comparison with Python."""
    if node.tag == "{":
        return {key.decode(): python_value(child) for key, child, _ in node.data}
    if node.tag == "[":
        return [python_value(child) for child in node.data]
    if node.tag == '"':
        return node.data.decode()
    if node.tag == "0":
        return float(node.data) if re.search(rb"[.eE]", node.data) else int(node.data)
    return {"t": True, "f": False, "n": None}[node.tag]


def project(table, count, room):
    """Rows of the columns n, p and x, or None."""
    if table is None or table.tag != "[" or any(row.tag != "{" for row in table.data):
        return None
    out = []
    for row in table.data:
        last = {key: child for key, child, _ in row.data}
        for j, name in enumerate((b"n", b"p", b"x")):
            node = last.get(name)
            if j >= count:
                out.append(node.start if node else 0)
                continue
            if node is None or node.tag != "0" or not node.data.isdigit() or int(node.data) > U64:
                return None
            out.append(int(node.data))
    return out if len(out) <= room else None


# ---- The client of probe.c.
OUTCOMES = ("returned", "fault", "stopped", "trapped", "hung")


class Probe:
    def __init__(self, program, names, hooked):
        self.program, self.names, self.hooked = program, names, hooked
        self.layout = {name: layout.split() for name, layout, _ in TABLE}

    def request(self, name, text, *args, mode=0, salt=0, counts=None, small_stack=False, below=0):
        """Pack one call. Skip the text itself in args. A buffer is either its
        length, filled with zeroes, or its contents as a list or bytes.
        counts[i] is the used part of vector i, by default all of it. For a
        stream it holds the three settings of its driver, all mandatory.
        small_stack runs the kernel on a stack of 64 KB. With below the text
        is the end of a view of 2**32 - below bytes, and nothing maps the
        bytes in front of it."""
        args, values, key, data, counts = list(args), [], b"", b"", dict(counts or {})
        allowed = {1, 2, 3} if "X" in {token[0] for token in self.layout[name]} else {i for i, token in enumerate(self.layout[name]) if token[0] in "VY"}
        if set(counts) - allowed or (1 in allowed and len(allowed) == 3 and set(counts) != allowed):
            raise ValueError(f"{name} takes counts for {sorted(allowed)}, not {sorted(counts)}")
        for token in self.layout[name]:
            if token[0] in "TBL":
                values.append(0)
            elif token[0] in "KW":
                key = args.pop(0)
                values.append(0)
            elif token[0] in "ROSXVYZ":
                size = 1 if token[0] in "YZ" else 8
                given = args.pop(0)
                if isinstance(given, int):
                    given = bytes(given * size)
                elif not isinstance(given, bytes):
                    given = struct.pack(f"<{len(given)}Q", *(word & U64 for word in given))
                values.append(len(given) // size)
                data += given + bytes(-len(given) % 8)
            else:
                values.append(args.pop(0) & U64)
        if args:
            raise ValueError("too many arguments for " + name)
        values += [0] * (8 - len(values))
        mode |= small_stack << 2 | below << 3
        return struct.pack("<21Q", self.names.index(name), mode, salt, len(text), len(key), *values,
                           *(counts.get(i, n if i in allowed else 0) for i, n in enumerate(values))) + text + key + data

    def call(self, requests):
        """Yield (kernel, portable, reason) for each request, where each form
        is (outcome, first, second, bytes of the output or text)."""
        out = subprocess.run([self.program, "call"], input=b"".join(requests), stdout=subprocess.PIPE)
        data, at, count = out.stdout, 0, 0
        while at < len(data):
            forms = []
            for _ in range(2):
                outcome, first, second, _, n = struct.unpack_from("<5Q", data, at)
                at += 40
                forms.append((OUTCOMES[outcome], first, second, data[at:at + n]))
                at += n
            bad, n = struct.unpack_from("<2Q", data, at)
            at += 16
            yield *forms, data[at:at + n].decode(errors="replace") if bad else ""
            at += n
            count += 1
        if out.returncode or count != len(requests):
            raise AssertionError(f"the probe ended with {out.returncode} after {count} of {len(requests)} calls")

    def dump(self, seed, first, count):
        """Yield generated documents with the verdict of the reader in C."""
        data = subprocess.run([self.program, "dump", str(seed), str(first), str(count)],
                              stdout=subprocess.PIPE, check=True).stdout
        at = 0
        while at < len(data):
            head = struct.unpack_from("<16Q", data, at)
            at += 128
            doc = data[at:at + head[0]]
            at += head[0]
            yield doc, head[1], list(head[2:15]), struct.unpack_from(f"<{head[15]}Q", data, at)
            at += 8 * head[15]


def words(data):
    return list(struct.unpack(f"<{len(data) // 8}Q", data))


ROOM, TAPE = 24, 8000  # words for projected rows and for events


def document_requests(probe, doc):
    yield probe.request("x_parse", doc)
    yield probe.request("x_walk", doc, 13)
    yield probe.request("portableEvents", doc, min(len(doc) + 1, TAPE))
    yield probe.request("x_index", doc)
    for count in range(4):
        yield probe.request("x_rows", doc, count, ROOM)
        yield probe.request("x_array", doc, count, ROOM)


def expected(doc):
    """What document_requests must return, from the reference reader."""
    try:
        root, tape = read(doc)
    except Invalid:
        root, tape = None, []
    sums = totals(root) if root else None
    top = {key: child for key, child, _ in root.data} if root and root.tag == "{" else None
    flat = [word for pair in tape for word in pair]
    yield int(root is not None), None
    yield int(sums is not None), sums or [0] * 13
    yield (len(tape), flat) if len(flat) <= min(len(doc) + 1, TAPE) else (0, [0] * len(flat))
    if top is None:
        yield None, b"0"
    else:
        yield None, b"%dok" % len(top) + b"".join(b"|%s=%d" % (k, v.start) for k, v in top.items())
    try:
        # A bare array has the depth budget of one wrapped in an object.
        array = read(doc, 127)[0]
    except Invalid:
        array = None
    for count in range(4):
        for table in (top.get(b"data") if top else None, array):
            rows = project(table, count, ROOM)
            yield (0, None) if rows is None else (1 + len(rows) // 3, rows)


def check_documents(probe, docs, complain):
    """Compare both forms with the reference reader on every operation."""
    docs = list(docs)
    answers = probe.call([r for doc in docs for r in document_requests(probe, doc)])
    for doc in docs:
        for (result, output), request in zip(expected(doc), ("x_parse", "x_walk", "portableEvents", "x_index",
                *(f"{name} {count}" for count in range(4) for name in ("x_rows", "x_array")))):
            kernel, portable, reason = next(answers)
            if reason:
                complain(f"{request} {doc!r}: {reason}")
            for form, (outcome, first, _, data) in (("kernel", kernel), ("portable", portable)):
                if request == "x_index":
                    good = data == output
                else:
                    got = words(data)
                    good = first == result and (output is None or got[:len(output)] == output)
                    if request.startswith(("x_rows", "x_array")) and result == 0:
                        good = good and not any(got)
                if outcome != "returned" or not good:
                    complain(f"{request} {doc!r}: {form} {outcome} {first} {data[:120]!r}, expected {result} {str(output)[:200]}")


# ---- Documents built here rather than in probe.c.
SMALL = [
    b'{"a":[1,-2.5e+3,{"b":"x\\n"}],"c":null}',
    b'[[1.25,-0.5],[10,20],[true,false,null]]',
    b'{"data":[{"n":1,"p":22,"x":"v"},{"n":333,"p":4444,"x":{}}]}',
    b' { "k" : [ ] , "\\u00e9\\ud83c\\udf0a" : "\\\\" } ',
    b'{"id":123456789,"e":[],"o":{},"z":0}',
    "[\"\u00e9\u4eac\U0001f30a\",\"0123456789abcdef0123456789abcdef\"]".encode(),
    b'[1234567890123456789,0.1,1e22,12345678901234567890,-0]',
]
HOT = b'"\\/{}[],:0159.eE+- \t\n\r\x01\x1f\x7ftfnub'


def whole(doc):
    try:
        doc.decode()
    except UnicodeDecodeError:
        return False
    return 0 not in doc


def truncations():
    """Every prefix and suffix, and every one-byte edit with a telling byte."""
    for doc in SMALL:
        for i in range(len(doc) + 1):
            yield doc[:i]
            yield doc[i:]
            for byte in HOT:
                yield doc[:i] + bytes([byte]) + doc[i + 1:]
                yield doc[:i] + bytes([byte]) + doc[i:]
            yield doc[:i] + doc[i + 1:]


def escapes():
    """Every byte after a backslash and in every hex position."""
    pairs = [b"\\ud800\\udc00", b"\\udbff\\udfff", b"\\uD800\\uDBFF", b"\\ud800\\ue000", b"\\ud800", b"\\udc00",
             b"\\udfff\\ud800", b"\\ud800\\n", b"\\ud800\\\\udc00", b"\\ud800udc00", b"\\ud83c\\udf0", b"\\u0000",
             b"\\u0001", b"\\u007f", b"\\u0080", b"\\u07ff", b"\\u0800", b"\\uffff", b"\\ud7ff", b"\\ue000"]
    for pad in (0, 1, 7, 13, 14, 15, 16, 30, 31, 47, 63):
        fill = b"x" * pad
        for byte in range(1, 128):
            yield b'"' + fill + b"\\" + bytes([byte]) + b'"'
            yield b'"' + fill + bytes([byte]) + b'yz"'
        for lead in range(0xC2, 0xF5):
            # A character that shares its low bits with a letter.
            rest = b"\xa0\x80" if lead == 0xE0 else b"\x90\x80\x80" if lead == 0xF0 else b"\x80" * (1 + (lead > 0xDF) + (lead > 0xEF))
            yield b'"' + fill + b"\\" + bytes([lead]) + rest + b'"'
        for pair in pairs:
            yield b'"' + fill + pair + b'"'
            yield b'{"' + fill + pair + b'":"' + pair + fill + b'"}'
    for at in range(4):
        for byte in range(1, 128):
            digits = bytearray(b"12ab")
            digits[at] = byte
            yield b'"\\u' + digits + b'"'
            yield b'"\\ud8' + b"00\\ud" + digits[1:] + b'"'


def offsets():
    """Put every boundary of a few tokens at each offset modulo 64."""
    tokens = [b'"' + b"a" * 20 + b'"', b'"a\\u00e9\\n"', b"-12345.678901e-12", b"1234567890123456", b"true", b'{"a":1}',
              b"[1.5,2.5]", b'{"a":[],"b":{}}', "\"\u4eac\u00e9\U0001f30a\"".encode()]
    for shift in range(64):
        for token in tokens:
            yield b" " * shift + token
            yield b"[" + b" " * shift + token + b"," + token + b" " * (63 - shift) + b"]"
            yield b'["' + b"s" * shift + b'",' + token + b"]"
            yield b'{"' + b"k" * shift + b'":' + token + b',"d":' + token + b"}"
            yield b"[" + b"7" * max(shift, 1) + b"," + token


def nesting():
    for depth in (1, 2, 126, 127, 128, 129, 130, 300):
        for inner in (b"", b"1", b"[]", b"{}", b'{"a":[]}', b'{"a":1}', b"[1,2]", b"[1.5]", b'"s"'):
            yield b"[" * depth + inner + b"]" * depth
            yield b'{"k":' * depth + (inner or b"0") + b"}" * depth
            yield b"[" * depth + inner + b"]" * (depth - 1)
            yield b"[" * depth + inner + b"]" * (depth - 1) + b"}"


def midpoint(rng):
    """A decimal at, just below or just above the middle of two binary64."""
    exponent = rng.choice((rng.randrange(-1074, 971), rng.randrange(-60, 12)))
    low = rng.getrandbits(52) | (1 << 52) * (exponent > -1074)
    twice, scale = 2 * low + 1, exponent - 1
    whole_, places = (twice << scale, 0) if scale >= 0 else (twice * 5 ** -scale, -scale)
    digits = str(whole_)
    kind = rng.randrange(4)
    if kind == 1:
        digits, places = digits + "0" * rng.randrange(30) + "1", None
        zeros = len(digits) - len(str(whole_))
        places = (-scale if scale < 0 else 0) + zeros
    elif kind == 2:
        digits, places = str(whole_ * 10 ** 5 - 1), places + 5
    elif kind == 3:
        cut = rng.randrange(1, 20)
        digits, places = digits[:cut], places - (len(digits) - min(cut, len(digits)))
    if places <= 0:
        return digits + ("e%d" % -places if places else "")
    if rng.random() < 0.3 or places > 400:
        return f"{digits}e-{places}"
    digits = digits.rjust(places + 1, "0")
    return digits[:-places] + "." + digits[-places:]


def rounded(n, q):
    """The bits of n * 10^q, ties to even, from integer arithmetic alone."""
    if n == 0:
        return 0
    a, b = (n * 10 ** q, 1) if q >= 0 else (n, 10 ** -q)
    e = a.bit_length() - b.bit_length()
    if a << max(-e, 0) < b << max(e, 0):
        e -= 1  # 2^e <= value < 2^(e + 1)
    unit = max(e - 52, -1074)
    m, rest = divmod(a << max(-unit, 0), b << max(unit, 0))
    half = b << max(unit, 0)
    m += 2 * rest > half or (2 * rest == half and m & 1)
    # A carry out of the fraction raises the exponent as it should.
    return min(m + (unit + 1074 << 52), 0x7FF << 52)


def middles(seed, count):
    """Numbers at and beside middles of two doubles, each with its bits.
    Coefficients of 54 bits times a power of five are middles exactly."""
    rng = random.Random(seed)

    def written(n, q):
        digits, way = str(n), rng.randrange(5)
        k = rng.randrange(1, len(digits)) if len(digits) > 1 else 0
        if way == 0 or not k:
            return f"{digits}e{q}"
        if way == 1:
            return f"{digits[:k]}.{digits[k:]}E{q + len(digits) - k:+d}"
        if way == 2 and -60 < q < 0:
            digits = digits.rjust(1 - q, "0")
            return digits[:q] + "." + digits[q:]
        if way == 3 and 0 <= q < 30:
            return digits + "0" * q
        return f"{digits}{'0' * k}e{q - k}"

    for _ in range(count):
        kind = rng.randrange(8)
        if kind < 2:
            q = rng.randrange(24)
            odd = rng.randrange((1 << 53) // 5 ** q, (1 << 54) // 5 ** q) | 1
            n = odd << rng.randrange(64 - odd.bit_length())
        elif kind < 4:
            q = -rng.randrange(1, 8)
            n = (rng.randrange(1 << 53, 1 << 54) | 1) * 5 ** -q << rng.choice((0, 0, 1, 3, 9))
        elif kind == 4:
            q = -rng.randrange(28)
            n = rng.randrange(1, 1 << rng.randrange(1, 55)) * 5 ** -q
        else:
            # The largest and the smallest values, and middles anywhere.
            e = rng.randrange(-1074, 970)
            n = (rng.randrange(1 << 53, 1 << 54) | 1) if kind == 5 else rng.choice(((1 << 54) - 1, (1 << 53) - 1))
            if kind == 6:
                e = 970
            if kind == 7:
                n, e = rng.choice((1, 2, 3, (1 << 53) - 1, 1 << 53, rng.randrange(1, 1 << 54))), -1075
            n, q = (n << e, 0) if e >= 0 else (n * 5 ** -e, e)
            cut = max(len(str(n)) - rng.randrange(15, 26), 0) if rng.random() < 0.8 else 0
            n, q = n // 10 ** cut + rng.randrange(-1, 2), q + cut
        more = rng.choice((1, 2, 5, 20))
        for n, q in ((n, q), (n - 1, q), (n + 1, q), (n * 10 ** more - 1, q - more), (n * 10 ** more + 1, q - more)):
            if n > 0:
                yield written(n, q), rounded(n, q)


# Every n below 10^19 whose product with a power of ten lies so close to the
# middle of two doubles that 128 bits of the power leave at most 600 units of
# the last bit between them. From 10^0 to 10^27 and for multiples of a power of
# five there are exact middles instead, which middles() makes. A reader that
# decides from 128 bits has to get these right or to pass them on.
NEAR_MIDDLES = """
    1671107190569563989e-294 3342214381139127978e-294 6684428762278255956e-294 8118381224613298851e-281
    9922465941194031929e-281 8016996639253144193e-235 926145344610700019e-225 1852290689221400038e-225
    3704581378442800076e-225 7409162756885600152e-225 3615290913634952013e-214 7230581827269904026e-214
    4547754454772996117e-209 9095508909545992234e-209 5506112966335353039e-190 6536997556035455193e-184
    6764958008109694533e-173 1362942503873065289e-118 2725885007746130578e-118 5451770015492261156e-118
    5554681572821496849e-113 4118524906071872009e-99 8237049812143744018e-99 5961090311065069271e-94
    7871042307410919273e-87 4523522568501636717e-81 9047045137003273434e-81 3507665085003296281e-73
    7015330170006592562e-73 2219510890804279001e-65 4439021781608558002e-65 8878043563217116004e-65
    5573329417113950893e-43 5446136629611347657e28 7202841595437629673e29 9464705006104218967e36
    2002187222588123953e40 4004374445176247906e40 8008748890352495812e40 7618860460644046007e70 7322325862592278999e74
    2377934783557134477e78 3963224639261890795e78 4755869567114268954e78 7926449278523781590e78 9511739134228537908e78
    792644927852378159e79 1585289855704756318e79 3170579711409512636e79 6341159422819025272e79 7386254617452229213e107
    9789510569809118153e108 7866905807923607001e110 8643988913946659879e115 5324541270703778315e116
    1064908254140755663e117 2129816508281511326e117 4259633016563022652e117 8519266033126045304e117
    7120190517612959703e120 2844904250625471197e124 5689808501250942394e124 5529436763613147623e138
    8091380584855667499e140 4440296120107365493e150 8880592240214730986e150 6251011455994062891e152
    9299437776150998265e157 1859887555230199653e158 3719775110460399306e158 7439550220920798612e158
    8818450791606492727e162 8128592138429072677e163 8680479060971008717e164 8107527480827851081e169
    4910752227244997517e175 9821504454489995034e175 4645835384460091665e186 9291670768920183330e186
    929167076892018333e187 1858334153784036666e187 3716668307568073332e187 7433336615136146664e187
    8531063483820583261e195 6802601037806061975e198 9523641452928486765e198 1360520207561212395e199
    1904728290585697353e199 2721040415122424790e199 3809456581171394706e199 5442080830244849580e199
    7618913162342789412e199 272104041512242479e200 544208083024484958e200 1088416166048969916e200
    2176832332097939832e200 4353664664195879664e200 8707329328391759328e200 4234048706695072077e203
    7056747844491786795e203 8468097413390144154e203 1411349568898357359e204 2822699137796714718e204
    5645398275593429436e204 3007273377140036463e209 6014546754280072926e209 5205256810712505345e218
    1041051362142501069e219 2082102724285002138e219 4164205448570004276e219 8328410897140008552e219
    3916540893494438105e225 7833081786988876210e225 783308178698887621e226 1566616357397775242e226
    3133232714795550484e226 6266465429591100968e226 7555784487484408317e227 6496515517405105799e233
    5092077246936020273e237 5993034052309126131e240 9016755101779431465e244 1803351020355886293e245
    3606702040711772586e245 7213404081423545172e245 5373990252698096211e263 9723520580679062213e267
    4499054460863230815e282 8998108921726461630e282 899810892172646163e283 1799621784345292326e283
    3599243568690584652e283 7198487137381169304e283 8699639273238253451e291 3140220177380599931e307
    6280440354761199862e307
"""


def limits():
    """Numbers that the reader of 19 digits has to take or to pass on, as text
    and bits: next to a middle, and at the ends of its range of powers."""
    for k, token in enumerate(NEAR_MIDDLES.split()):
        n, q = map(int, token.split("e"))
        # Nineteen digits, and more behind them that change little or nothing.
        zeros = 19 - len(str(n))
        n, q, more = n * 10 ** zeros, q - zeros, 1 + k % 23
        yield f"{n}{'0' * more}e{q - more}", rounded(n, q)
        yield f"{n}.{'0' * more}1e{q}", rounded(n * 10 ** (more + 1) + 1, q - more - 1)
        yield f"{n - 1}.{'9' * more}e{q}", rounded(n * 10 ** more - 1, q - more)
    # So many zeros in front that the short reader leaves even one digit alone.
    for n in (1, 2, 4, 9, 17, 99, 179, 1797693134862315708, 2470328229206232720, 2470328229206232721, 9999999999999999999):
        size = len(str(n))
        for q in (*range(-346, -338), *range(-328, -320), *range(300 - size, 312 - size)):
            if rounded(n, q) != 0x7FF << 52:
                for zeros in (20, 40, 300):
                    yield f"0.{'0' * zeros}{n}e{q + zeros + size}", rounded(n, q)
    # An exponent of 64 bits would begin again at zero behind its end.
    for wrap in (1 << 32, 1 << 63, 1 << 64, 10 << 64, 10 ** 30):
        for more in (-1, 0, 1, 17):
            yield f"1234567890123456789012e-{wrap + more}", 0
            yield f"0.{'0' * 20}1234e-{wrap + more}", 0


def cancelled():
    """Exponents that only thousands of zeros cancel. Every second number is a
    middle of more than 19 digits, which only the exact reader decides."""
    rng = random.Random(3010)
    for zeros in (300, 999, 1001, 3009, 3011, 9999, 10011, 15000):
        for more in (0, 1, 18, -18, 300):
            e = zeros + more
            for n in (rng.randrange(10 ** 21, 10 ** 23), (rng.randrange(1 << 53, 1 << 54) | 1) << 20):
                size = len(str(n))
                # The value is n itself for more = 0 or, in front, more = size.
                yield f"0.{'0' * zeros}{n}e{e}", rounded(n, more - size)
                yield f"0.{'0' * zeros}{n}e{zeros + size}", rounded(n, 0)
                yield f"{n}{'0' * zeros}e-{e}", rounded(n, -more)
                yield f"{n}{'0' * zeros}.0e-0{e}", rounded(n, -more)


def numbers(seed, count):
    rng = random.Random(seed)
    yield from (b"[%s]" % n for n in (b"1.7976931348623157e308", b"1.7976931348623158e308", b"1.7976931348623159e308",
        b"179769313486231580793728971405301e276", b"1e309", b"-1e309", b"4.9e-324", b"2.4703282292062327e-324",
        b"2.4703282292062328e-324", b"2.2250738585072011e-308", b"2.2250738585072014e-308", b"1e-400", b"-0", b"-0.0", b"0e999999999",
        b"9007199254740993", b"9007199254740992.5", b"9223372036854775807", b"9223372036854775808", b"18446744073709551615",
        b"18446744073709551616", b"9999999999999999999", b"99999999999999999999", b"0.000000000000000000", b"0.0000000000000000000",
        b"1.000000000000000000", b"8.988465674311580e307", b"1" + b"0" * 400, b"0." + b"0" * 400 + b"1", b"1" * 800 + b"e-800"))
    for _ in range(count):
        items = [("-" if rng.random() < 0.5 else "") + midpoint(rng) for _ in range(2 * rng.randrange(1, 4))]
        rows = ",".join(f"[{a},{b}]" for a, b in zip(items[::2], items[1::2]))
        yield ("[" + rows + "]").encode()


# Inputs that once broke a kernel: name, text, arguments, and why.
REGRESSIONS = [
    ("portableBinary", b"94.62609018211274124           }", (0,), "converted a coefficient above 2^63 that the body declines"),
    ("portableNumberRows", b"[958.9783889640501987][0.00000,16", (0, 7), "the same in a row of numbers"),
    ("portableNumber", b"67e307", (0,), "an overflow returned bits above infinity"),
    ("portableNumber", b"2e308", (0,), "an overflow returned the bits of a NaN"),
    ("portableNumber", b"9.99e308", (0,), "an overflow returned a negative number"),
    ("x_mixed", b" " * 16 + b'{"k":[[[{"k":{"k":[{"k":[[[{"k":[[[[{"k":{"k":[[[[[{"k":{"k":{}}}]]]]]}}' + b" " * 13 + b"]]]]}]]]}]}}  ]\\" + b" " * 16 + b"]]]]]" + b" " * 70,
     (16, 3, 20), "a stray backslash after a nested value read from a wild address"),
    ("x_mixed", b" " * 16 + b'{"k":  \x00["a"],"b"],"n":1},{"n":2}' + b" " * 180, (16, 0, 20), "a control byte after spaces stood for an opening bracket"),
    ("x_mixed", b" " * 16 + b"{" + b"\x01" * 191, (16, 2, 5), "control bytes up to the end led past the text"),
    ("x_mixed", b" " * 16 + b'{"k":' + b"\x01" * 187, (16, 2, 5), "the same in front of a value"),
    # These give the probe a state whose last word counts two or three bytes as checked.
    ("streamBytes", b'["\xc3\xa9"]', ([0] * 16 + [3], 64, 64, 64), "the count of checked bytes ended inside a character of two bytes"),
    ("streamBytes", b'"\xe4\xba\xac"', ([0] * 16 + [2], 64, 64, 64), "the same with a single value and a character of three bytes"),
]


class Differential(unittest.TestCase):
    root, seed, documents, calls, jobs, built = ROOT, 1, 25000, 12_000_000, 4, None

    @classmethod
    def setUpClass(cls):
        if sys.platform != "darwin" or os.uname().machine != "arm64":
            raise unittest.SkipTest("the kernels need Apple Silicon")
        if cls.built:
            cls.work = cls.built.resolve()
            cls.probe = Probe(cls.built / "probe", *json.loads((cls.built / "names.json").read_text()))
            return
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.work = Path(work.name).resolve()
        cls.probe = Probe(*build(cls.root, cls.work))

    def setUp(self):
        self.problems = []

    def tearDown(self):
        self.assertFalse(self.problems, f"{len(self.problems)} problems, first ones:\n" +
                         "\n".join(p[:900] for p in self.problems[:5]))

    def check(self, docs):
        check_documents(self.probe, (doc for doc in docs if whole(doc)), self.problems.append)

    def generated(self, count):
        return self.probe.dump(self.seed, 0, count)

    def test_readers_agree(self):
        """Python's json, the reader above and the reader in C."""
        valid = 0
        for doc, verdict, sums, tape in self.generated(self.documents):
            try:
                root, events = read(doc)
            except Invalid:
                root = None
            mine = totals(root) if root else None
            self.assertEqual(verdict, 0 if not root else 2 if mine else 1, doc)
            if root:
                self.assertEqual([word for pair in events for word in pair], list(tape), doc)
            if mine:
                self.assertEqual(mine, sums, doc)
            try:
                theirs = json.loads(doc)
            except ValueError:
                self.assertIsNone(root, doc)
                continue
            if root:
                valid += 1
                self.assertEqual(repr(python_value(root)), repr(theirs), doc)
                continue
            # Python accepts more: U+0000, lone surrogates, deeper nesting,
            # and the names of the nonfinite numbers.
            # Keep repeated keys, whose first value may be the strange one.
            shown = json.dumps(json.loads(doc, object_pairs_hook=list))
            depth = deepest = 0
            for byte in re.sub(rb'"(?:[^"\\]|\\.)*"', b"", doc):
                depth += (byte in b"[{") - (byte in b"]}")
                deepest = max(deepest, depth)
            self.assertTrue(re.search(r"\\u0000|\\ud[89a-f]|NaN|Infinity", shown) or deepest > 128, doc)
        self.assertGreater(valid, self.documents // 3)

    def test_generated_documents(self):
        self.check(doc for doc, *_ in self.probe.dump(self.seed + 1, 0, self.documents // 3))

    def test_edits_of_small_documents(self):
        self.check(truncations())

    def test_escapes(self):
        self.check(escapes())

    def test_block_offsets(self):
        self.check(offsets())

    def test_nesting(self):
        self.check(nesting())

    def test_rounding(self):
        self.check(numbers(self.seed, self.documents // 5))

    def test_middles(self):
        """Every number alone and in documents, in both forms."""
        lines = [f"{text} {bits:016x}\n" for text, bits in (*limits(), *middles(self.seed, self.documents // 5))]
        run = subprocess.run([self.probe.program, "numbers"], input="".join(lines), capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-1000:])
        self.assertIn(f"numbers={len(lines)} ", run.stdout)

    def test_cancelled_exponents(self):
        """The numbers mode of probe.c takes no lines of this length."""
        tokens = list(cancelled())
        requests = [self.probe.request("portableNumber", text.encode(), 0) for text, _ in tokens]
        for (text, bits), (kernel, body, reason) in zip(tokens, self.probe.call(requests), strict=True):
            for form in (kernel, body):
                if reason or form[1:3] != (bits, len(text)):
                    self.problems.append(f"{text[:30]}... of {len(text)} bytes: {form[1:3]}, expected {bits, len(text)} {reason or ''}")

    def test_planted_defects(self):
        with tempfile.TemporaryDirectory() as work:
            program = build(self.root, work, PLANTED)[0]
            for name, _, _, report in PLANTED:
                with self.subTest(name):
                    run = subprocess.run([program, "fuzz", "1", "0", "300", name], capture_output=True, text=True)
                    self.assertRegex(run.stdout, rf"(?m)^FAIL {name} .*\n  .*({report})")

    def beside(self, new=None, *arguments):
        """Link beside.c to the kernels of the probe and run it. With new text,
        put that in the place of SHORTCUT first."""
        clang = ["/usr/bin/clang", "-arch", "arm64"]
        with tempfile.TemporaryDirectory() as temp:
            temp, kernels = Path(temp).resolve(), self.work / "k.o"
            if new:
                text = (self.work / "k.s").read_text()
                if text.count(SHORTCUT) != 1:
                    if self.root != ROOT:
                        self.skipTest("no stream_number_near in this tree")
                    self.fail("stream_number_near in stream.s has changed, bring SHORTCUT in line with it")
                (temp / "k.s").write_text(text.replace(SHORTCUT, new))
                kernels = temp / "k.o"
                subprocess.run([*clang, "-c", temp / "k.s", "-o", temp / "k0.o"], check=True)
                subprocess.run([*clang, "-r", "-nostdlib", f"-Wl,-exported_symbols_list,{self.work / 'k.exports'}",
                                temp / "k0.o", self.work / "abi.o", "-o", kernels], check=True)
            subprocess.run([*clang, "-O2", "-Wall", "-Wextra", "-Werror", "-I", self.work, HERE / "beside.c",
                            kernels, self.work / "v.o", "-o", temp / "beside"], check=True)
            return subprocess.run([temp / "beside", *arguments], capture_output=True, text=True, errors="replace")

    def test_text_beside_the_stack(self):
        """Texts next to the stack of a kernel and 2^32 bytes away from it. No
        other test notices if only 32 bits are compared."""
        if not {"portableStream", "portableStreamBytes", "streamBytes"} <= set(self.probe.names):
            self.skipTest("no json.streamBytes in this tree")
        run = self.beside()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        calls, accepted = map(int, re.search(r"^calls=(\d+) accepted=(\d+)$", run.stdout, re.M).groups())
        self.assertGreater(accepted, calls // 2)
        for old, new in ("cmp x10, x14", "cmp w10, w14"), ("[x0, x10]", "[x0, x14]"):
            with self.subTest(new):
                run = self.beside(SHORTCUT.replace(old, new))
                self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
                self.assertRegex(run.stdout, "^different: ")

    def test_first_number_shortcut(self):
        """The kernel still goes on from where it expects the first number of a
        short text, as a document and in an array. Otherwise only the time
        would show it."""
        run = self.beside(SHORTCUT.replace("    mov x10", "    brk #(1248 + \\skip)\n    mov x10"), "taken")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_stream(self):
        """Columns of one item, and every token as the place to resume.
        probe.c compares all state after each call and with its own reader."""
        if "stream" not in self.probe.names:
            self.skipTest("no json.stream in this tree")
        def verdict(doc):
            try:
                return int(totals(read(doc)[0]) is not None)
            except Invalid:
                return 0
        tail = b",[1,-2.5],\"x\",{\"k\":\"\\n\"}" * 12 + b"]"
        docs = [doc for doc in (*SMALL, *numbers(self.seed, 40), *nesting()) if len(doc) < 700]
        docs += [doc[:i] for doc in SMALL for i in range(len(doc))] + list(offsets())[::7]
        docs = list(filter(whole, docs))
        edits = [doc[:i] + bytes([b]) + doc[i + 1:] for doc in SMALL for i in range(len(doc)) for b in b'"\\,:]}x1 ']
        # The kernel leaves the end of a text to the portable body.
        docs += [b"[" + b" " * (i % 67) + doc + tail for i, doc in enumerate([*docs, *filter(whole, edits)])]
        rooms = (2, 2, 1), (3, 5, 2), (64, 64, 64), (0, 2, 1), (2, 1, 1), (2, 2, 0)
        requests, wanted = [], []
        for i, doc in enumerate(docs):
            want = verdict(doc)
            resume = range(0, 45) if i < len(SMALL) or i % 41 == 0 else (0, i % 23)
            for after in resume:
                columns = rooms[(i + after) % 3] if (i + after) % 20 else rooms[3 + i % 3]
                turns = (i // 3 + after) % 2
                windows = i * 7919 + after if (i + after) % 4 == 3 else 0
                requests.append(self.probe.request("stream", doc, 16, *columns, counts={1: after, 2: turns, 3: windows}, mode=len(requests) % 3))
                # Without room for one item in every column nothing can succeed.
                room = columns[0] > 1 and columns[1] > 1 and columns[2] > 0
                wanted.append((doc, columns, after, turns, windows, want if room else 0))
        for (doc, *how, want), (kernel, portable, reason) in zip(wanted, self.probe.call(requests)):
            if reason or kernel[:2] != ("returned", want) or portable[:2] != ("returned", want):
                self.problems.append(f"stream {doc!r} {how}: {reason} {kernel[:2]} {portable[:2]}, expected {want}")

    def test_sweep(self):
        names = subprocess.run([self.probe.program, "swept"], capture_output=True, text=True, check=True).stdout.split()
        self.assertLessEqual(set(self.probe.hooked) - set(WITHIN), set(names), "kernels that no sweep calls")
        ran, calls, failures, text = sweep(self.probe, names, self.jobs)
        self.assertEqual(failures, 0, text[-4000:])
        self.assertEqual({name for name in ran if ran[name]}, set(names), "functions without a single call")

    def test_kernels_read_to_the_end(self):
        """A kernel that gives up early returns the right results, only later."""
        ran = subprocess.run([self.probe.program, "kept"], capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stdout[-6000:] + ran.stderr)
        self.assertIn("portableStream ", ran.stdout)

    def test_fuzz(self):
        calls, failures, text = fuzz(self.probe, self.seed, self.calls, self.jobs)
        self.assertEqual(failures, 0, text[-4000:])
        self.assertGreater(calls, self.calls * 0.8)

    def test_batches_with_any_state(self):
        """json.streamRows with words that no earlier call left, and with other
        fields than in the call before. The text, the state and the rows lie
        between inaccessible pages, and impossible words have to give 0."""
        if "x_batch" not in self.probe.names:
            self.skipTest("no json.streamRows in this tree")
        rng = random.Random(self.seed + 41)
        rows = ('{"id":%d,"status":5}', '{"status": 7, "id": %d, "x": [{"id": 3}]}', '{"id":%d,"status":"}"}', '{"x":"\\"","id":%d}')
        names = (b"id\nstatus", b"status\nid", b"id", b"x\nid\nstatus", b"id\nmissing", b"", b"a name of more than thirty-two bytes\nid",
                 b"a\nb\nc\nd\ne\nf\ng\nh\nid")
        requests, impossible = [], []
        for _ in range(30000):
            form = rng.sample(rows, rng.randrange(1, 4))
            doc = b"[" + b",".join((rng.choice(form) % rng.randrange(10 ** rng.randrange(1, 9))).encode() for _ in range(rng.randrange(1, 40))) + b"]"
            if rng.randrange(3) == 0:
                doc = doc[:rng.randrange(len(doc) + 1)]
            if rng.randrange(6) == 0:
                doc = doc[1:]  # Starts with a record, as no running state can.
            doc += b" " * rng.choice((0, 0, 1, 64, 200))
            braces = [i for i, byte in enumerate(doc) if byte == 123] or [0]
            state = [rng.choice((0, 0, rng.randrange(len(doc) + 2), rng.choice(braces), rng.choice(braces), rng.choice(braces), rng.getrandbits(64))),
                     rng.choice((0, rng.getrandbits(64))), rng.choice((0, 1, 1, 2, 2, 3, rng.getrandbits(rng.randrange(1, 65)))),
                     rng.choice((0, rng.randrange(11), 10, 11, rng.getrandbits(rng.randrange(1, 65))))]
            state = (state + [rng.getrandbits(64)] * rng.randrange(3))[:rng.choice((4, 4, 4, 4, 5, 6, rng.randrange(4)))]
            fields, count, room = rng.choice(names), rng.choice((0, 1, 1, 2, 2, 3, rng.getrandbits(64))), rng.choice((rng.randrange(12), rng.randrange(120)))
            if rng.randrange(2):
                # A state that could come from a call before, with any fields.
                state = [rng.choice(braces[:3]), rng.randrange(9), rng.choice((1, 2)), rng.randrange(11)]
                fields, count, room = rng.choice(names[:4]), rng.choice((0, 1, 1)), rng.randrange(3, 120)
            width = len(fields.split(b"\n")) if fields else 0
            requests.append(self.probe.request("x_batch", doc, fields, count, state, [rng.getrandbits(64) for _ in range(room)], mode=rng.randrange(3)))
            impossible.append(len(state) < 4 or not 0 < width <= room or count > width or state[0] > len(doc) or state[2] > 2 or
                              state[3] > 10 or (state[2] > 0 and state[0] == 0))
        seen = {0: 0, 1: 0, 2: 0}
        for request, refused, (kernel, portable, reason) in zip(requests, impossible, self.probe.call(requests)):
            seen[kernel[1]] = seen.get(kernel[1], 0) + 1
            if reason or kernel[0] != "returned" or kernel[1] > 2 or (refused and kernel[1]):
                self.problems.append(f"x_batch {request[168:400]!r}: {reason} {kernel[:2]} {portable[:2]}, impossible {refused}")
        self.assertGreater(min(seen.values()), 1000, seen)

    def test_regressions(self):
        # Each stream among them starts with the given state and reads to the end.
        requests = [self.probe.request(name, text, *args, counts=dict.fromkeys((1, 2, 3), 0) if name == "streamBytes" else None)
                    for name, text, args, _ in REGRESSIONS if name in self.probe.names]
        kept = [row for row in REGRESSIONS if row[0] in self.probe.names]
        for (name, text, args, why), (_, _, reason) in zip(kept, self.probe.call(requests)):
            if reason:
                self.problems.append(f"{name} {text!r} {args}: {reason} ({why})")


CALLS_PER_DOCUMENT = 43


def start(probe, *arguments):
    """Start the probe. It ends by itself when this process is gone. Refused
    calls print a line each, so it writes to a file: with a full pipe it would
    wait until the processes before it have ended."""
    output = tempfile.TemporaryFile("w+", errors="replace")
    process = subprocess.Popen([probe.program, *map(str, arguments)], env=dict(os.environ, PROBE_PARENT=str(os.getpid())),
                               stdout=output, stderr=subprocess.STDOUT)
    return process, output


def finish(processes):
    """Yield the output, calls and failures of each, and leave none behind."""
    try:
        for process, output in processes:
            process.wait()
            output.seek(0)
            text = output.read()
            total = re.search(r"^total .*calls=(\d+).* failures=(\d+)$", text, re.M)
            good = total and (process.returncode == 0) == (total[2] == "0")
            yield text, int(total[1]) if total else 0, int(total[2]) if good else 1
    finally:
        for process, output in processes:
            if process.poll() is None:
                process.kill()
                process.wait()
            output.close()


def sweep(probe, names, jobs):
    """Sweep each function in a process of its own, at most `jobs` at a time.
    Return the calls of each, their sum, the failures and the reports."""
    def one(name):
        for text, calls, failures in finish([start(probe, "sweep", name)]):
            return name, calls, failures, text
    # json.stream takes longest.
    order = sorted(names, key=lambda name: "tream" not in name)
    with ThreadPoolExecutor(jobs) as pool:
        done = list(pool.map(one, order))
    return ({name: calls for name, calls, _, _ in done}, sum(d[1] for d in done), sum(d[2] for d in done),
            "".join(f"{name}: {text}" for name, _, failures, text in done if failures))


def fuzz(probe, seed, calls, jobs, only=None):
    """Run about this many calls in parallel processes on disjoint documents."""
    documents = calls // CALLS_PER_DOCUMENT // jobs + 1
    started = [start(probe, "fuzz", seed, j * documents, documents, *([only] if only else [])) for j in range(jobs)]
    done = failures = 0
    report = []
    for text, calls_, failed in finish(started):
        done += calls_
        failures += failed
        if failed:
            report += [line for line in text.splitlines() if not line.startswith("calls ")]
    return done, failures, "\n".join(report)


def run_tests(names, root, seed, jobs):
    """Build once and run each test in a process of its own, at most `jobs` at
    a time. Those that start as many themselves run alone. Return whether all
    of them passed."""
    with tempfile.TemporaryDirectory() as temp:
        _, functions, hooked = build(root, Path(temp).resolve())
        (Path(temp) / "names.json").write_text(json.dumps([functions, hooked]))

        def one(name):
            begin = time.monotonic()
            ran = subprocess.run([sys.executable, "-B", __file__, "--built", temp, "--root", root, "--seed", str(seed), "--jobs", str(jobs), name],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            good = ran.returncode == 0 and "Ran 1 test in" in ran.stdout
            skipped = "OK (skipped" in ran.stdout
            print(f"{name}: {'skipped' if good and skipped else 'ok' if good else 'FAILED'}, {time.monotonic() - begin:.1f} s" + ("" if good else "\n" + ran.stdout), flush=True)
            return good
        wide = [name for name in names if name in ("test_sweep", "test_fuzz")]
        done = [one(name) for name in wide]
        with ThreadPoolExecutor(jobs) as pool:
            done += pool.map(one, [name for name in names if name not in wide])
    print(f"{sum(done)} of {len(done)} tests passed")
    return all(done)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=ROOT, help="checkout that supplies the compiler and kernels")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--long", type=int, metavar="CALLS", help="fuzz with about this many calls instead of the suite")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--only", help="one function of the table")
    parser.add_argument("tests", nargs="*", metavar="TEST", help="names of tests, by default all of them")
    parser.add_argument("--built", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--keep", type=Path, help="build the probe here and keep it")
    args = parser.parse_args()
    known = unittest.defaultTestLoader.getTestCaseNames(Differential)
    if set(args.tests) - set(known):
        parser.error(f"unknown tests {sorted(set(args.tests) - set(known))}, known are {', '.join(known)}")
    if args.built:
        Differential.root, Differential.seed, Differential.jobs, Differential.built = args.root.resolve(), args.seed, args.jobs, args.built
        result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(map(Differential, args.tests)))
        sys.exit(not result.wasSuccessful())
    if not args.long:
        if sys.platform != "darwin" or os.uname().machine != "arm64":
            print("skipped, the kernels need Apple Silicon")
            sys.exit(0)
        sys.exit(not run_tests(args.tests or known, args.root.resolve(), args.seed, args.jobs))
    with tempfile.TemporaryDirectory() as temp:
        work = (args.keep or Path(temp)).resolve()
        work.mkdir(parents=True, exist_ok=True)
        probe = Probe(*build(args.root.resolve(), work))
        print("kernels:", ", ".join(probe.hooked))
        calls, failures, text = fuzz(probe, args.seed, args.long, args.jobs, args.only)
        print(text)
        print(f"seed {args.seed}: {calls} calls, {failures} failures")
        sys.exit(failures != 0)


if __name__ == "__main__":
    main()
