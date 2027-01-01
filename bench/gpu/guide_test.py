#!/usr/bin/env python3
"""Run the example in docs/gpu.md exactly as it is printed there."""
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages/vela/bootstrap/gpu"))
from metal import environment  # noqa: E402

# Surroundings for the step loop in the guide.
STEPS = """fn blur(a: u32[], mut b: u32[]) {
    if a.len != b.len { fail("length") }
    for i in 1..a.len - 1 { b[i] = (a[i - 1] + a[i] + a[i + 1]) / u32(3) }
}
fn main() {
    a = u32s(100000)
    b = u32s(100000)
    for i in 0..a.len { a[i] = u32(i * 7 & 1023) }
%s
    print(u64(a[500]) * 1000 + u64(b[700]))
}
"""
TRACE = re.compile(r"vela-gpu: dispatch kernel=\S+ place=(\S+) n=(\d+) gpu_ns=[1-9]\d* ")


class Guide(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="vela-gpu-guide-")
        self.addCleanup(folder.cleanup)
        text = (ROOT / "docs/gpu.md").read_text()
        programs = re.findall(r"```vela\n(.*?)```", text, re.S)
        self.assertEqual(len(programs), 2)
        self.steps = programs[1]
        self.file = Path(folder.name) / "premultiply.vel"
        self.file.write_text(programs[0])
        # The first output after the program is its result, the next its trace.
        outputs = re.findall(r"```text\n(.*?)```", text, re.S)
        self.result, self.trace = outputs[:2]
        self.decisions, = (o for o in outputs if "[accepted]" in o)

    def run_guide(self, *flags, **settings):
        done = subprocess.run(["./vela", "run", self.file, *flags], cwd=ROOT, env=environment(**settings),
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, self.result)
        return done.stderr

    def test_on_the_cpu(self):
        self.assertNotIn("vela-gpu:", self.run_guide(VELA_GPU="require", VELA_GPU_TRACE="1"))

    @unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "needs Apple Silicon")
    def test_on_the_device(self):
        trace = self.run_guide("--with-gpu", VELA_GPU="require", VELA_GPU_TRACE="1")
        self.assertEqual(TRACE.findall(trace), TRACE.findall(self.trace))
        self.assertIn(" dispatches=2 fallbacks=0 ", trace)

    @unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "needs Apple Silicon")
    def test_explained_loops(self):
        done = subprocess.run([ROOT / "vela", "explain", self.file.name, "--with-gpu"], cwd=self.file.parent,
                              env=environment(), capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout[:len(self.decisions)], self.decisions)

    @unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "needs Apple Silicon")
    def test_steps_wait_once(self):
        file = self.file.with_name("steps.vel")
        file.write_text(STEPS % self.steps)
        runs = [subprocess.run([ROOT / "vela", "run", file, *flags], cwd=ROOT, capture_output=True, text=True,
                               env=environment(VELA_GPU="require", VELA_GPU_TRACE="1"))
                for flags in ((), ("--with-gpu",))]
        self.assertEqual([run.returncode for run in runs], [0, 0], runs[1].stderr)
        self.assertEqual(runs[0].stdout, runs[1].stdout)
        self.assertIn("vela-gpu: batch place=main steps=50 dispatches=100 ", runs[1].stderr)
        self.assertNotIn("place=blur", runs[1].stderr)


if __name__ == "__main__":
    unittest.main()
