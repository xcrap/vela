"""Check the transfer plan in isolation and through both compiler hosts."""
import ctypes as c
import json
from itertools import product
import subprocess
import sys


def lifetimes(module, prefix):
    word = c.c_uint64
    move = getattr(module, prefix + "vela_can_move")
    move.argtypes, move.restype = [word] * 4, word
    loan = getattr(module, prefix + "vela_iteration")
    loan.argtypes, loan.restype = [word] * 3, word
    for kind, writable, level, block in product("BVSRDHNAT?", range(2), range(3), range(3)):
        allowed = writable and level != 0 and block == level and kind in "BVSRDHNA"
        if move(ord(kind), writable, level, block) != allowed:
            raise ValueError(f"move changed {kind=} {writable=} {level=} {block=}")

    # Each pair gives the shared and exclusive decisions for a read-only
    # source first and then for a writable binding.
    loans = {"B": ("Sb", "SX"), "V": ("Sv", "SX"), "S": ("Sv", "Ss"), "T": ("St", "St")}
    for kind, writable, write in product("BVSRDHNAT?", range(2), range(2)):
        expected = loans.get(kind, ("xx", "xx"))[writable][write]
        if loan(ord(kind), writable, write) != ord(expected):
            raise ValueError(f"loop loan changed {kind=} {writable=} {write=}")

    cleanup = getattr(module, prefix + "vela_cleanup_calls")
    cleanup.argtypes = c.POINTER(word), word, word, word, c.c_void_p, word
    cleanup.restype = word
    calls = {
        "T": (0, b"vx_release"), "F": (0, b"free"), "D": (0, b"vx_dict_free"),
        "N": (0, b"vx_net_free"), "A": (0, b"vx_net_reactor_free"),
        "H": (0, b"vx_word_free"), "U": (1, b"vx_vector_drop"),
        "V": (8, b"vx_vector_drop"), "S": (0, b"vx_strings_free"), "R": (0, b"vx_rows_free")
    }
    # Keep a non-buffer and a heap register on the same handle. Only
    # the heap may escape. Also test IDs with the same low 32 bits.
    kinds = list(calls) * 26
    handles = [(1 << 36) + i // 2 for i in range(len(kinds))]
    owners = (word * (2 * len(kinds)))(*(v for k, h in zip(kinds, handles) for v in (ord(k), h)))
    width = 24
    guard = b"\x9b" * (width * 256 + 8)
    out = c.create_string_buffer(guard, len(guard))
    plan = c.byref(out, 4)
    for words, boundary, capacity in ((514, 1, 256*width), (8, 5, 4*width),
                                      (64, 1, 31*width - 1), (7, 0, 4*width)):
        used = cleanup(owners, words, boundary, 0, plan, capacity)
        if used != (1 << 64) - 1 or out.raw != guard:
            raise ValueError(f"invalid cleanup accepted {words=} {boundary=} {capacity=}")
    for n in (0, 1, 31, 32, 33, 255, 256):
        for boundary, transfer in product(range(n + 1), (0, handles[1], handles[31], handles[251], 15)):
            out.raw = guard
            expected = bytearray(guard)
            count = 0
            for i in reversed(range(boundary, n)):
                if kinds[i] == "F" and handles[i] == transfer:
                    continue
                stride, symbol = calls[kinds[i]]
                at = 4 + width * count
                expected[at:at+3] = bytes([i, stride, len(symbol)])
                expected[at+3:at+3+len(symbol)] = symbol
                count += 1
            used = cleanup(owners, 2*n, boundary, transfer, plan, width*(n - boundary))
            if used != count or out.raw != expected:
                raise ValueError(f"wrong cleanup call or overwrite {n=} {boundary=} {transfer=}")
    owners[0] = ord("?")
    if cleanup(owners, 4, 0, 0, plan, 2*width) != (1 << 64) - 1:
        raise ValueError("unrecognized cleanup kind accepted")


def plans(folder):
    library = folder / "ownership.dylib"
    linux = sys.platform == "linux"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, folder / "front/ownership.s", "-o", library], check=True)
    prefix = "vx_user." if linux else ""
    module = c.CDLL(str(library))
    lifetimes(module, prefix)
    emit = getattr(module, prefix + "vela_ownership")
    emit.argtypes = c.c_char_p, c.c_size_t, c.c_uint64, c.c_void_p, c.c_size_t
    emit.restype = c.c_size_t
    empty = b"\xfd" * 70
    buffer = c.create_string_buffer(empty, len(empty))
    out = c.byref(buffer, 8)
    for width, mode, capacity in ((0, "R", 54), (10, "N", 54), (9, "N", 53), (1, "?", 6)):
        used = emit(b"\1" * width, width, ord(mode), out, capacity)
        if used != (1 << 64) - 1 or buffer.raw != empty:
            raise ValueError(f"invalid ownership request accepted: {width}, {mode}, {capacity}")

    count = 0
    for width in range(1, 10):
        for managed, mode, temporary, same in product(range(1 << width), "NRK", (0, 0x155, 0x1ff), (0, 4)):
            fields = bytearray(width)
            acquire, replace = bytearray(), bytearray()
            for i in range(width):
                fields[i] = same
                if managed & (1 << i):
                    take = temporary & (1 << i)
                    fields[i] |= 3 if take else 1
                    acquire.extend((ord("T" if take else "+"), i))
                    replace.extend((ord("D" if mode == "N" else "-"), i))
                if not same:
                    replace.extend((ord("="), i))
            expected = acquire if mode == "K" else acquire + replace
            buffer.raw = empty
            used = emit(bytes(fields), width, ord(mode), out, 6 * width)
            if used != len(expected) or buffer.raw != empty[:8] + expected + empty[8 + used:]:
                raise ValueError(f"wrong transfer order or overwrite: {mode} {fields!r}")
            count += 1
    return count


