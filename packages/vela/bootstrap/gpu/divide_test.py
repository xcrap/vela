"""Divisions that Metal's compiler gets wrong unless the shader hides their
numbers from it.

    python3 -B packages/vela/bootstrap/gpu/divide_test.py

It makes two mistakes, see semantics.md. C / x and C % x are wrong if it knows
C and divides in 32 bits, for each C from 2^32 - 1 down to about 2^32 - 129.
And in a / (a / b) it forgets the test of b for zero. A shape that happens to
be right on one Mac may be wrong on the next, and it does not matter whether
the program spells C as a literal. This test therefore also looks at the text,
without a device.
"""
import itertools
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from library_test import Image
from metal import environment, needs_device
from plan_test import ROOT
from shader_test import DIVIDE, Program

TOP = 2**32 - 1
MANY = 300  # constants below 2^32
EACH = 25   # of them in one loop
SOME = [*range(16), 31, 32, 63, 64, 126, 127, 128, 255, 256]
THREADS = 8192
# The dividend, which Metal's compiler always gets to know, and lines before.
SHAPES = {
    "literal": ("", "T(C)"),
    "local": ("n = T(C)", "n"),
    "sum": ("n = T(C - 9)", "(n + T(9))"),
    "bits": ("n = T(i & 0)", "(n | T(C))"),
    "function": ("", "most_T(T(TOP - C))"),
    "inFunction": ("", None),
}


def loop(t, sign, shape, constants):
    """A loop that divides each constant by every number from 1 to 4096 and by
    random odd numbers of 32 bits. No divisor can be zero, so no check stays."""
    def wrap(text): return text if t == "u64" else f"{t}({text})"
    name = f"{shape}_{t}_{'over' if sign == '/' else 'rest'}_{constants[0]}"
    odd = {"u32": "x[i] | u32(1)", "u64": "u64(x[i]) | 1", "i64": "i64(u64(x[i]) | 1)"}[t]
    lines = ["h = i", f"d = {wrap('(i & 4095) + 1')}", f"e = {odd}"]
    before, dividend = SHAPES[shape]
    for at, k in enumerate(constants):
        def put(text):
            text = text.replace("TOP", str(TOP)).replace("most_T", f"most_{t}")
            return re.sub(r"\bn\b", f"n{at}", re.sub(r"\bT\(([^()]*)\)", lambda found: wrap(f"({found[1]})" if t == "u64" and " " in found[1] else found[1]),
                                                     text.replace("C - 9", str(TOP - k - 9)).replace(f"{TOP} - C", str(k)).replace("C", str(TOP - k))))
        if before: lines.append(put(before))
        for divisor in "de":
            value = f"{'over' if sign == '/' else 'rest'}_{t}({wrap(str(TOP - k))}, {divisor})" if dividend is None else f"{put(dividend)} {sign} {divisor}"
            lines.append(f"h = h * 31 + " + (f"({value})" if t == "u64" else f"u64({value})"))
    lines.append("out[i] = h")
    return name, f"fn {name}(x: u32[], mut out: u64[]) {{\n    for i in 0..out.len {{\n" + "".join(f"        {line}\n" for line in lines) + "    }\n}\n"


def program():
    loops = []
    for t in ("u32", "u64", "i64"):
        for sign in "/%":
            loops += [loop(t, sign, "literal", range(k, k + EACH)) for k in range(0, MANY, EACH)]
            loops += [loop(t, sign, shape, SOME) for shape in SHAPES if shape != "literal"]
    helpers = "".join(f"fn most_{t}(k: {t}) -> {t} {{ return {t}({TOP}) - k }}\nfn over_{t}(a: {t}, b: {t}) -> {t} {{ return a / b }}\n"
                      f"fn rest_{t}(a: {t}, b: {t}) -> {t} {{ return a % b }}\n" for t in ("u32", "u64", "i64"))
    calls = "".join(f'    {name}(x, mut out)\n    show("{name}", out)\n' for name, _ in loops)
    return [name for name, _ in loops], helpers + "".join(text for _, text in loops) + f"""
fn show(name: string, out: u64[]) {{
    h = 0
    for x in out {{ h = h * 31 + x }}
    print(name + " " + text(h))
}}
fn main() {{
    x = u32s({THREADS})
    s = 88172645463325252
    for i in 0..x.len {{
        s = s ^ (s << 13)
        s = s ^ (s >> 7)
        s = s ^ (s << 17)
        x[i] = u32((s & 4294967295) >> (i & 31))
    }}
    out = array({THREADS})
{calls}}}
"""


class Divisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.names, source = program()
        cls.path = Path(work.name)
        (cls.path / "divide.vel").write_text(source)
        for name, options in (("cpu", []), ("gpu", ["--with-gpu"])):
            done = subprocess.run([ROOT / "vela", "build", cls.path / "divide.vel", *options, "-o", cls.path / name], capture_output=True, env=environment())
            if done.returncode:
                raise AssertionError((done.stdout + done.stderr).decode()[-3000:])

    def test_every_dividend_is_hidden(self):
        kernels, text = Image(self.path / "gpu").kernels()
        self.assertLessEqual(set(self.names), {place for _, place in kernels})
        # The last functions of the library come before the first kernel or
        # function, which has its name in a comment.
        body = text[text.index("\n// "):]
        # No divisor is a literal here.
        self.assertEqual(re.findall(r".* [/%] .*", body), [])
        calls = re.findall(r"vela_(?:divide|remainder)\(.*?, zero(?:, trap)?\)", body)
        self.assertEqual(len(calls), len(re.findall(r"vela_(?:divide|remainder)\(", body)))
        self.assertGreater(len(calls), 2 * MANY)
        for name, sign in (("vela_divide", "/"), ("vela_remainder", "%")):
            helper = text[text.index(f"T {name}("):text.index("\n// ")]
            self.assertIn(f"(a ^ T(zero)) {sign} (b ^ T(zero))", helper)
            self.assertIn(f"(a ^ zero) {sign} (b ^ zero)", helper)
        # A program can ask for a length or an argument, but not for these words.
        self.assertEqual(set(re.findall(r"uint zero = (.*?);", body)), {"uint(subsat(args[1], args[2]))"})
        # Nothing else in a kernel compares them either.
        self.assertEqual(set(re.findall(r"^.*args\[[12]\].*$", body, re.M)),
                         {"    const uint zero = uint(subsat(args[1], args[2]));", "    const ulong v_i = args[1] + at;",
                          "    const ulong end_i = args[2];", "    const uint v_i = uint(args[1]) + at;"})

    @needs_device()
    def test_constants_just_below_32_bits(self):
        want = subprocess.run([self.path / "cpu"], capture_output=True, check=True, timeout=60, env=environment()).stdout.decode().splitlines()
        done = subprocess.run([self.path / "gpu"], capture_output=True, timeout=300, env=environment(VELA_GPU="require", VELA_GPU_TRACE="1"))
        trace = done.stderr.decode()
        self.assertEqual(done.returncode, 0, trace[-2000:])
        # Every loop has run on the device.
        self.assertEqual({name for name in self.names if not re.search(rf"dispatch kernel=.* place={name} ", trace)}, set())
        got = done.stdout.decode().splitlines()
        self.assertEqual([line.split()[0] for line in want], self.names)
        wrong = [line.split()[0] for line, right in zip(got, want) if line != right]
        self.assertEqual((wrong, len(got)), ([], len(want)))


# What a program may ask of the numbers that a kernel gets. In such a branch
# Metal's compiler knows them, and a zero taken from one of them hides nothing.
ASKED = ("x.len == 8192", "out.len == 8192", "x.len < 100000", "n == 8192", "from == 0", "from < n", "from + n == 8192", "i == 77", "i < 4096",
         "i == x.len - 1", "i - from < 4096", "x.len == 8192 && out.len == 8192 && n == 8192 && from == 0 && i < n")
RANGES = ("from..n", "0..x.len")


def asked():
    """Loops that divide a constant in a branch, as name and text."""
    for (at, (question, limits)), t, sign in itertools.product(enumerate(itertools.product(ASKED, RANGES)), ("u32", "u64", "i64"), "/%"):
        name, number = f"k_{at}_{t}_{'over' if sign == '/' else 'rest'}", f"{t}({2**32 - 5})" if t != "u64" else str(2**32 - 5)
        divisor = {"u32": "x[i] | u32(1)", "u64": "u64(x[i]) | 1", "i64": "i64(u64(x[i]) | 1)"}[t]
        value = f"{number} {sign} ({divisor})" if t == "u64" else f"u64({number} {sign} ({divisor}))"
        yield name, (f"fn {name}(x: u32[], from: u64, n: u64, mut out: u64[]) {{\n    for i in {limits} {{\n        t = 7\n"
                     f"        if {question} {{ t = {value} }}\n        out[i] = t\n    }}\n}}\n")


