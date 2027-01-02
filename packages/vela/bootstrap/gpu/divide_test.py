"""Divide constants just below 2^32 by unknown numbers on the device.

    python3 -B packages/vela/bootstrap/gpu/divide_test.py

Metal's compiler gets C / x and C % x wrong if it knows C and divides in 32
bits, for each C from 2^32 - 1 down to about 2^32 - 129. See semantics.md. So
the shader hides every dividend. A shape that happens to be right on one Mac
may be wrong on the next, and it does not matter whether the program spells C
as a literal. This test therefore also looks at the text, without a device.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from library_test import Image
from metal import environment, needs_device
from plan_test import ROOT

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
        body = text[text.index("\n// "):]
        # Divisors are never literals here.
        signs = re.findall(r"(.{9}) [/%] |vela_(?:divide|remainder)\((.*?),", body)
        self.assertGreater(len(signs), 2 * MANY)
        open = [one or other for one, other in signs if "^ zero" not in one + other]
        self.assertEqual((len(open), open[:3]), (0, []))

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


if __name__ == "__main__":
    unittest.main()
