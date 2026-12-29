"""Lend the syntax parser buffers of an exact size and check what it touches."""
import ctypes as c
from functools import partial
import re
import subprocess
import sys

GUARD = 0xD12E_CAFE_D12E_CAFE
LINE = 1 << 63
WORDS = 5  # per node
UNFIT = 12
BASE = 1000
TOKEN = re.compile(rb'\s+|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[0-9][0-9_]*\.[0-9]+|\w+'
                   rb"|->|\.\.|[=!<>]=|<<|>>|&&|\|\||.", re.S)
Words = c.POINTER(c.c_uint64)


def lex(source):
    tokens, line = [], 0
    for match in TOKEN.finditer(source):
        text = match[0]
        if text.isspace() or text.startswith(b"//"):
            line |= b"\n" in text
        else:
            tokens += [match.start() | line * LINE, len(text)]
            line = 0
    return tokens + [len(source) | line * LINE, 0]


def bodies():
    # A name on its own line needs two nodes for one token, the most of any
    # statement. The other lines fill the text buffer or nest their nodes.
    for line, size in ((b"x", 1), (b"x", 500), (b"1.5", 40), (b'"\\n"', 200), (b"a.b(1.5, 2.5)", 90),
                       (b"a . b ( )", 90), (b"x = -y?", 60), (b"a[i] = [1, 2, 3,]", 60), (b"a.b = c", 60),
                       (b"for mut v in xs { v = 1 }", 40), (b"if x {} else if y {} else { return }", 40),
                       (b"g(fn[a, b](mut c) { return a }, mut d)", 40), (b"while f(x) { a = move b }", 40),
                       (b"match x { A, B, C { y } else {} }", 60), (b"match (a.b.c) { }", 60), (b"match(a . b . c)", 60)):
        yield b"{" + b"\n".join([line] * size) + b"}"
    yield b"{}"
    yield b"{ return " + b"(" * 60 + b"x" + b")" * 60 + b" }"
    yield b"{" + b"if x {" * 47 + b"y" + b"}" * 48
    # A failure must leave the buffers in the same bounds.
    for tail in (b"", b"x", b"x y", b"x = ", b"a.b(", b'"\\n" + "\\q"', b"1.5 + 1__0", b"for i in f() {}",
                 b"fn[](){ fn[](){} }", b"for mut i in 0..1 {}", b"f() = 1", b"if x {", b"(" * 70, b"match", b"match (",
                 b"match x", b"match x {", b"match x { A.", b"match x { else {} B {} }", b"match x { A {} B {} }"):
        yield b"{ a . b(1.5)\n" + tail


def constants():
    for value in (b"1", b"x", b'"\\n"', b"a . b . c", b"-(1.5 + f(2, 3))", b"-1 * " * 80 + b"2", b"fn[a](b) { return b }",
                  b"}", b"1 2", b"1\n2", b"a . b .", b"(" * 70, b"1 +", b"[1, 2", b"x }"):
        yield value


class Call:
    """One call, with guard words behind every buffer the parser may write."""

    def __init__(self, parse, source, tokens, token=0, node=1, text=0, nodes=None, room=None, registers=8,
                 constant=False):
        left = len(tokens) // 2 - token
        nodes = (node + left * 2) * WORDS if nodes is None else nodes
        start = tokens[token * 2] & ~LINE if token * 2 < len(tokens) else 0
        room = text + len(source) - start if room is None else room
        self.nodes = (c.c_uint64 * (nodes + 8))(*[GUARD] * (nodes + 8))
        self.text = (c.c_ubyte * (room + 8))(*[0xCA] * (room + 8))
        self.state = (c.c_uint64 * (registers + 2))(*[token, node, text, BASE, 0, 0, 0, 0][:registers],
                                                    *[GUARD] * (2 + max(0, registers - 8)))
        # Bytes past the logical end could extend the last token.
        self.root = parse(source + b'x"}', len(source), (c.c_uint64 * len(tokens))(*tokens), len(tokens),
                          self.nodes, nodes, self.text, room, self.state, registers, constant)
        self.used, self.copied, self.problem = (self.state[i] if registers == 8 else 0 for i in (1, 2, 5))
        if list(self.nodes[nodes:]) != [GUARD] * 8 or list(self.text[room:]) != [0xCA] * 8 or \
                list(self.state[registers:]) != [GUARD] * 2:
            raise ValueError(f"the syntax parser wrote past a buffer for {source[:60]!r}")

    def untouched(self):
        return set(self.nodes) == {GUARD} and set(self.text) == {0xCA}


