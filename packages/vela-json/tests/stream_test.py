"""json.stream in whole programs: windows, tiny columns and a Python oracle.

differential.py compares the kernel with its portable body call by call. This
test reads complete documents and compares every route through the public
function with values from Python's own parser.
"""
import json
import math
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools"))
from native_case import NativeCase

# Print the counters and the three columns of a document, with offsets from
# its start. Before that, read it again through small columns, single steps
# and windows, and fail unless every route agrees. Offsets of a window count
# from its first byte, so the program drains the columns before it moves on.
PROGRAM = """
import json

fn note(mut log: u64[], mut used: u64[], slot: u64, base: u64, column: u64[], count: u64, step: u64) {
    i = 0
    while i < count {
        log[slot * 4096 + used[slot]] = column[i] + base
        used[slot] = used[slot] + 1
        if step == 2 {
            log[slot * 4096 + used[slot]] = column[i + 1]
            used[slot] = used[slot] + 1
        }
        i = i + step
    }
}

// Read one window to its end. Return the last result of json.stream.
fn window(doc: string, base: u64, size: u64, single: u64, mut state: u64[], mut log: u64[], mut used: u64[]) -> u64 {
    keys = array(2 * size)
    strings = array(2 * size)
    numbers = array(size)
    result = 2
    while result == 2 {
        // A single step goes through the portable body.
        state[13] = single
        result = json.stream(doc, mut state, mut keys, mut strings, mut numbers)
        note(mut log, mut used, 0, base, keys, state[10], 2)
        note(mut log, mut used, 1, base, strings, state[11], 2)
        note(mut log, mut used, 2, 0, numbers, state[12], 1)
        state[10] = 0
        state[11] = 0
        state[12] = 0
        // Without more text to come, 3 only ends a single step.
        if result == 3 && state[14] == 0 { result = 2 }
    }
    return result
}

fn report(result: u64, state: u64[], log: u64[], used: u64[]) -> string {
    if result != 1 { return text(result) }
    line = text(result) + " " + text(state[5]) + " " + text(state[6]) + " " + text(state[7]) + " " +
        text(state[8]) + " " + text(state[9])
    for slot in 0..3 {
        line = line + " /"
        for i in 0..used[slot] { line = line + " " + text(log[slot * 4096 + i]) }
    }
    return line
}

// Read doc in windows that first end at cut and then every step bytes, or
// that never hold more than limit bytes.
fn windows(doc: string, cut: u64, step: u64, limit: u64, size: u64, mut state: u64[], mut log: u64[], mut used: u64[]) -> u64 {
    for i in 0..16 { state[i] = 0 }
    for i in 0..3 { used[i] = 0 }
    base = 0
    end = cut
    // Every window but one moves on or brings more text. A reader that asks
    // for the same window again never returns, so stop it here.
    for round in 0..2 * doc.len + 4 {
        part = slice(doc, base, end)
        if !part.ok { return 9 }
        state[14] = 1
        if end == doc.len { state[14] = 0 }
        result = window(part.value, base, size, 0, mut state, mut log, mut used)
        if result != 3 { return result }
        // Keep the unread rest and bring more text.
        base = base + state[0]
        state[0] = 0
        end = end + step
        if limit != 0 { end = base + limit }
        if end > doc.len { end = doc.len }
    }
    return 8
}

fn main() {
    doc = readFile(arg(1))?
    state = array(16)
    log = array(3 * 4096)
    used = array(3)
    for i in 0..16 { state[i] = 0 }
    expected = report(window(doc, 0, 64, 0, mut state, mut log, mut used), state, log, used)
    print(expected)
    for size in 1..5 {
        for single in 0..2 {
            for i in 0..16 { state[i] = 0 }
            for i in 0..3 { used[i] = 0 }
            found = report(window(doc, 0, size, single, mut state, mut log, mut used), state, log, used)
            if found != expected { fail("columns of " + text(size) + ": " + found) }
        }
    }
    for cut in 0..doc.len + 1 {
        // The second window holds the rest, or the text comes in small steps.
        result = windows(doc, cut, doc.len, 0, 64, mut state, mut log, mut used)
        found = report(result, state, log, used)
        if result != 9 && found != expected { fail("split at " + text(cut) + ": " + found) }
    }
    for step in 1..40 {
        result = windows(doc, step * 7, step, 0, 3, mut state, mut log, mut used)
        found = report(result, state, log, used)
        if result != 9 && found != expected { fail("steps of " + text(step) + ": " + found) }
    }
    // A window of fixed size reads the same, or refuses a token it cannot
    // hold. It never loops.
    limit = 1
    while limit < doc.len {
        result = windows(doc, limit, 0, limit, 64, mut state, mut log, mut used)
        found = report(result, state, log, used)
        if result != 9 && result != 0 && found != expected { fail("limit of " + text(limit) + ": " + found) }
        if result == 0 && expected != "0" && limit >= LONGEST { fail("refused a limit of " + text(limit)) }
        limit = limit + limit / 8 + 1
    }
}
"""
TOKEN = re.compile(rb'"(?:[^"\\]|\\.)*"|-?[0-9][0-9.eE+-]*|[][{}:,]|true|false|null')


