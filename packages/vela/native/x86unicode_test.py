"""Compare the fused JSON string scan with ordinary Vela and decoded UTF-8."""
import json
from pathlib import Path
import platform
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA

SOURCE = """
import json

fn main() {
    doc = readFile(arg(1))?
    removed = array(1)
    for i in 0..doc.len {
        if i != 0 && doc[i - 1] != 10 { continue }
        removed[0] = ~i
        token = json.portableHashText(doc, i, 17 + i, 1099511628211 + i, mut removed)
        print(token.value)
        print(token.end - i)
        print(removed[0])
    }
}
"""


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class Escapes(NativeCase):
    def test_hash_and_first_unconsumed_byte(self):
        src = self.base / "read.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", ROOT / "packages/vela/bootstrap/core/runtime.sh").stdout)
        label = "user_9600_json_portableHashText"
        self.assertIn(label + ":", asm)
        programs = []
        for name, listing in (
            ("slow", asm.replace("user_9600_json_", "user_9600_slow_")),
            ("fast", asm.replace(label + ":", label + ":\nb vc_trap")),
        ):
            path = self.base / "input.s"
            path.write_text(listing)
            exe = self.base / name
            self.run_cmd(ROOT / ".build/x86_64/vela-core-link", path, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            programs.append(exe)
        cases = []
        valid = [1, 2, 31, 32, 34, 92, 127, 128, 255, 2047, 2048, 0xd7ff, 0xe000, 0xffff,
                 0x10000, 0x1f6f0, 0x10ffff]
        rng = random.Random(165)
        valid.extend(rng.randrange(1, 0x110000) for _ in range(768))
        for i, cp in enumerate(valid):
            if 0xd800 <= cp <= 0xdfff:
                continue
            encoded = json.dumps(chr(cp))[1:-1] if cp > 65535 else f"\\u{cp:04X}"
            raw = "é" + "k" * (i % 64) + encoded + r'\r\n\t\b\f\\\"\/z'
            cases.append((raw, '"tail'))
        for broken in (r'\u0000', r'\udfff', r'\ud800x', r'\uDBFF\ue000', r'\ud800\u0000',
                       r'\uDC00\uDFFF', r'\ud800\ucccc', r'\Uabcd', r'\!', '\t', '\r', '"'):
            cases.append((r'a\n\u01ffb', broken))
        for slot in (2, 3, 4, 5, 8, 9, 10, 11):
            for bad in 'gGZ[/:@_é':
                pair = r'\uD800\udc00'
                cases.append(("aaa", pair[:slot] + bad + pair[slot+1:]))
        # Alternate every UTF-8 width and vary the byte at which an
        # adjacent escape breaks. No invalid unit may be committed.
        dense = r'\u0001\u007F\u0080\u07ff\u0800\uD7FF\ue000\uDBFF\uDFFF'
        for n in range(16):
            raw = "a" * n + dense * 8
            cases.append((raw, '"'))
            for slot in (2, 3, 4, 5, 8, 9, 10, 11):
                escaped = r'\ud800\udc00'
                cases.append((raw, escaped[:slot] + "g" + escaped[slot+1:]))
        doc = bytearray()
        expected = []
        mask = (1 << 64) - 1
        for raw, suffix in cases:
            start = len(doc)
            data = json.loads('"' + raw + '"').encode()
            h = 17 + start
            for b in data:
                h = ((h ^ b) * (1099511628211 + start)) & mask
            n = len(raw.encode())
            expected.extend([h, n, (~start + n - len(data)) & mask])
            doc.extend((raw + suffix + "\n").encode())
        path = self.base / "doc"
        path.write_bytes(doc)
        for program in programs:
            out = self.run_cmd(program, path).stdout
            self.assertEqual(list(map(int, out.splitlines())), expected)
        pair = br'\uDBff\uDFFF'
        for end in range(1, len(pair)+1):
            path.write_bytes(b"a" * (4096-end) + pair[:end])
            slow, fast = [self.run_cmd(program, path).stdout for program in programs]
            self.assertEqual(slow, fast)

    def test_string_runs(self):
        src = self.base / "read.vel"
        src.write_text("""
import json

fn probe(doc: string, i: u64, mut scratch: u64[]) {
    for k in 0..scratch.len { scratch[k] = 77 + k }
    run = json.portableStringRun(doc, i, ~i, 1099511628211+i, mut scratch)
    print(run.value)
    print(run.end)
    for x in scratch { print(x) }
}

fn main() {
    doc = readFile(arg(1))?
    scratch = array(3)
    short = array(1)
    for i in 0..doc.len {
        if i == 0 || doc[i-1] == 30 { probe(doc, i, mut scratch) }
    }
    probe(doc, ~0, mut scratch)
    probe(doc, 0, mut short)
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", ROOT / "packages/vela/bootstrap/core/runtime.sh").stdout)
        programs = []
        for name, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            path = self.base / "input.s"
            path.write_text(listing)
            exe = self.base / name
            self.run_cmd(ROOT / ".build/x86_64/vela-core-link", path, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            # The second chain must run with a separate accumulator.
            pair = bytes.fromhex("49 0f af fb 0f b6 04 33 48 31 c1 49 0f af cb")
            self.assertEqual(pair in exe.read_bytes(), name == "fast")
            programs.append(exe)

        cases = []
        # Zero, unequal and equal lengths, at either side of SIMD and
        # hash-group boundaries. Include raw multi-byte and escaped words.
        for n in (0, 1, 7, 8, 15, 16, 17, 31, 32, 33, 63, 64, 127):
            for m in (0, 1, 15, 16, 17, n):
                values = ["a" * n, "z" * m, "é🌊", "", "quoted \" and \\", "\t\n"]
                encoded = ",".join(json.dumps(x, ensure_ascii=False) for x in values)
                cases.append((encoded, values, ",false"))
        for separator in [",", ", ", " \t,\n\r   ", " " * 47 + "," + " " * 32]:
            values = ["one", "", "京", "🌊", "A\n"]
            raw = separator.join(map(json.dumps, values))
            for bad in ['"no end', r'"\u0000"', r'"\ud800"', r'"\udfff"', '"raw\t"', r'"\q"', '']:
                cases.append((raw, values, separator + bad))
                cases.append(("", [], bad or "null"))
        # A plain pair followed by an invalid second pair must preserve
        # each complete token, including the third one.
        cases.append(('"a","b","c"', ["a", "b", "c"], r',"\ud800\u0001"'))
        mask = (1 << 64) - 1
        doc = bytearray()
        expected = []
        for raw, values, suffix in cases:
            start = len(doc)
            data = [v.encode() for v in values]
            total = 0
            for value in data:
                h = mask ^ start
                for b in value:
                    h = ((h ^ b) * (1099511628211 + start)) & mask
                total += h
            end = start + len(raw.encode()) if values else 0
            expected.extend((len(values), end, total & mask, sum(map(len, data)), 79))
            doc.extend((raw + suffix + "\x1e").encode())
        expected.extend((0, 0, 0, 0, 79, 0, 0, 77))
        path = self.base / "doc"
        path.write_bytes(doc)
        for program in programs:
            out = self.run_cmd(program, path).stdout
            self.assertEqual(list(map(int, out.splitlines())), expected)
        tail = b'"first","second","' + br'\uD840\uDC00' + b'"'
        for width in range(1, len(tail) + 1):
            path.write_bytes(b"x" * (4095-width) + b"\x1e" + tail[:width])
            fast, slow = [self.run_cmd(program, path).stdout for program in programs]
            self.assertEqual(fast, slow, width)


if __name__ == "__main__":
    unittest.main()
