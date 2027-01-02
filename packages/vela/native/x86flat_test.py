"""Check object and member batches, including rollback at a sibling boundary."""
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

fn probe(doc: string, start: u64, n: u64) {
    stats = array(n)
    for i in 0..n { stats[i] = ~i }
    print(json.portableSubtree(doc, start, n+17, ~n, mut stats))
    for value in stats { print(value) }
}

fn main() {
    doc = readFile(arg(1))?
    probe(doc, 0, 13)
    probe(doc, ~0, 13)
    probe(doc, doc.len, 13)
    probe(doc, 0, 0)
    probe(doc, 0, 12)
    probe(doc, 2, 15)
}
"""


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class FlatRows(NativeCase):
    def build_pair(self, source, marker):
        src = self.base / "probe.vel"
        src.write_text(source)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        for label, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            # Ensure the native side actually emitted the summary stores.
            self.assertEqual(bytes.fromhex(marker) in exe.read_bytes(), label == "fast")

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
        # The numeric shortcut requires the same answer on baseline x86-64.
        dispatch = bytes.fromhex("41 0f b6 87 18 02 00 00")
        image = (self.base / "fast").read_bytes()
        self.assertIn(dispatch, image)
        sse = self.base / "sse"
        sse.write_bytes(image.replace(dispatch, bytes.fromhex("b8 01 00 00 00 90 90 90")))
        sse.chmod(0o700)
        path = self.base / "input"
        for doc in docs:
            path.write_text(doc)
            want = self.run_cmd(self.base / "slow", path).stdout
            self.assertEqual(self.run_cmd(self.base / "fast", path).stdout, want, doc)
            self.assertEqual(self.run_cmd(sse, path).stdout, want, doc)

        # A failed value must not commit even a prefix of its totals.
        before = [~i & MASK for i in range(13)]
        path.write_text(first[:-1])
        values = list(map(int, self.run_cmd(self.base / "fast", path).stdout.split()))
        self.assertEqual(values[:14], [0, *before])

        # Verify the exact stop, wrapping addition, duplicate keys,
        # escaped bytes and signed zero independently of the fallback.
        def folded(raw):
            h = 30
            for byte in raw:
                h = ((h ^ byte) * ~13) & MASK
            return h

        body = r'{"k":[-0,true,null,{"k":"\u4eac"}],"k":false}'
        path.write_text(body + " \n,more")
        values = list(map(int, self.run_cmd(self.base / "fast", path).stdout.split()))
        add = [2, 1, 3, 1, 1, 1, 1, 1, 3, 3, 3 * folded(b"k"), folded("京".encode()), 1 << 63]
        self.assertEqual(values[:14], [len(body), *((a + b) & MASK for a, b in zip(before, add))])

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
