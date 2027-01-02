"""Check how Vela arrays reach Metal buffers on a real device."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "packages/vela/bootstrap/gpu"))
from metal import environment, needs_device  # noqa: E402

FLAGS = ["-arch", "arm64", "-O2", "-fobjc-arc", "-Wall", "-Wextra", "-Werror",
         "-mmacosx-version-min=11.0", "-DVELA_GPU_TEST"]

# Arrays above and below 1 MiB die in every round. The runtime unmaps or
# reuses their addresses for arrays of another size.
CHURN = """
fn scale(a: u32[], mut out: u32[]) {
    for i in 0..a.len { out[i] = a[i] * u32(3) + u32(1) }
}
fn bump(mut a: u32[], by: u32) {
    for i in 0..a.len { a[i] = a[i] + by }
}
fn words(a: u64[], mut out: u64[]) {
    for i in 0..a.len { out[i] = a[i] * 5 + 7 }
}
fn mapped(n: u64, seed: u64) -> u64 {
    a = u32s(n)
    b = u32s(n)
    for i in 0..n { a[i] = u32((i * 7 + seed) % 1000003) }
    scale(a, mut b)
    bump(mut b, u32(seed))
    sum = 0
    for i in 0..n { sum = sum + u64(b[i]) * (i % 13 + 1) }
    return sum
}
fn inside(n: u64, seed: u64) -> u64 {
    a = array(n)
    b = array(n)
    for i in 0..n { a[i] = i * seed }
    words(a, mut b)
    sum = 0
    for i in 0..n { sum = sum + b[i] }
    return sum
}
fn main() {
    total = 0
    for r in 0..60 {
        total = total * 31 + mapped(262000 + (r % 7) * 90001, r)
        total = total * 31 + inside(20000 + (r % 5) * 3000, r)
    }
    print(total)
}
"""

# The second update reads past the end of t for the last element only. The
# CPU must then start from the values that the first update left.
TRAP = """
fn bump(mut a: u32[], limit: u64, t: u32[]) {
    for i in 0..a.len { a[i] = a[i] + t[u64(a[i]) % limit] }
}
fn main() {
    a = u32s(3000000)
    t = u32s(1000)
    for i in 0..a.len { a[i] = u32(i % 999) }
    for i in 0..1000 { t[i] = u32(i + 1) }
    bump(mut a, 999, t)
    sum = 0
    for i in 0..a.len { sum = sum + u64(a[i]) * (i % 7 + 1) }
    print(sum)
    a[2999999] = u32(1000)
    bump(mut a, 1001, t)
    print("unreachable")
}
"""


@needs_device()
class Memory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory(prefix="vela gpu memory ")
        cls.addClassCleanup(work.cleanup)
        cls.work = Path(work.name)
        for driver in "memory_test", "memory_batch_test":
            sources = [HERE / name for name in (driver + ".m", "memory.m", "buffers.m")]
            subprocess.run(["/usr/bin/clang", *FLAGS, *sources, "-framework", "Metal",
                            "-framework", "Foundation", "-o", cls.work / driver], check=True)

    def run_case(self, name, driver="memory_test"):
        # Metal stops the process at the first misuse of its API.
        env = dict(os.environ, MTL_DEBUG_LAYER="1", MTL_DEBUG_LAYER_ERROR_MODE="assert")
        # "leaks" took 95 s on a Mac of GitHub.
        done = subprocess.run([self.work / driver, name], env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])


# "unannounced" breaks the rules on purpose, to show that "announced" would
# notice stale pages.
for name in ("unaligned", "partial", "sizes", "overlapping", "reuse", "eviction", "announced",
             "unannounced", "rollback", "limit", "replay", "failures", "literals", "pressure",
             "footprint", "leaks", "sliding", "forked"):
    setattr(Memory, "test_" + name, lambda self, name=name: self.run_case(name))
for name in "steps", "rollback", "find", "proof", "vanished", "refused":
    setattr(Memory, "test_batch_" + name,
            lambda self, name=name: self.run_case(name, "memory_batch_test"))


@needs_device()
class Programs(unittest.TestCase):
    """The same source with and without the device, through the real runtime."""

    def compare(self, source, mode):
        with tempfile.TemporaryDirectory(prefix="vela gpu memory ") as work:
            path = Path(work) / "program.vel"
            path.write_text(source)
            runs = []
            for name, options in ("cpu", []), ("gpu", ["--with-gpu"]):
                exe = Path(work) / name
                subprocess.run([ROOT / "vela", "build", path, *options, "-o", exe],
                               check=True, capture_output=True, env=environment())
                env = environment(VELA_GPU=mode, VELA_GPU_TRACE="1")
                runs.append(subprocess.run([exe], env=env, capture_output=True, text=True, timeout=60))
        cpu, gpu = runs
        self.assertEqual((gpu.returncode, gpu.stdout), (cpu.returncode, cpu.stdout), gpu.stderr)
        return cpu, [line for line in gpu.stderr.splitlines() if line.startswith("vela-gpu: ")]

    def test_reused_addresses(self):
        cpu, trace = self.compare(CHURN, "require")
        self.assertEqual(cpu.returncode, 0)
        for place, shared in ("scale", 2), ("bump", 1), ("words", 2):
            lines = [line for line in trace if f" place={place} " in line]
            self.assertEqual(len(lines), 60)
            for line in lines:
                self.assertIn("vela-gpu: dispatch ", line)
                self.assertIn(f" zero_copy={shared} ", line)

    def test_trap_after_an_update_in_place(self):
        cpu, trace = self.compare(TRAP, "force")
        self.assertEqual(cpu.returncode, 70)
        self.assertEqual(cpu.stderr, "index 1000, length 1000\n")
        bumps = [line for line in trace if " place=bump " in line]
        self.assertEqual(len(bumps), 2)
        self.assertIn(" zero_copy=1 copied_bytes=12004000", bumps[0])
        self.assertIn(" reason=fault code=1", bumps[1])


if __name__ == "__main__":
    unittest.main()
