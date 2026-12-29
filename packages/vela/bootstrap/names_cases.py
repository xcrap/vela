"""Check call names and the tree validator against readers written here.

The readers below follow links from the function bodies and constants, one
node at a time.
They take the layout from src/tree.rs and the built-in names from src/lower,
so a change on either side fails here first."""
import ctypes as c
from itertools import chain, repeat
from pathlib import Path
import random
import re
import struct
import subprocess
import sys

import expressions

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
ROOT = HERE.parents[2]
KIND = {name: int(n) for name, n in
        re.findall(r"pub const ([A-Z_]+): u64 = (\d+);", (SRC / "tree.rs").read_text())}
NAME = {n: name for name, n in KIND.items()}
MUTABLE, SIDE, MAX = 1 << 24, 1 << 63, (1 << 64) - 1
PUBLIC = {"net", "scan", "json", "hex"}  # packages an HTTP module can import
OPERATORS = {"UNARY": "! ~ - ?".split(),
             "BINARY": "|| && == != < > <= >= | ^ & << >> + - * / %".split()}

# What words a and b hold: t is text, l a link and a period is neither.
WORDS = {"NUM": "..", "FLOAT": "..", "BOOL": "..", "STR": "t.", "VAR": "t.", "ARRAY": ".l",
         "CLOSURE": "ll", "INDEX": "tl", "LEN": "t.", "FIELD": "tt", "CALL": "tl", "UNARY": ".l",
         "BINARY": "ll", "BINDING": "t.", "ASSIGN": "tl", "MOVE": "tt", "SET_INDEX": "tl",
         "SET_FIELD": "tl", "EVAL": ".l", "RETURN": ".l", "RETURN_MOVE": "t.", "IF": ".l",
         "WHILE": ".l", "RANGE": "tl", "EACH": "tl", "BLOCK": ".l", "FIELD_NAME": "t.",
         "SOURCE_NAME": "t.", "CASE": "t.", "MATCH": ".l", "CONSTANT": "tt", "BREAK": "..", "CONTINUE": "..", "ARM": "ll", "CASE_NAME": "t."}
# The chain under b. A star repeats a letter as often as the node counts, ? is
# optional.
CHILDREN = {"ARRAY": "E*", "CALL": "E*", "BLOCK": "S*", "INDEX": "E", "UNARY": "E", "BINARY": "E",
            "CLOSURE": "B", "ASSIGN": "E", "SET_INDEX": "EE", "SET_FIELD": "EF", "EVAL": "E",
            "RETURN": "E?", "IF": "EBB?", "WHILE": "EB", "RANGE": "EEB", "EACH": "BO", "MATCH": "EA*", "ARM": "B"}
FITS = {"E": [name for name, n in KIND.items() if n < KIND["BINDING"] or name == "CASE"],
        "S": [name for name, n in KIND.items() if KIND["ASSIGN"] <= n < KIND["BLOCK"]],
        "B": ["BLOCK"], "F": ["FIELD_NAME"], "O": ["SOURCE_NAME"], "N": ["BINDING"],
        "A": ["ARM"], "C": ["CASE_NAME"]}
RESERVED, UNKNOWN, LINK, TEXT, TWICE, MISPLACED, LENGTH = range(1, 8)


def builtins():
    lower, table = ((SRC / name).read_text() for name in ("lower.rs", "lower/builtins.rs"))
    lower = lower[lower.index("pub fn is_builtin("):]
    table = table[table.index("fn signature("):table.index("_ => return None")]
    names = re.findall(r'"([^"]+)"', lower[:lower.index("\n}\n")])
    names += re.findall(r'^\s*"([^"]+)" => \(', table, re.M)
    if len(names) < 60 or len(names) != len(set(names)):
        raise ValueError("cannot read the built-in names")
    return {name for name in names if "." not in name}


class Tree:
    def __init__(self, source=b"", decoded=b"", words=None, bodies=()):
        self.source, self.decoded, self.bodies = source, bytearray(decoded), list(bodies)
        self.words = [0] * 5 if words is None else list(words)

    def copy(self):
        return Tree(self.source, self.decoded, self.words, self.bodies)

    def __len__(self):
        return len(self.words) // 5

    def push(self, kind, pos=0, a=0, b=0, extra=0, marks=0):
        self.words += [KIND[kind] | marks | extra << 32, pos, a, b, 0]
        return len(self) - 1

    def link(self, nodes):
        for left, right in zip(nodes, nodes[1:]):
            self.words[left * 5 + 4] = right
        return nodes[0] if nodes else 0

    def intern(self, text):
        self.decoded += text
        return len(self.decoded) - len(text) | len(text) << 32 | SIDE

    def kind(self, node):
        return NAME.get(self.words[node * 5] & 255)

    def text(self, reference):
        start, size = reference & 0xffffffff, reference >> 32 & 0x7fffffff
        return bytes((self.decoded if reference & SIDE else self.source)[start:start + size])


