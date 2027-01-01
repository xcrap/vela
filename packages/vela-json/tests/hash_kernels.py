"""Apple Silicon hash kernels and the portable body against independent references."""
import json
from pathlib import Path
import platform
import random
import re
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase

KERNELS = ROOT / "packages/vela-json/src/arm64/hash.s"
APPLE = sys.platform == "darwin" and platform.machine() == "arm64"
BASIS = 14695981039346656037
PRIME = 1099511628211
MASK = (1 << 64) - 1

# Call the kernel with known values in every register that belongs to the
# caller, and return a flag for each one that changed.
CHECKED = """
.globl _checked_hashSpans
.p2align 4
_checked_hashSpans:
    stp x29, x30, [sp, #-176]!
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    stp d8, d9, [sp, #96]
    stp d10, d11, [sp, #112]
    stp d12, d13, [sp, #128]
    stp d14, d15, [sp, #144]
    mov x9, sp
    str x9, [sp, #160]
""" + "".join(f"    mov x{n}, #{n * 257}\n" for n in range(19, 30)) + \
    "".join(f"    fmov d{n}, x{n + 11}\n" for n in range(8, 16)) + """
    bl .Njson_hashSpans
    mov x0, #0
    ldr x9, [sp, #160]
    mov x10, sp
    cmp x9, x10
    cinc x0, x0, ne
""" + "".join(f"    mov x9, #{n * 257}\n    cmp x{n}, x9\n    cinc x0, x0, ne\n" for n in range(19, 30)) + \
    "".join(f"    fmov x9, d{n}\n    mov x10, #{(n + 11) * 257}\n    cmp x9, x10\n    cinc x0, x0, ne\n"
            for n in range(8, 16)) + """
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp d8, d9, [sp, #96]
    ldp d10, d11, [sp, #112]
    ldp d12, d13, [sp, #128]
    ldp d14, d15, [sp, #144]
    ldp x29, x30, [sp], #176
    ret
"""


def apple(source):
    """Rewrite the few ELF spellings that tools/darwin/assembly.vel translates."""
    source = re.sub(r"(?m)^(\s*adrp\s+\w+,\s*)([.\w]+)", r"\1\2@PAGE", source)
    source = re.sub(r":lo12:([.\w]+)", r"\1@PAGEOFF", source)
    return source.replace(".section .rodata", ".section __TEXT,__const")


def fold(data, seed, factor):
    for byte in data:
        seed = (seed ^ byte) * factor & MASK
    return seed


