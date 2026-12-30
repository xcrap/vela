"""Call standalone Vela objects from C and check what the adapter promises.

The last class also needs rustc and blood on PATH. It links the unchanged
benchmark drivers with the real competitor libraries.
"""
from array import array
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bench_object  # noqa: E402

ROOT = HERE.parents[1]
SOURCE = HERE / "bench_object_test.vel"
HOST = HERE / "bench_object_test.c"
EXPORTS = ["t_none:", "t_one:u", "t_two:uu", "t_six:uuuuuu", "t_fold:w", "t_at:w", "t_context:u",
           "t_words:u", "t_live:uu", "t_mapped:u", "t_deep:uu", "t_float:u", "t_fail:u"]
# Every link below must be free of warnings.
LINK = ["/usr/bin/clang", "-arch", "arm64", "-O2", "-Wall", "-Wextra", "-Werror",
        "-Wl,-fatal_warnings"]


def symbols(path, *options):
    text = subprocess.check_output(["/usr/bin/nm", *options, path], text=True)
    return [line.split() for line in text.splitlines()]


def external(path):
    return {line[-1] for line in symbols(path, "-gU")}


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
            raise unittest.SkipTest("requires native Apple Silicon")
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name).resolve() / "objects with spaces"
        cls.work.mkdir()

    def write(self, name, text):
        path = self.work / name
        path.write_text(text)
        return path


