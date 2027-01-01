"""Module drivers for fuzz.py. Each compares a Vela program with Python.

A driver names the functions it needs, so it starts once they are merged. Its
Vela program reads a job file with one request per line and prints one line per
answer. Requests carry bytes as hex, decoded here without the hex module."""
import os
from pathlib import Path
import re
import shutil
import zlib

import hostile

COMMON = """
fn jobDigit(c: u64) -> u64 {
    if c >= 'a' { return c - 'a' + 10 }
    return c - '0'
}
fn jobBytes(s: string, from: u64, to: u64) -> u8[] {
    data = heap((to - from) / 2)
    for i in 0..data.len { data[i] = jobDigit(s[from + 2 * i]) * 16 + jobDigit(s[from + 2 * i + 1]) }
    return move data
}
fn jobNumber(s: string, from: u64, to: u64) -> u64 {
    n = 0
    for i in from..to { n = n * 10 + (s[i] - '0') }
    return n
}
fn jobEnd(s: string, from: u64, stop: u64) -> u64 {
    i = from
    while i < s.len && s[i] != stop { i = i + 1 }
    return i
}
fn jobSum(data: u8[]) -> string {
    h = 14695981039346656037
    for c in data { h = (h ^ c) * 1099511628211 }
    return text(data.len) + ":" + text(h)
}
fn jobBlob(data: u8[]) -> Blob {
    copy = heap(data.len)
    for i in 0..data.len { copy[i] = data[i] }
    return freeze(copy)
}
fn jobSumVector(data: byteVector) -> string {
    h = 14695981039346656037
    for c in data { h = (h ^ c) * 1099511628211 }
    return text(data.len) + ":" + text(h)
}
fn main() {
    s = readFile(arg(1))?
    at = 0
    while at < s.len {
        end = jobEnd(s, at, '\\n')
        a = jobEnd(s, at, ' ')
        b = jobEnd(s, a + 1, ' ')
        c = jobEnd(s, b + 1, ' ')
        data = jobBytes(s, a + 1, b)
        other = jobBytes(s, b + 1, c)
        number = jobNumber(s, c + 1, end)
        answer(s[at], data, other, number)
        at = end + 1
    }
}
"""


def total(data):
    h = 14695981039346656037
    for c in data:
        h = ((h ^ c) * 1099511628211) % hostile.WORD
    return f"{len(data)}:{h}"


def some_bytes(rng, limit=400):
    """Lengths around vector boundaries, over alphabets that repeat and collide."""
    size = rng.choice((0, 1, 7, 8, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128, 129)) if rng.random() < .4 else rng.randrange(limit)
    letters = rng.choice((b"a", b"ab", b"abc\n", b"\n", bytes(range(256)), "añ€😀\n".encode(), b"0123456789", b"\x00\xff\x80"))
    return bytes(rng.choice(letters) for _ in range(size))


