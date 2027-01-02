"""Put an operand that may trap beside every operator and into every kind of
statement, and require the device to notice whenever the program traps.

    python3 -B packages/vela/bootstrap/gpu/operand_test.py
    OPERANDS=all python3 -B packages/vela/bootstrap/gpu/operand_test.py

What an operand contributes may be known without it, as in x >> 60 for a byte
or x & 0. Leaving it out would lose its trap and with it a wrong result would
go unnoticed. The CPU decides in each case whether the program traps.
"""
from concurrent.futures import ThreadPoolExecutor
import os
import random
import re
import subprocess
import unittest

from metal import needs_device
from shader_test import BOUNDS, DIVIDE, RANGE, TOP, Program

SIZE = 9
# The exit status of a program that stops at a trap.
TRAPPED = 70
# An operand is fine if at[i] is less than 9 and traps if it is 9.
OPERANDS = {
    "u64": [("data[at[i]]", BOUNDS), ("b[at[i]]", BOUNDS), ("(100 / (at[i] ^ 9))", DIVIDE), ("(data[i % 9] % (at[i] ^ 9))", DIVIDE), ("divided(at[i])", DIVIDE)],
    "i64": [("i64(data[at[i]])", BOUNDS), ("(i64(t) / i64(at[i] ^ 9))", DIVIDE)],
    "u32": [("w[at[i]]", BOUNDS), ("u32(at[i] * 500000000)", RANGE), ("(u32(7) % (u32(9) ^ u32(at[i])))", DIVIDE)],
    "f32": [("x[at[i]]", BOUNDS)],
}
BOOLS = [("(data[at[i]] > 3)", BOUNDS), ("(w[at[i]] == u32(3))", BOUNDS), ("(x[at[i]] < f32(0.5))", BOUNDS), ("(100 / (at[i] ^ 9) > 3)", DIVIDE), ("(u32(at[i] * 500000000) != u32(3))", RANGE)]
LITERALS = ["1", "2", "31", "32", "33", "60", "63", "64", "4294967295"]
COMPARE = ["==", "!=", "<", "<=", ">", ">="]
FUNCTIONS = """
fn divided(a: u64) -> u64 { return 100 / (a ^ 9) }
fn second(a: u64, c: u64) -> u64 { return c }
fn either(a: bool, c: u64) -> u64 {
    if a { return c }
    return c
}
"""


def expressions():
    """Each operator with the operand on either side, as type, text and code."""
    for t, operands in OPERANDS.items():
        for e, code in operands:
            if t == "f32":
                for op in "+-*/":
                    yield t, f"({e} {op} f32(0.5))", code
                    yield t, f"(f32(0.0) {op} {e})", code
                yield from ((t, form.replace("E", e), code) for form in ("E", "(-E)", "sqrt(E)", "f32(f64(E))", "f32FromBits(f32Bits(E))"))
                yield "u64", f"u64(f64({e}))", code
                yield "i64", f"i64(f64({e}))", code
                yield "u32", f"f32Bits({e})", code
                continue
            wrap = (lambda n: n) if t == "u64" else (lambda n: f"{t}({n})")
            for op in ("+", "-", "*", "/", "%", "&", "|", "^", "<<", ">>"):
                shift = op in ("<<", ">>")
                for n in ["0"] * (op not in "/%") + LITERALS:
                    yield t, f"({e} {op} {n if shift else wrap(n)})", code
                    if not shift or t == "u64":
                        # The operand divides, so it must not be zero itself.
                        yield t, f"({wrap(n)} {op} {f'({e} | {wrap(1)})' if op in '/%' else e})", code
            yield from ((t, form.replace("E", e), code) for form in [f"(~E)", f"(E - E)", f"(E ^ E)"] + ["(-E)"] * (t == "i64"))
            if t == "u64":
                yield from ((t, form.replace("E", e), code) for form in ("popcount(E)", "second(E, 3)", "second(3, E)", "u64(u32(E & 255))", "u64(i64(E))"))
                yield "f32", f"f32(f64({e}))", code


