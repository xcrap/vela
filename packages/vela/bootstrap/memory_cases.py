"""Check ARM64 memory emission, scratch usage and the physical home ABI."""
import ctypes as c
from itertools import product
import subprocess
import sys

from immediate_cases import MASK, expected as literal

ZERO = ("#", 0)
CAPACITY = 400


def cases():
    regs = [("x", r) for r in (8, 10, 15, 19, 28)] + [("d", 16), ("d", 31)]
    homes = regs + [("s", n) for n in (0, 8, 16, 9992, 10000, 32760)]
    constants = [("#", n) for n in (0, 1, 4095, 4096, 65535, 65536, 0xFFFFEEEEFFFFABCD, MASK)]
    inputs = homes + constants
    for op in ("b", "w", "B", "W"):
        for base, index, value in product(inputs, inputs, homes if op.islower() else inputs):
            yield op, base, index, value
    for base, dest in product(inputs, homes):
        yield "L", base, ZERO, dest
    for offset, dest in product(constants, homes):
        yield "A", offset, ZERO, dest
    for base, size in product(inputs, [*range(73), 4096, 65536, 0x1234FFFFEEEEDDDD]):
        yield "Z", base, ("#", size), ZERO


def expected(op, base, index, data):
    text = []

    def read(arg, scratch):
        kind, value = arg
        if kind == "x":
            return value
        if kind == "s":
            text.append(f"    ldr x{scratch}, [sp, #{value}]\n")
        elif kind == "d":
            text.append(f"    fmov x{scratch}, d{value}\n")
        else:
            text.append(literal(scratch, value).decode())
        return scratch

    kind, n = data
    dst = n if kind == "x" else 16
    write = op in ("B", "W")
    word = op in ("w", "W")
    if op == "A":
        off = base[1]
        rhs = f"#{off}" if off <= 4095 else f"x{read(base, 0)}"
        text.append(f"    add x{dst}, sp, {rhs}\n")
    else:
        x = read(base, 0)
        if op == "L":
            text.append(f"    ldur x{dst}, [x{x}, #-8]\n")
        elif op == "Z":
            size = index[1]
            if size > 64 or size % 8:
                if x:
                    text.append(f"    mov x0, x{x}\n")
                read(index, 1)
                text.append("    bl _bzero\n")
            else:
                for i in range(size // 16):
                    text.append(f"    stp xzr, xzr, [x{x}, #{i * 16}]\n")
                if size % 16:
                    text.append(f"    str xzr, [x{x}, #{size - 8}]\n")
            return "".join(text).encode()
        else:
            if word and index[0] == "#" and index[1] < 4096:
                offset = f"#{8 * index[1]}"
            else:
                offset = f"x{read(index, 1)}" + (", lsl #3" if word else "")
            name = ("str" if write else "ldr") + ("" if word else "b")
            if word and kind == "d":
                reg = f"d{n}"
            else:
                reg = ("x" if word else "w") + str(read(data, 2) if write else dst)
            text.append(f"    {name} {reg}, [x{x}, {offset}]\n")
    if not write:
        if kind == "s":
            text.append(f"    str x16, [sp, #{n}]\n")
        if kind == "d" and not word:
            text.append(f"    fmov d{n}, x16\n")
    return "".join(text).encode()


def check(folder, assembly):
    linux = sys.platform == "linux"
    lib = folder / "memory.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_arm_memory" if linux else "vela_arm_memory"
    emit = getattr(c.CDLL(str(lib)), name)
    emit.argtypes = [c.c_uint64] * 5 + [c.c_void_p, c.c_size_t]
    emit.restype = c.c_uint64
    guard = b"\xcc" * 8
    empty = guard + b"\xfe" * CAPACITY + guard
    buf = c.create_string_buffer(empty, len(empty))
    out = c.byref(buf, len(guard))
    invalid = [
        ("w", "x#d", 8, 0, 16, 399), ("W", "###", 0, 0, 0, 0),
        ("?", "x#x", 8, 0, 8), ("w", "x#x!", 8, 0, 8), ("B", "x#?", 8, 0, 0),
        ("w", "x#x", 7, 0, 8), ("W", "x#x", 8, 0, 18), ("A", "##d", 0, 0, 32),
        ("b", "xxs", 8, 19, 32768), ("W", "s#x", 7, 0, 8), ("B", "xdx", 8, 15, 8),
        ("w", "x##", 8, 1, 0), ("L", "x#x", 8, 1, 9), ("A", "x#x", 8, 0, 9),
        ("Z", "xx#", 8, 8, 0), ("Z", "x##", 8, 0, 1),
    ]
    for op, tags, base, index, data, *capacity in invalid:
        kinds = int.from_bytes(tags.encode(), "little")
        n = emit(ord(op), kinds, base, index, data, out, *(capacity or [CAPACITY]))
        if n != MASK or buf.raw != empty:
            raise ValueError(f"invalid memory operation {op} {tags} accepted or wrote output")
    for count, (op, base, index, data) in enumerate(cases(), 1):
        wanted = expected(op, base, index, data)
        kinds = int.from_bytes((base[0] + index[0] + data[0]).encode(), "little")
        buf.raw = empty
        n = emit(ord(op), kinds, base[1], index[1], data[1], out, CAPACITY)
        if n != len(wanted) or buf.raw != guard + wanted + empty[len(guard) + n:]:
            raise ValueError(f"wrong memory operation or overwrite for {op} {base} {index} {data}")
    print(f"ARM64 memory emission matched {count:,} cases and {len(invalid)} invalid inputs")
