"""Differential checks for hosted byte operations, including short and tagged inputs."""
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from toolchain import EMULATE, ROOT, X86


PROGRAM = """
import scan

fn parseNumber(data: u8[]) -> u64 {
    answer = scan.unsigned(data, 0, data.len)
    if !answer.ok { return ~0 }
    return answer.value
}
fn findBytes(a: u8[], offset: u64, b: string) -> u64 { return scan.find(a, offset, b) }
fn bytesEqual(a: u8[], b: u8[]) -> bool { return scan.equal(a, b) }
fn stringsEqual(a: string, b: string) -> bool { return a == b }
fn smaller(a: string, b: string) -> bool { return a < b }
fn transfer(mut a: u8[], to: u64, b: u8[], start: u64, n: u64) -> bool {
    return copyBytes(mut a, to, b, start, n)
}

fn probe(data: u8[], expected: bool, at: u64) {
    if scan.utf8(data, 0, data.len) != expected { fail("view at " + text(at)) }
    if scan.utf8(data, 0, data.len + 1) { fail("outside view") }
    if scan.utf8(data, 1, 0) || scan.utf8(data, ~0, ~0) { fail("bad range") }
}

fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    i = 0
    while i < data.len {
        n = data[i] + data[i + 1] * 256
        expected = data[i + 2] == 1
        start = i + 4
        if scan.utf8(data, start, start + n) != expected { fail("range at " + text(i)) }
        probe(view(data, start, n), expected, i)
        i = start + n + 1
    }
    print(i)
}
"""


# Disable every OSXSAVE check, including both sums and the three
# sites that populate the shared byte and decimal reader dispatch.
# Count every dispatch site, including the shared asText file loader.
# Masking only the caller could leave a wide scan enabled in the cache.
UTF8_MASKS = (("avx512bw", "f7 c1 02 00 00 00", 1),
              ("avx2", "81 e3 00 00 01 40", 1),
              ("scalar", "81 e1 00 00 00 18", 7))


GUARD = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
extern uint64_t validate(uint64_t, uint64_t, uint64_t) __asm__("vx_user.scan_utf8");
extern uint64_t parse_number(uint8_t *) __asm__("vx_user.parseNumber");
extern uint64_t find_bytes(uint8_t *, uint64_t, uint8_t *) __asm__("vx_user.findBytes");
extern uint64_t bytes_equal(uint8_t *, uint8_t *) __asm__("vx_user.bytesEqual");
extern uint64_t strings_equal(uint8_t *, uint8_t *) __asm__("vx_user.stringsEqual");
extern uint64_t smaller(uint8_t *, uint8_t *) __asm__("vx_user.smaller");
extern uint64_t transfer(uint8_t *, uint64_t, uint8_t *, uint64_t, uint64_t)
    __asm__("vx_user.transfer");
