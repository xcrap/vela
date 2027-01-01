"""Check x86-64 JSON escaping, vector growth and the baseline fallback."""
from pathlib import Path
import platform
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA

LINK = ROOT / ".build/x86_64/vela-core-link"
RUNTIME = ROOT / "packages/vela/bootstrap/core/runtime.sh"
SOURCE = r"""
import json
import builder

fn probe(value: string) {
    out = byteVector()
    for i in 0..2 {
        // The second pass has room for the entire quoted string.
        clear(mut out)
        push(mut out, '!')
        json.appendString(mut out, value)
        push(mut out, '?')
        finished = builder.finish(out)
        if !finished.ok { fail(finished.error) }
        print(finished.value)
    }

    // Resume partial runs in a fresh vector as appendString does.
    s = "_" + value
    bytes = byteVector()
    p = json.portableAppendRun(mut bytes, s, 1)
    while p < s.len {
        json.portableAppendByte(mut bytes, s[p])
        p = json.portableAppendRun(mut bytes, s, p + 1)
    }
    if p != s.len || json.portableAppendRun(mut bytes, s, ~0) != s.len {
        fail("bad resume position")
    }
    text = builder.finish(bytes)
    if !text.ok { fail(text.error) }
    print(text.value)
}

fn main() {
    doc = readFile(arg(1))?
    if arg(2) == "whole" {
        probe(doc)
        return
    }
    start = 0
    for i in 0..doc.len {
        if doc[i] == '\n' {
            probe(slice(doc, start, i)?)
            start = i + 1
        }
    }
}
"""


def expected(s):
    body = "".join(f"\\u00{ord(c):02x}" if c < " " else "\\" + c if c in '"\\' else c for c in s)
    return f'!"{body}"?\n' * 2 + body + "\n"


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class JsonQuote(NativeCase):
    def test_append(self):
        src = self.base / "probe.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        versions = {"native": asm, "renamed": asm.replace("user_9600_json_", "user_9600_slow_"),
                    "unmarked": asm.replace(".Lmanaged_pair_scans", ".Lother_scans")}
        programs = []
        for name, listing in versions.items():
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / name
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            programs.append(exe)
            image = exe.read_bytes()
            # Both entry points require the managed ABI and reserved names.
            for code in ("62 f2 7d cc 63 ed", "41 c7 02 5c 75 30 30 41 0f b7 04 40"):
                self.assertEqual(bytes.fromhex(code) in image, name == "native")
            if name == "native":
                # Raise the required feature level so even a VBMI2 host
                # takes the ordinary appendString and checked SSE2 run.
                gate = bytes.fromhex("41 80 bf 1b 02 00 00 02")
                self.assertEqual(image.count(gate), 1)
                baseline = self.base / "baseline"
                baseline.write_bytes(image.replace(gate, gate[:-1] + b"\xff"))
                baseline.chmod(0o700)
                programs.append(baseline)

        rng = random.Random(160)
        cases = []
        for n in [*range(132), 191, 192, 193, 255, 256, 257, 303, 511, 512, 513, 4095, 4096, 4097]:
            # Every position for the last escape, both sides of vector
            # boundaries and lengths whose low byte alone is misleading.
            cases.extend(("x" * n, '"' * n, "\\" * n, "x" * n + '"\\',
                          "x" * n + "\x1f", "é京🌊" * n,
                          "".join(rng.choices('axé京 "\\', k=n))))
        path = self.base / "input.txt"
        path.write_bytes(("\n".join(cases) + "\n").encode())
        want = "".join(map(expected, cases))
        for exe in programs:
            self.assertEqual(self.run_cmd(exe, path, "lines").stdout, want, exe.name)

        every = "".join(map(chr, range(1, 128))) + "é京🌊\U0010ffff"
        for value in (every * 7, "\x01" * 2049, "a" * 2000 + "\n" + '"' * 1024):
            path.write_bytes(value.encode())
            for exe in programs:
                self.assertEqual(self.run_cmd(exe, path, "whole").stdout, expected(value), exe.name)


if __name__ == "__main__":
    unittest.main()
