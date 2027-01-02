"""json.streamBytes in windows that end anywhere.

A document has to give the same result, position, state and columns whether
json.stream reads it as text, json.streamBytes reads it in one piece or in
windows of any size. The documents are those of stream_rules.py and
stream_test.py, whose own readers confirm each verdict, and texts with every
kind of invalid UTF-8. For those, json.stream reads a copy with a control
byte in place of the first bad one, and has to refuse it at the same place.

The documents are read in parts, by at most four programs at a time. Each part
has to report all of its documents and windows, and each test a known number.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, localcontext
import math
import os
from pathlib import Path
import platform
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
KERNELS = platform.system() == "Darwin" and platform.machine() == "arm64"
sys.path.insert(0, str(ROOT / "tools"))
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
# How often PROGRAM reads a document of n bytes in windows, for each mode.
WINDOWS = {WIDTHS: lambda n: 69, CUTS: lambda n: 2 * n, WHOLE: lambda n: 0}
PROGRAMS = 4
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


def split(docs, mode):
    """Yield parts of similar work, small enough to keep every program busy
    until the end. Some targets read no file above 16 MiB."""
    part, work = [], 0
    for doc in docs:
        cost = len(doc) * (WINDOWS[mode](len(doc)) + 4)
        if part and (len(part) == 1000 or work + cost > 20_000_000):
            yield part
            part, work = [], 0
        part.append(doc)
        work += cost
    if part:
        yield part


class StreamBytes(NativeCase):
    @classmethod
    def setUpClass(cls):
        """Build the program, on Apple Silicon also from a tree without the
        kernels. There the kernel leaves little to the Vela body, which reads
        everything on other targets."""
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        base = Path(work.name)
        source = base / "windows.vel"
        source.write_text(PROGRAM)
        roots = {"default": ROOT}
        if KERNELS:
            # The driver follows links to find its root, so copy its files.
            twin = base / "twin"
            (twin / "packages").mkdir(parents=True)
            shutil.copy2(ROOT / "vela", twin)
            for name, skip in (("tools", "__pycache__"), ("packages/vela", "tests"), ("packages/vela-json", "arm64")):
                shutil.copytree(ROOT / name, twin / name, ignore=shutil.ignore_patterns(skip))
            roots["portable"] = twin
        with ThreadPoolExecutor(PROGRAMS) as pool:
            cls.exes = dict(zip(roots, pool.map(cls.compile, roots, roots.values(), [source] * len(roots))))

    @staticmethod
    def compile(name, root, source):
        exe = source.parent / name
        subprocess.run([root / "vela", "build", source, "-o", exe], cwd=source.parent, check=True, capture_output=True,
                       env=dict(os.environ, VELA_DRIVER="self-hosted") if KERNELS else None)
        if KERNELS:
            symbols = subprocess.check_output(["/usr/bin/nm", exe], text=True)
            if (".Njson_portableStreamBytes" in symbols) != (name == "default"):
                raise AssertionError("unexpected kernels in the " + name + " build")
        return exe

    def setUp(self):
        super().setUp()
        self.read = {name: [0, 0] for name in self.exes}

    def run_all(self, docs, mode):
        """Return the words of each document after checking every way to read
        it, with the kernels and without."""
        with ThreadPoolExecutor(PROGRAMS) as pool:
            parts = {name: [pool.submit(self.run_part, name, at, part, mode) for at, part in enumerate(split(docs, mode))]
                     for name in self.exes}
            try:
                lines = {name: [line for part in started for line in part.result()] for name, started in parts.items()}
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
        for name in self.exes:
            # A part that is missing leaves documents without an answer.
            self.assertEqual(len(lines[name]), len(docs), name)
            self.assertEqual(lines[name], lines["default"])
            self.read[name][0] += len(docs)
            self.read[name][1] += sum(WINDOWS[mode](len(doc)) for doc in docs)
        return lines["default"]

    def run_part(self, name, at, docs, mode):
        path = self.base / f"{name}-{at}"
        path.write_bytes(b"".join(len(doc).to_bytes(4, "little") + bytes([mode]) + doc for doc in docs))
        run = subprocess.run([self.exes[name], path], capture_output=True, text=True, timeout=120)
        self.assertEqual((run.returncode, run.stderr), (0, ""), run.stdout[-300:])
        output = run.stdout.splitlines()
        problems = [(line, docs[int(line.split()[1])][:400]) for line in output if line.startswith("DIFF")]
        self.assertFalse(problems, problems[:3])
        lines = [tuple(map(int, line[2:].split())) for line in output if line.startswith("=")]
        self.assertEqual(len(lines), len(docs))
        self.assertEqual(output[-1], f"runs {sum(WINDOWS[mode](len(doc)) for doc in docs)} wrong 0")
        return lines

    def finish(self, documents, windows):
        """Every program has read at least this much in a test. On Apple
        Silicon there are two."""
        self.assertEqual(len(self.read), 1 + KERNELS)
        for name, read in self.read.items():
            self.assertGreaterEqual(read[0], documents, name)
            self.assertGreaterEqual(read[1], windows, name)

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
        self.finish(41973, 2581842)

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
        self.finish(1218, 112010)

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
        self.finish(13832, 550620)

    def test_characters_behind_a_backslash(self):
        """A character above ASCII is never an escape, whatever letter its
        first byte resembles in the low bits. The euro sign begins like a b.
        Windows end behind the backslash and inside the character."""
        low = {0xe0: 0xa0, 0xf0: 0x90}
        chars = [bytes([lead, low.get(lead, 0x80)]) + b"\x80" * ((lead >= 0xe0) + (lead >= 0xf0)) for lead in range(0xc2, 0xf5)]
        chars.append("€".encode())
        tail = b"," + stream_rules.TAIL + b"]"
        odd = (b"\\", b"ab\\", b"\\\\\\", b"\\n\\", b"\\u", b"\\u00e", b"\\ud83d\\", b"\\ud83d\\ude0")
        even = (b"\\\\", b"\\n", b"\\u00e9", b"\\ud83d\\ude00")
        euro = [b"x" * pad + b"\\" + "€".encode() for pad in range(70)]
        # The kernel reads only texts with a tail.
        for strings, end, mode, result in (([run + char for char in chars for run in odd], b"]", CUTS, 0),
                                           ([run + char for char in chars for run in odd], tail, WIDTHS, 0),
                                           ([run + char for char in chars for run in even], b"]", CUTS, 1),
                                           ([run + char for char in chars for run in even], tail, WIDTHS, 1),
                                           (euro, tail, WIDTHS, 0), (euro[::9], tail, CUTS, 0)):
            for head, close in ((b'["', b'z"'), (b'[{"', b'z":1}')):
                docs = [head + text + close + end for text in strings]
                for doc, line in zip(docs, self.run_all(docs, mode)):
                    self.assertEqual(line[0], result, doc)
                    if not result:
                        self.assertEqual(line[1], len(head) - 1, doc)
        self.finish(2652, 146572)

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
            # Subnormal numbers, the last binade and the others, cut after 16 to
            # 59 digits.
            for first, last in ((1, 1 << 52), (2046 << 52, (2047 << 52) - 1), (900 << 52, 1100 << 52)):
                for _ in range(60):
                    low = struct.unpack("<d", struct.pack("<Q", rng.randrange(first, last)))[0]
                    half = (Decimal(low) + Decimal(math.nextafter(low, math.inf))) / 2
                    numbers += [format(half, f".{places}e") for places in (15, 17, 18, 19, 25, 40, 58)]
        tail = b"," + stream_rules.TAIL + b"]"
        docs = [b"[" + number.encode() + tail for number in numbers]
        docs += [b'[{"k":' + number.encode() + b"}" + tail for number in numbers]
        lines = self.run_all(docs, WHOLE)
        self.assertEqual({line[0] for line in lines}, {1})
        self.finish(4320, 0)

    def test_blocks(self):
        """The Vela body reads blocks of 4,096 bytes, then 8,192 and so on."""
        docs, bad = [], []
        tail = b"," + stream_rules.TAIL + b"]"
        for text in TEXTS[:3]:
            for end in (256, 4096, 12288):
                for at in range(len(text) + 1):
                    # A character may begin up to three bytes before the end.
                    head = b'["' + b"x" * (end - at - 4) + b'",'
                    docs += [head + text + tail, head + text + b"]", head + text[:at], head + b'{"k":' + text + b"}" + tail]
                    if at < len(text):
                        bad += [head + text[:at] + b"\xff" + text[at:] + tail, head + text[:at] + b"\0" + text[at:] + tail]
        for size in (255, 256, 300, 1000, 4095, 4096, 4097, 5000, 8191, 8192, 70000, 200000):
            docs += [b'["' + body * (size // len(body)) + b'",1]' for body in (b"x", "é".encode(), "京".encode(), "🌊".encode(), b"\\n", b"\\ud83d\\ude00")]
            docs += [b"[" + b" " * size + b"1" * (size % 300) + b" " * size + b"]", b"[" + b"7" * size + b"]"]
            bad += [b'["' + b"x" * size + mark + b'"]' for mark in (b"\xe2\x82", b"\0")]
        text = [doc for doc in docs if first_bad(doc) is None]
        self.run_all(text, WHOLE)
        self.refused(bad + [doc for doc in docs if first_bad(doc) is not None], WHOLE)
        self.finish(6426, 0)

    def test_long_windows_inside_a_character(self):
        """With more text to follow, the kernel takes only windows of at least
        176 bytes. They may still end inside a character."""
        tail = b"," + stream_rules.TAIL + b"]"
        docs = [head + "é京🌊é京🌊".encode() + close + tail for head, close in ((b'["' + b"x" * 200, b'"'), (b'[{"' + b"x" * 200, b'":1}'))]
        self.assertEqual([line[0] for line in self.run_all(docs, CUTS)], [1, 1])
        self.refused([docs[0].replace("京".encode(), bad, 1) for bad in BAD if bad != b"\0"], CUTS)
        self.finish(2 + len(BAD) - 1, 0)

    def test_columns(self):
        """Each column by itself can be too short. A full one leaves the count
        of the bytes that need no second check in state[16]."""
        exe = self.build("""
