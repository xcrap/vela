"""Small independent differential cases for the Vela benchmark ports."""
import ctypes as c
import random
import struct
import tempfile
import unittest

if __package__:
    from .port_library import load_port
else:
    from port_library import load_port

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
    def library(self, name, *functions):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return load_port(tmp.name, name, *functions)

    def test_tree_tags(self):
        lib = self.library("trees", "evaluate", "constants")
        lib.evaluate.argtypes = [PTR, WORD, WORD, WORD]
        lib.evaluate.restype = WORD
        lib.constants.argtypes = [PTR, WORD]
        lib.constants.restype = WORD
        # Both child positions can contain a literal, a variable or a subtree.
        # Keep original node indices for the conditional folding contribution.
        nodes = []

        def put(tag, a, b=0, c=0):
            nodes.extend([tag | (b << 8) | (c << 36), a])
            return len(nodes) // 2 - 1

        x, y = MASK - 2, 6
        left, right = put(0, x), put(0, y)
        yes, no, byte, var = put(1, 1), put(1, 0), put(2, 201), put(3, 5)
        checks = {left: x, right: y, yes: 1, no: 0, byte: 201}
        checks.update({put(4, left): 3, put(5, no): 1, put(5, yes): 0,
                       put(6, left): 2, put(7, left): 3,
                       put(8, right, 2): y << 2, put(9, left, 3): x >> 3})
        values = [x + y, x - y, x * (y | 1), x ^ y, x & y, x | y, 0, 1]
        for tag, value in enumerate(values, 10):
            checks[put(tag, left, right)] = value
        checks[put(18, yes, left, right)] = x
        checks[put(18, no, left, right)] = y
        binding = put(19, byte, var, 64 + 9)
        mixed = put(10, var, put(13, right, var))
        block = (WORD * len(nodes))(*nodes)
        for env in [0, 987654321, MASK]:
            value = (env ^ (5 * 0x9e3779b97f4a7c15)) & 0xffffffff
            checks[var] = value
            checks[binding] = value ^ (201 + 9 + 17)
            checks[mixed] = value + (y ^ value)
            for root, expected in checks.items():
                self.assertEqual(lib.evaluate(block, len(block), root, env),
                                 expected & MASK, (root, env))
        expected = ((3 ^ 4) + 8 + 7 + ((x + y) ^ 1) + ((x - y) ^ 2)
                    + ((x * y) ^ 3) + left + 5 + right + 6)
        self.assertEqual(lib.constants(block, len(block)), expected & MASK)

    def test_diff(self):
        lib = self.library("diff", "compare", "edits")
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
        # Exercise forced matches and ambiguous edits. An inversion or a
        # repeated line late in a document must not leave partial marks.
        for n in (1, 2, 15, 32, 63, 128):
            a = [str(i).encode() for i in range(n)]
            b = [v for i, v in enumerate(a) if i % 4]
            b[1:1] = [b"Aa", b"BB", b"Aa"]
            for x, y in ((a, b), (a + a[-1:], b), (a, b + b[-1:]),
                         (a, b[:-2] + b[-2:][::-1]), (b, a)):
                cases.append((b"\n".join(x), b"\n".join(y)))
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
        lib = self.library("compute", "heapsort")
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
