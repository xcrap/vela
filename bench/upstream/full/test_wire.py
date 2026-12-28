"""Check the real port byte-for-byte, including bytes outside the checksum."""
import ctypes as c
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
WORD = c.c_uint64
PTR = c.c_void_p
MASK = (1 << 64) - 1


def append(dst, value):
    while value >= 128:
        dst.append(value % 128 + 128)
        value //= 128
    dst.append(value)


def fold(h, x):
    return ((h ^ x) * 0x100000001B3) & MASK


class Wire(unittest.TestCase):
    def test_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            asm, path = Path(tmp) / "wire.s", Path(tmp) / "wire.dylib"
            subprocess.run([HERE.parents[2] / "vela", "asm", HERE / "vela/wire.vel",
                            "-o", asm], check=True)
            subprocess.run(["clang", "-dynamiclib", asm, HERE / "native/timer.c",
                            "-o", path], check=True)
            lib = c.CDLL(str(path))
            lib.encode.argtypes = [PTR, WORD, PTR, WORD, PTR, WORD]
            lib.decode.argtypes = [PTR, WORD, WORD, WORD]
            lib.encode.restype = lib.decode.restype = WORD
            rng = random.Random(276)
            for count in (0, 1, 2, 257, 2048):
                expected = bytearray()
                records, parts = [], []
                payload = bytearray()
                for i in range(count):
                    tag = rng.randrange(256)
                    fields = [rng.getrandbits(rng.choice((1, 7, 14, 33, 56, 64))) for _ in range(3)]
                    n = rng.choice((0, 1, 3, 7, 8, 15, 16, 17, 127, 128, 300))
                    part = rng.randbytes(n)
                    records.extend((tag, *fields, len(payload), n))
                    payload.extend(part)
                    expected.append(tag)
                    for x in (*fields, n):
                        append(expected, x)
                    expected.extend(part)
                    sig = part[0] ^ (part[-1] << 8) if part else 0
                    a, b, d = fields
                    parts.append(tag ^ a ^ b ^ d ^ (n << 16) ^ sig)
                h = fold(0xcbf29ce484222325, len(expected))
                for part in parts:
                    h = fold(h, part)
                for padding in (0, 16):
                    target = (c.c_uint8 * (len(expected) + padding))()
                    c.memset(target, 0x55, len(target))
                    used = lib.encode(target, len(target), (WORD * len(records))(*records),
                                      len(records), bytes(payload), len(payload))
                    self.assertEqual(used, len(expected))
                    self.assertEqual(bytes(target), expected + b"\x55" * padding)
                    self.assertEqual(lib.decode(target, len(target), used, count), fold(h, used))


if __name__ == "__main__":
    unittest.main()
