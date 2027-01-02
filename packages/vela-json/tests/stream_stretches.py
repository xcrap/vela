"""Check the two special loops of the json.stream kernel: one passes over
long plain text, the other checks \\uXXXX escapes without a token for each.

The kernel classifies windows of 32 blocks of 64 bytes. If ten blocks or more
of one window have no token, it flags the blocks with a quote, a backslash or
a control byte in the next window and classifies only those. After a window
with many \\uXXXX it proves most of those in the next one with masks. Each
document here starts with enough of either text to get there. A change then
visits every byte of a block, in the middle and at the edge of a window.
differential.py compares the kernel with the portable Vela body, in all state
words and columns, for texts and for byte views. Python's parser confirms
each verdict.

Four processes share the documents. Each part has to report an answer to all
of its documents, and each test compares a known number of them.
"""
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest

from differential import Probe, build
from stream_test import events

ROOT = Path(__file__).resolve().parents[3]
WINDOW = 2048
# The kernel only starts on a token with at least eight more behind it, and
# the last window of a text is an ordinary one.
TAIL = b',{"n":1.5,"s":"t"},[7],null' * 90 + b"]"
TEXT = b"Plain text, with [brackets] {and} 12 numbers: caf\xc3\xa9, \xe2\x82\xac 5 or ~\x7f! "
ROW = b"1,22,3.5,-4,0,1e3,777777,8 , 9,"
PROCESSES, PART = 4, 500
FORMS = {"stream": 16, "portableStreamBytes": 17}  # words of state