def long_bytes(rng):
    """At least 64 KiB that repeat, and then an end found nowhere else."""
    unit = some_bytes(rng, 300) or b"x"
    size = rng.choice((65535, 65536, 65537, 100001, 140000))
    return (unit * (size // len(unit) + 1))[:size] + some_bytes(rng, 60)


class Driver:
    """want may be a value to compare with the printed line or a function that
    judges the line."""
    name, needs, source, jobs = "", (), "", 300
    sweep = ()  # requests that every run makes once, before the random ones

    def start(self, root, work):
        from fuzz import build
        path = work / f"{self.name}_driver.vel"
        path.write_text(self.source + COMMON)
        build(root, path, work / f"{self.name}_driver")
        self.program = work / f"{self.name}_driver"

    def batch(self, rng, work):
        """(answers checked, list of disagreements)"""
        from fuzz import run
        self.sweep, jobs = (), list(self.sweep) or [self.job(rng) for _ in range(self.jobs)]
        path = Path(work) / f"{self.name}.jobs"
        path.write_text("".join(f"{op} {a.hex()} {b.hex()} {n}\n" for op, a, b, n, _ in jobs))
        got = run([self.program, path], work, 30)
        if got is None or got[0]:
            return 0, [f"the program failed: {got}"]
        lines = got[1].decode().split("\n")
        wrong = [f"{op} {a.hex()[:2000]} {b.hex()} {n}: {line[:300]}, expected {'another answer' if callable(want) else want}"
                 for (op, a, b, n, want), line in zip(jobs, lines)
                 if not (want(line) if callable(want) else line == str(want))]
        if len(lines) != len(jobs) + 1:
            wrong.append(f"{len(lines) - 1} answers for {len(jobs)} requests")
        return len(jobs), wrong


class Scan(Driver):
    name, needs = "scan", ("scan.find", "scan.lineLengths", "scan.utf8", "scan.equal", "scan.words", "scan.unsigned")
    source = """import scan
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    if op == 'f' {
        needle = scan.asText(other)
        print(scan.find(data, number, needle.value))
    } else if op == 'l' {
        out = text(number)
        lengths = scan.lineLengths(data)
        for n in lengths { out = out + "," + text(n) }
        print(out)
    } else if op == 'u' { print(scan.utf8(data, number, data.len)) }
    else if op == 'e' { print(scan.equal(data, other)) }
    else if op == 'd' {
        r = scan.unsigned(data, number, data.len)
        print(text(r.value))
    }
}
"""

    def job(self, rng):
        op, data, other, number = rng.choice("ffflued"), some_bytes(rng), b"", 0
        far = rng.random() < .03
        if far:
            data = long_bytes(rng)
            if op == "l" and data.count(b"\n") > 3000:
                op = "f"  # Its answer would take a line for each.
        if op == "f":
            number = rng.randrange(100 if far else len(data) + 2)
            if data and rng.random() < .6:
                at = rng.randrange(len(data) - 60 if far else 0, len(data))
                other = data[at:at + rng.choice((1, 2, 3, 4, 8, 9, 16, 17, 33))]
            else:
                other = some_bytes(rng, 20)
            try:
                if b"\0" in other:
                    raise ValueError
                other.decode()
            except ValueError:
                other = b"ab"
            found = data.find(other, number) if number <= len(data) else -1
            want = len(data) if found < 0 else found
        elif op == "l":
            lines = data.split(b"\n")
            want = ",".join(map(str, [0] + [len(x) for x in (lines if lines[-1] else lines[:-1])]))
        elif op == "u":
            number = rng.randrange(100 if far else len(data) + 1)
            try:
                data[number:].decode()
                want = "true"
            except UnicodeDecodeError:
                want = "false"
        elif op == "e":
            other = data if rng.random() < .5 else data[:-1] + bytes([rng.randrange(256)]) if data else b"x"
            want = str(data == other).lower()
        else:
            data = b"".join(rng.choice((b"0", b"1", b"9", b"18446744073709551615")) for _ in range(rng.randrange(1, 22)))
            if rng.random() < .1:
                data += b"/"
            value = int(data) if data.isdigit() else hostile.WORD
            want = value if value < hostile.WORD else 0
        return op, data, other, number, want


class Checksum(Driver):
    name, needs = "checksum", ("flate.crc32", "flate.adler32")
    source = """import flate
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    if op == 'c' { print(flate.crc32(data, number)) }
    else { print(flate.adler32(data, number)) }
}
"""

    def job(self, rng):
        op = rng.choice("ca")
        data = some_bytes(rng, rng.choice((200, 700, 6000)))
        if rng.random() < .1:
            data = b"\xff" * rng.randrange(20000)
        start = 0 if rng.random() < .3 else rng.randrange(1 << 32)
        if op == "a" and rng.random() < .8:
            start = rng.randrange(65521) << 16 | rng.randrange(65521)
        if op == "c":
            return op, data, b"", start, zlib.crc32(data, start)
        low, high = (start & 65535) % 65521, (start >> 16) % 65521
        return op, data, b"", start, zlib.adler32(data, high << 16 | low)


def mixed(rng, limit):
    """Text with repeats at many distances, runs, noise, or a little of each."""
    out = bytearray()
    size = rng.randrange(limit)
    while len(out) < size:
        kind = rng.random()
        if kind < .35 and out:
            far = rng.randrange(1, min(len(out), rng.choice((4, 300, 32768))) + 1)
            for _ in range(rng.choice((3, 4, 10, 257, 258, 259, 600))):
                out.append(out[-far])
        elif kind < .5:
            out += bytes([rng.randrange(256)]) * rng.randrange(600)
        elif kind < .6:
            out += rng.randbytes(rng.randrange(300))
        else:
            out += " ".join(rng.choice(("the", "error", "127.0.0.1", "GET", "é")) for _ in range(rng.randrange(40))).encode()
    return bytes(out[:size])


def short_inputs():
    """Every byte value alone, doubled and in a run, then every length to 300 with
    all values in turn. Random data seldom gets a block of fixed codes, whose
    table has its own rules, and these short inputs do."""
    for value in range(256):
        for count in (1, 2, 40):
            yield bytes([value]) * count
    for size in range(1, 301):
        yield bytes((size * 7 + i * 37) % 256 for i in range(size))


def first_block(data, form):
    """The kind of the first block: 0 stored, 1 fixed codes, 2 its own codes."""
    return data[(0, 2, 10)[form]] >> 1 & 3


def fixed_stream(plain, form):
    """One block of literals in the fixed codes of RFC 1951 section 3.2.6. zlib
    cannot be asked for this, since it stores data that the codes would enlarge."""
    bits = "110"  # final, then kind 1 from its low bit
    for c in plain:
        bits += f"{c + 48:08b}" if c < 144 else f"{c + 256:09b}"
    bits += "0000000"
    raw = bytes(int(bits[i:i + 8][::-1], 2) for i in range(0, len(bits), 8))
    if form == 0:
        return raw
    if form == 1:
        return b"\x78\x9c" + raw + zlib.adler32(plain).to_bytes(4, "big")
    return b"\x1f\x8b\x08" + bytes(6) + b"\xff" + raw + zlib.crc32(plain).to_bytes(4, "little") + len(plain).to_bytes(4, "little")


def python_inflate(data, form, limit):
    """What zlib makes of a whole stream, or None for an error."""
    out = b""
    try:
        while True:
            d = zlib.decompressobj({0: -15, 1: 15, 2: 31}[form])
            out += d.decompress(data)
            if not d.eof:
                return None
            data = d.unused_data
            if not data:
                return out if len(out) <= limit else None
            if form != 2:
                return None
    except zlib.error:
        return None


class Inflate(Driver):
    """Valid, truncated and damaged streams of every kind."""
    name, needs = "inflate", ("flate.inflate", "flate.unzlib", "flate.gunzip")
    source = """import flate
fn show(r: Result<Blob>) {
    if r.ok { print(jobSum(r.value)) } else { print("error") }
}
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    if op == 'r' { show(flate.inflate(data, number)) }
    else if op == 'z' { show(flate.unzlib(data, number)) }
    else { show(flate.gunzip(data, number)) }
}
"""

    def start(self, root, work):
        super().start(root, work)
        self.sweep = []
        for i, plain in enumerate(short_inputs()):
            form = i % 3
            data = fixed_stream(plain, form)
            assert first_block(data, form) == 1 and python_inflate(data, form, len(plain)) == plain
            self.sweep.append(("rzg"[form], data, b"", 1 << 20, total(plain)))

    def job(self, rng):
        form = rng.randrange(3)
        plain = mixed(rng, rng.choice((20, 2000, 70000)) if rng.random() < .3 else 1000)
        pack = zlib.compressobj(rng.randrange(10), zlib.DEFLATED, {0: -15, 1: 15, 2: 31}[form], rng.randrange(1, 10),
                                rng.choice((zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED, zlib.Z_HUFFMAN_ONLY, zlib.Z_RLE, zlib.Z_FIXED)))
        cut = rng.randrange(len(plain) + 1)
        data = pack.compress(plain[:cut]) + pack.flush(rng.choice((zlib.Z_NO_FLUSH, zlib.Z_SYNC_FLUSH, zlib.Z_FULL_FLUSH)))
        data = bytearray(data + pack.compress(plain[cut:]) + pack.flush())
        harm = rng.random()
        if harm < .3:
            for _ in range(rng.randrange(1, 4)):
                data[rng.randrange(len(data))] ^= 1 << rng.randrange(8)
        elif harm < .4:
            del data[rng.randrange(len(data)):]
        elif harm < .5:
            data += rng.choice((b"x", bytes(3), bytes(data)))
        limit = rng.choice((1 << 20, 1 << 20, len(plain), max(0, len(plain) - 1)))
        found = python_inflate(bytes(data), form, limit)
        return "rzg"[form], bytes(data), b"", limit, "error" if found is None else total(found)


class Deflate(Driver):
    """zlib must restore the input, within the promised bound."""
    name, needs = "deflate", ("flate.deflate", "flate.zlib", "flate.gzip", "flate.bound")
    jobs = 60
    source = """import flate
import hex
fn show(r: Result<Blob>, length: u64) {
    if r.ok { print(text(flate.bound(length)) + " " + hex.encode(r.value)) } else { print("error") }
}
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    if op == 'r' { show(flate.deflate(data, number), data.len) }
    else if op == 'z' { show(flate.zlib(data, number), data.len) }
    else { show(flate.gzip(data, number), data.len) }
}
"""

    def start(self, root, work):
        super().start(root, work)
        self.fixed = 0
        self.sweep = [self.request(data, i % 3, i // 3 % 9 + 1) for i, data in enumerate(short_inputs())]

    def batch(self, rng, work):
        sweeping = bool(self.sweep)
        count, wrong = super().batch(rng, work)
        if sweeping and count and self.fixed < 256:
            wrong.append(f"only {self.fixed} short inputs got a block of fixed codes, so those are hardly tested")
        return count, wrong

    def job(self, rng):
        return self.request(mixed(rng, rng.choice((3, 300, 20000, 120000))), rng.randrange(3), rng.randrange(11))

    def request(self, data, form, level):
        def right(line):
            if level > 9:
                return line == "error"
            bound, _, packed = line.partition(" ")
            if not packed or len(packed) // 2 > int(bound):
                return False
            packed = bytes.fromhex(packed)
            self.fixed += first_block(packed, form) == 1
            return python_inflate(packed, form, len(data)) == data
        return "rzg"[form], data, b"", level, right


class Regex(Driver):
    """Patterns without the corners where re follows its own rules: it treats
    the repeat of something empty differently and can take exponential time."""
    name, needs = "regex", ("regex.compile", "regex.find", "regex.count", "regex.countLines")
    source = """import regex
import scan
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    source = scan.asText(other)
    p = regex.compile(source.value)
    if !p.ok { print("invalid") }
    else {
        m = regex.find(p.value, data, number)
        out = text(regex.count(p.value, data)) + " " + text(regex.countLines(p.value, data)) + " "
        if m.found { print(out + text(m.start) + " " + text(m.end)) } else { print(out + "none") }
    }
}
"""

    def one(self, rng):
        return rng.choice(("a", "b", "c", "ab", ".", "[ab]", "[^a]", "[^\\n]", r"\d", r"\w", r"\s", r"\W", "[a-c0-4]", r"\.", "é"))

    def part(self, rng, depth):
        kind = rng.random()
        if depth and kind < .25:
            return "(?:" + "|".join("".join(self.part(rng, depth - 1) for _ in range(rng.randrange(1, 4))) for _ in range(rng.randrange(1, 4))) + ")"
        if kind < .35:
            return rng.choice((r"\b", r"\B", "^", "$"))
        text = self.one(rng)
        if kind < .7:
            text = f"(?:{text})" if len(text.encode()) > 1 and text[0] not in "[\\" else text
            text += rng.choice(("*", "+", "?", "{2}", "{1,3}", "{2,}")) + rng.choice(("", "", "?"))
        return text

    # Searches in long text skip lines, take samples and remember failed
    # attempts. These patterns lead there, and re needs no exponential time.
    LONG = ("needle", "needle|timeout", r"needle \d+", r"(?:GET|POST) /\w+", r"error.*timeout", r"[a-z]+ed\b", r"\d{3}-\d{2}",
            r"needle\s\w+", r"\w+=needle", r"status=5\d\d", r"[^ ]*needle[^ ]*", r"(?:one|two|three) needle", r"x[a-f0-9]{4}z",
            r"needle.*\d$", r"^GET.*timeout", r"needle\n", r"timeout|status=\d+ needle|error", r"q", r"a[^z]*z|a", r"a(?:aa)*z|a",
            r"(?:ab)+z|ab", r"e[^~]*~|error|e", r"a(?:aaa)*z|a", r"a(?:bb|a)*z|[ab]")
    PAIRS = (r"error.*timeout", r"timeout.*needle", r"needle.*error \d", r"error \w+.*=needle", r"[^ ]+=needle.*timeout")

    def long(self, rng):
        source = rng.choice(self.LONG if rng.random() < .6 else self.PAIRS)
        slow = "[^z]" in source or "[^~]" in source or ")*z" in source or ")+z" in source
        size = rng.choice((9000, 12000)) if slow else rng.choice((4095, 16383, 16385, 40000, 70000, 140000))
        words = [b"GET /index", b"POST /form", b"status=200", b"status=503", b"x12afz", b"555-12", b"walked", b"one", b"two", b"id=7"]
        rare, every = [b"needle", b"needle 42", b"error", b"timeout", b"key=needle", b"q"], rng.choice((3, 40, 400, 10**9))
        if slow and rng.random() < .6:
            line = lambda: rng.choice((b"a", b"ab", b"aaa", b"b", b"e", b"error ")) * rng.randrange(1, 9)  # noqa: E731
        else:
            wide = rng.choice((1, 6, 12, 400))
            plain = lambda: b" ".join(rng.choice(words if rng.randrange(every) else rare) for _ in range(rng.randrange(wide + 1)))  # noqa: E731
            # Two rare words in one line, in either order and sometimes far apart.
            both = lambda: b" ".join((rng.choice(rare), b"filler " * rng.choice((0, 1, 9, 200, 400)) + plain(), rng.choice(rare)))  # noqa: E731
            often = rng.choice((0, .01, .2))
            line = lambda: both() if rng.random() < often else plain()  # noqa: E731
        ending, parts, held = rng.choice((b"\n", b"\n", b"\n", b"\r\n", b" ")), [], 0
        while held < size:
            parts.append(line() + ending)
            held += len(parts[-1])
        data = b"".join(parts)
        if slow and rng.random() < .3:
            # Then a long stretch with few matches, each of which reads to its
            # end. What a search remembers by offset begins to be replaced.
            data = data[:6000] + b"".join(b"b" * rng.randrange(300, 900) + rng.choice((b"a", b"ab", b"e", b"aa")) for _ in range(230))
            size = len(data)
        data = data[:size] if rng.random() < .7 else data + b"needle 1 error timeout z~"
        return source, data

    def job(self, rng):
        if rng.random() < .04:
            source, data = self.long(rng)
            return self.ask(rng, source, data)
        source = "".join(self.part(rng, 2) for _ in range(rng.randrange(1, 5)))
        if rng.random() < .2:
            source += "|" + self.part(rng, 1)
        letters = rng.choice((b"abc", b"ab\n", b"abc .09\n", bytes(range(256))))
        data = bytes(rng.choice(letters) for _ in range(rng.choice((0, 5, 40, 200))))
        if r"\B" in source:  # re finds no \B in empty text, where the definition has one.
            data = re.sub(rb"\n+", b"\n", data).lstrip(b"\n") or b"a"
        return self.ask(rng, source, data)

    def ask(self, rng, source, data):
        """The request and re's answer."""
        many = rng.random() < .4
        number = rng.randrange(len(data) + 1)
        # Without (?m), $ means the very end, which re spells \Z.
        rule = re.compile(((b"(?m)" + source.encode()) if many else source.encode().replace(b"$", rb"\Z")))
        count, at, last = 0, 0, None
        while at <= len(data) and (m := rule.search(data, at)):
            if m.end() == m.start() == last:
                at += 1
                continue
            count, at, last = count + 1, m.end(), m.end()
        rows = data.split(b"\n")
        rows = rows if rows[-1] else rows[:-1]
        m = rule.search(data, number)
        want = f"{count} {sum(bool(rule.search(r)) for r in rows)} " + (f"{m.start()} {m.end()}" if m else "none")
        return "x", data, (b"(?m)" if many else b"") + source.encode(), number, want


class Streams(Driver):
    """Files around the size of the read buffer, through each reading function."""
    name, needs = "streams", ("fs.lines", "fs.blocks", "fs.chunks", "fs.editLines")
    jobs = 40
    source = """import fs
fn mix(data: u8[], mut state: u64[]) -> Result<bool> {
    h = state[0]
    for c in data { h = (h ^ c) * 1099511628211 }
    state[0] = (h ^ 255) * 1099511628211 + data.len
    state[1] = state[1] + 1
    return success(state[1] != state[2])
}
fn ends(data: u8[], mut state: u64[]) -> Result<bool> {
    h = state[0]
    for c in data { h = (h ^ c) * 1099511628211 }
    state[0] = h
    if data.len == 0 || data[data.len - 1] != 10 { state[1] = state[1] + 1 }
    return success(true)
}
fn twice(data: u8[], mut state: u64[], mut out: byteVector) -> Result<bool> {
    if data.len % 3 != 0 { fs.put(mut out, data)
        push(mut out, 10) }
    return success(true)
}
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    saved = writeBlob("streamed", jobBlob(data))
    state = array(3)
    state[2] = number % 1000
    size = number / 1000
    if op == 'e' {
        done = fs.editLines("streamed", "edited", mut state, twice)
        made = readBlob("edited")
        if done.ok && made.ok { print(jobSum(made.value)) } else { print("error " + done.error) }
    } else if op == 'b' {
        // Where blocks are cut is free, but the bytes and each end are not.
        done = fs.blocks("streamed", size, mut state, ends)
        print(text(done.value) + " " + text(state[0]) + " " + text(state[1]) + done.error)
    } else if op == 'l' {
        done = fs.lines("streamed", mut state, mix)
        print(text(done.value) + " " + text(state[0]) + done.error)
    } else {
        done = fs.chunks("streamed", size, mut state, mix)
        print(text(done.value) + " " + text(state[0]) + done.error)
    }
}
"""

    def job(self, rng):
        op = rng.choice("lllcbe")
        size = rng.choice((0, 1, 200, 16384, 131071, 131072, 131073, 262144, 300000))
        line = rng.choice((1, 10, 80, 3000, 140000))
        data = b"".join(b"x" * rng.randrange(line) + b"\n" for _ in range(size // max(1, line // 2) + 1))[:size]
        stop, chunk = rng.choice((0, 0, 1, 2, 50)), rng.choice((1000, 4096, 65536, 131072))
        rows = data.split(b"\n")
        rows = rows if rows[-1] else rows[:-1]
        if op == "e":
            return op, data, b"", 0, total(b"".join(r + b"\n" for r in rows if len(r) % 3))
        if op == "b":
            h = 0
            for c in data:
                h = ((h ^ c) * 1099511628211) % hostile.WORD
            return op, data, b"", chunk * 1000, f"{len(data)} {h} {int(bool(data) and data[-1] != 10)}"
        parts = rows if op == "l" else [data[i:i + chunk] for i in range(0, len(data), chunk)]
        parts = parts[:stop] if stop else parts
        h = 0
        for p in parts:
            for c in p:
                h = ((h ^ c) * 1099511628211) % hostile.WORD
            h = ((h ^ 255) * 1099511628211 + len(p)) % hostile.WORD
        count = len(parts) if op == "l" else sum(map(len, parts))
        return op, data, b"", chunk * 1000 + stop, f"{count} {h}"


class Mapped(Driver):
    """Mapped files around page sizes and the 1 MiB point where mapping starts."""
    name, needs = "mapped", ("fs.map", "fs.mapSparse")
    jobs = 12
    source = """import fs
fn show(r: Result<Blob>) {
    if r.ok { print(jobSum(r.value)) } else { print("error " + r.error) }
}
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    path = "mapped" + text(number % 4)
    part = heap(number)
    for i in 0..part.len { part[i] = data[i % data.len] }
    saved = writeBlob(path, freeze(part))
    if op == 'm' { show(fs.map(path)) } else { show(fs.mapSparse(path)) }
}
"""

    def job(self, rng):
        seed = rng.randbytes(rng.randrange(1, 300))
        size = rng.choice((0, 1, 16384, 1 << 20, 1 << 20 | 1 << 14, 3 << 19)) + rng.choice((-1, 0, 1, 777))
        size = max(0, size)
        data = (seed * (size // len(seed) + 1))[:size]
        return rng.choice("ms"), seed, b"", size, quick_total(data)


def quick_total(data):
    """total() of a long buffer, only evaluated when the answer arrives."""
    return lambda line: line.split(":")[0] == str(len(data)) and line == total(data)


class Walk(Driver):
    """Random trees with links, empty folders, dotted and accented names."""
    name, needs = "walk", ("fs.walk", "fs.contents")
    jobs = 1
    source = """import fs
fn note(e: fs.Entry, mut state: u64[], mut out: byteVector) -> Result<bool> {
    push(mut out, e.path + " " + text(u64(e.kind)) + " " + text(e.depth) + " " + text(e.size) + ";")
    return success(true)
}
fn load(e: fs.Entry, data: u8[], mut state: u64[], mut out: byteVector) -> Result<bool> {
    push(mut out, e.path + " " + jobSum(data) + ";")
    return success(true)
}
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    state = array(1)
    out = byteVector()
    filter = fs.Filter(number & 1 == 1, true, true, true, false, "", "")
    if op == 'w' { done = fs.walk("tree", filter, mut state, mut out, note)
        push(mut out, done.error) }
    else { done = fs.contents("tree", fs.Filter(number & 1 == 1, false, false, false, false, ".c/.é", "skip"), mut state, mut out, load)
        push(mut out, done.error) }
    print(jobSumVector(out))
}
"""

    def plant(self, rng, folder, depth):
        folder.mkdir()
        for name in rng.sample(("a", "b.c", "a.c", "Z", ".hidden", "é.é", "skip", "a b", "-x", "aa", "a-", "~.c"), rng.randrange(8)):
            kind = rng.random()
            path = folder / name
            if kind < .35 and depth < 4:
                self.plant(rng, path, depth + 1)
            elif kind < .45:
                path.symlink_to(rng.choice(("a", "..", "missing")))
            else:
                path.write_bytes(rng.randbytes(rng.choice((0, 1, 50, 20000))))

    def visit(self, path, name, depth, out):
        """(path, kind, depth, size) in the order that fs_walk.vel promises."""
        if path.is_symlink():
            out.append((name, 2, depth, 0))
        elif path.is_dir():
            out.append((name, 1, depth, 0))
            for child in sorted(os.listdir(path), key=os.fsencode):
                self.visit(path / child, name + "/" + child, depth + 1, out)
        else:
            out.append((name, 0, depth, path.stat().st_size))

    def batch(self, rng, work):
        shutil.rmtree(Path(work) / "tree", ignore_errors=True)
        self.plant(rng, Path(work) / "tree", 0)
        return super().batch(rng, work)

    def job(self, rng):
        op, hidden = rng.choice("wc"), rng.randrange(2)
        out = []
        self.visit(self.home / "tree", "tree", 0, out)
        names = [n.split("/")[1:] for n, *_ in out]
        out = [e for e, n in zip(out, names) if hidden or not any(x[0] == "." for x in n)]
        if op == "w":
            return op, b"", b"", hidden, total("".join(f"{p} {k} {d} {s};" for p, k, d, s in out).encode())
        out = [p for p, k, _, _ in out if k == 0 and p.endswith((".c", ".é")) and "skip" not in p.split("/")]
        return op, b"", b"", hidden, total("".join(f"{p} {total((self.home / p).read_bytes())};" for p in out).encode())

    def start(self, root, work):
        super().start(root, work)
        self.home = Path(work)


class Batch(Driver):
    """Results in input order from any number of workers, with failures."""
    name, needs = "batch", ("batch.mapText", "batch.map")
    jobs = 4
    source = """import batch
fn numberOf(s: string) -> u64 {
    n = 0
    for c in s { n = n * 10 + c - '0' }
    return n
}
fn work(item: string) -> Result {
    n = numberOf(item)
    if n % 7 == 3 { return failure("no " + item) }
    spin = n * 2654435761 % 2000
    h = n
    for i in 0..spin { h = (h ^ i) * 1099511628211 }
    return success(item + ":" + text(h))
}
fn bulk(item: string) -> Result<Blob> {
    n = numberOf(item)
    if n % 11 == 5 { return failure("no " + item) }
    size = n * 7919 % 5000
    if n % 97 == 50 { size = 1200000 }
    data = heap(size)
    for i in 0..data.len { data[i] = (i * n + n) & 255 }
    return success(freeze(data))
}
fn showText(i: u64, r: Result) {
    if r.ok { print(text(i) + " " + r.value) } else { print(text(i) + " " + r.error) }
}
fn showBytes(i: u64, r: Result<Blob>) {
    if r.ok { print(text(i) + " " + jobSum(r.value)) } else { print(text(i) + " " + r.error) }
}
fn answer(op: u64, data: u8[], other: u8[], number: u64) {
    items = stringVector()
    for i in 0..number / 100 { push(mut items, text(i * 13 % 1009)) }
    if op == 't' { done = batch.mapText(items, number % 100, work, showText)
        print("failed " + text(done.value) + done.error) }
    else { done = batch.map(items, number % 100, bulk, showBytes)
        print("failed " + text(done.value) + done.error) }
}
"""

    def batch(self, rng, work):
        from fuzz import run
        op, count, workers = rng.choice("tb"), rng.choice((0, 1, 2, 9, 100, 700)), rng.choice((0, 1, 2, 3, 8, 16))
        path = Path(work) / "batch.jobs"
        path.write_text(f"{op}   {count * 100 + workers}\n")
        got = run([self.program, path], work, 60)
        want, failed = [], 0
        for i in range(count):
            n = i * 13 % 1009
            bad = n % 7 == 3 if op == "t" else n % 11 == 5
            failed += bad
            if bad:
                want.append(f"{i} no {n}")
            elif op == "t":
                h = n
                for k in range(n * 2654435761 % 2000):
                    h = ((h ^ k) * 1099511628211) % hostile.WORD
                want.append(f"{i} {n}:{h}")
            else:
                size = 1200000 if n % 97 == 50 else n * 7919 % 5000
                want.append(f"{i} {self.blob(n, size)}")
        want.append(f"failed {failed}")
        if got is None or got[0] or got[1].decode().splitlines() != want:
            lines = got[1].decode().splitlines() if got else []
            at = next((i for i, (a, b) in enumerate(zip(lines, want)) if a != b), min(len(lines), len(want)))
            return count, [f"{op} with {count} items and {workers} workers: {'timeout' if got is None else got[0]}, {got and got[2][-200:]}, "
                           f"line {at} is {lines[at:at + 1]}, expected {want[at:at + 1]}"]
        return count + 1, []

    def blob(self, n, size, known={}):
        if (n, size) not in known:
            data = bytes((i * n + n) % 256 for i in range(min(size, 256))) * (size // 256 + 1)
            known[n, size] = total(data[:size])
        return known[n, size]


DRIVERS = (Scan, Checksum, Inflate, Deflate, Regex, Streams, Mapped, Walk, Batch)


def ready(library, names):
    """Drivers whose functions exist in this checkout, or those asked for."""
    calls = {f[2] for f in library.functions.values()}
    unknown = set(names) - {d.name for d in DRIVERS}
    if unknown:
        raise SystemExit(f"unknown driver {', '.join(sorted(unknown))}, choose from {', '.join(d.name for d in DRIVERS)}")
    found = []
    for driver in DRIVERS:
        missing = [n for n in driver.needs if n not in calls]
        if missing and (names and driver.name in names or not names):
            print(f"  {driver.name:38} waiting for {', '.join(missing)}")
        elif not missing and (not names or driver.name in names):
            found.append(driver())
    return found
