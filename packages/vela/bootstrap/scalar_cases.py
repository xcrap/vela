"""Compare the actual ARM64 instruction writers on the same synthetic IR."""
import ctypes as c
from pathlib import Path
import subprocess
import sys

PROBE = Path(__file__).with_name("scalar_probe.rs")
MASK = (1 << 64) - 1


def check(folder, front):
    def evaluate(name, *args):
        path = folder / name
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path])

    expected = evaluate("seed-scalar")
    objects = ("arithmetic", "floating", "conditions", "memory", "frames", "registers", "immediates",
               "liveness", "integers", "data", "schedule", "peepholes")
    actual = evaluate("stage-scalar", "--cfg", "vela_bootstrap",
                      *(f"-Clink-arg={front / (name + '.o')}" for name in objects))
    for op in (b"msub ", b"umulh ", b"asr ", b"csinc ", b"madd ", b"cbnz ", b"b.lt ",
               b"fmov x", b"str x16, [sp", b"b Ltrap", b"b 1f", b"fcmp d", b", mi\n", b", ls\n",
               b"fmadd d", b"fdiv d", b"fsqrt d", b"cnt v0", b"scvtf d", b"ucvtf d", b"fcvtzs x", b"fcvtzu x",
               b"ldur q", b"stur q", b"dup v0.2d", b"fmul v", b"faddp d"):
        if op not in expected:
            raise ValueError(f"scalar probe missed {op!r}")
    if actual != expected:
        for i, (seed, stage) in enumerate(zip(expected.splitlines(), actual.splitlines()), 1):
            if seed != stage:
                raise ValueError(f"scalar line {i}: seed {seed!r}, stage {stage!r}")
        raise ValueError("incomplete scalar assembly")
    invalid_inputs(folder, front)
    lines = expected.count(b"\n")
    print(f"ARM64 scalar emission matched {lines:,} lines of seed assembly")


def invalid_inputs(folder, front):
    linux = sys.platform == "linux"

    def emitter(module, name, args):
        lib = folder / (module + ".dylib")
        if not lib.exists():
            flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
            subprocess.run(["cc", *flags, front / (module + ".s"), "-o", lib], check=True)
        fn = getattr(c.CDLL(str(lib)), ("vx_user." if linux else "") + "vela_arm_" + name)
        fn.argtypes = [*args, c.c_void_p, c.c_size_t]
        fn.restype = c.c_uint64
        return fn

    arithmetic = emitter("arithmetic", "arithmetic", [c.c_uint64] * 6)
    floating = emitter("floating", "floating", [c.c_uint64] * 5)
    select = emitter("conditions", "select", [c.c_uint64] * 6)
    branch = emitter("conditions", "branch", [c.c_uint64] * 3 + [c.c_char_p, c.c_size_t])

    def tags(t):
        return int.from_bytes(t, "little")

    empty = b"\xcd" * 592
    buf = c.create_string_buffer(empty, len(empty))
    out = c.byref(buf, 8)
    for fn, args, capacity in (
        (arithmetic, (0, tags(b"x##s"), 8, 1, 0, 0), 511),
        (arithmetic, (4, tags(b"x##s"), 8, 0, 0, 0), 512),
        (arithmetic, (13, tags(b"x##s"), 8, 1, 0, 0), 512),
        (floating, (3, tags(b"##s"), MASK, MASK, 0), 399),
        (floating, (19, tags(b"ddd"), 16, 17, 18), 400),
        (floating, (2, tags(b"dd#"), 16, 17, 0), 400),
        (floating, (2, tags(b"ddd"), 15, 17, 18), 400),
        (floating, (ord("Q"), tags(b"d#d"), 16, 1, 17), 400),
        (floating, (ord("L"), tags(b"x#v"), 8, 33, 2), 400),
        (floating, (ord("W"), tags(b"x#v"), 8, 8192, 2), 400),
        (floating, (ord("l"), tags(b"v#v"), 2, 0, 1), 400),
        (floating, (3, tags(b"vvv"), 2, 3, 4), 400),
        (arithmetic, (0, tags(b"x##s"), 18, 1, 0, 0), 512),
        (arithmetic, (0, tags(b"x###"), 8, 1, 0, 0), 512),
        (select, (tags(b"x###s\x0dS"), 8, 0, 0, 0, 0), 575),
        (select, (tags(b"x###s\x0d?"), 8, 0, 0, 0, 0), 576),
        (select, (tags(b"x###s\x0dS"), 8, 0, 0, 0, 7), 576),
        (select, (tags(b"x###s\x17S"), 8, 0, 0, 0, 0), 576),
        (branch, (tags(b"x#\x0d"), 8, 0, b"L", 1), 255),
        (branch, (tags(b"x#\x0d"), 8, 0, b"L" * 43, 43), 256),
        (branch, (tags(b"x#\x0d\x02"), 8, 0, b"L", 1), 256),
        (branch, (tags(b"x#\x0c"), 8, 0, b"L", 1), 256),
    ):
        if fn(*args, out, capacity) != MASK or buf.raw != empty:
            raise ValueError(f"bad operation wrote output or succeeded: {fn.__name__} {args}")
