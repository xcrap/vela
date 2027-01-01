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


if __name__ == "__main__":
    unittest.main()
