"""Calculate with numbers that Metal's compiler knows, in complete programs.

    python3 -B packages/vela/bootstrap/gpu/constant_test.py

divide_test.py takes the known mistakes of Metal's compiler one at a time, see
semantics.md, and helpers_test.py the helpers alone. This test does not assume
where the next mistake is. It compares whole programs with their ordinary
build: the output, the exit status and the messages.

constant_program.vel has 38 loops with a division in different places.
The random loops put constants near powers of two on both sides of each
operator, half of them where a condition tells the compiler an argument. The
zeros check that no shape of a division loses its stop.

On an M4 Pro, all four tests fail without the hiding of the numbers. With a zero
taken from the length of an array, only the random loops fail.

VELA_CONSTANT_SEEDS=5-60 chooses other random programs.
"""
from concurrent.futures import ThreadPoolExecutor
import itertools
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile
import unittest

from metal import environment, needs_device, own_failures

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SEEDS = os.getenv("VELA_CONSTANT_SEEDS", "1-3")
LOOPS = 80  # in one random program
N, W = 65536, 2**32
FIRST, LAST = 16, N - 16
# Metal's compiler divides constants from 2^32 - 1 down to about 2^32 - 129 wrongly.
BELOW = [W - k for k in (1, 2, 3, 5, 9, 17, 24, 128)]
OTHER = [2**24 - 1, 2**24 + 1, 2**31 - 1, 2**31, 2**31 + 1, W, W + 1, 2**33 - 1, 2**53 - 1, 2**53 + 1, 2**63 - 1, 2**63, 2**64 - 2, 2**64 - 1, 7, 1000000007]
# Conditions that hold, and after which the compiler knows an argument.
KNOWN = {**{f"{name}.len": N for name in ("x", "z", "w", "out")}, "k": N, "first": FIRST, "last": LAST, "c": W - 5}
EVERY = " && ".join(f"{name} == {value}" for name, value in KNOWN.items())
LENGTHS = " && ".join(f"{name} == {value}" for name, value in KNOWN.items() if "." in name)
SOME = ["i == 77", "i < 4096", "i & 1 == 0", "i == last - 1", "i - first < 50", "i >= 65000", "(i >> 4) == 77", "i == k - 20"]
ARGUMENTS = "x: u32[], z: u8[], w: u64[], k: u64, c: u64, first: u64, last: u64, mut out: u64[]"


def literal(t, value):
    return str(value) if t == "u64" else f"{t}({value})"


def wide(t, text):
    return text if t == "u64" else f"u64({text})"