def statements():
    """Every line to run for one i, with the code of its trap."""
    for t, e, code in expressions():
        whole = f"u64(f32Bits({e}))" if t == "f32" else e if t == "u64" else f"u64({e})"
        other = "f32(0.5)" if t == "f32" else {"u64": "40", "i64": "i64(40)", "u32": "u32(40)"}[t]
        yield from ((line, code) for line in (
            f"out[i] = {whole}", f"out[i] = {whole} & 255", f"out[i] = {whole} & 0", f"out[i] = {whole} * 0", f"out[i] = {whole} >> 60",
            f"out[i] = ({whole} << 36) & 4294967295", f"v = {e}\n out[i] = 3", f"v = ({whole} & 255) >> 20\n out[i] = v * v",
            f"if {e} {COMPARE[len(e) % 6]} {other} {{ out[i] = 1 }} else {{ out[i] = 2 }}"))
    for t, operands in OPERANDS.items():
        other = {"u64": "40", "i64": "i64(40)", "u32": "u32(40)", "f32": "f32(0.5)"}[t]
        for e, code in operands:
            for op in COMPARE:
                for test in (f"{e} {op} {other}", f"{other} {op} {e}"):
                    yield f"if {test} {{ out[i] = 1 }} else {{ out[i] = 2 }}", code
                    yield f"hit = {test}\n out[i] = 3", code
                    yield f"if {test} {{ v = 3 }}", code
    for b, code in BOOLS:
        for known in ("i < 1000", "i > 1000"):
            for test in (f"{known} && {b}", f"{known} || {b}", f"{b} && {known}", f"{b} || {known}", f"!({known} && {b})", f"!({known} || {b})",
                         f"({known} && {b}) || {known}", f"({known} || {b}) && {known}", f"{known} && ({b} || {known})"):
                yield f"if {test} {{ out[i] = 1 }} else {{ out[i] = 2 }}", code
                yield f"if {test} {{ out[i] = 1 }}", code
                yield f"hit = {test}\n out[i] = 3", code
                yield f"out[i] = either({test}, 5)", code
                yield f"v = 0\n while v < 2 && ({test}) {{ v = v + 1 }}\n out[i] = v", code
            yield f"if {known} {{ hit = {b} }}\n out[i] = 3", code
            yield f"if {known} {{ out[i] = 1 }} else if {b} {{ out[i] = 2 }}", code
            yield f"if {known} {{ out[i] = 1 }} else if {b} {{ out[i] = 2 }} else {{ out[i] = 4 }}", code
        yield f"if {b} {{ continue }}\n out[i] = 3", code
        yield f"out[i] = 3\n if {b} {{ continue }}\n out[i] = 4", code
        yield f"hit = {b}", code
        yield f"hit = !{b}\n out[i] = 3", code
        yield f"v = 0\n while {b} && v < 3 {{ v = v + 1 }}\n out[i] = 3", code
        yield f"v = 0\n while v < 0 && {b} {{ v = v + 1 }}\n out[i] = 3", code
        yield f"for j in 0..3 {{ if {b} {{ break }} }}\n out[i] = 3", code
        yield f"for j in 0..3 {{ if {b} {{ continue }}\n out[i] = j }}", code
    for e, code in OPERANDS["u64"]:
        yield from ((line.replace("E", e), code) for line in (
            "out[i + (E & 0)] = 3", "out[i + E * 0] = 3", "out[i + (E >> 60) * 0] = E", "out[E * 0 + i] = out[i] + 1",
            "out[i] = data[E % 9]", "out[i] = b[E % 9] >> 8", "z[i] = E & 255", "z[i] = E >> 60", "z[i + (E & 0)] = 3",
            "v = 3\n v = E\n v = 4\n out[i] = v", "out[i] = 3\n v = E", "out[i] = 3\n out[i] = E", "v = E",
            "for j in 0..E & 3 { out[i] = j }", "for j in E & 3..2 { out[i] = j }", "for j in E & 0..0 { out[i] = j }", "for j in 2..E & 1 { out[i] = j }",
            "for j in 0..0 { v = E }\n out[i] = 3", "for j in 0..3 { v = E }\n out[i] = 3", "for j in 0..3 { if j == 3 { v = E } }\n out[i] = 3",
            "for j in 0..3 { if j == 1 { v = E\n continue } }\n out[i] = 3", "for j in 0..3 { if j == 1 { v = E\n break } }\n out[i] = 3",
            "for j in 0..3 { if j == 2 { v = E\n continue }\n out[i] = j }", "for j in 0..3 { if j == 2 { v = E\n break }\n out[i] = j }",
            "v = E\n for j in 0..2 { out[i] = j }", "v = E\n for j in 0..0 { out[i] = j }", "v = E\n for item in few { out[i] = item }",
            "v = E\n for j in 0..2 { }\n out[i] = 3", "for item in few { v = item + E }\n out[i] = 3", "for item in few { if item == 5 { v = E\n break } }\n out[i] = 3",
            "v = 0\n while v < (E & 3) { v = v + 1 }\n out[i] = 3", "v = E\n while v < 0 { v = v + 1 }\n out[i] = 3",
            "if i < 1000 { v = E } else { v = 1 }\n out[i] = 3", "if i > 1000 { v = E } else { v = 1 }\n out[i] = 3",
            "if i < 1000 { v = 1 } else { v = E }\n out[i] = 3", "if i < 1000 { v = E\n continue }\n out[i] = 3",
            "if i < 1000 { if i < 2000 { v = E } }\n out[i] = 3", "for j in 0..2 { for h in 0..2 { if h > j { v = E } } }\n out[i] = 3",
            "for j in 0..2 { for h in 0..0 { v = E } }\n out[i] = 3"))
    yield "z[i] = at[i] * 31", RANGE
    yield "z[i] = at[i] * 31\n out[i] = 3", RANGE