def calls(tree, node):
    """Visit calls in the order the original recursive loader did."""
    while node:
        tag, _, a, b, after = tree.words[node * 5:node * 5 + 5]
        kind = NAME[tag & 255]
        if kind == "CALL":
            yield node
        if kind == "BINARY":
            yield from calls(tree, a)
        if kind in CHILDREN:
            yield from calls(tree, b)
        node = after


def resolve(tree, bodies, prefix, imports, reserved):
    """Return the names that change and the first unknown call, or 0."""
    changes = {}
    for node in (node for body in bodies for node in calls(tree, body)):
        name = tree.text(tree.words[node * 5 + 2])
        module, dot, _ = name.decode().partition(".")
        if not dot:
            before = b"" if module in reserved else prefix
        elif module in imports:
            before = b"http." if prefix.startswith(b"http.") and module not in PUBLIC else b""
        else:
            return changes, node
        if before:
            changes[node] = before + name
    return changes, 0


class Bad(Exception):
    pass


def inspect(tree):
    """Return 0 and the number of nodes reached, or the first problem."""
    if len(tree.words) % 5:
        return MAX, 0
    cuts = {}
    for side, text in ((0, tree.source), (SIDE, tree.decoded)):
        # Offsets between code points, where a reference may start or end.
        cuts[side], at = {0}, 0
        for char in bytes(text).decode():
            at += len(char.encode())
            cuts[side].add(at)
    if any(tree.words[:5]):
        return RESERVED, 0
    for node in range(1, len(tree)):
        tag, _, a, b, after = tree.words[node * 5:node * 5 + 5]
        kind = NAME.get(tag & 255)
        operator = struct.pack("<H", tag >> 8 & 0xffff).rstrip(b"\0").decode("latin1")
        if kind is None or operator not in OPERATORS.get(kind, [operator]):
            return UNKNOWN, node
        for role, word in zip(WORDS[kind] + "l", (a, b, after)):
            if role == "l" and word >= len(tree):
                return LINK, node
            start = word & 0xffffffff
            if role == "t" and not {start, start + (word >> 32 & 0x7fffffff)} <= cuts[word & SIDE]:
                return TEXT, node

    reached = set()

    def take(parent, first, least, slots):
        found = []
        while first:
            slot = next(slots, None)
            if slot is None:
                raise Bad(LENGTH, parent)
            if first in reached:
                raise Bad(TWICE, first)
            if tree.kind(first) not in FITS[slot]:
                raise Bad(MISPLACED, first)
            reached.add(first)
            found.append(first)
            first = tree.words[first * 5 + 4]
        if len(found) < least:
            raise Bad(LENGTH, parent)
        return found

    def children(node):
        tag, _, a, b, _ = tree.words[node * 5:node * 5 + 5]
        kind, extra = NAME[tag & 255], tag >> 32
        found = []
        if kind == "CLOSURE":
            found = take(node, a, extra, repeat("N"))
        if kind == "BINARY":
            found = take(node, a, 1, iter("E"))
        if kind == "ARM":
            found = take(node, a, extra, repeat("C", extra))
        shape = CHILDREN.get(kind, "")
        if shape.endswith("*"):
            return take(node, b, len(shape) - 2 + extra, chain(shape[:-2], repeat(shape[-2], extra)))
        slots = shape.rstrip("?")
        return found + take(node, b, len(slots) - shape.endswith("?"), iter(slots)) if slots else []

    try:
        for body in filter(None, tree.bodies):
            first = body & ~SIDE  # marks a constant
            if first >= len(tree):
                raise Bad(LINK, first)
            pending = take(first, first, 1, iter("E" if body & SIDE else "B"))
            while pending:
                pending.extend(reversed(children(pending.pop())))
    except Bad as problem:
        return problem.args
    return 0, len(reached)


TEXTS = "a mut São ⚓ geo.sum print text http.get net.write tls.open json.parse sum hex len".split()


