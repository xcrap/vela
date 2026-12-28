"""Independent, length-bounded token checks, including invalid UTF-8 bytes."""
import ctypes as c
from itertools import product
import random
import re
import sys

import batch_cases


class Span(c.Structure):
    _fields_ = [("length", c.c_uint64), ("offset", c.c_uint64)]


NUMBER_OR_NAME = re.compile(
    rb"[0-9][0-9_]*(?:\.[0-9][0-9_]*)?(?:[eE][+-]?)?[a-zA-Z0-9_]*|[a-zA-Z_][a-zA-Z0-9_]*"
)
PAIRS = {b"->", b"..", b"==", b"!=", b"<=", b">=", b"<<", b">>", b"&&", b"||"}


def expected(data):
    if not data:
        return 0, 0
    if data[0] in (34, 39):
        escaped = False
        for i in range(1, len(data)):
            if data[i] == 0:
                return 0, i
            if data[i] in b"\r\n":
                break
            if data[i] == data[0] and not escaped:
                return i + 1, 0
            escaped = data[i] == 92 and not escaped
        return 0, 0
    if data[:2] in PAIRS:
        return 2, 0
    if data[0] in b"()[]{}.,:~!+-*/%&|^<>=?":
        return 1, 0
    token = NUMBER_OR_NAME.match(data)
    return (token.end() if token else 0), 0


def cases():
    for a, b in product(range(256), repeat=2):
        data = bytes((a, b, 46, 48))
        yield data, 1
        yield data, 2
    rng = random.Random(741)
    for _ in range(3000):
        data = bytes(rng.choices(b"9876_._x7eEXab+-\"'\\ \r\n\x00", k=rng.randrange(32))) + b"0.1'\""
        for n in range(len(data) + 1):
            yield data, n
    for data in (b'"' + b'\\' * 65536 + b'"', b'1' + b'2' * 65536 + b'.1e-4', b'0x' + b'9' * 65536):
        yield data, len(data)


def check(library):
    prefix = "vx_user." if sys.platform == "linux" else ""
    token = getattr(c.CDLL(str(library)), prefix + "vela_scan_token")
    token.argtypes = c.c_char_p, c.c_size_t
    token.restype = Span
    for count, (data, n) in enumerate(cases(), 1):
        result = token(data, n)
        actual = result.length, result.offset
        want = expected(data[:n])
        if actual != want:
            raise ValueError(f"token at length {n}: {data[:48]!r}, expected {want}, got {actual}")
    print(f"Token spans matched {count:,} bounded inputs")
    batch_cases.check(library, expected)