# The compiler takes no source above 2 MiB.
MANY = 2000
BRANCHES = 40


def groups_of(picked):
    return [picked[i:i + BRANCHES] for i in range(0, len(picked), BRANCHES)]


def source_of(groups, apart=False):
    """One function for each group, whose loop runs the statement of its own i.
    With apart, the compiler can see that no statement comes after another."""
    source = FUNCTIONS
    for k, group in enumerate(groups):
        source += f"fn c_{k}(data: u64[], b: u8[], w: u32[], x: f32[], few: u64[], at: u64[], t: u64, mut out: u64[], mut z: u8[]) {{\n for i in 0..at.len {{\n"
        source += (" else" if apart else "\n").join(f" if i == {i} {{\n {line}\n }}" for i, (line, _) in enumerate(group)) + "\n }\n}\n"
    return source


@needs_device()
class Operands(unittest.TestCase):
    def test_no_trap_is_lost(self):
        every = list(dict(statements()).items())
        picked = every
        if os.environ.get("OPERANDS") != "all":
            # All statements without a store of a plain expression, and a sample of the rest.
            plain = re.compile(r"out\[i\] = .*|v = .*\n out\[i\] = (3|v \* v)|if .* \{ out\[i\] = 1 \} else \{ out\[i\] = 2 \}")
            shapes = [s for s in every if not plain.fullmatch(s[0])]
            rest = [s for s in every if plain.fullmatch(s[0])]
            picked = shapes + random.Random(7).sample(rest, 700)
        trapped = sum(self.compare(picked[i:i + MANY]) for i in range(0, len(picked), MANY))
        print(f"{len(picked)} of {len(every)} statements, {trapped} trap on the CPU", flush=True)
        self.assertGreater(trapped, len(picked) * 3 // 4)

    def compare(self, picked, quick=False):
        # Where one statement tests an f32 and another one stores, a kernel has
        # no quick version, because a thread cannot start over after a store.
        alone = [s for s in picked if quick and re.search(r"\bx\[|f32|f64", s[0]) and not re.search(r"\b(out|z)\[", s[0])]
        groups = groups_of([s for s in picked if s not in alone]) + [[s] for s in alone]
        program = Program(source_of(groups, quick))
        if quick:
            text = program.metal.read_text()
            self.assertEqual([k for k in range(len(groups)) if f"static bool quick_k{k}(" not in text], [])
        r = random.Random(8)
        arrays = [[r.choice([1, 5, TOP, r.getrandbits(64) | 1]) for _ in range(SIZE)], [r.randrange(1, 256) for _ in range(SIZE)],
                  [r.choice([1, 2**32 - 1, r.getrandbits(32) | 1]) for _ in range(SIZE)], [r.choice((0x3f800000, 0x40490fdb, 0x3f000000, 0x3e99999a)) for _ in range(SIZE)], [4, 5, 6]]

        def traps(at):
            """Whether the program stops if one thread has the bad operand."""
            k, i, values = at
            given, answer = program.root / f"in{k}_{i}", program.root / f"out{k}_{i}"
            given.write_bytes(program.request(f"c_{k}", values))
            done = subprocess.run([program.cpu, f"c_{k}", given, answer], capture_output=True, timeout=60)
            given.unlink()
            return done.returncode

        total = 0
        with ThreadPoolExecutor(3) as pool:
            for k, group in enumerate(groups):
                n = len(group)
                start = [[7] * n, [8] * n]
                good = [*arrays, [i % SIZE for i in range(n)], 50, *start]
                faults, got = program.on_device(f"c_{k}", good, n)
                want = program.on_cpu(f"c_{k}", good)
                found, kept = program.on_device(f"c_{k}", [*arrays, [SIZE] * n, 50, *start], n)
                one = lambda i: (k, i, [*arrays, [SIZE if j == i else j % SIZE for j in range(n)], 50, *start])
                codes = list(pool.map(traps, map(one, range(n))))
                total += sum(code != 0 for code in codes)
                for i, (line, code) in enumerate(group):
                    with self.subTest(line):
                        self.assertEqual((faults[i], got[0][i], got[1][i]), (0, want[0][i], want[1][i]), "without a trap")
                        self.assertIn(codes[i], (0, TRAPPED), "the CPU program failed in another way")
                        self.assertEqual(found[i], code if codes[i] else 0, "what the thread reports")
                        # A single store that ends the program text comes after the trap.
                        if codes[i] and line.count("out[") + line.count("z[") == 1 and "for " not in line and not line.startswith("out[i] = 3\n"):
                            self.assertEqual((kept[0][i], kept[1][i]), (7, 8), "stored before it looked")
        return total





if __name__ == "__main__":
    unittest.main()
