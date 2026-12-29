"""Literal spellings for both parser hosts, then the Vela decoders on their own."""
import ctypes as c
from itertools import product
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys


def spellings():
    for value in (0, 9, 15, 16, 2**63, 2**64 - 1, 2**64, 2**64 + 1):
        yield str(value)
        yield f"{value:_}"
        yield f"0X{value:_X}"
        yield f"0x{value:x}"
    # Overflow must still win when a *later* integer digit is invalid.
    # A decimal point or exponent switches the entire token to floating point.
    yield from (
        "0x", "0x_", "0x_1", "0x1_", "0xe_E", "0XG", "0xF__F", "1__2",
        "1_", "1z", "18_446_744_073_709_551_616z", "0x10000000000000000_",
        "18446744073709551616.0", "18446744073709551616e-21", "1_e2", "1e_1",
        "1.0_e1", "1.0e+_1", "1_2.3_4E-5_6", "5e-324", "1e309", "1e1_2_",
        "0" * 2048 + "1", "0x" + "0" * 2048 + "E",
    )
    for n in range(256):
        yield f"'\\x{n:02x}'"
        yield f"'\\x{n:02X}'"
    for payload in ("", " ", "~", "\x7f", "\t", "ab", "ç", "🌊", r"\x", r"\x1",
                    r"\x010", r"\xG1", r"\0", r"\n", r"\r", r"\t", r"\\",
                    r"\'", r'\"', r"\?", r"\ç"):
        yield "'" + payload + "'"
    for payload in ("", "São 🌊", r'\\\"\r\n\t', r'ç\n🌊\q', r"\0", r"\'",
                    r"\x00", r"\é", r"\nç🌊" * 512, r"\t\\" * 128 + r"\?"):
        yield '"' + payload + '"'


def sources():
    for spelling in spellings():
        yield 'fn f() { label = "São"\n return ' + spelling + " }"
    # The host converts decimals. Whichever literal or symbol is wrong first
    # must be reported, also when Vela has already read past it.
    literals = ("1.5", "1e309", "1.0e", "1__0.5", "2e", "1.5z", "99999999999999999999", "0x", "'ab'", '"\\q"')
    for first, second in product(literals, repeat=2):
        for form in ("f({0}, {1})", "{0} + {1} * {0}", "{0}\n x = {1}\n return", "f({0}, [{1} + )", "-{0}? {1}",
                     "fn[](){{ return {0} }} + {1}", "{0} }}\nfn g() {{ return {1}", "{0} }}\nfn 1() {{ {1}",
                     "{0} }}\nstruct len {{ x: u64 y }} // {1}", "(" * 62 + "{0} + 1 + 2" + ")" * 62 + " + {1}"):
            yield "fn f() { return " + form.format(first, second) + " }"


# The parser decodes a token where it stands in the source and appends text to
# a buffer it shares with earlier strings. Expose exactly those entry points.
PROBE = """import literals
fn vela_test_number(source: u8[], start: u64, stop: u64) -> literals.Literal {
    return literals.numberValue(source, start, stop)
}
fn vela_test_byte(source: u8[], start: u64, stop: u64) -> literals.Literal {
    return literals.byteValue(source, start, stop)
}
fn vela_test_string(source: u8[], start: u64, stop: u64, mut out: u8[], at: u64) -> literals.Literal {
    return literals.stringValue(source, start, stop, mut out, at)
}
"""


class Literal(c.Structure):
    _fields_ = [("value", c.c_uint64), ("status", c.c_uint64)]


def number(token):
    """Return a value and a status, with None for a value that has no meaning."""
    radix = 16 if token[:2] in (b"0x", b"0X") else 10
    if radix == 10 and re.search(rb"[.eE]", token):
        return None, 2 if re.search(rb"(?<![0-9])_|_(?![0-9])", token) else 1
    value = 0
    digit = False
    for ch in token[2:] if radix == 16 else token:
        if ch == 95 and digit:
            digit = False
            continue
        place = b"0123456789abcdef".find(bytes([ch]).lower())
        if not 0 <= place < radix:
            return radix, 3
        value = value * radix + place
        if value >> 64:
            return None, 5
        digit = True
    return (value, 0) if digit else (None, 4)


