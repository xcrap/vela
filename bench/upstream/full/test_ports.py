"""Small independent differential cases for the signed heap and Myers edits."""
import ctypes as c
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORD = c.c_uint64
PTR = c.c_void_p
MASK = (1 << 64) - 1


def text(value):
    return c.byref(c.create_string_buffer(struct.pack("QQ", 0, len(value)) + value), 16)


def myers(a, b):
    # Full frontier snapshots, including the original deletion tie break.
    n, m = len(a), len(b)
    v, trace = {1: 0}, []
    for d in range(n + m + 1):
        trace.append(v.copy())
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v[k - 1] < v[k + 1]):
                x = v[k + 1]
            else:
                x = v[k - 1] + 1
            y = x - k
            while x < n and y < m and a[x] == b[y]:
                x += 1
                y += 1
            v[k] = x
            if x >= n and y >= m:
                break
        else:
            continue
        break
    marks = bytearray(n + m)
    x, y = n, m
    for d in range(len(trace) - 1, 0, -1):
        k, v = x - y, trace[d]
        prev = k + 1 if k == -d or (k != d and v[k - 1] < v[k + 1]) else k - 1
        px, py = v[prev], v[prev] - prev
        while x > px and y > py:
            x -= 1
            y -= 1
        if x == px:
            y -= 1
            marks[n + y] = 1
        else:
            x -= 1
            marks[x] = 1
    return marks


class Ports(unittest.TestCase):
    def library(self, name):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        asm, path = Path(tmp.name) / "port.s", Path(tmp.name) / "port.dylib"
        subprocess.run([ROOT / "vela", "asm", HERE / "vela" / (name + ".vel"), "-o", asm], check=True)
        subprocess.run(["clang", "-dynamiclib", asm, HERE / "native/timer.c", "-o", path], check=True)
        return c.CDLL(str(path))

    def test_diff(self):
        lib = self.library("diff")
        lib.edits.argtypes = [PTR, PTR, WORD, WORD, PTR, WORD, PTR, WORD]
        lib.edits.restype = None
        lib.compare.argtypes = [PTR, PTR]
        lib.compare.restype = WORD
        rng = random.Random(185)
        # Aa and BB collide in the rolling hash. Include blank lines, missing
        # terminators, multibyte text, repeats and multiple trace blocks.
        pool = [b"", b"Aa", b"BB", b"longer line", b"a", "São".encode()]
        def document(n):
            return b"".join(rng.choice(pool) + b"\n" for _ in range(n))
        cases = [(b"", b""), (b"\n", b""), (b"", b"\n"), (b"Aa", b"BB"),
                 (b"\nAa\nBB", b"Aa\n\nAa"), (document(128), b""), (b"", document(128))]
        cases.extend((document(rng.randrange(64)), document(rng.randrange(64))) for _ in range(300))
        for left, right in cases:
            a, b = left.splitlines(), right.splitlines()
            n, m = len(a), len(b)
            expected = myers(a, b)
            spans = (WORD * (3 * (n + m) + 4))()
            marks = (c.c_uint8 * (n + m))()
            lib.edits(text(left), text(right), n, m, spans, len(spans), marks, len(marks))
            self.assertEqual(bytes(marks), expected, (left, right))
            dels = [len(line) + 1 for line, mark in zip(a, expected) if mark]
            adds = [len(line) + 1 for line, mark in zip(b, expected[n:]) if mark]
            h = len(adds)
            for x in (len(dels), sum(adds), sum(dels)):
                h = ((h ^ x) * 0x100000001b3) & MASK
            self.assertEqual(lib.compare(text(left), text(right)), h)

    def test_heap(self):
        lib = self.library("compute")
        lib.heapsort.argtypes = [WORD]
        lib.heapsort.restype = WORD
        for n in [*range(80), 127, 128, 129, 4097]:
            items = []
            state = 2
            for _ in range(n):
                state = (state * 6364136223846793005 + 1442695040888963407) & MASK
                items.append((state >> 33) - (1 << 30))
            expected = sum(i * x for i, x in enumerate(sorted(items), 1)) & MASK
            self.assertEqual(lib.heapsort(n), expected)


if __name__ == "__main__":
    unittest.main()
