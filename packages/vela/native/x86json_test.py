"""Check the managed JSON SSE2 entry points against portable Vela and Python."""
from pathlib import Path
import platform
import re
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

fn probe(doc: string, raw: Blob, at: u64) {
    seed = 0xff0123456789abcd + at
    run = json.portableHashRun(raw, at, seed, at * 0x80abc00000000139)
    n = json.portableDigits(doc, at, seed)
    print(json.skip(doc, at))
    print(n.value)
    print(n.end)
    print(json.portableStringStop(raw, at))
    print(run.value)
    print(run.end)
    fixed = json.portableFixed(doc, at)
    print(fixed.coefficient)
    print(fixed.shape)
}

fn main() {
    doc = readFile(arg(1))?
    raw = readBlob(arg(2))?
    for i in 0..raw.len + 2 { probe(doc, raw, i) }
    probe(doc, raw, ~0)
}
"""


def expected(doc, raw, at):
    seed = (0xff0123456789abcd + at) & MASK
    pos = at
    while pos < len(doc) and doc[pos] in b" \n\t\r":
        pos += 1
    n, stop = seed, at
    while stop < len(doc) and 48 <= doc[stop] <= 57:
        n = (10 * n + doc[stop] - 48) & MASK
        stop += 1
    h, end = seed, at
    while end < len(raw) and raw[end] >= 32 and raw[end] not in (34, 92):
        h = ((h ^ raw[end]) * (at * 0x80abc00000000139)) & MASK
        end += 1
    # Match the entire digit run, including any leading zeroes. A
    # following exponent always requires the general number parser.
    fixed = (0, 0)
    if at < len(doc):
        match = re.compile(rb"([0-9]+)(?:\.([0-9]*))?").match(doc, at)
        if match:
            whole, tail = match.groups()
            digits = whole + (tail or b"")
            if (tail != b"" and len(digits) <= 19 and not (whole.startswith(b"0") and len(whole) > 1)
                    and doc[match.end():match.end()+1] not in (b"e", b"E")):
                fixed = int(digits), len(match[0]) * 256 + len(tail or b"")
    return pos, n, stop, min(len(raw), end), h, end, *fixed


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class JsonScans(NativeCase):
    def test_native_and_portable(self):
        src = self.base / "probe.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        doc_path = self.base / "input.txt"
        raw_path = self.base / "input.bin"
        # Test both gates independently. Renaming every JSON symbol
        # leaves all other managed optimizations available.
        versions = {"native": asm, "portable": asm.replace("user_9600_json_", "user_9600_slow_"),
                    "unmarked": asm.replace(".Lmanaged_pair_scans", ".Lother_scans")}
        for name, listing in versions.items():
            native = name == "native"
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / name
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            image = exe.read_bytes()
            for code in ("42 0f b6 4c 13 0f 48 31 cf 49 0f af fb",
                         "48 3b 73 f8 73 06 80 3c 33 20 76 08 48 89 f3",  # EOF or token, next BL replaces link
                         "f3 0f 6f 44 0b 10 66 0f 74 c1 66 0f d7 d0",  # second space block
                         "f6 c2 04 74 38 42 0f b6 4c 13 00",  # four checked hash bytes
                         "c4 e2 79 00 44 08 50 c4 e2 79 04 40 20",  # fractional digits
                         "66 0f 74 c2 66 0f d7 c0 35 ff ff 00 00",  # indentation
                         "c1 e8 08 0f b6 c8 83 e9 30 83 f9 09",  # integer prefix
                         "48 69 ff 10 27 00 00 48 01 c7", "66 0f ef c3 66 0f de c2", "66 0f f8 c2 66 0f 6f c8",
                         "66 0f 74 f4 66 0f eb ce", "48 c1 e0 08 48 09 c6 48 89 fb"):
                self.assertEqual(bytes.fromhex(code) in image, native, code)
            if native:
                # Replay each native probe with only the cached SSE2 width.
                dispatch = bytes.fromhex("41 0f b6 87 18 02 00 00")
                self.assertIn(dispatch, image)
                baseline = self.base / "sse2"
                baseline.write_bytes(image.replace(dispatch, bytes.fromhex("b8 01 00 00 00 90 90 90")))
                baseline.chmod(0o700)
                # Change the shared token/EOF return to zero. On an empty
                # document, offsets 1 and ~0 must both survive unchanged.
                stop = bytes.fromhex("48 3b 73 f8 73 06 80 3c 33 20 76 08 48 89 f3")
                fault = self.base / "zero-offset"
                fault.write_bytes(image.replace(stop, stop[:-2] + b"\x31\xdb"))
                fault.chmod(0o700)
                doc_path.write_bytes(b"")
                raw_path.write_bytes(b"")
                rows = self.run_cmd(fault, doc_path, raw_path).stdout.split()
                self.assertEqual(list(map(int, rows[::8])), [0, 0, 0])
            for width in [0, 1, 7, 8, 15, 16, 17, 31, 32, 33, 65]:
                # Run from every alignment, including starts on UTF-8
                # continuation bytes, past EOF and at the wrapping limit.
                doc = (b" \x0b \x0c a b \t x \r1\na\tx\t\rb\x1c = " + b"1234567890" * 7 + b"a" + b" \n\r\t" * 17 + b"\x0b" +
                       bytes(range(1, 128)) + "🌊京".encode() + b"0.0,12e+3;0E2;01.5;2.,00;19.001;0.000000000000000001;" +
                       b"1234567890123456789.8;1.234567890123456789;1.2345678901234567890;" +
                       b"1.00000000,12.3456789012345678,00.000000000,0.99999999e5," +
                       b",".join(b"0." + b"2" * k + b"/1234567890" for k in range(10)) +
                       b",".join(b"2." + b"3" * k + b":3333333333" for k in range(10)) +
                       # An exponent marker must survive at every digit lane.
                       b",".join(b"7" * k + b"E5/4." + b"2" * k + b"e9" for k in range(1, 9)) +
                       b"7" * width + (b" " if width == 31 else b""))
                raw = (b"A" * 50 + b'"' + b"z" * 50 + b"\\" + b"X" * 50 + b"\x1f" +
                       bytes(range(256)) + b"b" * width + b"\x1f" +
                       (b" !#$%~\x7f\x80\xfe\xff" * 7) + b"\\")
                if width == 1:
                    # Check all SIMD digit counts, including a second point,
                    # exponents, whitespace, and invalid control characters.
                    doc += b",".join(b"13." + b"456789123456789123"[:k] + tail
                                     for k in range(19) for tail in (b".5", b"E5", b"e9", b"x19"))
                    doc += b"\n" + b" " * 64 + b"\t" + b" " * 31 + b"\x0b"
                    doc += b"".join(b"\n" + b" " * n + end for n in (0, 1, 15, 16, 31, 32, 33)
                                    for end in (b"x", b"\x0b", b"\r \ty"))
                    raw += b"".join(b"q" * n + b'"' for n in range(32))
                    raw += (b"z" * 63 + b'"') * 18
                    # Distinct high-bit bytes expose dropped or repeated
                    # lanes, even at unaligned ends and consecutive stops.
                    raw += b"".join(bytes(range(128, 128+n)) + b'\\"'
                                    for n in (15, 16, 17, 31, 32, 33, 47, 48, 63, 64, 65))
                raw += b"z" * max(0, len(doc) - len(raw))
                if width == 0:
                    doc = raw = b""
                doc_path.write_bytes(doc)
                raw_path.write_bytes(raw)
                values = list(map(int, self.run_cmd(exe, doc_path, raw_path).stdout.split()))
                if native:
                    fallback = self.run_cmd(baseline, doc_path, raw_path).stdout.split()
                    self.assertEqual(values, list(map(int, fallback)))
                for row, at in enumerate([*range(len(raw) + 2), MASK]):
                    self.assertEqual(tuple(values[8*row:8*row+8]), expected(doc, raw, at),
                                     (name, width, at))
                self.assertEqual(len(values), (len(raw) + 3) * 8)

    def build_subtree(self):
        src = self.base / "probe.vel"
        src.write_text("""
