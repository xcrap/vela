"""Check the validation kernel behind json.scan, json.get and json.index.

The kernel and the portable Vela body must return the same offset for every
start, depth and text, also with unrelated bytes around the value. The rules
are those of stream_rules.py. The reader in differential.py, written from
RFC 8259, decides which values are valid and so where they have to end.
"""
import unittest

from differential import Invalid, read
import stream_rules
from stream_rules import TAIL, StreamRules, quoted

SPACE = b" \t\n\r"
# Bytes that would change the meaning of a value if the kernel let them.
AFTER = (b"", b'"', b"\\", b",]}", b'\x00\xff"[{', b"]" * 70, b'"' * 129, b"x" * 700)
BEFORE = (b"", b"[", b'"\\', b"\\" * 63, b'{"a":"' + b"y" * 130)


class ValueRules(StreamRules):
    def scan(self, cases):
        """Cases are (text, start, depth, expected offset or None)."""
        requests = [self.probe.request("portableScan", text, start, depth) for text, start, depth, _ in cases]
        problems = []
        for (text, start, depth, end), (kernel, portable, reason) in zip(cases, self.probe.call(requests)):
            for form, (outcome, result, *_) in (("kernel", kernel), ("portable", portable)):
                if outcome != "returned" or end is not None and result != end:
                    problems.append(f"{form} {outcome} {result}, expected {end}: {text[:200]!r} at {start}, depth {depth}")
            if reason:
                problems.append(f"{reason}: {text[:200]!r} at {start}, depth {depth}")
        self.assertFalse(problems, f"{len(problems)} problems, first ones:\n" + "\n".join(problems[:4]))

    def run_all(self, cases):
        """Every document of the inherited rules, alone and among other text."""
        found = []
        for i, (doc, *_) in enumerate(cases):
            value = doc.lstrip(SPACE)
            skipped = len(doc) - len(value)
            try:
                read(doc)
                end = len(value.rstrip(SPACE))
            except Invalid:
                end = None  # A valid value may still precede other text.
            found.append((doc, skipped, 0, end and skipped + end))
            before, after = BEFORE[i % len(BEFORE)], AFTER[i % len(AFTER)] + b" " * 64
            at = len(before)
            # A number can go on in the bytes after it, a container cannot.
            sure = end if value[:1] in (b"[", b"{") else None
            found.append((before + value + after, at, 0, sure and at + sure))
        self.scan(found)

    def test_depth_argument(self):
        cases = []
        for opening, closing in ((b"[", b"]"), (b'{"k":', b"}")):
            for inner in (b"7", b'"s"', opening[:1] + closing):
                for depth in (0, 1, 2, 63, 64, 65, 100, 126, 127, 128, 129, 1 << 32, (1 << 64) - 1):
                    for nested in {1, 2, 63, 64, 65, 127, 128, max(0, min(200, 128 - depth)), max(0, min(200, 129 - depth))} - {0}:
                        value = opening * nested + inner + closing * nested
                        levels = nested + (inner[-1:] == closing)
                        cases.append((value + b" " * 80, 0, depth, len(value) if depth + levels <= 128 else 0))
        self.scan(cases)

    def test_every_truncation(self):
        whole = (b'{"a":[1,-2.5e3,"s\\n\\ud83c\\udf0a",{"b":[true,false,null]}],"long":"' + b"x" * 90 +
                 b'","c":{"d":"\\\\","e":[12345678901234567890.5]} , "f" : [ [ ] , { } ] }')
        cases = [(whole, 0, 0, len(whole))]
        # Closing brackets in front must never count for the value behind them.
        for head in (b"", b"]" * 7, b"}" * 63, b"]}" * 32, b'"' * 65):
            at = len(head)
            cases += [(head + whole[:n], at, 0, 0) for n in range(1, len(whole))]
            cases += [(head + whole[:n] + b" " * 64, at, 0, 0) for n in range(1, len(whole))]
            # The text ends right behind the value, next to a guard page.
            cases += [(head + b" " * n + whole, at + n, 0, at + n + len(whole)) for n in range(65)]
        self.scan(cases)

    def test_second_exponent(self):
        """The reader of exponents must not take a number back twice."""
        self.rule([b"1e5e3", b"1.5e5e5", b"-1E1E1", b"0e0e0", b"7" * 40 + b"e1e1", b"true" + b"e1", b'"s"e1', b"[]e1", b"1e5 e3"], [b"1e5", b"7" * 40 + b"e1"])

    def test_escape_above_ascii(self):
        """Lead bytes that look like a valid escape letter in their low bits."""
        self.rule(quoted(*(f"{pad}\\{c}z".encode() for c in "\u0722\u2014\u65e5\ue000\U00080000\U00100000éé" for pad in ("", "x" * 14))),
                  quoted("\u0722\u2014\u65e5\ue000\U00080000\U00100000".encode()))

    def test_start(self):
        text = b"[1,[2,3],{}] " * 8
        self.scan([(text, start, 0, None) for start in range(len(text))] +
                  [(text, start, 0, 0) for start in (len(text), len(text) + 1, 1 << 32, 1 << 63, (1 << 64) - 1)])

    def test_windows(self):
        """Tokens of every kind across the ends of blocks and of windows."""
        parts = (b'"a":1', b'"b" : "' + b"q" * 30 + b'"', b'"c\\"":[ -1.25 , 3e5 ]', b'"d":{"e":null,"f":[[],{}]}', b'"g":"\\\\"',
                 b'"h":' + b"9" * 40, b'"i":true\n')
        cases = []
        for length in (1, 5, 9, 17, 33, 65, 200):
            for shift in range(0, 67, 3):
                value = b"{" + b" " * shift + b",".join(parts[i * 3 % len(parts)] for i in range(length)) + b"}"
                cases.append((value + b'"' * (shift % 5), 0, 0, len(value)))
                for wrong, right in ((b'"a":1', b'"a"=1'), (b"[[],{}]", b"[[],{]}"), (b'"\\\\"', b'"\\\\\\"'), (b"true\n", b"true\v")):
                    at = value.rfind(wrong)
                    if at >= 0:
                        cases.append((value[:at] + right + value[at + len(wrong):], 0, 0, 0))
        self.scan(cases)

    def test_dense_and_sparse(self):
        """Windows full of offsets and windows with hardly any."""
        cases = []
        for n in (1, 30, 63, 64, 65, 500, 1500):
            for value in (b"[" + b"[],[]," * n + b"[]]", b"[" + b"0," * n + b"0]", b"[" + b'"",' * n + b"{}]", b"[" + b" " * 40 * n + b"]",
                          b'["' + b"s" * 40 * n + b'"]', b'["' + b'\\"' * n + b'"]', b'["' + b"\\\\" * n + b'",1]', b"[" + b"[" * 100 + b"]" * 100 + b",1" * n + b"]"):
                cases += [(value, 0, 0, len(value)), (value + b'"\\', 0, 0, len(value)), (value[:-1], 0, 0, 0), (value[:-1] + b"}", 0, 0, 0)]
        self.scan(cases)


# A scan has no state or columns of its own.
for name in dir(StreamRules):
    if name.startswith("test_state_") or name == "test_short_arrays":
        setattr(ValueRules, name, None)
# Run the inherited class only here, not once more on its own.
del StreamRules, stream_rules

if __name__ == "__main__":
    unittest.main()
