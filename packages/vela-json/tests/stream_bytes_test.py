"""json.streamBytes in windows that end anywhere.

A document has to give the same result, position, state and columns whether
json.stream reads it as text, json.streamBytes reads it in one piece or in
windows of any size. The documents are those of stream_rules.py and
stream_test.py, whose own readers confirm each verdict, and texts with every
kind of invalid UTF-8. For those, json.stream reads a copy with a control
byte in place of the first bad one, and has to refuse it at the same place.
"""
from decimal import Decimal, localcontext
import math
from pathlib import Path
import random
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools"))
from native_case import NativeCase
import stream_rules
import stream_test

# The input holds records: the length of a document in four bytes, a mode
# byte and the document. Each one prints what a single window gives. Every
# other way to read it has to agree.
PROGRAM = """
import json
import scan

// A result has 14 words: the result of the last call, the position from the
// start of the document, state[1] to state[9] and a hash of each column.
fn mix(h: u64, v: u64) -> u64 { return ((h ^ v) * 1099511628211) ^ (h >> 29) }

fn finish(result: u64, base: u64, state: u64[], mut out: u64[]) {
    out[0] = result
    out[1] = base + state[0]
    for i in 1..10 { out[1 + i] = state[i] }
}

fn drain(base: u64, mut state: u64[], keys: u64[], strings: u64[], numbers: u64[], mut out: u64[]) {
    i = 0
    while i < state[10] {
        out[11] = mix(mix(out[11], keys[i] + base), keys[i + 1])
        i = i + 2
    }
    i = 0
    while i < state[11] {
        out[12] = mix(mix(out[12], strings[i] + base), strings[i + 1])
        i = i + 2
    }
    for j in 0..state[12] { out[13] = mix(out[13], numbers[j]) }
    state[10] = 0
    state[11] = 0
    state[12] = 0
}

fn asText(doc: string, mut out: u64[]) {
    state = array(16)
    cells = doc.len + 2
    keys = array(cells)
    strings = array(cells)
    numbers = array(cells)
    result = json.stream(doc, mut state, mut keys, mut strings, mut numbers)
    drain(0, mut state, keys, strings, numbers, mut out)
    finish(result, 0, state, mut out)
}

// The first window holds first bytes and the others width. One that ends
// inside a token continues with the rest and at least one more byte. late
// leaves the end of the document to an extra window without new bytes.
fn windows(data: u8[], first: u64, width: u64, cells: u64, single: u64, late: bool, mut out: u64[]) {
    state = array(17)
    keys = array(cells)
    strings = array(cells)
    numbers = array(cells - 1)
    base = 0
    n = first
    ended = !late
    result = 2
    while result > 1 {
        left = data.len - base
        if n > left { n = left }
        state[14] = 0
        if n < left || !ended { state[14] = 1 }
        more = state[14]
        state[13] = single
        result = json.streamBytes(view(data, base, n), mut state, mut keys, mut strings, mut numbers)
        if state[14] != more { fail("changed the flag of the caller") }
        if single == 1 && state[10] / 2 + state[11] / 2 + state[12] > 1 { fail("more than one step") }
        drain(base, mut state, keys, strings, numbers, mut out)
        if result == 3 && state[15] != 0 {
            rest = n - state[0]
            // All of the rest was checked, up to an unfinished character.
            if state[15] != rest + 1 || state[16] > rest || rest - state[16] > 3 { fail("bad rest") }
            if n == left { ended = true }
            base = base + state[0]
            state[0] = 0
            n = width
            if n <= rest { n = rest + 1 }
        }
    }
    finish(result, base, state, mut out)
}

fn compare(what: string, at: u64, number: u64, want: u64[], got: u64[], mut wrong: u64[]) {
    for i in 0..14 {
        if got[i] != want[i] {
            wrong[0] = wrong[0] + 1
            if wrong[0] < 20 {
                print("DIFF " + text(number) + " " + what + text(at) + ": word " + text(i) + " is " + text(got[i]) + ", expected " + text(want[i]))
            }
            return
        }
    }
}

fn main() {
    all = readBlob(arg(1))?
    wrong = array(1)
    runs = 0
    number = 0
    at = 0
    while at < all.len {
        n = all[at] + (all[at + 1] << 8) + (all[at + 2] << 16)
        mode = all[at + 4]
        at = at + 5
        want = array(14)
        windows(view(all, at, n), n, n, n + 2, 0, false, mut want)
        known = scan.asText(view(all, at, n))
        if known.ok {
            got = array(14)
            asText(known.value, mut got)
            compare("as text", 0, number, want, got, mut wrong)
        }
        // Nothing but zeros before and after the document, and single steps.
        // A reader that takes the word in front of a view for a length, as a
        // string has one there, finds an empty text.
        alone = heap(n + 208)
        copyBytes(mut alone, 8, all, at, n)
        for single in 0..2 {
            got = array(14)
            windows(view(alone, 8, n), n, n, 2, single, true, mut got)
            compare("single ", single, number, want, got, mut wrong)
        }
        if mode == 0 {
            for width in 1..70 {
                size = width
                if width > 64 { size = (width - 64) * (width - 64) * 97 }
                got = array(14)
                windows(view(all, at, n), size, size, 2 + width % 3 * 7, 0, width % 2 == 1, mut got)
                compare("width ", size, number, want, got, mut wrong)
                runs = runs + 1
            }
        }
        if mode == 1 {
            // One cut at every offset, then windows of 7 bytes or the whole rest.
            for cut in 0..n {
                for step in 0..2 {
                    got = array(14)
                    windows(view(all, at, n), cut, 7 + step * n, 2 + cut % 3 * 7, 0, false, mut got)
                    compare("cut ", cut, number, want, got, mut wrong)
                    runs = runs + 1
                }
            }
        }
        line = "="
        for v in want { line = line + " " + text(v) }
        print(line)
        number = number + 1
        at = at + n
    }
    print("runs " + text(runs) + " wrong " + text(wrong[0]))
}
"""
WIDTHS, CUTS, WHOLE = range(3)
BAD = (b"\xff", b"\x80", b"\xbf", b"\xc0\x80", b"\xc1\xbf", b"\xc3", b"\xc3(", b"\xe0\x9f\xbf", b"\xe2\x82", b"\xe2(\xa1", b"\xe2\x82(", b"\xed\xa0\x80",
       b"\xed\xbf\xbf", b"\xf0\x8f\xbf\xbf", b"\xf0\x9f\x98", b"\xf0\x9f", b"\xf0(\x8c\xbc", b"\xf0\x9f(\xbc", b"\xf0\x9f\x98(", b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80", b"\0")
GOOD = ("\u0080", "\u07ff", "\u0800", "\ud7ff", "\ue000", "\uffff", "\U00010000", "\U0010ffff")
# Every kind of token, with characters of every size and all escapes.
TEXTS = ['{"é":[1,-0.5e-3,12345678901234567890123,true,false,null],"k\\n\\u00e9\\ud83d\\ude00":"京🌊\\\\\\"\\/","":{} , "z" : [ ] }'.encode(),
         "[\"\\ud83d\\ude00\\uDBFF\\uDFFF\\u0041\",\"🌊🌊京京éé\",1e308,-0,0.1,[[\"a\"],{\"b\":\"c\"}]]".encode(),
         b' \r\n\t[ 1 , 22 , 3.5 , "s" , [ 7 , 8 ] , { "a" : 1 } ] \n ', b"-12.5e+10", '"é\\té"'.encode(), b"false"]


def first_bad(doc):
    """The offset of the first byte that no text can have there, or None."""
    try:
        doc.decode()
        end = len(doc)
    except UnicodeDecodeError as error:
        end = error.start
    zero = doc.find(0)
    end = end if zero < 0 else min(end, zero)
    return end if end < len(doc) else None


def collected():
    """Every document that the two other suites read."""
    docs = {}

    class Rules(stream_rules.StreamRules):
        def run_all(self, cases):
            docs.update((bytes(case[0]), None) for case in cases)

    class Whole(stream_test.Stream):
        def program(self, *_):
            return None

        def check(self, exe, doc, every=1):
            docs[bytes(doc)] = None
            return stream_test.events(doc) != "0"

    for suite in (Rules, Whole):
        for name in unittest.defaultTestLoader.getTestCaseNames(suite):
            getattr(suite(name), name)()
    return list(docs)


class StreamBytes(NativeCase):
    def run_all(self, docs, mode):
        """Return the words of each document after checking every way to read it."""
        if not hasattr(self, "exe"):
            self.exe = self.build(PROGRAM)
        lines, runs = [], 0
        for start in range(0, len(docs), 4000):
            batch = docs[start:start + 4000]
            path = self.base / "input"
            path.write_bytes(b"".join(len(doc).to_bytes(4, "little") + bytes([mode]) + doc for doc in batch))
            run = subprocess.run([self.exe, path], capture_output=True, text=True, timeout=300)
            self.assertEqual((run.returncode, run.stderr), (0, ""), run.stdout[-300:])
            output = run.stdout.splitlines()
            problems = [(line, batch[int(line.split()[1])][:400]) for line in output if line.startswith("DIFF")]
            self.assertFalse(problems, problems[:3])
            part = [tuple(map(int, line[2:].split())) for line in output if line.startswith("=")]
            self.assertEqual(len(part), len(batch))
            lines += part
            runs += int(output[-1].split()[1])
        if mode != WHOLE:
            self.assertGreater(runs, 2 * len(docs))
        return lines

    def refused(self, docs, mode):
        """Invalid text fails where a control byte in its place does."""
        places = [first_bad(doc) for doc in docs]
        self.assertNotIn(None, places)
        found = self.run_all(docs, mode)
        expected = self.run_all([doc[:at] + b"\1" for doc, at in zip(docs, places)], WHOLE)
        for doc, got, want in zip(docs, found, expected):
            self.assertEqual(got[0], 0, doc)
            self.assertEqual(got, want, doc)

    def test_documents_of_the_other_suites(self):
        docs = collected()
        self.assertGreater(len(docs), 30000)
        text = [doc for doc in docs if first_bad(doc) is None]
        lines = self.run_all(text, WIDTHS)
        self.assertGreater(sum(line[0] == 1 for line in lines), 2000)
        self.assertGreater(sum(line[0] == 0 for line in lines), 20000)
        self.refused([doc for doc in docs if first_bad(doc) is not None], WIDTHS)

    def test_one_cut_at_every_offset(self):
        rng = random.Random(3)
        docs = list(TEXTS)
        for text in TEXTS:
            docs += [text[:at] for at in range(len(text))]
            # One ASCII byte more, less or different keeps the text valid.
            for _ in range(60):
                at = rng.randrange(len(text))
                if text[at] < 128:
                    byte = bytes([rng.choice(b'"\\{}[]:, \n\x010123456789.eE+-utfnl')])
                    docs += [text[:at] + byte + text[at + 1:], text[:at] + byte + text[at:], text[:at] + text[at + 1:]]
        text = [doc for doc in docs if first_bad(doc) is None]
        lines = self.run_all(text, CUTS)
        self.assertEqual([line[0] for line in lines[:len(TEXTS)]], [1] * len(TEXTS))
        self.refused([doc for doc in docs if first_bad(doc) is not None], CUTS)

    def test_invalid_text(self):
        docs, valid = [], []
        for text in TEXTS:
            for at in range(len(text) + 1):
                if first_bad(text[:at]) is not None:
                    continue
                docs += [text[:at] + bad + text[at:] for bad in BAD]
                valid += [text[:at] + good.encode("utf-8", "surrogatepass") + text[at:] for good in GOOD]
        self.refused(docs, WIDTHS)
        lines = self.run_all(valid, WIDTHS)
        self.assertTrue(any(line[0] == 1 for line in lines))

    def test_exact_numbers(self):
        """Halfway between two floats, and a little to both sides."""
        rng = random.Random(7)
        numbers = []
        with localcontext() as context:
            context.prec = 1200
            for _ in range(300):
                low = rng.uniform(1, 2) * 2.0 ** rng.randrange(-40, 70)
                half = (Decimal(low) + Decimal(math.nextafter(low, math.inf))) / 2
                step = Decimal(1).scaleb(half.as_tuple().exponent - 3)
                numbers += [format(n, "f") for n in (half, half - step, half + step)]
        tail = b"," + stream_rules.TAIL + b"]"
        docs = [b"[" + number.encode() + tail for number in numbers]
        docs += [b'[{"k":' + number.encode() + b"}" + tail for number in numbers]
        lines = self.run_all(docs, WHOLE)
        self.assertEqual({line[0] for line in lines}, {1})

    def test_blocks(self):
        """The Vela body reads blocks of 256 bytes, then 512 and so on."""
        docs, bad = [], []
        tail = b"," + stream_rules.TAIL + b"]"
        for text in TEXTS[:3]:
            for end in (256, 768):
                for at in range(len(text) + 1):
                    # A character may begin up to three bytes before the end.
                    head = b'["' + b"x" * (end - at - 4) + b'",'
                    docs += [head + text + tail, head + text + b"]", head + text[:at], head + b'{"k":' + text + b"}" + tail]
                    if at < len(text):
                        bad += [head + text[:at] + b"\xff" + text[at:] + tail, head + text[:at] + b"\0" + text[at:] + tail]
        for size in (255, 256, 257, 300, 511, 512, 1000, 5000, 70000, 200000):
            docs += [b'["' + body * (size // len(body)) + b'",1]' for body in (b"x", "é".encode(), "京".encode(), "🌊".encode(), b"\\n", b"\\ud83d\\ude00")]
            docs += [b"[" + b" " * size + b"1" * (size % 300) + b" " * size + b"]", b"[" + b"7" * size + b"]"]
            bad += [b'["' + b"x" * size + mark + b'"]' for mark in (b"\xe2\x82", b"\0")]
        text = [doc for doc in docs if first_bad(doc) is None]
        self.run_all(text, WHOLE)
        self.refused(bad + [doc for doc in docs if first_bad(doc) is not None], WHOLE)

    def test_state(self):
        """Refuse arrays that are too short and words that cannot be right."""
        exe = self.build("""
import json
fn call(data: u8[], size: u64, slot: u64, value: u64, cells: u64) -> string {
    state = array(size)
    if slot < size { state[slot] = value }
    if slot == 15 { state[14] = 1 }
    keys = array(cells)
    strings = array(cells)
    numbers = array(cells)
    line = text(json.streamBytes(data, mut state, mut keys, mut strings, mut numbers))
    for v in state { line = line + " " + text(v) }
    return line
}
fn main() {
    data = bytes(3)
    data[0] = '['
    data[1] = '1'
    data[2] = ']'
    for size in 0..18 { print(call(data, size, 99, 0, 2)) }
    for cells in 0..3 { print(call(data, 17, 99, 0, cells)) }
    values = array(4)
    values[0] = 3
    values[1] = 4
    values[2] = 0 - 1
    values[3] = 1 << 63
    for slot in 0..17 {
        for value in values { print(text(slot) + ": " + call(data, 17, slot, value, 2)) }
    }
}
""")
        run = subprocess.run([exe], capture_output=True, text=True, timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        lines = run.stdout.splitlines()
        # A short state is refused and stays as it is, like in json.stream.
        for size in range(17):
            self.assertEqual(lines[size], "0" + " 0" * size)
        good = "1 3 5 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0"
        self.assertEqual(lines[17:21], [good, "0" + " 0" * 17, "0" + " 0" * 17, good])
        results = {}
        for line in lines[21:]:
            slot, words = line.split(": ")
            results.setdefault(int(slot), []).append(int(words.split()[0]))
        # Three bytes that count as checked are still read. The counters, and
        # the flag for single steps, accept any value.
        expected = {slot: [0] * 4 for slot in (1, 2, 3, 4, 10, 11, 12, 14)}
        expected |= {0: [0] * 4, 15: [3, 0, 0, 0], 16: [1, 0, 0, 0], 13: [3] * 4} | {slot: [1] * 4 for slot in range(5, 10)}
        self.assertEqual(results, expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
