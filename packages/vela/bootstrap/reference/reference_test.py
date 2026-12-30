"""Reproduce the reference compiler from a checkout without C or Rust."""
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
TOOLS = ("sh cat chmod cmp cp dirname flock grep head ln mkdir mktemp mv rm "
         "sha256sum tail touch uname").split()
X86 = platform.machine() == "x86_64" and os.getenv("VELA_REFERENCE_ARM64") != "1"


@unittest.skipUnless(sys.platform == "linux", "Linux ELF checks")
class Reference(unittest.TestCase):
    def assert_static(self, path):
        data = path.read_bytes()
        self.assertEqual(data[:6], b"\x7fELF\x02\x01")
        self.assertEqual(struct.unpack_from("<HH", data, 16), (3, 62 if X86 else 183))
        offset = struct.unpack_from("<Q", data, 32)[0]
        size, count = struct.unpack_from("<HH", data, 54)
        self.assertGreater(count, 0)
        for index in range(count):
            kind, flags = struct.unpack_from("<II", data, offset + index * size)
            self.assertNotIn(kind, (2, 3))  # PT_DYNAMIC and PT_INTERP
            self.assertNotEqual(flags & 3, 3)
        for symbol in (b"__libc_start_main", b"rust_eh_personality", b"__rust_alloc"):
            self.assertNotIn(symbol, data)

    @unittest.skipUnless((ROOT / "packages/vela-http/src/http.vel").is_file(),
                         "requires the pinned HTTP package")
    def test_reference_http(self):
        # Exercise the same source-only boundary as the ordinary compiler,
        # including a real request and response from the last generation.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
        try:
            from selfhost_test import Standalone, MACHINE, audit, executables, loopback
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "reference http"
            env = dict(Standalone().checkout(root), VELA_DRIVER="reference", VELA_STAGE="2")
            self.assertFalse(any(f.suffix in (".rs", ".h", ".c") for f in root.rglob("*")))
            out = root / "out"
            out.mkdir()
            for name in ("server", "client"):
                source = root / "packages/vela-http/examples" / (name + ".vel")
                subprocess.run([root / "vela", "build", source, "-o", out / name],
                               env=env, cwd=root, check=True, timeout=300)
                audit(self, out / name, MACHINE)
            if X86:
                loopback(out)
            else:
                with executables(out, ["client", "server"]) as programs:
                    loopback(programs)

    def test_isolated_stages(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        root = home / "source tree"
        tools = home / "tools"
        tools.mkdir()
        for name in TOOLS:
            (tools / name).symlink_to(shutil.which(name))
        env = dict(PATH=str(tools), HOME=str(home), VELA_DRIVER="reference")
        if not X86 and platform.machine() == "x86_64":
            env["VELA_REFERENCE_ARM64"] = "1"
            (tools / "qemu-aarch64").symlink_to(shutil.which("qemu-aarch64"))
        boot = "packages/vela/bootstrap/"
        seed = boot + ("seed/linux-x86_64/" if X86 else "seed/linux-arm64/")
        for pattern in ("vela", "tools/linux/selfhost.sh", "tools/linux/bootstrap-link.sh",
                        boot + "**/*.vel", boot + "core/*.sh",
                        boot + "core/*.s", seed + "*", "packages/vela/native/*.vel",
                        "packages/vela/src/runtime/*.vel", "packages/vela/src/hostsys_linux.s",
                        "packages/vela/src/inspect/natives.txt", "packages/vela/src/freestanding.s",
                        "examples/islands/*.vel", "examples/wasm/math.vel"):
            for f in ROOT.glob(pattern):
                dest = root / f.relative_to(ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, dest)
        (root / "vela").chmod(0o700)
        self.assertFalse(any(f.suffix in (".rs", ".h", ".c") for f in root.rglob("*")))

        def invoke(*args, status=0):
            p = subprocess.run([root / "vela", *args], env=env, cwd=root,
                               capture_output=True, timeout=300)
            self.assertEqual(p.returncode, status, (args, p.stdout[-500:], p.stderr[-500:]))
            return p.stdout

        inv = root / ".build"
        if X86:
            inv = inv / "x86_64"
        invoke("bootstrap")
        original = (inv / "vela-reference0").read_bytes()
        self.assertNotEqual(original, (inv / "vela-core").read_bytes())
        for stage in range(3):
            driver = inv / f"vela-reference{stage}"
            self.assert_static(driver)
            self.assertEqual(driver.read_bytes(), original)
            env["VELA_STAGE"] = str(stage)
            self.assertIn(b"Pico rises to 2351 m", invoke("run", "examples/islands/main.vel"))
        if not X86:
            invoke("bootstrap-link")
            linker = inv / "vela-link"
            self.assert_static(linker)
            installed = linker.read_bytes()
            env["VELA_LINKER"] = str(linker)
            self.assertIn(b"Pico rises", invoke("run", "examples/islands/main.vel"))
            invoke("build", "examples/islands/main.vel", "-o", linker, status=1)
            env["VELA_LINKER"] = "relative"
            invoke("bootstrap-link", status=1)
            self.assertEqual(installed, linker.read_bytes())
            del env["VELA_LINKER"]
        app = root / "program.vel"
        args = ", ".join(f"x{i}: u64" for i in range(160))
        values = ", ".join(str(i) for i in range(160))
        app.write_text(f"fn last({args}) -> u64 {{ return x0 + x159 }}\n"
                       f"fn main() {{ print(last({values})) }}\n")
        self.assertEqual(invoke("run", app), b"159\n")
        app.write_text(f"fn bad({args}, excess: u64) {{}}")
        self.assertFalse(json.loads(invoke("check", app, "--json", status=1))["ok"])
        app.write_text("fn main() {\n let x = 1;\n print(x)\n}")
        self.assertGreaterEqual(len(json.loads(invoke("check", app, "--json", status=1))["diagnostics"]), 2)
        invoke("build", "examples/wasm/math.vel", "--target", "wasm32-unknown-unknown", "-o", "math.wasm")
        self.assertEqual((root / "math.wasm").read_bytes()[:8], b"\0asm\1\0\0\0")
        for tool in ("vela-core", "vela-bundle", "vela-core-link", "vela-optimize", "vela-wasm", "vela-recover"):
            self.assert_static(inv / tool)
        # Compilation errors in even one of the checked reference passes
        # must stop a rebuild and must not replace the previous generation.
        (root / boot / "flow.vel").write_text("invalid declaration")
        invoke("run", "examples/islands/main.vel", status=1)
        self.assertEqual((inv / "vela-reference2").read_bytes(), original)
        self.assertFalse((root / ".build/vela-linux").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
