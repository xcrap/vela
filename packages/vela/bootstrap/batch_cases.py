"""Cross-check token batches, including partial output space and resumption."""
import ctypes as c
import random
import re
import sys


class Batch(c.Structure):
    _fields_ = [("words", c.c_uint64), ("offset", c.c_uint64)]


TRIVIA = re.compile(rb"(?:[ \r\n\t]+|//[^\r\n]*)*")
CANARY = 0xD12E_CAFE_D12E_CAFE
NEW_LINE = 1 << 63


def cases():
    for source in (b"", b"// comment", b" //\xff\r\n ", b"\t// a\r\t// b\rc",
                   b'1.2e+3 + "abc\\"x" // hi\r\n0..3 + 0xff', b'x "hi\x00"',
                   b'\xff', b'x /', b"x //\x00\n'\\\x00'"):
        for n in range(len(source) + 1):
            yield source[:n]
    for size in (255, 256, 257, 512):
        for suffix in (b"", b"// no newline", b"// a\r\n\tz", b"'a\x00'", b'"x\n', b";"):
            yield b"x " * size + suffix
    yield b"//" + b"x" * 131072 + b'\n"' + b"a" * 131072 + b'"'
    yield b"abc 0.1e-2 // end\r\n" * 2048
    rng = random.Random(273)
    parts = (b"a", b"0e+", b"-1.2", b"&&", b"//\0\n", b"x ", b"\r", b"'c'", b'"ok"', b"/")
    for ch in range(256):
        yield b" ".join(rng.choices(parts, k=12)) + bytes([ch]) + b"<<tail"


def check(library, token):
    prefix = "vx_user." if sys.platform == "linux" else ""
    scan = getattr(c.CDLL(str(library)), prefix + "vela_scan_batch")
    scan.argtypes = c.c_char_p, c.c_size_t, c.c_size_t, c.POINTER(c.c_uint64), c.c_size_t
    scan.restype = Batch
    count = 0
    for data in cases():
        # Keep bytes past the logical end that could extend a comment, number,
        # identifier, quote or operator if the scanner read beyond its slice.
        padded = data + b'9/">\n'
        for capacity in (0, 1, 2, 3, 7, 32, 511, 512, 513):
            start = 0
            while True:
                expected = []
                end = start
                length = offset = 0
                for _ in range(capacity // 2):
                    skip = TRIVIA.match(data, end)
                    line = b"\n" in skip[0] or b"\r" in skip[0]
                    pos = skip.end()
                    length, offset = token(data[pos:])
                    # Positions count from the start of the source in every
                    # call, so a resumed scan extends the same token list.
                    expected.extend((pos | NEW_LINE * line, length))
                    if not length:
                        break
                    end = pos + length
                out = (c.c_uint64 * (capacity + 2))(*([CANARY] * (capacity + 2)))
                result = scan(padded, len(data), start, out, capacity)
                count += 1
                wanted = expected + [CANARY] * (len(out) - len(expected))
                if (result.words, result.offset, list(out)) != (len(expected), offset, wanted):
                    raise ValueError(f"batch mismatch at {start}, capacity {capacity}, "
                                     f"source {data[start:start+48]!r}")
                if not length:
                    break
                start = end
    print(f"Token batches matched {count:,} input and output bounds")
