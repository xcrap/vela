"""Check the Apple Silicon number kernels against Python and portable Vela.

number.s is assembled on its own, so the tests can place text and results
directly against inaccessible pages. Python's float() and exact fractions
supply the expected bits. A Vela program then compares the linked kernels
with a copy of their portable bodies, including calls out of contract.

Set VELA_NUMBER_VALUES to change how many random values the batch reads.
"""
from array import array
import ctypes
from fractions import Fraction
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
MASK = (1 << 64) - 1
DELEGATED = (MASK, MASK - 1)

# The fallback labels return a marker, so a test sees each delegated call.
ENTRIES = """
.text
.p2align 2
.Njson_portableBinary_body:
.Njson_portableNumberRows_body:
    mov x0, #-1
    mov x1, #-2
    ret
.globl _binary
_binary:
    b .Njson_portableBinary
.globl _rows
_rows:
    b .Njson_portableNumberRows
.globl _table
_table:
    adrp x0, .Njson_number_table
    add x0, x0, :lo12:.Njson_number_table
    ret
"""
KEPT = [f"x{i}" for i in range(19, 29)] + [f"d{i}" for i in range(8, 16)]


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


DRIVER = r"""
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef struct { uint64_t value, end; } Scanned;
extern Scanned binary(const char *s, uint64_t start);
extern Scanned rows(const char *s, uint64_t start, uint64_t *values);
extern const void *table(void);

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


def plain(n, places):
    text = str(n).rjust(places + 1, "0")
    return (text[:-places] + "." + text[-places:] if places else text).encode()


@unittest.skipUnless(NATIVE, "the number kernels need Apple Silicon")
class Kernels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        base = Path(work.name)
        source = "\n".join((KERNELS / name).read_text() for name in ("macros.s", "number.s")) + ENTRIES + checked()
        (base / "kernels.s").write_text("\n".join(apple(source)) + "\n")
        (base / "driver.c").write_text(DRIVER)
        subprocess.run(["clang", "-O2", "-dynamiclib", "driver.c", "kernels.s", "-o", "kernels.dylib"], cwd=base, check=True)
        cls.lib = ctypes.CDLL(str(base / "kernels.dylib"))
        cls.lib.stream.restype = cls.lib.rowStream.restype = ctypes.c_long
        cls.lib.table.restype = ctypes.c_void_p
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

    def digits(self, n):
        return "".join(self.random.choice("0123456789") for _ in range(n)).encode()

    def test_table(self):
        raw = ctypes.string_at(self.lib.table(), 308)
        self.assertEqual(raw[:64], struct.pack("<16B8H4I4I", *[1 << i % 8 for i in range(16)], *[10 * 256 + 1] * 8,
                                               *[100 * 65536 + 1] * 4, *[10 ** 4] * 4))
        powers = struct.unpack("<23d", raw[64:248])
        self.assertEqual([Fraction(p) for p in powers], [Fraction(10) ** k for k in range(23)])
        self.assertEqual(struct.unpack("<52b", raw[256:]), tuple(range(-32, 20)))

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


if __name__ == "__main__":
    unittest.main()
