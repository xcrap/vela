#!/usr/bin/env python3
"""Run the example in docs/gpu.md exactly as it is printed there."""
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TRACE = re.compile(r"vela-gpu: dispatch kernel=\S+ place=(\S+) n=(\d+) gpu_ns=[1-9]\d* ")


class Guide(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="vela-gpu-guide-")
        self.addCleanup(folder.cleanup)
        text = (ROOT / "docs/gpu.md").read_text()
        programs = re.findall(r"```vela\n(.*?)```", text, re.S)
        self.assertEqual(len(programs), 1)
        self.file = Path(folder.name) / "premultiply.vel"
        self.file.write_text(programs[0])
        # The first output after the program is its result, the next its trace.
        outputs = re.findall(r"```text\n(.*?)```", text, re.S)
        self.result, self.trace = outputs[:2]
        self.decisions, = (o for o in outputs if "[accepted]" in o)

    def run_guide(self, *flags, **settings):
        env = {k: v for k, v in os.environ.items() if not k.startswith("VELA_")}
        done = subprocess.run(["./vela", "run", self.file, *flags], cwd=ROOT, env={**env, **settings},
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
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout[:len(self.decisions)], self.decisions)


if __name__ == "__main__":
    unittest.main()
