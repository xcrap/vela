"""Make one iteration trap in every place where a shader could forget it.

A kernel collects its traps in a word and tests it only where that matters. It
leaves out checks that cannot fail. Random programs rarely meet an error in
either, because a single value or the order of two statements decides. So these
programs are written out. One element of 1,000 traps, or none does.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from differential_test import TRACE, build
from metal import environment, needs_device

# The planner drops the check of a byte or a u32 where a value cannot be too
# large. Each of these can be too large by one, for a single x.
LIMITS = [("bytes", text, x) for text, x in (
    ("x % 257", 256), ("(x & 512) / 2", 512), ("(x & 512) >> 1", 512), ("(x & 255) + 1", 255), ("(x & 128) * 2", 128),
    ("(x & 256) | (x & 1)", 256), ("(x & 256) ^ (x & 3)", 256), ("x & 256", 256), ("x * 2", 128))]
LIMITS += [("words", text, x) for text, x in (
    (f"x % {2**32 + 1}", 2**32), (f"(x & {2**33}) / 2", 2**33), (f"(x & {2**33}) >> 1", 2**33), (f"(x & {2**32 - 1}) + 1", 2**32 - 1),
    (f"(x & {2**31}) * 2", 2**31), (f"(x & {2**32}) | (x & 1)", 2**32), (f"(x & {2**32}) ^ (x & 3)", 2**32), (f"x & {2**32}", 2**32), ("x", 2**32))]

# The CPU rounds to f64 and then to f32. This x rounds down twice, and up in one step.
LIMITS.append(("floats", f"x & {2**54 - 1}", 2**53 + 2**29 + 1))


def limits_program():
    """A loop for each of LIMITS. The second argument asks for the value that is too large."""
    loops, calls = [], []
    for k, (array, text, x) in enumerate(LIMITS):
        kind, value = {"bytes": ("u8[]", text), "words": ("u32[]", f"u32({text})"), "floats": ("f32[]", f"f32(f64({text}))")}[array]
        loops.append(f"fn limit{k}(mut o: {kind}, a: u64[]) {{ for i in 0..o.len {{ x = a[i]\n        o[i] = {value} }} }}\n")
        calls.append(f"    if name == \"{k}\" {{\n        if arg(2) == \"over\" {{ a[777] = {x} }}\n        limit{k}(mut {array}, a)\n    }}\n")
    return "".join(loops) + f"""fn main() {{
    name = arg(1)
    a = array(1000)
    for i in 0..a.len {{ a[i] = i & 63 }}
    bytes = heap(1000)
    words = u32s(1000)
    floats = f32s(1000)
{"".join(calls)}    h = 7
    for i in 0..a.len {{ h = h * 31 + u64(bytes[i]) * 3 + u64(words[i]) * 5 + u64(f32Bits(floats[i])) }}
    print(h)
}}
"""


class Limits(unittest.TestCase):
    @needs_device()
    def test_values_that_are_too_large_by_one(self):
        with tempfile.TemporaryDirectory(prefix="vela-gpu-limits-") as directory:
            cpu, _ = build(limits_program(), Path(directory) / "cpu")
            gpu, _ = build(limits_program(), Path(directory) / "gpu", gpu=True)
            for k, (array, text, x) in enumerate(LIMITS):
                over = ("over", 0, "dispatch") if array == "floats" else ("over", 70, "fallback")
                for last, status, line in (("under", 0, "dispatch"), over):
                    with self.subTest(array=array, text=text, x=x if last == "over" else None):
                        want = subprocess.run([cpu, str(k), last], capture_output=True, text=True, timeout=60)
                        self.assertEqual(want.returncode, status)
                        got = subprocess.run([gpu, str(k), last], capture_output=True, text=True, timeout=60,
                                             env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"))
                        self.assertEqual((got.returncode, got.stdout, TRACE.sub("", got.stderr)), (status, want.stdout, want.stderr))
                        self.assertRegex(got.stderr, rf"(?m)^vela-gpu: {line} .*place=limit{k} ")


# V is 0 in iteration 777 if z is 0, and otherwise neither 0 nor over 1023.
# It needs no check itself, which could hide that the one under test is gone.
# The product is then half the smallest normal f32, which makes the device give
# up. The CPU repeats that loop and nothing traps.
V = "((i ^ 777) | z)"
TRAPS = {
    "divide": "1000 / V",
    "bounds": "a[V - 1]",
    "narrow": "u64(u32(4294967296 - V))",
    "float": "u64(f32Bits((f32(f64(V)) + f32(0.5)) * f32FromBits(u32(0x00800000))))",
}

# Statements around it. The iteration that traps is 777.
SHAPES = {
    "alone": "o[i] = T",
    "before a loop": "x = T\ns = 0\nfor j in 0..3 { s = s + j * i }\no[i] = s + x",
    "before two loops": "x = T\ns = 0\nfor j in 0..3 { s = s + j * i }\nfor j in 0..4 { s = s ^ j }\no[i] = s + x",
    "before a loop in a loop": "x = T\ns = 0\nfor j in 0..3 { for k in 0..2 { s = s + j * k + i } }\no[i] = s + x",
    "before a loop with a branch": "x = T\ns = 0\nfor j in 0..5 { if j & 1 == i & 1 { s = s + j } }\no[i] = s + x",
    "before a loop that stores": "x = T\nfor j in 0..4 { p[i * 4 + j] = x + j }",
    "before a loop that breaks": "x = T\ns = i\nfor j in 0..9 { s = s + j\nif s > 800 { break } }\no[i] = s + x",
    "before a while loop": "x = T\ns = i & 3\nwhile s < 9 { s = s + 2 }\no[i] = s + x",
    "before a branch": "x = T\ns = 1\nif i & 2 == 2 { s = 5 } else { s = i }\no[i] = s + x",
    "in the first branch": "x = i\nif i & 1 == 1 { x = T } else { x = i * 3 }\no[i] = x",
    "in the second branch": "x = i\nif i & 1 == 0 { x = i * 3 } else { x = T }\no[i] = x",
    "in the only branch": "x = i\nif i & 1 == 1 { x = T }\no[i] = x",
    "in a branch before a loop": "x = i\nif i & 1 == 1 { x = T } else { x = i * 3 }\nfor j in 0..3 { x = x * 3 + j }\no[i] = x",
    "in the first turn": "x = i\nfor j in 0..3 { if j == 0 { x = x + T } }\no[i] = x",
    "in the last turn": "x = i\nfor j in 0..3 { if j == 2 { x = x + T } }\no[i] = x",
    "before a break": "x = i\nfor j in 0..3 { x = x + T\nif x > 5 { break } }\no[i] = x",
    "before a continue": "x = T\nif i & 1 == 1 { o[i] = x\ncontinue }\no[i] = 1",
    "in a condition": "if T > 5 { o[i] = 1 } else { o[i] = 2 }",
    "after and": "if i & 1 == 1 && T > 5 { o[i] = 1 } else { o[i] = 2 }",
    "after or": "if i & 1 == 0 || T > 5 { o[i] = 1 } else { o[i] = 2 }",
    "in the limit of a loop": "s = i\nfor j in 0..T & 7 { s = s * 3 + j }\no[i] = s",
    "after the store": "o[i] = i * 3\nx = T\np[i] = x",
    "at the end": "o[i] = i * 3\nif T == 3 { p[i] = 1 }",
    "in a function": "o[i] = CALL",
    "in a function before a loop": "x = CALL\ns = 0\nfor j in 0..3 { s = s + j * i }\no[i] = s + x",
    "in a function at the end": "o[i] = i * 3\nif CALL == 3 { p[i] = 1 }",
}


def shapes_program():
    """A loop for each shape and trap. Arguments: the trap, the first shape, the one after the last, trap or none."""
    lines, calls = [], []
    for trap, value in TRAPS.items():
        # A function takes no array here, so an index can trap only in its argument.
        inside, argument = ("v + 1", value) if trap == "bounds" else (value.replace("V", "v"), "V")
        lines.append(f"fn {trap}(v: u64) -> u64 {{ return {inside} }}")
        calls.append(f'    if name == "{trap}" {{')
        for k, text in enumerate(SHAPES.values()):
            text = re.sub(r"\bT\b", value if "0..T" not in text else f"({value})", text).replace("CALL", f"{trap}({argument})").replace("V", V)
            lines.append(f"fn {trap}{k}(a: u64[], z: u64, mut o: u64[], mut p: u64[]) {{ for i in 0..o.len {{\n{text}\n}} }}")
            calls.append(f"        if from <= {k} && {k} < to {{ {trap}{k}(a, z, mut o, mut p) }}")
            calls.append("        show(o, p)")
        calls.append("    }")
    return "import scan\n" + "\n".join(lines) + """