def grow(rng, functions):
    """Append random functions, children first, like the parsers. Return each
    body with the run of nodes that belongs to its function. Some are constants."""
    tree, runs = Tree(" ".join(TEXTS).encode()), []
    clock = rng.randrange(1 << 20)

    def text():
        name = rng.choice(TEXTS).encode()
        if rng.randrange(3) == 0:
            return tree.intern(name)
        return tree.source.index(name) | len(name) << 32

    def node(slot, depth):
        nonlocal clock
        clock += rng.randrange(1, 9)
        pos = clock
        kinds = FITS[slot] + ["CALL"] * 5 * (slot == "E")
        if depth > 5:
            kinds = [kind for kind in kinds if kind not in CHILDREN] or kinds
        kind = rng.choice(kinds)
        a, b = (text() if role == "t" else 0 for role in WORDS[kind])
        shape, extra, marks = CHILDREN.get(kind, ""), 0, 0
        if kind in ("NUM", "FLOAT", "BOOL"):
            a = rng.getrandbits(64)
        elif kind in OPERATORS:
            marks = int.from_bytes(rng.choice(OPERATORS[kind]).encode(), "little") << 8
            a = node("E", depth + 1) if kind == "BINARY" else 0
        elif kind == "CLOSURE":
            bindings = [node("N", depth) for _ in range(rng.randrange(4))]
            a, extra = tree.link(bindings), rng.randrange(len(bindings) + 1)
        elif kind == "ARM":
            extra = rng.randrange(4)
            a = tree.link([node("C", depth) for _ in range(extra)])
        elif shape.endswith("*"):
            extra = rng.randrange(4) if depth < 6 else 0
            shape = shape[:-2] + shape[-2] * extra
        elif shape.endswith("?"):
            shape = shape[:rng.choice((-1, -2))]
        if shape:
            nodes = [node(child, depth + 1) for child in shape]
            for child in nodes:
                tree.words[child * 5] |= rng.choice((0, MUTABLE)) if kind == "CALL" else 0
            b = tree.link(nodes)
        return tree.push(kind, pos, a, b, extra, marks)

    for _ in range(functions):
        first = len(tree)
        # An external declaration has no body and no nodes.
        shape = rng.choice("BBBBE ")
        body = 0 if shape == " " else node(shape, 0) | SIDE * (shape == "E")
        runs.append((body, first, len(tree)))
    tree.bodies = [body for body, _, _ in runs]
    return tree, runs


def reorder(tree, runs, arrange):
    """Store the nodes of each function in another order."""
    place = list(range(len(tree)))
    for _, first, end in runs:
        ids = place[first:end]
        arrange(ids)
        place[first:end] = ids
    moved = tree.copy()
    for node in range(1, len(tree)):
        words = tree.words[node * 5:node * 5 + 5]
        for i, role in enumerate(WORDS[tree.kind(node)] + "l", 2):
            words[i] = place[words[i]] if role == "l" else words[i]
        moved.words[place[node] * 5:place[node] * 5 + 5] = words
    moved.bodies = [place[body & ~SIDE] | body & SIDE for body in tree.bodies]
    return moved, [(body, first, end) for body, (_, first, end) in zip(moved.bodies, runs)]


class Pair(c.Structure):
    _fields_ = [("first", c.c_uint64), ("second", c.c_uint64)]


