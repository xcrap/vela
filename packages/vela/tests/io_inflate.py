"""Checks flate's checksums and decompression against zlib and their Vela bodies."""
import os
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
NATIVE = ROOT / "tools/darwin/native"
APPLE = platform.system() == "Darwin" and platform.machine() == "arm64"


def run(*argv, **options):
    done = subprocess.run([str(a) for a in argv], capture_output=True, **options)
    if done.returncode:
        raise AssertionError(f"{argv} exited with {done.returncode}\n" + (done.stdout + done.stderr).decode(errors="replace")[-3000:])
    return done.stdout


def apple_syntax(path):
    """The relocation syntax that assembly.vel rewrites when it links a kernel."""
    text = re.sub(r"(?m)^( *adrp x\d+, [.\w]+)", r"\1@PAGE", path.read_text())
    return re.sub(r":lo12:([.\w]+)", r"\1@PAGEOFF", text).replace(".section .rodata", ".section __TEXT,__const")


class Checksums(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.work = Path(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    @unittest.skipUnless(APPLE, "kernels exist only on Apple Silicon")
    def test_kernels_beside_unmapped_pages(self):
        source = self.work / "kernel.s"
        source.write_text(apple_syntax(NATIVE / "checksum.s") + "".join(
            f".globl _kernel_{name}\n.p2align 2\n_kernel_{name}:\n    b .Nsum_{name}\n.Nsum_{name}_body:\n    brk #1\n"
            for name in ("crc32", "adler32")))
        run("/usr/bin/clang", "-O2", HERE / "io_checksum.c", source, "-lz", "-o", self.work / "kernel")
        self.assertEqual(run(self.work / "kernel"), b"ok 3\n")

    @unittest.skipUnless(APPLE, "kernels exist only on Apple Silicon")
    def test_decoder_kernel_on_forged_states(self):
        source = self.work / "decoder.s"
        source.write_text(apple_syntax(NATIVE / "inflate.s") +
                          "".join(
            f".globl _kernel_{name}\n.p2align 2\n_kernel_{name}:\n    b {label}\n{label}_body:\n    mov x0, #1\n    ret\n"
            for name, label in (("inflate", ".Ninflate"), ("slide", ".Ninflate_slide"), ("whole", ".Ninflate_whole"))))
        run("/usr/bin/clang", "-O2", HERE / "io_inflate.c", source, "-lz", "-o", self.work / "decoder")
        self.assertEqual(run(self.work / "decoder", timeout=250), b"ok 1 1 1\n")

    def test_bodies_kernels_and_zlib_agree(self):
        # No hook names this copy, so it always runs the Vela bodies.
        (self.work / "plain.vel").write_text((RUNTIME / "checksum.vel").read_text())
        (self.work / "main.vel").write_text("""import flate
import plain
fn main() {
    data = readBlob(arg(1))?
    starts = [0, 1, 2, 3, 4, 5]
    for which in starts {
        start = which
        if which == 2 { start = ~0 }
        if which == 3 { start = 1 << 63 }
        if which == 4 { start = 0xfff1fff1 }
        if which == 5 { start = 0xffffffff00000001 }
        for n in 0..data.len + 1 {
            if n > 300 && n % 977 != 0 && n != data.len { continue }
            for at in 0..3 {
                if at > data.len - n { break }
                crc = plain.crc32(view(data, at, n), start)
                adler = plain.adler32(view(data, at, n), start)
                if flate.crc32(view(data, at, n), start) != crc { fail("crc32 differs for " + text(n)) }
                if flate.adler32(view(data, at, n), start) != adler { fail("adler32 differs for " + text(n)) }
                // Any split continues from the running value.
                cut = n / 3
                if flate.crc32(view(data, at + cut, n - cut), flate.crc32(view(data, at, cut), start)) != crc { fail("crc32 split") }
                if flate.adler32(view(data, at + cut, n - cut), flate.adler32(view(data, at, cut), start)) != adler { fail("adler32 split") }
            }
        }
        print(flate.crc32(data, start))
        print(flate.adler32(data, start))
    }
    // Private helpers are callable with any word.
    for i in 0..256 { if flate.sumShift(i) != plain.sumShift(i) { fail("sumShift") } }
    print(flate.sumShift(~0) == plain.sumShift(~0))
}
""")
        run(ROOT / "vela", "build", self.work / "main.vel", "-o", self.work / "main")
        rng = random.Random(8)
        for data in (b"", b"a", bytes(5000), b"\xff" * 5000, rng.randbytes(9001)):
            path = self.work / "data"
            path.write_bytes(data)
            got = run(self.work / "main", path).split()
            self.assertEqual(got.pop(), b"true")
            for i, start in enumerate((0, 1, 2**64 - 1, 2**63, 0xfff1fff1, 0xffffffff00000001)):
                low = start & 0xffffffff
                a, b = (low & 65535) % 65521, (low >> 16) % 65521
                self.assertEqual(int(got[2 * i]), zlib.crc32(data, low))
                self.assertEqual(int(got[2 * i + 1]), zlib.adler32(data, b << 16 | a))


# Reads records of [kind, capacity, length, bytes] and reports each decode by
# the module under test. Kinds 0 to 2 return a Blob, 3 to 5 fill a buffer and
# 6 to 8 stream the input in uneven pieces through a 64 KiB buffer.
DECODE = """import MODULE

fn word(data: u8[], at: u64) -> u64 {
    return data[at] | (data[at + 1] << 8) | (data[at + 2] << 16) | (data[at + 3] << 24)
}

fn whole(kind: u64, data: u8[], limit: u64) -> Result<Blob> {
    if kind == 0 { return MODULE.inflate(data, limit) }
    if kind == 1 { return MODULE.unzlib(data, limit) }
    return MODULE.gunzip(data, limit)
}

fn into(kind: u64, data: u8[], mut out: u8[]) -> Result<u64> {
    if kind == 3 { return MODULE.inflateInto(data, mut out) }
    if kind == 4 { return MODULE.unzlibInto(data, mut out) }
    return MODULE.gunzipInto(data, mut out)
}

fn pieces(kind: u64, data: u8[], seed: u64, mut state: u64[], mut out: u8[]) -> Result {
    at = 0
    crc = 0
    total = 0
    done = false
    turn = seed
    while true {
        turn = turn * 1103515245 + 12345
        n = (turn >> 16) % 5000
        if turn & 0x700000 == 0 { n = n % 9 }
        if n > data.len - at { n = data.len - at }
        step = MODULE.decode(mut state, view(data, at, n), mut out)?
        if step.read > n || step.start > step.stop || step.stop > out.len { return failure("impossible step") }
        at = at + step.read
        crc = MODULE.crc32(view(out, step.start, step.stop - step.start), crc)
        total = total + step.stop - step.start
        done = step.done
        if at == data.len && step.stop < out.len { break }
        if done && step.read == 0 && n > 0 { return failure("data after the end of the stream") }
    }
    if !done { return failure("truncated stream") }
    return success(text(total) + " " + text(crc))
}

fn main() {
    input = readBlob(arg(1))?
    lines = stringVector()
    at = 0
    while at < input.len {
        kind = input[at]
        capacity = word(input, at + 1)
        size = word(input, at + 5)
        at = at + 9
        line = ""
        if kind < 3 {
            r = whole(kind, view(input, at, size), capacity)
            line = r.error
            if r.ok {
                body = r.value
                line = text(body.len) + " " + text(MODULE.crc32(body, 0))
            }
        } else if kind < 6 {
            out = heap(capacity)
            r = into(kind, view(input, at, size), mut out)
            line = r.error
            if r.ok { line = text(r.value) + " " + text(MODULE.crc32(view(out, 0, r.value), 0)) }
        } else {
            state = MODULE.decoder(MODULE.Format(kind - 6))
            out = heap(65536 + capacity % 1000)
            r = pieces(kind, view(input, at, size), capacity, mut state, mut out)
            line = r.error
            if r.ok { line = r.value }
        }
        push(mut lines, line)
        at = at + size
    }
    print(joinText(lines, "\\n"))
}
"""
WINDOW = {0: -15, 1: 15, 2: 31}


def pack(data, level=6, form=0, strategy=0, memory=8, window=15):
    maker = zlib.compressobj(level, zlib.DEFLATED, {0: -window, 1: window, 2: window + 16}[form], memory, strategy)
    return maker.compress(data) + maker.flush()


def reference(form, data):
    """What the module must return: the output, or None if zlib fails. Bytes
    after the end are an error here, except for another gzip member."""
    out = b""
    while True:
        maker = zlib.decompressobj(WINDOW[form])
        try:
            out += maker.decompress(data) + maker.flush()
        except zlib.error:
            return None
        if not maker.eof:
            return None
        data = maker.unused_data
        if not data:
            return out
        if form != 2:
            return None


def dictionary_text(rng, size):
    words = [rng.randbytes(rng.randrange(1, 12)) for _ in range(rng.choice((2, 20, 400)))]
    out = bytearray()
    while len(out) < size:
        out += rng.choice(words) if rng.random() < 0.97 else bytes([rng.randrange(256)]) * rng.randrange(400)
    return bytes(out[:size])


LENGTHS = [(n, 0) for n in range(3, 11)] + [((4 + k << x) + 3, x) for x in range(1, 6) for k in range(4)] + [(258, 0)]
DISTANCES = [(n, 0) for n in range(1, 5)] + [((2 + k << x) + 1, x) for x in range(1, 14) for k in range(2)]


def fixed_block(items):
    """One final block of fixed codes. An item is a literal and length symbol,
    or (length symbol, its extra bits, distance symbol, its extra bits)."""
    bits = [1, 1, 0]

    def code(value, width):
        bits.extend(value >> i & 1 for i in reversed(range(width)))

    def symbol(n):
        # RFC 1951, 3.2.6. Symbols 286 and 287 have codes that must not occur.
        if n < 144:
            code(0x30 + n, 8)
        elif n < 256:
            code(0x190 + n - 144, 9)
        elif n < 280:
            code(n - 256, 7)
        else:
            code(0xc0 + n - 280, 8)

    for item in items:
        if isinstance(item, int):
            symbol(item)
            continue
        length, more, distance, far = item
        symbol(length)
        bits.extend(more >> i & 1 for i in range(LENGTHS[length - 257][1]))
        code(distance, 5)
        if distance < 30:
            bits.extend(far >> i & 1 for i in range(DISTANCES[distance][1]))
    bits += [0] * (-len(bits) % 8)
    return bytes(sum(bit << k for k, bit in enumerate(bits[i:i + 8])) for i in range(0, len(bits), 8))


def fixed_text(items):
    out = bytearray()
    for item in items:
        if isinstance(item, int):
            if item < 256:
                out.append(item)
            continue
        length, more, distance, far = item
        back = DISTANCES[distance][0] + far
        for _ in range(LENGTHS[length - 257][0] + more):
            out.append(out[-back])
    return bytes(out)


# Decodes twice from each changed state in the file. A record holds 510 table
# entries, a flag that uses them, and how many pairs of index and value follow.
FORGED = """import MODULE

fn word(data: u8[], at: u64) -> u64 {
    value = 0
    for i in 0..8 { value = value | (data[at + i] << (8 * i)) }
    return value
}

fn main() {
    records = readBlob(arg(1))?
    out = heap(70000)
    at = 0
    while at < records.len {
        state = MODULE.decoder(MODULE.Format.Raw)
        if word(records, at + 4080) != 0 {
            for i in 720..state.len { state[i] = word(records, at + i % 510 * 8) }
        }
        pairs = word(records, at + 4088)
        for i in 0..pairs { state[word(records, at + 4096 + 16 * i)] = word(records, at + 4104 + 16 * i) }
        for turn in 0..2 {
            r = MODULE.decode(mut state, view(records, at, 4096), mut out)
            if r.ok {
                step = r.value
                if step.read > 4096 || step.start > step.stop || step.stop > out.len { fail("impossible step") }
            }
        }
        at = at + 4096 + 16 * pairs
    }
    print("ok")
}
"""


# Prints what every call reports and a checksum of the bytes it vouches for.
# The buffers around out must keep their contents. Bytes of out behind the end
# are left out, since the kernel may change them and the Vela body does not.
REPORTS = """import MODULE

fn intact(data: u8[]) -> bool {
    for b in data { if b != 170 { return false } }
    return true
}

fn fill(mut data: u8[]) { for i in 0..data.len { data[i] = 170 } }

fn into(kind: u64, data: u8[], mut out: u8[]) -> Result<u64> {
    if kind == 0 { return MODULE.inflateInto(data, mut out) }
    if kind == 1 { return MODULE.unzlibInto(data, mut out) }
    return MODULE.gunzipInto(data, mut out)
}

fn start(kind: u64) -> u64[] {
    if kind == 0 { return MODULE.decoder(MODULE.Format.Raw) }
    if kind == 1 { return MODULE.decoder(MODULE.Format.Zlib) }
    return MODULE.decoder(MODULE.Format.Gzip)
}

fn number(digits: string) -> u64 {
    n = 0
    for c in digits { n = n * 10 + c - '0' }
    return n
}

// PROGRAM FILE KIND OUT PIECE, where a piece of 0 bytes stands for an Into form
fn main() {
    data = readBlob(arg(1))?
    kind = number(arg(2))
    before = heap(4096)
    out = heap(number(arg(3)))
    after = heap(4096)
    fill(mut before)
    fill(mut out)
    fill(mut after)
    piece = number(arg(4))
    if piece == 0 {
        size = into(kind, data, mut out)?
        print(text(size) + " " + text(MODULE.crc32(view(out, 0, size), 0)))
    } else {
        state = start(kind)
        at = 0
        while true {
            n = piece
            if n > data.len - at { n = data.len - at }
            step = MODULE.decode(mut state, view(data, at, n), mut out)?
            at = at + step.read
            new = step.stop - step.start
            done = 0
            if step.done { done = 1 }
            print(text(step.start) + " " + text(step.stop) + " " + text(step.read) + " " + text(done) + " " +
                text(MODULE.crc32(view(out, step.start, new), 0)))
            if at == data.len && step.stop < out.len { break }
        }
    }
    if !intact(before) || !intact(after) { print("changed a neighbour") }
}
"""


def forged_state(rng):
    """A decoder state that no stream can produce."""
    def value():
        return rng.choice((rng.randrange(260), rng.randrange(70001), 1 << rng.randrange(64), -1 - rng.randrange(400),
                           rng.getrandbits(64))) & (1 << 64) - 1

    def entry():
        bits = rng.choice((0, 0, 1, 5, 11, 15, rng.randrange(64)))
        kind = rng.choice((0, 0, 0, rng.randrange(1, 259), 509, 510, 511))
        base = rng.choice((0, 1, 2, 16, 258, rng.randrange(32768)))
        extra = 63 - rng.choice((0, 0, 13, rng.randrange(64)))
        return bits | rng.randrange(4) << 6 | extra << 8 | rng.randrange(4) << 14 | kind << 16 | base << 25 | rng.getrandbits(24) << 40
    entries = [entry() for _ in range(rng.choice((1, 510)))]
    pairs = {1: rng.choice((2, 2, 2, 3, 4, rng.randrange(18)))}
    pairs.update((i, value()) for i in range(2, 20) if rng.random() < .3)
    pairs.update((rng.randrange(24, 720), value()) for _ in range(rng.randrange(8)))
    return (entries * 510)[:510], rng.random() < .8, pairs


class Decompression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.work = Path(cls.folder.name)
        # No hook names the copy, so it always runs the Vela bodies.
        (cls.work / "plain.vel").write_text((RUNTIME / "inflate.vel").read_text() + "\n" + (RUNTIME / "checksum.vel").read_text())
        cls.programs = []
        for module in ("flate", "plain"):
            cls.programs.append(cls.build(module, DECODE, "main"))

    @classmethod
    def build(cls, module, source, name):
        (cls.work / f"{module}_{name}.vel").write_text(source.replace("MODULE", module))
        run(ROOT / "vela", "build", cls.work / f"{module}_{name}.vel", "-o", cls.work / f"{module}-{name}")
        return cls.work / f"{module}-{name}"

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def decode(self, records, programs=None):
        """Run the records through each program in files of at most 12 MiB."""
        lines, batch, size = [], [], 0
        for record in records:
            if batch and size + len(record[2]) + 9 > 12 << 20:
                lines += self.decode_batch(batch, programs)
                batch, size = [], 0
            batch.append(record)
            size += len(record[2]) + 9
        return lines + self.decode_batch(batch, programs)

    def decode_batch(self, records, programs):
        path = self.work / "records"
        path.write_bytes(b"".join(bytes([kind]) + capacity.to_bytes(4, "little") + len(data).to_bytes(4, "little") + data
                                  for kind, capacity, data in records))
        results = [run(program, path, timeout=250).decode().split("\n")[:-1] for program in programs or self.programs]
        for lines in results:
            self.assertEqual(len(lines), len(records))
        for i, lines in enumerate(zip(*results)):
            self.assertEqual(len(set(lines)), 1, (records[i][:2], records[i][2][:60].hex(), lines))
        return results[0]

    def agree(self, streams, seed=1, programs=None):
        """Every entry point must accept and reject what zlib does."""
        rng = random.Random(seed)
        records, wanted = [], []
        for form, data in streams:
            out = reference(form, data)
            size = len(out) if out is not None else 300000
            for kind, capacity in ((form, 1 << 29), (form + 3, size), (form + 6, rng.randrange(1 << 20))):
                records.append((kind, capacity, data))
                wanted.append(out)
        accepted = 0
        for record, out, line in zip(records, wanted, self.decode(records, programs)):
            found = re.fullmatch(r"(\d+) (\d+)", line)
            detail = (record[:2], len(record[2]), record[2][:80].hex(), line)
            if out is None:
                self.assertIsNone(found, detail)
            else:
                self.assertEqual(line, f"{len(out)} {zlib.crc32(out)}", detail)
                accepted += 1
        return accepted

    def test_valid_streams(self):
        rng = random.Random(2)
        source = (ROOT / "packages/vela/bootstrap/core/compiler.vel").read_bytes()
        bodies = [b"", b"a", b"ab" * 4, bytes(70000), bytes(range(256)) * 9, rng.randbytes(40000), source[:150000],
                  b"".join(bytes([i % 7]) * i for i in range(300)), dictionary_text(rng, 100000)]
        bodies += [dictionary_text(rng, rng.randrange(3000)) for _ in range(40)]
        streams = []
        for body in bodies:
            for level, strategy, memory, window in ((0, 0, 8, 15), (1, 0, 8, 15), (6, 0, 1, 15), (9, 0, 9, 9), (6, 1, 8, 15),
                                                    (6, 2, 8, 15), (6, 3, 8, 15), (9, 4, 8, 15)):
                form = rng.randrange(3)
                streams.append((form, pack(body, level, form, strategy, memory, window)))
        self.assertEqual(self.agree(streams), 3 * len(streams))

    def test_reports_of_both_builds(self):
        """Every step and every returned size must agree, and so must the bytes
        they vouch for. What lies behind them in out is unspecified."""
        programs = [self.build(module, REPORTS, "reports") for module in ("flate", "plain")]
        rng = random.Random(8)
        text, noise = dictionary_text(rng, 300000), rng.randbytes(90000)
        bodies = [text[:1000], text[:16384], text, noise, text[:50000] + noise[:70000] + text[50000:120000]]
        slides = 0
        for i, body in enumerate(bodies):
            form = i % 3
            path = self.work / "stream"
            path.write_bytes(pack(body, 6, form, memory=1 + i * 2))
            whole = f"{len(body)} {zlib.crc32(body)}\n"
            for spare in (0, 1, 7, 40, 200, 5000):
                for program in programs:
                    self.assertEqual(run(program, path, form, len(body) + spare, 0).decode(), whole, (program.name, i, spare))
            for room in (65536, 70001, 400000):
                for piece in (97, 1000, 4096, 65536):
                    first, second = (run(program, path, form, room, piece, timeout=120).decode() for program in programs)
                    self.assertEqual(first, second, (i, room, piece))
                    steps = [line.split() for line in first.splitlines()]
                    self.assertEqual(sum(int(s[1]) - int(s[0]) for s in steps), len(body), (i, room, piece))
                    self.assertEqual(steps[-1][3], "1", (i, room, piece))
                    slides += sum(int(a[1]) > int(b[0]) for a, b in zip(steps, steps[1:]))
        self.assertGreater(slides, 50)

    def test_every_truncation(self):
        rng = random.Random(3)
        streams = []
        for body in (b"", b"abcabcabcabcabcabc", dictionary_text(rng, 900), rng.randbytes(70)):
            for form in range(3):
                for level, strategy in ((0, 0), (6, 0), (6, 4)):
                    stream = pack(body, level, form, strategy)
                    streams += [(form, stream[:n]) for n in range(len(stream) + 1)]
                    streams.append((form, stream + b"\0"))
        self.assertEqual(self.agree(streams), 3 * 4 * 3 * 3)

    def test_mutations(self):
        rng = random.Random(4)
        bases = []
        for _ in range(60):
            body = dictionary_text(rng, rng.choice((40, 300, 3000, 20000)))
            bases.append(pack(body, rng.choice((1, 6, 9)), 0, rng.choice((0, 0, 2, 4)), rng.choice((1, 8))))
        streams = []
        for _ in range(9000):
            data = bytearray(rng.choice(bases))
            for _ in range(rng.choice((1, 1, 2, 5))):
                at = rng.randrange(min(len(data), rng.choice((12, 120, 1 << 20))))
                choice = rng.randrange(4)
                if choice == 0:
                    data[at] ^= 1 << rng.randrange(8)
                elif choice == 1:
                    data[at] = rng.randrange(256)
                elif choice == 2:
                    del data[at:at + rng.randrange(1, 4)]
                    data += b"\0"
                else:
                    data[at:at] = rng.randbytes(rng.randrange(1, 4))
            streams.append((0, bytes(data)))
        # Raw streams have no checksum, so many damaged ones stay valid.
        self.assertGreater(self.agree(streams), 300)

    def test_random_headers(self):
        """Random dynamic block headers reach every rule for code lengths."""
        rng = random.Random(5)
        streams = [(0, bytes([rng.randrange(256) & 0xf8 | 5]) + rng.randbytes(rng.choice((20, 90, 400)))) for _ in range(6000)]
        streams += [(rng.randrange(3), rng.randbytes(rng.randrange(40))) for _ in range(2000)]
        self.agree(streams)

    def test_gzip_wrapper(self):
        rng = random.Random(6)
        body = dictionary_text(rng, 500)
        raw, tail = pack(body), zlib.crc32(body).to_bytes(4, "little") + len(body).to_bytes(4, "little")
        streams = []
        for flags in range(256):
            head = b"\x1f\x8b\x08" + bytes([flags]) + rng.randbytes(6)
            if flags & 4:
                extra = rng.randbytes(rng.choice((0, 1, 300)))
                head += len(extra).to_bytes(2, "little") + extra
            if flags & 8:
                head += b"name\xff.txt\0"
            if flags & 16:
                head += b"\0"
            good = (zlib.crc32(head) & 0xffff).to_bytes(2, "little") if flags & 2 else b""
            streams.append((2, head + good + raw + tail))
            if good:
                streams.append((2, head + bytes([good[0] ^ 1, good[1]]) + raw + tail))
        member = pack(body, form=2)
        streams += [(2, member + member), (2, member + pack(b"", form=2) + member), (2, member + b"\0" * 9),
                    (2, member + member[:-1]), (2, member[:-1] + bytes([member[-1] ^ 1])),
                    (2, member[:-8] + bytes([member[-8] ^ 1]) + member[-7:])]
        # A distance must not reach into the member before it.
        far = bytes([0x4b, 0x04, 0x02, 0x00])
        streams += [(0, far), (2, member + member[:10] + far + bytes(8))]
        for head in range(65536):
            if head % 97 == 0 or head >> 8 in (0x78, 0x08, 0x88):
                streams.append((1, head.to_bytes(2, "big") + raw + zlib.adler32(body).to_bytes(4, "big")))
        self.assertGreater(self.agree(streams), 3 * 32)

    def test_limits(self):
        body = dictionary_text(random.Random(7), 50000) + bytes(300000)
        records, wanted = [], []
        for form in range(3):
            for value in (body, b"", b"x"):
                stream = pack(value, form=form)
                good = f"{len(value)} {zlib.crc32(value)}"
                for spare in (0, 1, 700):
                    records += [(form, len(value) + spare, stream), (form + 3, len(value) + spare, stream)]
                    wanted += [good, good]
                for missing in (1, 2, 300, 340000):
                    if missing <= len(value):
                        records += [(form, len(value) - missing, stream), (form + 3, len(value) - missing, stream)]
                        wanted += ["output is larger than the limit", "output buffer is too small"]
        self.assertEqual(self.decode(records), wanted)
        # The gzip size field is only a hint, and a false one is an error.
        stream = pack(body, form=2)
        for size in (0, 1, 2**32 - 1, len(body) * 2):
            self.assertEqual(self.decode([(2, 1 << 29, stream[:-4] + size.to_bytes(4, "little"))]), ["length mismatch"])

    def test_fixed_codes(self):
        rng = random.Random(286)
        # Short inputs stay in the Vela code. The kernel takes the longer ones
        # and joins table entries for the longest.
        tails = [[rng.randrange(256) for _ in range(n)] + [256] for n in (0, 900, 4000)]
        good, bad = [], []
        for tail in tails:
            good += [[value] * 3 + tail for value in range(256)]
            good.append(rng.sample(range(256), 256) + tail)
            good.append([rng.choice((142, 143, 144, 145, 255, 0)) for _ in range(900)] + tail)
            start = [rng.randrange(256) for _ in range(300)]
            for symbol in range(257, 286):
                top = (1 << LENGTHS[symbol - 257][1]) - 1
                good += [start + [(symbol, more, rng.randrange(14), 0)] + tail for more in {0, top}]
            far = start + [(285, 0, 0, 0)] * 130
            for symbol in range(30):
                top = (1 << DISTANCES[symbol][1]) - 1
                good += [far + [(rng.randrange(257, 286), 0, symbol, more), 143, 144] + tail for more in {0, top}]
            for lead in range(12):
                before = start + [rng.choice((7, 200)) for _ in range(lead)]
                bad += [before + [symbol] + tail for symbol in (286, 287)]
                bad += [before + [(symbol, 0, distance, 0)] + tail for symbol in (257, 264, 279, 280, 285) for distance in (30, 31)]
        streams = [fixed_block(items) for items in good]
        for items, data in zip(good, streams):
            self.assertEqual(reference(0, data), fixed_text(items))
        self.assertEqual(self.agree([(0, data) for data in streams]), 3 * len(streams))
        wrong = [fixed_block(items) for items in bad]
        self.assertEqual({reference(0, data) for data in wrong}, {None})
        self.assertEqual(set(self.decode([(kind, 1 << 20 if kind < 6 else 0, data) for data in wrong for kind in (0, 3, 6)])),
                         {"invalid symbol"})
        # zlib may prefer a stored block even when asked for fixed codes.
        made = []
        for body in (bytes(range(256)) * 4, bytes(range(256)) * 60, bytes(rng.choices((143, 144), k=9000)),
                     *(bytes([value, value ^ 1]) * 400 + bytes(rng.choices(b"ab", k=3000)) for value in range(256))):
            data = pack(body, 6, 0, zlib.Z_FIXED)
            self.assertEqual(data[0] >> 1 & 3, 1)
            made.append((0, data))
        self.assertEqual(self.agree(made), 3 * len(made))

    def test_forged_states(self):
        """A changed state gives any output, a failure or a failed bounds check, and the call ends."""
        empty, zero = [0] * 510, 63 << 8
        states = [
            # A length and a distance without bits or bytes, for ever.
            ([64 | zero] * 510, True, {1: 2, 5: 8, **{i: zero | 1 << 25 for i in range(2768, 4816)}}),
            # Literals without bits.
            ([zero | 1 << 14] * 510, True, {1: 2}),
            # Bit counts that wrap or that no word can hold.
            (empty, False, {1: 2, 3: (1 << 64) - 1}),
            (empty, False, {1: 14, 3: 1 << 63, 11: (1 << 64) - 1}),
        ]
        rng = random.Random(12)
        states += [forged_state(rng) for _ in range(200)]
        for module in ("flate", "plain"):
            source, program = self.work / f"{module}_forged.vel", self.work / f"{module}_forged"
            source.write_text(FORGED.replace("MODULE", module))
            run(ROOT / "vela", "build", source, "-o", program)
            for i, (entries, used, pairs) in enumerate(states):
                path = self.work / "state"
                path.write_bytes(struct.pack(f"<510Q2Q{2 * len(pairs)}Q", *entries, used, len(pairs),
                                             *(word for pair in pairs.items() for word in pair)))
                with self.subTest(module=module, state=i):
                    done = subprocess.run([program, path], capture_output=True, timeout=30)
                    self.assertIn(done.returncode, (0, 70) if i > 3 else (0,), done.stderr)
                    self.assertEqual(done.stdout, b"ok\n" * (done.returncode == 0))

    def test_large_buffers(self):
        # One file read is limited to 16 MiB, so the program joins the parts.
        (self.work / "large.vel").write_text("""import flate
fn main() {
    size = 0
    for part in 1..4 {
        piece = readBlob(arg(part))?
        size = size + piece.len
    }
    whole = heap(size)
    at = 0
    part = 1
    while at < size {
        piece = readBlob(arg(part))?
        if !copyBytes(mut whole, at, piece, 0, piece.len) { fail("copy") }
        at = at + piece.len
        part = part + 1
    }
    body = flate.gunzip(whole, 200000000)?
    print(text(body.len) + " " + text(flate.crc32(body, 0)))
    small = flate.gunzip(whole, body.len - 1)
    print(small.error)
    out = heap(body.len)
    print(flate.gunzipInto(whole, mut out)?)
    print(flate.crc32(out, 0))
}
""")
        run(ROOT / "vela", "build", self.work / "large.vel", "-o", self.work / "large")
        text = (ROOT / "packages/vela/bootstrap/core/compiler.vel").read_bytes()
        body = text * (40_000_000 // len(text)) + random.Random(9).randbytes(24_000_000)
        data = pack(body, 1, 2)
        self.assertGreater(len(data), 24 << 20)
        parts = []
        for at in range(0, len(data), 15 << 20):
            parts.append(self.work / f"part{at}")
            parts[-1].write_bytes(data[at:at + (15 << 20)])
        self.assertEqual(len(parts), 3)
        lines = run(self.work / "large", *parts, timeout=250).decode().splitlines()
        crc = str(zlib.crc32(body))
        self.assertEqual(lines[0], f"{len(body)} {crc}")
        self.assertIn("limit", lines[1])
        self.assertEqual(lines[2:], [str(len(body)), crc])


if __name__ == "__main__":
    unittest.main()
