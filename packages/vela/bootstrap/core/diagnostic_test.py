"""Check the first-error protocol between detached Vela tools and its source positions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from toolchain import BIN, EMULATE, ROOT


class Diagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.core = shutil.copy2(BIN / "vela-core", cls.work)
        cls.bundle = shutil.copy2(BIN / "vela-bundle", cls.work)
        cls.runner = [shutil.which("qemu-aarch64"), "-L", "/"] if EMULATE else []
        cls.entry = cls.work / "main.vel"
        cls.program = cls.work / "combined.vel"
        cls.error = cls.work / "error"

    def invoke(self, *args, status=0):
        proc = subprocess.run([*self.runner, *args], env=dict(os.environ, PATH=""),
                              cwd=self.work, capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, status, proc.stderr)
        return proc

    def reject(self, source, code, message="", *, sibling=False):
        # The marker is in the original spelling, before flattening and
        # CRLF normalization. Columns count Unicode characters, not bytes.
        before, after = source.split("@")
        path = self.entry
        if sibling:
            self.entry.write_text("import other\nfn main() {}\n")
            path = self.work / "other.vel"
        path.write_bytes((before + after).encode())
        line = before.count("\n") + 1
        column = len(before.rsplit("\n", 1)[-1]) + 1

        flat = self.invoke(self.bundle, "--inspect-json", ROOT, self.entry).stdout
        self.program.write_bytes(flat)
        failed = self.invoke(self.core, "--inspect-json", self.program, status=1)
        self.assertNotIn(b'{"ok":true', failed.stdout)
        self.assertRegex(failed.stderr.decode(), rf"^issue \d+ {code} .+\n$")
        self.error.write_bytes(failed.stderr)
        result = json.loads(self.invoke(self.bundle, "--diagnose", self.error, ROOT, self.entry).stdout)
        self.assertFalse(result["ok"])
        self.assertFalse(result["more"])
        expected = dict(file=str(path), line=line, column=column, code=code, message=result["message"])
        self.assertIn(message, result["message"])
        self.assertEqual(result["diagnostics"], [expected])
        self.assertEqual({key: result[key] for key in expected}, expected)

    def test_primer_diagnostics(self):
        for source, code in (
            ("fn f() { @break }", "outside_loop"),
            ("fn f() { @continue }", "outside_loop"),
            ("fn f() { print(@) }", "arity"),
            ('fn f() { print("á"@, 2) }', "arity"),
            ("fn f() { x = @print(3) }", "void_value"),
            ("fn f() -> @dict { return dict() }", "buffer_escape"),
            ("enum E { A, B }\nfn f(e: E) { match @e { A {} } }", "missing_case"),
        ):
            with self.subTest(source=source):
                self.reject(source, code)

    def test_ownership(self):
        for source, code in (
            ("fn use(mut b: u8[]) {}\nfn call(mut b: u8[]) { use(@b) }", "borrow_mode"),
            ("fn use(b: u8[]) {}\nfn call(mut b: u8[]) { use(mut @b) }", "borrow_mode"),
            ("fn call(b: u8[]) { @b[0] = 2 }", "read_only"),
            ("fn call() { b = heap(2)\nc = move b\nprint(@b.len) }", "use_after_move"),
            ("fn call(mut b: u8[]) { print(copyBytes(mut b, 0, @b, 0, 1)) }", "borrow_conflict"),
            ("fn use(mut a: u8[], b: u8[]) {}\nfn call(mut b: u8[]) { use(mut b, @view(b, 0, 1)) }",
             "borrow_conflict"),
        ):
            with self.subTest(source=source):
                self.reject(source, code)

    def test_callback_and_sibling_positions(self):
        # Calling the sibling's own function introduces a module prefix.
        # Both that edit and the multi-byte text precede the bad argument.
        head = 'fn use(s: string, handler: fn(string) -> Result) {}\r\n'
        for decl, value, code in (
            ("", "missing", "unknown_function"),
            ("", "captured", "callback_type"),
            ("fn handler(req: u64) -> Result { return success(\"\") }\r\n", "handler", "type_mismatch"),
            ("", '"handler"', "callback_type"),
        ):
            with self.subTest(value=value):
                source = head + decl + 'fn call(captured: string) {\r\n    use("São 𝄞", @' + value + ')\r\n}'
                self.reject(source, code, "missing" if value == "missing" else "fn(string) -> Result", sibling=True)

    def test_forbidden_external(self):
        # A direct user declaration matching a real kernel adapter must
        # still fail, even if it is never referenced.
        for body in ("", "print(osPid())"):
            with self.subTest(body=body):
                self.reject("extern fn @osPid() -> u64\nfn main() { " + body + " }",
                            "check", "unsupported external declaration")
                for mode in ("--hosted", "--inspect"):
                    self.invoke(self.bundle, mode, ROOT, self.entry, status=1)
                    self.invoke(self.core, mode, self.program, status=1)

    def test_forbidden_callback_precedence(self):
        # Both the loader and the compiler must use diagnostic mode.
        # Check the use site before reporting the unsupported declaration.
        self.reject('import http\r\nextern fn handler(req: string) -> Result\r\n'
                    'fn main() {\r\n    http.wsHandoff("São", @handler)?\r\n}\r\n',
                    "callback_target", "Vela function")

    def test_empty_entry(self):
        for text in ("", "  \t\n", "// no declarations\r\n  "):
            self.entry.write_text(text)
            failed = self.invoke(self.bundle, "--inspect-json", ROOT, self.entry, status=1)
            self.error.write_bytes(failed.stderr)
            reply = json.loads(self.invoke(self.bundle, "--problem", self.entry, self.error).stdout)
            self.assertEqual((reply["code"], reply["line"], reply["column"]), ("empty", 1, 1))

    def test_raw_offsets(self):
        for text, code in (
            ('fn main() { print("São")\nprint(@missing()) }', "unknown_function"),
            ('fn main() { print("São")\nprint(7 + @true) }', "type_mismatch"),
            ('fn main() { print("São")\nprint(@%) }', "syntax_error"),
            ("extern fn @linuxsys_osPid() -> string", "check"),
        ):
            with self.subTest(code=code):
                before, after = text.split("@")
                self.program.write_bytes((before + after).encode())
                error = self.invoke(self.core, "--inspect-json", self.program, status=1).stderr
                self.assertTrue(error.startswith(f"issue {len(before.encode())} {code} ".encode()), error)

    def test_success(self):
        # A compiler-supplied adapter with the real ABI and an ordinary
        # named callback are valid. Only the final status line is new.
        self.program.write_text("extern fn linuxsys_osPid() -> u64\nfn done() { print(linuxsys_osPid()) }\n"
                                "fn apply(f: fn()) { f() }\nfn main() { apply(done) }\n")
        assembly = self.invoke(self.core, "--inspect", self.program).stdout
        output = self.invoke(self.core, "--inspect-json", self.program).stdout
        self.assertTrue(output.startswith(assembly))
        self.assertEqual(json.loads(output[len(assembly):]), {"ok": True, "functions": 4})


class HostedDiagnostics(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="vela diagnostic ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.entry = self.root / "main.vel"
        self.other = self.root / "other.vel"
        self.entry.write_text("import other\nfn main() {}\n")

    def vela(self, command, *args, status=1, locations=None):
        env = os.environ.copy()
        env.pop("VELA_RUNTIME_LOCATIONS", None)
        if locations is not None:
            env["VELA_RUNTIME_LOCATIONS"] = locations
        result = subprocess.run([ROOT / "vela", command, self.entry, *args], cwd=self.root,
                                capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(result.returncode, status, result.stderr)
        # A cold checkout can refresh the compiler before this invocation.
        result.stderr = result.stderr.removeprefix(
            "Verified three identical generations of vela-core, vela-bundle and vela-core-link\n")
        return result

    def test_sibling_problems_across_commands(self):
        for source, code, message in (
            ("import @batch_cell\nfn f() {}", "reserved_module", "standard module 'batch'"),
            ("import @missing\nfn f() {}", "missing_module", "cannot load module missing"),
            ("fn f() { @batch_cell = 1 }", "reserved_identifier", "standard module 'batch'"),
            ("import scan\nfn f() { scan.@oops() }", "unknown_member", "unknown member scan.oops"),
            ('fn f() { print(@"oops) }', "syntax_error", "unterminated literal"),
            ('fn f() { print("São 𝄞" + @true) }', "type_mismatch", "expected string, found bool"),
            ("enum Color { Blue @Red }", "syntax_error", "after the enum case"),
            ("fn f() { print(1 @2) }", "syntax_error", "expected ')'"),
        ):
            with self.subTest(source=source):
                before, after = ("// comment\n" + source).replace("\n", "\r\n").split("@")
                self.other.write_bytes((before + after).encode())
                reply = json.loads(self.vela("check", "--json").stdout)
                line = before.count("\n") + 1
                column = len(before.rsplit("\n", 1)[-1]) + 1
                self.assertEqual((reply["file"], reply["line"], reply["column"], reply["code"]),
                                 (str(self.other), line, column, code))
                self.assertIn(message, reply["message"])
                for cmd in ("check", "run", "build"):
                    args = ("-o", "app") if cmd == "build" else ()
                    result = self.vela(cmd, *args)
                    self.assertEqual(result.stderr, f'{self.other}:{line}:{column} {reply["message"]}\n')
                    self.assertEqual(result.stdout, "")
                    self.assertFalse((self.root / "app").exists())

    def test_cycle_names_the_closing_import(self):
        self.other.write_text("import leaf\nfn f() {}\n")
        leaf = self.root / "leaf.vel"
        leaf.write_text("// cycle\n  import other\nfn ok() {}\n")
        reply = json.loads(self.vela("check", "--json").stdout)
        self.assertEqual((reply["file"], reply["line"], reply["column"], reply["code"]),
                         (str(leaf), 2, 10, "import_cycle"))
        self.assertIn(f"{leaf}:2:10 cyclic import leaf -> other", self.vela("run").stderr)

    def test_wide_import_graph_and_depth_limit(self):
        names = [f"child{i}" for i in range(130)]
        for name in names:
            (self.root / f"{name}.vel").write_text("fn result() -> u64 { return 73 }\n")
        imports = "".join(f"import {name}\n" for name in names)
        if (ROOT / "packages/vela-http/src/http.vel").exists():
            imports += "import http\n"
        self.entry.write_text(imports + "fn main() { print(child129.result()) }\n")
        self.assertEqual(self.vela("run", status=0).stdout, "73\n")
        for i in range(64):
            (self.root / f"child{i}.vel").write_text(f"import child{i + 1}\n")
        self.entry.write_text("import child0\nfn main() {}\n")
        self.assertIn("import chain exceeds 64 modules", self.vela("check").stderr)

    def test_module_limit_reports_the_user_import(self):
        # The entry and four implicit modules leave room for 1,019 imports.
        names = [f"child{i}" for i in range(1019)]
        for name in names:
            (self.root / f"{name}.vel").write_text("fn result() {}\n")
        imports = "".join(f"import {name}\n" for name in names)
        self.entry.write_text(imports + "fn main() {}\n")
        self.vela("check", "--json", status=0)

        # An implicit dependency can push the total over the limit after
        # the entry file has already been processed.
        self.entry.write_text(imports + "  import other\nfn main() {}\n")
        self.other.write_text("fn result() {}\n")
        result = json.loads(self.vela("check", "--json").stdout)
        self.assertEqual((result["file"], result["line"], result["column"], result["code"]),
                         (str(self.entry), 1020, 10, "module_limit"))
        self.assertIn("limit 1024 including standard modules", result["message"])

        self.entry.write_text("import other\nfn main() {}\n")
        self.other.write_text(imports)
        self.assertEqual(self.vela("check").stderr, f'{self.other}:1019:8 {result["message"]}\n')

    def test_runtime_site_uses_original_source(self):
        self.entry.write_text("import other\nfn main() { other.read() }\n")
        for expr, index, length in (("a[@a[1]]", 5, 2), ("a[a[@2]]", 2, 2), ("limit[@3]", 3, 2)):
            with self.subTest(expr=expr):
                line = '  print("São 𝄞" + text(' + expr + '))'
                source = "const limit = [1,2]\nfn read() {\n  a = array(2)\n  a[1] = 5\n" + line + "\n}\n"
                self.other.write_bytes(source.replace("\n", "\r\n").replace("@", "").encode())
                failed = self.vela("run", status=70)
                self.assertEqual(failed.stderr, f"other.vel:5:{line.index('@')+1} index {index}, length {length}\n")

    def test_locations_on_saved_executables(self):
        self.entry.write_text("import other\nfn main() { other.read() }\n")
        self.other.write_text("fn read() {\n    a = array(2)\n    print(a[4])\n}\n")
        compact = "index 4, length 2\n"
        detailed = "other.vel:3:13 " + compact
        self.assertEqual(self.vela("run", status=70, locations="0").stderr, compact)
        self.assertEqual(self.vela("run", status=70).stderr, detailed)
        self.assertIn("must be 0 or 1", self.vela("build", locations="bad").stderr)
        for value, expected in ((None, compact), ("0", compact), ("1", detailed)):
            exe = self.root / ("app-" + str(value))
            self.vela("build", "-o", exe, status=0, locations=value)
            result = subprocess.run([exe], capture_output=True, text=True, timeout=30)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (70, "", expected))

    def test_checked_vector_updates(self):
        body = """fn change(mut v: vector, n: u64) { v[0] = v[0] + n }
fn main() {
    v = vector()
    push(mut v, 7)
    change(mut v, 14)
    print(v[0])
    v[0] = pop(mut v)
}
"""
        self.entry.write_text(body)
        failed = self.vela("run", status=70)
        self.assertEqual(failed.stdout, "21\n")
        self.assertEqual(failed.stderr, "main.vel:7:7 index 0, length 0\n")
        self.entry.write_text("fn main() {\n    v = byteVector()\n    print(v[0])\n}")
        self.assertEqual(self.vela("run", status=70).stderr, "main.vel:3:13 index 0, length 0\n")

    def test_empty_pop_explains_the_failure(self):
        for constructor in ("vector()", "byteVector()", "stringVector()", "vector(Row)"):
            with self.subTest(constructor=constructor):
                self.entry.write_text("struct Row { n: u64 }\nfn main() {\n"
                                      f"  rows = {constructor}\n  row = pop(mut rows)\n}}\n")
                self.assertEqual(self.vela("run", status=70).stderr,
                                 "cannot pop an empty vector\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