int main(void) {
    size_t page = sysconf(_SC_PAGESIZE);
    uint8_t *base = mmap(0, page * 3, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(base != MAP_FAILED);
    uint8_t *start = base + page;
    assert(mprotect(start, page, PROT_READ | PROT_WRITE) == 0);
    for (size_t n = 0; n <= 256; n++) {
        for (int end = 0; end < 2; end++) {
            uint8_t *p = start + (end ? page - n : 0);
            // A tagged borrowed view carries its logical length and data pointer.
            uint64_t header[] = {n, (uintptr_t)p};
            uint64_t view = (uintptr_t)&header[1] | (UINT64_C(1) << 63);
            memset(p, 'a', n);
            assert(validate(view, 0, n) == 1);
            assert(validate(view, 0, n + 1) == 0);
            if (n < 64) {
                for (size_t i = 0; i < n; i++) {
                    p[i] = 0x80;
                    assert(validate(view, 0, n) == 0);
                    p[i] = 'a';
                }
            }
            if (n < 4) continue;
            memcpy(p + n - 4, "\xf4\x8f\xbf\xbf", 4);
            assert(validate(view, 0, n) == 1);
            p[n - 1] = 0;
            assert(validate(view, 0, n) == 0);
        }
    }
    // An unaligned length header followed by exactly n readable bytes.
    // Present the page boundary on either side of each comparison.
    uint8_t *b = start + 8;
    for (uint64_t n = 0; n < 260; n++) {
        uint8_t *a = start + page - n;
        memcpy(a - 8, &n, 8);
        memcpy(b - 8, &n, 8);
        // The last digit borders an unreadable page for every length.
        if (n) {
            memset(a, '0', n);
            a[n - 1] = '7';
            assert(parse_number(a) == 7);
            a[n - 1] = ':';
            assert(parse_number(a) == UINT64_MAX);
            memset(a, 'A', n);
        } else {
            assert(parse_number(a) == UINT64_MAX);
        }
        memset(b, 'A', n+1);
        assert(bytes_equal(a, b) && bytes_equal(b, a));
        assert(strings_equal(a, b) && strings_equal(b, a));
        assert(!smaller(a, b) && !smaller(b, a));
        uint64_t next = n + 1;
        memcpy(b - 8, &next, 8);
        assert(smaller(a, b) && !smaller(b, a));
    }
    // Check both directions of overlap, including exact fits next to
    // an inaccessible page, and ensure failures preserve every byte.
    uint64_t len = 34;
    uint8_t *p = start + page - len, expected[34];
    memcpy(p - 8, &len, 8);
    uint64_t offsets[] = {0, 1, 16, 17, 18, 19, 33, 34, 35, UINT64_MAX};
    for (size_t i = 0; i < sizeof(offsets)/sizeof(*offsets); i++) {
        for (size_t j = 0; j < sizeof(offsets)/sizeof(*offsets); j++) {
            for (uint64_t n = 0; n <= 17; n++) {
                uint64_t to = offsets[i], from = offsets[j];
                for (uint64_t k = 0; k < len; k++) expected[k] = p[k] = k + 1;
                int fits = to <= len - n && from <= len - n;
                if (fits) memmove(expected + to, expected + from, n);
                assert(transfer(p, to, p, from, n) == (uint64_t)fits);
                assert(!memcmp(p, expected, len));
            }
        }
    }
    // Place the last legal candidate at the page boundary. All other
    // starts match the endpoints but fail at an interior byte.
    for (uint64_t m = 1; m <= 33; m++) {
        memcpy(b - 8, &m, 8);
        memset(b, 'a', m);
        b[m / 2] = 'b';
        // A borrowed subrange has no inline length header. Border it
        // with an inaccessible page, including empty and too-short views.
        for (uint64_t n = 0; n < m + 68; n++) {
            uint8_t *p = start + page - n;
            uint64_t header[] = {n, (uintptr_t)p};
            uint8_t *view = (uint8_t *)((uintptr_t)&header[1] | (UINT64_C(1) << 63));
            memset(p, 'a', n);
            assert(find_bytes(view, 0, b) == n);
            if (n >= m) {
                memcpy(p + n - m, b, m);
                assert(find_bytes(view, 0, b) == n - m);
                assert(find_bytes(view, n - m + 1, b) == n);
                assert(find_bytes(view, UINT64_MAX, b) == n);
                header[0] = n - 1;
                assert(find_bytes(view, 0, b) == n - 1);
            }
        }
        for (uint64_t n = m; n < m + 132; n++) {
            uint8_t *a = start + page - n;
            memcpy(a - 8, &n, 8);
            memset(a, 'a', n);
            assert(find_bytes(a, 0, b) == n);
            memcpy(a + n - m, b, m);
            assert(find_bytes(a, 0, b) == n - m);
            assert(find_bytes(a, n - m + 1, b) == n);
            assert(find_bytes(a, UINT64_MAX, b) == n);
            if (n >= m + 64) {
                uint64_t lane = (n - m) % 32;
                memset(a, 'z', n);
                memcpy(a + 1 + lane, b, m);
                assert(find_bytes(a, 1, b) == 1 + lane);
                assert(find_bytes(a, 2 + lane, b) == n);
            }
        }
    }
    assert(munmap(base, page * 3) == 0);
}
"""


VARINT_WRITER = """
import scan
fn writeFields(mut data: u8[], i: u64, words: u64[], j: u64) -> u64 {
    at = scan.putVarint(mut data, i+1, words[j+1])
    if at == 0 { return 0 }
    at = scan.putVarint(mut data, at, words[j+2])
    if at == 0 { fail("missing room") }
    return at
}
"""


HEX_PROGRAM = """
import hex
import scan

fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    i = 0
    while i < data.len {
        n = data[i] + data[i+1] * 256
        start = i + 2
        lower = scan.asText(view(data, start+n, 2*n))?
        mixed = scan.asText(view(data, start+3*n, 2*n))?
        out = heap(n)
        if !hex.decode(mixed, mut out) { fail("mixed at " + text(i)) }
        for j in 0..n {
            if out[j] != data[start+j] { fail("decode at " + text(i)) }
        }
        if hex.encode(out) != lower || hex.encode(view(data, start, n)) != lower {
            fail("encode at " + text(i))
        }
        for mut b in out { b = 165 }
        if hex.decode(mixed + "f", mut out) || hex.decode(mixed + "ff", mut out) {
            fail("wrong length")
        }
        for b in out { if b != 165 { fail("length changed output") } }
        if n > 0 {
            bad = scan.asText(view(data, start+5*n, 2*n))?
            if hex.decode(bad, mut out) { fail("accepted at " + text(i)) }
            for b in out { if b != 0 { fail("partial at " + text(i)) } }
        }
        i = start + 7*n
    }
    print(i)
}
"""


def hex_cases():
    rng = random.Random(42)
    # All lengths around vector boundaries and every byte value.
    for n in [*range(260), 4095, 4096, 4097, 4159, 4160, 4161, 65535]:
        raw = bytes(i & 255 for i in range(n))
        yield raw, b"g" + raw.hex().encode()[1:] if n else b""
    # Check every position of the wide pair of loads, including
    # non-ASCII bytes that cannot be accepted by a seven-bit lookup.
    raw = bytes(range(256)) * 16 + b"finish"
    for pos in range(128):
        bad = bytearray(raw.hex(), "ascii")
        bad[128 + pos] = b"/:g@"[pos % 4]
        yield raw, bad
    yield raw, raw.hex().encode()[:-2] + "ó".encode()
    # Invalid digits in both nibbles, across lanes and in the last block.
    raw = bytes(rng.randrange(256) for _ in range(83))
    for pos in range(2 * len(raw)):
        bad = bytearray(raw.hex(), "ascii")
        bad[pos] = rng.choice(b"/:;?@G[`g{")
        yield raw, bad
    for ch in range(1, 128):
        if chr(ch) not in "0123456789ABCDEFabcdef":
            bad = bytearray(raw.hex(), "ascii")
            bad[rng.randrange(len(bad))] = ch
            yield raw, bad
    yield raw, raw.hex().encode()[:-2] + "é".encode()


def cases():
    for length in [*range(64), 64, 65, 95, 127, 128, 129, 191, 192, 257]:
        for i in range(length):
            yield b"x" * i + b"\x80" + b"x" * (length - i - 1)
    for text in ("a" * 27 + "é🌙世界" + "b" * 32, "𝄞" * 16):
        for i in range(65):
            yield text.encode()[:i]
    for n in range(260):
        yield bytes(n)
        yield b"x" * n + b"\xe2\x82"
        yield b"x" * n + b"\xf0\x90\x80\x80"
    # Valid limits, overlong encodings, surrogates, and out-of-range scalars
    # at every position around each 16-, 32- and 64-byte boundary.
    for cut in (0, 16, 32, 64, 128, 192, 256):
        for i in range(max(0, cut - 4), cut + 2):
            for seq in ("80", "c0 80", "c1 81", "c2 80", "df bf", "e0 9f bf",
                        "e0 a0 80", "ed 9f bf", "ed a0 80", "ef bf bf", "f0 8f bf bf",
                        "f0 90 80 80", "f4 8f bf bf", "f4 90 80 80", "f5 80 80 80",
                        "ff", "c3 00", "e1 80", "f1 81 82"):
                yield b"a" * i + bytes.fromhex(seq) + b"b" * 70
    # Exercise every preceding byte at the two lead-length thresholds
    # and every lookup index across both sides of a block boundary.
    for value in range(256):
        for count in range(4):
            yield b"A" * 63 + bytes((value,)) + b"\x80" * count + b"B" * 70
    rng = random.Random(27)
    for _ in range(500):
        raw = bytearray("".join(rng.choices("Aé京🚢\0", k=rng.randrange(16, 500))), "utf8")
        yield bytes(raw)
        raw[rng.randrange(len(raw))] = rng.randrange(256)
        yield bytes(raw)


class Scan(unittest.TestCase):
    def test_long_word_boundaries(self):
        rng = random.Random(513)
        data = bytearray()
        for i in range(-1, 65):
            part = bytes(rng.choices(b"abc \t\n\v\f\r\x08\x0e", k=127))
            raw = (part * 520)[:65536+i]
            if i == 0:
                raw = b"a " * 32768
            if i == 1:
                raw = ("京" * 21845).encode() + b"ab"
            data.extend(len(raw).to_bytes(8, "little"))
            data.extend(len(raw.split()).to_bytes(8, "little"))
            data.extend(raw)
        self.compare("""
