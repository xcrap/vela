"""Build a native Apple app on macOS and exercise packaging failures on any host."""
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAME = "Pico & Café"
IDENTIFIER = "org.example.pico"


class Packaging(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="vela app ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.tools = self.root / "tools/darwin"
        self.tools.mkdir(parents=True)
        self.bundle = self.root / "Island trip.app"
        self.source = self.root / "my main.vel"
        self.source.touch()
        self.resource = self.root / "trip map.png"
        self.resource.write_bytes(b"\x89PNG\0\xff")
        self.script = self.tools / "app.sh"
        self.script.write_bytes((HERE / "app.sh").read_bytes())
        self.env = dict(PATH=str(self.tools) + os.pathsep + os.defpath, HOME=str(self.root))

        def stub(path, body):
            path.write_text(f"#!{sys.executable}\n" + body)
            path.chmod(0o755)

        stub(self.tools / "uname", 'print("Darwin arm64")\n')
        stub(self.root / "vela", """from pathlib import Path
import os, sys
cmd, source, mode, option, out = sys.argv[1:]
assert (cmd, mode, option) == ("build", "--self-hosted", "-o")
assert Path(source).name == "my main.vel"
Path(out).write_text("executable")
Path(out).chmod(0o755)
if os.getenv("FAIL") == "build":
    sys.exit(1)
""")
        stub(self.tools / "plutil", """from pathlib import Path
import os, plistlib, sys
if os.getenv("FAIL") == "plist":
    sys.exit(1)
cmd = sys.argv[1:-1]
path = Path(sys.argv[-1])
if cmd == ["-create", "xml1"]:
    data = {}
elif cmd == ["-lint"]:
    plistlib.loads(path.read_bytes())
    sys.exit(0)
else:
    op, key, kind, value = cmd
    assert (op, kind) == ("-insert", "-string")
    data = plistlib.loads(path.read_bytes())
    assert key not in data
    data[key] = value
path.write_bytes(plistlib.dumps(data))
""")
        stub(self.tools / "codesign", """from pathlib import Path
import os, sys
app = Path(sys.argv[-1])
assert app.suffix == ".app"
contents = app / "Contents"
assert (contents / "Info.plist").is_file()
signature = contents / "_CodeSignature"
if sys.argv[1:-1] == ["--force", "--sign", "-", "--timestamp=none"]:
    assert os.getenv("FAIL") != "sign"
    signature.mkdir()
elif sys.argv[1:-1] == ["--verify", "--strict", "--verbose=4"]:
    assert os.getenv("FAIL") != "verify"
    assert signature.is_dir()
    if os.getenv("FAIL") == "race":
        other = Path(os.environ["OUTPUT"])
        other.mkdir()
        (other / "original").touch()
else:
    sys.exit(1)
""")

    def invoke(self, *extra, name=NAME, bundle_id=IDENTIFIER, output=None, success=False):
        result = subprocess.run(["sh", self.script, self.source.name, "--name", name,
                                 "--id", bundle_id, "-o", output or self.bundle.name, *extra],
                                cwd=self.root, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, success, (result.stdout, result.stderr))
        self.assertFalse(list(self.root.glob(".vela-app.*")))
        return result

    def test_bundle_and_resources(self):
        self.invoke("--resource", self.resource.name, "--resource", self.source, success=True)
        contents = self.bundle / "Contents"
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        self.assertEqual(info["CFBundleIdentifier"], IDENTIFIER)
        self.assertEqual(info["CFBundleName"], NAME)
        self.assertEqual(info["CFBundlePackageType"], "APPL")
        self.assertEqual(info["CFBundleDisplayName"], NAME)
        self.assertEqual(info["CFBundleExecutable"], "VelaApp")
        self.assertTrue(os.access(contents / "MacOS" / info["CFBundleExecutable"], os.X_OK))
        self.assertTrue((contents / "_CodeSignature").is_dir())
        resources = contents / "Resources"
        self.assertEqual((resources / self.resource.name).read_bytes(), self.resource.read_bytes())
        self.assertTrue((resources / self.source.name).exists())
        self.invoke()
        self.assertEqual((contents / "MacOS" / info["CFBundleExecutable"]).read_text(), "executable")

    def test_simple_name_keeps_executable_path(self):
        self.invoke(name="Hello", success=True)
        self.assertTrue((self.bundle / "Contents" / "MacOS" / "Hello").is_file())

    def test_invalid_inputs(self):
        for name in ("", ".", "..", "foo/bar", "a:b", "a\nb"):
            with self.subTest(name=name):
                self.invoke(name=name)
        for value in ("", "pico", ".a.b", "org..pico", "org.pico.", "org.ex/ample", "org.bad key"):
            with self.subTest(identifier=value):
                self.invoke(bundle_id=value)
        for args in (["--unknown"], ["--id", IDENTIFIER], ["--name", NAME], ["-o", "second.app"],
                     ["--resource"], ["--resource", "missing"], ["--resource", self.tools],
                     ["--resource", self.source, "--resource", self.source]):
            with self.subTest(args=args):
                self.invoke(*args)
        self.invoke(output="plain")
        self.invoke(output="unknown/nested.app")
        self.assertFalse(self.bundle.exists())

    def test_links_and_existing_paths(self):
        alias = self.root / "link"
        alias.symlink_to(self.resource)
        self.invoke("--resource", alias)
        self.assertFalse(self.bundle.exists())
        for dest in (self.resource, self.root / "missing"):
            self.bundle.symlink_to(dest)
            self.invoke()
            self.assertTrue(self.bundle.is_symlink())
            self.bundle.unlink()
        self.bundle.write_bytes(b"keep")
        self.invoke()
        self.assertEqual(self.bundle.read_bytes(), b"keep")

    def test_failures_leave_destination_untouched(self):
        for phase in ("build", "plist", "sign", "verify"):
            self.env["FAIL"] = phase
            with self.subTest(phase=phase):
                self.invoke()
                self.assertFalse(self.bundle.exists())
        self.env.update(FAIL="race", OUTPUT=str(self.bundle))
        self.invoke()
        self.assertEqual(list(self.bundle.iterdir()), [self.bundle / "original"])


@unittest.skipUnless((platform.system(), platform.machine()) == ("Darwin", "arm64"),
                     "requires native Apple Silicon")
class Native(unittest.TestCase):
    def test_signed_executable(self):
        with tempfile.TemporaryDirectory(prefix="vela smoke ") as directory:
            folder = Path(directory)
            output = folder / "Hello.app"
            source = ROOT / "examples/hello.vel"
            asset = folder / "sample file"
            asset.write_text("Pico")
            subprocess.run([ROOT / "vela", "app", source, "--name", NAME, "--id", IDENTIFIER,
                            "--resource", asset.name, "-o", output.name], cwd=folder, check=True)
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", output], check=True)
            contents = output / "Contents"
            info = plistlib.loads((contents / "Info.plist").read_bytes())
            self.assertEqual(info["CFBundleIdentifier"], IDENTIFIER)
            self.assertEqual(info["CFBundleDisplayName"], NAME)
            self.assertEqual(info["CFBundleExecutable"], "VelaApp")
            self.assertEqual((contents / "Resources" / asset.name).read_text(), "Pico")
            exe = contents / "MacOS" / info["CFBundleExecutable"]
            self.assertEqual(subprocess.check_output([exe], cwd=folder, text=True), "Hello, Vela!\n")


if __name__ == "__main__":
    unittest.main()
