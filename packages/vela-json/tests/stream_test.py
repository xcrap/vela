"""json.stream in whole programs: windows, tiny columns and a Python oracle.

differential.py compares the kernel with its portable body call by call. This
test reads complete documents and compares every route through the public
function with values from Python's own parser.
"""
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
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools"))
from native_case import NativeCase
from differential import Probe, build

ROOT = HERE.parents[2]

# Print the counters and the three columns of a document, with offsets from
# its start. Before that, read it again through small columns, single steps
# and windows, and fail unless every route agrees. Offsets of a window count
# from its first byte, so the program drains the columns before it moves on.
PROGRAM = """
import json
import scan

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

// Where the last complete character of the first used bytes ends. This is
// what a program that reads bytes needs at the edge of each window.
fn textEnd(bytes: u8[], used: u64) -> u64 {
    lead = used
    while lead > 0 && used - lead < 4 {
        lead = lead - 1
        c = bytes[lead]
        if c < 128 { return used }
        if c >= 192 {
            size = 2
            if c >= 224 { size = 3 }
            if c >= 240 { size = 4 }
            if used - lead < size { return lead }
            return used
        }
    }
    return used
}

// Read the bytes of doc as from a file, first cut bytes and then step at a
// time, into a buffer that keeps the unread rest. Count the reads that end
// inside a character in used[3].
fn chunks(doc: string, cut: u64, step: u64, size: u64, mut state: u64[], mut log: u64[], mut used: u64[]) -> u64 {
    for i in 0..16 { state[i] = 0 }
    for i in 0..3 { used[i] = 0 }
    buffer = heap(doc.len + 1)
    held = 0
    rest = 0
    base = 0
    want = cut
    while true {
        at = base + held
        for i in 0..want {
            if at + i < doc.len {
                buffer[held] = doc[at + i]
                held = held + 1
            }
        }
        last = base + held == doc.len
        end = textEnd(buffer, held)
        if end != held { used[3] = used[3] + 1 }
        want = step
        // Ask only with more text than before, or at the end of the file.
        if last || end > rest {
            part = heap(end)
            for i in 0..end { part[i] = buffer[i] }
            words = scan.asText(part)
            if !words.ok { return 7 }
            state[14] = 1
            if last { state[14] = 0 }
            result = window(words.value, base, size, 0, mut state, mut log, mut used)
            if result != 3 { return result }
            // Move the unread rest to the front, with any part of a character.
            start = state[0]
            rest = end - start
            for i in start..held { buffer[i - start] = buffer[i] }
            held = held - start
            base = base + start
            state[0] = 0
        }
    }
    return 0
}

fn main() {
    doc = readFile(arg(1))?
    state = array(16)
    log = array(3 * 4096)
    used = array(4)
    for i in 0..16 { state[i] = 0 }
    expected = report(window(doc, 0, 64, 0, mut state, mut log, mut used), state, log, used)
    print(expected)
    // Columns with room for everything. Only then does one call of the kernel
    // go on past the 2 KB of text whose tokens it finds at a time.
    for i in 0..16 { state[i] = 0 }
    for i in 0..3 { used[i] = 0 }
    found = report(window(doc, 0, 2048, 0, mut state, mut log, mut used), state, log, used)
    if found != expected { fail("large columns: " + found) }
    for size in 1..5 {
        for single in 0..2 {
            for i in 0..16 { state[i] = 0 }
            for i in 0..3 { used[i] = 0 }
            found = report(window(doc, 0, size, single, mut state, mut log, mut used), state, log, used)
            if found != expected { fail("columns of " + text(size) + ": " + found) }
        }
    }
    // Cut at every byte, or at every few where the test only asks for that.
    spacing = arg(2)
    every = spacing.len
    for turn in 0..doc.len / every + 1 {
        cut = turn * every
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
    // The same from bytes, where a read may end inside a character.
    for turn in 0..doc.len / every + 1 {
        cut = turn * every
        result = chunks(doc, cut, doc.len, 64, mut state, mut log, mut used)
        found = report(result, state, log, used)
        if found != expected { fail("bytes split at " + text(cut) + ": " + found) }
    }
    inside = used[3]
    for step in 1..9 {
        result = chunks(doc, 0, step, 64, mut state, mut log, mut used)
        found = report(result, state, log, used)
        if found != expected { fail("reads of " + text(step) + ": " + found) }
    }
    print(text(inside))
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

    def check(self, exe, doc, every=1):
        path = self.base / "input"
        path.write_bytes(doc)
        run = subprocess.run([exe, path, "x" * every], capture_output=True, text=True, timeout=30)
        expected = events(doc)
        # Every offset inside a character has to have been the end of a read.
        inside = sum(byte & 0xc0 == 0x80 for byte in doc[::every])
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, f"{expected}\n{inside}\n", ""), doc)
        return expected != "0"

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
        # Without more tokens behind them the kernel leaves these to the body.
        pad = b'"padding": "' + b"x" * 200 + b'", "more": [' + b'1, "a", ' * 10 + b"2]"
        for doc in (b"", b" ", b"0", b"-", b"1 ", b'"a"', b'"', b"tru", b"true", b"[", b"[]", b" [ ] ", b"{}", b"{,}",
                    b"[1,]", b"[,1]", b'{"a"}', b'{"a":}', b'{"a":1,}', b"[1 2]", b"[]]", b"[}", b"1 1", b"\x01"):
            self.check(exe, doc)
            # The same text in front of a tail long enough for the kernel.
            self.check(exe, b"[" + doc + b",{" + pad + b"}]")
            self.check(exe, b'{"k": ' + doc + b", " + pad + b"}")
        for number in (b"01", b"-01", b"1.", b".5", b"1e", b"1e+", b"--1", b"+1", b"1e400", b"-1e400", b"4e308",
                       b"1.7976931348623157e308", b"1.7976931348623159e308", b"5e-324", b"2e-324", b"0e999", b"-0",
                       b"9007199254740993", b"1e5e", b"1e5e5", b"1.5E3e", b"1.25e2", b"-7E-3", b"0.5e", b"12e+4",
                       b"1,e", b"1,2e5,3", b'"a"e5', b"true" + b"e5", b"[]e5", b"0.1" + b"0" * 300 + b"1", b"1" * 700):
            self.check(exe, b"[" + number + b",{" + pad + b"}]")
        for escape in (b"\\u0000", b"\\ud800", b"\\udc00", b"\\ud83d\\ude00", b"\\ud83d\\u0041", b"\\x",
                       b"\\u12g4", b"\x1f", b"\\" * 64, b"\\" * 65):
            self.check(exe, b'["' + escape + b'",{' + pad + b"}]")
            self.check(exe, b'{"' + escape + b'":1,' + pad + b"}")

    def test_numbers(self):
        """The kernel reads flat arrays and rows of two or three numbers in
        pairs, and guesses where a number ends from the separator before."""
        exe = self.program()
        rng = random.Random(11)
        numbers = (b"-65.613616999999977", b"43.420273000000009", b"0", b"-0.0", b"7", b"1234567890123456789",
                   b"0.1234567890123456789", b"9007199254740993.5", b"1e5", b"-2.5E-3", b"12345678901234567890.25")
        plain = numbers[:8]
        gaps = (b",", b", ", b",\n  ", b" ,", b",\t\r\n")

        def row(width, gap, choice=plain):
            return b"[" + gap.join(rng.choice(choice) for _ in range(width)) + b"]"

        for gap in gaps:
            for width in (1, 2, 3, 4):
                for outer in (b",", b", ", b"\n,\n"):
                    self.assertTrue(self.check(exe, b"[" + outer.join(row(width, gap) for _ in range(25)) + b"]", 29))
            for choice in (plain, numbers):
                self.assertTrue(self.check(exe, row(70, gap, choice), 5))
        # The kernel finds the tokens of 2 KB at a time. Move one number that
        # needs the exact reader over every place around such a border.
        for width in (1, 2, 3):
            for at in range(96, 150):
                items = [b"123456.7890123"] * 300
                items[at] = rng.choice((b"12.5e-3", b"7E5", b"12345678901234567890.5"))
                rows = [b",".join(items[i:i + width]) for i in range(0, 300, width)]
                if width > 1:
                    rows = [b"[" + inner + b"]" for inner in rows]
                self.assertTrue(self.check(exe, b"[" + b",".join(rows) + b"]", 1999))
        # The separator and the width change from one place to the next.
        for _ in range(20):
            flat = b"[1" + b"".join(rng.choice(gaps) + rng.choice(numbers) for _ in range(60)) + b"]"
            self.assertTrue(self.check(exe, flat, 5))
            mixed = [row(rng.choice((2, 3, 3)), rng.choice(gaps[:3]), numbers) for _ in range(30)]
            self.assertTrue(self.check(exe, b"[" + b",".join(mixed) + b"]", 5))

        odd = (b"[]", b"[1]", b"[1, 2]", b"[1 ,2]", b"[ 1,2]", b"[1,2 ]", b"[[1,2],[3,4]]", b"[1,[2]]", b'["1",2]',
               b'[1,"2"]', b"[true,2]", b"[1,2,null]", b"{}", b'{"a":[1,2]}', b"1", b'"x"', b"", b"[1,2", b"1,2]",
               b"[1,2]]", b"[[1,2]", b"[1,2}", b"{1,2]", b"[1;2]", b"[1,]", b"[,2]", b"[1,2,]", b"[,,]", b"[01,2]",
               b"[1,02,3]", b"[1.,2]", b"[1,.5]", b"[-,2]", b"[1,2,-]", b"[--1,2]", b"[1,2-]", b"[1.2.3,4,5]",
               b"[1,2x]", b"[1/,2]", b"[1e400,2]", b"[1,2,1e5e]", b"[1,2][3,4]", b"[1,2,3] ,[3,4]", b"[1 2,3]",
               b"[1,2,3,4]", b"[" + b"7" * 300 + b",1]", b"[1," + b"0." + b"3" * 300 + b",2]")
        for width in (2, 3):
            rows = [row(width, b",", numbers) for _ in range(40)]
            for item in odd:
                # First, in the middle and last among ordinary rows.
                for at in (0, 1, 20, 39):
                    self.check(exe, b"[" + b",".join(rows[:at] + [item] + rows[at:]) + b"]", 97)
            # Every bracket and comma of four rows in the middle, one wrong byte
            # at a time. The other offsets stay where the kernel expects them.
            head, tail = (b",".join(row(width, b",") for _ in range(20)) for _ in range(2))
            middle = b"," + b",".join(row(width, b",") for _ in range(4)) + b","
            for at, byte in enumerate(middle):
                if byte in b"[],":
                    for wrong in b"[]{}:,;1 ":
                        if wrong != byte:
                            self.check(exe, b"[" + head + middle[:at] + bytes([wrong]) + middle[at + 1:] + tail + b"]", 997)
        for item in odd + (b"1,", b"-", b"01", b"1.", b"1e5e", b"tru", b"1 2", b"1]", b"]", b"2,,3", b"5:6"):
            for at in (1, 2, 30, 60):
                gap = rng.choice(gaps[:3])
                items = [rng.choice(plain) for _ in range(60)]
                self.check(exe, b"[" + gap.join(items[:at] + [item] + items[at:]) + b"]", 97)

    def test_exponents(self):
        """After two numbers with exponents the kernel reads the numbers of an
        array another way, until one comes without."""
        exe = self.program()
        rng = random.Random(12)
        powers = (b"1e5", b"-2.5E-3", b"0e0", b"-0.0e+7", b"6.02214076e23", b"-1.7976931348623157e+308", b"4.9e-324",
                  b"9007199254740993e-1", b"12345678901234567890.25e-12", b"1e0000000000005", b"2.2250738585072011e-308")
        plain = (b"0", b"-7", b"-65.613616999999977", b"1234567890123456789", b"12345678901234567890.25", b"0.5")
        # Every order of the two kinds over eight places.
        for order in range(256):
            kinds = [powers if order >> i & 1 else plain for i in range(8)]
            items = [rng.choice(kind) for kind in [*kinds, *kinds]]
            self.assertTrue(self.check(exe, b"[" + b",".join(items) + b"]" + b" " * 150, 23))
        for gap in (b",", b", ", b" ,", b",\n  "):
            for share in (1, 2, 4):
                items = [rng.choice(plain if rng.randrange(4) >= share else powers) for _ in range(400)]
                self.assertTrue(self.check(exe, b"[" + gap.join(items) + b"]", 397))
        # Whatever may follow two exponents, valid or not.
        after = (b"", b"-", b"+1", b".5", b"01", b"1.", b"1e", b"1e+", b"1e5e", b"1e5e5", b"1e400", b"-1e999", b"1e5.5",
                 b"1x", b"1e5x", b"--1", b"1 2", b"1e5 1e5", b"true", b"null", b"tru", b'"e"', b'"1e5"', b'"a\\n"', b"[]",
                 b"[1e5,2e5,3]", b"{}", b'{"e":1e5}', b"]", b"}", b"/", b"1e99999", b"1e-99999", b"0.0000000000000000000000000000000001e5")
        for item in after:
            for before in (1, 2, 3, 40):
                for tail in (b"", b",1e5", b",2,3e5"):
                    doc = b"[" + b",".join([rng.choice(powers) for _ in range(before)] + [item]) + tail + b"]"
                    self.check(exe, doc + b" " * rng.choice((0, 200)), 11)

    def test_depth(self):
        exe = self.program()
        for levels, valid in ((127, True), (128, True), (129, False)):
            for opening, closing in ((b"[", b"]"), (b'{"k":', b"}"), (b'[{"k" : ', b"} ]")):
                inner = b"[1,2]" if levels % 2 else b'"x"'
                count = (levels - (levels % 2)) // (2 if b"[{" in opening else 1)
                doc = opening * count + inner + closing * count
                depth = count * (2 if b"[{" in opening else 1) + (inner[:1] == b"[")
                self.assertEqual(self.check(exe, doc), depth <= 128, (depth, doc[:20]))


class Escapes(unittest.TestCase):
    """The kernel finds backslashes and most control bytes with one mask. Such
    a control byte acts like a backslash on what follows it, so the kernel has
    to stop there and not later."""

    @classmethod
    def setUpClass(cls):
        if sys.platform != "darwin" or os.uname().machine != "arm64":
            raise unittest.SkipTest("the kernels need Apple Silicon")
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.probe = Probe(*build(ROOT, work.name))

    def run_all(self, docs):
        """docs holds pairs of a document and whether it is valid."""
        requests = [self.probe.request("stream", doc, 16, 400, 400, 400, mode=at % 3, counts={1: 0, 2: 0, 3: 0})
                    for at, (doc, _) in enumerate(docs)]
        for (doc, good), (kernel, portable, reason) in zip(docs, self.probe.call(requests)):
            self.assertEqual(events(doc) != "0", good, doc)
            self.assertFalse(reason, (doc, reason))
            for name, answer in (("kernel", kernel), ("portable", portable)):
                self.assertEqual(answer[:2], ("returned", int(good)), (name, doc))

    def test_control_bytes_beside_backslashes(self):
        # The kernel only starts on a token with at least eight more behind it.
        tail = b',{"n":1.5,"s":"t"},[7],null' * 12 + b"]"
        controls = [bytes([c]) for c in range(1, 32)]
        docs = []
        for c in controls:
            # Inside a string, before and after runs of backslashes. Without
            # the control byte each of them is valid.
            inside = [b"\\\\" * n + b"\\n" * odd for n in (0, 1, 2) for odd in (0, 1)] + [b'\\"', b"\\u0041", b'\\\\\\"']
            bad = [c + text for text in inside] + [text + c for text in inside] + [c + b"\\n" + c, c + c + b'\\"']
            # Directly behind a backslash, where a letter would be.
            bad += [b"\\" + c, b"\\\\\\" + c, b"\\" + c + b"n", b"\\" + c + b'\\"', b"\\u00" + c + b"1", b"\\ud83d" + c + b"ude00"]
            for shift in range(64):
                head = b'["' + b"x" * shift
                # Every place for some control bytes, a few for the others.
                if c in b"\x01\x08\t\n\x0b\r\x1f" or shift % 16 == 15 - c[0] % 2:
                    docs += [(head + text + b'"' + tail, False) for text in bad]
                    # Between tokens, where a backslash would hide a quote.
                    good = c in b"\t\n\r"
                    docs += [(head + b'\\n"' + text + tail, good) for text in (
                        c + b',"a"', b"," + c + b'"a\\n"', b',"\\n"' + c, b"," + c + b'["\\\\"' + c + b"]", b',{"\\n"' + c + b":" + c + b'"\\""}',
                        b",1" + c, b"," + c + b"1", b",[1,2" + c + b"],[" + c + b'3,4],"\\n"')]
                    if c == b"\x01":
                        docs += [(head + text + b'"' + tail, True) for text in inside]
        self.assertGreater(sum(good for _, good in docs), 1000)
        for at in range(0, len(docs), 4000):
            self.run_all(docs[at:at + 4000])


if __name__ == "__main__":
    unittest.main()