import scan
fn main() {
    input = readBlob(arg(1))?
    i = 0
    while i < input.len {
        n = scan.little64(input, i)
        expected = scan.little64(input, i+8)
        s = scan.asText(view(input, i+16, n))?
        if scan.words(s) != expected { fail("word count at " + text(i)) }
        i = i+16+n
    }
    print(i)
}
""", data, ("62 f3 65 48 3e d2 02", "c4 e1 f4 45 ca"), (("sse2", "f7 c1 00 00 80 00", 1),))

    def test_string_and_byte_comparisons(self):
        data = bytearray()

        def append(a, b):
            data.extend(bytes((len(a), len(b), a == b, a < b, b < a)) + a + b)

        for n in range(130):
            prefix = b'x' * n
            append(prefix, prefix)
            append(prefix + b'!', prefix)
            append(prefix + b'z', prefix + b'a!')
            append(prefix + '雪'.encode(), prefix + '水'.encode())
        for size in (7, 8, 9, 15, 16, 17, 63, 64, 65, 127, 128, 129, 199):
            for i in range(size):
                a = b'a' * size
                b = a[:i] + b'b' + b'!' * (size - i - 1)
                append(a, b)
                append(b, a)
        self.compare("""
import scan
fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    i = 0
    while i < data.len {
        m = data[i]
        n = data[i+1]
        same = data[i+2] == 1
        left = scan.asText(view(data, i+5, m))?
        right = scan.asText(view(data, i+5+m, n))?
        if (left == right) != same || (left < right) != (data[i+3] == 1) ||
           (right < left) != (data[i+4] == 1) { fail("string at " + text(i)) }
        a = scan.asBytes(left)?
        b = scan.asBytes(right)?
        if scan.equal(a, b) != same || scan.equal(view(a, 0, m), b) != same {
            fail("bytes at " + text(i))
        }
        i = i+5+m+n
    }
    print(i)
}
""", data, (
            "48 0f bc c0 48 c1 e8 03",  # first unequal byte in a word
            "66 0f db c2 66 0f db cb",  # AND four SSE2 masks
            "c4 e2 7d 17 c0",  # vptest ymm0,ymm0
        ), (("sse2", "81 e1 00 00 00 18", 4),))

    def test_word_boundaries(self):
        data = bytearray()

        def append(raw):
            data.extend(bytes((len(raw), len(raw.split()))) + raw)

        append(b"")
        for value in range(1, 128):
            c = bytes([value])
            append(c)
            append(c + b"a" + c + c + b"b" + c)
        append("A\u00a0B\u2003C É 京🚢".encode())
        rng = random.Random(4321)
        for size in range(256):
            append(bytes(rng.choices(b"aAB !\t\n\v\f\r\x08\x0e", k=size)))
        self.compare("""
