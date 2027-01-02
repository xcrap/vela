"""Use the helpers of prelude.vel together, on the device and on the CPU.

    python3 -B packages/vela/bootstrap/gpu/helpers_test.py

numeric_test.py tests each helper alone. But Metal's compiler looks at a whole
kernel, and what it learns from one operation can break the next, see the
divisions in semantics.md. So this test writes random programs in which the
same few values return again and again, and compiles each text twice, with
Metal and with clang++. Both use the helpers as prelude.vel prints them. A
mistake in the text of a helper itself is therefore for numeric_test.py.

On an M4 Pro, 112 of the 500 programs went wrong with helpers that did not hide
their numbers, and 5 with a zero taken from the length of an array.

VELA_HELPER_PROGRAMS and VELA_HELPER_SEED choose other programs.
"""
import array
import itertools
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile
import unittest

from metal import environment, needs_device, start_again

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
THREADS = 16384
PROGRAMS = int(os.getenv("VELA_HELPER_PROGRAMS", "500"))
SEED = int(os.getenv("VELA_HELPER_SEED", "1"))

# The integers of a shader, with the end of a literal and the arrays to read.
END = {"uint": "u", "ulong": "ul", "long": "l"}
READ = {"uint": ("w[i]", "v[i]"), "ulong": ("x[i]", "y[i]"), "long": ("long(x[i])", "long(y[i])")}
NAME = {"uint": "a", "ulong": "b", "long": "c", "float": "f", "int": "d"}
# Metal's compiler divides constants from 2^32 - 1 down to about 2^32 - 129 wrongly.
NEAR = [2**32 - k for k in (1, 2, 3, 5, 8, 13, 24, 128)]
EDGES = {"uint": [0, 1, 2, 3, 7, 10, 255, 65535, 2**31 - 1, 2**31, *NEAR]}
EDGES["ulong"] = EDGES["uint"] + [2**32, 2**32 + 1, 2**63 - 1, 2**63, 2**64 - 1]
EDGES["long"] = [k for k in EDGES["ulong"] if k < 2**63]
FLOATS = ("0.0f", "1.0f", "0.5f", "3.0f", "(-2.0f)", "4294967296.0f")
# What a program may ask of a length, a number it passes and its position. In
# such a branch Metal's compiler knows them.
ASKED = (f"n == {THREADS}ul", f"n == {THREADS}ul", f"n == {THREADS}ul", f"m == {THREADS}ul", "n < 100000ul", "at == 77ul", "at < 8192ul", "at == n - 1ul", "m - at > 4096ul")


# A thread of the quick version that starts over stores nothing. Here it says so.
AGAIN = "{ traps[i] = 0; out[i] = 7777777; return; }"


