"""Check the Apple Silicon number kernels against Python and portable Vela.

number.s is assembled on its own, so the tests can place text and results
directly against inaccessible pages. Python's float() and exact fractions
supply the expected bits. A Vela program then compares the linked kernels
with a copy of their portable bodies, including calls out of contract.

Set VELA_NUMBER_VALUES, VELA_EXPONENT_VALUES and VELA_LONG_VALUES to change how
many random values the batches read.
"""
from array import array
import ctypes
from fractions import Fraction
import math
import os
from pathlib import Path
import platform
import random
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/darwin"))
from assembly import apple
from native_case import NativeCase

KERNELS = ROOT / "packages/vela-json/src/arm64"
PORTABLE = ROOT / "packages/vela-json/src/portable.vel"
NATIVE = platform.system() == "Darwin" and platform.machine() == "arm64"
VALUES = int(os.environ.get("VELA_NUMBER_VALUES", 4_000_000))
EXPONENT_VALUES = int(os.environ.get("VELA_EXPONENT_VALUES", 2_500_000))
LONG_VALUES = int(os.environ.get("VELA_LONG_VALUES", 1_200_000))
MASK = (1 << 64) - 1
DELEGATED = (MASK, MASK - 1)

# The fallback labels return a marker, so a test sees each delegated call.
ENTRIES = """
.text
.p2align 2
.Njson_portableBinary_body:
.Njson_portableNumberRows_body:
.Njson_portableNumber_body:
    mov x0, #-1
    mov x1, #-2
    ret
.globl _binary
_binary:
    b .Njson_portableBinary
.globl _rows
_rows:
    b .Njson_portableNumberRows
.globl _number
_number:
    b .Njson_portableNumber
.globl _pairs
_pairs:
    adrp x0, .Njson_number_pairs_table
    add x0, x0, :lo12:.Njson_number_pairs_table
    ret
.globl _table
_table:
    adrp x0, .Njson_number_table
    add x0, x0, :lo12:.Njson_number_table
    ret
"""
KEPT = [f"x{i}" for i in range(19, 29)] + [f"d{i}" for i in range(8, 16)]
TOKEN = re.compile(rb"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?")
DECIMAL = re.compile(rb"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


def checked():
    """Assembly that fills every preserved register before a call."""
    lines = [".globl _checked", "_checked:", "    stp x29, x30, [sp, #-176]!", "    str x2, [sp, #160]"]
    lines += [f"    str {r}, [sp, #{16 + 8 * i}]" for i, r in enumerate(KEPT)]
    for i, r in enumerate(KEPT):
        lines += [f"    mov x9, #{1000 + i}", f"    {'mov' if r[0] == 'x' else 'fmov'} {r}, x9"]
    lines += ["    mov x8, x0", "    mov x9, x1", "    ldp x0, x1, [x9]", "    ldr x2, [x9, #16]", "    blr x8",
              "    ldr x2, [sp, #160]", "    stp x0, x1, [x2]", "    mov x0, xzr"]
    for i, r in enumerate(KEPT):
        lines += [f"    {'mov' if r[0] == 'x' else 'fmov'} x9, {r}", f"    mov x10, #{1000 + i}", "    eor x9, x9, x10",
                  "    orr x0, x0, x9"]
    lines += [f"    ldr {r}, [sp, #{16 + 8 * i}]" for i, r in enumerate(KEPT)]
    return "\n".join(lines + ["    ldp x29, x30, [sp], #176", "    ret"]) + "\n"


def first_hit(a, m, low, high):
    """Least x >= 0 with low <= a * x mod m <= high, or None. The range may
    wrap around zero. Each step reduces the modulus as Euclid does."""
    if low > high or low == 0:
        return 0
    if a == 0:
        return None
    if 2 * a > m:
        a, low, high = m - a, m - high, m - low
    x = (low + a - 1) // a
    if a * x <= high:
        return x
    y = first_hit(a - m % a if m % a else 0, a, low % a, high % a) if m % a else None
    if y is None:
        return None
    return (low + m * y + a - 1) // a


def guarded(name, arguments, body, result):
    """uint64_t name(const uint64_t *arguments, uint64_t *out), a shell around
    a macro. The arguments go to x0 and up. The body branches to
    .Njson_name_refused or falls through, then `result` stores to [x11].
    Return 1 or 0 for a refusal, plus 2 if any register changed that the
    macros promise to leave alone."""
    plain_ = [f"x{i}" for i in (*range(arguments, 8), *range(19, 28))]
    vectors = [*range(8, 16), *range(22, 32)]
    tables = {"x9": ".Njson_number_table", "x10": ".Njson_number_pairs_table", "x28": ".Njson_test_scales"}
    lines = [f".globl _{name}", f"_{name}:", "    stp x29, x30, [sp, #-320]!", "    stp x0, x1, [sp, #16]"]
    lines += [f"    str {r}, [sp, #{32 + 8 * i}]" for i, r in enumerate(KEPT)]
    for r, label in tables.items():
        lines += [f"    adrp {r}, {label}", f"    add {r}, {r}, :lo12:{label}"]
    lines += ["    njson_float_constants x9, x8", "    stp q16, q17, [sp, #192]", "    stp q18, q19, [sp, #224]",
              "    stp q20, q21, [sp, #256]", "    str x8, [sp, #288]"]
    lines += [f"    mov {r}, #{2000 + i}" for i, r in enumerate(plain_)]
    lines += [f"    movi v{v}.16b, #{100 + v}" for v in vectors]
    lines += [f"    ldr x{i}, [x0, #{8 * i}]" for i in reversed(range(arguments))]
    lines += [*body, "    ldr x11, [sp, #24]", *result, "    mov x11, #1", f"    b .Njson_{name}_registers",
              f".Njson_{name}_refused:", "    mov x11, #0", f".Njson_{name}_registers:", "    mov x12, xzr"]
    differs = ["    eor x13, x13, x14", "    orr x12, x12, x13"]
    lines += ["    ldr x15, [sp, #16]"]
    for i in range(arguments):
        lines += [f"    mov x13, x{i}", f"    ldr x14, [x15, #{8 * i}]", *differs]
    lines += ["    mov x13, x8", "    ldr x14, [sp, #288]", *differs]
    for r, label in tables.items():
        lines += [f"    mov x13, {r}", f"    adrp x14, {label}", f"    add x14, x14, :lo12:{label}", *differs]
    for i, r in enumerate(plain_):
        lines += [f"    mov x13, {r}", f"    mov x14, #{2000 + i}", *differs]
    for v in vectors:
        lines += [f"    movi v0.16b, #{100 + v}", f"    eor v0.16b, v0.16b, v{v}.16b", "    umaxv b0, v0.16b",
                  "    fmov w13, s0", "    orr x12, x12, x13"]
    for i, v in enumerate(range(16, 22)):
        lines += [f"    ldr q0, [sp, #{192 + 16 * i}]", f"    eor v0.16b, v0.16b, v{v}.16b", "    umaxv b0, v0.16b",
                  "    fmov w13, s0", "    orr x12, x12, x13"]
    lines += [f"    ldr {r}, [sp, #{32 + 8 * i}]" for i, r in enumerate(KEPT)]
    return "\n".join(lines + ["    cmp x12, #0", "    cset x12, ne", "    orr x0, x11, x12, lsl #1",
                              "    ldp x29, x30, [sp], #320", "    ret"]) + "\n"


SHELLS = """
.section .rodata
.p2align 3
.Njson_test_scales:
    njson_float_scale_table
.text
.globl _scales
_scales:
    adrp x0, .Njson_test_scales
    add x0, x0, :lo12:.Njson_test_scales
    ret
""" + guarded("pair", 4, ["    njson_float_pair x0, x1, x2, x3, x10, x8, .Njson_pair_refused"], ["    str q0, [x11]"])
SHELLS += guarded("any", 1, ["    njson_float_any x0, x9, x8, x28, .Njson_any_careful, .Njson_any_refused", ".Njson_any_finish:",
                             "    njson_float_any_finish .Njson_any_edge", "    b .Njson_any_done", ".Njson_any_edge:",
                             "    njson_float_any_edge .Njson_any_refused", "    b .Njson_any_done", ".Njson_any_careful:",
                             "    njson_float_any_careful x28, .Njson_any_refused", "    b .Njson_any_finish", ".Njson_any_done:"],
                  ["    str d0, [x11]", "    str x12, [x11, #8]"])


DRIVER = r"""
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef struct { uint64_t value, end; } Scanned;
extern Scanned binary(const char *s, uint64_t start);
extern Scanned rows(const char *s, uint64_t start, uint64_t *values);
extern Scanned number(const char *s, uint64_t start);
extern const void *table(void);
extern const void *pairs(void);
extern const void *scales(void);
extern uint64_t pair(const uint64_t *ends, uint64_t *out);
extern uint64_t any(const uint64_t *at, uint64_t *out);

// Call an entry with three arguments and store its two results. Nonzero
// means that a register the ABI preserves has changed.
extern uint64_t checked(const void *entry, const uint64_t *args, Scanned *out);

// A mapping whose last usable byte touches an inaccessible page. size
// counts the usable bytes before it.
static char *wall(size_t size) {
    size_t page = getpagesize(), n = (size + page - 1) / page * page;
    char *m = mmap(0, n + page, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    if (m == MAP_FAILED || mprotect(m + n, page, PROT_NONE)) abort();
    return m + n;
}

// Each record ends at the wall. lengths[i] bytes, call starts at starts[i].
int records(const char *text, const uint64_t *lengths, const uint64_t *starts, long n, Scanned *out) {
    char *end = wall(1 << 16);
    int bad = 0;
    for (long i = 0; i < n; i++) {
        char *at = end - lengths[i];
        memcpy(at, text, lengths[i]);
        memcpy(at - 8, &lengths[i], 8);
        text += lengths[i];
        uint64_t args[3] = {(uint64_t)at, starts[i], 0};
        bad |= checked(binary, args, out + i) != 0;
    }
    return bad;
}

// Four offsets for each pair: start and end of both numbers. With `walled`
// each text of lengths[i] bytes is placed on its own, right before the wall,
// then right after another inaccessible page. Otherwise all offsets are in the same text.
int pairRecords(const char *text, const uint64_t *lengths, const uint64_t *offsets, long n, int walled,
                uint64_t *out, unsigned char *taken) {
    size_t page = getpagesize();
    char *end = wall(1 << 16), *front = mmap(0, page + (1 << 16), PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    int bad = 0;
    if (front == MAP_FAILED || mprotect(front, page, PROT_NONE)) abort();
    front += page;
    for (long i = 0; i < n; i++) {
        for (int side = 0; side < (walled ? 2 : 1); side++) {
            const char *at = text;
            if (walled) at = memcpy(side ? front : end - lengths[i], text, lengths[i]);
            uint64_t ends[4], got[2] = {0, 0};
            for (int j = 0; j < 4; j++) ends[j] = (uint64_t)at + offsets[4 * i + j];
            uint64_t result = pair(ends, got);
            if (result & 2) bad |= 1;
            if (side && (taken[i] != (result & 1) || memcmp(out + 2 * i, got, 16))) bad |= 2;
            taken[i] = result & 1;
            memcpy(out + 2 * i, got, 16);
        }
        if (walled) text += lengths[i];
    }
    return bad;
}

// Read each token in place of `text`. With `walled` every token, followed by
// the bytes in `after` up to 40 in all, ends right before the wall. Otherwise
// 40 bytes have to follow the last token.
int anyRecords(const char *text, const uint64_t *offsets, long n, int walled, const char *after, uint64_t *out, unsigned char *taken) {
    char *end = wall(1 << 16);
    int bad = 0;
    for (long i = 0; i < n; i++) {
        const char *at = text + offsets[i];
        size_t size = offsets[i + 1] - offsets[i];
        if (walled) {
            size_t whole = size < 40 ? 40 : size;
            memcpy(end - whole, at, size);
            if (size < 40) memcpy(end - whole + size, after, whole - size);
            at = end - whole;
        }
        uint64_t args[1] = {(uint64_t)at}, got[2] = {0, 0}, result = any(args, got);
        bad |= (result & 2) != 0;
        taken[i] = result & 1;
        memcpy(out + 2 * i, got, 16);
    }
    return bad;
}

// Tokens with one byte between them, in a text with its length in front. With
// `walled` each gets a text of its own that ends before the wall, 80 bytes
// from the token on or as many as it needs, after `lead` other bytes.
int numberRecords(const char *text, const uint64_t *offsets, long n, int walled, uint64_t lead, Scanned *out) {
    char *end = wall(1 << 16);
    int bad = 0;
    for (long i = 0; i < n; i++) {
        uint64_t args[3] = {(uint64_t)text, offsets[i], 0};
        if (walled) {
            uint64_t size = offsets[i + 1] - offsets[i], whole = lead + (size < 80 ? 80 : size);
            char *at = end - whole;
            for (uint64_t j = 0; j < whole; j++) at[j] = "7,.e0"[j % 5];
            memcpy(at + lead, text + offsets[i], size);
            memcpy(at - 8, &whole, 8);
            args[0] = (uint64_t)at;
            args[1] = lead;
        }
        bad |= checked(number, args, out + i) != 0;
        if (walled && out[i].end != (uint64_t)-2) out[i].end += offsets[i] - lead;
    }
    return bad;
}

// One call on a text of its own right before the wall.
int numberAt(const char *text, uint64_t size, uint64_t start, Scanned *out) {
    char *at = (char *)wall(1 << 16) - size;
    memcpy(at, text, size);
    memcpy(at - 8, &size, 8);
    uint64_t args[3] = {(uint64_t)at, start, 0};
    return checked(number, args, out) != 0;
}

// The slots end at a wall too, and a canary guards the word before the
// length. Each call gets room[i] slots and reports the first `keep`.
int rowRecords(const char *text, const uint64_t *lengths, const uint64_t *starts, const uint64_t *room,
               long n, long keep, Scanned *out, uint64_t *values) {
    char *end = wall(1 << 16);
    uint64_t *last = (uint64_t *)wall(1 << 16);
    int bad = 0;
    for (long i = 0; i < n; i++) {
        char *at = end - lengths[i];
        memcpy(at, text, lengths[i]);
        memcpy(at - 8, &lengths[i], 8);
        text += lengths[i];
        uint64_t *v = last - room[i];
        for (uint64_t j = 0; j < room[i]; j++) v[j] = ~j;
        v[-1] = room[i];
        v[-2] = 0x1234567890abcdef;
        uint64_t args[3] = {(uint64_t)at, starts[i], (uint64_t)v};
        bad |= checked(rows, args, out + i) != 0;
        bad |= (v[-1] != room[i] || v[-2] != 0x1234567890abcdef) << 1;
        for (long j = 0; j < keep && j < (long)room[i]; j++) values[i * keep + j] = v[j];
    }
    return bad;
}

// Read comma-separated numbers one at a time, or whole rows through a
// buffer of room slots. text has its length in front. Return the count.
long stream(const char *text, uint64_t *out) {
    uint64_t n = ((const uint64_t *)text)[-1], i = 0;
    long count = 0;
    while (i < n) {
        int negative = text[i] == '-';
        Scanned r = binary(text, i + negative);
        if (!r.end) return ~count;
        out[count++] = r.value | (uint64_t)negative << 63;
        i = r.end + 1;
    }
    return count;
}
long rowStream(const char *text, uint64_t room, uint64_t *out, uint64_t *total) {
    uint64_t n = ((const uint64_t *)text)[-1], i = 0;
    uint64_t *v = (uint64_t *)wall((room + 1) * 8) - room;
    long count = 0;
    v[-1] = room;
    while (i < n) {
        Scanned r = rows(text, i, v);
        if (!r.end) return ~count;
        memcpy(out + count, v + 1, r.value * 8);
        *total += v[0];
        count += r.value;
        i = r.end + 1;
    }
    return count;
}
"""


def bits(value):
    return struct.unpack("<Q", struct.pack("<d", value))[0]


def rounded(n, places):
    """Nearest binary64 to n / 10^places, by exact integer arithmetic."""
    value = Fraction(n, 10 ** places)
    if not value:
        return 0
    e = value.numerator.bit_length() - value.denominator.bit_length()
    if value < Fraction(2) ** e:
        e -= 1
    scaled = value / Fraction(2) ** (e - 52)
    m = scaled.numerator // scaled.denominator
    rest = scaled - m
    if rest > Fraction(1, 2) or (rest == Fraction(1, 2) and m & 1):
        m += 1
    return ((e + 1022) << 52) + m


NUMBER = re.compile(rb"(0|[1-9][0-9]*)(?:\.([0-9]+)(?![0-9eE])|(?![0-9.eE]))")


def binary_model(text, start):
    """The documented domain of portableBinary, written independently."""
    match = NUMBER.match(text, start) if start < len(text) else None
    if not match:
        return 0, 0
    digits = match[1] + (match[2] or b"")
    n, places = int(digits), len(match[2] or b"")
    if len(digits) > 19 or n >= 1 << 63:
        return 0, 0
    if places and n > 1 << 53:
        quotient = bits(float(n) / float(10 ** places))
        if (quotient >> 52) + places > 1075 or quotient & ((1 << 52) - 1) <= 1:
            return 0, 0
    return bits(float(match[0])), match.end()


def rows_model(text, start, room):
    """Rows, values and end, as the comment in portable.vel defines them."""
    rows, values, done = 0, [], (0, 0, [])
    i = start
    while text[i:i + 1] == b"[":
        while True:
            i += 1
            negative = text[i:i + 1] == b"-"
            value, end = binary_model(text, i + negative)
            if len(values) + 1 >= room or not end:
                return done
            values.append(value | negative << 63)
            i = end
            if text[i:i + 1] != b",":
                break
        if text[i:i + 1] != b"]":
            break
        rows += 1
        i += 1
        done = (rows, i, values[:])
        if text[i:i + 1] != b",":
            break
        i += 1
    return done


def nearest(value, up):
    """Round a positive fraction to a double without a largest exponent. An
    exact middle goes up or down as asked."""
    e = value.numerator.bit_length() - value.denominator.bit_length()
    e -= Fraction(2) ** e > value
    step = Fraction(2) ** max(e - 52, -1074)
    return step * (math.floor(value / step + Fraction(1, 2)) if up else math.ceil(value / step - Fraction(1, 2)))


def plain(n, places):
    text = str(n).rjust(places + 1, "0")
    return (text[:-places] + "." + text[-places:] if places else text).encode()


def closest_to_middles(bits):
    """Yield n, q and the gap for each n < 10^19 whose n * 10^q is not a middle
    m * 2^e of 54 bits, but less than 2^-bits of it away. By Legendre's theorem
    m / n then is a convergent of the continued fraction of 10^q / 2^e."""
    for q in range(-345, 310):
        over, under = (10 ** q, 1) if q > 0 else (1, 10 ** -q)
        size = over.bit_length() - under.bit_length()
        for e in range(size - 56, size + 13):
            a, b = (over, under << e) if e > 0 else (over << -e, under)
            m, before_m, n, before_n, rest, by = 1, 0, 0, 1, a, b
            while by:
                whole, (rest, by) = rest // by, (by, rest % by)
                m, before_m = whole * m + before_m, m
                n, before_n = whole * n + before_n, n
                if n >= 10 ** 19:
                    break
                # The next remainder is the distance of a * n from b * m.
                if by and m and by << bits < b * m:
                    for times in range(-(-(1 << 53) // m), min(((1 << 54) - 1) // m, (10 ** 19 - 1) // n) + 1):
                        if times * m & 1:
                            yield times * n, q, Fraction(by, b * m)


@unittest.skipUnless(NATIVE, "the number kernels need Apple Silicon")
class Kernels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        base = Path(work.name)
        source = "\n".join((KERNELS / name).read_text() for name in ("macros.s", "number.s")) + ENTRIES + checked() + SHELLS
        (base / "kernels.s").write_text("\n".join(apple(source)) + "\n")
        (base / "driver.c").write_text(DRIVER)
        subprocess.run(["clang", "-O2", "-dynamiclib", "driver.c", "kernels.s", "-o", "kernels.dylib"], cwd=base, check=True)
        cls.lib = ctypes.CDLL(str(base / "kernels.dylib"))
        cls.lib.stream.restype = cls.lib.rowStream.restype = ctypes.c_long
        cls.lib.table.restype = cls.lib.pairs.restype = cls.lib.scales.restype = ctypes.c_void_p
        cls.random = random.Random(20270101)

    def check(self, texts, starts=None):
        """Compare each text, placed right before a guard page."""
        starts = starts or [0] * len(texts)
        n = len(texts)
        out = (ctypes.c_uint64 * (2 * n))()
        bad = self.lib.records(b"".join(texts), (ctypes.c_uint64 * n)(*map(len, texts)),
                               (ctypes.c_uint64 * n)(*[s & MASK for s in starts]), ctypes.c_long(n), out)
        self.assertEqual(bad, 0, "a preserved register changed")
        accepted = 0
        for text, start, value, end in zip(texts, starts, out[::2], out[1::2]):
            want = binary_model(text, start)
            if (value, end) == DELEGATED:
                self.assertGreaterEqual(start & MASK, len(text))
                continue
            self.assertEqual((value, end), want, (text, start, hex(value), hex(want[0])))
            accepted += end != 0
        return accepted

    def check_rows(self, cases, keep=40):
        """cases = (text, start, slots). Compare counts, ends and values."""
        n = len(cases)
        out = (ctypes.c_uint64 * (2 * n))()
        values = (ctypes.c_uint64 * (n * keep))()
        bad = self.lib.rowRecords(b"".join(c[0] for c in cases), (ctypes.c_uint64 * n)(*[len(c[0]) for c in cases]),
                                  (ctypes.c_uint64 * n)(*[c[1] & MASK for c in cases]), (ctypes.c_uint64 * n)(*[c[2] for c in cases]),
                                  ctypes.c_long(n), ctypes.c_long(keep), out, values)
        self.assertEqual(bad, 0, "a preserved register or a word outside the slots changed")
        total = 0
        for i, (text, start, room) in enumerate(cases):
            got = (out[2 * i], out[2 * i + 1])
            if got == DELEGATED:
                self.assertTrue(start & MASK >= len(text) or room < 2, (text, start, room))
                # A delegated call must leave the slots alone.
                self.assertEqual(values[i * keep:i * keep + min(room, keep)], [~j & MASK for j in range(min(room, keep))])
                continue
            rows, end, want = rows_model(text, start, room)
            near = text[max(0, min(end, got[1]) - 40):max(end, got[1]) + 40][:200], start, room
            self.assertEqual(got, (len(want), end), near)
            self.assertEqual(values[i * keep], rows, near)
            shown = want[:keep - 1]
            self.assertEqual(values[i * keep + 1:i * keep + 1 + len(shown)], shown, near)
            total += rows
        return total

    def check_pairs(self, pairs, walled=True):
        """Convert pairs of tokens with njson_float_pair. Return how many it
        took. It must take exactly the pairs of two decimals with 19 digits
        after any zeros in front, and 22 in all."""
        texts, lengths, offsets, at = [], [], [], 0
        for a, b in pairs:
            # Digits in front must not count. A token that may make the macro
            # read at its end gets a byte there.
            lead = b"8.5,-71234567890.12345678901234567[" + b"[" * (len(texts) % 3)
            tail = b"]" if b in (b"", b"-") or not walled else b""
            text = lead + a + b"," + b + tail
            start = at + len(lead)
            offsets += [start, start + len(a), start + len(a) + 1, start + len(a) + 1 + len(b)]
            texts.append(text)
            lengths.append(len(text))
            at += 0 if walled else len(text)
        n = len(pairs)
        out, taken = (ctypes.c_uint64 * (2 * n))(), (ctypes.c_ubyte * n)()
        bad = self.lib.pairRecords(b"".join(texts), (ctypes.c_uint64 * n)(*lengths), (ctypes.c_uint64 * (4 * n))(*offsets),
                                   ctypes.c_long(n), int(walled), out, taken)
        self.assertEqual(bad, 0, "a register changed, or two places gave two results")
        for i, tokens in enumerate(pairs):
            digits = [t.replace(b"-", b"").replace(b".", b"") for t in tokens]
            plain_ = all(DECIMAL.fullmatch(t) and len(d) <= 22 and len(d.lstrip(b"0")) <= 19 for t, d in zip(tokens, digits))
            self.assertEqual(taken[i], plain_, tokens)
            if plain_:
                self.assertEqual(out[2 * i:2 * i + 2], [bits(float(t)) for t in tokens], tokens)
        return sum(taken)

    def check_any(self, tokens, walled=True, after=b",1e5]}-.5,12345,E+9, 77777777777777777777777"):
        """Read tokens with njson_float_any. Every value it returns must be
        the one of the longest number there and equal Python's. Return the
        tokens it refused."""
        n = len(tokens)
        gap = 0 if walled else 1
        offsets = [0]
        for t in tokens:
            offsets.append(offsets[-1] + len(t) + gap)
        out, taken = (ctypes.c_uint64 * (2 * n))(), (ctypes.c_ubyte * n)()
        bad = self.lib.anyRecords((b"," * gap).join(tokens) + after, (ctypes.c_uint64 * (n + 1))(*offsets), ctypes.c_long(n),
                                  int(walled), after, out, taken)
        self.assertEqual(bad, 0, "a register changed")
        refused = []
        for token, value, size, ok in zip(tokens, out[::2], out[1::2], taken):
            if not ok:
                refused.append(token)
                continue
            text = TOKEN.match(token if walled is False else token + after)
            self.assertTrue(text, token)
            self.assertEqual((value, size), (bits(float(text[0])), len(text[0])), token)
        return refused

    def check_number(self, tokens, walled=True, lead=0, after=b","):
        """Compare portableNumber with Python. Return the tokens that it left
        to the Vela function."""
        text, offsets = after.join(tokens) + after, [0]
        for token in tokens:
            offsets.append(offsets[-1] + len(token) + len(after))
        buffer = ctypes.create_string_buffer(struct.pack("<Q", len(text) + 80) + text + b"7" * 80)
        n = len(tokens)
        out = (ctypes.c_uint64 * (2 * n))()
        bad = self.lib.numberRecords(ctypes.byref(buffer, 8), (ctypes.c_uint64 * (n + 1))(*offsets), ctypes.c_long(n), int(walled),
                                     ctypes.c_uint64(lead), out)
        self.assertEqual(bad, 0, "a preserved register changed")
        left = []
        for token, at, value, end in zip(tokens, offsets, out[::2], out[1::2]):
            if (value, end) == DELEGATED:
                left.append(token)
            elif (value, end) != (bits(float(token)), at + len(token)):
                self.fail((token, hex(value), hex(bits(float(token))), end - at))
        return left

    def undecidable(self, token):
        """Whether the documented limits allow portableNumber to give up."""
        whole, point, fraction, _, exponent = re.fullmatch(rb"(\d+)(\.?)(\d*)([eE]([-+]?\d+))?", token).groups()
        digits = whole + fraction
        lead = len(digits) - len(digits.lstrip(b"0"))
        size = len(whole + point + fraction)
        if lead == len(digits) or size > 63 or lead + (lead >= len(whole)) > 40 or len((exponent or b"").lstrip(b"+-")) > 4:
            return True
        w = int(digits[lead:lead + 19].ljust(19, b"0"))
        more = digits[lead + 19:].strip(b"0") != b""
        q = int(exponent or 0) + len(whole) - lead - 19
        if not -352 <= q < 320:
            return True
        # Otherwise a middle has to lie between w and the bound on w + 1, which
        # is less than twice as far away.
        low = Fraction(w) * Fraction(10) ** q
        high = low * (1 + (Fraction(2, w) if more else 0) + Fraction(1, 1 << 120))
        # Without more digits a middle that close is the value itself. With
        # them a division tells whether w or w + 1 is the middle.
        following = Fraction(w + 1) * Fraction(10) ** q
        if (abs(q) <= 23 if not more else -15 <= q < 0) and any(nearest(x, False) != nearest(x, True) for x in ((low, following) if more else (low,))):
            return False
        return nearest(low, False) != nearest(high, True)

    def whole(self, n):
        return b"%d" % self.random.randrange(10 ** (n - 1), 10 ** n)

    def digits(self, n):
        return "".join(self.random.choice("0123456789") for _ in range(n)).encode()

    def test_table(self):
        raw = ctypes.string_at(self.lib.table(), 320)
        self.assertEqual(raw[:64], struct.pack("<16B8H4I4I", *[1 << i % 8 for i in range(16)], *[10 * 256 + 1] * 8,
                                               *[100 * 65536 + 1] * 4, *[10 ** 4] * 4))
        powers = struct.unpack("<23d", raw[64:248])
        self.assertEqual([Fraction(p) for p in powers], [Fraction(10) ** k for k in range(23)])
        self.assertEqual(struct.unpack("<64b", raw[256:]), tuple(range(-32, 32)))

    def test_pair_table(self):
        raw = ctypes.string_at(self.lib.pairs(), 1664)
        for at, sign in (0, 1), (256, -1):
            powers = struct.unpack("<23d", raw[at:at + 184])
            self.assertEqual([Fraction(p) for p in powers], [sign * Fraction(10) ** k for k in range(23)])
        for n in range(22):
            self.assertEqual(raw[528 + n:560 + n], bytes(32 - n) + b"\xff" * n)
        for after in range(32):
            # Apply each row to a window that has a point there.
            window = bytes(range(32))
            moved = bytes(window[i] if i < 32 else 0 for i in raw[640 + 32 * after:672 + 32 * after])
            point = 31 - after
            want = window if after == 0 else bytes(1) + window[:point] + window[point + 1:]
            self.assertEqual(moved, want, after)

    def test_pairs_of_every_shape(self):
        # Every count of digits with every position of the point, on both
        # sides of a partner that varies as well.
        shapes = []
        for zeros in range(0, 8):
            for n in range(1, 20):
                text = b"0." + b"0" * zeros + b"8" + self.digits(n - 1)
                shapes += [text, b"-" + text]
        for n in range(1, 26):
            for places in range(n + 1):
                for first in b"1", b"0", b"9":
                    digits = first + self.digits(n - 1)
                    text = digits[:n - places] + (b"." + digits[n - places:] if places else b"")
                    shapes += [text, b"-" + text]
        partners = [b"0", b"-0", b"0.0", b"-0.000", b"7", b"-65.613616999999977", b"1234567890123456789", b"-123456789.0123456789"]
        pairs = [(a, partners[i % 8]) for i, a in enumerate(shapes)] + [(partners[i % 7], a) for i, a in enumerate(shapes)]
        self.assertGreater(self.check_pairs(pairs), 1000)

    def test_pairs_refuse_everything_else(self):
        odd = [b"", b"-", b".", b"-.", b"+1", b"1.", b"-1.", b".5", b"-.5", b"01", b"-01", b"00", b"00.5", b"-00.5", b"1e5", b"1E5",
               b"1.5e3", b"1.5e-3", b"1.2.3", b"1..2", b"..1", b"1.2.", b"--1", b"1-", b"1-2", b"-1-2", b"1.-2", b" 1", b"1 ", b"1\n",
               b"1,2", b"[1", b"1]", b"12/4", b"12:4", b"1_0", b"0x10", b"NaN", b"Infinity", b"true", b"null", b'"1"', b"1\x00", b"\xff1",
               b"12345678901234567890", b"1234567890.1234567890", b"0." + b"0" * 22, b"0.00" + b"1" * 20, b"9" * 40, b"1" * 200, b"1." + b"3" * 2000]
        good = [b"1.5", b"-65.613616999999977", b"0", b"-0"]
        pairs = [(a, b) for a in odd for b in good + odd] + [(b, a) for a in odd for b in good]
        self.assertEqual(self.check_pairs(pairs), 0)
        # Any single byte put in place of any byte of a number.
        pairs = []
        for text in b"-65.613616999999977", b"0.5", b"-7", b"1234567890.123456789":
            for at in range(len(text)):
                for byte in range(256):
                    changed = text[:at] + bytes([byte]) + text[at + 1:]
                    pairs += [(changed, good[byte % 4]), (good[byte % 4], changed)]
        self.assertGreater(self.check_pairs(pairs), 500)

    def test_pairs_refuse_ranges_before_reading(self):
        # A start after its end, or an end too far away. The text is shorter
        # than the 32 bytes the macro reads before an end, so any read before
        # the refusal meets the inaccessible page in front of the text. Ends
        # outside the text stand for a wrong guess of the caller.
        text = b"12,34,56,78,90]"
        good = (3, 5)
        wrong = [(5, 4), (4, 0), (1, 0), (0, MASK), (40, 5), (38, 5), (36, 5), (1000, 5), (5, 5 - 33 & MASK), (5, 5 - 5000 & MASK),
                 (0, 25), (0, 32), (0, 1 << 20), (1 << 40, 3), (0, 1 << 63)]
        pairs = [(a, good) for a in wrong] + [(good, a) for a in wrong] + [(a, b) for a in wrong for b in wrong]
        n = len(pairs)
        out, taken = (ctypes.c_uint64 * (2 * n))(*[7] * (2 * n)), (ctypes.c_ubyte * n)()
        bad = self.lib.pairRecords(text * n, (ctypes.c_uint64 * n)(*[len(text)] * n),
                                   (ctypes.c_uint64 * (4 * n))(*[at for a, b in pairs for at in (*a, *b)]),
                                   ctypes.c_long(n), 1, out, taken)
        self.assertEqual((bad, sum(taken), sum(out)), (0, 0, 0))

    def test_pairs_round_correctly(self):
        r, texts = self.random, []
        for _ in range(60000):
            places = r.randrange(1, 5)
            n = (r.randrange(1 << 53, 1 << 54) | 1) * 5 ** places
            texts += [plain(n + d, places) for d in (-1, 0, 1) if n + 1 < 10 ** 19]
        for _ in range(60000):
            texts.append(plain(r.randrange(1 << 63, 10 ** 19), r.randrange(0, 19)))
        for power in range(64):
            texts += [plain((1 << power) + d, places) for d in (-1, 0, 1) for places in range(19) if (1 << power) + d < 10 ** 19]
        texts += [self.number() for _ in range(300000)]
        texts += [b"0." + b"0" * zeros + b"%d" % r.randrange(1, 10 ** min(19, 21 - zeros)) for _ in range(20000) for zeros in (2, 3, 4)]
        texts = [b"-" + t if r.random() < 0.5 and t[:1] != b"-" else t for t in texts]
        r.shuffle(texts)
        self.assertGreater(self.check_pairs(list(zip(texts[::2], texts[1::2])), walled=False), 150000)

    def test_scale_table(self):
        words = struct.unpack("<100Q", ctypes.string_at(self.lib.scales(), 800))
        for i in range(42):
            power = Fraction(5) ** (16 * i - 352)
            got = words[2 * i] << 64 | words[2 * i + 1]
            self.assertEqual(got >> 127, 1)
            # The only power of two that brings it into range, rounded down.
            shift = 127 - ((power.numerator.bit_length() - power.denominator.bit_length()) if i >= 22 else -power.denominator.bit_length())
            self.assertEqual(got, int(power * Fraction(2) ** shift), i)
        self.assertEqual(list(words[84:]), [5 ** i << 64 - (5 ** i).bit_length() for i in range(16)])

    def test_scale_bounds(self):
        # The comment of njson_float_any in exact arithmetic: the two products
        # stay less than three units below the value, and the exponent holds.
        words = struct.unpack("<100Q", ctypes.string_at(self.lib.scales(), 800))
        for q in range(-352, 320):
            ten = Fraction(10) ** q
            log = (q + 848) * 1741651 // (1 << 19) - 2817
            self.assertTrue(Fraction(2) ** log <= ten < Fraction(2) ** (log + 1), q)
            row, low = (q + 352) // 16, (q + 352) % 16
            factor = ten / Fraction(2) ** log
            for w in (1 << 63, (1 << 64) - 1, *(self.random.getrandbits(63) | 1 << 63 for _ in range(6))):
                product = ((w * words[84 + low] >> 64) * words[2 * row]) >> 64
                zeros = 64 - product.bit_length()
                self.assertLessEqual(zeros, 2)
                # w * factor lies in [2^63, 2^65) and product * 2^zeros in [2^63, 2^64).
                value = w * factor
                carry = value >= 1 << 64
                self.assertEqual((product << zeros) < w - 16, carry, (q, w))
                scaled = value / 2 if carry else value
                self.assertTrue(0 <= scaled - (product << zeros) < 3 << zeros, (q, w))

    def must_accept(self, token):
        """What njson_float_any has to decide itself: everything in its
        comment."""
        whole, _, power = token.lower().partition(b"e")
        digits = whole.replace(b".", b"")
        if not TOKEN.fullmatch(token) or len(digits) > 30 or len(digits.lstrip(b"0")) > 19 or len(power.lstrip(b"+-")) > 4:
            return False
        power = int(power or 0) - len(whole.partition(b".")[2])
        value = float(token)
        if int(digits) == 0:
            return abs(power) < 290
        if not 2.3e-308 < value < 8.98e307:
            # One rounding with 64 bits. Zero and infinity are left out.
            exact = Fraction(token.decode())
            return (exact >= Fraction(1, 1 << 1075) and nearest(exact, True) < 1 << 1024
                    and nearest(exact * (1 - Fraction(1, 1 << 59)), False) == nearest(exact * (1 + Fraction(1, 1 << 59)), True))
        return True

    def test_any_of_every_shape(self):
        tokens = []
        for n in range(1, 33):
            for places in range(n):
                for first in b"1", b"9", b"0":
                    digits = first + self.digits(n - 1)
                    text = digits[:n - places] + (b"." + digits[n - places:] if places else b"")
                    for e in b"", b"e0", b"E5", b"e-7", b"e+12", b"E-003", b"e+0021", b"e-120", b"e250":
                        tokens.append(text + e)
        for zeros in range(0, 24):
            for n in range(1, 20):
                tokens += [b"0." + b"0" * zeros + b"7" + self.digits(n - 1) + e for e in (b"", b"e-5", b"e30")]
        refused = self.check_any(tokens)
        for token in refused:
            # A leading zero, or outside the promised forms.
            self.assertFalse(self.must_accept(token), token)
        self.assertGreater(len(tokens) - len(refused), 4000)

    def test_any_refuses_malformed_numbers(self):
        odd = [b"", b"-", b"-1", b"+1", b".", b".5", b"1.", b"1.e5", b"01", b"00", b"01.5", b"00e1", b"1e", b"1E+", b"1e-", b"1e+-5",
               b"1e--5", b"1e 5", b"1e.5", b"e5", b"E", b"x", b'"1"', b"[1", b" 1", b"1.-5", b"1. 5", b"1.e", b"1e+x", b"NaN", b"null"]
        for after in b"]" + b" " * 40, b"," + b"x" * 40, b"\x00" * 41, b"\xff" * 41, b"}" + b"/" * 40, b":" * 41:
            self.assertEqual(self.check_any(odd, after=after), odd)
        # Any byte in place of any other, and the same after the number.
        tokens = []
        for text in b"1.25e-7", b"0.00001234567890123", b"123456789012345678", b"9E+305", b"1.7976931348623157e308":
            for at in range(len(text)):
                tokens += [text[:at] + bytes([byte]) + text[at + 1:] + b" " * 40 for byte in range(256)]
            tokens += [text + bytes([byte]) + b" " * 40 for byte in range(256)]
        bad, good = [], []
        for token in tokens:
            text = TOKEN.match(token)
            size = len(text[0]) if text else 0
            follows = token[size:size + 1].lower()
            # The macro reads on after an 'e' and after the first point, and
            # a digit that follows can only come after a leading zero.
            if not text or follows.isdigit() or follows == b"e" and b"e" not in text[0].lower() or (
                    follows == b"." and not set(b".eE") & set(text[0])):
                bad.append(token)
            elif self.must_accept(text[0]):
                good.append(token)
        self.assertEqual(self.check_any(bad, after=b""), bad)
        self.assertEqual(self.check_any(good, after=b""), [])
        self.assertGreater(min(len(bad), len(good)), 3000)

    def test_any_at_the_limits(self):
        largest = (1 << 1024) - (1 << 971)
        middle = largest + (1 << 970)
        tokens = [b"9007199254740993", b"9007199254740995", b"9007199254740993e0", b"9007199254740992e5", b"0e0", b"0.0E+00", b"0.000e-5", b"0e-300", b"0e299", b"8.98846567431157e307",
                  b"2.2250738585072014e-308", b"2.2250738585072015e-308", b"1e307", b"1e-307", b"0.000000000000000000000012345e23", b"1e22", b"1e23", b"8.41e21",
                  b"9007199254740993e1", b"9007199254740993e22", b"9007199254740993e23", b"5e-20", b"6.0221e23", b"18446744073709551615e9"]
        self.assertEqual(self.check_any([t for t in tokens if len(t.split(b"e")[0]) <= 20 and t != b"18446744073709551615e9"]), [])
        # The last binade up to the largest double and the subnormal numbers
        # down to half of the smallest. The middle of the largest subnormal
        # and the smallest normal number lies between the last two of them.
        edge = [b"1.7976931348623157e308", b"1.7976931348623158e308", b"1e308", b"8.98846567431158e307", b"1.797693134862315806e308", b"1.797693134862315807e308",
                b"2.225073858507201e-308", b"2.2250738585072009e-308", b"2.225073858507201130e-308", b"2.225073858507201145e-308",
                b"4.9406564584124654e-324", b"5e-324", b"2.4703282292062328e-324", b"7.4109846876186981e-324", b"7.4109846876186982e-324", b"1e-310"]
        self.assertEqual(self.check_any(edge), [])
        # 64 bits do not decide next to that middle. Infinity, zero by
        # underflow and long exponents are out too.
        other = [b"2.225073858507201136e-308", b"1.797693134862315808e308", b"1.7976931348623159e308", b"1e309", b"2e308", b"1e9999", b"%de291" % (middle // 10 ** 291 + 1),
                 b"2.4703282292062327e-324", b"1e-324", b"1e-400", b"1e-9999", b"1e00005", b"0e500"]
        self.assertEqual(self.check_any(other), other)
        # Zero with every power, and values below half of the smallest double.
        for token in b"0", b"0.0", b"0.000000000":
            self.check_any([b"%se%d" % (token, q) for q in range(-370, 340)])
        tiny = [b"%de%d" % (w, q - len(b"%d" % w)) for q in range(-360, -323) for w in (1, 24, 7777, 2470328229206232, 9999999999999999999)]
        tiny = [t for t in tiny if float(t) == 0]
        self.assertGreater(len(tiny), 150)
        self.assertEqual(self.check_any(tiny), tiny)

    def test_any_next_to_halves(self):
        # The hardest coefficients for a power of ten come closest to the
        # middle of two doubles, far closer than random ones. Ask for some
        # within 2^-k of it, on either side.
        r, tokens = self.random, []
        for q in range(-320, 290):
            for top in 10 ** 19, 10 ** 17 * r.randrange(2, 100):
                low = top - top // 9
                value = Fraction(low) * Fraction(10) ** q
                e = math.floor(math.log2(low) + q * math.log2(10))
                e += (Fraction(2) ** (e + 1) <= value) - (Fraction(2) ** e > value)
                step = Fraction(10) ** q / Fraction(2) ** (e - 52)
                a, m = step.numerator, step.denominator
                for k in range(40, 64, 2):
                    for side in 0, 1:
                        near = m >> k
                        first, last = (m // 2 - near, m // 2) if side == 0 else (m // 2, m // 2 + near)
                        shift = a * low % m
                        x = first_hit(a % m, m, (first - shift) % m, (last - shift) % m)
                        if x is not None and low + x < top:
                            tokens.append(b"%de%d" % (low + x, q))
        self.assertGreater(len(tokens), 10000)
        self.assertEqual([t for t in self.check_any(tokens, walled=False) if self.must_accept(t)], [])
        # Exact ties and one unit to either side.
        ties, near, high = [], [], []
        for _ in range(30000):
            k = r.randrange(1, 4)
            w = (r.randrange(1 << 53, 1 << 54) | 1) * 5 ** k
            if w < 10 ** 19 - 1:
                ties.append(b"%de-%d" % (w, k))
                near += [b"%de-%d" % (w - 1, k), b"%de-%d" % (w + 1, k)]
            # w * 10^k with 54 significant bits, for every power that allows it.
            k = r.randrange(0, 23)
            low = (1 << 53) // 5 ** k + 1
            w = r.randrange(low, 2 * low) | 1
            shift = r.randrange(0, 1 + max(0, 63 - w.bit_length()))
            high += [b"%de%d" % ((w << shift) + d, k) for d in (-1, 0, 1) if (w << shift) + d < 10 ** 19]
        self.assertEqual(self.check_any(ties, walled=False), [])
        self.assertEqual(self.check_any(near, walled=False), [])
        self.assertEqual(self.check_any(high + [b"1e23", b"8.41e21"], walled=False), [])

    def test_numbers_of_every_shape(self):
        """portableNumber with every count of digits on both sides of the
        point, zeros in front, zeros behind and every place of the page."""
        r, tokens = self.random, []
        powers = [b"", b"e0", b"E5", b"e-7", b"e+30", b"E-290", b"e-310", b"e290", b"e0012"]
        for whole in range(1, 50):
            for fraction in range(0, 50):
                text = self.whole(whole) + (b"." + b"%0*d" % (fraction, r.randrange(10 ** fraction)) if fraction else b"")
                tokens.append(text + r.choice(powers))
        for zeros in range(0, 45):
            for rest in range(1, 40):
                tokens.append(b"0." + b"0" * zeros + self.whole(rest) + r.choice(powers))
                tokens.append(self.whole(rest) + b"0" * zeros + r.choice(powers))
                tokens.append(self.whole(rest) + b"0" * zeros + b"." + b"0" * (rest % 5 + 1) + b"1" + r.choice(powers))
        # Exponents at every place around the last of the 64 bytes.
        for size in range(20, 70):
            for head in (b"0." + b"0" * 21, b"7", b"12345.", b"9" * 19 + b"."):
                digits = head + self.whole(max(1, size - len(head)))
                tokens += [digits + e for e in (b"e3", b"e30", b"E+30", b"e-12", b"e-120", b"e+0012", b"e+00123")]
        for lead in 0, 1, 7:
            self.assertEqual([t for t in self.check_number(tokens, lead=lead) if not self.undecidable(t)], [])
        for after in b"]", b"}", b" ", b"\n", b"-", b"x", b"/", b":":
            self.assertEqual([t for t in self.check_number(tokens[:3000], False, after=after) if not self.undecidable(t)], [])

    def test_numbers_refuse_malformed_text(self):
        """Every error is left to the Vela function, as is a short rest."""
        r, tokens = self.random, [b"", b".", b".5", b"-1", b"+1", b"e5", b"1.", b"1.e5", b"1e", b"1e+", b"1e-", b"1ex", b"1e+-5", b"1e.5", b"00", b"01", b"00.5",
                                  b"01.5", b"007", b"1.5e", b"1.5e-", b"x1", b"/1", b":1", b"1e+,", b"1.,5", b"0", b"0.0", b"0e5", b"0" * 30]
        for token in list(tokens):
            tokens += [b"%d" % r.randrange(1, 9) + token for _ in range(3) if token[:1] in b".e" and not TOKEN.fullmatch(b"1" + token)]
        long = [self.whole(25) + t for t in (b".", b".x", b"e", b"e+", b"e-x", b".5e", b".5e+", b"e00001", b"e99999")] + [b"0" + self.whole(25), b"0" + self.whole(25) + b".5"]
        for lead in 0, 3:
            self.assertEqual(self.check_number(tokens + long, lead=lead), tokens + long)
        # Less than 80 bytes, a start at or past the end, and 64 digits.
        for size in range(0, 81):
            text = (self.whole(30) + b",").ljust(size, b" ")[:size]
            out = (ctypes.c_uint64 * 2)()
            self.assertEqual(self.lib.numberAt(text, ctypes.c_uint64(size), ctypes.c_uint64(0), out), 0)
            self.assertEqual(tuple(out) == DELEGATED, size < 80, size)
        for start in 100, 101, 21, 1 << 32, (1 << 63) + 5, MASK, MASK - 79:
            self.assertEqual(self.lib.numberAt(b"1" * 20 + b"," * 80, ctypes.c_uint64(100), ctypes.c_uint64(start), out), 0)
            self.assertEqual(tuple(out), DELEGATED, start)
        for size in range(58, 75):
            token = self.whole(size)
            self.assertEqual(self.check_number([token]), [] if size < 64 else [token])
            token = self.whole(4) + b"." + self.whole(size - 5)
            self.assertEqual(self.check_number([token]), [] if size < 64 else [token])

    def test_numbers_at_the_limits(self):
        """Underflow, the border of the subnormal numbers and the largest
        double, with 17 to 60 digits."""
        edges = [Fraction(1, 1 << 1075), Fraction(3, 1 << 1075), Fraction(5, 1 << 1075), Fraction(1, 1 << 1074), Fraction(1, 1 << 1022),
                 Fraction(1, 1 << 1022) - Fraction(1, 1 << 1075), Fraction(1, 1 << 1022) - Fraction(1, 1 << 1074), Fraction(1, 1 << 1022) - Fraction(3, 1 << 1075),
                 Fraction(1, 1 << 1022) + Fraction(1, 1 << 1075), Fraction((1 << 1024) - (1 << 970)), Fraction((1 << 1024) - (1 << 971)),
                 Fraction((1 << 1024) - 3 * (1 << 970)), Fraction(1 << 1023), Fraction((1 << 1023) - (1 << 969)), Fraction((1 << 1023) + (1 << 970))]
        tokens = [b"1e-400", b"1e-345", b"9999999999999999999e-352", b"1e-324", b"2e-324", b"3e-324", b"1e309", b"1e999", b"9" * 40 + b"e280", b"1e308", b"17976931348623157" + b"0" * 30 + b"e262"]
        for edge in edges:
            e = math.floor(math.log10(edge.numerator) - math.log10(edge.denominator))
            for size in range(17, 61):
                n = math.floor(edge * Fraction(10) ** (size - 1 - e))
                for d in range(-3, 4):
                    text = b"%d" % (n + d)
                    tokens += [b"%se%d" % (text, e - size + 1), b"%s.%se%d" % (text[:1], text[1:], e + len(text) - size)]
        left = self.check_number(tokens)
        self.assertEqual([t for t in left if not self.undecidable(t)], [])
        # 19 digits always suffice here.
        self.assertEqual([t for t in left if len(t) < 24 and b"." not in t and int(t.split(b"e")[1]) > -334 and float(t) < math.inf], [])

    def test_numbers_next_to_halves(self):
        """Middles of two doubles cut after 19 to 60 digits and one unit to
        either side, in every binade, and the closest 19-digit coefficients
        with digits behind them."""
        r, tokens = self.random, []
        for field in range(0, 2047):
            for size in (19, 20, 21, r.randrange(22, 40), r.randrange(40, 61)):
                value = struct.unpack("<d", struct.pack("<Q", field << 52 | r.choice([0, 1, (1 << 52) - 1, r.randrange(1 << 52), r.randrange(1 << 52)])))[0]
                middle = (Fraction(value) + nearest(Fraction(value) * (1 + Fraction(1, 1 << 52)) + Fraction(1, 1 << 1074), False)) / 2
                e = math.floor(math.log10(middle.numerator) - math.log10(middle.denominator))
                n = math.floor(middle * Fraction(10) ** (size - 1 - e))
                tokens += [b"%de%d" % (n + d, e - size + 1) for d in (-1, 0, 1)]
        for q in (*range(-340, -27), *range(28, 290)):
            low = 10 ** 18 * r.randrange(1, 9)
            value = Fraction(low) * Fraction(10) ** q
            step = Fraction(10) ** q / (nearest(value * (1 + Fraction(1, 1 << 52)) + Fraction(1, 1 << 1074), True) - nearest(value, True))
            a, m = step.numerator, step.denominator
            for k in 50, 56, 60, 62:
                shift, near = a * low % m, m >> k
                x = first_hit(a % m, m, (m // 2 - near - shift) % m, (m // 2 + near - shift) % m)
                if x is not None and low + x < 10 ** 19 - 1:
                    for w in low + x - 1, low + x, low + x + 1:
                        tokens += [b"%de%d" % (w, q), b"%d%se%d" % (w, self.whole(7), q - 7), b"%d%de%d" % (w, 10 ** 20 - 1, q - 20), b"%d%021de%d" % (w, 1, q - 21)]
        left = self.check_number(tokens)
        self.assertEqual([t for t in left if not self.undecidable(t)], [])
        self.assertGreater(len(left), 100)

    def test_numbers_that_are_middles(self):
        """Exact middles of 54 bits and their neighbours, with any power of
        ten that spells them in 19 digits, zeros behind and digits after."""
        r, tokens = self.random, []
        for _ in range(6000):
            n = 2 * r.randrange(1 << 52, 1 << 53) + 1
            p = r.randrange(0, 5)
            text = b"%d" % (n * 5 ** p)
            if len(text) > 19:
                continue
            place = len(text) - p
            plain = text[:place] + b"." + (text[place:] or b"0")
            for d in -1, 0, 1:
                tokens.append(b"%de-%d" % (n * 5 ** p + d, p))
                tokens.append(b"%d%se-%d" % (n * 5 ** p + d, b"0" * r.randrange(1, 20), p))
            zeros = b"0" * r.randrange(20 - len(text), 42)
            tokens += [plain + zeros, plain + zeros + b"1", plain + zeros + b"%d" % r.randrange(1, 10 ** 9), plain + zeros + b"1e-3"]
            whole = b"%d" % (int(text + b"0" * (19 - len(text))) - 1)
            tokens.append(whole[:place] + b"." + whole[place:] + b"9" * r.randrange(1, 30))
            # n * 10^q with 54 significant bits in n * 5^q.
            q = r.randrange(1, 23)
            m = r.randrange((1 << 53) // 5 ** q + 1, (1 << 54) // 5 ** q + 2) | 1
            for d in -1, 0, 1:
                tokens += [b"%de%d" % (m + d, q), b"%d%s" % (m + d, b"0" * q), b"%d%s.%s" % (m + d, b"0" * q, b"0" * r.randrange(1, 20)),
                           b"%d%s.%s1" % (m + d, b"0" * q, b"0" * r.randrange(1, 20))]
        # 19 digits with up to 10^22: a small number times a power of two.
        for q in range(0, 23):
            for m in range((1 << 53) // 5 ** q + 1, min((1 << 54) // 5 ** q + 1, (1 << 53) // 5 ** q + 400)):
                n = (m | 1) << max(0, 60 - m.bit_length())
                if (1 << 53) < (m | 1) * 5 ** q < (1 << 54) and n < 10 ** 19:
                    tokens += [b"%d%s" % (n, b"0" * q), b"%d%s.00" % (n, b"0" * q), b"%d%s.01" % (n, b"0" * q), b"%de%d" % (n, q)]
        left = self.check_number(tokens)
        self.assertEqual([t for t in left if not self.undecidable(t)], [])
        self.assertLess(len(left), len(tokens) / 50)
        self.assertEqual([t for t in self.check_any([t for t in tokens if self.must_accept(t)])], [])

    def test_numbers_closest_to_middles(self):
        """Every coefficient below 10^19 that comes within 2^-116 of a middle
        without being it, for all powers of ten. The kernels must not take
        one for the middle, and may only give back those within 2^-122."""
        near = [x for x in closest_to_middles(116) if 1e-307 < float("%de%d" % x[:2]) < math.inf]
        self.assertGreater(sum(gap < Fraction(1, 1 << 122) for _, _, gap in near), 10)
        tokens, open_ones = [], set()
        for n, q, gap in near:
            zeros = b"0" * (19 - len(b"%d" % n))
            for token in b"%de%d" % (n, q), b"%d%se%d" % (n, zeros, q - len(zeros)), b"%d%s000e%d" % (n, zeros, q - len(zeros) - 3):
                tokens.append(token)
                if gap < Fraction(1, 1 << 122):
                    open_ones.add(token)
        short = [token for token in tokens if len(token.split(b"e")[0]) <= 19]
        self.assertLessEqual(set(self.check_any(short)), open_ones)
        self.assertLessEqual(set(self.check_number(tokens)), open_ones)

    def test_number_batches(self):
        """Random numbers that leave njson_float_any: long ones, subnormals
        and the last binade."""
        r, done, left = self.random, 0, 0
        while done < LONG_VALUES:
            n = min(400000, LONG_VALUES - done)
            doubles = lambda low, high: [repr(v).encode() for v in struct.unpack(f"<{n // 8}d", struct.pack(f"<{n // 8}Q", *(r.randrange(low, high) for _ in range(n // 8))))]
            tokens = doubles(1, 1 << 52) + doubles(2046 << 52, 2047 << 52) + doubles(1, 1 << 20)
            while len(tokens) < n:
                w = b"%d" % r.getrandbits(r.randrange(64, 190))
                kind = r.randrange(4)
                cut = r.randrange(1, len(w))
                tokens.append(w if kind == 0 else w[:cut] + b"." + w[cut:] if kind == 1 else b"%s.%se%d" % (w[:1], w[1:], r.randrange(-330, 309)) if kind == 2
                              else b"0." + b"0" * r.randrange(6) + w)
            refused = self.check_number(tokens, walled=False)
            self.assertEqual([t for t in refused if not self.undecidable(t)], [])
            left += len(refused)
            done += n
        self.assertLess(left, done / 200)

    def test_any_batches(self):
        """Random values in five spellings."""
        r, done, refused = self.random, 0, 0
        while done < EXPONENT_VALUES:
            n = min(500000, EXPONENT_VALUES - done)
            kind = done // 500000 % 5
            bits_ = r.getrandbits
            if kind == 0:  # any finite normal double, shortest form
                tokens = [repr(v) for v in struct.unpack(f"<{n}d", b"".join(struct.pack("<Q", r.randrange(1 << 52, 2047 << 52)) for _ in range(n)))]
            elif kind == 1:  # 19 random digits, any power
                tokens = [f"{bits_(63) % 10 ** r.randrange(1, 20)}e{r.randrange(-320, 300)}" for _ in range(n)]
            elif kind == 2:  # a point somewhere and a smaller power
                tokens = [f"{r.randrange(1, 10)}.{bits_(60) % 10 ** k:0{k}}E{r.randrange(-40, 40):+03}" for k in r.choices(range(1, 19), k=n)]
            elif kind == 3:  # zeros behind the point
                tokens = [f"0.{'0' * r.randrange(0, 7)}{bits_(56)}"[:25] for _ in range(n)]
            else:  # integers
                tokens = [str(bits_(64) % 10 ** k) for k in r.choices(range(1, 20), k=n)]
            raw = [t.encode() for t in tokens]
            offsets = array("Q", [0])
            for t in raw:
                offsets.append(offsets[-1] + len(t) + 1)
            out, taken = (ctypes.c_uint64 * (2 * n))(), (ctypes.c_ubyte * n)()
            bad = self.lib.anyRecords(b",".join(raw) + b"," + b" " * 40, (ctypes.c_uint64 * (n + 1)).from_buffer(offsets), ctypes.c_long(n), 0, None,
                                      out, taken)
            self.assertEqual(bad, 0)
            want = array("Q", array("d", map(float, tokens)).tobytes())
            got, accepted = array("Q", bytes(out)), bytes(taken)
            if got[::2] != want or got[1::2] != array("Q", map(len, raw)):
                for i in range(n):
                    if accepted[i]:
                        self.assertEqual((got[2 * i], got[2 * i + 1]), (want[i], len(raw[i])), raw[i])
                    else:
                        self.assertFalse(self.must_accept(raw[i]), raw[i])
                        refused += 1
            done += n
        self.assertLess(refused, done // 50)

    def test_rounding_model(self):
        # float() and the integer oracle have to agree before either is used.
        for _ in range(20000):
            n, places = self.random.randrange(1, 10 ** self.random.randrange(1, 20)), self.random.randrange(0, 19)
            self.assertEqual(rounded(n, places), bits(float(plain(n, places))))

    def test_lengths_points_and_delimiters(self):
        texts = []
        for whole in range(0, 26):
            for fraction in range(-1, 26):
                for tail in (b"", b",", b"]", b" ", b"e1", b"E", b".", b"-", b"/", b":", b"\x7f", b"\xc3\xa9", b"}" * 40, b"," * 9 + b"7" * 30):
                    head = self.digits(whole)
                    texts.append(head + (b"." + self.digits(fraction) if fraction >= 0 else b"") + tail)
        self.assertGreater(self.check(texts), 1500)

    def test_every_offset_from_the_guard_page(self):
        texts, starts = [], []
        for body in (b"65.613616999999977", b"0", b"7", b"0.5", b"1234567890123456789", b"123456789.0123456789", b"01.5", b"1."):
            for before in (0, 1, 2, 7, 8, 9, 15, 16, 17, 31, 33):
                for after in range(0, 66):
                    texts.append(b"[" * before + body + b"," * after)
                    starts.append(before)
        self.assertGreater(self.check(texts, starts), 3000)

    def test_halfway_cases(self):
        texts = []
        for places in range(0, 19):
            for _ in range(600):
                # (2m + 1) * 2^-k has k decimal places, so it is an exact tie.
                m = self.random.randrange(1 << 53, 1 << 54) | 1
                k = min(places, 4)
                tie = m * 5 ** k * 10 ** (places - k)
                for n in (tie - 1, tie, tie + 1):
                    texts += [plain(n, places) + b",", plain(n, places)]
                # Otherwise take the closest decimals on either side.
                e = self.random.randrange(0, 60)
                n = m * 10 ** places >> e
                texts += [plain(n + d, places) for d in (-1, 0, 1, 2) if n + d >= 0]
        self.assertGreater(self.check(texts), 20000)
        for text in texts:
            value, end = binary_model(text, 0)
            if end:
                whole, _, fraction = text[:end].partition(b".")
                self.assertEqual(value, rounded(int(whole + fraction), len(fraction)))

    def test_powers_of_two_and_limits(self):
        texts = []
        for places in range(0, 19):
            for e in range(-60, 65):
                n = (Fraction(2) ** e * 10 ** places).__floor__()
                texts += [plain(n + d, places) for d in range(-3, 4) if n + d >= 0]
            for n in (0, 1, 1 << 52, 1 << 53, 1 << 62, 1 << 63, (1 << 64) - 1, 10 ** 19 - 1, 10 ** 18, 10 ** 19, 10 ** 16):
                texts += [plain(n + d, places) for d in range(-3, 4) if n + d >= 0]
        texts += [t + b"," * 40 for t in texts]
        self.assertGreater(self.check(texts), 10000)

    def test_coefficients_from_bit_63(self):
        # The Vela functions decline these although 64 bits would hold them.
        for text in (b"94.62609018211274124           }", b"94.62609018211274124", b"9223372036854775808" + b" " * 20,
                     b"9223372036854775808", b"9999999999999999999,", b"0.9223372036854775808"):
            self.assertEqual(binary_model(text, 0), (0, 0))
            self.check([text, text + b"," * 40])
        self.assertEqual(self.check([b"92.23372036854775807", b"9223372036854775807", b"92.23372036854775807" + b"," * 40]), 3)
        self.assertEqual(self.check_rows([(b"[958.9783889640501987][0.00000,16", 0, 7), (b"[9223372036854775808]" + b" " * 40, 0, 7)]), 0)
        self.assertEqual(self.check_rows([(b"[1.5,2],[958.9783889640501987],[3]" + b" " * 40, 0, 7)]), 1)

    def test_forms_left_to_the_caller(self):
        # Subnormal, largest finite and overflowing spellings need an
        # exponent or too many digits. None of them may be accepted here.
        texts = [b"5e-324", b"4.9406564584124654e-324", b"2.2250738585072014e-308", b"2.2250738585072011e-308",
                 b"1.7976931348623157e308", b"1.7976931348623159e308", b"1e309", b"0e0", b"0.0e1", b"1E5", b"1e", b"1e+",
                 b"1" + b"0" * 308, b"1" + b"0" * 309, b"0." + b"0" * 323 + b"5", b"0." + b"0" * 30 + b"1",
                 b"-1", b"+1", b".5", b"5.", b"00", b"00.5", b"01", b"1..2", b"1.2.3", b"NaN", b"Infinity", b"0x10", b"1_0", b"",
                 b"1.5e5", b"1.5E5", b"--1", b"- 1", b" 1", b"1.-5", b"1,.5"]
        # A delimiter check belongs to the caller, so these have a
        # valid number in front. Nothing else may pass.
        prefixes = {b"0x10": 1, b"1_0": 1, b"1.2.3": 3, b"1,.5": 1}
        self.assertEqual({t: binary_model(t, 0)[1] for t in texts if binary_model(t, 0)[1]}, prefixes)
        self.check(texts)
        self.check([t + b"," * 40 for t in texts])

    def test_starts_out_of_range(self):
        text = b"[1.5,2.5]" + b" " * 40
        starts = [len(text), len(text) + 1, len(text) + 31, 1 << 32, 1 << 63, MASK, MASK - 1, MASK - 7, MASK - 31, MASK - 63]
        starts += list(range(len(text)))
        self.check([text] * len(starts), starts)
        self.check([b""] * 4, [0, 1, MASK, 1 << 63])
        cases = [(text, start, room) for start in starts for room in (0, 1, 2, 3, 4, 9)]
        cases += [(b"", start, room) for start in (0, 1, MASK) for room in (0, 1, 5)]
        self.check_rows(cases)

    def number(self):
        r = self.random
        kind = r.random()
        if kind < 0.55:
            return plain(r.randrange(10 ** r.randrange(1, 20)), r.randrange(0, 19))
        if kind < 0.7:
            return repr(r.uniform(-200, 200)).encode()
        if kind < 0.8:
            return repr(r.random()).encode()
        if kind < 0.9:
            return str(r.randrange(10 ** r.randrange(1, 20))).encode()
        return r.choice([b"0", b"-0", b"0.0", b"-0.0", b"1", b"10", b"0.5", b"1.0"])

    def signed(self):
        text = self.number()
        return b"-" + text if text[:1] != b"-" and self.random.random() < 0.4 else text

    def rows_text(self, count, width):
        rows = []
        for _ in range(count):
            n = width or self.random.choice([1, 2, 2, 2, 3, 4, 7])
            rows.append(b"[" + b",".join(self.signed() for _ in range(n)) + b"]")
        return b",".join(rows)

    def test_rows(self):
        cases = []
        for _ in range(3000):
            text = self.rows_text(self.random.randrange(1, 40), self.random.choice([0, 1, 2, 2, 3, 30]))
            lead = self.random.choice([b"", b"[", b" " * self.random.randrange(70)])
            tail = self.random.choice([b"", b"]", b"]" * 70, b",", b",[", b",[]", b",1", b" ", b",{}", b",[1", b",[[1]]", b",[-]", b"]," + text])
            cases.append((lead + text + tail, len(lead), self.random.choice([2, 3, 4, 5, 17, 40, 64, 257, 1000])))
        self.assertGreater(self.check_rows(cases, 260), 3000)

    def test_damaged_rows(self):
        # One wrong byte anywhere in an otherwise ordinary run of rows.
        cases = []
        marks = b"0123456789.,-+[]{}eE \n\"\\/:;_\x01\x7f"
        for _ in range(60):
            text = self.rows_text(self.random.randrange(4, 24), self.random.choice([0, 2, 2, 3]))
            for _ in range(150):
                at = self.random.randrange(len(text))
                cut = self.random.choice([0, 1, 1, 1, 2, 5])
                extra = bytes(self.random.choice(marks) for _ in range(self.random.choice([0, 1, 1, 2])))
                cases.append((text[:at] + extra + text[at + cut:], 0, 257))
        self.assertGreater(self.check_rows(cases, 260), 10000)

    def test_rows_room_and_cuts(self):
        text = b"[" + self.rows_text(60, 2) + b"]"
        self.check_rows([(text, 1, room) for room in range(0, 260)], 260)
        self.check_rows([(text[:end], 1, 257) for end in range(len(text))], 260)
        wide = self.rows_text(2, 400)
        self.check_rows([(wide, 0, room) for room in (2, 257, 400, 401, 402, 801, 802, 2000)], 900)

    def test_spans_at_every_block_offset(self):
        # Rows are indexed in 64-byte blocks counted from the first number.
        # Move every kind of byte across the block and span edges.
        cases = []
        pair = b"[-65.613616999999977,43.420273000000009]"
        for lead in range(0, 130):
            cases.append((b" " * lead + b",".join([pair] * 30), lead, 257))
        for width in range(1, 42):
            first = b"[" + b"7" * (width % 18 + 1) + b"]"
            dense = b",".join([b"[" + b",".join([b"1"] * width) + b"]"] * 40)
            cases += [(first + b"," + dense + tail, 0, 2000) for tail in (b"", b"]" * 90, b",[1." + b" " * 90)]
        # One row over many spans, closed, cut off and damaged near the end.
        for count in (100, 255, 256, 257, 700):
            row = b"[" + b",".join(self.signed() for _ in range(count)) + b"]"
            for text in (row, row[:-1], row[:-1] + b",]", pair + b"," + row, pair + b"," + row[:-1] + b",x]"):
                cases += [(text + b" " * 80, 0, room) for room in (257, count, count + 1, count + 3, 3000)]
        # Numbers too long for the 31 bytes that the bit words describe.
        for digits in (18, 19, 20, 21, 29, 30, 31, 32, 33, 62, 63, 64, 65, 200, 600):
            for body in (b"1" * digits, b"1." + b"2" * digits, b"1" * digits + b".5", b"-" * digits, b"." * digits, b"0" * digits):
                text = b",".join([pair] * 3 + [b"[1.5," + body + b"]"] + [pair] * 12)
                cases += [(text, 0, 257), (b"[" + body + b"]," + text, 0, 257)]
        self.assertGreater(self.check_rows(cases, 800), 5000)

    def test_batches(self):
        """Random values in bulk, singly and as rows, against float()."""
        r = self.random
        step = 250_000
        done = 0
        while done < VALUES:
            kind = done // step % 5
            if kind == 0:
                texts = [repr(r.uniform(-180, 180)) for _ in range(step)]
            elif kind == 1:
                texts = ["%.15f" % r.uniform(-180, 180) for _ in range(step)]
            elif kind == 2:
                texts = ["%d.%0*d" % (r.randrange(1000), p, r.randrange(10 ** p)) for p in (r.randrange(1, 17) for _ in range(step))]
            elif kind == 3:
                texts = [repr(r.random()) for _ in range(step)]
            else:
                texts = [plain(r.randrange(1 << r.randrange(1, 63)), r.randrange(0, 19)).decode() for _ in range(step)]
            # Exponents and the few excluded quotients belong to the caller.
            texts = [t for t in texts if "e" not in t]
            usable = []
            for t in texts:
                digits = t.lstrip("-").replace(".", "")
                places = len(t) - t.index(".") - 1 if "." in t else 0
                n = int(digits)
                if len(digits) <= 19 and n < 1 << 63:
                    q = bits(n / 10.0 ** places)
                    if n <= 1 << 53 or not places or ((q >> 52) + places <= 1075 and q & 0xfffffffffffff > 1):
                        usable.append(t)
            usable = usable[:len(usable) // 2 * 2]
            want = array("d", map(float, usable))
            self.assertGreater(len(usable), step // 2)
            singles = ",".join(usable).encode()
            pairs = ",".join("[" + usable[i] + "," + usable[i + 1] + "]" for i in range(0, len(usable), 2)).encode()
            for text, room in ((singles, 0), (pairs, 257), (pairs, 31)):
                raw = ctypes.create_string_buffer(len(text) + 8)
                struct.pack_into("<Q", raw, 0, len(text))
                ctypes.memmove(ctypes.addressof(raw) + 8, text, len(text))
                at = ctypes.c_char_p(ctypes.addressof(raw) + 8)
                out = array("d", bytes(8 * len(usable)))
                slots = (ctypes.c_uint64 * len(usable)).from_buffer(out)
                total = ctypes.c_uint64()
                if room:
                    count = self.lib.rowStream(at, ctypes.c_uint64(room), slots, ctypes.byref(total))
                    self.assertEqual(total.value, len(usable) // 2)
                else:
                    count = self.lib.stream(at, slots)
                del slots
                self.assertEqual(count, len(usable))
                if out.tobytes() != want.tobytes():
                    wrong = next(i for i, (a, b) in enumerate(zip(out, want)) if bits(a) != bits(b))
                    self.fail((usable[wrong], out[wrong].hex(), want[wrong].hex()))
            done += len(usable)


class Linked(NativeCase):
    """The functions a Vela program calls, next to their portable source."""

    def test_same_results_as_the_portable_bodies(self):
        source = PORTABLE.read_text()
        record = source.index("struct Scanned {")
        first = source.index("// An unsigned JSON coefficient")
        last = source.index("fn portableStringEnd(")
        (self.base / "plain.vel").write_text(source[record:source.index("}", record) + 2] + "\n" + source[first:last])
        program = self.build("""
import json
import plain

fn differ(doc: string, at: u64, room: u64) -> u64 {
    a = array(room)
    b = array(room)
    for i in 0..room {
        a[i] = i
        b[i] = i
    }
    left = json.portableNumberRows(doc, at, mut a)
    right = plain.portableNumberRows(doc, at, mut b)
    if left.value != right.value || left.end != right.end { return 1 }
    if room == 0 { return 0 }
    for i in 0..left.value + 1 {
        if a[i] != b[i] { return 1 }
    }
    return 0
}

fn probe(doc: string, at: u64) -> u64 {
    left = json.portableBinary(doc, at)
    right = plain.portableBinary(doc, at)
    wrong = 0
    if left.value != right.value || left.end != right.end { wrong = 1 }
    for room in 0..5 { wrong = wrong + differ(doc, at, room) }
    return wrong + differ(doc, at, 31) + differ(doc, at, 257)
}

fn main() {
    doc = readFile(arg(1))?
    wrong = 0
    for i in 0..doc.len + 40 { wrong = wrong + probe(doc, i) }
    for i in 0..70 { wrong = wrong + probe(doc, ~0 - i) + probe(doc, (1 << 63) + i) }
    print(wrong)
    print(json.portableNumberRows(doc, 1, mut array(257)).value)
}
""".replace("    print(json.portableNumberRows(doc, 1, mut array(257)).value)\n", """    values = array(257)
    rows = json.portableNumberRows(doc, 1, mut values)
    print(rows.value)
"""))
        r = random.Random(7)
        path = self.base / "input"
        for size in (0, 1, 5, 60):
            def number():
                # A few spellings that the portable bodies leave to the caller.
                if r.random() < 0.02:
                    return r.choice(["36028797018963970.5", "922337203685477580.8", "9223372036854775808", "1e5", "0.00000000000000000001"])
                return r.choice([repr(r.uniform(0, 200)), str(r.randrange(10 ** 6)), "0.5", "0", "1.25", "9223372036854775807"])
            rows = ["[" + ",".join(r.choice(["", "-"]) + number() for _ in range(r.randrange(1, 4))) + "]" for _ in range(size)]
            path.write_text("[" + ",".join(rows) + "]")
            wrong, count = map(int, self.run_cmd(program, path).stdout.split())
            self.assertEqual(wrong, 0)
            if size == 1:
                self.assertGreater(count, 0)

    def test_portable_reader_against_python(self):
        """portableNumber, portableExact and the 128-bit step between them on
        their own, for numbers that no kernel decides."""
        program = self.build("""
import json

fn word(data: Blob, at: u64) -> u64 {
    n = 0
    for i in 0..8 { n = n | (data[at + i] << (8 * i)) }
    return n
}

fn main() {
    doc = readFile(arg(1))?
    want = readBlob(arg(2))?
    i = 0
    k = 0
    wrong = 0
    undecided = 0
    while i < doc.len {
        bits = word(want, 8 * k)
        found = json.portableNumber(doc, i)
        stop = json.numberEnd(doc, i)
        near = json.portableNear(doc, i, stop)
        if found.end != stop || doc[stop] != ',' || found.value != bits || json.portableExact(doc, i, stop) != bits || (near != ~0 && near != bits) {
            wrong = wrong + 1
            if wrong < 5 { print("number " + text(k) + " at " + text(i)) }
        }
        if near == ~0 { undecided = undecided + 1 }
        i = stop + 1
        k = k + 1
    }
    print(text(k) + " " + text(wrong) + " " + text(undecided))
}
""")
        r = random.Random(11)
        digits = lambda n: str(r.randrange(10 ** (n - 1), 10 ** n))
        doubles = lambda low, high: [struct.unpack("<d", struct.pack("<Q", r.randrange(low, high)))[0] for _ in range(6000)]

        def middle(value, extra):
            """The exact decimal between a double and the next, and a digit
            more or less far behind it."""
            x = (Fraction(value) + Fraction(math.nextafter(value, math.inf))) / 2
            places = x.denominator.bit_length() - 1
            text = str(x.numerator * 5 ** places).rjust(places + 1, "0")
            text = text[:-places] + "." + text[-places:] if places else text + ".0"
            below = text[:-1] + str(int(text[-1]) - 1) + "9" if text[-1] != "0" else text
            return [text, text + "0" * extra + "1", below]

        smallest = ["4.9406564584124654e-324", "2.4703282292062327e-324", "2.4703282292062328e-324", "2.47032822920623272e-324", "3e-324",
                    "2e-324", "1e-325", "1e-400", "0e9999", "1e-99999999999999999999", "2.2250738585072011e-308", "2.2250738585072014e-308",
                    "2.225073858507201e-308", "0." + "0" * 400 + "1", "0." + "0" * 320 + "123456789"]
        largest = ["1.7976931348623157e308", "1.7976931348623158e308", "1.7976931348623159e308", "1.797693134862315807e308",
                   "1.797693134862315808e308", "1e309", "9e307", "1e99999999999999999999", "1" + "0" * 308, "1" + "0" * 309, "0.0" + "1" * 30 + "e310"]
        def written_ties():
            """Middles of 54 bits that 19 digits can spell, with a power of
            ten on either side, and the same with digits far behind."""
            for _ in range(4000):
                n = 2 * r.randrange(1 << 52, 1 << 53) + 1
                down = r.randrange(0, 5)
                up = r.randrange(0, 20)
                if n * 5 ** down < 10 ** 19:
                    yield f"{n * 5 ** down}e-{down}"
                    whole = str(n * 5 ** down).rjust(down + 1, "0")
                    plain = whole[:-down] + "." + whole[-down:] if down else whole + ".0"
                    yield plain + "0" * 20
                    yield plain + "0" * r.randrange(14, 30) + "1"
                    below = str(int(whole.ljust(19, "0")) - 1)
                    point = len(whole) - down
                    if len(below) == 19 and len(whole) < 19:
                        yield below[:point] + "." + below[point:] + "9" * r.randrange(1, 20)
                m = n << up
                if m % 5 ** up == 0 or up < 8:
                    yield f"{m}e0"
            for p in range(1, 23):
                # n * 10^p with n * 5^p of 54 bits.
                n = r.randrange((1 << 53) // 5 ** p + 1, (1 << 54) // 5 ** p + 2) | 1
                yield f"{n}e{p}"
                yield f"{n}" + "0" * p + "." + "0" * 20
                yield f"{n}" + "0" * p + "." + "0" * 20 + "1"
            for p in range(1, 27):
                # A multiple of 5^p that leaves a few bits, and its neighbours.
                for m in (5 ** p, 3 * 5 ** p, 5 ** p * ((10 ** 19 - 1) // 5 ** p), 5 ** p + 1, 5 ** p - 1):
                    if m < 10 ** 19:
                        yield f"{m}e-{p}"
                        yield f"{m}" + "0" * 20 + f"1e-{p + 21}"

        def closest():
            """All 19-digit coefficients within 2^-66 of a middle, in units of
            the last binary digit. Only they tell whether the bound on the
            dropped bits is used. Powers with exact middles have too many."""
            for q in (*range(-325, -27), *range(28, 290)):
                low = 10 ** 18
                while low < 10 ** 19:
                    value = Fraction(low) * Fraction(10) ** q
                    e = math.floor(math.log2(low) + q * math.log2(10))
                    e += (Fraction(2) ** (e + 1) <= value) - (Fraction(2) ** e > value)
                    top = min(10 ** 19, math.ceil(Fraction(2) ** (e + 1) / Fraction(10) ** q))
                    step = Fraction(10) ** q / Fraction(2) ** (e - 52)
                    a, m = step.numerator, step.denominator
                    while m > 1 and low < top:
                        shift = a * low % m
                        x = first_hit(a % m, m, (m // 2 - (m >> 66) - shift) % m, (m // 2 + (m >> 66) - shift) % m)
                        if x is None or low + x >= top:
                            break
                        yield f"{low + x}e{q}"
                        low += x + 1
                    low = top

        def bounded_middles():
            # The first 19 digits bracket the midpoint. The remaining
            # 1..64 significant digits fit a binary remainder of that width.
            for places in (5, 6, 24, 53, 61, 93, 94, 95):
                for odd in (2**53 + 1, 2**53 + 3, 2**54 - 1):
                    mid = odd * 5**places
                    for pad in (0, 6, 19, 80):
                        for side in (-1, 0, 1):
                            digits = str(mid * 10**pad + side)
                            yield f"{digits}e-{places + pad}"
                            for cut in (1, 18, 19, 20, len(digits) - 1):
                                if cut < len(digits):
                                    q = len(digits) - cut - places - pad
                                    yield f"{digits[:cut]}.{digits[cut:]}E{q:+d}"
                            yield f"0.000{digits}e{len(digits) + 3 - places - pad}"

        groups = {
            "bounded middles": list(bounded_middles()),
            "closest to a middle": list(closest()),
            "the limits": smallest + largest,
            "written ties": list(written_ties()),
            "subnormal": [repr(v) for v in doubles(1, 1 << 52)] + [f"{r.randrange(1, 10 ** 19)}e-{r.randrange(325, 345)}" for _ in range(6000)],
            "over 19 digits": [digits(r.randrange(20, 60)) + r.choice(["", "." + digits(5), "e-20", "E+200", "e-330"]) for _ in range(9000)]
            + ["0.000" + digits(r.randrange(20, 40)) for _ in range(3000)],
            "any double": [f"{v!r}" for v in doubles(1, 2047 << 52)] + [f"{v:.25e}" for v in doubles(1, 2047 << 52)],
            "19 against 20 digits": [t for _ in range(4000) for t in (lambda d: (d, d + "0", d + "1", d + "9"))(digits(19))],
            "halves": [t for low, high in ((1, 1 << 52), (900 << 52, 1100 << 52)) for v in doubles(low, high)[:400] for t in middle(v, r.choice([0, 3, 800]))],
        }
        for name, tokens in groups.items():
            with self.subTest(name):
                (self.base / "numbers").write_text(",".join(tokens) + ",")
                (self.base / "bits").write_bytes(array("d", map(float, tokens)).tobytes())
                output = self.run_cmd(program, self.base / "numbers", self.base / "bits").stdout.split("\n")
                count, wrong, undecided = map(int, output[-2].split())
                self.assertEqual((count, wrong), (len(tokens), 0), (name, output[:5]))
                # A 19-digit coefficient and the next one are about 2^-62
                # apart, so a middle rarely lies between them by chance.
                if name in ("written ties", "bounded middles"):
                    self.assertEqual(undecided, 0)
                elif name not in ("halves", "the limits", "closest to a middle"):
                    self.assertLess(undecided, count / 100, name)


if __name__ == "__main__":
    unittest.main()