# The ninth word is the error reference. Pass the same allocation through
# multiple fields, swap the fields, overwrite a result, and propagate failure.
PROGRAM = """
struct Item {
    left: string, right: string, raw: Blob, spare: Blob,
    a: u64, b: bool, c: string, d: string
}
fn makeItem(n: u64) -> Result<Item> {
    if n == 0 { return failure("missing" + text(n)) }
    data = [n, 0, 255]
    raw = freeze(data)
    label = "row" + text(n)
    return success(Item(label, text(n), raw, raw, n, true, label, label))
}
fn swap(n: u64) -> Result<Item> {
    item = makeItem(n)?
    item = item
    item = Item(item.right, item.left, item.spare, item.raw, n, false, item.d, item.c)
    item.left = item.left
    return success(item)
}
fn main() {
    result = swap(7)
    copy = result
    result = result
    result = swap(0)
    print(result.error)
    item = copy?
    print(item.raw == item.spare)
    names = stringVector()
    push(mut names, item.right)
    push(mut names, item.left + item.c)
    names[0] = names[0]
    names[0] = pop(mut names)
    print(names[0])
    print(item.d)
}
"""


# Release every kind of resource on both paths through '?'. The prefix
# contains more than a window of dynamic text temporaries on the error edge.
MIXED = """
import net
fn read(n: u64) -> Result {
    if n == 0 { return failure("bad" + text(n)) }
    return success("ok" + text(n))
}
fn trial(n: u64) -> Result {
    raw = heap(2)
    raw[0] = n
    row = vectors(2)
    numbers = vector()
    push(mut numbers, n)
    swapRow(mut row[1], mut numbers)
    data = byteVector()
    push(mut data, raw[0])
    names = stringVector()
    push(mut names, "name" + text(n))
    ids = dict()
    ids[names[0]] = n
    words = wordMap()
    words[n] = data[0]
    listener = net.socket()
    queue = net.reactor()
    title = names[0] + text(words[n])
    result = """ + 'text(n) + ' * 20 + """read(n)?
    if title != "" && contains("ok" + text(n), text(n)) {
        return success(result + title)
    }
    return failure("unexpected")
}
fn main() {
    a = trial(0)
    print(a.error)
    print(trial(1)?)
}
"""


