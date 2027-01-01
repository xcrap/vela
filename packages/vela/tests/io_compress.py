"""Checks flate's compression with independent decoders, and against its Vela bodies."""
import gzip
import os
from concurrent.futures import ThreadPoolExecutor
import ctypes
from pathlib import Path
import random
import re
import struct
import subprocess
import tempfile
import unittest
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUNTIME = ROOT / "packages/vela/src/runtime"
LIBDEFLATE = next((p for p in ("/opt/homebrew/opt/libdeflate/lib/libdeflate.dylib", "/usr/lib/x86_64-linux-gnu/libdeflate.so.0") if os.path.exists(p)), None)
if LIBDEFLATE:
    library = ctypes.CDLL(LIBDEFLATE)
    library.libdeflate_alloc_decompressor.restype = ctypes.c_void_p
    library.libdeflate_free_decompressor.argtypes = [ctypes.c_void_p]
    library.libdeflate_deflate_decompress_ex.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]


def run(*argv, **options):
    done = subprocess.run([str(a) for a in argv], capture_output=True, **options)
    if done.returncode:
        raise AssertionError(f"{argv} exited with {done.returncode}\n" + (done.stdout + done.stderr).decode(errors="replace")[-3000:])
    return done.stdout


def decode(raw, data):
    """Whether zlib and, where installed, libdeflate read exactly data from a bare stream."""
    decoder = zlib.decompressobj(-15)
    try:
        if decoder.decompress(raw) + decoder.flush() != data or not decoder.eof or decoder.unused_data:
            return False
    except zlib.error:
        return False
    if not LIBDEFLATE:
        return True
    state = library.libdeflate_alloc_decompressor()
    out = ctypes.create_string_buffer(len(data) + 1)
    used, made = ctypes.c_size_t(), ctypes.c_size_t()
    error = library.libdeflate_deflate_decompress_ex(state, raw, len(raw), out, len(data) + 1, used, made)
    library.libdeflate_free_decompressor(state)
    return error == 0 and used.value == len(raw) and out.raw[:made.value] == data


