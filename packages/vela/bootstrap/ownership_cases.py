"""Check the transfer plan in isolation and through both compiler hosts."""
import ctypes as c
from itertools import product
import subprocess
import sys


def plans(folder):
    library = folder / "ownership.dylib"
    linux = sys.platform == "linux"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, folder / "front/ownership.s", "-o", library], check=True)
    name = "vx_user.vela_ownership" if linux else "vela_ownership"
    emit = getattr(c.CDLL(str(library)), name)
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
