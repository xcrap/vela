"""Check each validation rule of json.stream on its own.

Every test breaks one rule. The documents run through the Apple Silicon
kernel and through the portable Vela body. The kernel leaves short documents
and the last tokens to that body, so each fragment also appears deep inside a
longer document, at changing offsets from a 64-byte block. differential.py
supplies the two programs and the reference reader that confirms each verdict.

VALIDATION.md lists the rules with the names of these tests.
"""
import os
from pathlib import Path
import sys
import tempfile
import unittest

from differential import Invalid, Probe, build, read, totals, words

ROOT = Path(__file__).resolve().parents[3]
TAIL = b",".join([b'{"n":1.5,"s":"t"}', b"[7]", b"null"] * 16)
SHIFTS = (0, 1, 15, 31, 47, 62, 63)
MALFORMED = 6  # state[1] after a failure


def places(value, shifts):
    """Put a value alone, in both containers and far from either end."""
    yield value
    yield b"[" + value + b"]"
    yield b'{"k":' + value + b"}"
    for shift in shifts:
        head = b'"' + b"x" * shift + b'"'
        yield b"[" + head + b"," + value + b"," + TAIL + b"]"
        yield b'{"h":' + head + b',"k":' + value + b',"t":[' + TAIL + b"]}"


def valid(doc):
    """The verdict of the reader written from RFC 8259."""
    try:
        return totals(read(doc)[0]) is not None
    except Invalid:
        return False


def quoted(*bodies):
    """Each body as a string and as a key."""
    for body in bodies:
        yield b'"' + body + b'"'
        yield b'{"' + body + b'":0}'


class StreamRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform != "darwin" or os.uname().machine != "arm64":
            raise unittest.SkipTest("the kernels need Apple Silicon")
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.probe = Probe(*build(ROOT, work.name))

    def run_all(self, cases):
        """Cases are (document, state, columns, result), True for valid."""
        # Each case runs twice, with the buffers against the page before them
        # and the page after them. Zero counts let each form read the whole text by itself, without
        # skipped tokens, partly used columns or a text cut into windows.
        cases = [case for case in cases for _ in range(2)]
        requests = [self.probe.request("stream", doc, state, *columns, mode=i // 2 % 3, salt=i % 2 * (31 << 20), counts={1: 0, 2: 0, 3: 0})
                    for i, (doc, state, columns, _) in enumerate(cases)]
        problems = []
        for (doc, state, columns, good), (kernel, portable, reason) in zip(cases, self.probe.call(requests)):
            for form, (outcome, result, _, data) in (("kernel", kernel), ("portable", portable)):
                size = state if isinstance(state, int) else len(state)
                # A failure is final. Arrays that are too short stay as they are.
                final = good or size < 16 or columns[0] < 2 or columns[1] < 2 or not columns[2] or words(data)[1] == MALFORMED
                if (outcome, result) != ("returned", int(good)) or not final:
                    problems.append(f"{form} {outcome} {result}, expected {int(good)}: {doc[:300]!r} {state} {columns}")
            if reason:
                problems.append(f"{reason}: {doc[:300]!r} {state} {columns}")
        self.assertFalse(problems, f"{len(problems)} problems, first ones:\n" + "\n".join(problems[:4]))

    def documents(self, docs, good):
        cases = []
        for i, doc in enumerate(docs):
            self.assertEqual(valid(doc), good, doc)
            cases.append((doc, 16, ((16, 16, 8), (64, 64, 64), (2, 2, 1))[i % 3], good))
        self.run_all(cases)

    def adjacent(self, values, good=(b"1",)):
        """Each value before a separator of every kind, with and without a space."""
        spots = (b"[_]", b"[_ ]", b"[_,2]", b"[_ ,2]", b'{"a":_}', b'{"a":_ }', b'{"a":_,"b":2}', b'{"a":_ ,"b":2}')
        self.rule([s.replace(b"_", v) for s in spots for v in values], [s.replace(b"_", v) for s in spots for v in good], (0, 50))

    def rule(self, bad, good, shifts=SHIFTS):
        self.documents([doc for value in bad for doc in places(value, shifts)], False)
        self.documents([doc for value in good for doc in places(value, shifts)], True)

    def test_whitespace(self):
        spots = (b"[_1]", b"[1_]", b"[1_,2]", b"[1,_2]", b"[_]", b"{_}", b'{_"a":1}', b'{"a"_:1}', b'{"a":_1}', b'{"a":1_}', b'{"a":1_,"b":2}',
                 b'{"a":1,_"b":2}', b'["a"_]', b"[[]_]")
        space = (b" ", b"\t", b"\n", b"\r", b" \r\n\t ")
        other = [bytes([c]) for c in (*range(1, 32), 127) if c not in b"\t\n\r"] + [c.encode() for c in "\u0085\u00a0\u2003\u2028\ufeff"]
        self.rule([s.replace(b"_", c) for s in spots for c in other], [s.replace(b"_", c) for s in spots for c in space], (0, 30, 63))

    def test_commas(self):
        self.rule([b"[1,]", b"[1 , ]", b"[,1]", b"[,]", b"[1,,2]", b'["s",]', b"[[1],]", b'[{"a":1},]', b"[true,]",
                   b'{"a":1,}', b'{"a":1 , }', b'{,"a":1}', b"{,}", b'{"a":1,,"b":2}', b'{"a":"s",}', b'{"a":[],}', b'{"a":{},}', b'{"a":null,}',
                   b"[1 2]", b'["a" "b"]', b'["a""b"]', b"[[][]]", b"[[] []]", b"[1[2]]", b"[[1]2]", b"[{}{}]", b'[1"a"]', b"[true false]",
                   b'{"a":1 "b":2}', b'{"a":1"b":2}', b'{"a":"s" "b":2}', b'{"a":[]"b":2}', b'{"a":{} "b":2}', b"[1:2]", b"[1 :2]", b"[1;2]", b"[1 ;2]",
                   b"[1 x 2]", b"[1 2 3]", b"[1 x]", b"[[] : []]", b'["s" ;"t"]',
                   b'{"a":1:2}', b'{"a":1 :"b":2}', b'{"a":1 x "b":2}', b'{"a":1 2 "b":2}', b'{"a":1;"b":2}', b'{"a":1 |"b":2}'],
                  [b"[1,2]", b"[1 , 2]", b'{"a":1,"b":2}', b'{"a":1 , "b":2}', b"[[],[]]", b"[{},{}]", b'{"a":[],"b":{}}'])

    def test_colons(self):
        self.rule([b'{"a" 1}', b'{"a"}', b'{"a" }', b'{"a",1}', b'{"a" ,1}', b'{"a"1}', b'{"a"::1}', b'{"a" : :1}', b'{"a":}', b'{"a": }', b"{:1}",
                   b'{"a"=1}', b'{"a" ;1}', b'{"a" "b"}', b'{"a""b"}', b'{"a" [1]}', b'{"a"[1]}', b'{"a"{"b":1}}', b'{"a":1,"b"}', b'{"a":1,"b" 2}', b'{"a" ,"b"}', b'{"a" x 1}', b'{"a"x :1}', b'{"a" [ 1}', b'{"a" 2 1}',
                   b'{"a\\n" 1}', b'{"a\\n",1}'],
                  [b'{"a":1}', b'{"a" : 1}', b'{"a\\n" :1}'])

    def test_keys_are_strings(self):
        self.rule([b"{1:2}", b"{true:1}", b"{null:1}", b"{a:1}", b"{'a':1}", b"{[]:1}", b"{{}:1}", b"{-:1}", b'{"a":1,2:3}', b'{"a":1,b:2}',
                   b'{"a":1,[]:2}', b'{"a":1,{}:2}', b'{"a":1,2"b":3}', b'{2"b":3}', b'{"a":1,null:2}', b'{"a":1, 2:3}'],
                  [b'{"":1}', b'{"a":1,"a":2}'])

    def test_brackets(self):
        self.rule([b"[1}", b"[1 }", b"[}", b"[ }", b'{"a":1]', b'{"a":1 ]', b"{]", b"{ ]", b'["s"}', b'{"a":"s"]', b"[[1}]", b'{"a":{"b":1]}', b"[[]}", b'{"a":[]]'],
                  [b"[]", b"{}", b"[ ]", b"{ }", b"[[]]", b'{"a":{}}'])

    def test_unclosed(self):
        whole = b'{"a":[1,"s\\n",{"b":[true,-2.5e3]}],"c":{"d":null}}'
        long = b"[" + TAIL + b",["
        docs = [whole[:n] for n in range(len(whole))] + [b"[" + TAIL + b"," + whole[:n] for n in range(len(whole))]
        docs += [long, long + b"]", long + b"1,", b"[" + TAIL + b',"' + b"x" * 300, b'{"' + b"x" * 300, b"", b" " * 300]
        self.documents(docs, False)
        self.documents([whole, long + b"]]"], True)

    def test_end_of_document(self):
        docs = [b"1", b'"s"', b"[]", b"{}", b"true", b"[" + TAIL + b"]", b'{"k":[' + TAIL + b"]}"]
        extra = (b"1", b",", b"]", b"}", b":", b'"', b'"s"', b"x", b"[]", b"{}", b"\x0b", b"\xc2\xa0", b"[" + TAIL + b"]")
        self.documents([doc + gap + more for doc in docs for gap in (b" ", b"\n" * 200) for more in extra], False)
        self.documents([gap + doc + gap for doc in docs for gap in (b"", b" ", b"\n\t\r " * 60)], True)

    def test_depth(self):
        def nested(depth, kind, inner):
            opening = {"[": b"[", "{": b'{"k":', "both": b'[{"k":'}[kind]
            closing = {"[": b"]", "{": b"}", "both": b"}]"}[kind]
            n = depth // (2 if kind == "both" else 1)
            extra = depth - n * (2 if kind == "both" else 1)
            return b"[" * extra + opening * n + inner + closing * n + b"]" * extra
        for inner in (b"1", b'"s"', b"1" + b" " * 300):
            for kind in ("[", "{", "both"):
                self.documents([nested(n, kind, inner) for n in (1, 63, 64, 65, 126, 127, 128)], True)
                self.documents([nested(n, kind, inner) for n in (129, 130, 192, 256)], False)
        for opening, closing in ((b"[", b"]"), (b'{"k":', b"}")):
            for last in (b"[]", b"{}", b"[1]", b'{"a":1}'):
                for depth in (126, 127, 128, 129):
                    doc = b"[" * depth + last + b"," + TAIL + b"]" * depth
                    # The objects in TAIL need one more level as well.
                    self.documents([doc], depth <= 127)

    def test_literals(self):
        bad = [b"nan", b"NaN", b"Infinity", b"-Infinity", b"undefined", b"'a'", b"t", b"f", b"n", b"x", b"/", b"\\", b"\x7f", b"truefalse", b"true1", b"null0", b"false\"\""]
        for word in (b"true", b"false", b"null"):
            for i in range(len(word)):
                bad += [word[:i] + c + word[i + 1:] for c in (b"x", b"\x01", word[i:i + 1].upper())]
                bad += [word[:i] + b"]", word[:i] + word[i + 1:], word[:i] + b" " + word[i:] if i else word + b"x", word[:i] + word[i:i + 1] + word[i:]]
        self.rule(bad, [b"true", b"false", b"null"])
        self.adjacent([word + c for word in (b"true", b"false", b"null", b'"s"', b"[]", b"{}") for c in (b"x", b"0", b"\x01", b";", b"|", "é".encode())],
                      [b"true", b"false", b"null", b'"s"', b"[]", b"{}"])

    def test_control_bytes(self):
        bodies = [b"x" * at + bytes([c]) + b"y" * 3 for c in range(1, 32) for at in (0, 11, 12, 13, 40)]
        bodies += [b"\\n" + bytes([c]) for c in range(1, 32)] + [bytes([c]) + b"\\n" for c in range(1, 32)]
        self.rule(quoted(*bodies), quoted(b"\x7f", b" ", "\u0080é京🌊".encode() * 5), (0, 40, 63))

    def test_zero_bytes(self):
        """No string holds a zero byte, but the bytes that json.streamBytes
        reads can. Put one at every place of a text with every kind of token."""
        rows = b",".join([b"[1,2]", b"[3 , 4]", b"[-5.25,6.5]", b"[1,2,3]", b"[ 4, 5 ,6 ]", b"[7e1,8E2,9e3,10e4]", b"[1.5e-3,-2e5]"] * 2)
        texts = [b"[" + rows + b"]",
                 b'{"flat":[1,22,333,4444,0.5,-0,12345678901234567890123,1e300,4e-320],"words":[true,false,null , true],"none":[],"no":{ }}',
                 b'{"text":["","a","\\n","\\u00e9\\ud83d\\ude00","' + b"x" * 70 + b'" , "' + "é京🌊".encode() + b'"],"k\\"ey" : "v","":{"a":{"b":[[[{}]]]}}}']
        docs = []
        for body in texts:
            self.documents([b"[" + body + b"," + TAIL + b"]"], True)
            for at in range(len(body) + 1):
                # Four places in a block of 64 bytes, different ones each time.
                for shift in range(at % 5, 64, 16):
                    head = b"[" + b" " * shift + body[:at] + b"\0"
                    docs += [head + body[at:] + b"," + TAIL + b"]", head + body[at + 1:] + b"," + TAIL + b"]"]
            # The last byte of the text, and the last that a kernel reads.
            docs += [body[:at] + b"\0" for at in range(len(body) + 1)]
        whole = b"[" + texts[0] + b"," + TAIL + b"]"
        docs += [whole[:at] + b"\0" + whole[at + gap:] for at in range(len(whole) - 260, len(whole) + 1) for gap in (0, 1)]
        self.documents(docs, False)

    def test_escape_letters(self):
        known = b'"\\/bfnrtu'
        self.rule(quoted(*(pad + b"\\" + bytes([c]) + b"z" for c in range(1, 128) if c not in known for pad in (b"", b"x" * 14)), "\\é".encode()),
                  quoted(*(pad + b"\\" + bytes([c]) + b"z" for c in known[:-1] for pad in (b"", b"x" * 14))), (0, 45, 63))

    def test_hex_digits(self):
        good = b"0123456789abcdefABCDEF"
        def each(codes):
            return [b"\\u" + b"12ab"[:at] + bytes([c]) + b"12ab"[at + 1:] for at in range(4) for c in codes]
        short = [b"\\u", b"\\u1", b"\\u12", b"\\u123", b"\\u123 ", b"\\U0041", b"\\u{41}", b"\\u+123", "\\u12é".encode()]
        bad = [c for c in range(32, 127) if c not in good and c not in b'"\\']
        self.rule(quoted(*each(bad), *short), quoted(*each(good)), (0, 62))

    def test_escaped_nul(self):
        self.rule(quoted(b"\\u0000", b"a\\u0000b", b"x" * 30 + b"\\u0000", b"\\n\\u0000\\n"), quoted(b"\\u0001", b"\\u0100", b"\\\\u0000"))

    def test_surrogates(self):
        low = [b"\\udc00", b"\\udfff", b"\\uDE00x", b"\\udc00\\ud800", b"\\n\\udc00\\n"]
        high = [b"\\ud800", b"\\udbff", b"\\ud800x", b"\\ud800" + b"x" * 30, b"\\ud800\\n", b"\\ud800\\u0041", b"\\ud800\\ud800", b"\\ud800\\udbff",
                b"\\ud800\\ue000", b"\\ud800udc00", b"\\ud800\\\\udc00", b"\\ud800\\/udc00", b"\\ud800\\ndc00", b"\\ud800\\tdc00", b"\\ud800\\udc0",
                b"\\ud800\\udc0g", b"\\ud800\\u", b"\\ud800\\ndc00\\n", b"\\ud800  dc00\\n"]
        self.rule(quoted(*low, *high), quoted(b"\\ud800\\udc00", b"\\uDBFF\\uDFFF", b"x\\ud83c\\udf0ay", b"\\ud7ff\\ue000"))

    def test_number_grammar(self):
        bad = [b"01", b"-01", b"00", b"-00", b"01.5", b"-01.5", b"00.5", b"1.", b"-1.", b"1.e5", b"1.x", b".5", b"-.5", b"-", b"+1", b"--1", b"-+1", b"1e", b"1e+",
               b"1E-", b"1.5e", b"1.5e+", b"0e", b"0.1e", b"1e1.5", b"1.2.3", b"1..2", b"0x10", b"1_0", b"1a", b"1-", b"1+1", b"- 1", b"1 .5", b"1. 5", b"-e1", b"1ee5",
               b"1e+-1", b"-true", b'-"a"', b"-[1]", b"1/2", b"1f"]
        bad += [sign + b"7" * n + end for sign in (b"", b"-") for n in range(1, 24) for end in (b".", b"e", b".e1", b"x", b".5.")]
        bad += [b"0" + b"7" * n + end for n in range(1, 24) for end in (b"", b".5", b"e1")]
        good = [b"0", b"-0", b"0.5", b"-0.5", b"10", b"1.5e3", b"1.5E+3", b"15e3", b"15E-3", b"0e0", b"-0.0e-0"]
        good += [b"7" * n + end for n in range(1, 24) for end in (b"", b".5", b"e1", b".25E-1")]
        self.rule(bad, good, (0, 50))
        self.adjacent([b"1x", b"1.5x", b"12-", b"1.5.5", b"1e5x", b"01", b"1.", b"1e", b"-"], [b"1", b"1.5", b"1e5", b"1.5e5"])

    def test_number_range(self):
        self.rule([b"1e309", b"-1e309", b"1e999", b"-1.5E+999", b"1.8e308", b"1.7976931348623159e308", b"1e99999999999999999999", b"1" + b"0" * 309, b"1" + b"0" * 309 + b".5"],
                  [b"1.7976931348623157e308", b"-1.7976931348623158e308", b"1e308", b"1e-999", b"0e999", b"1e-99999999999999999999", b"1" + b"0" * 308])

    # ---- The state belongs to the caller. Each case changes one thing in a
    # state from which the reader would otherwise accept the rest of the text.
    def states(self, cases, columns=(16, 16, 8)):
        self.run_all([(doc, state, columns, good) for doc, state, good in cases])

    ITEMS = b"1,2.5," * 60 + b"3"
    ARRAY = b"[" + ITEMS + b"]"

    @staticmethod
    def state(cursor=0, phase=0, depth=0, kinds=0, outer=0, used=(0, 0, 0), more=0, least=0):
        return [cursor, phase, depth, kinds, outer, 0, 0, 0, 0, 0, *used, 0, more, least]

    def test_state_cursor(self):
        n = len(self.ARRAY)
        far = (n + 1, n + 8, n + (1 << 32), 1 << 32, 1 << 63, (1 << 64) - 1)
        self.states([(self.ARRAY, self.state(at), False) for at in far] +
                    [(self.ARRAY, self.state(at, 1, 1), False) for at in far] +
                    [(self.ARRAY, self.state(), True), (self.ARRAY, self.state(1, 1, 1), True), (b"xyz" + self.ARRAY, self.state(3), True)])

    def test_state_position(self):
        n = len(self.ARRAY)
        unknown = (5, 6, 7, 8, 1 << 32, 1 << 63, (1 << 64) - 1)
        self.states([(self.ARRAY, self.state(0, phase), False) for phase in (1, 2, 3, 4, *unknown)] +
                    # After the first item, where position 4 is the right one.
                    [(text, self.state(2, phase, 1), phase == 4) for text in (self.ARRAY, b"[1 ," + self.ITEMS + b"]") for phase in (0, 1, 2, 3, 4, *unknown)] +
                    [(self.ARRAY, self.state(1, 7, 1), False), (self.ARRAY, self.state(n, 5, 1), False), (self.ARRAY, self.state(n - 1, 5), False),
                     (self.ARRAY, self.state(n, 5), True), (self.ARRAY, self.state(n, 4), True)])

    def test_state_position_against_container(self):
        # Position 1 may close an array, 2 and 3 expect a key.
        close = b"[{]," + self.ITEMS + b"]"
        key = b'["k":1,' + self.ITEMS + b"]"
        empty = b"[[}," + self.ITEMS + b"]"
        self.states([(close, self.state(2, 1, 2, 1), False), (key, self.state(1, 3, 1), False), (key, self.state(1, 2, 1), False),
                     (empty, self.state(2, 2, 2), False), (self.ARRAY, self.state(0, 1), False),
                     (b"[[]," + self.ITEMS + b"]", self.state(2, 1, 2), True), (b"[{}," + self.ITEMS + b"]", self.state(2, 2, 2, 1), True)])

    def test_state_depth(self):
        def text(depth):
            return self.ITEMS + b"]" * depth
        self.states([(text(n), self.state(0, 0, n), True) for n in (1, 63, 64, 65, 127, 128)] +
                    [(text(n), self.state(0, 0, n), False) for n in (129, 130, 192)] +
                    [(text(1), self.state(0, 0, n), False) for n in (1 << 32, 1 << 63, (1 << 64) - 1)])

    def test_state_kinds_above_depth(self):
        cases = []
        for depth in (1, 2, 62, 63, 64, 65, 126, 127):
            text = self.ITEMS + b"]" * depth
            cases.append((text, self.state(0, 0, depth), True))
            for bit in {depth, depth + 1, 64, 127}:
                if bit >= depth and bit < 128:
                    kinds = 1 << bit
                    cases.append((text, self.state(0, 0, depth, kinds & ((1 << 64) - 1), kinds >> 64), False))
        self.states(cases)
        self.states([(self.ARRAY, self.state(kinds=1), False), (self.ARRAY, self.state(outer=1), False)])

    def test_state_used_words(self):
        doc = b"[" + b",".join([b'{"k":"s","n":1}'] * 30) + b"]"
        columns = (16, 16, 8)
        cases = [(doc, self.state(), True)]
        for i, size in enumerate(columns):
            for count in (size + 1, size + 2, 1 << 32, 1 << 61, (1 << 61) + 1, 1 << 63, (1 << 64) - 1):
                used = [0, 0, 0]
                used[i] = count
                cases.append((doc, self.state(used=used), False))
        self.states(cases, columns)

    def test_windows(self):
        """Result 3 asks for more text. It never excuses text that is wrong."""
        more = self.state(more=1)
        head = b"[" + TAIL + b","
        cut = [b"", b"1", b"1,", b"-", b"1.", b"1e", b"tr", b'"ab', b'"a\\', b'"\\u12', b'"\\ud800', b'"\\ud800\\u', b'{"a"', b'{"a":', b"[", b"[[],"]
        cut += [b"}"]  # Fewer than five bytes at the end are judged with the next window.
        wrong = [b"1 2", b",", b"1,,", b"}" + b" " * 8, b"1}", b'"a\x01', b'"\\q' + b"x" * 20, b'"\\udc00' + b"x" * 20, b"trux ", b"01,", b"1.,", b"1e,", b"1e999,", b'{"a",', b"{1", b'{"a" 1',
                 b"[" * 128]
        self.states([(before + text, more, 3) for before in (b"[", head) for text in cut] +
                    [(before + text, more, 0) for before in (b"[", head) for text in wrong] + [(self.ARRAY + b" 1", more, 0)])
        n = len(self.ARRAY)
        self.states([(self.ARRAY, self.state(more=flag), 0) for flag in (2, 1 << 32, 1 << 63, (1 << 64) - 1)] +
                    # A window has to bring more text than the last one left.
                    [(self.ARRAY, self.state(more=1, least=least), 0) for least in (n + 1, n + 2, (1 << 64) - 1)] +
                    [(self.ARRAY, self.state(1, 1, 1, more=1, least=n), 0), (self.ARRAY, self.state(more=1, least=n), 3)])

    def test_short_arrays(self):
        good = (16, (2, 2, 1))
        bad = [(n, (16, 16, 8)) for n in (0, 1, 12, 13, 14, 15)]
        bad += [(16, columns) for columns in ((0, 16, 8), (1, 16, 8), (16, 0, 8), (16, 1, 8), (16, 16, 0), (0, 0, 0))]
        docs = (self.ARRAY, b"[" + TAIL + b"]", b"[]")
        self.run_all([(doc, *case, True) for doc in docs for case in [good]] + [(doc, *case, False) for doc in docs for case in bad])


if __name__ == "__main__":
    unittest.main(verbosity=2)