import json
fn call(data: u8[], k: u64, s: u64, n: u64) {
    state = array(17)
    keys = array(k)
    strings = array(s)
    numbers = array(n)
    result = json.streamBytes(data, mut state, mut keys, mut strings, mut numbers)
    print(text(result) + " " + text(state[0]) + " " + text(state[1]) + " " + text(state[15]) + " " + text(state[16]))
}
fn main() {
    data = readBlob(arg(1))?
    for k in 0..3 { call(view(data, 0, data.len), k, 2, 1) }
    for s in 0..3 { call(view(data, 0, data.len), 2, s, 1) }
    for n in 0..2 { call(view(data, 0, data.len), 2, 2, n) }
}
""")
        refused = "0 0 0 0 0"
        # The second item has no room, and begins at byte 5, 3 or 7.
        for doc, good in ((b"[1]", "1 3 5 0 0"), (b"[1,2]", "2 3 0 0 2"), (b'["a","b","c"]', "2 5 0 0 8"), (b'{"a":1,"b":2}', "2 7 3 0 6")):
            path = self.base / "columns"
            path.write_bytes(doc)
            run = subprocess.run([exe, path], capture_output=True, text=True, timeout=30)
            self.assertEqual((run.returncode, run.stderr), (0, ""))
            self.assertEqual(run.stdout.splitlines(), [refused, refused, good, refused, refused, good, refused, good], doc)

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