def check_mixed(folder, seed, rebuilt):
    path = folder / "mixed.vel"
    path.write_text(MIXED)
    outputs = [subprocess.check_output([driver, "asm", path]) for driver in (seed, rebuilt)]
    if outputs[0] != outputs[1]:
        raise ValueError("propagation cleanup changed generated assembly")
    driver = seed if sys.platform == "linux" else rebuilt
    expected = b"bad0\n" + b"1" * 20 + b"ok1name11\n"
    if subprocess.check_output([driver, "run", path]) != expected:
        raise ValueError("wrong values across propagation cleanup")
    print("Cleanup matched all owner kinds on both propagation edges")


def check(folder, seed, rebuilt):
    check_mixed(folder, seed, rebuilt)
    check_scopes(folder, seed, rebuilt)
    check_views(folder, seed, rebuilt)
    count = plans(folder)
    source = folder / "transfer.vel"
    source.write_text(PROGRAM)

    def assembly(driver):
        out = source.with_suffix(".s")
        subprocess.run([driver, "asm", source, "-o", out], check=True)
        return out.read_bytes()

    if assembly(seed) != assembly(rebuilt):
        raise ValueError("ownership transfer changed generated assembly")
    # The Linux candidate lives too deep in staging to find the runtime.
    # Run the identical assembly via its installed seed on that host.
    driver = seed if sys.platform == "linux" else rebuilt
    if subprocess.check_output([driver, "run", source]) != b"missing0\ntrue\n7row7\nrow7\n":
        raise ValueError("wrong values after ownership transfers")
    print(f"Ownership matched {count:,} plans, four rejections and a native aliasing program")

# More than two cleanup windows. The two return edges keep different
# buffers, and loop exits must release only the iteration's local storage.
EDGES = """
fn choose(which: u64) -> u8[] {
    first = heap(1)
    first[0] = 4
    for i in 0..3 {
        bits = [i]
        shadow = move bits
        names = stringVector()
        push(mut names, text(shadow[0]))
        if i == 0 { continue }
        first[0] = first[0] + names.len
        if i == 1 { break }
    }
""" + "".join(f"    scratch{i} = heap(1)\n" for i in range(65)) + """
    last = heap(1)
    last[0] = 9
    if which == 0 { return move first }
    return move last
}
fn main() {
    for k in 0..2 {
        a = choose(k)
        for x in a {
            for y in a { print(x + y) }
        }
        for mut x in a { x = x + 1 }
        b = move a
        print(b[0])
    }
}
"""

BAD = [
    ("mut a: u8[]", "b = move a", "move_scope"),
    ("mut a: vector", "b = move a", "move_scope"),
    ("", "a = heap(1)\nif true { b = move a }", "move_scope"),
    ("", "a = [1]\nfor i in 0..2 { b = move a }", "move_scope"),
    ("", "a = array(1)\nfor x in a { b = move a }", "move_scope"),
    ("", "a = vector()\nfor mut x in a { b = move a }", "borrow_conflict"),
    ("", "a = vector()\nb = move a\nc = move a", "use_after_move"),
    ("", "a = vector()\nfor x in a { for mut y in a {} }", "read_only"),
    ("", "a = 3\nfor x in a {}", "not_buffer"),
    ("", "a = heap(3)\nb = move a\nprint(a.len)", "use_after_move"),
    ("", "a = vectors(2)\nif true { b = move a }", "move_scope"),
    ("", 'a = "x"\nfor mut x in a {}', "read_only"),
    ("", "a = stringVector()\nfor mut x in a {}", "read_only"),
    ("a: stringVector", "for mut x in a {}", "read_only"),
    ("a: u8[]", "for mut x in a {}", "read_only"),
    ("", "a = heap(2)\nfor a in a {}\nb = move a\nc = a", "shadow"),
    ("", "a = array(1)\nif true { b = a }\nc = a", "buffer_copy"),
]