class Loop:
    """One random loop: a calculation with a constant, and the place for it."""
    def __init__(self, r, name):
        self.r, self.name, self.helper, self.before = r, name, "", []
        value = self.calculation()
        lines = self.place(value)
        over = r.choice(("0..out.len", "0..out.len", "0..k", "first..last", "first..out.len", f"0..{N}"))
        body = "".join(f"        {line}\n" for line in self.before + lines)
        self.text = f"{self.helper}fn {name}({ARGUMENTS}) {{\n    for i in {over} {{\n{body}    }}\n}}\n"

    def constant(self, t):
        """A constant as an expression, sometimes by a detour that the compiler can follow."""
        r, near = self.r, self.r.random() < .6
        value = r.choice(BELOW if near else [c for c in OTHER if c < {"u32": W, "i64": 2**63, "u64": 2**64}[t]])
        plain, way = literal(t, value), r.randrange(12)
        if way == 0:
            self.before.append(f"n = {plain}")
            return "n"
        if way == 1: return f"({literal(t, value - 7)} + {literal(t, 7)})"
        if way == 2: return f"({literal(t, value & ~255)} | {literal(t, value & 255)})"
        if way == 3:
            self.helper = f"fn {self.name}top() -> {t} {{ return {plain} }}\n"
            return f"{self.name}top()"
        if way == 4:
            self.before += [f"n = {plain}", f"if i & 2 == 0 {{ n = {literal(t, value - 1)} }}"]
            return "n"
        if way == 5: return f"({plain} - {self.moving(t, small=True)})" if value > 255 else plain
        if way == 6 and t == "u64": return "c"
        return plain

    def moving(self, t, small=False):
        """A number that differs from thread to thread."""
        if small: return wide("u64", "z[i]") if t == "u64" else f"{t}(z[i])"
        choices = ["(i & 255)", "z[i]", "i", "(i % 1000)", "(i >> 5)"] + {"u64": ["u64(x[i])", "w[i]"], "u32": [], "i64": ["(w[i] >> 1)"]}[t]
        found = self.r.choice(choices)
        if t == "u32": return "x[i]" if self.r.random() < .4 else f"u32({found})"
        return found if t == "u64" else f"i64({found})"

    def calculation(self):
        """The result as an u64."""
        r, t = self.r, self.r.choice(("u64", "u64", "u32", "u32", "i64"))
        constant, other, one = self.constant(t), self.moving(t), literal(t, 1)
        kind = r.random()
        if kind < .6: return wide(t, f"{constant} {r.choice('/%')} ({other} {r.choice('+|')} {one})" if other != "w[i]" and "x[i]" not in other else f"{constant} {r.choice('/%')} ({other} | {one})")
        if kind < .7: return wide(t, f"{other} {r.choice('/%')} ({constant} | {one})")
        if kind < .75: return wide(t, f"{constant} {r.choice(('<<', '>>'))} (i & 127)")
        if kind < .85:
            self.before.append(f"q = {literal(t, 3)}")
            sides = [constant, other]
            r.shuffle(sides)
            self.before.append(f"if {sides[0]} {r.choice(('<', '<=', '>', '>=', '==', '!='))} {sides[1]} {{ q = {literal(t, 5)} }}")
            return wide(t, "q")
        sides = [constant, other]
        r.shuffle(sides)
        return wide(t, f"({sides[0]} {r.choice('+-*&|^')} {sides[1]}) {r.choice('/%')} {literal(t, r.choice((3, 7, 1000)))}")

    def condition(self):
        r = self.r
        def one():
            name = r.choice(list(KNOWN))
            value = KNOWN[name]
            return r.choice((f"{name} == {value}", f"{value} == {name}", f"{name} - {value} == 0", f"({name} ^ {value}) == 0", f"!({name} != {value})",
                             f"{name} < {value + 1} && {name} > {value - 1}", f"{name} < {2 * value + 5}"))
        pick = r.random()
        if pick < .35: return r.choice((EVERY, LENGTHS))
        if pick < .7: return " && ".join(one() for _ in range(r.choice((1, 1, 2, 4))))
        return r.choice(SOME) + (f" && {r.choice((LENGTHS, one()))}" if r.random() < .5 else "")

    def place(self, e):
        r, asked = self.r, self.condition()
        end = r.choice([name for name in KNOWN if name not in ("first", "c")])
        return r.choice((
            [f"out[i] = {e}"],
            [f"out[i] = {e}"],
            [f"out[i] = {e}"],
            ["t = 7", f"if {asked} {{ t = {e} }}", "out[i] = t"],
            ["t = 7", f"if {asked} {{ t = {e} }}", "out[i] = t"],
            ["t = 7", f"if !({asked}) {{ t = 9 }} else {{ t = {e} }}", "out[i] = t"],
            ["out[i] = 3", f"if !({asked}) {{ continue }}", f"out[i] = {e}"],
            ["t = 7", f"ok = {asked}", f"if ok {{ t = {e} }}", "out[i] = t"],
            ["t = 7", f"if {asked} {{", f"    for j in 0..3 {{ t = t * 5 + {e} + j }}", "}", "out[i] = t"],
            ["t = 7", "j = 0", f"while j < 3 && ({asked}) {{", f"    t = t * 5 + {e}", "    j = j + 1", "}", "out[i] = t"],
            ["t = 7", f"j = {KNOWN[end] - 3}", f"while j != {end} {{ j = j + 1 }}", f"if j == {KNOWN[end]} {{ t = {e} }}", "out[i] = t"],
            ["t = 7", f"for j in {KNOWN[end] - 2}..{end} {{ t = t * 3 + {e} + j }}", "out[i] = t"]))


