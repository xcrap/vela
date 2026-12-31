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
            ("fn f() -> @vector { return vector() }", "buffer_escape"),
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