def blocks(raw):
    """The type of every block in a stream, and the literal and length symbols it uses."""
    at, result = 0, []

    def take(n):
        nonlocal at
        value = int.from_bytes(raw[at >> 3:(at >> 3) + 4], "little") >> (at & 7) & (1 << n) - 1
        at += n
        return value

    def table(sizes):
        codes, code = {}, 0
        for size in range(1, 16):
            for symbol, n in enumerate(sizes):
                if n == size:
                    codes[size, code] = symbol
                    code += 1
            code <<= 1
        return codes

    def symbol(codes):
        code = 0
        for size in range(1, 16):
            code = code << 1 | take(1)
            if (size, code) in codes:
                return codes[size, code]
        raise AssertionError("no such code")

    final = 0
    while not final:
        final, kind, used = take(1), take(2), set()
        result.append((kind, used))
        if kind == 0:
            at = at + 7 & ~7
            size = take(16)
            if take(16) != size ^ 65535:
                raise AssertionError("bad stored length")
            at += 8 * size
            continue
        sizes = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8 + [5] * 32
        literals = 288
        if kind == 2:
            literals, distances, count = take(5) + 257, take(5) + 1, take(4) + 4
            order = [0] * 19
            for i in range(count):
                order[(16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)[i]] = take(3)
            codes, sizes = table(order), []
            while len(sizes) < literals + distances:
                n = symbol(codes)
                sizes += [n] if n < 16 else [sizes[-1]] * (3 + take(2)) if n == 16 else [0] * (3 + take(3) if n == 17 else 11 + take(7))
        first, second = table(sizes[:literals]), table(sizes[literals:])
        while True:
            n = symbol(first)
            used.add(n)
            if n == 256:
                break
            if n > 256:
                take(0 if n < 265 or n == 285 else (n - 261) // 4)
                n = symbol(second)
                take(0 if n < 4 else n // 2 - 1)
    return result


def records(rng, size):
    """Random lines with repeated fields, numbers and the odd long run."""
    words = [bytes(rng.choices(b"abcdefghijklmnopqrstuvwxyz_/.", k=rng.randint(2, 11))) for _ in range(300)]
    out = bytearray()
    while len(out) < size:
        kind = rng.randrange(12)
        if kind == 0:
            out += bytes([rng.randrange(256)]) * rng.randint(1, 700)
        elif kind == 1:
            out += rng.randbytes(rng.randint(1, 90))
        elif kind == 2 and out:
            at = rng.randrange(max(0, len(out) - 33000), len(out))
            out += out[at:at + rng.randint(3, 600)]
        else:
            out += b"\t".join(rng.choices(words, k=rng.randint(1, 9))) + b" %d\n" % rng.randrange(10 ** rng.randint(1, 9))
    return bytes(out[:size])


def inputs():
    rng = random.Random(7)
    yield b""
    for n in (1, 2, 3, 4, 7, 15, 16, 17, 31, 32, 33, 64, 257, 258, 259, 300):
        yield b"a" * n
        yield rng.randbytes(n)
        yield bytes(rng.choices(b"ab", k=n))
    for n in (16383, 16384, 16385, 32767, 32768, 32769, 49152, 65534, 65535, 65536, 65537, 131070, 131071):
        yield bytes(n)
        yield rng.randbytes(n)
        yield records(rng, n)
    yield bytes(range(256)) * 300
    yield b"".join(bytes([i % 251]) * (i % 300) for i in range(1500))
    # Distances around the window's limit.
    for gap in (32767, 32768, 32769):
        block = rng.randbytes(300)
        yield block + rng.randbytes(gap - 300) + block
    # Skewed counts ask for codes longer than the limit.
    fib = [1, 1]
    while len(fib) < 24:
        fib.append(fib[-1] + fib[-2])
    skew = [i for i, n in enumerate(fib) for _ in range(n)]
    rng.shuffle(skew)
    yield bytes(skew)
    yield records(rng, 900_000)
    yield rng.randbytes(200_000) + records(rng, 300_000) + bytes(200_000) + rng.randbytes(70_000)
    yield bytes(rng.choices(range(256), [1.5 ** -(i % 40) for i in range(256)], k=300_000))


class Compression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.work = Path(cls.folder.name)
        # No hook names this copy, so it always runs the Vela bodies.
        sums = (RUNTIME / "checksum.vel").read_text()
        body = (RUNTIME / "flate.vel").read_text()
        (cls.work / "plain.vel").write_text(body + "\n" + re.sub(r"(?m)^(// Public.*|import .*)\n", "", sums))
        for name in ("streams", "pieces"):
            (cls.work / f"{name}.vel").write_text(PROGRAMS[name])
            run(ROOT / "vela", "build", cls.work / f"{name}.vel", "-o", cls.work / name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_streams_decode_and_bodies_agree(self):
        def one(item):
            i, data = item
            path = self.work / f"in{i}"
            path.write_bytes(data)
            run(self.work / "streams", path, self.work / f"out{i}")
            for level in range(10):
                raw, wrapped, member = ((self.work / f"out{i}.{level}.{kind}").read_bytes() for kind in "rzg")
                self.assertTrue(decode(raw, data), (i, level))
                self.assertEqual(zlib.decompress(wrapped), data)
                self.assertEqual(wrapped[2:-4], raw)
                self.assertEqual(member[10:-8], raw)
                self.assertEqual(int.from_bytes(wrapped[:2], "big") % 31, 0)
                self.assertEqual(gzip.decompress(member), data)
            return 1
        with ThreadPoolExecutor(4) as pool:
            count = sum(pool.map(one, enumerate(inputs())))
        self.assertGreater(count, 90)

    def pieces(self, cases, level, module="flate"):
        """Streams for many inputs from one process. A tuple of inputs asks for one block each."""
        name = f"{module}{level}"
        packed = bytearray()
        for case in cases:
            parts = case if isinstance(case, tuple) else ()
            data = b"".join(parts) if parts else case
            packed += struct.pack(f"<{len(parts) + 2}I", len(parts), len(data), *map(len, parts)) + data
        (self.work / name).write_bytes(packed)
        run(self.work / "pieces", module, level, self.work / name, self.work / (name + ".out"))
        out, at, streams = (self.work / (name + ".out")).read_bytes(), 0, []
        while at < len(out):
            size = int.from_bytes(out[at:at + 4], "little")
            streams.append(out[at + 4:at + 4 + size])
            at += 4 + size
        self.assertEqual(len(streams), len(cases))
        return streams

    def check_short(self, cases, kind=None):
        with ThreadPoolExecutor(3) as pool:
            runs = list(pool.map(lambda key: (key, self.pieces(cases, *key)), [(level, m) for level in (1, 6, 9) for m in ("flate", "plain")]))
        for key, streams in runs:
            bad = [case for case, raw in zip(cases, streams) if not decode(raw, case)]
            self.assertEqual(len(bad), 0, f"{key}: {len(bad)} of {len(cases)} streams are wrong, such as {bad[:3]}")
            if kind is not None:
                self.assertEqual({raw[0] >> 1 & 3 for raw in streams}, {kind})
        return runs

    def test_fixed_codes_for_every_byte(self):
        self.check_short([bytes([value]) * n for value in range(256) for n in (1, 2, 3, 10)], 1)

    def test_fixed_codes_for_pairs_across_the_nine_bit_boundary(self):
        pairs = [pair for a in range(144) for b in range(144, 256) for pair in (bytes([a, b]), bytes([b, a]))]
        self.check_short(pairs, 1)

    def test_fixed_codes_for_lengths_around_symbol_280(self):
        cases = [bytes([value]) * (n + 1) for n in range(3, 259) for value in (0, 143, 144, 255)]
        cases += [b"\x8f\x90\xff" + b"ab" * (n // 2 + 1) for n in range(99, 131)]
        cases += [bytes([value]) * n for n in (275, 300, 600) for value in (7, 200)]
        # Searches stop 16 bytes before the end, so short matches need a tail.
        rng = random.Random(3)
        for n in range(3, 40):
            for shift in range(4):
                unique = bytes(rng.sample(range(144), 64 + shift))
                cases.append(unique[:shift + n] + unique[shift:shift + n] + unique[-20:])
        for key, streams in self.check_short(cases):
            found = [blocks(raw) for raw in streams]
            used = set().union(*(symbols for (kind, symbols), *_ in found if kind == 1))
            # Level 1 hashes four bytes and finds no matches of three.
            self.assertEqual(set(range(257, 286)) - used, {257} if key[0] == 1 else set(), key)

    def test_block_types_follow_each_other(self):
        rng = random.Random(11)
        make = {
            0: lambda: rng.randbytes(rng.randint(60, 900)),
            1: lambda: bytes(rng.choices(range(256), k=rng.randint(1, 3))) + bytes([rng.randrange(256)]) * rng.choice((1, 2, 11, 99, 115, 130)),
            2: lambda: records(random.Random(rng.random()), rng.randint(3000, 9000)),
        }
        orders = [(a, b, c) for a in range(3) for b in range(3) for c in range(3)]
        orders += [tuple(rng.randrange(3) for _ in range(12)) for _ in range(60)]
        cases = [tuple(make[kind]() for kind in order) for order in orders]
        for level in (1, 6, 9):
            for module in ("flate", "plain"):
                follows = set()
                for order, parts, raw in zip(orders, cases, self.pieces(cases, level, module)):
                    self.assertTrue(decode(raw, b"".join(parts)), (level, module, order))
                    kinds = [kind for kind, _ in blocks(raw)]
                    self.assertEqual(len(kinds), len(order))
                    follows.update(zip(kinds, kinds[1:]))
                self.assertEqual(follows, {(a, b) for a in range(3) for b in range(3)})


PROGRAMS = {"streams": """import flate
import plain
import scan

fn same(a: u64[], b: u64[], level: u64) {
    for i in 0..a.len { if a[i] != b[i] { fail("workspaces differ at " + text(i) + " for level " + text(level)) } }
}

fn main() {
    data = readBlob(arg(1))?
    limit = flate.bound(data.len)
    work = flate.workspace()
    other = plain.workspace()
    spare = flate.workspace()
    for level in 0..10 {
        raw = heap(limit)
        again = heap(limit)
        n = flate.deflateInto(data, level, mut raw, mut work)?
        m = plain.deflateInto(data, level, mut again, mut other)?
        if n != m || !scan.equal(view(raw, 0, n), view(again, 0, n)) { fail("bodies differ for level " + text(level)) }
        same(work, other, level)
        stream = flate.deflate(data, level)?
        if !scan.equal(stream, view(raw, 0, n)) { fail("workspace state leaks into level " + text(level)) }
        wrapped = flate.zlib(data, level)?
        member = flate.gzip(data, level)?
        if flate.zlibInto(data, level, mut raw, mut spare)? != wrapped.len { fail("zlibInto") }
        if !scan.equal(wrapped, view(raw, 0, wrapped.len)) { fail("zlibInto bytes") }
        if flate.gzipInto(data, level, mut raw, mut spare)? != member.len { fail("gzipInto") }
        if !scan.equal(member, view(raw, 0, member.len)) { fail("gzipInto bytes") }
        name = arg(2) + "." + text(level)
        writeBlob(name + ".r", stream)?
        writeBlob(name + ".z", wrapped)?
        writeBlob(name + ".g", member)?
        // An exact fit works. One byte less is a failure, never a trap.
        exact = heap(n)
        if flate.deflateInto(data, level, mut exact, mut spare)? != n { fail("exact fit") }
        if !scan.equal(exact, stream) { fail("exact bytes") }
        if n > 0 {
            short = heap(n - 1)
            r = flate.deflateInto(data, level, mut short, mut spare)
            if r.ok || r.error != "compressed output is too small" { fail("no failure without room: " + r.error) }
        }
    }
    small = array(10)
    out = heap(limit)
    r = flate.deflateInto(data, 6, mut out, mut small)
    if r.ok || r.error != "compression workspace is too small" { fail("took a short workspace") }
    z = flate.zlib(data, 10)
    if z.ok || z.error != "compression level must be from 0 to 9" { fail("took level 10") }
}
"""}

def pieces():
    """Streams for the inputs in one file, whole or with a block for each given piece."""
    body = ""
    for module, test in (("flate", "first"), ("plain", "!first")):
        body += f"""        if {test} {{
            if parts == 0 {{ n = {module}.deflateInto(data, level, mut out, mut work)? }} else {{
                {module}.packReset(mut work)
                work[0] = 0
                from = 0
                for i in 0..parts {{
                    count = word(input, at + 8 + 4 * i)
                    last = work[4]
                    block = work[3]
                    {module}.packParse(data, mut work, from, count, level)
                    for k in 0..320 {{ work[336 + k] = work[16 + k] }}
                    final = 0
                    if i + 1 == parts {{ final = 1 }}
                    if !{module}.packFinish(data, mut out, mut work, block, work[3], last, work[4], final) {{ fail("no room") }}
                    from = from + count
                }}
                if work[2] != 0 {{ {module}.packPut(mut out, mut work, 0, 8 - work[2]) }}
                n = work[0]
            }}
        }}
"""
    return """import flate
import plain

fn word(data: u8[], at: u64) -> u64 {
    return u64(data[at]) | (u64(data[at + 1]) << 8) | (u64(data[at + 2]) << 16) | (u64(data[at + 3]) << 24)
}

fn main() {
    first = arg(1) == "flate"
    digit = arg(2)
    level = u64(digit[0]) - '0'
    input = readBlob(arg(3))?
    result = heap(2 * input.len + 64)
    out = heap(200000)
    work = flate.workspace()
    at = 0
    end = 0
    while at < input.len {
        parts = word(input, at)
        size = word(input, at + 4)
        data = snapshot(input, at + 8 + 4 * parts, size)?
        n = 0
""" + body + """        for i in 0..4 { result[end + i] = (n >> (8 * i)) & 255 }
        for i in 0..n { result[end + 4 + i] = out[i] }
        end = end + 4 + n
        at = at + 8 + 4 * parts + size
    }
    writeBlob(arg(4), snapshot(result, 0, end)?)?
}
"""


PROGRAMS["pieces"] = pieces()


if __name__ == "__main__":
    unittest.main()
