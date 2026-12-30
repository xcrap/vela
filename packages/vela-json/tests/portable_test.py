"""Portable event descriptors and projected row caches on synthetic documents."""
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Portable(NativeCase):
    def test_json_whitespace_and_byte_offsets(self):
        exe = self.build("""
import json
import scan
fn main() {
    input = readBlob(arg(1))?
    textInput = scan.asText(input)
    if !textInput.ok { print("invalid text") } else {
        doc = textInput.value
        print(json.next("π!" + doc, 3))
        parsed = json.parse(doc)
        print(parsed.error)
        fields = dict()
        indexed = json.index(doc, mut fields)
        print(indexed.error)
        if indexed.ok && hasKey(fields, "n") { print(fields["n"]) }
    }
}
""")
        path = self.base / "input"
        decoder = json.JSONDecoder()

        def check(doc):
            path.write_bytes(doc.encode())
            lines = self.run_cmd(exe, path).stdout.splitlines()
            # NUL cannot enter a Vela string. Exercise it through the byte API.
            if "\0" in doc:
                self.assertEqual(lines, ["invalid text"])
                return
            start = len(doc) - len(doc.lstrip(" \t\n\r"))
            try:
                value, end = decoder.raw_decode(doc, start)
            except json.JSONDecodeError:
                offset = 0
                valid = False
            else:
                offset = 3 + len(doc[:end].encode())
                valid = not doc[end:].strip(" \t\n\r")
            obj = valid and isinstance(value, dict)
            expected = [str(offset), "" if valid else "invalid JSON document",
                        "" if obj else "expected a complete JSON object"]
            if obj and "n" in value:
                expected.append(str(doc.encode().index(b"123")))
            self.assertEqual(lines, expected, repr(doc))

        for gap in [chr(i) for i in range(33)] + ["", " \r\n\t", "\u00a0", "\u2003", "京"]:
            check(gap + '{"é":0,"n":123}')
            check('{"é":0,"n":' + gap + '123}')
            check('{"é":0,"n":123}' + gap)
        for doc in ("", " ", " [", " [1,", " [1, 2]", " true,", " {}[]", '{"n":', '{"n":123', ' "京" ]'):
            check(doc)

    def test_decoded_escape_boundaries(self):
        exe = self.build("""
import json
fn main() {
    decoded = json.getString(arg(1), "s")
    print(decoded.ok)
    if decoded.ok { print(decoded.value == arg(2)) }
}
""")
        # Cover every output width and transitions between escaped and raw bytes.
        for value in ['"\\/\b\f\n\r\t', "\x01\x7f\x80\u07ff\u0800\ud7ff\ue000\uffff",
                      "a\U00010000京\U0010ffffz", "☁\n🌊" * 50]:
            for ascii_only in [True, False]:
                doc = json.dumps({"s": value}, ensure_ascii=ascii_only).replace("/", r"\/")
                self.assertEqual(self.run_cmd(exe, doc, value).stdout, "true\ntrue\n")
        for bad in [r"\u0000", r"\uDC00", r"\ud800x", r"\uDBFF\uE000", r"\q"]:
            doc = '{"s":"' + bad + '"}'
            self.assertEqual(self.run_cmd(exe, doc, "").stdout, "false\n")

    def test_long_quoted_runs(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    tape = array(12)
    print(json.events(doc, mut tape))
    print(tape[0])
    print(tape[1])
    print(tape[2])
}
""")

        def check(raw, size=None):
            got = list(map(int, self.run_cmd(exe, raw).stdout.split()))
            want = [1, (size << 8) | ord('"'), 0, 0] if size is not None else [0] * 4
            self.assertEqual(got, want, repr(raw))

        for offset in range(16):
            prefix = "A" * (12 + offset)
            for tail in ["", "é京🌊", "\\\t\"", "\n🌲☁" + "x" * 23]:
                text = prefix + tail
                for ascii_only in [True, False]:
                    check(json.dumps(text, ensure_ascii=ascii_only), len(text.encode()))
            for bad in ["\\", "\\u123", "\\uD800\\u0000", "\\u0000", "\\q", "\t", "\n"]:
                check('"' + prefix + bad + 'xyz0123456789"')
            check('"' + prefix)
            check('"' + prefix + '"x')
        for control in range(1, 32):
            check('"' + "x" * (12 + control % 8) + chr(control) + "z" * 24 + '"')

    def test_object_offsets_after_failed_member(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    fields = dict()
    fields["old"] = 88
    result = json.index(doc, mut fields)
    print(result.ok)
    print(fields.len)
    print(fields["x"])
    selected = dict()
    selected["x"] = 99
    selected["absent"] = 88
    print(json.project(doc, 0, mut selected))
    print(selected.len)
    print(selected["x"])
    print(selected["absent"])
}
""")
        start = '{"x":0,"' + "abc🌊" * 20 + '": [false, {"π": [1e-2]}], "\\u0078": '
        value = "[" * 127 + "77" + "]" * 127
        valid = start + value + "}"
        at = len(start.encode())
        end = len(valid.encode())
        for suffix in ["", "  ", "\n{}", "x"]:
            got = self.run_cmd(exe, valid + suffix).stdout.splitlines()
            head = ["false", "0", "0"] if suffix.strip() else ["true", "2", str(at)]
            self.assertEqual(got, head + [str(end), "2", str(at), "0"])
        for bad in ["", "0", "[]", "false,}", "null 4}", '{"z":01}}', '"x\\q"}',
                    "1, 3}", "[" + value + "]}", '0,"key"}', "1e}", '1,"\\uD800":5}']:
            got = self.run_cmd(exe, start + bad).stdout.splitlines()
            self.assertEqual(got, ["false", "0", "0", "0", "2", "0", "0"], bad)

    def test_string_event_lengths(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    tape = array(doc.len + 1)
    count = json.events(doc, mut tape)
    print(count)
    for i in 0..count * 2 { print(tape[i]) }
}
""")
        if sys.platform == "linux" and os.environ.get("VELA_DRIVER") == "self-hosted":
            # Event descriptors must not materialize a substring for every key and value.
            listing = self.base / "events.s"
            self.run_cmd(VELA, "asm", self.base / "example.vel", "-o", listing)
            asm = listing.read_text()
            self.assertEqual(asm.count("bl vc_slice_result"), 0)
            # Event traversal dispatches scalars directly. The full recursive
            # validator must not be reachable from an events-only program.
            self.assertEqual(asm.count("_json_portableScan:"), 0)
            # One traversal handles all members without per-value descent.
            self.assertEqual(asm.count("_json_portableEvent:"), 0)
        texts = ["", '"\\\n\t\r\b\f/', "a\x01", "¢", "π", "€", "🌊", "a🌊é\tb"]
        for ascii_only in (True, False):
            raw = b"{"
            expected = [1 + 2 * len(texts), (len(texts) << 8) | ord("{"), 0]
            for i, key in enumerate(texts):
                if i:
                    raw += b", "
                for tag, text in (("k", key), ('"', texts[-1 - i])):
                    if tag == '"':
                        raw += b": "
                    expected.extend([(len(text.encode()) << 8) | ord(tag), len(raw)])
                    raw += json.dumps(text, ensure_ascii=ascii_only).encode()
            doc = (raw + b"}").decode()
            self.assertEqual(list(map(int, self.run_cmd(exe, doc).stdout.split())), expected)
        for bad in (r'"\u0000"', r'"\uD800"', r'"\uDC00"', r'"\uD800\u0000"', r'{"a\u010":0}'):
            self.assertEqual(self.run_cmd(exe, bad).stdout, "0\n")

    def test_resume_event_counts(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    tape = array(doc.len + 1)
    count = json.events(doc, mut tape)
    print(count)
    for i in 0..count {
        tag = tape[2*i] & 255
        if tag == '[' || tag == '{' {
            print(tape[2*i+1])
            print(tape[2*i] >> 8)
        }
    }
}
""")
        # Save a partially counted parent, return through several siblings,
        # and distinguish empty children from a continuation after a comma.
        doc = '[1,{"a":[true,[],{},5],"a":{},"b":[[0],null]},[],2]'
        sizes = [4, 3, 4, 0, 0, 0, 2, 1, 0]
        offsets = [i for i, c in enumerate(doc) if c in "[{"]
        expected = [18] + [n for pair in zip(offsets, sizes, strict=True) for n in pair]
        self.assertEqual(list(map(int, self.run_cmd(exe, doc).stdout.split())), expected)
        for end in range(len(doc)):
            self.assertEqual(self.run_cmd(exe, doc[:end]).stdout, "0\n", end)

    def test_event_stack_and_rollback(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    words = doc.len + 1
    if arg(2) == "odd" { words = 7 }
    tape = array(words)
    count = json.events(doc, mut tape)
    print(count)
    for word in tape { print(word) }
}
""")
        # Each object contributes a header and key. Each array contributes
        # only a header. An empty child still consumes its own depth.
        prefix = '[{"k":' * 64
        suffix = '}]' * 64
        doc = prefix + '1' + suffix
        valid = list(map(int, self.run_cmd(exe, doc).stdout.split()))
        self.assertEqual(valid[0], 193)
        self.assertEqual(valid[1:387:2], [256 + ord(t) for t in '[{k' * 64 + '0'])
        for bad in (prefix + '[]' + suffix, doc + ',', doc[:-1], '[1,]', '{"k":}', '[{} {}]',
                    '[["a"],{"k":[]},]', '[10E-]', '[80e]', '[09]', '[-00]', '[77.x]'):
            self.assertEqual(set(self.run_cmd(exe, bad).stdout.split()), {'0'}, bad)
        for short in ('[{"a":1},{}]', '{ "x" : [null] }'):
            self.assertEqual(self.run_cmd(exe, short, 'odd').stdout.split(), ['0'] * 8)
        for number in ('0', '-0.25', '17', '-125E-8', '42e+19', '1' * 256):
            result = list(map(int, self.run_cmd(exe, number).stdout.split()))
            self.assertEqual(result[:3], [1, (len(number) << 8) | ord('0'), 0])

    def test_event_and_projection_separators(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    tape = array(doc.len + 1)
    count = json.events(doc, mut tape)
    print(count)
    columns = dict()
    columns["n"] = 0
    data = array(2)
    print(json.numericRows(doc, "rows", 1, mut columns, mut data))
    for value in data { print(value) }
}
""")

        def events(value):
            if isinstance(value, dict):
                return 1 + len(value) + sum(map(events, value.values()))
            if isinstance(value, list):
                return 1 + sum(map(events, value))
            return 1

        # Warm the prefix cache with a valid row. Change the separator
        # and an ignored value independently, using Python as the oracle.
        for gap in (",", " ,\n", "\t, ", " ", ",,", ",\f"):
            for value in ("true", "false", "null", "-12.3e+4", '[1,{"π":"x"}]',
                          "01", "nul", "2e", "falseX", "[1,]"):
                row = '{"n":7' + gap + '"extra" : ' + value + " }"
                doc = '{"rows":[{"n":1,"extra":0},' + row + ']}'
                try:
                    parsed = json.loads(doc)
                except json.JSONDecodeError:
                    expected = [0] * 4
                else:
                    expected = [events(parsed), 3] + [r["n"] for r in parsed["rows"]]
                self.assertEqual(list(map(int, self.run_cmd(exe, doc).stdout.split())), expected, doc)

    def test_numeric_rows_decode_while_scanning(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    columns = dict()
    columns["amount"] = 1
    columns["rate"] = 2
    data = array(4)
    print(json.numericRows(doc, "items", 1, mut columns, mut data))
    for value in data { print(value) }
    print(columns["amount"])
    print(columns["rate"])
}
""")
        if sys.platform == "linux" and os.environ.get("VELA_DRIVER") == "self-hosted":
            # The counter scan belongs to the row parser. Do not traverse
            # the completed projection a second time for integer conversion.
            listing = self.base / "counters.s"
            self.run_cmd(VELA, "asm", self.base / "example.vel", "-o", listing)
            asm = listing.read_text()
            self.assertNotIn("_json_portableCounters:", asm)
            self.assertIn("bl user_9600_scan_integer", asm)

        def check(doc, expected):
            got = list(map(int, self.run_cmd(exe, doc).stdout.split()))
            self.assertEqual(got, expected + [0, 0], doc)

        for n in (0, 1, 2**63 - 1, 2**63, 2**64 - 1):
            # A zero value is distinct from a missing field. The offset
            # column still points to the exact decimal spelling.
            doc = '{"items":[{"amount": 7, "rate": 2.50},{"amount": ' + str(n) + ', "rate": 1e4}]}'
            check(doc, [3, 7, doc.index("2.50"), n, doc.index("1e4")])
        for bad in ("null", "-0", "1.5", "1e2", "1E+0", str(2**64), "9" * 120):
            row = '{"amount":' + bad + '}'
            check('{"items":[{"amount":0},' + row + ']}', [0] * 5)
            check('{"items":[' + row + '],"items":[{"amount":42}]}', [2, 42, 0, 0, 0])
            check('{"items":[{"amount":' + bad + r',"\u0061mount":7}]}', [2, 7, 0, 0, 0])
            check('{"items":[{"amount":7,"amount":' + bad + '}]}', [0] * 5)
        for malformed in ("01", "00", "1.", "1e", "1!", "1 0"):
            # A duplicate key cannot conceal invalid JSON syntax.
            check('{"items":[{"amount":' + malformed + ',"amount":7}]}', [0] * 5)
        # Truncate a cached prefix in the final row, at every byte.
        for spaces in (0, 6, 7, 14, 15):
            prefix = '{"amount":' + ' ' * spaces
            for length in range(len(prefix) + 1):
                check('{"items":[' + prefix + '5},' + prefix[:length], [0] * 5)

    def test_repeated_numeric_layout(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    columns = dict()
    columns["amount"] = 0
    columns["price"] = 0
    values = array(6)
    print(json.numericRows(doc, "items", 1, mut columns, mut values))
    for value in values { print(value) }
}
""")
        if sys.platform == "linux" and os.environ.get("VELA_DRIVER") == "self-hosted":
            listing = self.base / "repeat.s"
            self.run_cmd(VELA, "asm", self.base / "example.vel", "-o", listing)
            self.assertIn("_json_portableRepeat:", listing.read_text())
            self.assertIn("_json_portableStringEnd:", listing.read_text())

        def row(amount="2", price="3.01", padding='"ok"'):
            return '{"amount":' + amount + ',"price":' + price + ',"padding":' + padding + '}'

        def check(middle, valid=True, amount=2, price=True):
            doc = '{"items":[' + row("1") + ',' + middle + ',' + row("5") + ']}'
            expected = [0] * 7
            if valid:
                raw = doc.encode()
                key = b'"price":'
                first = raw.index(key) + len(key)
                last = raw.rindex(key) + len(key)
                offset = raw.index(key, first) + len(key) if price else 0
                expected = [4, 1, first, amount, offset, 5, last]
            self.assertEqual(list(map(int, self.run_cmd(exe, doc).stdout.split())), expected, doc)

        for token in ("0", "0.12", "17.3E+4", "1e-09", "1e0", "-1.0", "9" * 40,
                      '"a\\tb"', "false", '[1,{"π":"a"}]'):
            check(row(price=token, padding=token))
        for token in ("01", "+1", "-+0", "1.", "1.-5", "1.+2", "1e", "1E-", "1e+",
                      "1.0e--1", "1.1e+2.2", "1.e4", "2 4", '["a",]', '"\\q"'):
            check(row(price=token), False)
            check(row(padding=token), False)
        for token in ("01", "+1", "1.0", "1e0", "-0", str(2**64)):
            check(row(amount=token), False)
        # Exercise all word positions in projected and ignored strings.
        # UTF-8 bytes may straddle a word. Escaped quotes are not terminators.
        for n in range(17):
            lead = "x" * n
            for suffix in ("", "π🌊", r'\"next', r'\\', r'\uD83C\uDF0A', " !#]"):
                token = '"' + lead + suffix + '"'
                check(row(price=token, padding=token))
            for suffix in ("\x1f", "\x01", r'\u0000', r'\uD800', r'\q', '"x'):
                token = '"' + lead + suffix + '"'
                check(row(price=token), False)
                check(row(padding=token), False)
        # Truncate the final string at and around a word boundary.
        for n in range(17):
            doc = '{"items":[' + row() + ',{"amount":2,"price":"' + "x" * n
            self.assertEqual(self.run_cmd(exe, doc).stdout.split(), ['0'] * 7)
        # Discard partial updates on fallback. No previous offset may
        # survive a missing column or a repeated key in a different order.
        check('{"amount":3,"other":2,"padding":1}', amount=3, price=False)
        check('{"amount":3,"price":1,"amount":9}', amount=9)
        check(row(amount=str(2**64 - 1)), amount=2**64 - 1)

        # Up to 19 digits fit a word without an overflow test. Longer
        # counters must take the checked path even if the low bits fit.
        for value in (10**18, 10**19 - 1, 10**19, 2**64 - 2):
            check(row(amount=str(value)), amount=value)
        for value in (2**64 + 9, 10**20, 2**128 + 1):
            check(row(amount=str(value)), False)
        # An ignored field and a source offset only consume the grammar.
        for size in (1, 7, 8, 15, 16, 17, 31, 32, 63, 64):
            part = "7" * size
            token = part + "." + part + "e+" + part
            check(row(price=token, padding=token))
            check(row(price=token[:-1] + "+"), False)
            check(row(padding=part + "e--" + part), False)

    def test_short_prefixes_and_literal_tails(self):
        exe = self.build("""
import json
fn main() {
    columns = dict()
    columns[arg(2)] = 0
    columns["x"] = 0
    data = array(6)
    print(json.numericRows(arg(1), "data", 2, mut columns, mut data))
    for value in data { print(value) }
}
""")

        # Check prefixes at the cutoffs for each of the three word reads.
        # The value immediately after a short key may change in every byte.
        for size in (0, 1, 2, 3, 4, 5, 11, 12, 13, 19, 20, 21):
            key = "a" * size
            row = '{"' + key + '":1,"x":2,"ok":true}'

            def check(middle, good):
                doc = '{"data":[' + row + "," + middle + "," + row + ']}'
                got = list(map(int, self.run_cmd(exe, doc, key).stdout.split()))
                self.assertEqual(got, [4, 1, 2, 98765, 2, 1, 2] if good else [0] * 7, doc)

            changed = row.replace(":1,", ":98765,")
            for literal in ("true", "false", "null"):
                check(changed.replace("true", literal), True)
                check(changed.replace("true", literal + "0"), False)
                check(changed.replace("true", literal[:-1] + "X"), False)
            check(changed.replace(',"x"', ' "x"'), False)
            if size:
                check(changed.replace('a":', 'b":'), False)

    def test_column_bytes_and_reset(self):
        exe = self.build("""
import json
fn main() {
    columns = dict()
    columns[arg(2)] = 77
    columns["n"] = 88
    data = array(8)
    print(json.numericRows(arg(1), "data", 1, mut columns, mut data))
    for value in data { print(value) }
    print(valueAt(columns, 0))
    print(valueAt(columns, 1))
}
""")

        def check(key, rows, expected):
            doc = '{"data":[' + rows + ']}'
            got = list(map(int, self.run_cmd(exe, doc, key).stdout.split()))
            self.assertEqual(got, [*expected, *([0] * (11 - len(expected)))], doc)

        for length in (1, 3, 4, 5, 6, 11, 12, 13, 14, 15, 16, 17, 19, 20, 21, 29, 61):
            key = "a" * length
            prefix = '"' + key + '":'
            first = "{" + prefix + "7}"
            # The prefix includes a separator, both quotes and the colon. Exercise
            # changes in the first, middle and overlapping final words.
            for pos in {0, length // 2, length - 1}:
                other = key[:pos] + "b" + key[pos + 1:]
                changed = '{"' + other + '":8,' + prefix + "9}"
                check(key, first + "," + changed + "," + first, [4, 7, 0, 9, 0, 7])
                check(key, first + ',{"' + other + '":8}', [0])
            check(key, first + ',{' + prefix + '   8}', [3, 7, 0, 8])
            for bad in (prefix[:-1] + " 8", prefix + "01", prefix + '0,"ignored":[1,]'):
                check(key, first + ',{' + bad + '}', [0])
        escaped = r'{"\u0061":1},{"\u0061":2},{"a":0,"\u0061":3}'
        check("a", escaped, [4, 1, 0, 2, 0, 3])
        check("a", escaped + r',{"\u0062":4}', [0])
        check("a", escaped + r',{"\uD800":4}', [0])
        check("a", escaped + r',{"\u0061":18446744073709551616}', [0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