def check(folder, assembly):
    linux = sys.platform == "linux"
    library = folder / "syntax.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", library], check=True)
    parse = getattr(c.CDLL(str(library)), ("vx_user." if linux else "") + "vela_parse_syntax")
    parse.argtypes = (c.c_char_p, c.c_size_t, Words, c.c_size_t, Words, c.c_size_t,
                      c.POINTER(c.c_ubyte), c.c_size_t, Words, c.c_size_t, c.c_uint64)
    parse.restype = c.c_uint64
    calls = trees = 0
    for constant, body in [(False, body) for body in bodies()] + [(True, value) for value in constants()]:
        call = partial(Call, parse, constant=constant)
        tokens = lex(body)
        exact = call(body, tokens)
        large = call(body, tokens, nodes=len(tokens) * 20, room=len(body) * 2)
        size = exact.used * WORDS
        if (exact.root, list(exact.state), exact.nodes[WORDS:size], exact.text[:exact.copied]) != \
                (large.root, list(large.state), large.nodes[WORDS:size], large.text[:large.copied]):
            raise ValueError(f"the buffer size changed the tree of {body[:60]!r}")
        if bool(exact.root) == bool(exact.problem) or exact.problem == UNFIT:
            raise ValueError(f"unclear result for {body[:60]!r}")
        # Every word of a node is written, even over old contents, and node 0
        # and the memory after the last node belong to the caller.
        if GUARD in exact.nodes[WORDS:size] or set(exact.nodes[:WORDS]) != {GUARD} or \
                set(exact.nodes[size:]) != {GUARD} or set(exact.text[exact.copied:]) != {0xCA}:
            raise ValueError(f"wrong extent for {body[:60]!r}")
        trees += exact.root != 0

        # A later body starts behind earlier tokens, nodes and text.
        prefix = b"fn f() "
        moved = lex(prefix + body)
        later = call(prefix + body, moved, token=4, node=9, text=3)
        if (later.used - 9, later.copied - 3, later.problem) != (exact.used - 1, exact.copied, exact.problem) or \
                set(later.nodes[:9 * WORDS]) != {GUARD} or set(later.text[:3]) != {0xCA}:
            raise ValueError(f"wrong result behind another body for {body[:60]!r}")

        # Too little room is refused before anything is written.
        for short in (call(body, tokens, nodes=(1 + len(tokens)) * WORDS - 1),
                      call(body, tokens, room=len(body) - 1),
                      call(body, tokens, nodes=0, room=0),
                      call(body, tokens, node=0),
                      call(body, tokens, node=1 << 62, nodes=len(tokens) * WORDS),
                      call(body, tokens, text=1 << 63, room=len(body)),
                      call(body, tokens, token=len(tokens) // 2, nodes=len(tokens) * 20, room=len(body)),
                      call(body, tokens[:-1], nodes=len(tokens) * 20, room=len(body)),
                      call(body, tokens[:-2], nodes=len(tokens) * 20, room=len(body)),
                      call(body, [len(body) + 1, 1, *tokens], nodes=len(tokens) * 20, room=len(body))):
            if short.root or short.problem != UNFIT or not short.untouched():
                raise ValueError(f"accepted buffers that do not fit {body[:60]!r}")
        if call(body, tokens, registers=7).root:
            raise ValueError("accepted a short register buffer")
        calls += 14
    if not 0 < trees < calls // 14:
        raise ValueError("expected both trees and problems")
    print(f"Syntax parser kept to its buffers in {calls:,} calls")