class Calls(Fixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.obj = cls.work / "first.o"
        cls.inputs = bench_object.standalone_object(SOURCE, cls.obj, EXPORTS)
        cls.exe = cls.work / "first"
        subprocess.run([*LINK, HOST, *cls.inputs, "-o", cls.exe], check=True)

    def group(self, name, *args, status=0, exe=None, timeout=30):
        proc = subprocess.run([exe or self.exe, name, *args], capture_output=True, text=True,
                              timeout=timeout)
        self.assertEqual(proc.returncode, status, (name, proc.stdout, proc.stderr))
        return proc

    def checked(self, name, count, *args, **options):
        self.assertEqual(self.group(name, *args, **options).stdout, f"{count}\n")

    def test_scalars(self):
        self.checked("scalars", 1 + 7 * (4 + 7))

    def test_borrowed_arrays(self):
        self.checked("arrays", 9 * 2 + 1 + 1)

    def test_registers(self):
        self.checked("registers", 8 * 2)

    def test_collection(self):
        self.checked("collection", 1 + 2000 + 3)

    def test_scan_limit_follows_each_call(self):
        self.checked("depth", 4)

    def test_host_frames_are_not_scanned(self):
        address, = [line[0] for line in symbols(self.exe) if line[-1] == ".Karena"]
        self.checked("frame", 1 + 234881024 // 16384, address, timeout=20)

    def test_length_mismatch(self):
        for name in ("short", "long"):
            self.group(name, status=70)

    def test_vela_failures_stop_the_process(self):
        self.assertIn("index 3, length 2", self.group("bounds", status=70).stderr)
        self.assertEqual(self.group("fail", status=1).stderr, "stopped in Vela\n")

    def test_only_exports_are_external(self):
        self.assertEqual(external(self.obj), {"_" + e.split(":")[0] for e in EXPORTS})
        self.assertNotIn("_main", {line[-1] for line in symbols(self.obj)})
        # The rest must come from the C library.
        for name in (line[-1] for line in symbols(self.obj, "-u")):
            self.assertNotRegex(name, r"vela|_vx_|_vc_|^user_|^\.")

    def test_x18_is_never_used(self):
        code = subprocess.check_output(["/usr/bin/otool", "-tvV", self.obj], text=True)
        self.assertGreater(len(code), 10000)
        self.assertNotRegex(code, r"\b[xw]18\b")

    def test_two_objects(self):
        # Two copies of the runtime, each with its own arena and state.
        second = self.write("second.vel", SOURCE.read_text().replace("t_", "s_"))
        obj = self.work / "second.o"
        inputs = bench_object.standalone_object(second, obj, ["s_words:u", "s_live:uu"])
        self.assertEqual(external(obj), {"_s_words", "_s_live"})
        for name, options in (("both", []), ("stripped", ["-Wl,-dead_strip"])):
            exe = self.work / name
            subprocess.run([*LINK, "-DSECOND", HOST, *self.inputs, *inputs, *options, "-o", exe],
                           check=True)
            self.assertFalse({n for n in external(exe) if re.search("vela|_vx_", n)})
            self.assertEqual(sum(line[-1] == ".Karena" for line in symbols(exe)), 2)
            self.checked("collection", 1 + 2000 + 3 + 12, exe=exe)
            self.checked("scalars", 78, exe=exe)
            self.checked("registers", 16, exe=exe)

    def test_reproducible(self):
        again = self.work / "again.o"
        bench_object.standalone_object(SOURCE, again, EXPORTS)
        self.assertEqual(again.read_bytes(), self.obj.read_bytes())

    def test_provenance(self):
        info = bench_object.provenance(self.obj)
        text = self.obj.with_suffix(".json").read_text()
        self.assertEqual(json.loads(text), info)
        sha = bench_object.sha256
        tools = bench_object.BIN
        self.assertEqual(info, {
            "vela_driver": "self-hosted",
            "vela_tools_sha256": {name: sha((tools / name).read_bytes())
                                  for name in ("vela-core", "vela-bundle", "vela-optimize")},
            "vela_seed_sha256": (bench_object.SEED / "SHA256SUMS").read_text().split()[0],
            "vela_tools_fingerprint": (tools / "ready").read_text(),
            "source": "tools/darwin/bench_object_test.vel",
            "source_sha256": sha(SOURCE.read_bytes()),
            "listing_sha256": sha(self.obj.with_suffix(".s").read_bytes()),
            "runtime_sha256": bench_object.runtime_digest(),
            "object_sha256": sha(self.obj.read_bytes()),
            "exports": EXPORTS,
        })
        self.assertNotIn(str(ROOT), text)
        self.assertNotIn(str(Path.home()), text)
        self.assertEqual(bench_object.compiler_info(), {
            key: info[key] for key in ("vela_driver", "vela_tools_sha256")})
        # The listing is the compiler's own output, before any adaptation.
        env = dict(os.environ, VELA_DRIVER="self-hosted")
        listing = subprocess.check_output(["sh", bench_object.CORE / "hosted.sh", "asm", SOURCE],
                                          env=env)
        self.assertEqual(self.obj.with_suffix(".s").read_bytes(), listing)
        changed = self.work / "changed.o"
        for suffix in (".o", ".s", ".json"):
            shutil.copy2(self.obj.with_suffix(suffix), changed.with_suffix(suffix))
        changed.write_bytes(changed.read_bytes() + b"\0")
        with self.assertRaisesRegex(ValueError, "does not match"):
            bench_object.provenance(changed)


class Failures(Fixture):
    def refuse(self, source, exports, error, message=""):
        obj = self.work / "refused.o"
        outputs = [obj, obj.with_suffix(".s"), obj.with_suffix(".json")]
        for path in outputs:
            path.write_text("an earlier build")
        with self.assertRaisesRegex(error, message):
            bench_object.standalone_object(source, obj, exports)
        return [path.exists() for path in outputs]

    def test_compile_error(self):
        bad = self.write("bad.vel", "fn f(a: u64) -> u64 { return b }\n")
        with contextlib.ExitStack() as stack:
            # Keep the expected diagnostic out of the test output.
            sink = stack.enter_context(tempfile.TemporaryFile())
            saved = os.dup(2)
            stack.callback(os.close, saved)
            stack.callback(os.dup2, saved, 2)
            os.dup2(sink.fileno(), 2)
            left = self.refuse(bad, ["f:u"], subprocess.CalledProcessError)
        # Nothing from the earlier build may be linked by mistake.
        self.assertEqual(left, [False] * 3)

    def test_exports(self):
        lib = self.write("lib.vel", "fn f(a: u64, b: u64) -> u64 { return a + b }\n"
                         "fn read(a: u64) -> u64 { return a }\n"
                         "fn total(a: u64[]) -> u64 { return a.len }\n"
                         "fn half(a: f64) -> f64 { return a / 2.0 }\n")
        for exports, message in (
                (["f"], "invalid native export"), (["f:uuuuuuu"], "invalid native export"),
                (["f:uw"], "invalid native export"), (["a.b:u"], "invalid native export"),
                ([], "at least one"), (["f:uu", "f:uu"], "duplicate"),
                (["missing:u"], "no such Vela function"), (["f:u"], "does not match"),
                (["f:w"], "does not match"), (["total:u"], "does not match"),
                (["half:u"], "does not match"), (["read:u"], "used by the runtime")):
            with self.subTest(exports=exports):
                self.refuse(lib, exports, ValueError, message)

    def test_outputs(self):
        lib = self.write("same.s", "fn f() -> u64 { return 1 }\n")
        with self.assertRaisesRegex(ValueError, "conflicts with the source"):
            bench_object.standalone_object(lib, self.work / "same.o", ["f:"])
        self.assertTrue(lib.exists())
        with self.assertRaisesRegex(ValueError, "ending in .o"):
            bench_object.standalone_object(lib, self.work / "same", ["f:"])

    def test_x18_is_refused(self):
        bench_object.check_registers('    mov x17, x0 // not x18\n    .ascii "x18"')
        with self.assertRaisesRegex(ValueError, "uses x18"):
            bench_object.check_registers("    mov w18, w0")

    def test_reference_driver_is_refused(self):
        lib = self.write("one.vel", "fn f() -> u64 { return 1 }\n")
        with mock.patch.dict(os.environ, VELA_DRIVER="reference"):
            self.refuse(lib, ["f:"], ValueError, "standalone compiler")


class WithoutRust(Fixture):
    def test_source_only_checkout(self):
        """Build where the Rust sources are absent and any Rust tool is logged."""
        from test_bootstrap import checkout
        root = self.work / "checkout"
        env = checkout(root)
        # The optional object benchmark uses its own Python test harness.
        for name in ("bench_object.py", "bench_tools.py", "assembly.py", ENTRY.name, SOURCE.name):
            shutil.copy2(HERE / name, root / "tools/darwin")
        # Reuse the tools of this checkout. hosted.sh rebuilds them from the
        # seed if they do not match the copied sources.
        built = root / ".build/darwin-arm64"
        built.mkdir(parents=True)
        for name in (*bench_object.SOURCES, "vela-darwin", "vela-host", "ready"):
            shutil.copy2(bench_object.BIN / name, built)
        self.assertEqual(list(root.rglob("*.rs")), [])

        def build(folder=root):
            # Apple's python3 chooses the SDK, so use the same one twice.
            command = ["/usr/bin/python3", "-B", "tools/darwin/bench_object.py",
                       "tools/darwin/bench_object_test.vel", self.work / (folder.name + ".o"), *EXPORTS]
            return subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True,
                                  timeout=120)

        proc = build()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse((root / "unexpected-tool").exists())
        self.assertEqual(build(ROOT).returncode, 0)
        for suffix in (".o", ".s", ".json"):
            self.assertEqual((self.work / "checkout.o").with_suffix(suffix).read_bytes(),
                             (self.work / (ROOT.name + ".o")).with_suffix(suffix).read_bytes())

        # An attempt to run cargo fails the build even if its error is ignored.
        script = root / "packages/vela/bootstrap/core/hosted.sh"
        script.write_text(script.read_text().replace("set -eu\n", "set -eu\ncargo build || true\n", 1))
        proc = build()
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("tried to run a Rust tool", proc.stderr)
        self.assertFalse((root / "unexpected-tool").exists())
        self.assertFalse((self.work / "checkout.o").exists())


@unittest.skipUnless(shutil.which("rustc") and shutil.which("blood"),
                     "requires rustc and blood on PATH")
class Drivers(Fixture):
    """Build the benchmark executables with their own build functions."""
    def setUp(self):
        sys.path.insert(0, str(ROOT / "bench"))
        self.addCleanup(sys.path.remove, str(ROOT / "bench"))
        env = mock.patch.dict(os.environ, VELA_DRIVER="self-hosted")
        env.start()
        self.addCleanup(env.stop)

    def adapt(self, module):
        # native_host has no Darwin branch yet. Supply this adapter instead.
        for name, value in (("standalone", lambda: True),
                            ("standalone_object", bench_object.standalone_object),
                            ("compiler_info", bench_object.compiler_info)):
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def folder(self, name):
        path = self.work / name
        path.mkdir()
        return path

    def test_kernels(self):
        import run
        self.adapt(run)
        tmp = self.folder("kernels")
        run.build(tmp)
        out = subprocess.check_output([tmp / "race", "--check"], text=True, timeout=60)
        self.assertEqual(out, f"verified,{run.PREFLIGHT}\n")
        self.assertEqual(len(bench_object.provenance(tmp / "vela.o")["exports"]), 13)

    def test_upstream(self):
        import run
        self.adapt(run)
        spec = importlib.util.spec_from_file_location("upstream_run", ROOT / "bench/upstream/run.py")
        upstream = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upstream)
        self.adapt(upstream)
        tmp = self.folder("upstream")
        upstream.build(tmp, native_only=True)
        words = array("Q", [0, 1, 9, 10, 99, 1 << 63, (1 << 64) - 1] + [n * n for n in range(5000)])
        with (tmp / "words").open("wb") as stream:
            words.tofile(stream)
        requests = []
        for offset, n in ((0, 0), (0, 1), (0, 7), (3, 4), (1, 5000), (0, len(words))):
            answers = upstream.reference(words[offset:offset + n])
            requests += [f"{name} {lang} {offset} {n} {answers[name]} 0\n"
                         for name in upstream.ROWS for lang in range(4)]
        out = subprocess.run([tmp / "native", tmp / "words"], input="".join(requests),
                             stdout=subprocess.PIPE, text=True, check=True, timeout=60).stdout
        self.assertEqual(out.split(), ["0", "0"] * len(requests))


ENTRY = bench_object.ENTRY

if __name__ == "__main__":
    unittest.main()