def events(doc):
    """The expected output for a document, or 0 if it is invalid."""
    def refuse(name):
        raise ValueError(name)
    try:
        json.loads(doc, parse_constant=refuse)
    except (ValueError, RecursionError):
        return "0"
    columns, counts, depth = ([], [], []), dict.fromkeys(b"{[tfn", 0), 0
    tokens = list(TOKEN.finditer(doc))
    for index, token in enumerate(tokens):
        raw, first = token[0], token[0][0]
        if first in counts:
            counts[first] += 1
        depth += (first in b"{[") - (first in b"]}")
        if depth > 128:
            return "0"
        if first == ord('"'):
            value = json.loads(raw)
            if "\0" in value or any("\ud800" <= c <= "\udfff" for c in value):
                return "0"
            key = index + 1 < len(tokens) and tokens[index + 1][0] == b":"
            columns[not key].extend((token.start() + 1, (len(raw) - 2) * 2 + (b"\\" in raw)))
        elif first in b"-0123456789":
            number = float(raw)
            if math.isinf(number):
                return "0"
            columns[2].append(struct.unpack("<Q", struct.pack("<d", number))[0])
    return " ".join(map(str, [1, *counts.values()])) + "".join(
        " /" + "".join(f" {word}" for word in column) for column in columns)


class Stream(NativeCase):
    def program(self, longest=10 ** 6):
        return self.build(PROGRAM.replace("LONGEST", str(longest)))

    def check(self, exe, doc):
        path = self.base / "input"
        path.write_bytes(doc)
        run = subprocess.run([exe, path], capture_output=True, text=True, timeout=30)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, events(doc) + "\n", ""), doc)
        return run.stdout != "0\n"

    def value(self, rng, depth):
        kind = rng.randrange(8 if depth < 7 else 5)
        if kind == 0:
            return rng.choice((True, False, None))
        if kind == 1:
            return rng.randrange(-10 ** rng.randrange(1, 23), 10 ** rng.randrange(1, 23))
        if kind == 2:
            return rng.choice((rng.uniform(-180, 180), rng.random() * 10.0 ** rng.randrange(-320, 308), -0.0))
        if kind < 5:
            return self.string(rng)
        if kind == 5:
            return {self.string(rng): self.value(rng, depth + 1) for _ in range(rng.randrange(5))}
        return [self.value(rng, depth + 1) for _ in range(rng.randrange(6))]

    def string(self, rng):
        return "".join(rng.choice("ab \"\\/\n\t\x01é€😀{}[]:,0") for _ in range(rng.choice((0, 1, 3, 9, 40))))

    def test_documents(self):
        rng = random.Random(7)
        # No token of these documents is as long as 600 bytes.
        exe = self.program(600)
        valid = 0
        for _ in range(60):
            doc = json.dumps([self.value(rng, 0) for _ in range(rng.randrange(4, 14))],
                             ensure_ascii=rng.random() < .5, indent=rng.choice((None, None, 1, 4)),
                             separators=rng.choice((None, (",", ":"), (" , ", "\r\n:\t")))).encode()
            if len(doc) > 1500:
                continue
            self.assertTrue(self.check(exe, doc) or b"\\u0000" in doc)
            # One changed byte. readFile only accepts UTF-8 without NUL.
            for _ in range(3):
                at = rng.randrange(len(doc))
                if doc[at] < 128:
                    byte = rng.choice(b'"\\{}[]:, \n\t\x010123456789.eE+-tfnul')
                    valid += self.check(exe, doc[:at] + bytes([byte]) + doc[at + 1:])
        # Some mutations stay valid, most do not.
        self.assertGreater(valid, 5)

    def test_edges(self):
        exe = self.program()
        pad = b'"padding": "' + b"x" * 200 + b'"'
        for doc in (b"", b" ", b"0", b"-", b"1 ", b'"a"', b'"', b"tru", b"true", b"[", b"[]", b" [ ] ", b"{}", b"{,}",
                    b"[1,]", b"[,1]", b'{"a"}', b'{"a":}', b'{"a":1,}', b"[1 2]", b"[]]", b"[}", b"1 1", b"\x01"):
            self.check(exe, doc)
            # The same text in front of a tail long enough for the kernel.
            self.check(exe, b"[" + doc + b",{" + pad + b"}]")
            self.check(exe, b'{"k": ' + doc + b", " + pad + b"}")
        for number in (b"01", b"-01", b"1.", b".5", b"1e", b"1e+", b"--1", b"+1", b"1e400", b"-1e400", b"4e308",
                       b"1.7976931348623157e308", b"1.7976931348623159e308", b"5e-324", b"2e-324", b"0e999", b"-0",
                       b"9007199254740993", b"0.1" + b"0" * 300 + b"1", b"1" * 700):
            self.check(exe, b"[" + number + b",{" + pad + b"}]")
        for escape in (b"\\u0000", b"\\ud800", b"\\udc00", b"\\ud83d\\ude00", b"\\ud83d\\u0041", b"\\x",
                       b"\\u12g4", b"\x1f", b"\\" * 64, b"\\" * 65):
            self.check(exe, b'["' + escape + b'",{' + pad + b"}]")
            self.check(exe, b'{"' + escape + b'":1,' + pad + b"}")

    def test_depth(self):
        exe = self.program()
        for levels, valid in ((127, True), (128, True), (129, False)):
            for opening, closing in ((b"[", b"]"), (b'{"k":', b"}"), (b'[{"k" : ', b"} ]")):
                inner = b"[1,2]" if levels % 2 else b'"x"'
                count = (levels - (levels % 2)) // (2 if b"[{" in opening else 1)
                doc = opening * count + inner + closing * count
                depth = count * (2 if b"[{" in opening else 1) + (inner[:1] == b"[")
                self.assertEqual(self.check(exe, doc), depth <= 128, (depth, doc[:20]))


if __name__ == "__main__":
    unittest.main()
