"""Check the copy in which the json.stream kernel reads the end of a text.

The kernel copies up to 512 bytes at the end of a text into its frame and
puts space behind them. That space must not complete a token which the text
cuts off, and nothing else may follow from it: a caller sees the same result,
cursor, state words and columns as from the portable Vela body. differential.py
compares the two, with each text against a protected page on either side, and
Python's parser confirms the verdicts.
"""
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest

from differential import Probe, build, words
from stream_test import events

ROOT = Path(__file__).resolve().parents[3]
SHORT, COPY = 176, 512  # a rest that is copied at once, and the longest copy
COLUMNS = ((600, 600, 600), (16, 16, 8), (2, 2, 1))
# Every kind of token, in both containers.
SAMPLES = (b"[]", b"{}", b"[0.1]", b'{"lat":52.520008,"lon":-13.404954}', b'[true,false,null,"s",{"k":[1,-2.5e3,[]]}]',
           b'{"id":17,"price":19.99,"tags":["a\\n","\\u00e9\\ud83d\\ude00",""],"ok":true}', b"[[1.5,2.5],[3.5,4.5],[5.5,6.5]]",
           b"[[1.5,2.5,3.5],[4.5,5.5,6.5],[7.5,8.5,9.5]]", b"[1, 2, 3.25, 4.5, 6e7]", b' { "a" : [ 1 , 2 ] , "b" : { } } ',
           b"[12345678901234567890123,0.30000000000000004441,1e400]", b"3.25", b'"text"', b"null", b"\n\t[\r\n1\n]\n")
# Documents of one value, or close to one.
VALUES = (b"1", b"0", b"-0", b"-1", b"12", b"01", b"-", b"1e", b"1e5", b"1E+5", b"1.5", b"-2.5e-3", b"1.", b"1e400", b"5e-324", b"0.1", b"9007199254740993", b"1" * 19, b"1" * 31, b"0." + b"7" * 40,
          b"true", b"false", b"null", b"tru", b"nulL", b'""', b'"a"', b'"', b'"\\"', b'"\\n"', b'"\\u00e9\\ud83d\\ude00"', b'"\\ud83d"', '"é京🌊"'.encode(), b'"\x01"')