def plain(size, text=TEXT):
    """Exactly size bytes that never end inside a character."""
    body = (text * (size // len(text) + 1))[:size]
    return body.decode(errors="ignore").encode().ljust(size, b"x")


def setUpModule():
    global probe, pool
    if sys.platform != "darwin" or os.uname().machine != "arm64":
        raise unittest.SkipTest("the kernels need Apple Silicon")
    work = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(work.cleanup)
    probe = Probe(*build(ROOT, work.name))
    pool = ProcessPoolExecutor(PROCESSES, multiprocessing.get_context("spawn"))
    unittest.addModuleCleanup(pool.shutdown, cancel_futures=True)


def compare(probe, docs):
    """Compare one part in a process of its own. Return the number of valid
    documents, the number of answers for each form and what is wrong."""
    verdicts = [events(doc) != "0" for doc in docs]
    answers, problems = dict.fromkeys(FORMS, 0), []
    for name, words in FORMS.items():
        requests = [probe.request(name, doc, words, 900, 900, 1800, mode=at % 3, counts={1: 0, 2: 0, 3: 0}) for at, doc in enumerate(docs)]
        for doc, valid, (kernel, _, reason) in zip(docs, verdicts, probe.call(requests)):
            answers[name] += 1
            if reason or kernel[:2] != ("returned", int(valid)):
                # Show the part behind the first plain text.
                problems.append((name, doc[WINDOW - 70:-len(TAIL)], reason or f"{kernel[:2]}, but valid is {valid}"))
    return sum(verdicts), answers, problems


class Windows(unittest.TestCase):
    """Documents of several windows, for the kernel and the portable body."""

    def run_all(self, docs, number, fewest):
        """Compare number documents, with at least fewest of each verdict."""
        self.assertEqual(len(docs), number)
        parts = [docs[first:first + PART] for first in range(0, number, PART)]
        started = [pool.submit(compare, probe, part) for part in parts]
        self.addCleanup(lambda: [part.cancel() for part in started])
        good, total = 0, dict.fromkeys(FORMS, 0)
        for part, result in zip(parts, started, strict=True):
            valid, answers, problems = result.result()
            self.assertFalse(problems, problems[:3])
            self.assertEqual(answers, dict.fromkeys(FORMS, len(part)))
            good += valid
            for name in FORMS:
                total[name] += answers[name]
        self.assertEqual(total, dict.fromkeys(FORMS, number))
        self.assertGreaterEqual(good, fewest)
        self.assertGreaterEqual(number - good, fewest)


class Stretches(Windows):
    def test_changes_in_a_string(self):
        """One change at each place of the last block of a stretch."""
        changes = [b"\t", b"\n", b"\r", b"\x01", b"\x1f", b'"', b"\\", b"\\n", b'\\"', b"\\\\", b'\\\\"', b"\\x",
                   b"\\u0041", b"\\ud83d\\ude00", b"\\ud83d", b"\\u00g1", b'",1,"', b'","', b'",1 2,"', b'"]', b"\x20\x21\x23\x5b\x5d\x7f"]
        docs = []
        # The first block of a window, one in the middle and the last one.
        for block in (WINDOW, WINDOW + 7 * 64, 2 * WINDOW - 64, 2 * WINDOW):
            for at in range(-1, 65):
                head = b'["' + plain(block + at - 2)
                docs += [head + change + plain(700) + b'"' + TAIL for change in changes]
        self.run_all(docs, 5544, 2000)

    def test_short_stretches(self):
        """Every block of a window may hold a change or be skipped."""
        rng = random.Random(3)
        good = [b"\\n", b'\\"', b"\\\\", b"\\u00e9", b'","', b'",12,"', b'":true,"', b'",[1,2,3],"']
        bad = [b"\t", b"\x02", b"\\", b'"', b"\\u12"]
        # A change may replace any byte, so the text has only ASCII.
        text = bytes(byte for byte in TEXT if byte < 128)
        docs = []
        for _ in range(3000):
            body, share = bytearray(plain(WINDOW)), rng.choice((.05, .2, .5))
            for _ in range(rng.randrange(33, 130)):
                body += plain(64, text)
                if rng.random() < share:
                    change = rng.choice(good if rng.random() < .995 else bad)
                    # Often across the edge of two blocks.
                    at = len(body) - rng.choice((0, 1, 2, rng.randrange(64)))
                    body[at:at + len(change)] = change
            docs.append(b'["' + body + b'"' + TAIL)
        self.run_all(docs, 3000, 300)

    def test_state_over_a_stretch(self):
        """An escape across the edge of a block, skipped blocks, and then a
        change in the first byte of a block. Only the change may count."""
        first = (b"n", b'"', b"\\", b"u0041", b"\t", b"x")
        then = (b"", b'",1,"', b'"],"', b"\\n", b"\x01", b"\\", b"t")
        docs = []
        for blocks in (1, 2, 5, 30, 31, 32, 33, 70):
            for block in range(0, 32, 3):
                head = b'["' + plain(WINDOW + 64 * block + 61) + b"\\"
                for a in first:
                    middle = a + plain(64 * blocks - len(a), b"plain text ")
                    docs += [head + middle + b + plain(1500) + b'"' + TAIL for b in then]
        self.run_all(docs, 3696, 500)

    def test_rows_beside_strings(self):
        """Blocks of numbers or spaces hold no quote either."""
        faults = [b",,", b"1 2", b"01", b"1.", b"tru", b"]", b"{", b":", b'"', b"\\", b"\x01", b"-", b"[1]", b"\n", b"true", b" " * 9]
        docs = []
        for start in range(0, 64, 9):
            for size in (64, 200, 1000, 2100):
                head = b'["' + plain(WINDOW + 400 + start) + b'",[' + plain(size, ROW) + b"1"
                # Strings on both sides, and no more numbers than columns hold.
                for fault in faults:
                    for at in (0, 31, 64, 127):
                        docs.append(head + b"," * (fault[0] not in b",]:") + fault + b"," + plain(at, ROW) + b'2],"' + plain(900) + b'"' + TAIL)
                docs += [head + b'],"' + plain(900) + b'"' + TAIL, head + b'],"' + plain(900) + b"\x01" + TAIL,
                         head + b"]" + b" " * 300 + b',"' + plain(900) + b'"' + TAIL]
        self.run_all(docs, 2144, 50)

    def test_end_of_the_text(self):
        """A stretch that reaches the end, closed or not."""
        docs = []
        for size in range(3 * WINDOW - 200, 3 * WINDOW + 200):
            text = plain(size)
            docs += [b'["' + text + end for end in (b'"]', b'"', b"", b"\\", b'\\"]', b'\t"]', b'"]]', b'", 1]', b'\\n"]')]
        self.run_all(docs, 3600, 1000)


def codes(size, text="Привет, мир: 京都 é ", shift=0):
    """Exactly size bytes of text in which every other character is a code."""
    units = ["\\u%04x" % ord(c) if ord(c) > 127 else c for c in text]
    body, at = "", shift
    while len(body) + len(units[at % len(units)]) <= size:
        body += units[at % len(units)]
        at += 1
    return body.ljust(size, "x").encode()


class Codes(Windows):
    def test_changes_between_codes(self):
        """One change at each place of a block, with codes on both sides."""
        changes = [b"\\u0000", b"\\u0005", b"\\u0500", b"\\u5050", b"\\u0001", b"\\uABCD", b"\\uFfFf", b"\\ud7ff", b"\\uE000", b"\\uD55c",
                   b"\\ud800", b"\\uDBFF", b"\\udc00", b"\\uDFFF", b"\\ud83d\\ude00", b"\\uDBFF\\uDFFF", b"\\ude00\\ud83d", b"\\ud83d\\u0041",
                   b"\\ud83d\\ud83d\\ude00", b"\\ud83d\\n", b"\\ud83dx", b"\\ud83d\\uDE0", b"\\p0041", b"\\U0041", b"\\50041", b"\\\\u004", b"\\\\\\u0041",
                   b"\\\\\\u004", b"\x01u0041", b"\x15\\u0041", b"\\\x01u0041", b"\\u\\u0041", b"\\n", b'\\"', b"\\", b"\t", b"\x1f", b'"', b'","', b'","\\u0041',
                   b'","\\n\\u0041', b'",12,"', b'",\\u0041,"', b'"\\u0041"',
                   # At the start of a block too the second escape is not the first.
                   b"\\n\\udc00", b"\\n\\uD83D", b"\\n\\ud83d\\ude00", b"\\n\\u0000", b'\\"\\uDFFF']
        docs = []
        for block in (WINDOW + 7 * 64, 2 * WINDOW - 64):
            for at in range(64):
                head = b'["' + codes(block + at - 2)
                docs += [head + change + codes(600, shift=at) + b'"' + TAIL for change in changes]
        self.run_all(docs, 6272, 1500)

    def test_every_wrong_digit(self):
        """Each byte in place of each digit, and of the u."""
        docs = []
        for byte in range(1, 128):
            for place in range(1, 6):
                code = b"\\u4fA9"[:place] + bytes([byte]) + b"\\u4fA9"[place + 1:]
                for at in (3 + byte % 50, 56 + place, 57 + byte % 7):
                    docs.append(b'["' + codes(WINDOW + 10 * 64 + at - 2) + code + codes(300) + b'"' + TAIL)
        for bad in ("é", "京", "😀"):
            for at in range(64):
                docs.append(b'["' + codes(WINDOW + at) + b"\\u00" + bad.encode() + codes(300) + b'"' + TAIL)
        self.run_all(docs, 2097, 200)

    def test_every_code(self):
        good = [code for code in range(1, 0x10000) if not 0xd800 <= code < 0xe000]
        docs = []
        for first in range(0, len(good), 200):
            form = ("\\u%04x", "\\u%04X")[first // 200 % 2]
            docs.append(b'["' + codes(WINDOW) + "".join(form % code for code in good[first:first + 200]).encode() + b'"' + TAIL)
        for code in [0, *range(0xd800, 0xe000)]:
            docs.append(b'["' + codes(WINDOW + 128 + code % 64) + b"\\u%04x" % code + codes(300) + b'"' + TAIL)
        self.run_all(docs, 2367, 300)

    def test_first_escape_of_each_string(self):
        """Only it says that the string has any."""
        rng = random.Random(5)
        parts = ["\\u0431", "\\u4eac", "\\u0431\\u0432", "a", "bcd", " text without an escape ", "\\n", "\\\"", "\\\\", "\\ud83d\\ude00", "é"]
        bad = ["\\ud83d", "\\u0000", "\\u12", "\t", "\\x"]
        docs = []
        for _ in range(3000):
            out, size = ['["', codes(WINDOW).decode(), '"'], 0
            while size < 5000:
                string = "".join(rng.choices(parts, k=rng.choice((0, 1, 1, 2, 3, 20))))
                if rng.random() < .002:
                    string += rng.choice(bad)
                out.append(rng.choice((",", " , ", ",\n")) + '"' + string + '"')
                size += len(string) + 3
            docs.append("".join(out).encode() + TAIL)
        self.run_all(docs, 3000, 300)

    def test_pair_at_the_last_offsets(self):
        """The kernel keeps the last eight offsets of a window until it has
        read the next one, so that may happen between the halves of a pair."""
        heads = (codes, plain, lambda size: (b"line\\n" * size)[:size // 6 * 6].ljust(size, b"x"))
        pairs = (b"\\ud83d\\ude00", b"\\uDBFF\\uDFFF", b"\\ud83d\\u0041", b"\\ud83d\\ud83d", b"\\ud83d\\n....", b"\\ud83d......")
        # Losing the offset of an escape shows nothing, that of a quote does.
        ends = [b"\\n" * n for n in range(14)] + [b'"' + b',""' * n + b',"' + b"\\n" * odd for n in range(5) for odd in (0, 1)]
        docs = []
        for head in heads:
            for end in ends:
                for space in (0, 1, 5, 40, 64, 130):
                    for pair in pairs:
                        last = pair + end + b"x" * space
                        docs.append(b'["' + head(3 * WINDOW - 2 - len(last)) + last + codes(3000) + b'"' + TAIL)
        self.run_all(docs, 2592, 400)

    def test_end_of_the_text(self):
        docs = []
        for size in range(3 * WINDOW - 150, 3 * WINDOW + 150):
            text = codes(size)
            docs += [b'["' + text + end for end in (b'"]', b'"', b"", b"\\", b"\\u", b"\\u00", b'\\u0041"]', b'\\ud83d"]', b'\\u004"]', b'", 1]')]
        self.run_all(docs, 3000, 600)


if __name__ == "__main__":
    unittest.main()
