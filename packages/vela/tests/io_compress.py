"""Checks flate's compression with independent decoders, and its kernels against their Vela bodies."""
import gzip
import os
from concurrent.futures import ThreadPoolExecutor
import ctypes
from pathlib import Path
import platform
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
KERNELS = ROOT / "tools/darwin/native/deflate.s"
APPLE = platform.system() == "Darwin" and platform.machine() == "arm64"
LIBDEFLATE = next((p for p in ("/opt/homebrew/opt/libdeflate/lib/libdeflate.dylib", "/usr/lib/x86_64-linux-gnu/libdeflate.so.0") if os.path.exists(p)), None)
if LIBDEFLATE:
    library = ctypes.CDLL(LIBDEFLATE)
    library.libdeflate_alloc_decompressor.restype = ctypes.c_void_p
    library.libdeflate_free_decompressor.argtypes = [ctypes.c_void_p]
    library.libdeflate_deflate_decompress_ex.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
HOOKS = re.findall(r"(?m)^// hook user_9600_flate_(\w+) (\.\w+)", KERNELS.read_text())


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


def apple_syntax(path):
    """The relocation syntax that assembly.vel rewrites when it links a kernel."""
    text = re.sub(r"(?m)^( *adrp x\d+, [.\w]+)", r"\1@PAGE", path.read_text())
    return re.sub(r":lo12:([.\w]+)", r"\1@PAGEOFF", text).replace(".section .rodata", ".section __TEXT,__const")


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
        for name in ("streams", "pieces", "large", "forged", "hostile"):
            if name == "hostile" and not APPLE:
                continue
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

    def test_large_inputs(self):
        """One stream far longer than the window. VELA_LARGE=120 makes it 377 MB."""
        tiles = int(os.environ.get("VELA_LARGE", "12"))
        rng = random.Random(5)
        seed = (records(rng, 1_500_000) + rng.randbytes(700_000) + bytes(300_000) + records(rng, 645_727))[:3_145_727]
        (self.work / "seed").write_bytes(seed)

        def tile(k):
            turn = k * 7919 % len(seed)
            return seed[turn:] + seed[:turn - 1] + bytes([k & 255]) if turn else seed[:-1] + bytes([k & 255])

        for level in (1, 6, 9):
            size = int(run(self.work / "large", self.work / "seed", tiles, level, self.work / "big"))
            self.assertLess(size, len(seed) * tiles // 2)
            decoder, rest, k, trailer = zlib.decompressobj(31), b"", 0, b""
            for part in range((size + 16777215) // 16777216):
                packed = (self.work / f"big.{part}").read_bytes()
                trailer = (trailer + packed)[-8:]
                for at in range(0, len(packed), 1 << 18):
                    rest += decoder.decompress(packed[at:at + (1 << 18)])
                    while len(rest) >= len(seed):
                        self.assertTrue(rest[:len(seed)] == tile(k), (level, k))
                        rest, k = rest[len(seed):], k + 1
            self.assertTrue(decoder.eof and not rest and not decoder.unused_data and k == tiles, (level, k, len(rest)))
            self.assertEqual(int.from_bytes(trailer[4:], "little"), len(seed) * tiles)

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

    def test_short_messages_reuse_workspace(self):
        # Alternate stored, fixed and dynamic blocks in one workspace,
        # across the first search position and the segment boundary.
        rng = random.Random(932)
        messages = [records(rng, 200), b"", rng.randbytes(1000), b"a" * 15,
                    records(rng, 16385), b"a" * 16, records(rng, 1000),
                    rng.randbytes(16384), b"a" * 17, records(rng, 16383)]
        runs = dict(self.check_short(messages + messages[::-1]))
        for level in (1, 6, 9):
            streams = runs[level, "flate"]
            self.assertEqual(streams, runs[level, "plain"])
            self.assertEqual(streams, streams[::-1])
            self.assertEqual({raw[0] >> 1 & 3 for raw in streams}, {0, 1, 2})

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

    def test_forged_state_cannot_keep_a_helper_running(self):
        # Each of these once ran forever, or would with a looser check.
        state, lengths = "invalid compression state\n", "too many code lengths\n"
        cases = {"greedy": (0, ""), "part": (0, ""), "walk": (0, ""), "behind": (1, state), "stride": (1, state),
                 "lengths": (1, lengths), "fibonacci": (1, lengths)}
        for module in ("flate", "plain"):
            for name, want in cases.items():
                done = subprocess.run([self.work / "forged", module, name], capture_output=True, text=True, timeout=60)
                self.assertEqual((done.returncode, done.stderr), want, (module, name))
                self.assertEqual(done.stdout, "" if want[0] else "ended\n", (module, name))

    @unittest.skipUnless(APPLE, "kernels exist only on Apple Silicon")
    def test_hostile_arguments_reach_the_bodies(self):
        # Each case corrupts the arguments and the workspace, then runs in
        # its own process, because a trap ends it. The kernel must give the
        # body's result, its changes to memory and its message.
        names = [name for name, _ in HOOKS]
        cases = [(name, seed) for name in names for seed in range(160)]

        def one(case):
            name, seed = case
            got = []
            for mode in ("kernel", "body"):
                done = subprocess.run([self.work / "hostile", mode, name, str(seed)], capture_output=True, text=True, timeout=60)
                got.append((done.returncode, done.stdout, re.sub(r"[\w./]*(flate|plain)\.vel:\d+:\d+", "", done.stderr)))
            self.assertIn(got[1][0], (0, 1, 70), case)
            if got[1][0] == 1:
                self.assertIn(got[1][2], ("too many code lengths\n", "invalid compression state\n"), case)
            self.assertEqual(got[0], got[1], case)
            return name, got[0][0]
        with ThreadPoolExecutor(6) as pool:
            done = list(pool.map(one, cases))
        for name in names:
            self.assertIn((name, 0), done)
            self.assertIn((name, 70), done, f"no case made {name} trap")

    @unittest.skipUnless(APPLE, "kernels exist only on Apple Silicon")
    def test_kernels_beside_unmapped_pages(self):
        source = self.work / "kernel.s"
        text = apple_syntax(KERNELS)
        for name, label in HOOKS:
            # A body that only reports that the kernel declined.
            text += f".globl _kernel_{name}\n.p2align 2\n_kernel_{name}:\n    b {label}\n{label}_body:\n    b _handed_over\n"
        source.write_text(text)
        calls = "".join(f'K({name})' for name, _ in HOOKS)
        run("/usr/bin/clang", "-O2", f"-DKERNELS={calls}", HERE / "io_compress.c", source, "-o", self.work / "kernel")
        self.assertRegex(run(self.work / "kernel").decode(), r"^ok \d+\n$")


PROGRAMS = {"streams": """import flate
import plain
import scan

fn same(a: u64[], b: u64[], level: u64) {
    // Kernels may leave anything in packTree, in packScratch at the end, and
    // in the words at packCosts that packGreedy uses for the second half.
    for i in 80752..a.len { if a[i] != b[i] { fail("tables differ for level " + text(level)) } }
    for i in 0..78688 { if (i < 3220 || i >= 4608) && (i < 29200 || i >= 31936) && a[i] != b[i] { fail("workspaces differ at " + text(i) + " for level " + text(level)) } }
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
                {module}.packReset(mut work, level, data.len)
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
    work = flate.workspace()
    at = 0
    end = 0
    while at < input.len {
        parts = word(input, at)
        size = word(input, at + 4)
        room = 200000
        if parts == 0 { room = flate.bound(size) }
        out = heap(room)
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
PROGRAMS["large"] = """import flate

// Usage: large SEED TILES LEVEL OUTPUT. Compress TILES rotated copies of SEED.
fn number(s: string) -> u64 {
    n = 0
    for i in 0..s.len { n = n * 10 + u64(s[i] - '0') }
    return n
}
fn main() {
    seed = readBlob(arg(1))?
    tiles = number(arg(2))
    data = heap(seed.len * tiles)
    at = 0
    for k in 0..tiles {
        turn = k * 7919 % seed.len
        for i in turn..seed.len {
            data[at] = seed[i]
            at = at + 1
        }
        for i in 0..turn {
            data[at] = seed[i]
            at = at + 1
        }
        data[at - 1] = k & 255
    }
    out = heap(flate.bound(data.len))
    work = flate.workspace()
    n = flate.gzipInto(data, number(arg(3)), mut out, mut work)?
    for k in 0..(n + 16777215) / 16777216 {
        size = 16777216
        if size > n - k * 16777216 { size = n - k * 16777216 }
        part = heap(size)
        for i in 0..size { part[i] = out[k * 16777216 + i] }
        writeBlob(arg(4) + "." + text(k), freeze(part))?
    }
    print(text(n))
}
"""


def hostile():
    """One program that runs a named helper from either module on forged state."""
    calls = {
        "packIndex": "packIndex(data, mut work, a, b, c, d)",
        "packSearch": "packSearch(data, mut work, a, b, c)",
        "packIndexLong": "packIndexLong(data, mut work, a, b, c)",
        "packDeep": "packDeep(data, mut work, a, b, c)",
        "packGreedy": "packGreedy(data, mut work, a, b, c)",
        "packWalk": "packWalk(data, mut work, a, b, c, d, e)",
        "packChoose": "packChoose(data, mut work, a, b, c)",
        "packEntropy": "packEntropy(work, a, b)",
        "packLiterals": "packLiterals(data, mut work, a, b)",
        "packPrice": "packPrice(mut work)",
        "packLengths": "packLengths(mut work, a, b, c, d)",
        "packWrite": "packWrite(data, mut out, mut work, a, b, c)",
        "packZero": "packZero(mut work, a, b)",
        "packMerge": "packMerge(mut work, a, b, c)",
        "packMeasure": "packMeasure(work, a)",
        "packTables": "packTables(mut work, a)",
        "packRuns": "packRuns(mut work, a, b)",
        "packHeader": "packHeader(mut out, mut work, a, b)",
    }
    body = ""
    for name, _ in HOOKS:
        call = calls[name]
        body += f'    if name == "{name}" {{\n'
        for module, test in (("flate", "kernel"), ("plain", "!kernel")):
            line = f"{module}.{call}"
            line = f"result = {line}" if name in ("packEntropy", "packMeasure", "packRuns") else line
            body += f"        if {test} {{ {line} }}\n"
        body += "    }\n"
    return """import flate
import plain

fn number(value: string) -> u64 {
    n = 0
    for i in 0..value.len { n = n * 10 + u64(value[i]) - '0' }
    return n
}

// One step of a 64-bit xorshift generator.
fn draw(mut seed: u64[]) -> u64 {
    x = seed[0]
    x = x ^ (x << 13)
    x = x ^ (x >> 7)
    x = x ^ (x << 17)
    seed[0] = x
    return x >> 5
}

fn nasty(mut seed: u64[]) -> u64 {
    kind = draw(mut seed) % 12
    if kind == 0 { return 0 }
    if kind == 1 { return ~0 }
    if kind == 2 { return 1 << 63 }
    if kind == 3 { return 1 << (draw(mut seed) % 64) }
    if kind == 4 { return (1 << (draw(mut seed) % 64)) - 1 }
    if kind == 5 { return draw(mut seed) % 40 }
    if kind == 6 { return draw(mut seed) % 70000 }
    if kind == 7 { return ~(draw(mut seed) % 70000) }
    if kind == 8 { return 16384 * (draw(mut seed) % 6) }
    if kind == 9 { return 32768 + draw(mut seed) % 20 }
    if kind == 10 { return draw(mut seed) | (draw(mut seed) << 32) }
    return (draw(mut seed) % 300) << 16 | (draw(mut seed) % 40000)
}

// A word of the workspace that some helper reads.
fn area(mut seed: u64[], k: u64) -> u64 {
    x = draw(mut seed)
    if k == 0 { return x % 6 }
    if k == 1 { return 12800 + x % 1000 }
    if k == 2 { return 45600 + x % 900 }
    if k == 3 { return 976 + x % 576 }
    if k == 4 { return 4608 + x % 8192 }
    if k == 5 { return 16 + x % 320 }
    if k == 6 { return 656 + x % 320 }
    if k == 7 { return 29200 + x % 1000 }
    if k == 9 { return 2880 + x % 340 }
    if k == 10 { return 97136 + x % 320 }
    if k == 11 { return 29200 + x % 120 }
    if k == 8 { return 80752 + x % 16384 }
    return 1536 + x % 547
}

fn main() {
    kernel = arg(1) == "kernel"
    name = arg(2)
    seed = array(1)
    seed[0] = (number(arg(3)) + 1) * 0x9e3779b97f4a7c15
    for i in 0..9 { ignored = draw(mut seed) }
    size = 1 + draw(mut seed) % 70000
    if draw(mut seed) % 4 == 0 { size = draw(mut seed) % 40 }
    // The greedy parser takes another path behind the first 32 KiB.
    if (name == "packGreedy" || name == "packWalk") && draw(mut seed) & 1 == 0 { size = 65536 + draw(mut seed) % 40000 }
    buffer = heap(size)
    span = 1 + draw(mut seed) % 200
    noise = 0x700
    if draw(mut seed) % 3 == 0 { noise = 0x7ff00 }
    for i in 0..size {
        x = draw(mut seed)
        buffer[i] = 97 + x % 20
        if i >= span && x & noise != 0 { buffer[i] = buffer[i - span] }
        if x >> 20 & 1023 == 0 { span = 1 + (x >> 30) % 300 }
    }
    data = snapshot(buffer, 0, size)?
    room = flate.bound(size)
    if draw(mut seed) % 3 == 0 { room = draw(mut seed) % 400 }
    out = heap(room)
    words = 98328
    if draw(mut seed) % 30 == 0 { words = draw(mut seed) % words }
    if draw(mut seed) % 30 == 0 { words = draw(mut seed) % 1600 }
    work = array(words)
    // Real state for one segment, with the codes and sequences of a block.
    a = 16384 * (draw(mut seed) % (size / 16384 + 1))
    if size > 65535 && draw(mut seed) & 1 == 0 { a = 49152 }
    b = size - a
    if b > 16384 { b = 16384 }
    c = 1 << (draw(mut seed) % 3)
    d = 8 * (draw(mut seed) % 2)
    e = 0
    if work.len == 98328 {
        level = 1
        if c == 2 { level = 5 }
        if c == 1 { level = 6 }
        plain.packReset(mut work, level, data.len)
        work[3] = a
        if a >= 16384 { plain.packParse(data, mut work, a - 16384, 16384, level) }
        work[3] = a
        work[4] = draw(mut seed) % 20
        first = work[4]
        if b != 0 { plain.packParse(data, mut work, a, b, level) }
        if name != "packGreedy" && name != "packWalk" && name != "packChoose" {
            for i in 0..320 { work[336 + i] = work[16 + i] + draw(mut seed) % 2 }
            plain.packLengths(mut work, 336, 286, 14, 0)
            plain.packLengths(mut work, 336 + 288, 30, 14, 288)
            plain.packTables(mut work, 2880)
        }
        last = work[4]
        if name == "packSearch" { plain.packIndex(data, mut work, a, b, c, d) }
        if name == "packGreedy" || name == "packWalk" || name == "packChoose" {
            work[3] = a
            if name != "packChoose" && draw(mut seed) % 3 == 0 { work[3] = a + draw(mut seed) % 9000 }
            work[4] = draw(mut seed) % 20
            if draw(mut seed) % 4 == 0 { work[4] = 32760 }
            if draw(mut seed) % 8 == 0 { work[4] = 27290 + draw(mut seed) % 12 }
        }
        if (name == "packGreedy" || name == "packWalk") && draw(mut seed) % 6 == 0 { work[3] = draw(mut seed) % (a + 1) }
        if name == "packWalk" {
            e = c
            c = a + b
            d = size
            b = a
            if draw(mut seed) & 1 == 0 {
                b = a + 4 * (draw(mut seed) % 2048)
                c = b + 1 + draw(mut seed) % 8192
            }
            if draw(mut seed) & 1 == 0 { d = c }
            if draw(mut seed) % 8 == 0 { b = 4 * (draw(mut seed) % (a / 4 + 1)) }
        }
        if name == "packGreedy" && draw(mut seed) % 6 == 0 { b = 16384 }
        if name == "packIndexLong" || name == "packDeep" {
            for i in 80752..97136 { work[i] = draw(mut seed) }
            c = 8
            if d == 0 { c = 5 }
            b = 0
            if size - a > 15 { b = size - a - 15 }
            if b > 16384 { b = 16384 }
        }
        if name == "packDeep" {
            if a >= 16384 { plain.packIndexLong(data, mut work, a - 16384, 16384, c) }
            plain.packIndexLong(data, mut work, a, b, c)
            c = 6
            if draw(mut seed) & 1 == 0 { c = 259 }
            if draw(mut seed) % 4 == 0 { c = draw(mut seed) % 260 }
        }
        if name == "packSearch" || name == "packIndex" { if draw(mut seed) & 1 == 0 && b > 32 { b = b - 32 } }
        if name == "packWrite" { b = first
            c = last }
        if name == "packEntropy" { a = 16
            b = 336 }
        if name == "packLiterals" { b = a + b }
        if name == "packZero" {
            a = draw(mut seed) % 98328
            b = a + draw(mut seed) % (98329 - a)
        }
        if name == "packMerge" {
            a = 16 + 320 * (draw(mut seed) % 3)
            b = 16 + 320 * (draw(mut seed) % 3)
            if draw(mut seed) % 4 == 0 { b = a + draw(mut seed) % 12 }
            c = draw(mut seed) % 3
            if c == 2 { c = 63 }
        }
        if name == "packMeasure" || name == "packTables" {
            a = 2880
            if draw(mut seed) % 2 == 0 { a = 97136 }
        }
        if name == "packRuns" {
            a = 257 + draw(mut seed) % 30
            b = 1 + draw(mut seed) % 30
        }
        if name == "packHeader" {
            b = plain.packRuns(mut work, 257 + draw(mut seed) % 30, 1 + draw(mut seed) % 30)
            plain.packLengths(mut work, 29200, 19, 7, 320)
            a = draw(mut seed) % 131072
        }
        if name == "packLengths" {
            a = 336
            b = 288
            c = 14
            d = 0
            if draw(mut seed) % 3 == 0 {
                a = 29200
                b = 19
                c = 7
                d = 320
                for i in 0..19 { work[a + i] = draw(mut seed) % 30 * (draw(mut seed) % 3) }
            }
            // Fibonacci counts need longer codes than the limit.
            if draw(mut seed) % 4 == 0 {
                x = 1
                y = 1
                for i in 0..b {
                    work[a + i] = x
                    z = (x + y) % 1000000007
                    x = y
                    y = z
                }
            }
        }
    }
    // Damage: a few words where this helper reads, or an argument.
    harm = draw(mut seed) % 8
    if harm > 1 && work.len == 98328 {
        for i in 0..1 + draw(mut seed) % 3 {
            k = draw(mut seed) % 13
            at = area(mut seed, k)
            if draw(mut seed) & 1 == 0 { work[at] = nasty(mut seed) } else { work[at] = work[at] ^ (1 << (draw(mut seed) % 64)) }
        }
    }
    // A match that is too long, or comes from too far back.
    if name == "packChoose" && work.len == 98328 && b > 1 && draw(mut seed) % 3 == 0 {
        at = 12800 + draw(mut seed) % ((b + c - 1) / c)
        far = 1 + draw(mut seed) % 300
        n = 3 + draw(mut seed) % 256
        if draw(mut seed) & 1 == 0 { n = 259 + draw(mut seed) % 40 } else { far = 32769 + draw(mut seed) % 32767 }
        work[at] = far | (n << 16)
    }
    if harm & 1 == 1 {
        k = draw(mut seed) % 5
        x = nasty(mut seed)
        if draw(mut seed) & 1 == 0 { x = draw(mut seed) % 20 }
        if k == 0 { a = x }
        if k == 1 { b = x }
        if k == 2 { c = x }
        if k == 3 { d = x }
        if k == 4 { e = x }
    }
    result = 0
""" + body + """    // Everything a call may change, except output past the end it reports.
    hash = result
    for i in 0..work.len { if work.len != 98328 || ((i < 78688 || i >= 80752) && (i < 3220 || i >= 4608) && (name != "packGreedy" || i < 29200 || i >= 31936)) { hash = (hash ^ work[i]) * 0x100000001b3 + (hash >> 29) } }
    n = 0
    if work.len != 0 { n = work[0] }
    if n > out.len { n = out.len }
    for i in 0..n { hash = (hash ^ u64(out[i])) * 0x100000001b3 + (hash >> 29) }
    print(hash)
    if work.len > 4 { print(text(work[0]) + " " + text(work[3]) + " " + text(work[4])) }
}
"""


PROGRAMS["forged"] = """import flate
import plain

// Usage: forged MODULE CASE. Ordinary arguments with a workspace that no
// public call could leave behind, or more symbols than packTree has room for.
fn main() {
    name = arg(2)
    bytes = heap(200)
    for i in 0..200 { bytes[i] = i }
    data = snapshot(bytes, 0, 200)?
    work = flate.workspace()
    for i in 0..400 { work[46000 + i] = 1 }
    if arg(1) == "flate" {
        flate.packReset(mut work, 3, data.len)
        work[3] = ~0
        if name == "greedy" { flate.packGreedy(data, mut work, 0, 200, 4) }
        if name == "part" { flate.packPart(data, mut work, 0, 200, 3) }
        if name == "walk" { flate.packWalk(data, mut work, 0, 0, 200, 200, 2) }
        work[3] = 50
        if name == "behind" { flate.packWalk(data, mut work, 100, 20, 200, 200, 2) }
        if name == "stride" { flate.packWalk(data, mut work, 0, 20, 200, 200, ~3) }
        if name == "lengths" { flate.packLengths(mut work, 46000, 400, 40, 0) }
        if name == "fibonacci" {
            work[46001] = 2
            for i in 2..289 { work[46000 + i] = (work[46000 + i - 1] + work[46000 + i - 2]) % 1000000007 }
            flate.packLengths(mut work, 46000, 289, 14, 0)
        }
    }
    if arg(1) == "plain" {
        plain.packReset(mut work, 3, data.len)
        work[3] = ~0
        if name == "greedy" { plain.packGreedy(data, mut work, 0, 200, 4) }
        if name == "part" { plain.packPart(data, mut work, 0, 200, 3) }
        if name == "walk" { plain.packWalk(data, mut work, 0, 0, 200, 200, 2) }
        work[3] = 50
        if name == "behind" { plain.packWalk(data, mut work, 100, 20, 200, 200, 2) }
        if name == "stride" { plain.packWalk(data, mut work, 0, 20, 200, 200, ~3) }
        if name == "lengths" { plain.packLengths(mut work, 46000, 400, 40, 0) }
        if name == "fibonacci" {
            work[46001] = 2
            for i in 2..289 { work[46000 + i] = (work[46000 + i - 1] + work[46000 + i - 2]) % 1000000007 }
            plain.packLengths(mut work, 46000, 289, 14, 0)
        }
    }
    print("ended")
}
"""
PROGRAMS["hostile"] = hostile() if APPLE else ""

if __name__ == "__main__":
    unittest.main()
