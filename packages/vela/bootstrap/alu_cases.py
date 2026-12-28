"""Cross-check the Vela ARM64 immediate-form policy against the seed rules."""
import ctypes as c
import random
import subprocess
import sys

MASK = (1 << 64) - 1
ADD, SUB, MUL, UDIV, SDIV, UREM, SREM, SHL, SHR, ASHR, AND, OR, XOR = range(1, 14)


def pow2(k):
    return k != 0 and k & (k - 1) == 0


def tz(k):
    return (k & -k).bit_length() - 1


def seed(op, k):
    """Mirror of seed_form in src/arm/alu_stage.rs: (kind, a, b)."""
    if op in (ADD, SUB) and k <= 4095:
        return 1, k, 0
    if op in (SHL, SHR, ASHR):
        return 3, k & 63, 0
    if op in (ADD, SUB) and k < 1 << 24 and k & 4095 == 0:
        return 2, k >> 12, 0
    if op == UREM and k == 1:
        return 4, 0, 0
    if op == UREM and pow2(k):
        return 5, k - 1, 0
    if op == UDIV and pow2(k):
        return 6, tz(k), 0
    if op == MUL and pow2(k):
        return 7, tz(k), 0
    if op == MUL and k >= 3 and pow2(k - 1):
        return 8, tz(k - 1), 0
    if op == XOR and k == MASK:
        return 9, 0, 0
    if op in (AND, OR, XOR) and k != 0 and (pow2((k + 1) & MASK) or pow2(k)):
        return 10, k, 0
    if op in (SDIV, SREM) and pow2(k) and 1 < k <= MASK >> 1:
        return 11, tz(k), k - 1 if k <= 4096 else 0
    return 0, 0, 0


def values():
    yield from range(0, 70)
    for bit in range(64):
        for d in (-2, -1, 0, 1, 2):
            yield (1 << bit) + d & MASK
    for k in (4095, 4096, 4097, 8192, (1 << 24) - 4096, 1 << 24, (1 << 24) + 4096,
              MASK, MASK - 1, 1 << 63, (1 << 63) - 1, (1 << 63) + 1):
        yield k
    rng = random.Random(2077)
    for _ in range(4000):
        yield rng.getrandbits(rng.randrange(1, 65))


def check(folder, assembly):
    linux = sys.platform == "linux"
    lib = folder / "alu.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_arm_alu" if linux else "vela_arm_alu"
    plan = getattr(c.CDLL(str(lib)), name)
    plan.argtypes = c.c_uint64, c.c_uint64, c.c_void_p, c.c_size_t
    plan.restype = c.c_uint64
    guard = (c.c_uint64 * 4)(0xfeed, 0, 0, 0xbeef)
    # A short buffer is rejected without a write.
    if plan(MUL, 8, c.byref(guard, 8), 1) or guard[1] != 0:
        raise ValueError("short output accepted")
    count = 0
    for op in range(1, 14):
        for k in values():
            guard[1] = guard[2] = 0x5555
            kind = plan(op, k, c.byref(guard, 8), 2)
            got = (kind, guard[1], guard[2])
            want = seed(op, k)
            if kind == 0:
                want = (0, 0, 0) if want[0] == 0 else want
                guard[1] = guard[2] = 0
            if got != want and not (kind == 0 and want[0] == 0):
                raise ValueError(f"op {op} k {k:#x}: Vela {got}, seed {want}")
            if guard[0] != 0xfeed or guard[3] != 0xbeef:
                raise ValueError("ALU plan wrote outside its buffer")
            count += 1
    print(f"ARM64 immediate form selection matched the seed in {count:,} cases")