class Native:
    """Call the assembled module with a guard on each side of its output."""
    def __init__(self, folder, assembly):
        library = folder / "names.dylib"
        linux = sys.platform == "linux"
        flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
        subprocess.run(["cc", *flags, assembly, "-o", library], check=True)
        loaded = c.CDLL(str(library))
        prefix = "vx_user." if linux else ""
        self.names = getattr(loaded, prefix + "vela_call_names")
        self.tree = getattr(loaded, prefix + "vela_tree_check")
        self.names.argtypes = (c.c_void_p, c.c_size_t) * 6
        self.tree.argtypes = (c.c_void_p, c.c_size_t) * 5
        self.names.restype = self.tree.restype = Pair

    def call(self, function, inputs, capacity):
        data = [(c.c_uint64 * len(item))(*item) if isinstance(item, list)
                else (c.c_char * len(item)).from_buffer_copy(item) for item in inputs]
        before = [bytes(item) for item in data]
        guard = 0xfdfdfdfdfdfdfdfd
        out = (c.c_uint64 * (capacity + 2))(*[guard] * (capacity + 2))
        slices = [part for item in data for part in (item, len(item))]
        result = function(*slices, c.byref(out, 8), capacity)
        if out[0] != guard or out[capacity + 1] != guard or [bytes(item) for item in data] != before:
            raise ValueError("a tree reader wrote outside its output")
        return result.first, result.second, out[1:capacity + 1]

    def rename(self, tree, prefix, imports, first=0, end=None):
        nodes = tree.words[first * 5:len(tree.words) if end is None else end * 5]
        packed = "".join(name + "." for name in imports).encode()
        return self.call(self.names, (nodes, tree.source, tree.decoded, prefix, packed), len(nodes) // 5)

    def check(self, tree):
        return self.call(self.tree, (tree.words, tree.source, tree.decoded, tree.bodies), len(tree))[:2]


PREFIXES = (b"", b"geo.", b"http.", b"http.tls.", b"http", b"https.", b"ahttp.x.")
MODULES = ("net", "scan", "json", "hex", "geo", "http", "tls", "ge", "geom", "eo", "h")


def match(native, tree, run, prefix, imports, reserved):
    body, first, end = run
    want, unknown = resolve(tree, [body & ~SIDE], prefix, imports, reserved)
    count, failed, plan = native.rename(tree, prefix, imports, first, end)
    if failed != (unknown and unknown - first + 1):
        raise ValueError(f"first unknown call {failed + first - 1}, expected {unknown}")
    if unknown:
        return 0
    got = {}
    for change in plan[:count]:
        node = first + (change >> 2)
        got[node] = {1: prefix, 2: b"http."}[change & 3] + tree.text(tree.words[node * 5 + 2])
    if got != want or len(got) != count:
        raise ValueError(f"call names differ under {prefix}, {imports}: {got} for {want}")
    return count


def named(names, positions=None):
    """One call per name in the body of a single function."""
    tree = Tree("São".encode())
    ids = []
    for i, name in enumerate(names):
        pos = positions[i] if positions else i
        ids.append(tree.push("EVAL", pos, 0, tree.push("CALL", pos, tree.intern(name.encode()))))
    tree.bodies = [tree.push("BLOCK", 0, 0, tree.link(ids), len(ids))]
    return tree, (tree.bodies[0], 1, len(tree))


def spellings(native, reserved):
    """Every built-in name and its neighbours, plain and as a member."""
    near = {"", "_", "main", "Socket", "Reactor", "Result", "net", "http", "São", "x" * 300}
    for name in reserved:
        near |= {name, name[:-1], name[1:], name + "s", name.upper(), name.capitalize(),
                 name[:-1] + "~", chr(ord(name[0]) ^ 1) + name[1:]}
    near = sorted(near)
    count = 0
    for prefix in PREFIXES:
        for names in (near, [f"geo.{name}" for name in near], ["geo.a.b", "geo..b", "geo."]):
            match(native, *named(names), prefix, ("ge", "geom", "geo"), reserved)
            count += len(names)
        for module in (*MODULES, "", "netx", "ne", "Net", "jso", "hexa"):
            for imports in ((), (module,) if module else (), MODULES, MODULES[::-1]):
                match(native, *named(["sum", f"{module}.f", "print"]), prefix, imports, reserved)
                count += 3
    # The earliest position wins in any storage order, ties by index.
    for places in ((3, 1, 2), (1, 2, 3), (3, 2, 1), (2, 2, 9), (MAX, MAX - 1, MAX)):
        tree, _ = named(["a.x", "b.x", "c.x"], places)
        if native.rename(tree, b"", ())[:2] != (0, places.index(min(places)) * 2 + 2):
            raise ValueError(f"wrong first call at positions {places}")
    return count


def refusals(native):
    """Unusable requests must not return an answer that could be mistaken."""
    tree, _ = named(["sum", "geo.sum"])
    nodes, text = tree.words, tree.decoded
    for words, imports, capacity in ((nodes[:-1], b"geo.", 6), (nodes[:4], b"", 1), (nodes, b"geo.", 5),
                                     (nodes, b"geo", 6), (nodes, b"geo.x", 6)):
        if native.call(native.names, (words, tree.source, text, b"m.", imports), capacity)[:2] != (MAX, 0):
            raise ValueError("unusable name request accepted")
    if native.call(native.names, ([], b"", b"", b"m.", b""), 0)[:2] != (0, 0):
        raise ValueError("an empty run has no calls")
    for reference in (1 << 32 | 4, 5, 0xffffffff, 0x7fffffff << 32, SIDE | 11, SIDE | 1 << 32 | 10, MAX):
        broken = tree.copy()
        broken.words[3 * 5 + 2] = reference
        if native.rename(broken, b"m.", ("geo",))[:2] != (MAX, 4):
            raise ValueError(f"text reference {reference:x} left its buffer")
    for capacity in (0, len(tree) - 1):
        if native.call(native.tree, (nodes, tree.source, text, tree.bodies), capacity)[:2] != (MAX, 0):
            raise ValueError("short work buffer accepted")


def damage():
    """Hand-made trees with the problem each one must report."""
    yield "no words", Tree(words=[]), (0, 0)
    yield "no words, external", Tree(words=[], bodies=[0, 0]), (0, 0)
    yield "no words, body", Tree(words=[], bodies=[1]), (LINK, 1)
    yield "reserved node only", Tree(), (0, 0)
    yield "reserved node, external", Tree(bodies=[0]), (0, 0)
    yield "reserved node, body", Tree(bodies=[0, 1]), (LINK, 1)
    for size in (1, 4, 6, 9):
        yield f"{size} words", Tree(words=[0] * size), (MAX, 0)
    for word in range(5):
        yield "reserved node in use", Tree(words=[int(i == word) for i in range(5)]), (RESERVED, 0)

    # f(a, 2), then for x in xs { return -1 } and a node without a parent.
    base = Tree("f a x xs São".encode())
    one, two = base.push("VAR", 2, 2 | 1 << 32), base.push("NUM", 5, 2)
    call = base.push("CALL", 0, 1 << 32, base.link([one, two]), 2)
    first = base.push("EVAL", 0, 0, call)
    value = base.push("NUM", 30, 1)
    minus = base.push("UNARY", 29, 0, value, marks=ord("-") << 8)
    leave = base.push("RETURN", 22, 0, minus)
    inner = base.push("BLOCK", 20, 0, leave, 1)
    array = base.push("SOURCE_NAME", 17, 6 | 2 << 32)
    loop = base.push("EACH", 10, 4 | 1 << 32, base.link([inner, array]))
    body = base.push("BLOCK", 0, 0, base.link([first, loop]), 2)
    spare = base.push("NUM")
    base.bodies = [0, body]
    size, wide = len(base), 1 << 32

    def change(node, word, value, want, bodies=None):
        tree = base.copy()
        tree.words[node * 5 + word] = value
        tree.bodies = bodies or base.bodies
        return f"word {word} of {base.kind(node)} set to {value:#x}, bodies {tree.bodies}", tree, want

    yield "sound", base, (0, body)
    for kind in (0, 16, 31, 47, 53, 255):
        yield change(spare, 0, kind, (UNKNOWN, spare))
    for operator in (b"\0\0", b"+\0", b"!=", b"\0-", b"--"):
        yield change(minus, 0, KIND["UNARY"] | int.from_bytes(operator, "little") << 8, (UNKNOWN, minus))
    for operator in (b"\0\0", b"!\0", b"=\0", b"?\0", b"++", b"<>", b"=<", b"\0="):
        yield change(spare, 0, KIND["BINARY"] | int.from_bytes(operator, "little") << 8, (UNKNOWN, spare))
    for link in (size, size + 1, wide, wide + one, MAX):
        yield change(call, 3, link, (LINK, call))
        yield change(one, 4, link, (LINK, one))
        yield change(spare, 4, link, (LINK, spare))
        yield change(one, 1, 0, (LINK, link & ~SIDE), [body, link])
    # The source ends in São, with the two bytes of its second letter at 10.
    for reference in (14, 12 | 2 << 32, 9 | 2 << 32, 11 | 1 << 32, 11, 0x7fffffff << 32, MAX - SIDE,
                      SIDE | 1, SIDE | 1 << 32, MAX):
        yield change(call, 2, reference, (TEXT, call))
        yield change(array, 2, reference, (TEXT, array))
    for reference in (13, 0, SIDE, 10 | 2 << 32, 9 | 4 << 32):
        yield change(call, 2, reference, (0, body))
    yield change(one, 4, one, (TWICE, one))
    yield change(two, 4, one, (LENGTH, call))
    yield change(call, 3, call, (TWICE, call))
    yield change(minus, 3, minus, (TWICE, minus))
    yield change(minus, 3, two, (TWICE, two))
    yield change(inner, 3, loop, (TWICE, loop))
    yield change(one, 1, 0, (TWICE, body), [body, body])
    yield change(one, 1, 0, (LENGTH, inner), [inner, body])
    yield change(one, 1, 0, (MISPLACED, first), [first])
    yield change(one, 0, KIND["RETURN_MOVE"], (MISPLACED, one))
    yield change(one, 0, KIND["BINDING"], (MISPLACED, one))
    yield change(body, 3, one, (MISPLACED, one))
    yield change(loop, 3, array, (MISPLACED, array))
    yield change(inner, 4, 0, (LENGTH, loop))
    yield change(minus, 3, 0, (LENGTH, minus))
    yield change(leave, 3, 0, (0, body - 2))
    yield change(value, 4, spare, (LENGTH, minus))
    yield change(body, 4, spare, (LENGTH, body))
    yield change(leave, 4, leave, (LENGTH, inner))
    for extra in (0, 1, 3, wide - 1):
        yield change(call, 0, KIND["CALL"] | extra << 32, (LENGTH, call))
        yield change(body, 0, KIND["BLOCK"] | extra << 32, (LENGTH, body))

    # A closure with two bindings. No more than those can be captures.
    for captures in (0, 1, 2, 3, wide - 1):
        base = Tree(b"ab")
        left, right = base.push("BINDING", 0, 1 << 32), base.push("BINDING", 0, 1 | 1 << 32)
        empty = base.push("BLOCK")
        closure = base.push("CLOSURE", 0, base.link([left, right]), empty, captures)
        base.bodies = [base.push("BLOCK", 0, 0, base.push("EVAL", 0, 0, closure), 1)]
        if captures > 2:
            yield f"{captures} captures", base, (LENGTH, closure)
            continue
        yield f"{captures} captures", base, (0, len(base) - 1)
        yield change(right, 4, left, (TWICE, left))
        yield change(closure, 3, 0, (LENGTH, closure))
        yield change(closure, 3, left, (TWICE, left))
        yield change(closure, 2, empty, (MISPLACED, empty))
        yield change(left, 0, KIND["VAR"], (MISPLACED, left))


    # match x { A, B {} else {} } after a bound constant, then const y = E.A
    base = Tree(b"x A B E.A")
    text = base.push("CONSTANT", 0, 1 << 32, 2 | 1 << 32)
    subject = base.push("VAR", 0, 1 << 32)
    a, b = base.push("CASE_NAME", 0, 2 | 1 << 32), base.push("CASE_NAME", 0, 4 | 1 << 32)
    blocks = [base.push("BLOCK"), base.push("BLOCK")]
    named = base.push("ARM", 0, base.link([a, b]), blocks[0], 2)
    rest = base.push("ARM", 0, 0, blocks[1])
    choose = base.push("MATCH", 0, 0, base.link([subject, named, rest]), 2)
    body = base.push("BLOCK", 0, 0, base.link([text, choose]), 2)
    case = base.push("CASE", 0, 6 | 1 << 32, 7)
    base.bodies = [body, SIDE | case]
    size = len(base)

    yield "sound match", base, (0, size - 1)
    for count, want in ((0, (LENGTH, choose)), (1, (LENGTH, choose)), (3, (LENGTH, choose))):
        yield change(choose, 0, KIND["MATCH"] | count << 32, want)
        yield change(named, 0, KIND["ARM"] | count << 32, (LENGTH, named))
    yield change(rest, 0, KIND["ARM"] | 1 << 32, (LENGTH, rest))
    yield change(rest, 2, size, (LINK, rest))
    yield change(rest, 2, b, (LENGTH, rest))
    yield change(rest, 3, 0, (LENGTH, rest))
    yield change(rest, 3, case, (MISPLACED, case))
    yield change(named, 2, subject, (TWICE, subject))
    yield change(named, 2, case, (MISPLACED, case))
    yield change(named, 2, b, (LENGTH, named))
    yield change(choose, 3, 0, (LENGTH, choose))
    yield change(choose, 3, named, (MISPLACED, named))
    yield change(subject, 4, blocks[1], (MISPLACED, blocks[1]))
    yield change(subject, 0, KIND["CASE"], (0, size - 1))
    yield change(text, 3, 10, (TEXT, text))
    yield change(text, 2, SIDE | 1, (TEXT, text))
    yield change(case, 2, 9 | 1 << 32, (TEXT, case))
    yield change(case, 3, MAX, (0, size - 1))
    yield change(a, 2, MAX, (TEXT, a))
    yield change(case, 0, KIND["ASSIGN"], (MISPLACED, case))
    yield change(case, 0, KIND["CASE_NAME"], (MISPLACED, case))
    yield change(case, 4, subject, (LENGTH, case))
    for root, want in ((SIDE, (LENGTH, 0)), (SIDE | size, (LINK, size)), (MAX, (LINK, MAX - SIDE)),
                       (SIDE | body, (TWICE, body)), (case, (MISPLACED, case))):
        yield change(a, 1, 0, want, [body, root])
    yield change(a, 1, 0, (MISPLACED, body), [SIDE | body])


def large(native):
    """Lists and nesting far past the parser's limits stay bounded."""
    count = 60_000
    wide, deep = Tree(), Tree()
    nodes = [wide.push("RETURN") for _ in range(count)]
    wide.bodies = [wide.push("BLOCK", 0, 0, wide.link(nodes), count)]
    top = deep.push("NUM")
    for _ in range(count):
        top = deep.push("UNARY", 0, 0, top, marks=ord("~") << 8)
    deep.bodies = [deep.push("BLOCK", 0, 0, deep.push("EVAL", 0, 0, top), 1)]
    # Then close each into a ring, through a sibling and through an operand.
    for tree, word, target in ((wide, 4, 3), (deep, 3, 9)):
        if native.check(tree) != (0, len(tree) - 1):
            raise ValueError("a long tree was refused")
        tree.words[5 * 5 + word] = target
        if native.check(tree) != (TWICE, target):
            raise ValueError("a long cycle was missed")


def mutate(rng, tree):
    """Damage up to three words, mostly with values that look plausible."""
    broken, size = tree.copy(), len(tree)
    for _ in range(rng.randrange(1, 4)):
        at = rng.randrange(5 if size > 1 and rng.randrange(20) else 0, len(tree.words))
        old = broken.words[at]
        broken.words[at] = rng.choice((
            0, size, MAX, rng.getrandbits(64), old ^ 1 << rng.randrange(64), old ^ rng.randrange(256),
            (old + (1 << 32)) & MAX, (old - (1 << 32)) & MAX, tree.words[at % 5 + 5 * rng.randrange(size)],
            rng.randrange(size), rng.randrange(size), rng.randrange(size)))
    if rng.randrange(8) == 0:
        broken.bodies.append(rng.choice((rng.randrange(size + 2), rng.getrandbits(64))))
    return broken


def generated(native, reserved):
    rng = random.Random(82)
    names, found = 0, [0] * 8
    for i in range(1500):
        tree, runs = grow(rng, rng.randrange(1, 5))
        arrange = (None, list.reverse, rng.shuffle)[i % 3]
        if arrange:
            tree, runs = reorder(tree, runs, arrange)
        for _ in range(3):
            prefix = rng.choice(PREFIXES)
            imports = rng.sample(MODULES, rng.choice((0, 3, 9, len(MODULES))))
            for run in runs:
                names += match(native, tree, run, prefix, imports, reserved)
        for broken in (tree, *(mutate(rng, tree) for _ in range(12))):
            want, got = inspect(broken), native.check(broken)
            if want != got or (broken is tree and want != (0, len(tree) - 1)):
                raise ValueError(f"found {got}, expected {want} in {broken.words}, {broken.bodies}")
            found[want[0]] += 1
    if not names or 0 in found:
        raise ValueError(f"the generated trees missed a problem: {found}")
    return names, sum(found[1:]), found[0]


# Compile the Rust bridge with either parser. Dump every tree on both sides
# of the call, so that its result can be checked by the readers above.
PROBE = r"""
#![allow(dead_code)]
mod ast;
mod names_stage;
mod parse;
use std::io::{self, Write};

fn put(out: &mut Vec<u8>, words: &[u64], text: &str) {
    out.extend((words.len() as u64).to_le_bytes());
    out.extend(words.iter().flat_map(|word| word.to_le_bytes()));
    out.extend((text.len() as u64).to_le_bytes());
    out.extend(text.as_bytes());
}

fn main() {
    let input = io::read_to_string(io::stdin()).unwrap();
    let mut out = Vec::new();
    for program in input.split_terminator('\u{1}') {
        let [prefix, imports, source] =
            program.splitn(3, '\u{2}').collect::<Vec<_>>().try_into().unwrap();
        let imports: Vec<String> = imports.split_terminator('.').map(String::from).collect();
        let Ok(mut unit) = parse::unit(&source.into(), 173) else {
            put(&mut out, &[], "rejected");
            continue;
        };
        let values = unit.consts.iter().map(|c| u64::from(c.value) | 1 << 63);
        let bodies: Vec<u64> = unit.funcs.iter().map(|f| f.body.into()).chain(values).collect();
        put(&mut out, &bodies, "");
        put(&mut out, &unit.tree.words, &unit.tree.text);
        let reached = names_stage::check_tree(&unit.tree, unit.funcs.iter().map(|f| f.body), unit.consts.iter().map(|c| c.value))
            .expect("a sound tree") as u64;
        let unknown = names_stage::qualify_calls(&mut unit.tree, prefix, &imports).unwrap().into();
        put(&mut out, &[reached, unknown], "");
        put(&mut out, &unit.tree.words, &unit.tree.text);
    }
    io::stdout().write_all(&out).unwrap();
}
"""


def programs():
    """Every source file as a dependency and, with an import lost, as entry."""
    rng = random.Random(173)
    for folder in ("packages", "examples", "apps", "bench"):
        for path in sorted((ROOT / folder).rglob("*.vel")):
            source = path.read_bytes()
            imports = [name.decode() for name in re.findall(rb"^import (\w+)", source, re.M)]
            yield b"http.tls." if "vela-http" in path.parts else b"geo.", imports, source
            if imports:
                lost = rng.choice(imports)
                yield b"", [name for name in imports if name != lost], source


def fragments():
    """The short grammar cases, valid or not. They nest calls in every place."""
    rng = random.Random(174)
    for source in expressions.sources():
        if "(" in source and len(source) < 1000:
            modules = sorted(set(re.findall(r"(\w+)\s*\.\s*\w+\s*\(", source)))
            yield b"http.", modules, source.encode()
            if len(modules) > 1:
                yield b"", rng.sample(modules, len(modules) - 1), source.encode()


def bridge(folder, objects, rows, reserved, stage):
    home = folder / ("names-stage" if stage else "names-seed")
    home.mkdir()
    for name in ("ast.rs", "tree.rs", "names_stage.rs", "parse.rs", "parse"):
        (home / name).symlink_to(SRC / name)
    (home / "main.rs").write_text(PROBE)
    args = ["--cfg", "vela_bootstrap"] if stage else []
    for obj in objects:
        args += ["-C", f"link-arg={obj}"]
    subprocess.run(["rustc", "--edition=2021", home / "main.rs", "-o", home / "probe", *args], check=True)
    data = b"".join(b"\2".join((prefix, "".join(name + "." for name in imports).encode(), source)) + b"\1"
                    for prefix, imports, source in rows)
    dump = subprocess.run([home / "probe"], input=data, stdout=subprocess.PIPE, check=True).stdout
    at = 0

    def read():
        nonlocal at
        count, = struct.unpack_from("<Q", dump, at)
        words = struct.unpack_from(f"<{count}Q", dump, at + 8)
        at += 8 + 8 * count
        size, = struct.unpack_from("<Q", dump, at)
        at += 8 + size
        return words, dump[at - size:at]

    renamed = unknown = nodes = parsed = copied = 0
    for prefix, imports, source in rows:
        bodies, note = read()
        if note:
            continue
        parsed += 1
        words, decoded = read()
        (reached, failed), _ = read()
        tree, after = Tree(source, decoded, words, bodies), Tree(source, *reversed(read()))
        where = f"{source[:80]!r} with {imports}"
        if inspect(tree) != (0, reached) or reached != len(tree) - 1:
            raise ValueError(f"{reached} of {len(tree) - 1} nodes, expected {inspect(tree)} in {where}")
        # Declarations follow each other, whatever they are.
        roots = sorted((body & ~SIDE for body in bodies if body), key=lambda root: tree.words[root * 5 + 1])
        changes, first = resolve(tree, roots, prefix, imports, reserved)
        if failed != first:
            raise ValueError(f"unknown module at node {failed}, expected {first} in {where}")
        for node, name in () if first else changes.items():
            if after.text(after.words[node * 5 + 2]) != name:
                raise ValueError(f"call at node {node} is not {name} in {where}")
            after.words[node * 5 + 2] = tree.words[node * 5 + 2]
            renamed += 1
        if after.words != tree.words or not after.decoded.startswith(decoded):
            raise ValueError(f"naming calls changed another node in {where}")
        # A file can call one function millions of times, so store a name once.
        copies = {tree.text(tree.words[node * 5 + 2]): name for node, name in changes.items()}
        stored = 0 if first else sum(map(len, copies.values()))
        if len(after.decoded) - len(decoded) != stored:
            raise ValueError(f"{len(after.decoded) - len(decoded)} bytes of names, expected {stored} in {where}")
        copied += len(decoded)
        unknown += first != 0
        nodes += reached
    if at != len(dump) or not renamed or not unknown:
        raise ValueError("incomplete comparison of parsed programs")
    return parsed, nodes, renamed, unknown, copied


def check(folder, objects):
    native = Native(folder, folder / "front/names.s")
    reserved = builtins()
    count = spellings(native, reserved)
    refusals(native)
    for cases, (label, tree, want) in enumerate(damage(), 1):
        for got in (inspect(tree), native.check(tree)):
            if got != want:
                raise ValueError(f"{label}: found {got}, expected {want}")
    large(native)
    names, damaged, sound = generated(native, reserved)
    print(f"Call names matched {count:,} spellings and {names:,} changes in generated trees")
    print(f"Tree checks matched {cases} written cases, {damaged:,} damaged trees and {sound:,} sound ones")
    scan = folder / "names-scan.o"
    flags = ["-x", "assembler-with-cpp", "-D_vela_scan_word=vela_scan_word",
             "-D_vela_scan_trivia=vela_scan_trivia"] if sys.platform == "linux" else []
    subprocess.run(["cc", *flags, "-c", SRC / "scan.s", "-o", scan], check=True)
    seed = [scan, *(obj for obj in objects if obj.stem == "names")]
    rows = [*programs(), *fragments()]
    before = bridge(folder, seed, rows, reserved, stage=False)
    after = bridge(folder, objects, rows, reserved, stage=True)
    if before != after:
        raise ValueError(f"the parsers gave different trees or names: {before}, {after}")
    print("Both parsers gave {:,} sound trees with {:,} nodes, {:,} renamed calls, {:,} unknown modules "
          "and {:,} bytes of text".format(*before))
