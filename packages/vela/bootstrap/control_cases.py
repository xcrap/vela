"""Probe the Vela loop planner and compare seed/stage lowering and diagnostics."""
import ctypes as c
from itertools import product
import json
import subprocess
import sys


def plans(folder):
    linux = sys.platform == "linux"
    library = folder / "control.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, folder / "front/control.s", "-o", library], check=True)
    stage = c.CDLL(str(library))
    loop = getattr(stage, "vx_user.vela_loop_plan" if linux else "vela_loop_plan")
    loop.argtypes = [c.c_uint64] * 6 + [c.POINTER(c.c_char), c.c_size_t]
    loop.restype = c.c_uint64
    for args in product((False, True), repeat=6):
        zero, dynamic, indexed, terminal, flush, jumps = args
        bound = b"S" if dynamic else b""
        if jumps:
            expected = bound + b"ITBN+<"
        elif terminal:
            expected = bound + b"pITB"
        elif indexed:
            expected = bound + (b"y" if zero else b"") + b"pI" + (b"" if flush else b"v") + b"TB+<"
        else:
            count = (b"wC" if flush else b"rwC") if zero else b"D"
            expected = count + b"auTB-!"
        buf = c.create_string_buffer(10)
        if loop(*args, buf, 9) or buf.raw != bytes(10):
            raise ValueError(f"short buffer accepted for loop {args}")
        n = loop(*args, buf, len(buf))
        if n != len(expected) or buf.value != expected:
            raise ValueError(f"loop {args} got {buf.raw!r}, expected {expected!r}")

    # A source-spanned grouped arm (B, AA) and an empty final arm (A).
    # Make the declaration order differ from the use order.
    word = c.c_uint64
    words = c.POINTER(word)
    match = getattr(stage, "vx_user.vela_match_plan" if linux else "vela_match_plan")
    match.argtypes = [words, c.c_size_t, c.c_char_p, c.c_size_t, word,
                       c.c_char_p, c.c_size_t, words, c.c_size_t,
                       c.POINTER(c.c_uint8), c.c_size_t, words, c.c_size_t]
    match.restype = word
    high = 1 << 32
    tree = (word * 45)(
        0, 0, 0, 0, 0, 5, 0, 0, 0, 2,
        51 + 2 * high, 0, 3, 5, 6,
        52, 0, high, 0, 4, 52, 0, 2 * high + 1, 0, 0,
        48, 0, 0, 0, 0, 51 + high, 0, 7, 8, 0,
        52, 0, high + 3, 0, 0, 48, 0, 0, 0, 0,
    )
    starts = (word * 4)(0, 1, 3, 4)
    seen, plan = (c.c_uint8 * 3)(), (word * 7)(*[99] * 7)
    args = tree, len(tree), b"BAAA", 4, 1, b"AAAB", 4, starts, len(starts), seen, 3, plan
    if match(*args, 6) != 2**64 - 1 or any(seen) or plan[:] != [99] * 7:
        raise ValueError("short match plan buffer was not rejected before writes")
    if match(*args, 7) or plan[:4] != [high + 2, 2, 1, 0] or seen[:] != [1] * 3:
        raise ValueError(f"incorrect Vela dispatch or coverage {plan[:]} {seen[:]}")


LOOPS = """
enum Step { Skip, Add, More }
fn first(low: u64, high: u64) -> u64 {
    for i in low..high { return i }
    return 99
}
fn main() {
    end = 8
    sum = 0
    for i in 1..end {
        end = 0
        data = vector()
        push(mut data, i)
        match Step(i % 3) {
            Skip { continue }
            More, Add {
                if i == 7 { break }
                sum = sum + data[0]
            }
        }
    }
    print(sum)
    for i in 2..6 { sum = sum * 2 }
    print(sum)
    print(first(9, 0))
    print(first(5, 6))
}
"""


def grouped(arms):
    return "enum E { A, AA, B }\nfn main() { match E.AA {\n" + arms + "\n} }\n"


def programs():
    yield "loops", LOOPS, None
    yield "empty", grouped(""), "missing_case"
    yield "missing", grouped("B {}"), "missing_case"
    yield "duplicate", grouped("B {}\nA, AA, B {}"), "duplicate_case"
    yield "unknown", grouped("A {}\nB, AAA {}"), "unknown_case"
    yield "wildcard", grouped("A {}\n_ {}"), "unknown_case"
    yield "else", grouped("B, A, AA {}\nelse {}"), "unreachable"
    yield "bare", grouped("B, AA { print(1) }\nelse {}"), None
    yield "final", grouped("AA {}\nB, A { print(2) }"), None
    yield "imported", "import shades\nfn main() { match shades.pick(1) {\nRed {}\nBlue {}\n} }", None
    cases = [f"V{i}" for i in range(256)]
    arms = "\n".join(f"{case} {{ print({n}) }}" for n, case in enumerate(reversed(cases)))
    yield "wide", "enum E {" + ",".join(cases) + "}\nfn main() { match E.V0 {\n" + arms + "\n} }", None


def check(folder, seed, rebuilt):
    plans(folder)
    (folder / "shades.vel").write_text("enum E { Blue, Red }\nfn pick(i: u64) -> E { return E(i) }")

    def outputs(driver, path):
        target = path.with_suffix(".s")
        result = []
        for args in (["check", path, "--json"], ["asm", path, "-o", target]):
            run = subprocess.run([driver, *args], capture_output=True)
            assembly = target.read_bytes() if args[0] == "asm" and run.returncode == 0 else b""
            result.append((run.returncode, run.stdout, run.stderr, assembly))
        return result

    for count, (name, source, code) in enumerate(programs(), 1):
        path = folder / f"control_{name}.vel"
        path.write_text(source)
        expected = outputs(seed, path)
        if json.loads(expected[0][1]).get("code") != code or any(bool(row[0]) != bool(code) for row in expected):
            raise ValueError(f"expected {code} for {name}, got {expected[0]}")
        if expected != outputs(rebuilt, path):
            raise ValueError(f"changed control lowering for {name}")
    driver = seed if sys.platform == "linux" else rebuilt
    if subprocess.check_output([driver, "run", folder / "control_loops.vel"]) != b"12\n192\n99\n5\n":
        raise ValueError("wrong match or loop exits")
    print(f"Control matched all 64 loop plans and {count} programs with enum dispatch and jumps")
