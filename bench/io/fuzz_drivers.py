"""Module drivers for fuzz.py. Each compares a Vela program with Python.

A driver names the functions it needs, so it starts once they are merged. Its
Vela program reads a job file with one request per line and prints one line per
answer. Requests carry bytes as hex, decoded here without the hex module."""
from pathlib import Path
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


class Driver:
    name, needs, source = "", (), ""

    def start(self, root, work):
        from fuzz import build
        path = work / f"{self.name}_driver.vel"
        path.write_text(self.source + COMMON)
        build(root, path, work / f"{self.name}_driver")
        self.program = work / f"{self.name}_driver"

    def batch(self, rng, work):
        """(answers checked, list of disagreements)"""
        from fuzz import run
        jobs = [self.job(rng) for _ in range(300)]
        path = Path(work) / f"{self.name}.jobs"
        path.write_text("".join(f"{op} {a.hex()} {b.hex()} {n}\n" for op, a, b, n, _ in jobs))
        got = run([self.program, path], work, 30)
        if got is None or got[0]:
            return 0, [f"the program failed: {got}"]
        lines = got[1].decode().split("\n")
        wrong = [f"{op} {a.hex()} {b.hex()} {n}: {line}, expected {want}"
                 for (op, a, b, n, want), line in zip(jobs, lines) if line != str(want)]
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
        if op == "f":
            number = rng.randrange(len(data) + 2)
            if data and rng.random() < .6:
                at = rng.randrange(len(data))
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
            number = rng.randrange(len(data) + 1)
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


DRIVERS = (Scan, Checksum)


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
