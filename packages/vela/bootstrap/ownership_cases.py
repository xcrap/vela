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

    cleanup = getattr(module, prefix + "vela_cleanup")
    cleanup.argtypes = c.POINTER(word), word, word, word, c.c_void_p, word
    cleanup.restype = word
    # Use large IDs to catch a host or bootstrap narrowing a register.
    handles = (word * 257)(*(0 if i % 3 == 0 else (1 << 36) + i for i in range(257)))
    guard = b"\x9b" * 264
    out = c.create_string_buffer(guard, len(guard))
    plan = c.byref(out, 4)
    for n, boundary, capacity in ((257, 1, 256), (4, 5, 4), (32, 1, 30)):
        used = cleanup(handles, n, boundary, 0, plan, capacity)
        if used != (1 << 64) - 1 or out.raw != guard:
            raise ValueError(f"invalid cleanup accepted {n=} {boundary=} {capacity=}")
    for n in (0, 1, 31, 32, 33, 255, 256):
        for boundary, transfer in product(range(n + 1), (0, handles[1], handles[31], handles[254], 2)):
            out.raw = guard
            expected = bytes(i for i in reversed(range(boundary, n)) if not transfer or handles[i] != transfer)
            used = cleanup(handles, n, boundary, transfer, plan, n - boundary)
            if used != len(expected) or out.raw != guard[:4] + expected + guard[4 + used:]:
                raise ValueError(f"wrong cleanup order or overwrite {n=} {boundary=} {transfer=}")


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


def check(folder, seed, rebuilt):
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
