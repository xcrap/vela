"""Cross-check the Vela driver against the independent benchmark and seed tools."""
import json
import os
from pathlib import Path
import platform
import re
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
        for name in ("core", "bundle", "optimize", "reference", "wasm", "explain", "recover", "manifest"):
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
        for mode in ("--sqlite", "--package-ui", "--darwin-native", "--darwin-native-ui"):
            with self.subTest(mode=mode):
                listing = subprocess.check_output([*driver, mode, bundled], cwd=ROOT, timeout=30, text=True)
                for sequence in expected:
                    self.assertIn(sequence, listing)
                self.assertEqual(listing.count("bl vx_sql\n"), 20)
                self.assertNotIn("vx_sql_", listing)
        # Neither the Linux bridge nor implicit user externs are permitted.
        source.write_text("import sqlite\nextern fn extra() -> u64\nfn main() {}\n")
        bundled.write_text("extern fn vx_external_extra() -> u64\nfn main() {}\n")
        for args in ([*driver, "--native", bundled], [*driver, "--package-ui", bundled],
                     loader, [*driver, "--sqlite", bundled]):
            proc = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=30)
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(proc.stderr)

    def test_application_adapter_lowering(self):
        tools = ROOT / ".build"
        if platform.system() == "Darwin":
            tools /= "darwin-arm64"
        elif platform.machine() == "x86_64":
            tools /= "x86_64"
        bundled = self.work / "adapter.vel"
        bundled.write_text("""
extern fn vx_external_probe(a:u64, b:u64, c:u64, d:u64, e:u64, f:u64, g:u64, mut data:u8[], input:u64[]) -> Result
extern fn vx_external_uiWidth() -> u64
fn main() {
    data = bytes(1)
    words = array(1)
    print(vx_external_probe(1,2,3,4,5,6,7,mut data,words)?)
    print(vx_external_uiWidth())
}
""")
        for mode in ("--darwin-native", "--darwin-native-ui"):
            listing = subprocess.check_output([tools / "vela-core", "--darwin", mode, bundled],
                                              cwd=ROOT, timeout=30, text=True)
            # Eleven words. The eighth is a pointer passed in x7, followed
            # by its length and a second pointer/length pair on the stack.
            self.assertIn("ldr x7, [sp, #80]", listing)
            for offset in (0, 8, 16):
                self.assertIn(f"str x9, [sp, #{offset}]", listing)
            self.assertIn("bl _vx_ext_probe\nadd sp, sp, #208\nbl _vx_darwin_take_result", listing)
            self.assertIn("bl vx_native_u_uiWidth" if mode.endswith("-ui") else "bl _vx_ext_uiWidth", listing)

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
        listing = assembly.attach(served, [kernel])
        self.assertIn("    b .Nfind\n.Nfind_vela:\n    ret\n", listing)
        self.assertTrue(listing.endswith(".text\n.Nfind_body:\n    b .Nfind_vela\n.Nsize_body:\n    b vc_trap\n"))
        # Redirect calls of a runtime routine, but no other line that names it.
        kernel.write_text("// hook vc_contains .Nhas\n// hook user_9600_scan_find .Nfind\n"
                          ".text\n.Nhas:\n    b .Nhas_body\n.Nfind:\n    b .Nfind_body\n")
        calls = ("bl vc_contains\ncbz x0, .L1\nbl vc_contains2\nb vc_contains\n"
                 '.ascii "bl vc_contains"\n.L1:\nbl vc_contains\n')
        for source in (calls, calls + marker, calls + served, served, literal + marker + "bl vc_trap\n"):
            path.write_text(source)
            self.assertEqual(self.invoke("program", path, "vector", kernel),
                             assembly.attach(source, [kernel]).encode())
        linked = assembly.attach(calls + marker, [kernel])
        self.assertTrue(linked.startswith(calls.replace("bl vc_contains\n", "bl .Nhas\n")))
        self.assertIn(".Nhas_body:\n    b vc_contains\n", linked)
        self.assertEqual(assembly.attach(calls, [kernel]), calls)
        path.write_text(served)
        for text in ("// no hook\n", "// hook main .Nmain\n", "// hook user_9600_scan_find Nfind\n",
                     "// hook user_9600_scan_find .Na\n// hook user_9600_scan_find .Nb\n"):
            kernel.write_text(text)
            self.invoke("program", path, "vector", kernel, reject=True)
        # Shared macros come once, before the first kernel, and only with one.
        macros, second = self.work / "macros.s", self.work / "second.s"
        shared = "// macros\n// A comment.\n\n.macro shared_load to\n    ldr \\to, [x0]\n.endm\n"
        macros.write_text(shared)
        kernel.write_text("// hook user_9600_scan_find .Nfind\n.text\n.Nfind:\n    shared_load x9\n    b .Nfind_body\n")
        second.write_text("// hook user_9600_fs_size .Nsize\n.text\n.Nsize:\n    b .Nsize_body\n")
        for source, uses in ((literal + marker, 0), (served, 1), (served + "user_9600_fs_size:\nret\n", 1)):
            path.write_text(source)
            for files in ((macros, kernel, second), (kernel, second, macros)):
                with self.subTest(source=source, files=files):
                    expected = assembly.attach(source, files)
                    self.assertEqual(self.invoke("program", path, "vector", *files), expected.encode())
                    self.assertEqual(expected.count(".macro shared_load to\n"), uses)
                    if uses:
                        self.assertLess(expected.index(".macro shared_load"), expected.index("\n.Nfind:\n"))
        path.write_text(served)
        for text in (shared + "// hook user_9600_scan_find .Nx\n", shared + "    nop\n", shared + ".Nlabel:\n",
                     shared + ".set x, 1\n", shared + ".macro open\n    nop\n",
                     shared + ".macro outer\n.macro inner\n.endm\n.endm\n", shared[1:], "\n" + shared):
            macros.write_text(text)
            with self.subTest(text=text):
                self.invoke("program", path, "vector", macros, kernel, reject=True)
                if text.startswith("// macros\n"):
                    with self.assertRaises(ValueError):
                        assembly.attach(served, [macros, kernel])
        path.write_text(marker + scan + scan)
        self.invoke("program", path, "vector", reject=True)

    @unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                         "requires native Apple Silicon")
    def test_bodies_out_of_range(self):
        """Any branch to ENTRY_body assembles, however large the program is."""
        gap = ".space 0x200000\n"
        kernel, path = self.work / "far.s", self.work / "far program.s"
        for branch in ("tbz x0, #3, ", "tbnz x0, #3, ", "cbz x0, ", "cbnz x0, ", "b.eq ", "b ", "bl "):
            for body, other in (("user_9600_scan_find:\n    ret\n", ".Nsize"), ("user_9600_fs_size:\n    ret\n", ".Nfind")):
                with self.subTest(branch=branch, body=body):
                    kernel.write_text("// hook user_9600_scan_find .Nfind\n// hook user_9600_fs_size .Nsize\n.text\n"
                                      f".Nfind:\n    {branch}.Nfind_body\n.Nsize:\n    {branch}.Nsize_body\n"
                                      f"    {branch}{other}_body\n    ret\n")
                    path.write_text("\n.Lmanaged_pair_scans:\n" + body + gap)
                    self.assemble(self.invoke("program", path, "vector", kernel))

    def assemble(self, text):
        out = self.work / "assembled.s"
        out.write_bytes(text)
        result = subprocess.run(["as", "-arch", "arm64", out, "-o", self.work / "assembled.o"],
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    def test_shipped_kernels(self):
        # Hook every kernel in the repository at once.
        files = assembly.native_kernels()
        texts = {path: path.read_text() for path in files}
        hooks = [pair for text in texts.values()
                 for pair in re.findall(r"^// hook (\w+) (\.\w+)$", text, re.M)]
        self.assertIn(("user_9600_json_skip", ".Njson_skip"), hooks)
        source = "\n.Lmanaged_pair_scans:\n" + "".join(f"{name}:\n    ret\n" for name, _ in hooks)
        path = self.work / "shipped.s"
        path.write_text(source)
        listing = assembly.attach(source, files)
        self.assertEqual(self.invoke("program", path, "vector", *files), listing.encode())
        # A kernel may trap by itself, but every entry has its function here.
        self.assertNotIn("_body:\n    b vc_trap\n", listing)
        for path, text in texts.items():
            code = re.sub(r"//.*", "", text)
            with self.subTest(path=path.name):
                # Darwin reserves x18 and can clear it at any time.
                self.assertIsNone(re.search(r"\b[xw]18\b", code))
                # Labels share one translation unit with the runtime. A macro
                # takes the names of its labels from each use.
                macros = {}
                for macro, names, body in re.findall(r"^\.macro (\w+) ?([^\n]*)\n(.*?)^\.endm$", code, re.M | re.S):
                    names = [name.split("=")[0].strip() for name in names.split(",")]
                    macros[macro] = [names.index(label) for label in re.findall(r"^\\(\w+):", body, re.M)]
                labels = re.findall(r"^([^\s:\\]+):", code, re.M)
                for macro, places in macros.items():
                    for use in re.findall(rf"^\s+{macro} (.*)$", code, re.M):
                        labels += [use.split(",")[i].strip() for i in places]
                for label in labels:
                    self.assertTrue(label.startswith(".N") or label.isdigit(), label)

    @unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                         "requires native Apple Silicon")
    def test_kernels_find_their_bodies(self):
        """A kernel that calls the body of another function needs that body.

        The hook leaves a trap where a function was inlined or pruned."""
        programs = {
            "edit": ("fs_streamEdit", """    state = array(1)
    print(fs.editLines(arg(1), arg(2), mut state, fn[](line, mut state, mut out) {
        fs.put(mut out, line)
        return success(true)
    })?)
"""),
            "stream": ("json_portableStream", """    state = array(16)
    a = array(64)
    b = array(64)
    c = array(64)
    print(text(json.stream(arg(1), mut state, mut a, mut b, mut c)))
"""),
            "hash": ("json_hashSpans", """    a = array(2)
    out = array(2)
    json.hashSpans(arg(1), mut a, 2, 1, 3, mut out)
    print(text(out[0]))
"""),
            "bytes": ("json_hashSpansBytes", """    data = bytes(40)
    a = array(2)
    out = array(2)
    json.hashSpansBytes(data, mut a, 2, 1, 3, mut out)
    print(text(out[0]))
"""),
            "rows": ("json_portableRepeats", """    fields = dict()
    fields["id"] = 0
    out = array(64)
    print(text(json.numericRows(arg(1), "rows", 1, mut fields, mut out)))
"""),
        }
        kernels = assembly.native_kernels()
        for name, (entry, body) in programs.items():
            source, listing = self.work / f"{name}.vel", self.work / f"{name}.s"
            source.write_text(f"import {entry.split('_')[0]}\nfn main() {{\n{body}}}\n")
            subprocess.run([ROOT / "vela", "asm", source, "-o", listing], cwd=ROOT, check=True, timeout=300,
                           env=dict(os.environ, VELA_DRIVER="self-hosted"))
            program = listing.read_text()
            self.assertIn(f"\nuser_9600_{entry}:\n", program)
            for path in kernels:
                text = re.sub(r"(?<!^)//.*", "", path.read_text(), flags=re.M)
                hooks = dict(re.findall(r"^// hook (\w+) (\.\w+)$", text, re.M))
                if not any(f"\n{function}:\n" in program for function in hooks):
                    continue
                # Calls name a body that the same program has to define.
                called = set(re.findall(r"^\s+bl (\.\w+?)(?:_body)?$", text, re.M))
                for function, label in hooks.items():
                    if label in called:
                        with self.subTest(program=name, function=function):
                            self.assertIn(f"\n{function}:\n", program)


if __name__ == "__main__":
    unittest.main()