class Writer:
    """Random programs, spelled like those of shader.vel."""
    types = ("uint", "ulong", "long", "float")

    def __init__(self, seed):
        self.random = random.Random(seed)
        self.pick = self.random.choice

    def chance(self, p):
        return self.random.random() < p

    def literal(self, t):
        return f"{self.pick(EDGES[t])}{END[t]}"

    def leaf(self, t):
        if t == "float":
            return self.pick(("f0", "f1", "vela_take(w[i], trap)", *FLOATS))
        return self.pick((f"{NAME[t]}0", f"{NAME[t]}1", *READ[t], self.literal(t), *(["(-1l)"] if t == "long" else [])))

    def value(self, t, depth):
        if not depth or self.chance(0.25):
            return self.leaf(t)

        def sub(kind=t):
            return self.value(kind, depth - 1)
        if t == "float":
            return self.pick((lambda: f"vela_{self.pick(('add', 'sub', 'mul', 'div'))}({sub()}, {sub()}, trap)",
                              lambda: f"vela_float({sub(self.pick(('ulong', 'long')))})", lambda: f"vela_sqrt({sub()}, trap)"))()
        if self.chance(0.5):
            return self.division(t, sub)
        if self.chance(0.6):
            a, sign, b = sub(), self.pick("+-*&|^"), sub()
            return f"({a} {sign} {b})" if t != "long" else f"long(ulong({a}) {sign} ulong({b}))"
        if self.chance(0.3):
            return f"({sub()} {self.pick(('<<', '>>') if t != 'long' else ('>>',))} ({sub('ulong')} & {31 if t == 'uint' else 63}ul))"
        if t == "uint":
            return self.pick((lambda: f"vela_narrow({sub('ulong')} >> 32, trap)", lambda: f"uint({sub('ulong')} & 4294967295ul)",
                              lambda: f"vela_load(w, {self.index(sub)}, trap)", lambda: self.last(t, sub)))()
        if t == "ulong":
            return self.pick((lambda: f"ulong({sub('uint')})", lambda: f"ulong({sub('long')})", lambda: f"vela_load(x, {self.index(sub)}, trap)",
                              lambda: self.last(t, sub)))()
        return self.pick((lambda: f"long({sub('ulong')})", lambda: self.last(t, sub)))()

    def last(self, t, sub):
        """From the fourth type of this writer."""
        return f"uint(vela_float({sub('ulong')}) >= {sub('float')})" if t == "uint" else f"vela_{t}(as_type<uint>({sub('float')}))"

    def index(self, sub):
        # Most have to fit, or hardly a program would get to its end.
        return (f"({sub('ulong')} & 8191ul)" if self.chance(0.9) else sub("ulong")) + ", n"

    def division(self, t, sub):
        """One that tests its divisor, one whose divisor cannot be zero or one by a literal."""
        name = self.pick(("vela_divide", "vela_remainder"))
        first = f"{self.pick(NEAR)}{END[t]}" if self.chance(0.3) else sub()
        kind = self.random.random()
        if kind < 0.25:
            return f"{name}({first}, {self.pick(('vela_divide', 'vela_remainder'))}({first}, {sub()}, zero, trap), zero, trap)"
        if kind < 0.55:
            return f"{name}({first}, {sub()}, zero, trap)"
        if kind < 0.75:
            return f"{name}({first}, ({sub()} | 1{END[t]}), zero)"
        return f"({first} {self.pick('/%')} {self.pick(EDGES[t][1:])}{END[t]})"

    def small(self):
        """One division in a branch. Metal's compiler learns more there if the
        rest of the kernel does not use the same numbers."""
        t = self.pick(tuple(END))
        return f"if ({self.pick(ASKED)}) {{ {NAME[t]}0 = {self.division(t, lambda kind=t: self.leaf(kind))}; }}"

    def test(self):
        if self.chance(0.5):
            return self.pick(ASKED)
        t = self.pick(self.types)
        return f"{self.value(t, 1)} {self.pick(('<', '<=', '==', '!='))} {self.value(t, 1)}"

    def block(self, depth):
        lines = []
        for _ in range(self.random.randrange(1, 4)):
            if depth and self.chance(0.4):
                lines.append(f"if ({self.test()}) {{ {self.block(depth - 1)} }} else {{ {self.block(depth - 1)} }}")
            elif depth and self.chance(0.15):
                lines.append(f"for ({self.range(f'k{depth}')}) {{ {self.block(depth - 1)} }}")
            else:
                t = self.pick(self.types)
                lines.append(f"{NAME[t]}{self.random.randrange(2)} = {self.value(t, 2)};")
        return " ".join(lines)

    def range(self, k):
        return f"uint {k} = 0; trap == 0 && {k} < 3; {k}++"

    def program(self):
        body = self.small() if self.chance(0.3) else self.block(2)
        names = [f"{NAME[t]}{k}" for t in self.types for k in range(2)]
        first = "".join(f"{t} {NAME[t]}0 = {READ[t][0]}, {NAME[t]}1 = {READ[t][1]}; " for t in END)
        mixed = " ".join(f"out[i] = out[i] * 31 + ulong({f'as_type<uint>({name})' if name[0] == 'f' else name});" for name in names)
        return self.start(first) + f"{body} {self.end()}traps[i] = trap; if (trap == 0) {{ out[i] = 0; {mixed} }}"

    def start(self, first):
        return f"{first}float f0 = vela_float(b0), f1 = vela_float(b1 & 4095ul); "

    def end(self):
        return ""