RANDOM = f"""fn show(name: string, out: u64[]) {{
    h = u64(7)
    for i in 0..out.len {{ h = h * 31 + out[i] }}
    print(name + " " + text(h) + " " + text(out[18]) + " " + text(out[77]) + " " + text(out[out.len - 17]))
}}
fn reset(mut out: u64[]) {{
    for i in 0..out.len {{ out[i] = 1 }}
}}
fn run(k: u64, c: u64, first: u64, last: u64) {{
    x = u32s(k)
    z = heap(k)
    w = array(k)
    v = u64(88172645463325252)
    for i in 0..k {{
        v = v ^ (v << 13)
        v = v ^ (v >> 7)
        v = v ^ (v << 17)
        z[i] = v & 255
        x[i] = u32((v >> 9 & 4294967295) >> (i & 31))
        w[i] = (v ^ (v << 7)) >> (i & 63)
    }}
    out = array(k)
CALLS}}
// The numbers come from outside, so that only a condition tells the compiler.
fn main() {{ run(number(1), number(2), number(3), number(4)) }}
"""
NUMBER = """import scan
fn number(k: u64) -> u64 {
    found = scan.integer(arg(k), 0)
    return u64(found.value)
}
"""


def random_program(seed):
    r = random.Random(seed)
    loops = [Loop(r, f"f{k}_") for k in range(LOOPS)]
    calls = "".join(f"    reset(mut out)\n    {loop.name}(x, z, w, k, c, first, last, mut out)\n    show(\"{loop.name}\", out)\n" for loop in loops)
    return {loop.name: loop.text for loop in loops}, NUMBER + "".join(loop.text for loop in loops) + RANDOM.replace("CALLS", calls)


def zeros():
    """Divisions by y or by something that is zero with y, as type and text."""
    for t, outer in itertools.product(("u64", "u32", "i64"), "/%"):
        near, full = literal(t, W - 5), literal(t, 2**63 - 1 if t != "u32" else W - 1)
        yield from ((t, text) for text in (f"x {outer} y", f"{near} {outer} y", f"x {outer} ((x / y) * y)", f"(x {outer} y) * {literal(t, 0)}"))
        for inner in "/%":
            yield from ((t, text) for text in (f"x {outer} (x {inner} y)", f"{full} {outer} (x {inner} y)", f"x {outer} ({near} {inner} y)", f"y {outer} (x {inner} y)",
                                               f"(x {inner} y) {outer} y"))


def zero_program(rounds):
    """A program that runs one of these shapes: first ROUNDS times without a
    zero, then with a zero in one iteration."""
    text, calls = "", ""
    for at, (t, e) in enumerate(zeros()):
        load = {"u64": "{}[i]", "u32": "u32({}[i] & 4294967295)", "i64": "i64({}[i])"}[t]
        keep = f"out[i] = {wide(t, 'q')}"
        last = (keep, f"if out.len == a.len {{ {keep} }}", f"if i & 1 == 0 {{ out[i] = 1 }} else {{ {keep} }}")[at % 3]
        text += f"fn s{at}_(a: u64[], b: u64[], mut out: u64[]) {{\n    for i in 0..out.len {{\n        x = {load.format('a')}\n        y = {load.format('b')}\n        q = {e}\n        {last}\n    }}\n}}\n"
        calls += f"    if which == {at} {{ s{at}_(a, b, mut out) }}\n"
    return NUMBER + text + f"""fn call(which: u64, a: u64[], b: u64[], mut out: u64[]) {{
{calls}    h = u64(7)
    for i in 0..out.len {{ h = h * 31 + out[i] }}
    print(text(h))
}}
// The shape, the number of iterations, the one with the zero and its x.
fn main() {{
    n = number(2)
    a = array(n)
    b = array(n)
    for i in 0..n {{
        a[i] = 2000006 + i % 1000
        b[i] = i % 14 + 20
    }}
    out = array(n)
    for turn in 0..{rounds} {{ call(number(1), a, b, mut out) }}
    a[number(3)] = number(4)
    b[number(3)] = 0
    call(number(1), a, b, mut out)
}}
"""


def outcome(done):
    """What a user sees, without the trace."""
    errors = "".join(line for line in done.stderr.decode().splitlines(True) if not line.startswith("vela-gpu: "))
    return done.stdout.decode(), errors, done.returncode