import json

fn main() {
    stats = array(13)
    print(json.portableSubtree(arg(1), 0, 7, 31, mut stats))
    for value in stats { print(value) }
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        symbol = "user_9600_json_portableSubtree:"
        self.assertIn(symbol, asm)
        for label, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_")),
                               ("exact", asm.replace(symbol, symbol + "\nb vc_trap"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            loads = bytes.fromhex("f3 0f 6f 44 33 01 f3 0f 6f 4c 33 11")
            self.assertEqual(loads in exe.read_bytes(), label != "slow")

    def test_subtree_indentation(self):
        self.build_subtree()
        for width in (*range(34), 47, 48, 63, 64):
            gap = "\n" + " " * width
            row = gap.join(("{", '"name"', ":", '"a long example with multiple words"', ",", '"ids": []', "}"))
            for doc in ("[" + gap + "]", row, row.replace(gap, gap + "\t\r", 1)):
                # Trap on any fallback in these valid cases.
                want = self.run_cmd(self.base / "slow", doc).stdout
                self.assertEqual(self.run_cmd(self.base / "exact", doc).stdout, want, doc)
            for doc in ("[" + gap, row.replace(gap, gap + "\x0b", 1), row[:-1] + "]"):
                self.assertEqual(self.run_cmd(self.base / "fast", doc).stdout,
                                 self.run_cmd(self.base / "slow", doc).stdout, doc)

    def test_repeated_string_values(self):
        self.build_subtree()
        image = (self.base / "fast").read_bytes()
        load = bytes.fromhex("8b 42 08 48 01 c6 48 8b 7a 10 8b 52 0c")
        self.assertEqual(image.count(load), 1)
        # Substitute the raw size for the decoded size only on a hit.
        fault = self.base / "fault"
        fault.write_bytes(image.replace(load, load[:-1] + b"\x08"))
        fault.chmod(0o700)

        for width in range(125, 137):
            text = br'\n\uD83C\uDF0A\t'
            word = b'"' + b"x" * (width - len(text)) + text + b'"'
            other = word[:65] + b"y" + word[66:]
            smaller = other[:49] + other[50:]
            for parts, hits in (([word, word], 1), ([word, other, word], 0),
                                ([word, other, other], 1), ([word, smaller, word], 1)):
                doc = (b"[" + b",".join(parts) + b"]").decode()
                want = self.run_cmd(self.base / "slow", doc).stdout
                self.assertEqual(self.run_cmd(self.base / "exact", doc).stdout, want)
                values = list(map(int, want.split()))
                if len(word) >= 128:
                    values[10] += hits * (len(text) + 2 - 6)
                self.assertEqual(list(map(int, self.run_cmd(fault, doc).stdout.split())), values)

            # Colliding prefixes with a changed middle, escape, quote or
            # truncated input must never inherit the first string's result.
            for second in (word[:80] + b"\x1f" + word[81:], word.replace(br"\n", br"\q"),
                           word[:-1] + b'x"', word[:-1], word[:-7], word[:18] + b'"'):
                doc = (b"[" + word + b"," + second + b"]").decode()
                self.assertEqual(self.run_cmd(self.base / "fast", doc).stdout,
                                 self.run_cmd(self.base / "slow", doc).stdout, doc)

    def test_tokens(self):
        # Keep every fast entry paired with its unmodified portable body.
        # Probe both successful and failing starts, including an explicit
        # atom tag which may differ from the actual byte in the source.
        src = self.base / "probe.vel"
        src.write_text("""
import json

fn probe(doc: string, i: u64) {
    token = json.portableQuoted(doc, i)
    print(token.end)
    print(token.size)
    print(json.stringEnd(doc, i))
    print(json.numberEnd(doc, i))
    print(json.portableAtom(doc, i, 't'))
    print(json.portableAtom(doc, i, 'n'))
    print(json.portableAtom(doc, i, 'f'))
    print(json.portableAtom(doc, i, '0'))
}

fn main() {
    doc = readFile(arg(1))?
    for i in 0..doc.len + 2 { probe(doc, i) }
    probe(doc, ~0)
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        for label, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            for code in ("48 8d 5e 01 4c 29 d6 48 ff ce", "81 3c 33 74 72 75 65"):
                self.assertEqual(bytes.fromhex(code) in exe.read_bytes(), label == "fast", code)
        path = self.base / "input.txt"
        tokens = ['"京🌊"', r'"☀\u2600\\"', r'"\ud83c\udf0a"', r'"\u0000"', r'"\ud800"',
                  '"\t"', '"a\n"', '"', "1e", "0e+4", "-01", "-0", "00.1", "3.4e-9", "2.E", "0.",
                  "123456789" * 10, "null", "true", "false", "True", "false!", "truth", "nulL", "eurt", "llun", "slafe"]
        for n in range(34):
            tokens.extend(['"' + 'x'*n + end for end in ('"', '\\n"', '\x1f"', '\\q"')])
        for doc in ["|".join(tokens), "", "true", "false", "fals", "nul", "0", "1", "1e", "-3",
                    *['"' + 'a'*n + '"' for n in (0, 1, 7, 8, 15, 16, 17, 47, 64)], '"' + 'x'*84]:
            path.write_text(doc)
            want = self.run_cmd(self.base / "slow", path).stdout
            self.assertEqual(self.run_cmd(self.base / "fast", path).stdout, want, doc[:40])

    def test_repeated_layout(self):
        src = self.base / "probe.vel"
        src.write_text("""
import json
import scan

fn direct(doc: string, data: Blob, mode: string) {
    source = scan.asBytes(doc)
    words = source.value
    plan = vector()
    push(mut plan, 8 | (1 << 8))
    push(mut plan, scan.little64(words, 0))
    push(mut plan, 8 | (2 << 8))
    if mode != "short" { push(mut plan, scan.little64(words, 10)) }
    row = array(2)
    row[1] = 77
    print(json.portableRepeat(doc, data, 0, 2, plan, mut row))
    for v in row { print(v) }
}

fn main() {
    doc = arg(1)
    if arg(2) != "" {
        if arg(2) == "other" {
            direct(doc, scan.asBytes(arg(3))?, arg(2))
        } else {
            direct(doc, scan.asBytes(doc)?, arg(2))
        }
        return
    }
    fields = dict()
    fields["amount"] = 0
    fields["description"] = 0
    row = array(6)
    print(json.numericRows(doc, "items", 1, mut fields, mut row))
    for v in row { print(v) }
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        symbol = "user_9600_json_portableRepeat"
        # A trap at the ordinary entry proves that an exact match completes
        # in native code. A second copy keeps the body for fallback tests.
        trap = asm.replace(symbol + ":", symbol + ":\nb vc_trap")
        for label, listing in (("fast", asm), ("slow", asm.replace(symbol, "ordinaryRepeat")),
                               ("exact", trap)):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            self.assertEqual(bytes.fromhex("0f b6 0f 44 0f b6 47 01 49 ff c8") in exe.read_bytes(),
                             label != "slow")

        def compare(a, b):
            doc = '{"items":[' + a + ',' + b + ',' + a + ']}'
            self.assertEqual(self.run_cmd(self.base / "fast", doc).stdout,
                             self.run_cmd(self.base / "slow", doc).stdout, doc)

        for width in range(5, 26):
            prefix = '{"' + 'x' * (width - 4) + '":'
            row = prefix + '1.03,"amount":9999999999999999999,"description":"京🌊"}'
            compare(row, row)
            compare(row, row.replace("x", "y"))
            if width <= 24:
                doc = '{"items":[' + row + ',' + row + ']}'
                self.assertEqual(self.run_cmd(self.base / "exact", doc).stdout,
                                 self.run_cmd(self.base / "slow", doc).stdout, doc)
        # Literal fields can be ignored or retained as offsets. Exact
        # layouts must stay in the native loop even with a short tail.
        for value in ("true", "false", "null"):
            row = '{"description":' + value + ',"flag":' + value + ',"amount":12345678}'
            doc = '{"items":[' + row + ',' + row + ']}'
            self.assertEqual(self.run_cmd(self.base / "exact", doc).stdout,
                             self.run_cmd(self.base / "slow", doc).stdout, doc)
            for bad in (value[:-1], value[:-1] + "X", value + "0"):
                compare(row, row.replace(value, bad, 1))
                compare(row, row.replace('"flag":' + value, '"flag":' + bad))
        # Special bytes on both sides of vector boundaries. Verify the
        # offset of the next field even after fallback from a later block.
        for n in (0, 1, 15, 16, 17, 31, 32, 33, 63, 64):
            row = '{"description":"' + 'x'*n + '","amount":9876543210123456789}'
            for ending in ('"', r'\n"', r'\q"', '\x1f"', '🌊"'):
                compare(row, row.replace('","amount"', ending + ',"amount"'))

        row = '{"amount":2,"description":"hello","other":5.67}'
        for value in ("0", "01", "124", "1.1", "1e2", "7" * 19, str(1 << 64), "true"):
            compare(row, row.replace(":2,", ":" + value + ","))
        for value in ('""', '"a\\\\b"', '"a\\q"', '"a\t"', '1.', '1.0', '1e-', '1E+4', '-2', '[]'):
            compare(row, row.replace('"hello"', value))
        for cut in range(len(row)):
            compare(row, row[:cut])

        # A failed second field leaves the first write visible. A distinct
        # Blob must supply the prefix checks, even for an identical length.
        doc = '{"name":13,"rate":4567890}'
        for label in ("fast", "slow"):
            exe = self.base / label
            self.assertEqual(self.run_cmd(exe, doc, "other", doc.replace("rate", "else")).stdout,
                             "0\n13\n77\n")
            self.assertEqual(self.run_cmd(exe, doc.replace("456", "4e+"), "invalid").stdout,
                             "0\n13\n4\n")
            self.run_cmd(exe, doc, "short", status=70)

    def test_event_tape(self):
        # Compare the full destination, including unused sentinels. Failed
        # parses must clear exactly the same prefix as the portable walk.
        src = self.base / "probe.vel"
        src.write_text("""
import json

fn probe(doc: string, n: u64) {
    tape = array(n)
    for i in 0..n { tape[i] = 1234 + i }
    print(json.events(doc, mut tape))
    for i in 0..n { print(tape[i]) }
}

fn main() {
    doc = readFile(arg(1))?
    for n in 0..19 { probe(doc, n) }
    probe(doc, doc.len + 2)
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        for label, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_")),
                               ("unmarked", asm.replace(".Lmanaged_pair_scans", ".Lother_scans"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            marker = bytes.fromhex("41 51 41 54 49 89 e4 31 ff 45 31 c0")
            self.assertEqual(marker in exe.read_bytes(), label == "fast", label)

        path = self.base / "input.txt"
        nested = '{"🌊":[0,1.53e-8,-10E+2,{"x":true,"x":null},[],{},false],"":"京"}'
        docs = [nested[:n] for n in range(len(nested) + 1)]
        docs.extend(["[" * n + "0" + "]" * n for n in (126, 127, 128, 129)])
        docs.extend(['{"k":' * n + '[]' + '}' * n for n in (127, 128, 129)])
        docs.extend(['"a\n"', r'{"k":"\\\u03bd"}', '{"x": [2]}', ' 1 ', '["",]', '[,1]', '[[]}',
                     '{1:0}', '{"a"}', '{"a":}', '[{} , {}]', '[null]true', 'true false', '["\x01"]'])
        for atom in ("0", "00", "-01", "-0", "-1.0", "0e+4", "1e", "1e-", "1x", "2.E", "0.", "-", ".1",
                     "123456789" * 10, "null", "true", "false", "True", "truth", "fals", "nulL", "falsz"):
            docs.extend([atom, '[{},' + atom + ',[]]'])
        for doc in docs:
            path.write_text(doc)
            want = self.run_cmd(self.base / "slow", path).stdout
            for label in ("fast", "unmarked"):
                self.assertEqual(self.run_cmd(self.base / label, path).stdout, want, (label, doc[:40]))

    def test_stream_blocks(self):
        # The portable body and the native body must publish the same
        # prefix even if a later row fails after writing scratch words.
        src = self.base / "probe.vel"
        src.write_text("""
import json

fn probe(doc: string, raw: Blob, at: u64) {
    number = json.portableBinary(doc, at)
    print(number.value)
    print(number.end)
    removed = array(1)
    removed[0] = ~0
    run = json.portableHashSimple(raw, at, at + 17, ~at, mut removed)
    print(run.value)
    print(run.end)
    print(removed[0])
}

fn main() {
    doc = readFile(arg(1))?
    raw = readBlob(arg(1))?
    for i in 0..doc.len+2 { probe(doc, raw, i) }
    probe(doc, raw, ~0)
    for n in 0..12 {
        values = array(n)
        for j in 0..n { values[j] = ~j }
        rows = json.portableNumberRows(doc, 0, mut values)
        print(rows.value)
        print(rows.end)
        for v in values { print(v) }
    }
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        for label, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            for marker in ("49 ff 00 48 83 c6 02", "f2 43 0f 5e 04 c3", "48 09 eb 4b 89 1c cc",
                           "c4 82 71 00 4c 83 f0"):  # shuffle out the decimal point
                self.assertEqual(bytes.fromhex(marker) in exe.read_bytes(), label == "fast", marker)
            if label == "fast":
                baseline = self.base / "sse2"
                baseline.write_bytes(exe.read_bytes().replace(bytes.fromhex("41 0f b6 87 18 02 00 00"),
                                                              bytes.fromhex("b8 01 00 00 00 90 90 90")))
                baseline.chmod(0o700)
        row = "[1,-0,12.345678901234567],[-2,3.141592653589793,4],[5]"
        docs = [row[:n] for n in range(len(row)+1)]
        docs += ["[1],[" + value + "]" for value in ("", "01", "1.", "-", "1e2", "1.0,", "null",
                 "9007199254740993", "9223372036854775807", "9223372036854775808", "99999999999999999999")]
        docs += [("q" * k + r'\n\r\t\b\f\"\/\\' + "京🌊" + suffix)
                 for k in (0, 1, 15, 16, 17, 63, 64) for suffix in ('"', "\\", r"\q", r"\u00e9", "\x1f")]
        # Probe each offset with the same inputs on AVX2, forced SSE2
        # and the portable body. Cover the three point positions, every
        # tail width, the last whole vector, and uncommitted prefixes.
        docs.append(",".join(prefix + "3141592653589793"[:n]
                             for prefix in ("1.23", "12.3", "123.") for n in range(17)))
        docs.append(" ".join(["00.1234", ".12345", "1.2.34", "0.1234", "1.123e9",
                              "23.15E-6", "345.9.9", "2.京3", "42.9/", "4!2.3",
                              "2.2250738585072014E-308", "99.9999999999999999,"]))
        docs += ["[1,-12.345678901234567,123.456789012345678,9]",
                 "21.3456789012345678,", "21.3456789012345678"]
        path = self.base / "input"
        for doc in docs:
            path.write_text(doc)
            want = self.run_cmd(self.base / "slow", path).stdout
            for label in ("fast", "sse2"):
                self.assertEqual(self.run_cmd(self.base / label, path).stdout, want, (label, doc))

    def test_flat_objects(self):
        # A partial object can leave scratch entries. Match the portable
        # prefix even if a later member or delimiter requires fallback.
        src = self.base / "probe.vel"
        src.write_text("""
import json

fn probe(doc: string, start: u64, n: u64) {
    fields = array(n)
    for i in 0..n { fields[i] = ~i }
    flat = json.portableFlat(doc, start, n+17, ~n, mut fields)
    print(flat.value)
    print(flat.end)
    for field in fields { print(field) }
}

fn main() {
    doc = readFile(arg(1))?
    probe(doc, ~0, 3)
    for n in 0..13 { probe(doc, 0, n) }
    for i in 0..doc.len+2 { probe(doc, i, 12) }
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        for label, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            self.assertEqual(bytes.fromhex("4b 89 3c c8 4b 89 54 c8 08 4b 89 44 c8 10")
                             in exe.read_bytes(), label == "fast")
        obj = '{"京":0, "":[], "京":{}, "🌊":999999999999999999}'
        docs = [obj[:i] for i in range(len(obj)+1)]
        docs += ['{"x":3, "z":' + token + '}' for token in
                 ("", "1.5", "-1", "1e10", "0e1", "00", "01", "0,", "null", "true", "[]",
                  "{}", "[ ]", "[1]", "1x", "[]x", "1234567890123456789", "9"*50)]
        for width in (0, 1, 15, 16, 17, 31, 32, 63):
            gap = "\r\n" + " " * width + "\t"
            docs += [gap.join(['{', '"field"', ':', '7', ',', '"field"', ':', '[]', '}']),
                     '{' + gap + '\x0b"f":1}', '{"' + 'x'*width + '\\n":3}', '{"x\n":0}']
        path = self.base / "input"
        for doc in docs:
            path.write_text(doc)
            want = self.run_cmd(self.base / "slow", path).stdout
            self.assertEqual(self.run_cmd(self.base / "fast", path).stdout, want, doc)

    def test_reserved_identifiers(self):
        src = self.base / "probe.vel"
        for name in ("skip", "portableHashRun", "portableStringStop", "portableDigits", "portableFixed",
                     "portableQuoted", "stringEnd", "numberEnd", "portableAtom", "portableRepeat", "portableEvents",
                     "portableBinary", "portableNumberRows", "portableHashSimple", "portableFlat"):
            src.write_text(f"fn json_{name}() -> u64 {{ return 1 }}\nfn main() {{ print(42) }}\n")
            error = self.run_cmd(VELA, "check", src, "--self-hosted", status=1).stderr
            self.assertIn("reserved identifier", error)


if __name__ == "__main__":
    unittest.main()