class QuickWriter(Writer):
    """Programs of the quick version. It reads by 32-bit indices and computes
    with small signed numbers as int. Metal does not define what an int does
    that overflows, so each of these comes with a limit."""
    types = ("uint", "ulong", "long", "int")

    def value(self, t, depth):
        return f"({self.limited(depth)[0]} % 65537)" if t == "int" else super().value(t, depth)

    def last(self, t, sub):
        return f"{t}({sub('int')})"

    def index(self, sub):
        return (f"({sub('uint')} & 8191u)" if self.chance(0.9) else sub("uint")) + ", uint(n)"

    def limited(self, depth):
        """An int and how far from zero it can be."""
        if not depth or self.chance(0.3):
            k = self.pick((0, 1, 3, 7, 1000, 65536))
            word = self.pick(("x[i]", "y[i]"))
            return self.pick((("d0", 65536), ("d1", 65536), (f"vela_near({word}, low)", 65536), (f"vela_near(({word} & 131071ul) - 65536ul, low)", 65536), (f"{k}", k), (f"(-{k})", k)))
        (a, most), (b, other) = self.limited(depth - 1), self.limited(depth - 1)
        name, kind = self.pick(("vela_divide", "vela_remainder")), self.random.random()
        if kind < 0.3:
            return f"{name}({a}, {b}, zero, trap)", most
        if kind < 0.45:
            return f"{name}({a}, (({b} & 255) + 1), zero)", most
        if kind < 0.55:
            return f"({a} {self.pick('/%')} {self.pick((1, 2, 3, 7, 10, 255, 2**31 - 1))})", most
        if kind < 0.65:
            return f"int({self.value('uint', depth - 1)} & 65535u)", 65535
        if kind < 0.8 and most * other < 2**31:
            return f"({a} * {b})", most * other
        return (f"({a} {self.pick('+-')} {b})", most + other) if most + other < 2**31 else (a, most)

    def range(self, k):
        # If a mistake makes the two ends differ from those that vela_span saw, turns still ends the loop.
        return (f"uint {k} = {self.value('uint', 1)}, end_{k} = vela_span({k}, {self.value('uint', 1)}, 7u, left); "
                f"turns != 0u && trap == 0 && low >= vela_enough && {k} < end_{k}; {k}++, turns--")

    def start(self, first):
        # What the quick version asks at its start tells Metal's compiler something about the numbers that make the zero.
        return (f"if (args[2] > 1073741824ul) {AGAIN} if (n > 1073741824ul) {AGAIN} uint low = ~0u, left = 300u, turns = uint(m >> 6); {first}"
                "int d0 = vela_near((x[i] & 131071ul) - 65536ul, low), d1 = vela_near(ulong(v[i] & 1023u), low); ")

    def end(self):
        # The thread starts over, also if it has found a fault, because that may come from the numbers it did not trust.
        return f"if (low < vela_enough) {AGAIN} "


def literals():
    """Divisions by a literal stay bare. Put them inside and around the others."""
    shapes = ("vela_divide(A, (A / C), zero, trap)", "vela_remainder(A, (A % C), zero, trap)", "vela_divide((A % C), (B / 5), zero, trap)",
              "(vela_divide(A, B, zero, trap) % C)", "vela_remainder(A, ((A / C) | 1), zero)", f"((A | {2**32 - 128}) / C)", f"((A | {2**32 - 128}) % C)",
              f"vela_divide({2**32 - 5}, (A / C), zero, trap)")
    for (t, end), shape, c in itertools.product(END.items(), shapes, (1, 3, 7, 10, 255, 641, 2**31, 2**32 - 1)):
        value = re.sub(r"\b\d+\b", lambda k: k[0] + end, shape.replace("C", str(c))).replace("A", READ[t][0]).replace("B", READ[t][1])
        yield f"{t} r = {value}; traps[i] = trap; if (trap == 0) out[i] = ulong(r);"