import scan
fn main() {
    input = readBlob(arg(1))?
    i = 0
    while i < input.len {
        n = input[i]
        expected = input[i + 1]
        s = scan.asText(view(input, i + 2, n))?
        if scan.words(s) != expected { fail("word count at " + text(i)) }
        i = i + 2 + n
    }
    print(i)
}
""", data, (), ())

    def test_signed_prefix_and_unsigned_span(self):
        import re

        data = bytearray()

        def append(raw):
            match = re.match(rb"[+-]?[0-9]+", raw)
            signed = int(match[0]) if match else 0
            valid = match is not None and -(1 << 63) <= signed < 1 << 63
            end = match.end() if valid else 0
            ok = raw.isdigit() and int(raw) < 1 << 64
            data.extend((len(raw), end, ok))
            data.extend((signed if valid else 0).to_bytes(8, "little", signed=True))
            data.extend((int(raw) if ok else 0).to_bytes(8, "little"))
            data.extend(b"at:" + raw)

        for raw in (b"", b"+", b"-", b" +6", b"--5", b"+-3", b"8/", b"9:", b"0.2", b"1e5"):
            append(raw)
        # Terminate in every lane of either packed group. Bytes after the
        # first delimiter may look like digits or borrow into later lanes.
        for n in range(10):
            for sign in (b"", b"+", b"-"):
                for tail in (b"", b"/987", b":123", b"\n999", "雪9".encode()):
                    append(sign + b"903516284"[:n] + tail)
        for limit in (0, 10, 10**8, 1 << 32, 10**18, 1 << 63, 1 << 64):
            for delta in range(-3, 4):
                digits = str(max(0, limit + delta)).encode()
                for sign in (b"", b"+", b"-"):
                    for zeros in (b"", b"0" * 75):
                        append(sign + zeros + digits)
                        append(sign + zeros + digits + b".5")
        self.compare("""
import scan
fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    i = 0
    while i < data.len {
        n = data[i]
        end = data[i + 1]
        ok = data[i + 2] != 0
        start = i + 19
        s = scan.asText(view(data, start, n + 3))?
        value = scan.integer(s, 3)
        if value.end != 3 + end || u64(value.value) != scan.little64(data, i + 3) {
            fail("signed prefix at " + text(i))
        }
        span = scan.unsigned(view(data, start + 3, n), 0, n)
        if span.ok != ok || span.value != scan.little64(data, i + 11) {
            fail("unsigned span at " + text(i))
        }
        i = start + 3 + n
    }
    missing = scan.integer("1", ~0)
    if missing.end != ~0 || missing.value != 0 { fail("invalid start") }
    past = scan.unsigned(data, 0, data.len + 1)
    if past.ok { fail("invalid stop") }
    print(i)
}
""", data, ("89 c2 0f b6 c2 49 ff c2 eb", "80 3c 33 2d 75 03 48 f7 d8"), ())

    def test_unsigned_packed_digits(self):
        data = bytearray()

        def append(raw):
            ok = raw.isdigit() and int(raw) < 1 << 64
            data.extend((len(raw), ok))
            data.extend((int(raw) if ok else 0).to_bytes(8, "little"))
            data.extend(raw)

        rng = random.Random(613)
        for width in range(24):
            for _ in range(16):
                append(bytes(rng.choices(b"0123456789", k=width)))
            # Every possible position in the overlapping loads and the
            # checked suffix must reject malformed decimal input.
            for index in range(width):
                for invalid in (0, 47, 58, 127, 128, 255):
                    append(b"1" * index + bytes([invalid]) + b"9" * (width - index - 1))
        for limit in (1 << 63, 1 << 64):
            for offset in range(-2, 3):
                append(str(limit + offset).encode())
        append(b"0" * 170 + b"1234567890123456")
        self.compare("""
