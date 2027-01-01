"""Plan loops behind long chains of names, each of which reads the two before.

    python3 -B packages/vela/bootstrap/gpu/chain_test.py

The planner follows names back to their values in many places. A search that
forgets where it has been does twice the work for each name of such a chain, so
60 names would keep it busy for centuries. Each position below is a place where
such a search starts. This needs no GPU.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import unittest

from metal import environment
from plan_test import ROOT, TOOLS

NAMES = 60
LAST, SECOND = f"v{NAMES}", f"v{NAMES - 1}"
# Seconds for all positions of one form. They take about half of one together.
LIMIT = 20
# How a name follows from the two before, which are A and B.
FORMS = ("A + A", "A + B", "A * A", "A & A", "A | B", "A - B", "A ^ A", "A / (B | 1)", "A % (B | 1)", "A >> (B & 3)", "A << (B & 3)",
         "3 * A + A", "A + a[A & 7]", "twice(A, A)", "u64(u32(A & 1023)) + A", "u64(i64(A) + i64(A))")
# Enough work for a dispatch, and then the last name of the chain in every
# place of a statement. CHAIN stands inside of the loop or in front of it.
WORK = "t = a[i % a.len]\n for r in 0..40 { t = t * 31 + (t >> 7) + r }\n"
INSIDE = {
    "value": "out[i] = t + VN", "own element": "out[i] = out[i] + t + VN", "index": "out[i] = t + a[VN]", "masked index": "out[i] = t + a[VN & 7]",
    "index with a counter": "out[i] = t + a[i + VN]", "limit": "for j in 0..VN { t = t * 3 + j }\n out[i] = t",
    "masked limit": "for j in 0..VN & 7 { t = t * 3 + j }\n out[i] = t", "start": "for j in VN & 7..9 { t = t * 3 + j }\n out[i] = t",
    "index of an inner loop": "for j in 0..3 { t = t + a[VN + j] }\n out[i] = t", "product in an index": "for j in 0..3 { t = t + a[VN * j + i] }\n out[i] = t",
    "condition": "if VN > i { t = t + 3 }\n out[i] = t", "condition of a store": "if VN > i { out[i] = t }", "comparison": "if VN < VM { t = t + 1 }\n out[i] = t",
    "condition of a loop": "if VN > i { for j in 0..3 { t = t * 3 + j } }\n out[i] = t", "while": "q = VN\n while q > 0 { q = q >> 1\n t = t + q }\n out[i] = t",
    "limit of a while": "q = 0\n while q < VN & 7 { q = q + 1\n t = t + q }\n out[i] = t", "break": "for j in 0..9 { if j > VN { break }\n t = t * 3 + j }\n out[i] = t",
    "continue": "if VN > 3 { continue }\n out[i] = t", "divisor": "out[i] = t / VN", "remainder": "out[i] = t % VN", "shift": "out[i] = t >> VN",
    "byte": "z[i] = VN + (t & 1)", "byte that fits": "z[i] = VN & 255", "u32": "w[i] = u32(VN) ^ u32(t & 7)", "f32": "x[i] = f32(f64(VN)) + f32(f64(t & 7))",
    "argument": "out[i] = twice(VN, t)", "guarded index": "if VN < a.len { t = t + a[VN] }\n out[i] = t", "guarded sum": "if VN + i < a.len { t = t + a[i + VN] }\n out[i] = t",
    "assigned again": "s = 1\n s = VN\n out[i] = t + s", "signed": "out[i] = u64(i64(t) * i64(VN))", "combined": "total = total + (t ^ VN)", "smallest": "if VN & 1023 < least { least = VN & 1023 }"}
SIZES = {"z[": "z", "w[": "w", "x[": "x"}
ONE, OTHER = "for i in 0..out.len { out[i] = out[i] * 3 + a[i % a.len] }", "for i in 0..a.len { a[i] = a[i] * 5 + i }"
# The same for whole loops and for loops over time steps.
AROUND = {
    "end": "for i in 0..VN { WORK out[i] = t }", "first": "for i in VN..out.len { WORK out[i] = t }", "stride": "for i in 0..k { WORK out[i * VN] = t }",
    "offset": "for i in 0..k { WORK out[i + VN] = t + a[i + VN] }", "two offsets": "for i in 0..k { WORK out[i + VN] = t + a[i + VM] }", "stride and offset": "for i in 0..k { WORK out[i * VN + VM] = t }",
    "modulus": "for i in 0..k { WORK out[i] = t + a[(i + VN) % k] }", "columns": "for i in 0..k { for j in 0..VN { out[i * VN + j] = a[j] * 3 + a[i] * 5 } }",
    "rows": "for i in 0..VN { for j in 0..k { out[i * k + j] = a[j] * 3 + a[i] * 5 } }", "offset of rows": "for i in 0..k { for j in 0..k { out[VN + i * k + j] = a[j] * 3 + a[i] * 5 } }",
    "argument of a loop": "fill(mut out, VN)", "two arguments of a loop": "copy(a, mut out, VN, VM, k)", "length": "few = array(VN & 7)\n for i in 0..k { WORK out[i] = t + few[i % few.len] }",
    "end of the steps": "for step in 0..VN { ONE\n OTHER }", "start of the steps": "for step in VN..k { ONE\n OTHER }", "steps in a while": "q = VN\n while q > 0 { q = q - 1\n ONE\n OTHER }"}
STEPS = {
    "branch in a step": "if VN > 3 { out[0] = 1 }\n OTHER", "return in a step": "if VN == step { return }\n OTHER", "value in a step": "for i in 0..a.len { a[i] = a[i] * 5 + VN }",
    "end in a step": "for i in 0..VN { a[i] = a[i] * 5 + i }", "argument in a step": "fill(mut out, VN)", "offset in a step": "for i in 0..k { a[i + VN] = a[i + VN] * 5 + 1 }",
    "limit in a step": "for i in 0..a.len { t = a[i]\n for j in 0..VN & 3 { t = t * 5 + VN }\n a[i] = t }"}
HEAD = """fn twice(p: u64, q: u64) -> u64 { return p + q }
fn fill(mut out: u64[], n: u64) { for i in 0..out.len { out[i] = (n + i) * 7 ^ (n >> 3) } }
fn copy(a: u64[], mut out: u64[], n: u64, m: u64, k: u64) { for i in 0..k { out[i + n] = a[i + m] * 7 + (a[i] >> 3) } }
"""
PARAMETERS = "mut a: u64[], k: u64, mut out: u64[], mut z: u8[], mut w: u32[], mut x: f32[]"


def chain(first, form):
    names = [f"v0 = {first}", "v1 = v0 + 1"]
    return "\n ".join(names + [f"v{at} = " + re.sub(r"\b[AB]\b", lambda found: f"v{at - 1 - (found[0] == 'B')}", form) for at in range(2, NAMES + 1)]) + "\n "


def positions(form):
    """The body of a function for each position."""
    def put(text):
        for name, value in {"WORK": WORK, "ONE": ONE, "OTHER": OTHER, "VN": LAST, "VM": SECOND}.items():
            text = re.sub(rf"\b{name}\b", value, text)
        return text
    inner, outer = chain("i + k", form), chain("k", form)
    for name, text in INSIDE.items():
        loop = f"for i in 0..{SIZES.get(text[:2], 'out')}.len {{ "
        head, tail = ("total = 0\n least = 1000\n ", "\n out[0] = total + least") if name in ("combined", "smallest") else ("", "")
        yield f"{name}, chain in the loop", head + loop + WORK + inner + put(text) + " }" + tail
        yield f"{name}, chain before the loop", head + outer + loop + WORK + put(text) + " }" + tail
    for name, text in AROUND.items():
        yield name, outer + put(text)
    for name, text in STEPS.items():
        yield f"{name}, chain in the step", put("for step in 0..3 { ONE\n ") + outer + put(text) + " }"
        yield f"{name}, chain before the steps", outer + put("for step in 0..3 { ONE\n " + text + " }")


def program(bodies):
    return HEAD + "".join(f"fn work{at}({PARAMETERS}) {{\n {body}\n}}\n" for at, body in enumerate(bodies)) + "fn main() { print(1) }\n"


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "requires Apple Silicon")
class Chain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name).resolve()
        start = cls.work / "start.vel"
        start.write_text("fn main() {\n    a = u32s(100)\n    for i in 0..a.len { a[i] = u32(i) * u32(3) }\n}\n")
        # This also builds the planner, which the test runs directly.
        subprocess.run([ROOT / "vela", "build", start, "--with-gpu", "-o", cls.work / "start"], check=True, capture_output=True, env=environment())

    def plan(self, bodies):
        """The functions with a loop for the device, or None after the limit."""
        with tempfile.TemporaryDirectory(dir=self.work) as work:
            source, *outputs = [Path(work) / name for name in ("p.vel", "flat.vel", "out.vel", "out.s", "out.report")]
            source.write_text(program(bodies))
            done = subprocess.run([TOOLS / "vela-bundle", "--hosted", ROOT, source], capture_output=True, timeout=60)
            if done.returncode == 0:
                outputs[0].write_bytes(done.stdout)
                try:
                    done = subprocess.run([TOOLS / "vela-gpu", *outputs], capture_output=True, timeout=LIMIT)
                except subprocess.TimeoutExpired:
                    return None
            if done.returncode:
                raise AssertionError(done.stdout.decode() + done.stderr.decode())
            return {found[1] for found in re.finditer(r"^\d+ accepted \S+ (\w+):", outputs[3].read_text(), re.M)}

    def test_every_position(self):
        cases = {form: dict(positions(form)) for form in FORMS}
        with ThreadPoolExecutor(3) as pool:
            plans = dict(zip(cases, pool.map(lambda form: self.plan(cases[form].values()), cases)))
        for form, bodies in cases.items():
            with self.subTest(form):
                if plans[form] is None:
                    slow = [name for name, body in bodies.items() if self.plan([body]) is None]
                    self.fail(f"the planner needs more than {LIMIT} s with the chain in: {slow or 'all positions together'}")
                # A loop that is refused early would show nothing.
                inner = {"argument of a loop": "fill", "two arguments of a loop": "copy"}
                without = [name for at, name in enumerate(bodies) if inner.get(name, f"work{at}") not in plans[form]]
                self.assertEqual(without, [])


if __name__ == "__main__":
    unittest.main()