fn show(o: u64[], p: u64[]) {
    h = 7
    for i in 0..o.len { h = h * 31 + o[i] }
    for i in 0..p.len { h = h * 31 + p[i] }
    print(h)
}
fn main() {
    name = arg(1)
    first = scan.integer(arg(2), 0)
    last = scan.integer(arg(3), 0)
    from = u64(first.value)
    to = u64(last.value)
    a = array(1023)
    for i in 0..a.len { a[i] = i * 7 }
    o = array(1000)
    p = array(4000)
    z = 1
    if arg(4) == "trap" { z = 0 }
""" + "\n".join(calls) + "\n}\n"


class Shapes(unittest.TestCase):
    @needs_device()
    def test_one_iteration_traps_in_every_place(self):
        with tempfile.TemporaryDirectory(prefix="vela-gpu-shapes-") as directory:
            source, every = shapes_program(), str(len(SHAPES))
            cpu, _ = build(source, Path(directory) / "cpu")
            gpu, _ = build(source, Path(directory) / "gpu", gpu=True)
            for trap in TRAPS:
                got = self.compare(cpu, gpu, 0, trap, "0", every, "none")
                places = re.findall(rf"^vela-gpu: dispatch .*place=({trap}\d+) ", got, re.M)
                self.assertEqual(places, [f"{trap}{k}" for k in range(len(SHAPES))])
                for k, shape in enumerate(SHAPES):
                    with self.subTest(trap=trap, shape=shape):
                        got = self.compare(cpu, gpu, 0 if trap == "float" else 70, trap, str(k), str(k + 1), "trap")
                        self.assertRegex(got, rf"(?m)^vela-gpu: fallback .*place={trap}{k} reason=fault")

    def compare(self, cpu, gpu, status, *arguments):
        want = subprocess.run([cpu, *arguments], capture_output=True, text=True, timeout=60)
        self.assertEqual(want.returncode, status, arguments)
        got = subprocess.run([gpu, *arguments], capture_output=True, text=True, timeout=60,
                             env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"))
        self.assertEqual((got.returncode, got.stdout, TRACE.sub("", got.stderr)), (status, want.stdout, want.stderr), arguments)
        return got.stderr


if __name__ == "__main__":
    unittest.main()