import scan
fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    i = 0
    while i < data.len {
        end = i + 10 + data[i]
        answer = scan.unsigned(data, i + 10, end)
        if answer.ok != (data[i+1] != 0) || answer.value != scan.little64(data, i + 2) {
            fail("packed decimal at " + text(i))
        }
        i = end
    }
    print(i)
}
""", data, (
            "62 f1 7d a9 fc 44 3b ff",  # masked load and remove ASCII bias
            "c4 c2 7d 04 42 40",  # vpmaddubsw -> digit pairs
            "66 0f f2 c1 66 0f 62 c2",  # 4..7 digits, shift then combine dwords
            "66 0f f3 c1 66 0f 6c c2",  # 8..16 digits, shift then combine qwords
            "66 0f 6b c0 66 0f f5 05",  # packssdw / pmaddwd [rip+weights]
        ), (("sse2", "81 e1 00 00 00 18", 4),))

    def test_varint_boundaries_and_partial_writes(self):
        data = bytearray()
        rng = random.Random(487)
        values = [0, 1, (1 << 64) - 1]
        for bits in range(1, 64):
            values.extend(((1 << bits) - 1, 1 << bits, (1 << bits) + 1))
        values.extend(rng.getrandbits(rng.randrange(1, 65)) for _ in range(500))
        for value in values:
            data.extend(value.to_bytes(8, "little"))
            width = max(1, (value.bit_length() + 6) // 7)
            data.append(width)
            for i in range(width):
                data.append(((value >> (7 * i)) & 127) | (128 if i + 1 < width else 0))
        self.compare("""
import scan

fn writePair(mut data: u8[], start: u64, x: u64, y: u64) -> u64 {
    at = scan.putVarint(mut data, start, x)
    if at == 0 { return 0 }
    at = scan.putVarint(mut data, at, y)
    if at == 0 { return 0 }
    return at
}
fn readPair(data: u8[], start: u64, stop: u64, x: u64, y: u64) -> u64 {
    first = scan.varint(data, start, stop)
    if first.end == 0 { return 0 }
    second = scan.varint(data, first.end, stop)
    if second.end == 0 { return 0 }
    if first.value != x || second.value != y { fail("pair values") }
    return second.end
}

fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    i = 0
    while i < data.len {
        value = scan.little64(data, i)
        n = data[i + 8]
        start = i + 9
        pair = scan.varint(view(data, start, n), 0, n)
        if pair.end != n || pair.value != value { fail("round trip") }
        wide = scan.varint(data, start, data.len)
        if wide.end != start + n || wide.value != value { fail("lookahead") }
        dstPair = heap(40)
        off = i & 15
        endPair = writePair(mut dstPair, off, value, 300)
        if endPair != off + n + 2 { fail("pair length") }
        if readPair(dstPair, off, dstPair.len, value, 300) != endPair { fail("pair end") }
        if readPair(dstPair, off, endPair-1, value, 300) != 0 { fail("second truncated") }
        if readPair(dstPair, off, off+n-1, value, 300) != 0 { fail("first truncated") }
        if writePair(mut dstPair, 39, 1, value) != 0 { fail("second short write") }
        if writePair(mut dstPair, ~0, value, 1) != 0 { fail("first short write") }
        for space in 0..12 {
            dst = heap(space + 1)
            for mut x in dst { x = 85 }
            end = scan.putVarint(mut dst, 1, value)
            if space < n {
                if end != 0 { fail("short buffer") }
            } else if end != 1 + n { fail("wrong length") }
            for j in 0..dst.len {
                expected = 85
                if end != 0 && j > 0 && j < end { expected = data[start + j - 1] }
                if dst[j] != expected { fail("unexpected write") }
            }
        }
        for stop in 0..n {
            short = scan.varint(data, start, start + stop)
            if short.end != 0 || short.value != 0 { fail("truncated") }
        }
        i = start + n
    }
    bad = [128,128,128,128,128,128,128,128,128,2,0]
    overflow = scan.varint(bad, 0, bad.len)
    if overflow.end != 0 || overflow.value != 0 { fail("overflow") }
    bad[9] = 0
    padded = scan.varint(bad, 0, bad.len)
    if padded.end != 10 || padded.value != 0 { fail("padded zero") }
    if scan.putVarint(mut bad, ~0, 17) != 0 { fail("offset overflow") }
    for k in 0..10 {
        invalid = scan.varint(data, k, data.len + 1)
        if invalid.end != 0 || invalid.value != 0 { fail("invalid stop") }
        reversed = scan.varint(data, ~k, k)
        if reversed.end != 0 || reversed.value != 0 { fail("invalid start") }
    }
    print(i)
}
""", data, (
            "49 89 5e f0 49 89 76 e0",  # forward the previous end to a second call
            "c4 c2 fa f5 da",  # pext rbx,rax,r10
            "c4 e2 c3 f5 c2",  # pdep rax,rdi,rdx
            "c4 e2 f0 f5 d2 48 09 d0",  # continuation bits below the highest payload bit
            "62 f1 7f 09 7f 04 33",  # masked store
        ), (("bmi2", "81 e3 00 00 01 c0", 3), ("no-bmi1", "f7 c3 08 00 00 00", 3),
            ("scalar", "f7 c3 00 01 00 00", 3)))

    def test_varint_staging_and_unpacked_fields(self):
        # Exercise both forms of the caller's success check. The array
        # and destination indices wrap independently before their checks.
        self.compare(VARINT_WRITER + """