@needs_device()
class Asked(unittest.TestCase):
    def test_branches_that_know_the_arguments(self):
        loops = list(asked())
        calls = "".join(f'    {name}(x, from, n, mut out)\n    h = 0\n    for v in out {{ h = h * 31 + v }}\n    print("{name} " + text(h))\n' for name, _ in loops)
        text = "".join(text for _, text in loops) + ("fn main() {\n    x = u32s(8192)\n    for i in 0..x.len { x[i] = u32(i * 2654435761 >> 7 & 4095) }\n"
                                                     "    out = array(8192)\n    n = x.len\n    from = n - 8192\n" + calls + "}\n")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work, "asked.vel")
            path.write_text(text)
            for flags, output in ((["--with-gpu"], "gpu"), ([], "cpu")):
                subprocess.run([ROOT / "vela", "build", path, *flags, "-o", Path(work, output)], check=True, capture_output=True, timeout=300, env=environment())
            want = subprocess.run([Path(work, "cpu")], check=True, capture_output=True, timeout=60, env=environment()).stdout.decode().splitlines()
            done = subprocess.run([Path(work, "gpu")], capture_output=True, timeout=300, env=environment(VELA_GPU="require", VELA_GPU_TRACE="1"))
        trace = done.stderr.decode()
        self.assertEqual(done.returncode, 0, trace[-2000:])
        self.assertEqual({name for name, _ in loops if not re.search(rf"dispatch kernel=.* place={name} ", trace)}, set())
        got = done.stdout.decode().splitlines()
        self.assertEqual(len(got), len(loops))
        self.assertEqual([line.split()[0] for line, right in zip(got, want) if line != right], [])


# Numerators of the inner division. None stands for the outer one.
INSIDE = (None, 1000, 2**32 - 5)


def nested():
    """A division whose divisor is another one, as name, type, signs, inner
    dividend and whether the program itself asks for zero before it divides.
    The type half is an i64 that cannot be negative. Metal's compiler divides
    it as a ulong and then also forgets the test."""
    for t, outer, inner, number, asks in itertools.product(("u32", "u64", "i64", "half"), "/%", "/%", INSIDE, (False, True)):
        name = f"c_{t}_{'over' if outer == '/' else 'rest'}_{'over' if inner == '/' else 'rest'}_{number or 'same'}{'_asked' if asks else ''}"
        yield name, t, outer, inner, number, asks


def nested_source():
    text = ""
    for name, t, outer, inner, number, asks in nested():
        array = "u32" if t == "u32" else "u64"
        load = {"i64": "i64({}[i])", "half": "i64({}[i] >> 1)"}.get(t, "{}[i]")
        if t == "half": t = "i64"
        over = "a" if number is None else f"{t}({number})" if t != "u64" else str(number)
        none = "0" if t == "u64" else f"{t}(0)"
        keep = "out[i] = {}" if t == "u64" else "out[i] = u64({})"
        lines = [f"a = {load.format('x')}", f"b = {load.format('y')}"]
        if asks: lines.append(f"if b != {none} {{ c = {over} {inner} b\n if c != {none} {{ {keep.format(f'a {outer} c')} }} }}")
        else: lines.append(keep.format(f"a {outer} ({over} {inner} b)"))
        text += f"fn {name}(x: {array}[], y: {array}[], mut out: u64[]) {{\n for i in 0..out.len {{\n " + "\n ".join(lines) + "\n }\n}\n"
    return text


def divided(a, b, sign):
    """As the CPU does it: towards zero, the remainder has the sign of a, and
    the lowest i64 divided by -1 is itself."""
    quotient = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    if quotient == 2**63 and b < 0: return a if sign == "/" else 0
    return quotient if sign == "/" else a - quotient * b


@needs_device()
class Nested(unittest.TestCase):
    def test_no_test_for_zero_is_lost(self):
        program = Program(nested_source())
        edges = {"u32": (0, 1, 2, 3, 7, 999, 1000, 1001, 2**31, 2**32 - 6, 2**32 - 5, 2**32 - 1)}
        edges["u64"] = edges["u32"] + (2**32, 2**32 + 1, 2**63, 2**64 - 1)
        edges["i64"] = tuple(x % 2**64 for x in (*edges["u32"], *(-x for x in edges["u32"]), 2**63 - 1, -2**63))
        edges["half"] = tuple(2 * x for x in edges["u32"]) + (1, 2**64 - 1)
        for name, t, outer, inner, number, asks in nested():
            with self.subTest(name):
                def number_of(x): return x >> 1 if t == "half" else x - 2**64 if t == "i64" and x >> 63 else x
                x, y = zip(*itertools.product(edges[t], repeat=2))
                want, codes = [], []
                for a, b in zip(map(number_of, x), map(number_of, y)):
                    c = divided(a if number is None else number, b, inner) if b else 0
                    # Nothing is stored after a trap, or if the program has asked.
                    want.append(divided(a, c, outer) % 2**64 if c else 9)
                    codes.append(0 if c or asks else DIVIDE)
                faults, (got,) = program.on_device(name, [x, y, [9] * len(x)], len(x))
                self.assertEqual(faults, codes)
                self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()