def numbers():
    """Every pair of some special numbers, then others of every size."""
    chosen = random.Random(2)
    special = {}
    for size in (64, 32):
        edges = [0, 1, 2, 3, 5, 7, 10, 255, 256, *NEAR, *(2**size - k for k in (1, 2, 3)), *(2**k for k in range(8, size, size // 16)),
                 *(2**k - 1 for k in range(8, size, size // 16)), 2**(size - 1), 2**(size - 1) + 1]
        special[size] = (edges + [chosen.getrandbits(size) >> chosen.randrange(size) for _ in range(96)])[:96]
    written = b""
    for kind, size in (("Q", 64), ("I", 32)):
        pairs = list(itertools.product(special[size], repeat=2))
        for side in range(2):
            rest = [chosen.getrandbits(size) >> chosen.randrange(size) for _ in range(THREADS - len(pairs))]
            written += array.array(kind, [pair[side] for pair in pairs] + rest).tobytes()
    return written


@needs_device()
class Helpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.work = Path(work.name)
        (cls.work / "input").write_bytes(numbers())
        subprocess.run(["/usr/bin/clang", "-O2", "-fobjc-arc", "-Wall", "-Wextra", "-Werror", HERE / "helpers_driver.m", "-framework", "Metal",
                        "-framework", "Foundation", "-o", cls.work / "driver"], check=True, timeout=120)
        # Ask the module that vela-gpu uses for the text of every helper.
        (cls.work / "prelude.vel").write_text((HERE / "prelude.vel").read_text())
        printer = cls.work / "print.vel"
        printer.write_text("import prelude\nfn main() {\n    print(prelude.header())\n    print(\"// helpers\")\n"
                           "    for id in 0..prelude.count() { print(prelude.code(id)) }\n}\n")
        printed = subprocess.run([ROOT / "vela", "run", printer], cwd=ROOT, env=environment(), capture_output=True, text=True, timeout=240)
        if printed.returncode:
            raise AssertionError(printed.stderr)
        cls.header, cls.helpers = printed.stdout.split("// helpers\n")
        # The kernels make their zero as shader.vel spells it. The first three
        # words of args mean the same here.
        cls.zero, = re.findall(r'"(const uint zero = .*?;)"', (HERE / "shader.vel").read_text())

    def run_all(self, bodies, helpers=None):
        """Run the bodies and return what the driver says about each wrong one."""
        device, processor = [self.header, helpers or self.helpers], ['#include "helpers_cpu.h"\n', self.helpers]
        arrays = "const device ulong *x{}, const device ulong *y{}, const device uint *w{}, const device uint *v{}, constant ulong *args{}, device ulong *out{}, device uint *traps{}, uint i"
        slots = arrays.format(*(f" [[buffer({k})]]" for k in range(7))) + " [[thread_position_in_grid]]"
        plain = arrays.format(*[""] * 7).replace("constant", "const")
        for k, body in enumerate(bodies):
            text = f"{{ {self.zero} const ulong at = args[1] + i, n = args[3], m = args[4]; uint trap = 0; {body} }}\n"
            device.append(f"kernel void k{k}({slots}) {text}")
            processor.append(f"static void k{k}({plain}) {text}")
        processor.append('extern "C" const uint kernels = %d;\nextern "C" void (*const references[])(%s) = {%s};\n' % (
            len(bodies), plain, ", ".join(f"k{k}" for k in range(len(bodies)))))
        (self.work / "kernels.metal").write_text("".join(device))
        (self.work / "reference.cpp").write_text("".join(processor))
        # The text is Metal's, so C++ warns about names that it does not use.
        subprocess.run(["/usr/bin/clang++", "-std=c++17", "-O1", "-ffp-contract=off", "-fwrapv", "-w", "-I", HERE, "-dynamiclib",
                        self.work / "reference.cpp", "-o", self.work / "reference.dylib"], check=True, timeout=240)
        done = start_again(lambda: subprocess.run([self.work / "driver", self.work / "kernels.metal", self.work / "reference.dylib", self.work / "input", str(THREADS)],
                                                  capture_output=True, timeout=300))
        self.assertEqual(done.returncode, 0, done.stderr.decode()[-3000:])
        *wrong, last = done.stdout.decode().splitlines()
        self.assertEqual(last, f"{len(bodies)} kernels, {len(wrong)} wrong")
        return [f"{line}\n{bodies[int(line[1:line.index(':')])]}" for line in wrong]

    def check(self, bodies):
        wrong = self.run_all(bodies)
        self.assertEqual(wrong, [], f"{len(wrong)} of {len(bodies)} differ, the first:\n" + "".join(wrong[:1]))

    def test_random_programs(self):
        writer = Writer(SEED)
        self.check([writer.program() for _ in range(PROGRAMS)])

    def test_quick_programs(self):
        writer = QuickWriter(SEED)
        self.check([writer.program() for _ in range(PROGRAMS)])

    def test_literal_divisors(self):
        self.check(list(literals()))

    def test_notices_mistakes(self):
        # A device that forgets to stop or to start over, and one that divides another number.
        for kind, old, new in ((Writer, "{ trap |= 2u; return 0; }", "return 0;"), (Writer, "(a ^ ", "(a ^ 1 ^ "), (QuickWriter, "{ low = 0u; return 0; }", "return 0;")):
            writer = kind(0)
            bodies = [writer.program() for _ in range(40)]
            with self.subTest(old):
                self.assertIn(old, self.helpers)
                self.assertGreater(len(self.run_all(bodies, self.helpers.replace(old, new))), 4)


if __name__ == "__main__":
    unittest.main()