fn readFields(data: u8[], i: u64, stop: u64, words: u64[]) -> u64 {
    p = scan.varint(data, i+1, stop)
    if p.end == 0 { return 0 }
    q = scan.varint(data, p.end, stop)
    if q.end == 0 { return 0 }
    value = q.value
    at = q.end
    if p.value != words[0] || value != words[1] { fail("incorrect field") }
    return at
}
fn copyAt(mut dst: u8[], to: u64, src: u8[], start: u64, n: u64) -> bool {
    return copyBytes(mut dst, to, src, start, n)
}
fn main() {
    data = heap(40)
    out = heap(40)
    words = array(2)
    for bits in 0..65 {
        words[0] = (1 << bits) - 1
        if bits == 64 { words[0] = ~0 }
        words[1] = ~words[0]
        i = (bits & 7) - 1
        end = writeFields(mut data, i, words, ~0)
        if end == 0 || readFields(data, i, data.len, words) != end { fail("wide group") }
        if readFields(data, i, end, words) != end { fail("exact tail") }
        if readFields(data, i, end-1, words) != 0 { fail("truncated tail") }
        if writeFields(mut data, 39, words, ~0) != 0 { fail("past end") }
        if !copyAt(mut out, 1, data, i+1, end-i-1) { fail("valid copy") }
        if copyAt(mut out, 39, data, 0, 2) { fail("invalid copy") }
        if readFields(out, 0, out.len, words) != end-i { fail("copied fields") }
    }
    print(0)
}
""", b"", (
            "48 3b 7a f8 72 09",  # indexed source bounds check
            "49 89 7e d0",  # third copy argument stored below SP
        ), (("bmi2", "81 e3 00 00 01 c0", 3), ("scalar", "f7 c3 00 01 00 00", 3)))

    def test_varint_group_boundaries(self):
        # The four lengths are independent. Compare every value and end
        # against a scalar encoder, including padding and 9/10-byte inputs.
        corpus = bytearray()
        rng = random.Random(193)
        for widths in ([1] * 4, [8] * 4, [9, 8, 3, 10], [10, 10, 10, 10],
                       *([rng.randint(1, 8) for _ in range(4)] for _ in range(384))):
            fields = bytearray()
            for width in widths:
                value = rng.getrandbits(min(64, width * 7))
                corpus.extend(value.to_bytes(8, "little"))
                for j in range(width):
                    fields.append(((value >> (j * 7)) & 127) | (128 if j + 1 < width else 0))
                corpus.append(len(fields))
            corpus.extend(fields.ljust(40, b"\x80"))
        self.compare("""
import scan
fn finalPair(data: u8[], start: u64, stop: u64, last: u64, end: u64) -> bool {
    a = scan.varint(data, start, stop)
    if a.end == 0 { return false }
    b = scan.varint(data, a.end, stop)
    if b.end == 0 { return false }
    c = scan.varint(data, b.end, stop)
    if c.end == 0 { return false }
    d = scan.varint(data, c.end, stop)
    if d.end == 0 { return false }
    value = d.value
    next = d.end
    return value == last && next == end
}
fn check(data: u8[], start: u64, stop: u64, values: u64[], ends: u64[]) -> u64 {
    a = scan.varint(data, start, stop)
    if a.end == 0 { return 1 }
    b = scan.varint(data, a.end, stop)
    if b.end == 0 { return 2 }
    c = scan.varint(data, b.end, stop)
    if c.end == 0 { return 3 }
    d = scan.varint(data, c.end, stop)
    if d.end == 0 { return 4 }
    if a.value != values[0] || a.end != ends[0] || b.value != values[1] || b.end != ends[1] ||
       c.value != values[2] || c.end != ends[2] || d.value != values[3] || d.end != ends[3] {
        fail("wrong varint or cursor")
    }
    return 0
}
fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    values = array(4)
    ends = array(4)
    for i in 0..data.len/76 {
        start = i*76 + 36
        for j in 0..4 {
            pos = i*76 + j*9
            value = 0
            for b in 0..8 { value = value | (data[pos+b] << (b*8)) }
            values[j] = value
            ends[j] = start + data[pos+8]
        }
        if !finalPair(data, start, start+40, values[3], ends[3]) { fail("fourth field") }
        if finalPair(data, start, ends[3]-1, values[3], ends[3]) { fail("incomplete field") }
        if check(data, start, start+40, values, ends) != 0 { fail("full") }
        if check(data, start, ends[3], values, ends) != 0 { fail("short tail") }
        if check(data, start, data.len+1, values, ends) != 1 { fail("invalid stop") }
        for j in 0..4 {
            if check(data, start, ends[j]-1, values, ends) != j+1 { fail("truncated") }
        }
        for j in 0..4 {
            pos = start
            if j != 0 { pos = ends[j-1] }
            for k in pos..start+40 { data[k] = 128 }
            if check(data, start, start+40, values, ends) != j+1 { fail("no terminator") }
            for k in pos..start+40 { data[k] = input[k] }
        }
    }
    print(data.len)
}
""", corpus, ("62 f2 7d a9 63 c9", "8d 04 c5 08 08 08 08"), (("no-vbmi2", "81 e1 40 00 00 00", 2),
                                       ("scalar", "f7 c3 00 01 00 00", 2)))

    def test_varint_invalid_source_index(self):
        # Both stack pushes must be in place when falling back from
        # either indexed load to the ordinary bounds diagnostic.
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source, app = folder / "main.vel", folder / "app"
            source.write_text(VARINT_WRITER + """
