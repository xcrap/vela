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

ROOT = Path(__file__).resolve().parents[4]
TOO_LONG = "reason=fault code=5 detail=an_iteration_ran_too_long"
LEFT = re.search(r"fn whole\(\) -> u64 \{ return 1 << (\d+) \}", (Path(__file__).parent / "budget.vel").read_text())
BUDGET = 1 << int(LEFT[1])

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
            for turns, want in ((BUDGET // 2, TOO_LONG), (BUDGET // 64, " batch " if name == "time steps" else " dispatch ")):
                with self.subTest(name, turns=turns):
                    got, trace = self.both(flagged, plain, i, turns)
                    self.assertIn(want, trace)
                    self.assertEqual("fallback " in trace, want == TOO_LONG, trace)

    def both(self, flagged, plain, *arguments):
        runs = [subprocess.run([program, *map(str, arguments)], env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"), capture_output=True, text=True, timeout=120)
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
        tools = ROOT / ".build/darwin-arm64"
        outputs[0].write_bytes(subprocess.run([tools / "vela-bundle", "--hosted", ROOT, program], check=True, capture_output=True).stdout)
        subprocess.run([tools / "vela-gpu", *outputs], check=True, capture_output=True)
        return outputs[2].read_bytes()


if __name__ == "__main__":
    unittest.main()
