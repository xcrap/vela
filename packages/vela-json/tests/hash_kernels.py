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

# Call a kernel with known values in every register that belongs to the
# caller. Return its results and count the registers that changed.
CHECKED = """
.globl _checked_NAME
.p2align 4
_checked_NAME:
    stp x29, x30, [sp, #-192]!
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
    bl .Njson_NAME
    stp x0, x1, [sp, #168]
    mov x0, #0
    ldr x9, [sp, #160]
    mov x10, sp
    cmp x9, x10
    cinc x0, x0, ne
""" + "".join(f"    mov x9, #{n * 257}\n    cmp x{n}, x9\n    cinc x0, x0, ne\n" for n in range(19, 30)) + \
    "".join(f"    fmov x9, d{n}\n    mov x10, #{(n + 11) * 257}\n    cmp x9, x10\n    cinc x0, x0, ne\n"
            for n in range(8, 16)) + """
    adrp x9, _changed@PAGE
    str x0, [x9, _changed@PAGEOFF]
    ldp x0, x1, [sp, #168]
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp d8, d9, [sp, #96]
    ldp d10, d11, [sp, #112]
    ldp d12, d13, [sp, #128]
    ldp d14, d15, [sp, #144]
    ldp x29, x30, [sp], #192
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
        source = apple(KERNELS.read_text())
        for name in re.findall(r"(?m)^// hook user_9600_json_(\w+) ", source):
            source += f"\n.Njson_{name}_body:\n    b _body_{name}\n" + CHECKED.replace("NAME", name)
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
        entries = re.findall(r"(?m)^// hook user_9600_json_\w+ \.Njson_(\w+)$", source)
        names = re.findall(r"(?m)^\.Njson_(\w+):", source) + re.findall(r"\.set \.Njson_(\w+)", source)
        self.assertEqual(len(names), len(re.findall(r"(?m)^[._A-Za-z]\w*:|\.set ", source)))
        self.assertGreater(len(names), 50)
        for name in names:
            self.assertTrue(name.startswith("hash_") or name in entries, name)
        for name in re.findall(r"(?m)^\.macro (\w+)", source):
            self.assertRegex(name, r"^hash_")
        # The platform owns x18.
        self.assertIsNone(re.search(r"\b[xw]18\b", source))

    def test_spans_against_python(self):
        exe = self.build("""
import json
fn main() {
    doc = readFile(arg(1))?
    data = readBlob(arg(1))?
    wide = heap(data.len + 6)
    copyBytes(mut wide, 3, data, 0, data.len)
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
        // The same strings in bytes, whole and as a view inside other bytes.
        sums = array(4)
        json.hashSpansBytes(data, mut spans, used, words[i + 1], words[i + 2], mut sums)
        json.hashSpansBytes(view(wide, 3, data.len), mut spans, used, words[i + 1], words[i + 2], mut sums)
        if sums[0] != 2 * (out[0] - 5) || sums[1] != 2 * (out[1] - 7) || sums[2] != 0 { fail("bytes differ") }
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
        # Batches below eight strings take a loop instead of the lanes.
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

    def test_runs_against_python(self):
        exe = self.build("""
import json
import scan
fn main() {
    data = readBlob(arg(1))?
    seed = scan.integer(arg(2), 0)
    factor = scan.integer(arg(3), 0)
    removed = array(2)
    i = 0
    while i < data.len {
        run = json.portableHashRun(data, i, u64(seed.value), u64(factor.value))
        removed[0] = 0
        simple = json.portableHashSimple(data, i, u64(seed.value), u64(factor.value), mut removed)
        print(text(run.value) + " " + text(run.end) + " " + text(simple.value) + " " + text(simple.end) +
            " " + text(removed[0] + removed[1]))
        i = simple.end + 1
    }
}
""")
        rng = random.Random(16)
        letters = {"n": 10, "r": 13, "t": 9, "b": 8, "f": 12, '"': 34, "\\": 92, "/": 47}
        for seed, factor in ((BASIS - 2**64, PRIME), (0, 3), (-1, -1), (7, 6), (1, 0)):
            doc = bytearray()
            expected = []
            for n in [*range(0, 420, 3), 511, 512, 1023, 1024, 1025, 1037, 1038, 1039, 2100, 5000, 70000]:
                start = len(doc)
                first = None
                value = bytearray()
                escapes = 0
                while len(value) < n:
                    part = bytes(rng.choice(b"abc xyz\x7f\x80\xc3\xff'~!#") for _ in range(rng.choice((3, 40, 700, n))))
                    part = part[:n - len(value)]
                    doc += part
                    value += part
                    if len(value) < n and rng.random() < 0.8:
                        if first is None:
                            first = (bytes(value), len(doc))
                        letter = rng.choice(list(letters))
                        doc += b"\\" + letter.encode()
                        value.append(letters[letter])
                        escapes += 1
                plain, end = first or (bytes(value), len(doc))
                expected.append(f"{fold(plain, seed & MASK, factor & MASK)} {end} "
                                f"{fold(value, seed & MASK, factor & MASK)} {len(doc)} {escapes}")
                # An invalid escape, a control byte or the closing quote.
                doc += rng.choice((b'"', b"\x00", b"\x1f")) if n % 2 else b"\\"
                if n % 2 == 0:
                    # The next string starts after the backslash.
                    doc += b"" if doc[-1:] != b"\\" else b"\x01"
                    expected.append(f"{seed & MASK} {len(doc) - 1} {seed & MASK} {len(doc) - 1} 0")
            text = self.base / "runs"
            text.write_bytes(doc)
            self.assertEqual(self.run_cmd(exe, text, str(seed), str(factor)).stdout.splitlines(), expected)

    def test_bad_calls_fail_like_the_portable_body(self):
        """Up to seven strings take a loop, and more of them the lanes."""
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
