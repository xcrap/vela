"""Scalar references for the data-oriented Vela ports, including unsorted words."""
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
MASK = (1 << 64) - 1


class Vector(c.Structure):
    _fields_ = [("data", c.POINTER(WORD)), ("length", WORD), ("capacity", WORD)]


def mix(x):
    x = ((x ^ (x >> 30)) * 0xbf58476d1ce4e5b9) & MASK
    x = ((x ^ (x >> 27)) * 0x94d049bb133111eb) & MASK
    return x ^ (x >> 31)


def fold(h, x):
    return ((h ^ x) * 0x100000001b3) & MASK


class DataPorts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        for name in ("compute", "vectors", "control", "maps"):
            base = Path(temp.name) / name
            asm, path = base.with_suffix(".s"), base.with_suffix(".dylib")
            subprocess.run([ROOT / "vela", "asm", HERE / "vela" / (name + ".vel"), "-o", asm],
                           check=True)
            subprocess.run(["clang", "-dynamiclib", asm, HERE / "native/timer.c", "-o", path],
                           check=True)
            setattr(cls, name, c.CDLL(str(path)))
        cls.vectors.sortDigest.argtypes = [c.POINTER(Vector)]
        cls.vectors.arena.argtypes = cls.compute.hashmap.argtypes = [WORD]
        cls.vectors.sortDigest.restype = cls.vectors.arena.restype = cls.compute.hashmap.restype = WORD

    def test_string_entries(self):
        maps = self.maps
        maps.vx_dict_new.restype = c.c_void_p
        maps.vx_dict_set.argtypes = [c.c_void_p, c.c_void_p, WORD]
        maps.vx_dict_set.restype = None
        maps.vx_dict_free.argtypes = [c.c_void_p]
        maps.vx_dict_free.restype = None
        maps.foldEntries.argtypes = [c.c_void_p, WORD]
        maps.foldEntries.restype = WORD
        maps.insertStrings.argtypes = [c.c_void_p]
        maps.insertStrings.restype = WORD
        entries = maps.vx_dict_new()
        self.addCleanup(maps.vx_dict_free, entries)
        keys = [b"a" * n for n in range(19)] + ["São".encode(), "🌊Pico".encode()]
        self.assertEqual(maps.foldEntries(entries, MASK), MASK)
        for i, key in enumerate(keys):
            # Zero references model temporary text. A dictionary must copy it.
            buf = c.create_string_buffer(struct.pack("QQ", 0, len(key)) + key)
            maps.vx_dict_set(entries, c.byref(buf, 16), MASK - i)
            for imported in (True, False):
                h = fold(i + 1, len(keys[0])) if imported else MASK
                for index, name in enumerate(keys[:i + 1]):
                    for byte in name:
                        h = fold(h, byte)
                    h = mix(fold(h, len(name)))
                    h = mix(fold(h, index if imported else MASK - index))
                if imported:
                    for index in range(0, i + 1, 8):
                        h = mix(fold(h, index ^ index))
                    self.assertEqual(maps.insertStrings(entries), h, i)
                else:
                    self.assertEqual(maps.foldEntries(entries, MASK), h, i)

    def test_services(self):
        score = self.control.score
        score.argtypes = [WORD, WORD, WORD]
        score.restype = WORD
        for policy in (0, 1, MASK):
            bias = 0xbf58476d1ce4e5b9 if policy else 0x9e3779b97f4a7c15
            mask = 0x123456789abcdef0 if policy else 0
            for seed in (0, MASK, 0xcbf29ce484222325):
                for n in (0, 1, 2, 17, 256, 4097):
                    h = seed
                    for i in range(n):
                        x = i + (h >> 33)
                        t = ((h ^ (x * bias)) + 0x517cc1b727220a95) & MASK
                        h = (((t ^ (t >> 27)) * 0x94d049bb133111eb) ^ mask) & MASK
                    self.assertEqual(score(n, seed, policy), h, (n, seed, policy))

    def test_byte_equality(self):
        equal = self.maps.vx_scan_equal
        equal.argtypes = [c.c_void_p, WORD, c.c_void_p, WORD]
        equal.restype = WORD
        self.assertEqual(equal(None, 0, None, 0), 1)
        for n in (1, 15, 16, 63, 64, 255, 256, 257, 511, 512, 513, 4099,
                  65535, 65536, 65537, 196608, 196800, 1048581):
            data = bytes(i & 255 for i in range(n))
            a = c.create_string_buffer(b"!" + data)
            b = c.create_string_buffer(b"abc" + data)
            left, right = c.byref(a, 1), c.byref(b, 3)
            self.assertEqual(equal(left, n, right, n), 1)
            self.assertEqual(equal(left, n, right, n - 1), 0)
            span = max(0, (n - 64) // 3) & ~63
            boundaries = [64 + j * span for j in range(4)]
            indices = (range(n) if n < 65536 else
                       {0, n - 1, *(pos + delta for pos in boundaries for delta in range(-65, 66)
                                   if 0 <= pos + delta < n)})
            for i in indices:
                b[i + 3] = data[i] ^ 128
                self.assertEqual(equal(left, n, right, n), 0, (n, i))
                b[i + 3] = data[i]

    def test_digest(self):
        rng = random.Random(159)
        for n in [*range(33), 255, 256, 4095, 4096, 4097]:
            words = [rng.getrandbits(64) for _ in range(n)]
            for data in (words, sorted(words), sorted(words, reverse=True), [MASK, 0, 0, 1] * n):
                h = 0
                for i, x in enumerate(data):
                    h = (h * 31 + x) & MASK
                    if i + 1 < len(data) and x > data[i + 1]:
                        h = (h + i + 1) & MASK
                buf = (WORD * len(data))(*data)
                header = Vector(buf, len(data), len(data))
                self.assertEqual(self.vectors.sortDigest(c.byref(header)), h, n)

    def test_arena(self):
        for n in [0, 1, 2, 3, 5, 31, 64, 4097]:
            h = fold(max(0, n - 1), n)
            for i in range(n):
                for x in (i, mix(i), i + 1, mix(i + 1)):
                    h = mix(fold(h, x))
            self.assertEqual(self.vectors.arena(n), h, n)

    def test_map(self):
        # Non-coprime strides, hits, misses and collisions in the large case.
        for n in [0, 1, 2, 3, 7, 14, 31, 129, 32768]:
            rng = 3
            data = []
            for _ in range(n):
                rng = (rng * 6364136223846793005 + 1442695040888963407) & MASK
                data.append(rng | 1)
            entries = {k: i for i, k in enumerate(data)}
            h = 14695981039346656037
            for i in range(2 * n):
                k = data[(i * 7) % n] ^ (2 if i % 2 else 0)
                h = fold(h, entries.get(k, -1) + 1)
            self.assertEqual(self.compute.hashmap(n), h, n)


if __name__ == "__main__":
    unittest.main()
