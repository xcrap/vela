"""Check that no thread of a GPU loop runs for longer than its budget.

    python3 -B packages/vela/bootstrap/gpu/budget_test.py

Metal's compiler assumes that every loop ends. Without a budget it removes one
that does not end and goes on with an invented number. budget.vel explains what
each loop pays. Every function below runs in a process of its own. Those that
never end hang the program after the fallback, as they do on the CPU, so the
test ends them as soon as the trace shows the fallback.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unittest

import order_test
from metal import environment, needs_device
from plan_test import TIME

ROOT = Path(__file__).resolve().parents[4]
TOO_LONG = "reason=fault code=5 detail=an_iteration_ran_too_long"
BUDGET = int(re.search(r"fn budget\(\) -> u64 \{ return (\d+) \}", (Path(__file__).parent / "weights.vel").read_text())[1])
# Turns of a few additions that take longer than the budget, and far less.
LONG_TURNS, SHORT_TURNS = BUDGET // 40, BUDGET // 1000

HELPERS = """fn halfway(x: u64) -> u64 {
    t = x
    while t > 5 || t < 5 { t = t + 2 }
    return t
}
fn counted(n: u64) -> u64 {
    t = n
    for j in 0..n { t = t * 3 + j }
    return t
}
fn twice(n: u64) -> u64 { return counted(n) + counted(n + 1) }
"""
# The body of a loop over out, where a holds zeros. None of them ever ends.
ENDLESS = {
    "condition": "t = i\n while t > 5 || t < 5 { t = t + 2 }\n out[i] = t",
    "no way out": "t = i\n while true { t = t * 3 + 1 }\n out[i] = t",
    "break": "t = a[i]\n while true { t = t * 4 + 4\n if t % 4 == 1 { break } }\n out[i] = t",
    "empty": "while a[i] == 0 { }\n out[i] = i + a[i] * 3",
    "empty and true": "out[i] = i * 3 + a[i]\n while true { }",
    "unused": "t = i\n while t > 5 || t < 5 { t = t + 2 }\n out[i] = a[i] * 3 + i",
    "behind the store": "out[i] = a[i] * 3 + i\n while a[i] == 0 { }",
    "continue": "t = i\n while t != 1 { t = t * 2 + 4\n if t > 0 { continue }\n t = 1 }\n out[i] = t",
    "one thread": "t = i\n while i == 200 { t = t + 1 }\n out[i] = t + a[i]",
    "function": "out[i] = halfway(i) + a[i]",
    "condition with a call": "t = i\n while halfway(t) != 5 { t = t + 1 }\n out[i] = t",
    "inner": "t = i\n while t != 1 { t = t * 2\n while t % 2 == 1 { t = t + 2 } }\n out[i] = t",
    "in a range": "t = i\n for j in 0..9 { while t != 5 { t = t | 8 } }\n out[i] = t",
    "in an array loop": "t = i\n for x in few { while t != x { t = t * 2 + 9 } }\n out[i] = t",
    "u32": "t = u32(i)\n while t | u32(1) != u32(0) { t = t + u32(1) }\n out[i] = u64(t)",
    "total": "t = i\n while t > 5 || t < 5 { t = t + 2 }\n total = total + t * (a[i] + 3)",
    "total behind the loop": "total = total + a[i] + i\n while a[i] == 0 { }",
    "time steps": "t = last[i]\n while t > 5 || t < 5 { t = t + 2 }\n out[i] = t + a[i]",
    "f32": "x = f32(f64(i)) + f32(1.0)\n while x > f32(0.0) { x = f32(2.0) - x * f32(0.0) }\n out[i] = u64(f32Bits(x))",
}
# These end, but only after more than one thread may do.
LONG = {
    "while": "t = i\n n = 0\n while n < k { t = t * 3 + n\n n = n + 1 }\n out[i] = t",
    "two in a row": "t = i\n for r in 0..2 { n = 0\n while n < k / 2 + 9 { t = t * 3 + n\n n = n + 1 } }\n out[i] = t",
    "nested": "t = i\n n = 0\n while n < 1024 { m = 0\n while m < (k >> 10) { t = t * 3 + m\n m = m + 1 }\n n = n + 1 }\n out[i] = t",
    "loaded limit": "t = i\n for j in 0..a[i] + k { t = t * 3 + j }\n out[i] = t",
    "loaded start": "t = i\n for j in a[i]..k { t = t * 3 + j }\n out[i] = t",
    "loaded limits": "t = i\n for r in 0..a[i] + 1000 { for j in 0..a[i] + (k >> 10) { t = t * 3 + j } }\n out[i] = t",
    "array loop": "t = i\n for x in few { for j in 0..a[i] + k / few.len { t = t * 3 + x ^ j } }\n out[i] = t",
    "function": "out[i] = counted(a[i] + k)",
    "total": "t = i\n for j in 0..a[i] + k { t = t * 3 + j }\n total = total + t",
    "time steps": "t = last[i]\n for j in 0..a[i] + k { t = t * 3 + j }\n out[i] = t",
    "two calls": "out[i] = twice(a[i] + k / 2 + 9)",
}

def slowly(small, large, turns=1):
    """What some turns pay together, from the sums of both columns of weights.vel."""
    limit = TIME["small()"]
    return turns * (small if turns * small <= limit else large)


FUNCTIONS = """fn tripled(x: u64) -> u64 { return x * 3 }
fn powers(x: u64) -> u64 {
    t = x
    for j in 0..9 { t = t * 3 }
    return t
}
fn twice(x: u64) -> u64 { return powers(x) + powers(x) }
"""


def prices():
    """What each loop has to pay for a turn, or for the four copies of a short one."""
    far, turn = TIME["far()"], TIME["turn()"]
    word, real = ([TIME[f"simple({t}, {large})"] for large in ("false", "true")] for t in (1, 25))
    quotient = [TIME[f"division(25, 0, {large})"] for large in ("false", "true")]
    narrow = [TIME[f"division(24, 0, {large})"] for large in ("false", "true")]
    times = [TIME[f"product(1, {large})"] for large in ("false", "true")]
    call = [TIME[f"call({large})"] for large in ("false", "true")]
    # The test and the step of each loop.
    frame = [turn + 2 * w for w in word]
    divide = lambda count: "while n < k { " + "x = f32(3.0) / (x + f32(1.5))\n" * count + " n = n + 1 }"
    divided = lambda count: [f + count * (q + r) for f, q, r in zip(frame, quotient, real)]
    signed = lambda by, copies: slowly(*(f + w + TIME[f"division(2, {by}, true)"] + TIME["conversion(1, 2, true)"] + TIME["conversion(2, 1, true)"] for f, w in zip(frame, word)), copies)
    return {
        "additions": ("while n < k { n = n + 1 }", slowly(*frame, 4)),
        "one quotient": (divide(1), slowly(*divided(1), 4)),
        "eight quotients": (divide(8), slowly(*divided(8))),
        "forty quotients": (divide(40), slowly(*divided(40))),
        "64-bit division": ("while n < k { n = n + 1 + k / (n + 1) }", slowly(*(f + 2 * w + TIME["division(1, 0, true)"] for f, w in zip(frame, word)))),
        "64-bit shift": ("while n < k { n = n / 4 + 1 }", slowly(*(f + TIME["shift(1)"] for f in frame), 4)),
        "signed 64-bit shift": ("while n < k { t = u64(i64(t) >> 8) + n\n n = n + 1 }",
                                slowly(*(f + w + TIME["shift(2)"] + TIME["conversion(1, 2, true)"] + TIME["conversion(2, 1, true)"] for f, w in zip(frame, word)), 4)),
        # The shader makes shifts of them, see weights.vel, but not of the last.
        "signed 64-bit division by a power of two": ("while n < k { t = u64(i64(t) / 256) + n\n n = n + 1 }", signed(256, 4)),
        "signed 64-bit remainder by a power of two": ("while n < k { t = u64(i64(t) % i64(2)) + n\n n = n + 1 }", signed(2, 4)),
        "signed 64-bit division by a negative power of two": ("while n < k { t = u64(i64(t) / -256) + n\n n = n + 1 }", signed(0, 1)),
        "signed 64-bit division by a name": ("while n < k { m = i64(256)\n t = u64(i64(t) / m) + n\n n = n + 1 }", signed(0, 1)),
        "32-bit division": ("while n < k { y = y / d\n n = n + 1 }", slowly(*(f + q for f, q in zip(frame, narrow)), 4)),
        # A load always pays as one that misses every cache.
        "load": ("while n < k { t = t + a[n]\n n = n + 1 }", slowly(*(f + w + far for f, w in zip(frame, word)), 4)),
        "range": ("for j in 0..a[i] { t = t * 3 }", slowly(*(turn + m for m in times))),
        "elements": ("for e in few { for j in 0..a[i] { t = t + e } }", None),
        # Ranges too short to pay themselves are part of what the loop around them
        # pays, also several in a row, nested ones and those in a function.
        "short ranges": ("while n < k { for j in 0..9 { t = t * 3 }\n for j in 0..9 { t = t * 5 }\n n = n + 1 }",
                         slowly(*(f + 2 * (turn + 9 * (turn + m)) for f, m in zip(frame, times)))),
        "nested short ranges": ("while n < k { for j in 0..9 { for l in 0..9 { t = t * 3 } }\n n = n + 1 }",
                                slowly(*(f + turn + 9 * (turn + turn + 9 * (turn + m)) for f, m in zip(frame, times)))),
        "calls with a short range": ("while n < k { t = powers(t) + powers(n)\n n = n + 1 }",
                                     slowly(*(f + w + 2 * (c + turn + 9 * (turn + m)) for f, w, c, m in zip(frame, word, call, times)))),
        "call of a call": ("while n < k { t = twice(t)\n n = n + 1 }",
                           slowly(*(f + c + w + 2 * (c + turn + 9 * (turn + m)) for f, w, c, m in zip(frame, word, call, times)))),
        "call": ("while n < k { n = tripled(n) + 1 }", slowly(*(f + c + m for f, c, m in zip(frame, call, times)), 4)),
    }


PROGRAM = """fn number(s: string) -> u64 {{
    n = 0
    for c in s {{ n = n * 10 + c - '0' }}
    return n
}}
fn main() {{
    a = array(259)
    last = array(259)
    out = array(259)
    few = array(9)
    few[2] = 7
    k = number(arg(2))
{calls}
    t = 1
    for x in out {{ t = t * 31 + x }}
    print(t)
}}
"""


# Most bodies stand in a loop of their own. Those that fill total combine it
# from all threads, and those that use last run once per time step.
LOOP = "    for i in 0..out.len {{\n        {body}\n    }}\n"
TOTAL = "    total = 0\n" + LOOP + "    out[0] = total\n"
STEPS = "    for step in 0..3 {{\n        for i in 0..out.len {{ last[i] = out[i] + step }}\n" + LOOP + "    }}\n"


def source(bodies):
    functions = "".join(f"fn work{i}(a: u64[], few: u64[], k: u64, mut last: u64[], mut out: u64[]) {{\n"
                        + (TOTAL if "total" in body else STEPS if "last" in body else LOOP).format(body=body) + "}\n" for i, body in enumerate(bodies))
    calls = "\n".join(f'    if arg(1) == "{i}" {{ work{i}(a, few, k, mut last, mut out) }}' for i in range(len(bodies)))
    return HELPERS + functions + PROGRAM.format(calls=calls)


def build(target, text, *options):
    program = target.with_suffix(".vel")
    program.write_text(text)
    done = subprocess.run([ROOT / "vela", "build", program, *options, "-o", target], cwd=ROOT, env=environment(), capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise AssertionError(done.stdout + done.stderr)
    return target


class Budget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name).resolve()

    def traced(self, program, *arguments):
        """Everything up to the first fallback, or to the end without one."""
        log, start = self.work / "trace", time.monotonic()
        with log.open("w") as out:
            child = subprocess.Popen([program, *map(str, arguments)], stdout=out, stderr=out, env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"))
            try:
                while child.poll() is None and " fallback " not in log.read_text():
                    self.assertLess(time.monotonic() - start, 60, "no fallback")
                    time.sleep(0.005)
            finally:
                child.kill()
                child.wait()
        return log.read_text()

    def test_each_kind_of_operation_pays_its_time(self):
        loops = prices()
        functions = "".join(f"fn price{at}(a: u64[], few: u64[], k: u64, d: u32, mut out: u64[]) {{\n    for i in 0..out.len {{\n"
                            f"        n = 0\n t = i\n x = f32(1.0)\n y = u32(i)\n {loop}\n out[i] = n + t + u64(f32Bits(x)) + u64(y)\n    }}\n}}\n"
                            for at, (loop, _) in enumerate(loops.values()))
        program = self.work / "prices.vel"
        program.write_text(FUNCTIONS + functions + "fn main() {\n    a = array(9)\n    few = array(9)\n    out = array(9)\n"
                           + "".join(f"    price{at}(a, few, 9, u32(9), mut out)\n" for at in range(len(loops))) + "}\n")
        text = order_test.metal(self.assembly(program))
        self.assertEqual({int(n) for n in re.findall(r"uint left = (\d+)u;", text)}, {BUDGET})
        for at, (name, (_, want)) in enumerate(loops.items()):
            kernel = re.search(rf"^// price{at}\n(.*?)^}}", text, re.M | re.S)[1]
            paid = [int(n) for n in re.findall(r"vela_(?:turn\(|span\([^\n]*?, )(\d+), left\)", kernel)]
            with self.subTest(name):
                if want is not None:
                    self.assertEqual(paid, [want])
                    continue
                # Entering the inner loop is part of a turn of the outer one,
                # which also loads an element next to the one before and a limit.
                turn, far = TIME["turn()"], TIME["far()"]
                self.assertEqual(paid, [TIME["near(8, true)"] + 2 * turn + far, turn + TIME["simple(1, false)"]])

    def test_ranges_that_pay_nothing_are_part_of_the_iteration(self):
        """Outside of a paying loop, the bridge gets their time in fixed_ns and
        adds the whole budget to it, so many of them cannot hide."""
        step = 9 * (TIME["turn()"] + TIME["product(1, false)"])
        found = []
        for count, line in ((0, ""), (1, "for j in 0..9 { t = t * 3 }"), (40, "for j in 0..9 { t = t * 3 }"), (40, "t = powers(t)")):
            program = self.work / "ranges.vel"
            program.write_text(FUNCTIONS + "fn spare(k: u64, mut out: u64[]) {\n    for i in 0..out.len {\n        t = i\n        n = 0\n"
                               + f"        {line}\n" * count + "        while n < k { n = n + 1 }\n        out[i] = t + n\n    }\n}\n"
                               "fn main() {\n    out = array(9)\n    spare(9, mut out)\n}\n")
            assembly = self.assembly(program)
            flags, fixed = map(int, re.search(r"\.quad \d+, 1, (\d+)\n\s*\.quad (\d+), \d+\n", assembly.decode()).groups())
            self.assertEqual(flags & 16, 0)
            paid = re.findall(r"vela_(?:turn|span)\([^\n]*?\d+, left\)", order_test.metal(assembly).split("// spare\n")[1])
            self.assertEqual(len(paid), 1)
            found.append(fixed)
        none, single, many, called = found
        self.assertGreaterEqual(single - none, step)
        self.assertGreaterEqual(many - none, 40 * step)
        self.assertGreaterEqual(called - none, 40 * step)

    @needs_device()
    def test_loops_that_never_end(self):
        program = build(self.work / "endless", source(ENDLESS.values()), "--with-gpu")
        for i, name in enumerate(ENDLESS):
            with self.subTest(name):
                trace = self.traced(program, i, 0)
                self.assertIn(f"place=work{i} {TOO_LONG}\n", trace)
                # Nothing but the original loop may decide what follows. The
                # other loop of a time step can still use the device.
                if name != "time steps":
                    self.assertNotIn(" dispatch ", trace)
                self.assertNotRegex(trace, r"(?m)^\d+$")

    @needs_device()
    def test_long_loops_end_on_the_cpu(self):
        text = source(LONG.values())
        flagged, plain = build(self.work / "long", text, "--with-gpu"), build(self.work / "plain", text)
        for i, name in enumerate(LONG):
            # Too long by far, and short enough whatever a turn costs here.
            for turns, want in ((LONG_TURNS, TOO_LONG), (SHORT_TURNS, " batch " if name == "time steps" else " dispatch ")):
                with self.subTest(name, turns=turns):
                    got, trace = self.both(flagged, plain, i, turns)
                    self.assertIn(want, trace)
                    self.assertEqual("fallback " in trace, want == TOO_LONG, trace)

    @needs_device()
    def test_divisions_by_a_power_of_two_that_are_no_shifts(self):
        """Signed ones once counted as shifts and took up to 150 times as long, so
        an iteration of many seconds looked short before and while it ran. Those
        by a negative number or by a name still take as long. The sizes lie close
        to both limits, and the numbers divided here are small, which is faster.
        So this test holds no device for long if that comes back."""
        turn = TIME["division(2, 0, true)"]
        bodies = ["t = i64(i) - 9\n n = 0\n while n < k { t = t / -256 + i64(n)\n n = n + 1 }\n out[i] = u64(t)",
                  "m = 4096\n t = i + 9\n for j in 0..k { t = t / m + j }\n out[i] = t"]
        flagged, plain = build(self.work / "signed", source(bodies), "--with-gpu"), build(self.work / "signed-plain", source(bodies))
        with self.subTest("budget"):
            self.assertIn(" dispatch ", self.both(flagged, plain, 0, BUDGET // turn * 3 // 4)[1])
            trace = self.both(flagged, plain, 0, BUDGET // turn + 1)[1]
            self.assertIn(f"place=work0 {TOO_LONG}\n", trace)
            self.assertNotIn(" dispatch ", trace)
        with self.subTest("estimate"):
            # Half a second is the limit in the default mode.
            trace = self.both(flagged, plain, 1, 500_000_000 // turn + 1, mode={})[1]
            self.assertIn("place=work1 reason=cost code=0 detail=long_iterations\n", trace)
            self.assertNotIn(" dispatch ", trace)

    def both(self, flagged, plain, *arguments, mode={"VELA_GPU": "force"}):
        runs = [subprocess.run([program, *map(str, arguments)], env=environment(VELA_GPU_TRACE="1", **mode), capture_output=True, text=True, timeout=120)
                for program in (flagged, plain)]
        self.assertEqual([runs[0].stdout, runs[0].returncode], [runs[1].stdout, 0], runs[0].stderr)
        return runs[0].stdout, runs[0].stderr

    def test_the_counter_outlives_the_compiler(self):
        """Read the intermediate code, where the loops of an earlier version
        were gone and the stores held invented numbers."""
        if subprocess.run(["xcrun", "metal", "--version"], capture_output=True).returncode:
            self.skipTest("the Metal toolchain is not installed")
        program = build(self.work / "text", source(ENDLESS.values()), "--with-gpu")
        text = order_test.metal(self.assembly(program.with_suffix(".vel")))
        source_file, code = self.work / "text.metal", self.work / "text.ll"
        source_file.write_text(text)
        subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-O2", "-S", "-emit-llvm", source_file, "-o", code], check=True, capture_output=True)
        names = re.findall(r"^// work(\d+)\nkernel void (\w+)(.*?)^}", text, re.M | re.S)
        code = code.read_text()
        # The first loop of a time step has no loop in it.
        names = {list(ENDLESS)[int(at)]: kernel for at, kernel, body in names if "left" in body}
        self.assertEqual(set(names), set(ENDLESS))
        for name, kernel in names.items():
            kernel = re.search(rf"^define void @{kernel}\(.*?^}}", code, re.M | re.S)[0]
            with self.subTest(name):
                self.assertIn("@air.atomic.global.store.i32(", kernel)
                self.assertRegex(kernel, r"\bor i32 %\d+, 16\b|\bi32 16\b|\[ 16, %")
                if name != "behind the store" and not name.startswith("empty and"):
                    # The store has a block of its own, which a test chooses.
                    # If no thread can get there, the compiler leaves it out.
                    for block in re.findall(r"\n(\d+):[^\n]*\n(?:  [^\n]*\n)*?  store i64 ", kernel):
                        self.assertRegex(kernel, rf"br i1 %\d+, label (%\d+, label )?%{block}\b")

    def assembly(self, program):
        outputs = [self.work / f"text.{end}" for end in ("flat", "out", "s", "report")]
        # The tool does not write over a file.
        for old in outputs:
            old.unlink(missing_ok=True)
        tools = ROOT / ".build/darwin-arm64"
        outputs[0].write_bytes(subprocess.run([tools / "vela-bundle", "--hosted", ROOT, program], check=True, capture_output=True).stdout)
        subprocess.run([tools / "vela-gpu", *outputs], check=True, capture_output=True)
        return outputs[2].read_bytes()


if __name__ == "__main__":
    unittest.main()