PLAIN = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"\\": b"\\", b'"': b'"'}


def byte(payload):
    if payload[:1] != b"\\":
        return (payload[0], 0) if len(payload) == 1 and 32 <= payload[0] < 127 else (None, 3)
    if payload[1:2] == b"x":
        return (int(payload[2:], 16), 0) if re.fullmatch(rb"[0-9a-fA-F]{2}", payload[2:]) else (None, 1)
    known = {**PLAIN, b"0": b"\0", b"'": b"'"}
    return (known[payload[1:]][0], 0) if payload[1:] in known else (None, 2)


def text(payload):
    """Return the decoded bytes, or the offset of the first unknown escape."""
    out = b""
    at = 0
    while at < len(payload):
        ch = payload[at:at + 1]
        if ch == b"\\":
            ch = PLAIN.get(payload[at + 1:at + 2])
            if ch is None:
                return at
            at += 1
        out += ch
        at += 1
    return out


def check(folder, seed):
    work = folder / "literals"
    work.mkdir()
    shutil.copy(Path(__file__).with_name("literals.vel"), work)
    (work / "probe.vel").write_text(PROBE)
    linux = sys.platform == "linux"
    subprocess.run([seed, "asm", work / "probe.vel", "-o", work / "probe.s"], check=True)
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, work / "probe.s", "-o", work / "probe.dylib"], check=True)
    library = c.CDLL(str(work / "probe.dylib"))

    def entry(name, *more):
        function = getattr(library, ("vx_user." if linux else "") + "vela_test_" + name)
        function.argtypes = c.c_char_p, c.c_size_t, c.c_size_t, c.c_size_t, *more
        function.restype = Literal
        return function

    decoders = {"number": (entry("number"), number), "byte": (entry("byte"), byte)}
    decode = entry("string", c.c_void_p, c.c_size_t, c.c_size_t)
    rng = random.Random(77)
    tokens = [spelling.encode() for spelling in spellings()]
    tokens += [b"1" + bytes(rng.choices(b"0019_eE.xXfF+-", k=rng.randrange(8))) for _ in range(4000)]
    for quote, parts in ((b"'", (b"\\", b"x", b"0", b"f", b"G", b"n", b"\"", b"a", b"\x80")),
                         (b'"', (b"\\", b"\\n", b'\\"', b"q", b"\xc3\xa9", b"/", b"\\\\"))):
        tokens += [quote + b"".join(rng.choices(parts, k=rng.randrange(6))) + quote for _ in range(4000)]
    for token in tokens:
        # The neighbours would extend every kind of literal.
        source = b"9_\\" + token + b"9_\\n\"'"
        if token[:1] == b'"':
            payload = token[1:-1]
            expected = text(payload)
            guard = b"\xd7" * 7
            out = c.create_string_buffer(guard + b"\xd7" * len(payload) + guard)
            result = decode(source, len(source), 4, 4 + len(payload), out, len(out.raw), len(guard))
            if isinstance(expected, int):
                good = (result.value, result.status) == (expected, 1)
            else:
                good = (result.value, result.status) == (len(expected), 0) and out.raw[7:].startswith(expected)
            if not good or out.raw[:7] != guard or out.raw[7 + len(payload):-1] != guard:
                raise ValueError(f"string {token[:60]!r} gave {result.value}, {result.status}, {out.raw[:80]!r}")
            continue
        quoted = token[:1] == b"'"
        decoder, reference = decoders["byte" if quoted else "number"]
        value, status = reference(token[1:-1] if quoted else token)
        result = decoder(source, len(source), 3 + quoted, 3 + len(token) - quoted)
        if result.status != status or value not in (None, result.value):
            raise ValueError(f"{token[:60]!r} gave {result.value}, {result.status}, expected {value}, {status}")
    print(f"Literal decoding matched {len(tokens):,} tokens")