fn main() {
    data = heap(32)
    words = array(2)
    input = arg(1)
    print(writeFields(mut data, 0, words, input.len))
}
""")
            subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", app],
                           cwd=ROOT, timeout=90, check=True)
            runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []
            for arg, index in [("", 2), ("xx", 3)]:
                p = subprocess.run([*runner, app, arg], capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 70)
                self.assertIn(f"index {index}, length 2".encode(), p.stderr)

    def test_hex_mapped_decode(self):
        # Recycle dirty output between successful calls, odd lengths,
        # size mismatches and invalid final digits. Both vector and
        # managed decoders must initialize the entire visible buffer.
        self.compare("""
import hex

fn check(s: string, n: u64, ok: bool) {
    dst = heap(n)
    if hex.decode(s, mut dst) != ok { fail("unexpected decode status") }
    total = 0
    for b in dst { total = total + b }
    if ok {
        if total != 234 || dst[0] != 217 || dst[n-1] != 17 { fail("decoded bytes") }
    } else if total != 0 { fail("uninitialized output") }
}

fn main() {
    n = 1048591
    raw = heap(n)
    raw[0] = 217
    raw[n-1] = 17
    encoded = hex.encode(raw)
    odd = slice(encoded, 0, encoded.len-1)?
    bad = odd + "G"
    for i in 0..3 {
        check(encoded, n, true)
        check(odd, n, false)
        check(encoded, n, true)
        check(encoded, n-1, false)
        check(encoded, n, true)
        check(bad, n, false)
    }
    print(0)
}
""", b"", ("48 8d 04 1b 49 3b 42 f8",),
                     (("scalar", "81 e1 00 00 00 18", 5),))

    def test_borrowed_byte_reduction(self):
        self.compare("""
fn fold(data: u8[], seed: u64) -> u64 {
    v = seed
    for b in data { v = (v ^ b) * 4294967327 }
    return v
}
fn subtract(data: u8[], seed: u64) -> u64 {
    v = seed
    for b in data { v = v - b }
    return v
}
fn check(data: u8[], seed: u64) {
    a = seed
    b = seed
    for i in 0..data.len {
        a = (a ^ data[i]) * 4294967327
        b = b - data[i]
    }
    if a != fold(data, seed) || b != subtract(data, seed) { fail("incorrect byte reduction") }
}
fn main() {
    input = readBlob(arg(1))?
    data = heap(input.len)
    if !copyBytes(mut data, 0, input, 0, input.len) { fail("copy") }
    check(data, 0)
    for n in 0..data.len+1 {
        check(view(data, data.len-n, n), ~n)
    }
    print(data.len)
}
""", bytes(range(256)) * 2, ("41 0f b6 14 1a 49 31 d3 4c 0f af de", "41 0f b6 14 1a 49 29 d3"), ())

    def test_strided_fold(self):
        self.compare("""
fn main() {
    s = "0123456789abcdef"
    for i in 0..10 { s = s + s }
    for start in 0..52 {
        reference = ~start
        for j in start..s.len {
            if (j-start)%13 == 0 { reference = (reference ^ s[j]) * 4294967327 }
        }
        v = ~start
        i = start
        while i < s.len {
            v = (v ^ s[i]) * 4294967327
            i = i + 13
        }
        if v != reference { fail("stride") }
    }
    print(0)
}
""", b"", ("41 0f b6 14 02 49 31 d3 4c 0f af db",), ())

    def test_byte_sum_dispatch_and_tails(self):
        self.compare("""
fn fold(data: u8[], seed: u64) -> u64 {
    total = seed
    for b in data { total = total + b }
    return total
}
fn main() {
    data = heap(4497)
    for i in 0..data.len { data[i] = 255 }
    for i in 0..3 {
        for n in 4094..4226 {
            if fold(view(data, i, n), ~n) != ~n + 255*n { fail("byte sum") }
        }
    }
    print(0)
}
""", b"", ("c5 fd f6 57 20 c5 f5 d4 ca",),
                     (("sse2", "81 e1 00 00 00 18", 3),))

    def test_hex_mapped_results(self):
        # Vary lengths within a single physical extent. Preserve one
        # encoded string while the other allocations become collectible.
        self.compare("""