def check_scopes(folder, seed, rebuilt):
    path = folder / "scopes.vel"
    path.write_text(EDGES)
    outputs = [subprocess.check_output([driver, "asm", path]) for driver in (seed, rebuilt)]
    if outputs[0] != outputs[1]:
        raise ValueError("block cleanup changed generated assembly")
    driver = seed if sys.platform == "linux" else rebuilt
    if subprocess.check_output([driver, "run", path]) != b"10\n6\n18\n10\n":
        raise ValueError("wrong values across cleanup windows")
    for args, body, code in BAD:
        path.write_text(f"fn trial({args}) {{\n{body}\n}}\nfn main() {{}}\n")
        errors = []
        for driver in (seed, rebuilt):
            result = subprocess.run([driver, "check", path, "--json"], capture_output=True)
            if result.returncode != 1 or json.loads(result.stdout)["code"] != code:
                raise ValueError(f"{body} expected {code}, got {result.stdout} {result.stderr}")
            errors.append(result.stdout)
        if errors[0] != errors[1]:
            raise ValueError(f"move or loop diagnostic changed for {body}")
    print(f"Scope cleanup matched nested returns, loop exits and {len(BAD)} rejected programs")


def check_views(folder, seed, rebuilt):
    """Match view loan selection, range checks and the first diagnostic."""
    source = folder / "byte_view.vel"
    preamble = """
struct Packet { body: Blob, n: u64 }
fn size(x: u8[]) -> u64 { return x.len }
fn pair(x: u8[], mut y: u8[]) { y[0] = x[0] }
fn alter(mut x: u8[]) {}
fn main() {
    a = [1, 2, 3]
    b = freeze(a)
    p = Packet(b, 3)
"""
    source.write_text(preamble + """
    print(size(view(a, 3, 0)))
    print(size(view(b, 0, 3)))
    print(size(view(p.body, 1, 2)))
    for x in a { print(size(view(a, x, 0))) }
}
""")
    outputs = [subprocess.check_output([driver, "asm", source]) for driver in (seed, rebuilt)]
    if outputs[0] != outputs[1]:
        raise ValueError("byte loan changed generated assembly")
    driver = seed if sys.platform == "linux" else rebuilt
    if subprocess.check_output([driver, "run", source]) != b"0\n3\n2\n0\n0\n0\n":
        raise ValueError("wrong lengths after byte loans")
    cases = {
        "alter(mut view(missing))": "read_only",
        "print(size(view(missing, 1)))": "arity",
        "print(size(view(missing, 0, 1)))": "unknown_name",
        "print(size(view(p.body, false, 1)))": "type_mismatch",
        "print(size(view(p.n, false, 1)))": "buffer_argument",
        "print(size(view(p.nope, 0, 1)))": "unknown_field",
        "print(size(view([3], 0, 1)))": "buffer_argument",
        "print(size(view(freeze(a), 0, 1)))": "buffer_argument",
        "v = byteVector()\nprint(size(view(v, 0, 1)))": "not_buffer",
        'v = "abc"\nprint(size(view(v, 0, 1)))': "not_buffer",
        "v = floats(3)\nprint(size(view(v, 0, 1)))": "type_mismatch",
        "v = array(3)\nprint(size(view(v, 0, 1)))": "type_mismatch",
        "v = move a\nprint(size(view(a, 0, 1)))": "use_after_move",
        "for mut v in a { print(size(view(a, 0, 1))) }": "borrow_conflict",
        "pair(view(a, 1, 2), mut a)": "borrow_conflict",
        "print(size(view(a, 3, 1)))": "invalid_constant",
        "print(size(view(a, 4, 18446744073709551615)))": "invalid_constant",
    }
    for i in range(3):
        args = ["a", "a", "a"]
        args[i] = "mut a"
        cases[f"print(size(view({', '.join(args)})))"] = "arity"
    for body, code in cases.items():
        source.write_text(preamble + body + "\n}\n")
        errors = []
        for driver in (seed, rebuilt):
            result = subprocess.run([driver, "check", source, "--json"], capture_output=True)
            if result.returncode != 1 or json.loads(result.stdout)["code"] != code:
                raise ValueError(f"{body} expected {code}, got {result.stdout} {result.stderr}")
            errors.append(result.stdout)
        if errors[0] != errors[1]:
            raise ValueError(f"byte view diagnostic changed for {body}")
    print(f"Byte views matched shared loans, native lengths and {len(cases)} rejected programs")
