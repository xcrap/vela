"""Check the byte search kernels against C loops and against their Vela bodies."""
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/darwin"))
import assembly  # noqa: E402

KERNEL = ROOT / "tools/darwin/native/search.s"
# C calls these entries and stands in for the Vela bodies.
SHIMS = """
.text
.p2align 2
vc_array:
    b _new_array
"""
ENTRIES = {"find": ".Nfind", "find_byte": ".Nfind_byte", "find_last": ".Nfind_last", "count": ".Ncount",
           "equal": ".Nequal", "contains": ".Ncontains", "lines": ".Nline_lengths"}
SHIMS += "".join(f".globl _k_{name}\n_k_{name}:\n    b {entry}\n{entry}_body:\n    b _{name}_body\n"
                 for name, entry in ENTRIES.items())

# Compile the Vela bodies again under other names, where no kernel is hooked,
# and compare them with the public functions in one program.
MODEL = """import scan

fn next(mut seed: u64[]) -> u64 {
    x = seed[0]
    x = x ^ (x << 13)
    x = x ^ (x >> 7)
    x = x ^ (x << 17)
    seed[0] = x
    return (x * 0x2545f4914f6cdd1d) >> 20
}

fn fill(mut seed: u64[], letters: u64, mut out: u8[]) {
    for i in 0..out.len { out[i] = 'a' + next(mut seed) % letters }
}

fn compareFind(data: u8[], start: u64, needle: string) {
    want = modelFind(data, start, needle)
    got = scan.find(data, start, needle)
    if got != want {
        fail("find " + text(got) + " not " + text(want) + " from " + text(start) + " for " + needle)
    }
}

fn compareContains(data: u8[], value: string, needle: string) {
    has = needle.len == 0 || modelFind(data, 0, needle) != data.len
    if contains(value, needle) != has { fail("contains " + needle) }
}

fn compareBytes(data: u8[], start: u64, stop: u64, value: u64) {
    if scan.findByte(data, start, value) != modelFindByte(data, start, value) { fail("findByte") }
    if scan.findLast(data, stop, value) != modelFindLast(data, stop, value) { fail("findLast") }
    if scan.count(data, start, stop, value) != modelCount(data, start, stop, value) { fail("count") }
}

fn compareLines(data: u8[]) {
    got = scan.lineLengths(data)
    want = modelLineLengths(data)
    if got.len != want.len { fail("line count") }
    for i in 0..got.len { if got[i] != want[i] { fail("line length") } }
}

fn compareEqual(a: u8[], b: u8[]) {
    if scan.equal(a, b) != modelEqual(a, b) { fail("equal") }
}

fn hostile(data: u8[], needle: string) {
    n = data.len
    starts = [0, 1, 15, 16, 17, 31, 32, 63, 64, 65, 200]
    for i in starts {
        compareFind(data, i, needle)
        compareFind(data, n + i, needle)
        compareFind(data, n - i, needle)
        compareFind(data, 0 - i, needle)
        compareFind(data, (1 << 63) + i, needle)
        compareFind(data, (1 << 63) - i, needle)
        compareFind(data, n - needle.len + i, needle)
        for value in 95..100 {
            compareBytes(data, i, n + i, value)
            compareBytes(data, n + i, i, value)
            compareBytes(data, n - i, n, value)
            compareBytes(data, 0 - i, n, value)
            compareBytes(data, (1 << 63) + i, (1 << 63) + i, value)
            compareBytes(data, 0, 0 - i, value)
            compareBytes(data, 0, n, value + 256)
            compareBytes(data, 0, n, 0 - value)
            compareBytes(data, 0, n, value + (1 << 32))
        }
    }
}

fn main() {
    seed = array(1)
    seed[0] = unsigned(arg(1))
    for round in 0..3000 {
        letters = 1 + next(mut seed) % 4
        data = heap(next(mut seed) % 300)
        fill(mut seed, letters, mut data)
        small = heap(next(mut seed) % 40)
        fill(mut seed, letters, mut small)
        needle = scan.asText(small)?
        if data.len > small.len && round % 3 != 0 {
            needle = scan.asText(view(data, next(mut seed) % (data.len - small.len), small.len))?
        }
        start = next(mut seed) % (data.len + 2)
        value = scan.asText(data)?
        compareContains(data, value, needle)
        compareContains(data, value, "")
        compareContains(data, value, "a")
        compareContains(data, value, value)
        compareContains(data, value, value + "a")
        compareFind(data, 0, needle)
        compareFind(data, start, needle)
        compareFind(freeze(data), start, needle)
        stop = next(mut seed) % (data.len + 2)
        compareBytes(data, start, stop, 'a' + next(mut seed) % 5)
        for i in 0..data.len { if data[i] == 'a' { data[i] = 10 } }
        compareLines(data)
        copy = heap(data.len)
        copyBytes(mut copy, 0, data, 0, data.len)
        compareEqual(data, copy)
        compareEqual(freeze(data), copy)
        if data.len != 0 {
            at = next(mut seed) % data.len
            copy[at] = copy[at] ^ 64
            compareEqual(data, copy)
            compareEqual(data, view(data, 0, data.len - 1))
            compareEqual(view(data, 0, at), view(copy, 0, at))
            compareLines(view(data, at, data.len - at))
        }
        if start <= data.len {
            compareBytes(view(data, start, data.len - start), 0, data.len - start, 'b')
            compareFind(view(data, start, data.len - start), 0, needle)
            compareFind(view(data, 0, start), start / 2, needle)
        }
        if round % 30 == 0 {
            hostile(data, needle)
            hostile(view(data, data.len / 2, data.len / 3), needle)
            hostile(data, "")
            hostile(data, "a")
            hostile(view(data, data.len, 0), needle)
        }
    }
    // A long needle that almost matches everywhere.
    data = heap(50000)
    for i in 0..data.len { data[i] = 'a' }
    small = heap(900)
    for i in 0..small.len { small[i] = 'a' }
    small[450] = 'b'
    needle = scan.asText(small)?
    compareFind(data, 3, needle)
    data[40000] = 'b'
    compareFind(data, 3, needle)
    compareFind(data, 39551, needle)
    print("ok")
}

fn unsigned(s: string) -> u64 {
    n = 0
    for b in s { n = n * 10 + (b - '0') }
    return n
}
"""
BODIES = {"findBytes": "modelFind", "findByte": "modelFindByte", "findLast": "modelFindLast",
          "countByte": "modelCount", "lineLengths": "modelLineLengths", "equalBytes": "modelEqual"}