import hex
fn main() {
    raw = heap(1081344)
    raw[1] = 171
    raw[raw.len - 1] = 253
    saved = hex.encode(view(raw, 1, raw.len - 1))
    for i in 0..8 {
        n = raw.len - 1 - i
        raw[1] = 16 + i
        raw[n] = 192 + i
        current = hex.encode(view(raw, 1, n))
        if current.len != 2*n || current[0] != '1' || current[1] != '0'+i ||
           current[2*n-2] != 'c' || current[2*n-1] != '0'+i { fail("new result") }
    }
    if saved[0] != 'a' || saved[1] != 'b' || saved[saved.len-2] != 'f' ||
       saved[saved.len-1] != 'd' { fail("live result") }
    print(0)
}
""", b"", (), ())

    def test_hex(self):
        data = bytearray()
        for raw, bad in hex_cases():
            lower = raw.hex().encode()
            mixed = bytearray(lower)
            mixed[::3] = mixed[::3].upper()
            data.extend(len(raw).to_bytes(2, "little") + raw + lower + mixed + bad)
        self.compare(HEX_PROGRAM, data, (
            "c4 e3 fd 00 04 06 d8",  # vpermq encode
            "62 f2 7d 48 30 54 06 01",  # vpmovzxbw second encode block
            "c4 c2 75 04 d3",        # vpmaddubsw decode
            "62 d2 3d 48 75 c1",     # vpermi2b digit lookup
            "62 f2 1d 48 7d d3",     # vpermt2b low-byte packing
        ), (("avx512bw", "f7 c1 02 00 00 00", 1),
            ("avx2", "81 e1 00 00 01 c0", 4),
            ("scalar", "81 e1 00 00 00 18", 5)))

    def test_utf8(self):
        data = bytearray()
        for raw in cases():
            try:
                raw.decode("utf8")
                valid = True
            except UnicodeDecodeError:
                valid = False
            # Invalid guards must stay outside the validated range.
            data.extend(len(raw).to_bytes(2, "little") + bytes((valid, 255)) + raw + b"\xff")
        self.compare(PROGRAM, data, (
            "41 0f b6 87 1c 02 00 00 85 c0 0f 85",  # cached UTF-8 level
            "41 88 87 1c 02 00 00",  # store the selected level
            "f3 0f 6f 4a e0 66 0f eb c1",  # last two blocks of short ASCII
            "c4 c1 7d eb 43 20",  # both halves of the final 64-byte range
            "c4 e2 35 00 c9",     # vpshufb ymm
            "62 f2 35 48 00 c9",  # vpshufb zmm
            "62 d2 75 48 8d c9",  # vpermb zmm (VBMI)
            "62 f3 75 48 25 fa f6",  # vpternlogd error accumulation
        ), UTF8_MASKS, faults=(("0f b7 08 66 0b 4a fe f7 c1 80 80", 0x00),
                               ("66 0f eb c1 66 0f d7 c0", 0xc1)))

    @unittest.skipUnless(X86 and shutil.which("cc"), "native x86-64 bridge")
    def test_scan_guard_pages(self):
        # Export the real hosted entry, including its feature dispatch.
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source, app, obj, host = (folder / f for f in ("main.vel", "app", "scan.o", "guard"))
            source.write_text(PROGRAM)
            subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", app],
                           cwd=ROOT, timeout=90, check=True)
            subprocess.run([sys.executable, "-B", ROOT / "tools/linux/bridge.py",
                            app, obj, "--export", "scan_utf8:uuu", "--export", "parseNumber:u",
                            "--export", "bytesEqual:uu", "--export", "findBytes:uuu",
                            "--export", "stringsEqual:uu", "--export", "smaller:uu",
                            "--export", "transfer:uuuuu"], check=True, timeout=30)
            subprocess.run(["cc", "-O2", obj, "-Xlinker", "-T", "-Xlinker", str(obj) + ".ld",
                            "-x", "c", "-", "-o", host], input=GUARD, text=True, timeout=30, check=True)
            code = host.read_bytes()
            self.assertIn(bytes.fromhex("62 d2 75 48 8d c9"), code)
            # Three-byte needles check just the middle byte after both endpoints.
            self.assertIn(bytes.fromhex("8a 47 01 38 44 33 01 75"), code)
            # Resolve the view before the vector scan, after the fallback checks.
            self.assertIn(bytes.fromhex("48 0f ba f3 3f 4c 8b 43 f8 73 03 48 8b 1b"), code)
            subprocess.run([host], timeout=10, check=True)
            for limited in self.fallbacks(folder, code, UTF8_MASKS):
                subprocess.run([limited], timeout=10, check=True)

    def fallbacks(self, folder, code, masks):
        # Mask feature bits in temporary copies. Never enable an
        # instruction set unsupported by the actual CPU or OS.
        for name, mask, count in masks:
            check = bytes.fromhex(mask)
            self.assertEqual(code.count(check), count)
            limited = folder / name
            limited.write_bytes(code.replace(check, check[:2] + bytes(4)))
            limited.chmod(0o700)
            yield limited

    def compare(self, program, data, instructions, masks, faults=()):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "main.vel"
            source.write_text(program)
            app = folder / "app"
            subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", app],
                           cwd=ROOT, timeout=90, check=True)
            corpus = folder / "corpus"
            corpus.write_bytes(data)
            runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []

            def run(binary):
                p = subprocess.run([*runner, binary, corpus], capture_output=True, timeout=30)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stdout, f"{len(data)}\n".encode())

            run(app)
            if X86:
                code = app.read_bytes()
                for instruction in instructions:
                    self.assertIn(bytes.fromhex(instruction), code)
                for limited in self.fallbacks(folder, code, masks):
                    run(limited)
                # The short-range corpus must catch a non-ASCII byte that
                # bypasses the decoder in either the byte or vector path.
                for signature, replacement in faults:
                    check = bytes.fromhex(signature)
                    self.assertEqual(code.count(check), 1)
                    fault = folder / "fault"
                    fault.write_bytes(code.replace(check, check[:-1] + bytes([replacement])))
                    fault.chmod(0o700)
                    result = subprocess.run([fault, corpus], capture_output=True, timeout=30)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(b"range at ", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