@needs_device()
class Constants(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)

    def build(self, source):
        (self.path / "constant.vel").write_text(source)
        for name, flags in (("cpu", []), ("gpu", ["--with-gpu"])):
            done = subprocess.run([ROOT / "vela", "build", self.path / "constant.vel", *flags, "-o", self.path / name], capture_output=True, timeout=300, env=environment())
            self.assertEqual(done.returncode, 0, (done.stdout + done.stderr).decode()[-3000:])

    def start(self, *arguments, **variables):
        """Both builds: whether they agree, the ordinary one and the other one's trace."""
        command = [str(word) for word in arguments]
        want = subprocess.run([self.path / "cpu", *command], capture_output=True, timeout=120, env=environment())
        got = subprocess.run([self.path / "gpu", *command], capture_output=True, timeout=300, env=environment(VELA_GPU_TRACE="1", **variables))
        return outcome(want), outcome(got), got.stderr.decode()

    def on_device(self, names, evidence, trace):
        """Each loop must have run on the device. Where a wrong result would
        only end in a second run on the CPU, this is what finds it."""
        for name in names:
            if not re.search(evidence.format(name), trace):
                lines = "\n".join(line for line in trace.splitlines() if f"place={name} " in line)
                self.assertTrue(own_failures(lines), f"{name} has not run on the device:\n{lines}")

    def compare(self, source, names, *arguments):
        """Run a program whose lines start with the names of its loops."""
        self.build(source)
        want, got, trace = self.start(*arguments, VELA_GPU="force")
        self.assertEqual((want[1:], got[1:]), (("", 0), ("", 0)), trace[-2000:])
        self.assertEqual([line.split()[0] for line in want[0].splitlines()], list(names))
        pairs = zip(want[0].splitlines(), got[0].splitlines())
        wrong = [f"ordinary build {right}\nwith a GPU     {found}" for right, found in pairs if right != found]
        if not wrong: self.on_device(names, r"(?:dispatch|batch) .*place={} ", trace)
        return wrong

    def test_each_place_for_a_division(self):
        source = (HERE / "constant_program.vel").read_text()
        names = re.findall(r'^    show\("(\w+)"', source, re.M)
        self.assertEqual(self.compare(source, names), [])

    def test_random_constants(self):
        first, _, last = SEEDS.partition("-")
        for seed in range(int(first), int(last or first) + 1):
            with self.subTest(seed=seed):
                loops, source = random_program(seed)
                wrong = self.compare(source, loops, N, W - 5, FIRST, LAST)
                shown = "\n".join(loops[text.split()[2]] + text for text in wrong[:3])
                self.assertEqual(len(wrong), 0, f"wrong loops, the first of them:\n{shown}")

    def stops(self, shapes, iterations, **variables):
        """Run each shape with a zero in its first, last or another iteration.
        Return the shapes that differ and the trace of each."""
        def one(at):
            zero, x = (0, 777, iterations - 1)[at % 3], (10, 0, 2000006)[at // 3 % 3]
            return self.start(at, iterations, zero, x, **variables)
        differ, traces = [], {}
        texts = list(zeros())
        with ThreadPoolExecutor(2) as pool:
            for at, (want, got, trace) in zip(shapes, pool.map(one, shapes)):
                self.assertEqual(want[2], 70, texts[at])
                traces[f"s{at}_"] = trace
                if want != got: differ.append(f"{' '.join(texts[at])}: status {got[2]} {got[1].strip()}")
        return differ, traces

    def test_zero_divisors(self):
        self.build(zero_program(1))
        differ, traces = self.stops(range(len(list(zeros()))), 2000, VELA_GPU="force")
        self.assertEqual(differ, [])
        for name, trace in traces.items():
            self.on_device([name], "fallback .*place={} .*reason=fault", trace)

    def test_zero_divisors_in_the_default_mode(self):
        """The first calls stay on the CPU until the shader is ready. Only then can a stop be lost."""
        self.build(zero_program(14))
        differ, traces = self.stops(range(0, len(list(zeros())), 7), 3000000)
        self.assertEqual(differ, [])
        # A busy Mac may keep some of them on the CPU, but not all.
        self.assertTrue([name for name, trace in traces.items() if re.search(f"fallback .*place={name} .*reason=fault", trace)])


if __name__ == "__main__":
    unittest.main()
