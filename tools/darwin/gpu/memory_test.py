"""Check how Vela arrays reach Metal buffers on a real device."""
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
FLAGS = ["-arch", "arm64", "-O2", "-fobjc-arc", "-Wall", "-Wextra", "-Werror",
         "-mmacosx-version-min=11.0", "-DVELA_GPU_TEST"]


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "needs Apple Silicon")
class Memory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory(prefix="vela gpu memory ")
        cls.addClassCleanup(work.cleanup)
        cls.driver = Path(work.name) / "driver"
        sources = [HERE / name for name in ("memory_test.m", "memory.m", "buffers.m")]
        subprocess.run(["/usr/bin/clang", *FLAGS, *sources, "-framework", "Metal",
                        "-framework", "Foundation", "-o", cls.driver], check=True)

    def run_case(self, name):
        # Metal stops the process at the first misuse of its API.
        env = dict(os.environ, MTL_DEBUG_LAYER="1", MTL_DEBUG_LAYER_ERROR_MODE="assert")
        done = subprocess.run([self.driver, name], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])


# "unannounced" breaks the rules on purpose, to show that "announced" would
# notice stale pages.
for name in ("unaligned", "partial", "sizes", "overlapping", "reuse", "eviction", "announced",
             "unannounced", "rollback", "replay", "failures", "literals", "footprint", "leaks",
             "sliding", "forked"):
    setattr(Memory, "test_" + name, lambda self, name=name: self.run_case(name))


if __name__ == "__main__":
    unittest.main()
