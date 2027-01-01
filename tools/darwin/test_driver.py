"""Cross-check the Vela driver against the independent benchmark and seed tools."""
import json
import os
from pathlib import Path
import platform
import sqlite3
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import assembly
import bench_tools as bootstrap

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BOOT = assembly.CORE.parent


class DarwinDriver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name).resolve() / "Vela driver"
        cls.work.mkdir()
        cls.driver = cls.work / "driver"
        subprocess.run(["./vela", "build", "tools/darwin/main.vel", "-o", cls.driver],
                       cwd=ROOT, timeout=300, check=True)

    def invoke(self, *args, reject=False):
        result = subprocess.run([self.driver, *args], cwd=self.work, capture_output=True, timeout=30)
        if reject:
            self.assertNotEqual(result.returncode, 0, args)
            self.assertNotEqual(result.stderr, b"", args)
            self.assertEqual(result.stdout, b"", args)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_compiler_inputs_in_order(self):
        for name in ("core", "bundle", "optimize", "reference", "wasm", "explain", "recover"):
            with self.subTest(tool=name):
                paths = self.invoke("sources", name).decode().splitlines()
                inputs = []
                for item in paths:
                    if item == "*.vel":
                        inputs.extend(sorted(BOOT.glob("*.vel")))
                    else:
                        self.assertFalse(Path(item).is_absolute())
                        inputs.append(BOOT / item)
                expected = bootstrap.SOURCES.get("vela-" + name) or bootstrap.extra_sources(name)
                self.assertEqual(inputs, expected)
        driver = self.invoke("sources", "darwin").decode().splitlines()
        self.assertEqual([(BOOT / name).resolve() for name in driver],
                         [HERE / "main.vel", HERE / "assembly.vel"])
        self.invoke("sources", "missing", reject=True)

    def test_rebuild_verifies_before_installing(self):
        plan = self.invoke("plan", "reference", "", "no", "", ":core:reference:").decode().splitlines()
        self.assertEqual(plan[0], "compile seed core core0")
        for group, tools, first, last in (
            ("core", ("core", "bundle", "optimize", "darwin"), 1, 3),
            ("reference", ("reference",), 0, 2),
        ):
            done = plan.index("ready " + group)
            steps, plan = plan[:done], plan[done + 1:]
            verify = steps.index("verify")
            for tool in tools:
                for i in range(first + 1, last + 1):
                    self.assertIn(f"compare {tool}{first} {tool}{i}", steps[:verify])
                installed = range(first, last + 1) if group == "reference" else (last,)
                for generation in installed:
                    source = f"{tool}{generation}"
                    target = source if group == "reference" else tool
                    self.assertIn(f"install {source} {target}", steps[verify + 1:])
            self.assertFalse(any(op.startswith("install ") for op in steps[:verify]))
        self.assertEqual(plan, [])

    def test_cached_tools_and_bad_stage(self):
        ready = ":core:reference:recover:wasm:explain:"
        warm = self.invoke("plan", "pin", "vela-reference2", "yes", "build", ready)
        self.assertEqual(warm.decode().splitlines(), [
            "pin reference2 core", "pin bundle bundle", "pin optimize optimize",
            "pin darwin darwin", "pin host host", "pin wasm wasm",
        ])
        self.assertEqual(self.invoke("plan", "recover", "", "no", "", ready), b"pin recover recover\n")
        self.invoke("plan", "pin", "vela-reference3", "no", "check", "", reject=True)
        self.invoke("plan", "pin", "vela-reference2\ninstall bad core", "no", "build", ready, reject=True)

    def test_trusted_sqlite_lowering(self):
        # Exercise the Darwin emitter on a Linux host too. No SDK or
        # external database is needed to verify the adapter boundary.
        tools = ROOT / ".build"
        if platform.system() == "Darwin":
            tools /= "darwin-arm64"
        elif platform.machine() == "x86_64":
            tools /= "x86_64"
        source = self.work / "database.vel"
        bundled = self.work / "program.vel"
        calls = []
        expected = []
        for mode, name in enumerate(("exec", "query", "batch", "scan")):
            for count in range(2, 7):
                params = ", ".join(['"text"'] * count)
                calls.append(f"    sqlite.{name}({params})?")
                expected.append(f"mov x6, #{count}\nmov x7, #{mode}\nbl vx_sql\n")
        source.write_text("import sqlite\nfn main() {\n" + "\n".join(calls) + "\n}\n")
        loader = [tools / "vela-bundle", "--sqlite", ROOT, source]
        bundled.write_bytes(subprocess.check_output(loader, cwd=ROOT, timeout=30))
        driver = [tools / "vela-core", "--darwin"]
        listing = subprocess.check_output([*driver, "--sqlite", bundled], cwd=ROOT, timeout=30, text=True)
        for sequence in expected:
            self.assertIn(sequence, listing)
        self.assertEqual(listing.count("bl vx_sql\n"), 20)
        self.assertNotIn("vx_sql_", listing)
        # A general native bridge and user externs must remain unavailable.
        source.write_text("import sqlite\nextern fn extra() -> u64\nfn main() {}\n")
        bundled.write_text("extern fn vx_external_extra() -> u64\nfn main() {}\n")
        for args in ([*driver, "--native", bundled], [*driver, "--package-ui", bundled],
                     loader, [*driver, "--sqlite", bundled]):
            proc = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=30)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr)

    @unittest.skipUnless((ROOT / "apps/vela-tokens/report.vel").is_file(), "needs the tokens submodule")
    @unittest.skipUnless(platform.system() == "Darwin" or platform.machine() == "x86_64",
                         "requires a standalone SQLite adapter")
    def test_tokens_synthetic_home(self):
        home = self.work / "synthetic home"
        db = home / ".local/share/opencode/opencode.db"
        db.parent.mkdir(parents=True)
        record = {"role": "assistant", "modelID": "demo", "tokens": {"input": 7, "output": 3}}
        conn = sqlite3.connect(db)
        try:
            with conn:
                conn.execute("CREATE TABLE message(data TEXT)")
                conn.execute("INSERT INTO message VALUES (?)", (json.dumps(record),))
        finally:
            conn.close()
        env = dict(PATH=os.environ["PATH"], HOME=str(home), VELA_DRIVER="self-hosted")
        report = subprocess.check_output(
            [ROOT / "vela", "tokens", "--home", home, "--offline", "--json", "-c", "opencode"],
            cwd=home, env=env, text=True, timeout=120)
        result = json.loads(report)
        self.assertEqual(result["unreadableFiles"], 0)
        self.assertEqual(result["totalTokens"], 10)
        self.assertEqual(result["entries"][0]["model"], "demo")

    def test_runtime_bytes(self):
        for profile in ("compiler", "linker", "hosted"):
            for mode in ("scalar", "vector"):
                with self.subTest(profile=profile, mode=mode):
                    utf8 = assembly.UTF8 if mode == "vector" else self.work / "missing.s"
                    with patch.object(assembly, "UTF8", utf8):
                        expected = assembly.listing("", profile).encode()
                    self.assertEqual(self.invoke("render", ROOT, profile, mode), expected)
        self.invoke("render", ROOT, "missing", "scalar", reject=True)

    def test_changed_runtime_fails_before_emission(self):
        root = self.work / "changed runtime"
        paths = [*assembly.CORE.glob("*.s"), assembly.DESCRIPTORS, HERE / "services.s", assembly.UTF8]
        for src in paths:
            dst = root / src.relative_to(ROOT)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        for file, fragment in (("kernel.s", ".globl _start\n_start:"),
                               ("kernel.s", "    b.lo .Kvalidate\n"),
                               ("values.s", "    cbz x3, .Vcopy_result\n"),
                               ("services.s", ".Shome:")):
            with self.subTest(file=file, fragment=fragment):
                path = root / assembly.CORE.relative_to(ROOT) / file
                source = path.read_text()
                self.assertIn(fragment, source)
                path.write_text(source.replace(fragment, "// changed\n"))
                try:
                    self.invoke("render", root, "hosted", "vector", reject=True)
                finally:
                    path.write_text(source)

    def test_user_literals_and_reserved_scan(self):
        path = self.work / "São Miguel.s"
        literal = '.ascii "svc #0 .Ksys_os .Linvalid :lo12:foo .bss São Miguel"\n'
        marker = "\n.Lmanaged_pair_scans:\n"
        scan = assembly.SCAN_UTF8
        for source in ("", literal, literal + marker, literal + scan, literal + scan + marker):
            with self.subTest(source=source):
                path.write_text(source)
                self.assertEqual(self.invoke("program", path, "scalar"), source.encode())
                expected = assembly.listing(source, "hosted").removeprefix(assembly.listing("", "hosted"))
                self.assertEqual(self.invoke("program", path, "vector", *assembly.native_kernels()), expected.encode())
        # Attach only kernels whose function is present, at its first line.
        kernel = self.work / "kernel.s"
        kernel.write_text("// hook user_9600_scan_find .Nfind\n// hook user_9600_fs_size .Nsize\n"
                          ".text\n.Nfind:\n    adrp x0, .Nfind\n    b .Nfind_body\n.Nsize:\n    b .Nsize_body\n")
        served = literal + marker + "user_9600_scan_find:\n    ret\n"
        for source in (literal + marker, served, served + "user_9600_fs_size:\nret\n"):
            path.write_text(source)
            self.assertEqual(self.invoke("program", path, "vector", kernel),
                             assembly.attach(source, [kernel]).encode())
        self.assertIn("    b .Nfind\n.Nfind_body:\n    ret\n", assembly.attach(served, [kernel]))
        path.write_text(served)
        for text in ("// no hook\n", "// hook main .Nmain\n", "// hook user_9600_scan_find Nfind\n",
                     "// hook user_9600_scan_find .Na\n// hook user_9600_scan_find .Nb\n"):
            kernel.write_text(text)
            self.invoke("program", path, "vector", kernel, reject=True)
        path.write_text(marker + scan + scan)
        self.invoke("program", path, "vector", reject=True)


if __name__ == "__main__":
    unittest.main()
