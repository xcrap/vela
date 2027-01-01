"""Check flat object batches, including rollback at a sibling boundary."""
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


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class FlatRows(NativeCase):
    def test_sibling_boundaries(self):
        src = self.base / "probe.vel"
        src.write_text(SOURCE)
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
            self.assertEqual(bytes.fromhex("f3 41 0f 7f 40 20") in exe.read_bytes(), label == "fast")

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


if __name__ == "__main__":
    unittest.main()
