"""Indices that subtract something, on the device and on the CPU.

    python3 -B packages/vela/bootstrap/gpu/address_test.py

Metal's compiler gets the address of bytes[(n - 1ul) - ulong(j)] wrong in some
kernels. The load then gives another element or zero, and a store misses its
place, both without a fault. See "Subtractions in an address" in
semantics.md. Every form here runs in the quick and in the checked version.
"""
from pathlib import Path
import random
import re
import subprocess
import tempfile
import unittest

from metal import environment, needs_device
import quick_test
from shader_test import ROOT, Program

THREADS = 400
COUNT = "(w[i + 2] - a[i]) % 6"
# J is a number below 6 that counts 32 bits wide. N stands for the first index
# that belongs to a thread. Each form stays in its block of 24 elements.
FORMS = {
    "plain": ("N + 7 - J", ""),
    "chain": ("N + 23 - 1 - J", ""),
    "product": ("N + 20 - 3 * J", ""),
    "bits": ("N + 7 - (J ^ 1)", ""),
    "negative": ("N + 7 + (0 - J)", ""),
    "large": ("N + 7 + J * 18446744073709551615", ""),
    "factors": ("N + 7 + J * 3 * 5 * 17 * 257 * 641 * 65537 * 6700417", ""),
    "factor": ("less * 6700417 + N + 7", "less = J * 3 * 5 * 17 * 257 * 641 * 65537"),
    "base": ("base - J", "base = N + 7"),
    "name": ("place", "place = N + 7 - J"),
    "twice": ("other + 1", "place = N + 7 - J\n            other = place"),
    "signed": ("u64(i64(N + 7) - i64(J))", ""),
    "rounded": ("(N + 7 - J) / 2 * 2", ""),
    "rest": ("N + (i + 7 - J) % 24", ""),
    "known": ("N + a[i] % 12 - (7 - J) + 7", ""),
}
COUNTERS = {
    "loop": ("j", f"for j in 0..{COUNT} {{", ""),
    "own": ("u64(own)", f"own = u32(0)\n        end = u32({COUNT})\n        while own < end {{", "own = own + u32(1)"),
    "loaded": ("u64(b[i + j] & u32(3))", f"for j in 0..{COUNT} {{", ""),
}
KINDS = {"u8": ("w", "bytes", "V & 255"), "u32": ("b", "halves", "u32(V & 65535)"), "u64": ("a", "words", "V"), "f32": ("x", "reals", "f32FromBits(u32(V & 65535) + u32(1065353216))")}
VALUE = {"u8": "E", "u32": "u64(E)", "u64": "E", "f32": "u64(f32Bits(E))"}
INPUTS = ("w: u8[], a: u64[], b: u32[], x: f32[], mut out: u64[], mut bytes: u8[], mut halves: u32[], mut words: u64[], mut reals: f32[]")


def function(name, form, counter, kind, stores):
    index, before = FORMS[form]
    j, head, step = COUNTERS[counter]
    array, target, item = KINDS[kind]
    if stores:
        work = f"{target}[{index}] = {item.replace('V', '(i + j1 * 7)')}"
        work = work.replace("j1", j)
    else:
        work = "s = s * 31 + " + VALUE[kind].replace("E", f"{array}[{index}]")
    lines = "\n            ".join(line for line in (before, work, step) if line)
    text = f"fn {name}({INPUTS}) {{\n    for i in 0..out.len {{\n        s = 0\n        {head}\n            {lines}\n        }}\n        out[i] = s\n    }}\n}}\n"
    return re.sub(r"\bJ\b", j, re.sub(r"\bN\b", "24 * i" if stores else "i", text))


def shapes():
    for stores in (False, True):
        for form in FORMS:
            for counter in COUNTERS:
                yield form, counter, "u8", stores
        for form in ("plain", "chain", "name"):
            for counter in ("loop", "own"):
                for kind in ("u32", "u64", "f32"):
                    yield form, counter, kind, stores


def values():
    r = random.Random(312)
    a = [r.randrange(300) if r.random() < 0.5 else r.getrandbits(64) for _ in range(THREADS + 64)]
    return [[r.randrange(256) for _ in range(THREADS + 64)], a, [r.getrandbits(32) for _ in range(THREADS + 64)],
            [0x3F800000 + r.getrandbits(20) for _ in range(THREADS + 64)], [5] * THREADS, [7] * 24 * THREADS, [7] * 24 * THREADS, [7] * 24 * THREADS, [0x40400000] * 24 * THREADS]


