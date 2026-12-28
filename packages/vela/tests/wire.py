"""Checked unsigned wire integers, byte copies and unaligned word loads."""
import ctypes as c
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

U64 = c.c_uint64
MAX = 2**64 - 1


class Varint(c.Structure):
    _fields_ = [("value", U64), ("end", U64)]


def encode(value):
    """Scalar unsigned base-128 reference independent of both native paths."""
    out = bytearray()
    while value >= 128:
        value, digit = divmod(value, 128)
        out.append(128 + digit)
    out.append(value)
    return bytes(out)


class Wire(NativeCase):
    def library(self):
        src = self.base / "wire.vel"
        src.write_text("""
import scan
fn encodeVar(mut a: u8[], i: u64, x: u64) -> u64 {
    return scan.putVarint(mut a, i, x)
}
fn decodeVar(a: u8[], i: u64, stop: u64) -> scan.Varint {
    return scan.varint(a, i, stop)
}
fn wordAt(a: u8[], i: u64) -> u64 { return scan.little64(a, i) }
fn transfer(mut a: u8[], i: u64, b: u8[], j: u64, n: u64) -> bool {
    return copyBytes(mut a, i, b, j, n)
}
""")
        asm, path = self.base / "wire.s", self.base / "wire.dylib"
        self.run_cmd(VELA, "asm", src, "-o", asm)
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        buf = [c.c_void_p, U64, U64]
        lib.encodeVar.argtypes = lib.decodeVar.argtypes = buf + [U64]
        lib.decodeVar.restype = Varint
        lib.wordAt.argtypes = buf
        lib.transfer.argtypes = buf + buf + [U64]
        lib.encodeVar.restype = lib.wordAt.restype = lib.transfer.restype = U64
        return lib

    def test_varint_boundaries_and_tail_preservation(self):
        lib = self.library()
        rng = random.Random(127)
        numbers = [0, 1, MAX]
        for bit in range(7, 64, 7):
            numbers.extend([2**bit - 1, 2**bit, 2**bit + 1])
        numbers.extend(rng.getrandbits(rng.randrange(1, 65)) for _ in range(384))
        for step, value in enumerate(numbers):
            raw = encode(value)
            at = step % 16
            end = at + len(raw)
            original = rng.randbytes(48)
            # Exact fit and wide lookahead must produce identical bytes.
            for cap in (end - 1, end, len(original)):
                data = c.create_string_buffer(original, len(original))
                result = lib.encodeVar(data, cap, at, value)
                if cap < end:
                    self.assertEqual(result, 0)
                    self.assertEqual(data.raw, original)
                    continue
                self.assertEqual(result, end)
                self.assertEqual(data.raw, original[:at] + raw + original[end:])
                hit = lib.decodeVar(data, cap, at, cap)
                self.assertEqual((hit.value, hit.end), (value, end))
                for stop in range(at, end):
                    miss = lib.decodeVar(data, cap, at, stop)
                    self.assertEqual((miss.value, miss.end), (0, 0))

    def test_malformed_and_wrapping_ranges(self):
        lib = self.library()
        for tail in [2, 127, 128, 255]:
            raw = b"abc" + b"\x80" * 9 + bytes([tail, 0])
            data = c.create_string_buffer(raw, len(raw))
            for start, stop in [(3, len(raw)), (0, len(raw) + 1), (0, MAX), (MAX, 1), (2, 1)]:
                hit = lib.decodeVar(data, len(raw), start, stop)
                self.assertEqual((hit.value, hit.end), (0, 0))
            self.assertEqual(lib.encodeVar(data, len(raw), MAX, 0), 0)
            self.assertEqual(data.raw, raw)
        self.assertEqual(lib.encodeVar(None, 0, 0, 1), 0)
        self.assertEqual(lib.decodeVar(None, 0, 0, 0).end, 0)

    def test_copies_and_little_endian(self):
        lib = self.library()
        src = bytes(range(128, 169))
        original = b"!" * 37
        for offset in range(len(src) - 7):
            word = int.from_bytes(src[offset:offset + 8], "little")
            self.assertEqual(lib.wordAt(src, len(src), offset), word)
        for start in [0, 1, 25, 40, 41, MAX]:
            for to in [0, 3, 21, 36, 37, MAX]:
                for n in [*range(19), 35, MAX]:
                    target = c.create_string_buffer(original, len(original))
                    ok = lib.transfer(target, len(original), to, src, len(src), start, n)
                    fits = start + n <= len(src) and to + n <= len(original)
                    self.assertEqual(ok, int(fits))
                    expected = original[:to] + src[start:start + n] + original[to + n:] if fits else original
                    self.assertEqual(target.raw, expected)
        self.assertEqual(lib.transfer(None, 0, 0, None, 0, 0, 0), 1)

    def test_little_endian_guard(self):
        exe = self.build("""
import scan
fn main() {
    raw = arg(1)
    prefix = arg(2)
    a = heap(raw.len)
    print(scan.little64(a, prefix.len - 1))
}
""")
        for size, offset in [(0, 0), (7, 0), (8, 1), (9, -1)]:
            p = self.run_cmd(exe, "a" * size, "x" * (offset + 1), status=70)
            self.assertIn("64-bit read out of bounds", p.stderr)

    def test_blob_source_and_index(self):
        program = """
import scan
fn main() {
    a = [0x81, 1, 0x80, 2, 0, 0, 1, 2, 3]
    b = heap(10)
    s = freeze(a)
    hit = scan.varint(s, 0, s.len)
    print(hit.value)
    print(hit.end)
    print(copyBytes(mut b, 1, s, 0, 9))
    print(scan.putVarint(mut b, 1, hit.value))
    print(scan.little64(b, 2) == scan.little64(s, 1))
}
"""
        self.assertEqual(self.run_cmd(self.build(program)).stdout, "129\n2\ntrue\n3\ntrue\n")
        src = self.base / "example.vel"
        self.assertTrue(json.loads(self.run_cmd(VELA, "check", src, "--json").stdout)["ok"])
        index = json.loads(self.run_cmd(VELA, "map", src, "--json").stdout)
        symbols = {s["name"]: s for s in index["symbols"]}
        builtins = {"scan.varint", "scan.putVarint", "scan.little64", "copyBytes"}
        self.assertTrue(builtins <= set(symbols["main"]["builtins"]))
        self.assertEqual(symbols["scan.Varint"]["used_by"], ["main"])

    def test_invalid_loans_and_types(self):
        src = self.base / "example.vel"
        for expr, code in [
            ("copyBytes(mut a, 0, a, 0, 1)", "borrow_conflict"),
            ("copyBytes(a, 0, b, 0, 1)", "borrow_mode"),
            ("copyBytes(mut a, 0, mut b, 0, 1)", "borrow_mode"),
            ("copyBytes(mut s, 0, a, 0, 1)", "read_only"),
            ("scan.putVarint(a, 0, 1)", "borrow_mode"),
            ("scan.putVarint(mut s, 0, 1)", "read_only"),
            ("scan.little64(mut a, 0)", "borrow_mode"),
            ("scan.little64(a, -1)", "type_mismatch"),
            ("scan.varint(words, 0, 1)", "type_mismatch"),
            ("scan.varint(a, 0)", "arity"),
        ]:
            src.write_text("import scan\nfn main() { a = heap(9)\nb = heap(8)\ns = freeze(a)\n"
                           "words = array(8)\nx = " + expr + " }")
            result = self.run_cmd(VELA, "check", src, "--json", status=1)
            self.assertEqual(json.loads(result.stdout)["code"], code, expr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
