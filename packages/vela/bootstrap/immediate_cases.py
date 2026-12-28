"""Cross-check the bounded AArch64 immediate writer against the seed syntax."""
import ctypes as c
import random
import subprocess
import sys

MASK = (1 << 64) - 1


def expected(reg, value):
    if value <= 65535:
        return f"    mov x{reg}, #{value}\n".encode()
    if MASK ^ value <= 65535:
        return f"    movn x{reg}, #{MASK ^ value}\n".encode()
    lines = []
    for shift in range(0, 64, 16):
        part = (value >> shift) & 65535
        if part:
            op = "movk" if lines else "movz"
            lines.append(f"    {op} x{reg}, #{part}, lsl #{shift}\n")
    return "".join(lines).encode()


def cases():
    # Exhaust every possible half-word, including decimal width boundaries.
    for value in range(65536):
        yield value % 31, value
    for reg in range(31):
        for lane in range(4):
            for part in (1, 9, 10, 99, 100, 999, 1000, 9999, 10000, 65535):
                yield reg, part << (16 * lane)
                yield reg, MASK ^ (part << (16 * lane))
    rng = random.Random(1837)
    for _ in range(1024):
        yield rng.randrange(31), rng.getrandbits(64)


def check(folder, assembly):
    linux = sys.platform == "linux"
    lib = folder / "immediates.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_arm_literal" if linux else "vela_arm_literal"
    emit = getattr(c.CDLL(str(lib)), name)
    emit.argtypes = c.c_uint64, c.c_uint64, c.c_void_p, c.c_size_t
    emit.restype = c.c_size_t
    guard = b"\xfd" * 8
    empty = guard + b"\xee" * 120 + guard
    buf = c.create_string_buffer(empty, len(empty))
    out = c.byref(buf, 8)
    for reg, capacity in ((31, 120), (MASK, 120), (0, 0), (30, 119)):
        if emit(reg, 0xabcd12345678ffff, out, capacity) or buf.raw != empty:
            raise ValueError(f"invalid register or capacity accepted: {reg}, {capacity}")
    for count, (reg, value) in enumerate(cases(), 1):
        wanted = expected(reg, value)
        buf.raw = empty
        length = emit(reg, value, out, 120)
        if length != len(wanted) or buf.raw != guard + wanted + empty[8 + length:]:
            raise ValueError(f"wrong move sequence or overwrite for x{reg}, {value:#x}")
    print(f"ARM64 immediate emission passed {count:,} comparisons and four rejected inputs")