# The same with the real planner, which accepts a loop only if its threads stay
# apart.
PROGRAM = """
fn turned(w: u8[], mut o: u8[]) {
    for i in 0..o.len / 8 { for j in 0..8 { o[i * 8 + 7 - j] = w[i * 8 + j] } }
}
// The u32 argument keeps this index out of 32 bits in the quick version. Seven
// of eight bytes went 4 GiB too far, outside of the array.
fn mirror(x: u8[], last: u32, mut z: u8[]) {
    for y in 0..x.len / 8 {
        for c in 0..8 { z[y * 8 + u64(last) - c] = x[y * 8 + c] }
    }
}
// The comparison of two f32 numbers decides whether the byte is stored.
fn nearby(f: f32[], x: u8[], mut z: u8[]) {
    for i in 0..z.len { if f[i] < f32(9.0) { z[i] = x[i - u64(x[i])] } }
}
// Metal knows that this index fits into 32 bits, so cutting it hid nothing.
fn known(w: u8[], a: u64[], mut z: u8[]) {
    for i in 0..a.len { if a[i] > 7 { z[i] = w[a[i] % 5000 - (90 - i % 9) + 900] } }
}
// This index has 32 bits in the quick version and never wraps. But without the
// 500 it can be below zero, and then the load went wrong.
fn short(x: u8[], g: u32[], mut z: u8[]) {
    for i in 0..z.len {
        s = 0
        for c in 0..6 { s = s * 31 + x[u64(g[i] & u32(7)) + (u64(g[i] & u32(4095)) + 500 - (i % 9 ^ 1))] }
        z[i] = s & 255
    }
}
fn lastOnes(w: u8[], a: u64[], mut out: u64[]) {
    for i in 0..out.len {
        end = u32((w[i] - a[i]) % 6)
        own = u32(0)
        s = 0
        while own < end {
            s = s * 31 + w[i + 7 - u64(own)]
            own = own + u32(1)
        }
        out[i] = s
    }
}
fn main() {
    n = 80000
    w = heap(n + 8)
    a = array(n)
    o = heap(n)
    out = array(n)
    z = heap(n + 8)
    y = heap(n)
    f = f32s(n)
    // The first bytes stay zero, so that none names an element before the array.
    for i in 256..w.len { w[i] = (i * 11400714819323198485 >> 40) & 255 }
    for i in 0..n { f[i] = f32(f64(i & 15)) }
    for i in 0..n { a[i] = i * 6148914691236517205 >> (i & 31) }
    turned(w, mut o)
    lastOnes(w, a, mut out)
    mirror(w, u32(7), mut z)
    nearby(f, w, mut y)
    k = heap(n)
    known(w, a, mut k)
    g = u32s(n)
    for i in 0..n { if i % 3 == 0 { g[i] = u32(a[i] & 4294967295) } }
    b = heap(n)
    short(w, g, mut b)
    h = 0
    for i in 0..n { h = h * 31 + b[i] * 16777216 + z[i] * 65536 + y[i] * 256 + k[i] }
    print(h)
    h = 0
    for x in o { h = h * 31 + x }
    print(h)
    h = 0
    for x in out { h = h * 31 + x }
    print(h)
}
"""


@needs_device()
class Addresses(unittest.TestCase):
    compare, arguments, values = quick_test.Walks.compare, quick_test.Walks.arguments, quick_test.Walks.values

    def test_every_form(self):
        quick = 0
        given = values()
        everything = list(shapes())
        # A longer program exceeds a limit of the compiler for one function.
        for start in range(0, len(everything), 6):
            part = everything[start:start + 6]
            program = Program("".join(function(f"c_{i}", *shape) for i, shape in enumerate(part)))
            for i, shape in enumerate(part):
                want = program.on_cpu(f"c_{i}", given)
                quick += THREADS - program.unfinished(f"c_{i}", given, THREADS)
                for version in (None, "checked"):
                    with self.subTest(shape=shape, version=version or "quick"):
                        faults, got = program.on_device(f"c_{i}", given, THREADS, version=version)
                        self.assertEqual(set(faults), {0})
                        wrong = sum(x != y for one, other in zip(got, want) for x, y in zip(one, other))
                        self.assertEqual(wrong, 0, "elements differ from the CPU")
        # Otherwise this would compare the checked version twice.
        self.assertGreater(quick, THREADS * len(everything) // 3)

    def test_guard_is_necessary(self):
        """The forms do show the fault, as long as this Mac's Metal has it."""
        given = values()
        for stores in (False, True):
            program = Program(function("c_0", "plain", "own", "u8", stores) + function("c_1", "chain", "own", "u8", stores))
            wrong = 0
            for name in ("c_0", "c_1"):
                want = program.on_cpu(name, given)
                _, got = program.on_device(name, given, THREADS, version="unguarded")
                wrong += sum(x != y for one, other in zip(got, want) for x, y in zip(one, other))
            print(f"{'stores' if stores else 'loads'} without the guard: {wrong} wrong elements")
            if wrong == 0:
                self.skipTest("this Mac's Metal calculates these addresses correctly")

    def test_complete_program(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "program.vel"
            source.write_text(PROGRAM)
            runs = []
            for options, settings in (([], {}), (["--with-gpu"], {"VELA_GPU": "require", "VELA_GPU_TRACE": "1"})):
                target = Path(directory) / f"program{len(runs)}"
                subprocess.run([ROOT / "vela", "build", source, *options, "-o", target], env=environment(), check=True, capture_output=True)
                runs.append(subprocess.run([target], env=environment(**settings), capture_output=True, text=True, timeout=60))
            self.assertEqual([run.returncode for run in runs], [0, 0], runs[1].stderr)
            self.assertEqual(runs[1].stdout, runs[0].stdout)
            places = re.findall(r"^vela-gpu: dispatch .*place=(\w+)", runs[1].stderr, re.M)
            self.assertLessEqual({"turned", "lastOnes", "mirror", "nearby", "known", "short"}, set(places), runs[1].stderr)

    def test_walk_that_found_it(self):
        program = Program(quick_test.HELPERS + quick_test.Walk("walk 312", True).function("c_312"))
        for trial in range(3):
            with self.subTest(trial=trial):
                self.compare(program, "c_312", random.Random(f"312 {trial}"), [0, 0, 0, 0])


if __name__ == "__main__":
    unittest.main()
