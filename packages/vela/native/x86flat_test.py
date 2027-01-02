"""Check JSON batches and complete subtree folding, including rollback."""
import json
import math
from pathlib import Path
import platform
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA

LINK = ROOT / ".build/x86_64/vela-core-link"
RUNTIME = ROOT / "packages/vela/bootstrap/core/runtime.sh"
MASK = (1 << 64) - 1
SOURCE = """
import json

fn probe(doc: string, start: u64, n: u64) {
    fields = array(n)
    for i in 0..n { fields[i] = ~i }
    rows = json.portableFlatRows(doc, start, n+17, ~n, mut fields)
    print(rows.value)
    print(rows.end)
    if rows.end != 0 {
        for j in 0..6 { print(fields[j]) }
    }
}

fn main() {
    doc = readFile(arg(1))?
    probe(doc, 0, 257)
    probe(doc, ~0, 6)
    probe(doc, doc.len, 6)
    for n in 0..14 { probe(doc, 0, n) }
    for i in 0..doc.len {
        if i != 0 && doc[i] == '{' { probe(doc, i, 257) }
    }
}
"""


MEMBERS = """
import json

fn probe(doc: string, start: u64, n: u64) {
    fields = array(n)
    for i in 0..n { fields[i] = ~i }
    run = json.portableMembers(doc, start, n+17, ~n, mut fields)
    print(run.value)
    print(run.end)
    for value in fields { print(value) }
}

fn main() {
    doc = readFile(arg(1))?
    probe(doc, 0, 13)
    probe(doc, ~0, 13)
    probe(doc, doc.len, 13)
    probe(doc, 0, 0)
    probe(doc, 0, 12)
    for i in 0..doc.len {
        if doc[i] == '"' { probe(doc, i, 16) }
    }
}
"""


TREE = """
import json
import scan

fn probe(data: u8[], start: u64, n: u64) {
    stats = array(n)
    for i in 0..n { stats[i] = ~i }
    doc = scan.asText(data)
    if doc.ok {
        seed = n + 17
        factor = ~n
        if n == 14 {
            seed = 14695981039346656037
            factor = 1099511628211
        }
        print(1)
        print(json.portableSubtree(doc.value, start, seed, factor, mut stats))
    } else {
        print(0)
        print(0)
    }
    for value in stats { print(value) }
}

fn main() {
    raw = readBlob(arg(1))?
    data = heap(raw.len)
    for i in 0..raw.len { data[i] = raw[i] }
    at = 0
    while at < data.len {
        size = scan.little64(data, at)
        start = scan.little64(data, at + 8)
        n = scan.little64(data, at + 16)
        at = at + 24
        probe(view(data, at, size), start, n)
        at = at + size
    }
}
"""


class Pairs(list):
    """Keep repeated keys and distinguish empty objects from empty arrays."""


