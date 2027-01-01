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
# C calls these entries. Bodies without a C stand-in must not be reached.
SHIMS = """
.text
.p2align 2
.globl _k_find
_k_find:
    b .Nfind
.Nfind_body:
    b _find_body
"""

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
        compareFind(data, 0, needle)
        compareFind(data, start, needle)
        compareFind(freeze(data), start, needle)
        if start <= data.len {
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
    // A long needle that almost matches everywhere reaches the Vela body.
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
BODIES = {"findBytes": "modelFind"}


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