class HashKernels(NativeCase):
    @unittest.skipUnless(APPLE, "Apple Silicon kernels")
    def test_kernels_against_scalar_references(self):
        source = apple(KERNELS.read_text()) + CHECKED
        for name in re.findall(r"(?m)^// hook user_9600_json_(\w+) ", source):
            source += f"\n.Njson_{name}_body:\n    b _body_{name}\n"
        listing = self.base / "hash.s"
        listing.write_text(source)
        program = self.base / "kernels"
        self.run_cmd("clang", "-O2", "-Wall", "-Werror", "-mcpu=apple-m1", Path(__file__).with_suffix(".c"),
                     listing, "-o", program)
        p = subprocess.run([program], capture_output=True, text=True, timeout=300)
        self.assertEqual((p.returncode, p.stdout), (0, "ok\n"), p.stderr)

    def test_names_are_private_to_the_file(self):
        """All linked kernels share one assembly unit with the runtime."""
        source = KERNELS.read_text()
        for name in re.findall(r"(?m)^(\.J\w+):", source) + re.findall(r"\.set (\.J\w+)", source):
            self.assertRegex(name, r"^\.J(hash_|entry_)")
        for name in re.findall(r"(?m)^\.macro (\w+)", source):
            self.assertRegex(name, r"^hash_")

    def test_spans_against_python(self):
        exe = self.build("""
import json
fn main() {
    doc = readFile(arg(1))?
    raw = readBlob(arg(2))?
    words = array(raw.len / 8)
    for i in 0..words.len {
        for j in 0..8 { words[i] = words[i] | (raw[8 * i + j] << (8 * j)) }
    }
    out = array(3)
    i = 0
    while i < words.len {
        used = words[i]
        spans = array(used)
        for j in 0..used { spans[j] = words[i + 3 + j] }
        out[0] = 5
        out[1] = 7
        json.hashSpans(doc, mut spans, used, words[i + 1], words[i + 2], mut out)
        print(text(out[0] - 5) + " " + text(out[1] - 7) + " " + text(out[2]))
        i = i + 3 + used
    }
}
""")
        rng = random.Random(6)
        alphabet = ["a", "Z", " ", "é", "京", "🌊", '"', "\\", "/", "\n", "\t", "\b", "\x01", "\x7f"]
        doc = bytearray()
        strings = []
        for n in list(range(201)) + [rng.randrange(3000) for _ in range(60)] + [5000, 9000]:
            for choices in (alphabet[:3], alphabet[:6], alphabet):
                value = "".join(rng.choice(choices) for _ in range(n))
                body = json.dumps(value, ensure_ascii=rng.random() < 0.5)[1:-1].encode()
                doc += b'"'
                strings.append((len(doc), len(body) * 2 + (b"\\" in body), value.encode()))
                doc += body + b'",' + b" " * rng.randrange(16)
        batches = []
        # Batches below eight strings always run the portable body.
        for count in list(range(20)) + [63, 64, 65, 129, len(strings)]:
            batches.append((rng.sample(strings, count), BASIS, PRIME))
        for seed in (0, 1, BASIS, MASK):
            for factor in (0, 1, 2, PRIME, MASK - 1, MASK):
                batches.append((rng.sample(strings, 40), seed, factor))
                batches.append((rng.sample(strings, 3), seed, factor))
        words = []
        expected = []
        for batch, seed, factor in batches:
            words += [2 * len(batch), seed, factor]
            for start, shape, _ in batch:
                words += [start, shape]
            expected.append(f"{sum(fold(v, seed, factor) for _, _, v in batch) & MASK} "
                            f"{sum(len(v) for _, _, v in batch)} 0")
        text, spans = self.base / "text", self.base / "spans"
        text.write_bytes(doc)
        spans.write_bytes(struct.pack(f"<{len(words)}Q", *words))
        self.assertEqual(self.run_cmd(exe, text, spans).stdout.splitlines(), expected)

    def test_bad_calls_fail_like_the_portable_body(self):
        """Fewer than eight strings always run the Vela body."""
        exe = self.build("""
import json
import scan
fn main() {
    doc = arg(1)
    room = scan.integer(arg(2), 0)
    used = scan.integer(arg(3), 0)
    start = scan.integer(arg(4), 0)
    shape = scan.integer(arg(5), 0)
    padding = scan.integer(arg(6), 0)
    spans = array(u64(room.value + padding.value))
    for i in 0..spans.len / 2 { spans[2 * i + 1] = 6 }
    spans[spans.len - 2] = u64(start.value)
    spans[spans.len - 1] = u64(shape.value)
    out = array(2)
    json.hashSpans(doc, mut spans, u64(used.value + padding.value), 7, 9, mut out)
    print(out[1] - u64(padding.value) / 2 * 3)
}
""")
        doc = "abc" + "x" * 40 + "\\u0041\\n\\u\\"
        n = len(doc)
        cases = [(2, 2, 0, 6), (2, 2, n, 0), (2, 2, n + 1, 0), (2, 2, n - 1, 4), (2, 2, -1, 0), (2, 2, -8, 32),
                 (2, 2, 1, -1), (2, 2, 1, -2), (2, 3, 0, 6), (2, 1, 0, 6), (2, 4, 0, 6), (2, 2, 43, 13),
                 (2, 2, 51, 5), (2, 2, 51, 7), (2, 2, n - 1, 3), (2, 2, 43, 17), (2, 2, 43, 23)]
        seen = set()
        for case in cases:
            results = []
            for padding in (0, 40, 2000):
                p = subprocess.run([exe, doc, *map(str, case), str(padding)], capture_output=True, text=True, timeout=30)
                results.append((p.returncode, p.stdout, p.stderr))
            self.assertEqual(results[0], results[1], case)
            self.assertEqual(results[0], results[2], case)
            seen.add(results[0][0] == 0)
        self.assertEqual(seen, {True, False})


if __name__ == "__main__":
    unittest.main(verbosity=2)