class Count(unittest.TestCase):
    def test_dense_views(self):
        # Exercise every tail length around a reduction of 251 groups of
        # 64 bytes. All lanes match, including just outside the view.
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "count.vel"
            path.write_text("""import scan

fn check(data: u8[]) {
    n = data.len
    if scan.count(data, 0, n, 10) != n { fail("dense") }
    if scan.count(data, 0, n + 1, 10) != 0 { fail("past end") }
    if scan.count(data, n, 0, 10) != 0 { fail("reversed") }
    if scan.count(data, 0, n, 266) != 0 { fail("wide byte") }
}

fn main() {
    data = heap(131072 + 80)
    for i in 0..data.len { data[i] = 10 }
    for n in 0..65 {
        start = 1 + n % 15
        check(view(data, start, n))
        check(view(data, start, 251 * 64 - 1 + n))
        check(view(data, start, 131072 - 1 + n))
    }
    print("ok")
}
""")
            run = subprocess.run([ROOT / "vela", "run", path], cwd=ROOT, capture_output=True, timeout=120)
            self.assertEqual((run.returncode, run.stdout), (0, b"ok\n"), run.stderr)


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "requires native Apple Silicon")
class Kernels(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def test_against_c(self):
        source = self.work / "search.s"
        source.write_text("\n".join(assembly.apple(KERNEL.read_text() + SHIMS)) + "\n")
        probe = self.work / "probe"
        subprocess.run(["/usr/bin/clang", "-arch", "arm64", "-O2", "-Wall", "-Werror", source,
                        Path(__file__).with_suffix(".c"), "-o", probe], check=True, timeout=60)
        run = subprocess.run([probe], capture_output=True, text=True, timeout=240)
        print(run.stdout, end="", flush=True)
        self.assertEqual(run.returncode, 0, run.stderr[-6000:])

    def test_against_vela(self):
        managed = (ROOT / "packages/vela/src/runtime/managed.vel").read_text()
        source = MODEL
        for name, model in BODIES.items():
            body = re.search(rf"^fn {name}\(.*?^}}\n", managed, re.M | re.S)[0]
            source += "\n" + body.replace(f"fn {name}(", f"fn {model}(")
        path, app = self.work / "model.vel", self.work / "model"
        path.write_text(source)
        env = dict(os.environ, VELA_DRIVER="self-hosted")
        subprocess.run([ROOT / "vela", "build", path, "-o", app], cwd=ROOT, env=env, check=True, timeout=120)
        names = subprocess.check_output(["/usr/bin/nm", app], text=True)
        for entry in re.findall(r"^// hook \S+ (\S+)$", KERNEL.read_text(), re.M):
            self.assertIn(f" t {entry}_body\n", names)
        for seed in (1, 20270101, 987654321):
            run = subprocess.run([app, str(seed)], capture_output=True, text=True, timeout=60)
            self.assertEqual((run.returncode, run.stdout), (0, "ok\n"), run.stderr)

    def test_source(self):
        code = "\n".join(line.split("//")[0] for line in KERNEL.read_text().splitlines())
        # Darwin reserves x18 and can clear it at any time.
        self.assertIsNone(re.search(r"\b[xw](1[89]|2\d)\b", code))
        self.assertIsNone(re.search(r"\b[vqdshb](8|9|1[0-5])\b", code))


if __name__ == "__main__":
    unittest.main(verbosity=2)
