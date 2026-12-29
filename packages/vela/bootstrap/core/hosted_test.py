"""Audit hosted links with a prepared driver and two builds of the Vela linker."""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "packages/vela-http"
sys.path.insert(0, str(ROOT / "packages/vela/tests"))
from hosted_http import audit
sys.path.insert(0, str(PACKAGE / "tests"))
from arm64 import executables
from static_api import loopback


class Hosted(unittest.TestCase):
    def test_examples(self):
        # The driver is still Rust. Check exactly the boundary after it
        # and both versions of the linker have been prepared.
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            tools = folder / "tools"
            tools.mkdir()
            env = dict(os.environ, PATH=str(tools), TMPDIR=work, QEMU_LD_PREFIX="/")
            if platform.machine() != "aarch64":
                (tools / "qemu-aarch64").symlink_to(Path(shutil.which("qemu-aarch64")).resolve())
            for tool in ("vela-linux", "vela-link", "vela-core-link"):
                shutil.copy2(ROOT / ".build" / tool, folder / tool)
            outputs = []
            for linker in ("vela-link", "vela-core-link"):
                env["VELA_LINKER"] = str(folder / linker)
                dest = folder / (linker + "-output")
                dest.mkdir()
                outputs.append(dest)
                for source in sorted((PACKAGE / "examples").glob("*.vel")):
                    exe = dest / source.stem
                    subprocess.run([folder / "vela-linux", "build", source, "--no-foreign", "-o", exe],
                                   check=True, env=env, cwd=folder, timeout=180)
                    audit(self, exe)
                    if len(outputs) == 2:
                        self.assertEqual((outputs[0] / exe.name).read_bytes(), exe.read_bytes(), exe.name)
            with executables(outputs[-1], ["client", "server"]) as run:
                loopback(run)


if __name__ == "__main__":
    unittest.main(verbosity=2)