def subtree_expected(raw, start, n):
    """Read one value from a byte offset. The caller owns its separator."""
    before = [MASK - i for i in range(n)]
    try:
        raw.decode()
    except UnicodeDecodeError:
        return [0, 0, *before]
    if b"\0" in raw:
        return [0, 0, *before]
    failed = [1, 0, *before]
    if start >= len(raw) or n < 13:
        return failed
    totals = before.copy()

    def string(value, key):
        data = value.encode()  # also rejects lone UTF-16 surrogates
        if b"\0" in data:
            raise ValueError("escaped NUL")
        h, factor = (14695981039346656037, 1099511628211) if n == 14 else (n + 17, ~n)
        for byte in data:
            h = ((h ^ byte) * factor) & MASK
        totals[2 if key else 3] += 1
        totals[8 if key else 9] += len(data)
        totals[10 if key else 11] += h

    def visit(value, depth):
        if isinstance(value, list) and depth == 128:
            raise ValueError("too deep")
        if isinstance(value, Pairs):
            totals[0] += 1
            for key, child in value:
                string(key, True)
                visit(child, depth + 1)
        elif isinstance(value, list):
            totals[1] += 1
            for child in value:
                visit(child, depth + 1)
        elif isinstance(value, str):
            string(value, False)
        elif isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("nonfinite")
            totals[4] += 1
            totals[12] += struct.unpack("=Q", struct.pack("=d", value))[0]
        else:
            totals[5 if value is True else 6 if value is False else 7] += 1

    try:
        text = raw[start:].decode()
        # Parse integers directly as doubles to retain the sign of -0.
        decoder = json.JSONDecoder(object_pairs_hook=Pairs, parse_int=float)
        value, end = decoder.raw_decode(text)
        # raw_decode can stop before an incomplete fraction or exponent.
        # A second point or exponent is past the end of the number. The
        # caller owns that byte, just like any other trailing separator.
        if isinstance(value, float) and end < len(text) and text[end] in ".eE":
            prefix = text[:end].lower()
            if "e" not in prefix and (text[end] != "." or "." not in prefix):
                return failed
        visit(value, 0)
    except ValueError:
        return failed
    return [1, start + len(text[:end].encode()), *(v & MASK for v in totals)]


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class FlatRows(NativeCase):
    def build_pair(self, source, marker, symbol="user_9600_json_"):
        src = self.base / "probe.vel"
        src.write_text(source)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        for label, listing in (("fast", asm), ("slow", asm.replace(symbol, "user_9600_slow_"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            # Ensure the native side actually emitted the shortcut.
            self.assertEqual(bytes.fromhex(marker) in exe.read_bytes(), label == "fast")

    def test_short_utf8_calls(self):
        # Validate a complete byte buffer and an unaligned borrowed view
        # at the same offsets, including every individual high-bit byte.
        marker = "48 85 c8 75 18 bb 01 00 00 00"
        self.build_pair("""
import scan

fn probe(data: u8[], start: u64, stop: u64) {
    print(scan.utf8(data, start, stop))
    print(scan.utf8(data, 0, data.len))
}

fn main() {
    raw = readBlob(arg(1))?
    data = heap(raw.len)
    for i in 0..raw.len { data[i] = raw[i] }
    at = 0
    while at < data.len {
        size = data[at]
        start = data[at+1]
        stop = data[at+2]
        at = at+3
        owned = heap(size)
        for i in 0..size { owned[i] = data[at+i] }
        probe(owned, start, stop)
        probe(view(data, at, size), start, stop)
        at = at+size
    }
}
""", marker, "user_9600_scan_utf8")
        cases = []
        for n in range(34):
            raw = bytes(range(n))
            for start, stop in ((0, n), (1, n), (0, n+1), (0, n//2), (n, 0), (n, n)):
                cases.append((raw, start, stop))
            for pos in range(n):
                cases.append((raw[:pos] + b"\x80" + raw[pos+1:], 0, n))
            for tail in (b"\xc3\xa9", b"\xe2\x82\xac", b"\xf0\x9f\x8c\x8a", b"\xed\xa0\x80"):
                cases.extend((raw + tail[:k], 0, n+k) for k in range(1, len(tail)+1))
        path = self.base / "input"
        path.write_bytes(b"".join(bytes((len(raw), start, stop)) + raw for raw, start, stop in cases))
        expected, broken = [], []
        for raw, start, stop in cases:
            try:
                raw[start:stop].decode()
                ok = start <= stop <= len(raw)
            except UnicodeDecodeError:
                ok = False
            text = str(ok).lower()
            short = start == 0 and stop == len(raw) <= 16 and raw.isascii()
            try:
                raw.decode()
                whole = "true"
            except UnicodeDecodeError:
                whole = "false"
            expected.extend([text, whole, text, whole])
            broken.extend(["false" if short else text,
                           "false" if raw.isascii() and len(raw) <= 16 else whole, text, whole])
        for exe in ("fast", "slow"):
            self.assertEqual(self.run_cmd(self.base / exe, path).stdout.splitlines(), expected)

        # Corrupt only the inlined true result. All other ranges, tagged
        # views and valid multibyte sequences must still use the full call.
        fault = self.base / "fault"
        image = (self.base / "fast").read_bytes()
        damaged = image.replace(bytes.fromhex(marker), bytes.fromhex(marker.replace("bb 01", "bb 00")))
        direct = bytes.fromhex("48 85 c8 0f 85")
        self.assertEqual(image.count(direct), 1)
        pos = image.index(direct) + len(direct) + 4
        self.assertEqual(image[pos:pos+5], bytes.fromhex("bb 01 00 00 00"))
        fault.write_bytes(damaged[:pos+1] + b"\0" + damaged[pos+2:])
        fault.chmod(0o700)
        self.assertEqual(self.run_cmd(fault, path).stdout.splitlines(), broken)

    def test_sibling_boundaries(self):
        self.build_pair(SOURCE, "f3 41 0f 7f 40 20")
        first = '{"京":0, "":[]}'
        second = '{"a":{}, "🌊":999999999999999999, "a":5}'
        batch = first + " \n,\t" + second
        docs = [batch[:i] for i in range(len(batch) + 1)]
        for token in ("", "00", "-0", "1.5", "1e10", "9" * 19, "9" * 60, "null", "true",
                      '"abc"', "[]", "{}", "[ ]", "[1]", "1x", '{"w":1}', "[]x"):
            docs.append(batch + ',{"a":1, "b":' + token + '}')
        for gap in (" ", "\n\r\t", "\v", "\f", "\x1f", *("\n" + " " * n for n in (15, 16, 17, 31, 32, 63))):
            docs.append(gap.join(("{", '"k"', ":", "42", "}", ",", first, ",", second)))
        docs += [batch + s for s in (" ,", " ,{}", ',{"x":0,}', r',{"a\n":1}', ',{"\n":1}')]
        docs.append(",".join([first, second] * 24))
        docs += ['{' + ','.join(['"k":123'] * n) + '}' for n in (85, 86)]
        path = self.base / "input"
        for doc in docs:
            path.write_text(doc)
            want = self.run_cmd(self.base / "slow", path).stdout
            self.assertEqual(self.run_cmd(self.base / "fast", path).stdout, want, doc)

        # Independently check the last complete row, even when a later row
        # has already supplied a valid field.
        path.write_text(batch + ',{"partial":1,"nested":[0]}')
        result = list(map(int, self.run_cmd(self.base / "fast", path).stdout.split()))
        hashes = lengths = 0
        for key in ("京", "", "a", "🌊", "a"):
            h = 257 + 17
            for b in key.encode():
                h = ((h ^ b) * ~257) & MASK
                lengths += 1
            hashes += h
        bits = sum(struct.unpack("=Q", struct.pack("=d", x))[0] for x in (0, 999999999999999999, 5))
        self.assertEqual(result[:8],
                         [2, len(batch.encode()), hashes & MASK, lengths, bits & MASK, 3, 1, 1])

    def subtree_rows(self, exe, cases):
        # Frame inputs by byte length so a truncated UTF-8 sequence or NUL
        # in one test cannot alter the boundary of the next one.
        path = self.base / "subtrees"
        path.write_bytes(b"".join(struct.pack("<QQQ", len(raw), start, n) + raw
                                  for raw, start, n in cases))
        values = list(map(int, self.run_cmd(exe, path).stdout.split()))
        self.assertEqual(len(values), sum(2 + n for _, _, n in cases))
        at = 0
        for _, _, n in cases:
            yield values[at:at + n + 2]
            at += n + 2

    def test_subtree(self):
        self.build_pair(TREE, "04 02 88 44 2c 70")
        first = r'{"a":[-1,2.1e+15,true,null,{"more":"\ud83c\udf0a"}],"x":false}'
        docs = [first[:i] for i in range(len(first) + 1)]
        docs += ["", '""', " [2]", " [0]", "{}", "[ ]", "true", "1.5 ,", "0e1", "1e300", "1e309",
                 '{"x":1,}', '{"x":0]]', '[,]', '[1,]', '[1 2]', '{"": [true, "\\q"]}', "00",
                 '["abc",false,,0]', '{"x":{"y": {"z": [false, null, 2e-323]}}}', "9" * 60]
        for depth in (1, 63, 64, 65, 127, 128, 129):
            docs.extend(["[" * depth + "0" + "]" * depth, '{"a":' * depth + "[]" + "}" * depth])
        for gap in (" ", "\t", "\n\r", "\x0b", "\x0c", "\n" + " " * 34):
            docs.append(gap.join(("{", '"key"', ":", "[", first, ",", "3", "]", "}")))
        docs.extend(["xx" + first + " more", 'xx"escaped\\n"', "[1,2,3]" + first])
        docs += ['[1,2,-0,3.5,"x",{},null,[],true,false,1e2]', '{"a":1,2}',
                 '{"a":[],"a":0,"a":{},"a":{"b":1,"b":true}}', '[1,2,"a":3]',
                 '[0,1.00000000000000011102230246251565404236316680908203125,9]',
                 '[1,2,-3,]', '[1,2,.]', '[1,2, -]', '[1,2, 0.e]', '[1,2,00]']
        docs += [r'{"k":[-0,true,null,{"k":"\u4eac"}],"k":false}' + " \n,more",
                 '{"a":1;"b":2}', '{"a":', '{"a" 0}', '{"a":true "b":null}',
                 '{"a":[1,2}', '{"a":{]}', '{"a":false,}', '{"a":1,"b":[0,1e]}',
                 '[-0.0,5e-324,-1e-360,1.7976931348623157e308]', '[-1e309]', '[NaN]',
                 '[-Infinity]', '[1]', '[true, falsE]', '[null,nullx]', '\ufeff["bom"]']
        cases = []
        for doc in docs:
            raw = doc.encode()
            for start, n in ((0, 13), (MASK, 13), (len(raw), 13), (0, 0), (0, 12), (2, 15)):
                cases.append((raw, start, n))

        mixed = r'{"京":["🌊","é","\"\\\/\b\f\n\r\t","\uD83C\uDF0A",{"":false}],"京":-0}'
        rows = '[{"x":42,"x":[]},{"key":0,"z":{}},[[1,2],[3,4]],true,null,0.25]'
        for raw in (mixed.encode(), rows.encode(), b'{"a":[1,{"b":2}],"c":3}'):
            for cut in range(len(raw) + 1):
                cases.append((raw[:cut], 0, 13))
                cases.append((b"xx" + raw[:cut], 2, 15))

        # Invalid UTF-8 and raw NUL fail at scan.asText. Other controls,
        # malformed escapes, lone surrogates and escaped NUL reach JSON.
        bad = [bytes([byte]) for byte in range(32)]
        bad += [b"\x80", b"\xc0\xaf", b"\xe2\x82", b"\xed\xa0\x80", b"\xf4\x90\x80\x80",
                br"\x00", br"\u0000", br"\u000g", br"\uDC00", br"\uD800", br"\uD800\uD800"]
        for token in bad + [b"\x7f", br"\u0001", br"\uD800\uDC00"]:
            cases.append((b'{"ok":1,"x' + token + b'":0}', 0, 13))
            cases.append((b'{"ok":[1,2,"x' + token + b'"]}', 0, 13))
        for token in (b"\x00", b"\xc0\x80", b"\xf5\x80\x80\x80", b"\xff"):
            for raw in (token + b"[]", b"[1," + token + b"2]", b"[]" + token):
                cases.append((raw, 0, 13))
        for width in range(34):
            cases.append((b"x" * width + mixed.encode() + b",next", width, 15))
        # Use the stream driver's hash constants for long keys and values.
        # Place both legal and illegal escapes across SIMD boundaries.
        for width in (15, 16, 17, 31, 32, 33, 63, 64, 65):
            for escape in (br"\t", br"\u00e9", br"\uDC00", b"\x1f"):
                word = b'"' + b"x" * width + escape + b'"'
                cases.append((b"{" + word + b":null}", 0, 14))
                cases.append((b'{"x":[1,' + word + b"]}", 0, 14))
        for n in range(16):
            cases.append((rows.encode(), 0, n))
        # Compare the native path with Python at every possible stop in
        # a repeated escaped string. Include overlapping head/tail blocks,
        # a late collision and a duplicate after a number and a long key.
        key = b'"0123456789ABCDEF' + b"x" * 101 + br'\uD83C\uDF0A\n"'
        repeated = b'[' + key + b',0,{' + key + b':' + key + b'}]'
        cases.extend((repeated[:cut], 0, 14) for cut in range(len(repeated) + 1))
        for i in range(1, len(key) - 1):
            other = key[:i] + b"!" + key[i+1:]
            cases.append((b'[' + key + b',' + other + b',' + key + b']', 0, 13))
        # Repeated array objects can share an exact validated span. Vary
        # the indentation before the first key, then every later byte.
        item = br'{"a":[true,null,false,-0,1e2,{}],"a":"\uD83C\uDF0A","q":[]}'
        pair = b'[' + item + b',{\n   ' + item[1:] + b']'
        cases.extend((pair[:cut], 0, 13) for cut in range(len(pair)+1))
        for i in range(1, len(item)):
            other = item[:i] + b"!" + item[i+1:]
            cases.append((b'[' + item + b',' + other + b',' + item + b']', 0, 13))
        cases.extend((b'[' + item + b',' + b'['*d + item + b']'*(d+1), 0, 13)
                     for d in (1, 123, 124, 125))
        for width in (21, 22, 23, 24, 25, 30, 31, 32, 33, 39, 40, 41, 500, 501, 502, 503, 504, 505):
            row = b'{"a":"' + b"x"*width + b'"}'
            cases.append((b'[' + row + b',' + row + b']', 0, 14))
            nested = b'[' + row + b',["hello",' + row + b'],' + row + b']'
            cases.append((b'xx' + nested, 2, 15))
        # Identical slot and width, distinct values. An input ending
        # immediately before the final brace must fail without a read.
        original = b'{"a":"abcdefghijklmnopqrstuvwxyz0123456789","n":1}'
        alias = original.replace(b"yz", b"zy")
        for changed in (alias, original[:-1], original[:-2], original[:-1] + b"]"):
            cases.append((b'[' + original + b',' + changed, 0, 13))
            cases.append((b'[' + original + b',' + changed + b',' + original + b']', 0, 14))
        for d in (123, 124, 125):
            deep = b'['*d + item + b']'*d
            cases.append((b'[' + deep + b',' + item + b']', 0, 14))
        # Consecutive single-byte changes span all 32 slot indices.
        # Swapping the first two key bytes preserves the sum, but both
        # the name and the number must come from the replacement row.
        rows32 = [b'{"a' + bytes([48+i]) + br'-a-long-field-with-a-repeated-prefix":[true,"\t",'
                  + str(i).encode() + b']}' for i in range(32)]
        aliases = [row[:2] + row[3:4] + row[2:3] + row[4:row.rindex(b",")+1] + str(i+40).encode() + b']}'
                   for i, row in enumerate(rows32)]
        batch = b'[' + b','.join(rows32 + rows32[::-1] + aliases + aliases + rows32) + b']'
        for offset, n in ((0, 13), (4095, 14), (65537, 15)):
            cases.append((b"x"*offset + batch + b",next", offset, n))
        for start in ((1 << 32) + 1, (1 << 63) - 1, MASK - 31):
            cases.append((batch, start, 13))
        # A nested object hit supersedes the pending outer snapshot.
        outer = b'{"rows":[' + rows32[0] + b'],"x":null}'
        cases.append((b'[' + rows32[0] + b',' + outer + b',' + outer + b']', 0, 13))
        # Warm the dispatch on the first token. Test both sides of the
        # 20-byte lookahead, and every position of the point in the prefix.
        for value in (b"1.2", b"12.3456", b"123.456789012345678", b"-22.45e-2",
                      b"123.4567890123456789", b"0.25", b"1..2", b"12.3e+", b"1.0x33"):
            doc = b"[1234567890123456789," + value + b",null,true,{},[],false]"
            cases.extend((doc[:cut], 0, 13) for cut in range(20, len(doc) + 1))
            cases.extend((doc + b" " * pad, 0, 13) for pad in range(21))
        # A compact run is provisional until the closer. Exercise a
        # restart at every byte, sign preservation, and an untouched
        # suffix (the caller owns any separator after the subtree).
        for raw in (b"[]", b"{}", b"[ 1]", b"[-1,0,-0,12.5e-2,5e-324]", b"-12.5e-17",
                    b"true", b"false", b"null", b"truez", b"false0", b"null!", b"tRue",
                    b"falsE", b"fals\0", b"nUll", b"[", b"{", b"0", b"9", b"-", b"[}",
                    b"[0.5,-11,2e+3,true]", b"[1,0,{]", b"[2,3,1e309]", b"[1,2,-]",
                    b"[7,8,1.00000000000000011102230246251565404236316680908203125]"):
            cases.extend((raw[:i], 0, 13) for i in range(len(raw) + 1))
            cases.extend((b"xx" + raw[:i], 2, 15) for i in range(len(raw) + 1))
            cases.extend((raw + b",next", 0, n) for n in (12, 13, 14))
        for raw in (b"-0.12.", b"0.25.4", b"1E4.", b"12e2E+", b"-3.1e-2e", b"12.", b"4.2e+"):
            cases.extend(((raw, 0, 13), (b"[" + raw + b"]", 0, 13)))
        for width in (127, 128, 129, 4095, 4096, 4097):
            cases.append((b"[1]".ljust(width), 0, 13))
            for ending in (b"0]", b"12]", b"null]", b'"end"]', b"1,]", b""):
                raw = b"[" + b"0," * ((width - 1 - len(ending)) // 2) + ending
                cases.append((b"xx" + raw.ljust(width), 2, 15))
        cases = list(dict.fromkeys(cases))

        # The numeric shortcut requires the same answer on baseline x86-64.
        dispatch = bytes.fromhex("41 0f b6 87 18 02 00 00")
        image = (self.base / "fast").read_bytes()
        self.assertIn(dispatch, image)
        self.assertIn(bytes.fromhex("8d 71 03 44 29 c6 41 89 f0 41 f7 d8"), image)
        sse = self.base / "sse"
        sse.write_bytes(image.replace(dispatch, bytes.fromhex("b8 01 00 00 00 90 90 90")))
        sse.chmod(0o700)
        expected = [subtree_expected(*case) for case in cases]
        for exe in (self.base / "slow", self.base / "fast", sse):
            for case, got, want in zip(cases, self.subtree_rows(exe, cases), expected):
                self.assertEqual(got, want, (exe.name, case))

        # Plant one fault at a time in private copies. Require the precise
        # wrong answer, so a crash or fallback cannot count as detection.
        def detect(pattern, index, byte, raw, wrong):
            marker = bytes.fromhex(pattern)
            self.assertEqual(image.count(marker), 1)
            damaged = bytearray(image)
            damaged[image.index(marker) + index] = byte
            exe = self.base / "fault"
            exe.write_bytes(damaged)
            exe.chmod(0o700)
            case = (raw, 0, 13)
            want = expected[cases.index(case)]
            actual, = self.subtree_rows(exe, [case])
            self.assertNotEqual(actual, want)
            self.assertEqual(actual, wrong)

        # Substitute the string hash for the number sum at commit.
        missing = subtree_expected(b"[ 1]", 0, 13)
        missing[-1] = MASK - 12
        detect("49 8b 41 60 49 01 46 60", 3, 0x58, b"[ 1]", missing)
        # Direct compact commits must reach the same slots as the full walk.
        wrong = subtree_expected(b"[1]", 0, 13)
        wrong[-1] = MASK - 12
        wrong[-2] = (wrong[-2] + 0x3ff0000000000000) & MASK
        detect("4d 01 48 20 49 01 68 60", 7, 0x58, b"[1]", wrong)
        # Identical prefixes must switch commits at the speculation limit.
        detect("4d 01 48 20 49 01 68 60", 7, 0x58, b"[1]".ljust(128), wrong)
        detect("49 8b 41 60 49 01 46 60", 3, 0x58, b"[1]".ljust(129), subtree_expected(b"[0]", 0, 13))
        # Count an empty array as an object, with all other fields intact.
        detect("49 ff 40 08 48 89 cb", 3, 0, b"[]", subtree_expected(b"{}", 0, 13))
        # A complete literal increments exactly one counter.
        detect("49 ff 40 28 e9", 3, 0x38, b"true", subtree_expected(b"null", 0, 13))
        # Increment the caller's key count before the value has validated.
        leaked = subtree_expected(b'{"a":', 0, 13)
        leaked[2 + 2] += 1
        detect("49 ff 41 10 49 01 51 40 49 01 79 50", 2, 0x46, b'{"a":', leaked)
        # Treat semicolon as comma in the adjacent-key shortcut.
        accepted = subtree_expected(b'{"a":1,"b":2}', 0, 13)
        detect("66 81 3c 33 2c 22 75", 4, ord(";"), b'{"a":1;"b":2}', accepted)

        # Redirect only the repeated object's number sum to its string hash.
        broken = subtree_expected(pair, 0, 13)
        bits = ((1 << 63) + struct.unpack("<Q", struct.pack("<d", 100.0))[0]) & MASK
        broken[-1] = (broken[-1] - bits) & MASK
        broken[-2] = (broken[-2] + bits) & MASK
        detect("48 8b 42 78 49 01 41 60", 7, 0x58, pair, broken)

    def test_member_prefix(self):
        self.build_pair(MEMBERS, "49 ff 41 10 49 01 69 40 4d 01 71 50")
        # The local decimal reader has a CPU-dependent packed path.
        # Repeat it with the dispatch pinned to the baseline ISA.
        dispatch = bytes.fromhex("41 0f b6 87 18 02 00 00")
        image = (self.base / "fast").read_bytes()
        self.assertIn(dispatch, image)
        sse = self.base / "sse"
        sse.write_bytes(image.replace(dispatch, bytes.fromhex("b8 01 00 00 00 90 90 90")))
        sse.chmod(0o700)
        first = r'"京":"\ud83c\udf0a","\u4eac":-0,"":false,"a":[],"a":{}'
        second = r'"\t":true,"x":null,"n":999999999999999999,"🌊":"a\tb"'
        batch = first + " \n,\t" + second
        docs = [batch[:n] for n in range(len(batch) + 1)]
        for token in ("", "00", "-0", "1.5", "1e10", "9" * 19, "9" * 60, "null", "true",
                      "falsX", "NULL", "t", "false", "[]", "{}", "[ ]", "[1]", "1x",
                      '{"w":1}', "[]x", r'"\q"', r'"\u0000"', r'"\uD800\uD800"',
                      r'"\uD800\uDC00"', r'"\udc00"', '"ab\x1f"', '"abc\\'):
            docs.append(batch + ', "next":' + token)
        for token in ('1e309', '5e-324', '-1e-360', '1.00000000000000011102230246251565404236316680908203125',
                      '[ ]', '[1,]', '[1, true]', '[1, "x"]', '[1,2.4e10, -5e-324]', '["a", "京", "\\n"]',
                      '[1, [2]]', '["x", 1]', '["x", "bad\\q"]', '[0, -0.5e+4]', '[-1e309]', '[', '[1 2]'):
            docs.append(batch + ', "array":' + token + ', "later":null')
        for mixed in (r'"a":[ "a", "\ud83c\udf0a" ],"b":0', r'"b":[-0,1e2,1.2e-50],"c":{}'):
            docs.extend(first + ',' + mixed[:n] for n in range(len(mixed) + 1))
        for gap in (" ", "\n\r\t", "\v", "\f", "\x1f", *("\n" + " " * n for n in (15, 16, 17, 31, 32, 63))):
            docs.append(gap.join(('"k"', ":", "42", ",", first, ",", second)))
        for before in ("", " ", "  ", "\t", " \r\n", " \f"):
            for after in ("", " ", "  ", "\n", " \r\n", " \v"):
                docs.append('"key"' + before + ':' + after + '-0.25, "k" : true')
        for n in range(34):
            docs.append('"' + "k" * n + '": "' + "v" * (65 - n) + r'\n\u00ff", "next":"a"')
        docs.extend(('"x":42, "a\\uZZZZ":3', '"x":0, "k" :', '"x":"a", "x":5,',
                     '"k":', '"k":-', '"k":-01', '"k":-0E', '"k":0e5', '"k":1.'))
        path = self.base / "input"
        for doc in docs:
            path.write_text(doc)
            want = self.run_cmd(self.base / "slow", path).stdout
            self.assertEqual(self.run_cmd(self.base / "fast", path).stdout, want, doc)
            self.assertEqual(self.run_cmd(sse, path).stdout, want, doc)

        # The next key must contribute nothing if its value is nested.
        batch += r', "b":[-0,2.5e-4],"s":["a","\t"],"x":[ ]'
        path.write_text(batch + ', "partial":[[1]]')
        result = list(map(int, self.run_cmd(self.base / "fast", path).stdout.split()))

        def stats(strings):
            hashes = lengths = 0
            for value in strings:
                h = 13 + 17
                for b in value.encode():
                    h = ((h ^ b) * ~13) & MASK
                    lengths += 1
                hashes += h
            return hashes & MASK, lengths

        keys, key_bytes = stats(["京", "京", "", "a", "a", "\t", "x", "n", "🌊", "b", "s", "x"])
        strings, string_bytes = stats(["🌊", "a\tb", "a", "\t"])
        bits = sum(struct.unpack("=Q", struct.pack("=d", x))[0] for x in (-0.0, 999999999999999999, -0.0, 2.5e-4))
        self.assertEqual(result[:15], [12, len(batch.encode()), 1, 4, 12, 4, 4, 1, 1, 1,
                                       key_bytes, string_bytes, keys, strings, bits & MASK])


if __name__ == "__main__":
    unittest.main()