class StreamEnds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform != "darwin" or os.uname().machine != "arm64":
            raise unittest.SkipTest("the kernels need Apple Silicon")
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.probe = Probe(*build(ROOT, work.name))

    def compare(self, docs, more=0, columns=COLUMNS):
        """Run each text as text and as bytes, in turns against the page in
        front and behind, and return the results of the kernel."""
        docs, results = list(docs), []
        for name, size in (("stream", 16), ("portableStreamBytes", 17), ("streamBytes", 17)):
            cases = [(doc, mode, some) for i, doc in enumerate(docs) for mode, some in ((0, columns[i % len(columns)]), (1 + i % 2, columns[0]))]
            requests = [self.probe.request(name, doc, [0] * 14 + [more, 0] + [0] * (size - 16), *some, mode=mode, salt=i * 0x9E3779B97F4A7C15 % (1 << 64), counts={1: 0, 2: 0, 3: 0})
                        for i, (doc, mode, some) in enumerate(cases)]
            for (doc, mode, some), (kernel, portable, reason) in zip(cases, self.probe.call(requests), strict=True):
                self.assertFalse(reason, (name, doc, mode, some, reason))
                self.assertEqual(kernel[:3], portable[:3], (name, doc, mode, some))
                if name == "stream" and mode:
                    results.append(kernel[1])
        return results

    def calls(self, forms, calls):
        """Calls are (text, state, columns, result), None for any result."""
        for name, size in forms:
            requests = [self.probe.request(name, doc, state[:size], *columns, mode=at % 3, counts={1: 0, 2: 0, 3: 0}) for at, (doc, state, columns, _) in enumerate(calls)]
            for (doc, state, columns, result), (kernel, portable, reason) in zip(calls, self.probe.call(requests), strict=True):
                self.assertFalse(reason, (name, doc, state, columns, reason))
                self.assertEqual(kernel[:3], portable[:3], (name, doc, state, columns))
                if result is not None:
                    self.assertEqual(kernel[:2], ("returned", result), (name, doc, state, columns))

    def verdicts(self, docs):
        docs = list(docs)
        for doc, result in zip(docs, self.compare(docs), strict=True):
            # Python would take some texts with a zero byte for UTF-16.
            self.assertEqual(result, int(b"\0" not in doc and events(doc) != "0"), doc)

    def test_every_cut(self):
        """Each text cut after every byte, alone and behind other values."""
        for head in b"", b"[" + b"7," * 40, b"[" + b'"a long string in front",' * 9, b"[" + b"1.5," * 200:
            tail = b"]" if head else b""
            whole = [head + s + tail for s in SAMPLES]
            self.verdicts(doc[:n] for doc in whole for n in range(len(head), len(doc) + 1))

    def test_cut_tokens(self):
        """Space behind a cut token does not make it whole."""
        cut = [b"-", b"1.", b"1e", b"1e+", b"1.5e-", b"t", b"tru", b"fals", b"nul", b'"', b'"ab', b'"a\\', b'"\\u', b'"\\u12', b'"\\u123', b'"\\ud83d', b'"\\ud83d\\', b'"\\ud83d\\ude0', b"00", b"01", b"+1", b".5", b"\0", b"1\0", b"\x0b"]
        whole = [b"12", b"0", b"-0", b"1.5", b"1e5", b"true", b"false", b"null", b'"ab"', b'"\\u1234"', b"[]", b"{}"]
        frames = [b"", b"[", b"[1,", b'{"k":', b'{"k":1,"l":[[', b"[" + b"3.25," * 60]
        for end in b"", b" ", b"]", b" ]", b"}", b",", b"\n":
            self.verdicts(frame + token + end for frame in frames for token in cut + whole)

    def test_scalar_documents(self):
        """Nothing but space may follow a value outside of containers."""
        ends = [b"", b" ", b"\n\t\r ", b" " * 180, b" " * 520]
        ends += [gap + text for gap in (b"", b" ") for text in (b"1", b"2", b"-", b",", b"]", b"}", b":", b'"', b'"b"', b"[", b"{", b"[]", b"e", b"E5", b"e5e5", b".", b".5",
                                                               b"x", b"true", b"false", b"null", b"\x01", b"\x1f", b"\0", b"\x7f", b"\\", b", 1", b" " * 200 + b"1")]
        fronts = b"", b" ", b"\r\n\t" * 6
        self.verdicts(front + value + end for front in fronts for value in VALUES for end in ends)

    def test_scalar_lengths(self):
        """Lengths around the sizes that the copy takes at once and at most,
        and numbers of several hundred digits."""
        docs = []
        for size in (*range(1, 70), 100, *range(SHORT - 3, SHORT + 4), 300, *range(COPY - 4, COPY + 5), 700, 2200):
            docs += [b"1" * size, b"-" + b"9" * size, b"0." + b"3" * size, b"0." + b"0" * size + b"1", b"1" * size + b".5", b"7" * size + b"e-5", b"1." + b"2" * size + b"E+10",
                     b'"' + b"x" * size + b'"', b'"' + b"\\n" * size + b'"', b'"' + b"x" * size + b'\\u00e9"', b'"' + "é".encode() * size + b'"', b" " * size + b"true", b"null" + b" " * size]
        # And the same behind a space, or with something behind the value. Many
        # tokens there keep the kernel from making a copy first.
        docs += [b" " + doc for doc in docs]
        docs += [doc + end for doc in docs for end in (b",", b" 1", b"\0", b" 1" * 60)]
        self.verdicts(docs)

    def test_cut_scalars(self):
        """The end of the text, or of the longest copy, inside a token."""
        tokens = [b'"ab\\n\\\\\\"\\u00e9\\ud83d\\ude00z"', "\"é京🌊\"".encode(), b"-12.50e+10", b"false"]
        docs = []
        for token in tokens:
            quote = token[:1] == b'"'
            for size in (0, 20, SHORT - 20, COPY - 30, COPY + 20):
                filled = token[:1] + b"y" * size + token[1:] if quote else b" " * size + token
                docs += [filled[:n] for n in range(len(filled) - len(token) + 1, len(filled) + 1)]
        # A character that is cut is no text, so these are only for the two readers of bytes.
        text = [doc for doc in docs if doc.decode(errors="ignore").encode() == doc]
        self.verdicts(text)
        self.calls((("portableStreamBytes", 17), ("streamBytes", 17)), [(doc, [0] * 17, COLUMNS[0], None) for doc in docs])

    def test_scalars_and_more_text(self):
        """A scalar may go on in the next window, or has ended already."""
        docs = [front + value + end for value in VALUES for front in (b"", b" " * 200) for end in (b"", b" ", b" " * 200, b"1", b",", b'"')]
        docs += [front + b'"' + b"\\n" * size + end for front in (b"", b" ") for size in (5, 100, 150, 400) for end in (b"", b'"', b'" ', b'" 1', b"\\", b'"' + b" " * 200, b'"' + b" 1" * 90)]
        docs += [front + value + b" 1" * 300 for front in (b"", b" ") for value in VALUES]
        self.assertEqual(set(self.compare(docs, more=1)), {0, 3})

    def test_scalars_and_full_columns(self):
        """Without room for the value the cursor stays in front of it."""
        calls = []
        for doc, slot, words in ((b'"ab"', 11, 2), (b' "a\\n" ', 11, 2), (b"12", 12, 1), (b" -1.5e3 ", 12, 1), (b"true", 12, 1)):
            for size in (2, 16):
                for left in range(4):
                    state = [0] * 17
                    state[slot] = size - left if size >= left else 0
                    room = size - state[slot]
                    calls.append((doc, state, (size, size, size), 1 if room >= words or doc == b"true" else 2))
        self.calls((("stream", 16), ("portableStreamBytes", 17), ("streamBytes", 17)), calls)

    def test_windows_with_more_text(self):
        """A cut token asks for more where the body does."""
        seen = set()
        for head in b"", b"[" + b"7," * 40, b"[" + b"1.5," * 200:
            docs = [(head + s)[:n] for s in SAMPLES for n in range(len(head), len(head + s) + 1)]
            # A window may also end right behind the document.
            docs += [head + s + b"]" + end for s in SAMPLES for end in (b"", b" ", b"\n" * 300, b"1")]
            seen |= set(self.compare(docs, more=1))
        self.assertEqual(seen, {0, 3})

    def test_end_after_a_pause(self):
        """A caller that was asked for more text may find the end instead. It
        comes back with the same rest and the length that was asked for."""
        docs = [s[:n] for s in SAMPLES for n in range(len(s) + 1)] + [b"[" + b"1.5," * 200 + s + b"]" for s in SAMPLES]
        calls = [(doc, least) for doc in docs for least in (len(doc) + 1, 2 ** 32, 2 ** 64 - 1)]
        for name, size in (("stream", 16), ("portableStreamBytes", 17)):
            requests = [self.probe.request(name, doc, [0] * 15 + [least] + [0] * (size - 16), 64, 64, 300, mode=at % 3, counts={1: 0, 2: 0, 3: 0})
                        for at, (doc, least) in enumerate(calls)]
            for (doc, least), (kernel, _, reason) in zip(calls, self.probe.call(requests), strict=True):
                self.assertFalse(reason, (name, doc, least, reason))
                self.assertEqual(kernel[:2], ("returned", int(events(doc) != "0")), (name, doc, least))

    def test_checked_bytes(self):
        """state[16] counts bytes behind the cursor. It cannot exceed the rest."""
        far = (1 << 32, 1 << 63, 2 ** 64 - 1)
        calls = []
        for doc in (b"[1]", b'["ab",{"k":[]}]', b"[" + b"1.5," * 40 + b"2]", b"[" + b'"abc",' * 90 + b"2]"):
            for front in (b"", b"  ", b"x" * 200):
                n, at = len(doc), len(front) if front[:1] == b"x" else 0
                rest = n + len(front) - at
                calls += [(front + doc, [at] + [0] * 15 + [some], COLUMNS[0], int(some <= rest)) for some in (0, 1, rest - 1, rest, rest + 1, rest + 2, *far)]
        self.calls((("streamBytes", 17),), calls)

    def test_every_length(self):
        """Every length up to a few blocks behind the longest copy, and each
        number of bytes that the copy may start with."""
        rng = random.Random(1)
        tokens = [b"1", b"-22.5", b"0.1", b'"s"', b'"a longer string with \\" in it"', b"true", b"[]", b'{"k":1}', b"1.25", b"13.404954", b"[1.5,2.5]", b"6e7"]
        docs = []
        for size in range(2, 2 * COPY + 2 * SHORT):
            items, used = [], 1
            while True:
                item = rng.choice(tokens)
                if used + len(item) + 1 > size:
                    break
                items.append(item)
                used += len(item) + 1
            doc = b"[" + b",".join(items) + b"]"
            # The missing bytes as space at the front, inside or at the end.
            gap = b" " * (size - len(doc))
            docs += [gap + doc, doc + gap, doc[:-1] + gap + b"]"]
        self.assertEqual({len(doc) for doc in docs}, set(range(2, 2 * COPY + 2 * SHORT)))
        self.verdicts(docs)

    def test_bytes_behind_the_text(self):
        """A byte that is changed close to the end."""
        docs = []
        for s in SAMPLES:
            for at in range(max(0, len(s) - 24), len(s)):
                docs += [s[:at] + bytes([c]) + s[at + 1:] for c in b"\0\x1f \"\\,:[]{}019-+.eEtnx\x7f"]
        self.verdicts(docs)

    def test_distance_from_a_comma(self):
        """The kernel remembers how far numbers stand from their comma, and
        the next text in the copy may have another distance."""
        docs = []
        for gap in (1, 2, 31, 32, 64, 500, 513, 5000, 20000):
            space = b" " * gap
            for count in (1, 2, 9, 40):
                for end in (b"[1.5,2.5],[3.5,4.5]]", b"1.5,2.5]", b"[[1.5,2.5,3.5],[4.5,5.5,6.5]]]", b"1.5," + space + b"2.5]"):
                    docs.append(b"[" + (b"1.5," + space) * count + end)
                    docs.append(b"[" + b"[1.5," * 1 + space + b"2.5]," + (b"[1.5," + space + b"2.5],") * count + end)
        self.verdicts(doc for doc in docs if len(doc) < 60000)

    def test_old_comma_distance(self):
        """A distance from the text in front must not reach into the copy.

        The pair conversion refuses a number that ends before it starts, so an
        old distance never changes a result. It only reads far in front of the
        copy. Here that is below a stack of 64 KB, where nothing is mapped.
        Rows of one number leave the distance as it is, and the one in front
        of 2.5 is the last that the kernel measures before the copy."""
        docs = [b"[[1.5," + b" " * gap + b"2.5]," + b"[5]," * ones + b"[3.5,4.5],[6.5,7.5]]"
                for gap in (70000, 90000, 120000) for ones in (40, 61, 90)]
        requests = [self.probe.request(name, doc, size, 64, 64, 256, mode=mode, counts={1: 0, 2: 0, 3: 0}, small_stack=True)
                    for doc in docs for name, size in (("stream", 16), ("portableStreamBytes", 17)) for mode in (0, 1)]
        for at, (kernel, _, reason) in enumerate(self.probe.call(requests)):
            self.assertFalse(reason, (len(docs[at // 4]), reason))
            self.assertEqual(kernel[:2], ("returned", 1))

    def test_just_below_four_gigabytes(self):
        """Offsets have 32 bits, and so have those of the space behind the
        text. Only the last bytes of these views are mapped. An offset that
        wraps around points four gigabytes in front of the copy.

        The copy is made from the bytes behind the cursor alone. Only a longer
        rest may be read from up to 32 bytes in front of it, which are part of
        the text as well."""
        rows = (b"[[1]]", b"[[1,2,3],[1]]", b"[[1],[2,3]]", b"[[1.5,2.5],[3.5,4.5]]", b"[[1.5,2.5,3.5],[4.5,5.5,6.5]]", b"[1,2,3]", b"[1.5, 2.5, 3.5]",
                b"[" + b"[1.5,2.5]," * 60 + b"[1]]", b"[" + b"1," * 300 + b"1]")
        calls = []
        for whole in rows + tuple(s for s in SAMPLES if s[:1] in (b"[", b"{")):
            # The view goes on behind the first bracket, in a new container.
            new = [2, 1, 1] if whole[:1] == b"{" else [1, 1, 0]
            for end in range(max(1, len(whole) - 60), len(whole) + 1):
                want = int(events(whole[:end]) != "0")
                for below in (1, 2, 3, 5, 9, 15, 16, 17, 5000):
                    calls.append((whole[1:end], new, below, want))
        front = b"[6.5,7.5]," * 4
        requests = [self.probe.request("portableStreamBytes", front * (len(text) >= SHORT) + text, [2 ** 32 - below - len(text), *new] + [0] * 13, 64, 64, 400,
                                       mode=at % 3, salt=at * 0x9E3779B97F4A7C15 % (1 << 64), counts={1: 0, 2: 0, 3: 0}, below=below)
                    for at, (text, new, below, _) in enumerate(calls)]
        for (text, new, below, want), (kernel, _, reason) in zip(calls, self.probe.call(requests), strict=True):
            self.assertFalse(reason, (text, new, below, reason))
            self.assertEqual(kernel[:2], ("returned", want), (text, new, below))
            if want:
                self.assertEqual(words(kernel[3])[0], 2 ** 32 - below, (text, new, below))

    def test_long_number_in_front(self):
        """A number for the exact reader in front of the copy.

        After such a number the walker loads the address of the text from word
        8920 of its frame. In the copy that word was just stored, and SAMPLES
        have their long numbers there. These texts are read from the document
        first, so they need the store at the entry as well. The probe fills
        the stack before each call, with nothing that is a mapped address."""
        long = b"12345678901234567890123"
        docs = [b"[" + long + b"," + b"1," * n + b"1]" for n in (80, 200, 500)]
        docs += [b"[" + long + b"," + b"1," * 200 + long + b"]", b'{"a":' + long + b"," + b'"b":1,' * 90 + b'"c":' + long + b"}"]
        self.assertGreaterEqual(min(map(len, docs)), SHORT)
        self.verdicts(docs)

    def test_values_of_numbers(self):
        """The copy may not change a bit of a number next to the end."""
        rng = random.Random(2)
        for _ in range(3):
            values = [rng.choice((rng.uniform(-1e3, 1e3), rng.randrange(-10 ** 6, 10 ** 6), rng.uniform(-1, 1) * 10.0 ** rng.randrange(-300, 300))) for _ in range(1500)]
            docs = [json.dumps(values[i:i + n]).replace(", ", rng.choice((",", ", "))).encode() for i in range(0, 1400, 7) for n in (1, 2, 3, 7, 20, 50)]
            self.verdicts(docs)

    def test_encoding_of_short_documents(self):
        """The kernel checks the encoding of a short text in its copy, and of a
        longer one before. Put characters, good and bad, at every place. A
        count of checked bytes that ends inside a character is refused."""
        calls = []
        # One to four bytes, where the copy takes the first, middle and last.
        # A count may not go beyond the first bad byte: that is a promise of
        # the caller, and the kernel does not look at it again.
        for byte in range(256):
            one = bytes([byte])
            for doc in (one, b'"' + one, one + b"1", b'"' + one + b'"', b"1" + one + b" ", b'"' + one + b'\x80"', b'"\xc3' + one + b'"', b'"a' + one + b'"', b'"' + one + b'a"'):
                good = next(n for n in range(len(doc), -1, -1) if doc[:n].decode(errors="ignore").encode() == doc[:n] and b"\0" not in doc[:n])
                calls += [(doc, [0] * 16 + [checked], COLUMNS[0], None if checked else int(good == len(doc) and events(doc) != "0")) for checked in range(good + 1)]
        for size in (*range(5, 70), 127, 128, 129, *range(SHORT - 2, SHORT + 3), 190):
            whole = b'["' + b"x" * (size - 4) + b'"]'
            for part in (b"\xff", b"\x80", b"\xc3", b"\xe4\xba", b"\xed\xa0\x80", b"\0", *(c.encode() for c in "é京🌊")):
                good = len(part) > 1 and part.decode(errors="ignore").encode() == part
                for at in range(size - len(part) + 1):
                    doc = whole[:at] + part + whole[at + len(part):]
                    inside = 2 <= at and at + len(part) <= size - 2
                    calls += [(doc, [0] * 16 + [checked], COLUMNS[0], int(good and inside)) for checked in {0, at}]
                    if good:
                        calls += [(doc, [0] * 16 + [at + some], COLUMNS[0], int(inside and some == len(part))) for some in range(1, len(part) + 1)]
        calls += [(b"\0" * n + doc, [0] * 17, COLUMNS[0], 0) for n in (1, 2, 200) for doc in (b"", b"1", b"[1]", b"[" + b"1," * 100 + b"1]")]
        self.calls((("streamBytes", 17),), calls)

    def test_windows_cut_anywhere(self):
        """A window that more text follows may end inside a character. Then
        the count of checked bytes ends in front of it."""
        calls = []
        for size in (SHORT - 20, 260, 700):
            whole = b'["' + b"x" * size + "é京🌊z🌊".encode() + b'",12,"' + "京é".encode() + b'"]'
            for bad in b"", b"\x80", b"\xe4\xba", b"\xf0\x9f\x8c", b"\0":
                for at in {0, 1, 3, 6, 10} if bad else {0}:
                    doc = whole[:size + 2 + at] + bad + whole[size + 2 + at:]
                    for end in range(size, len(doc) + 1):
                        calls += [(doc[:end], [0] * 14 + [1, 0, checked], columns, None) for checked in (0, 1, size) for columns in (COLUMNS[0], COLUMNS[2])]
        self.calls((("streamBytes", 17),), calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
