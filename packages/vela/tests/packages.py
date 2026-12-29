"""Native integration tests for Packages."""
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Packages(NativeCase):
    def test_results(self):
        program = self.build('''
fn load(path: string) -> Result {
    names = dict()
    names["copied"] = 7
    bytesFound = array(50)
    return success("prefix " + text(names["copied"]) + readFile(path)?)
}
fn main() {
    path = arg(1)
    item = load(path)
    print(item.ok)
    alias = item
    item = failure("new error")
    print(item.error)
    if !alias.ok {
        print(contains(alias.error, path))
        return
    }
    print(alias.value)
    writeFile(arg(2), alias.value)?
}
''')
        self.assertEqual(self.run_cmd(program, 'absent').stdout, "false\nnew error\ntrue\n")
        (self.base / "á").write_text(" 🌊")
        self.assertEqual(self.run_cmd(program, 'á', 'out').stdout, "true\nnew error\nprefix 7 🌊\n")
        self.assertEqual((self.base / 'out').read_text(), 'prefix 7 🌊')
        for bad in [b"\x00", b"\xc0\xbf", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"abc\xf0"]:
            (self.base / 'bad').write_bytes(bad)
            self.assertTrue(self.run_cmd(program, 'bad').stdout.startswith("false\n"))

    def test_invalid_propagation(self):
        for program, code in [
            ('fn f() { readFile("x")? }', 'propagation'),
            ('fn main() { readFile("x") }','unused_result'),
            ('fn main() { x = 1? }', 'type_mismatch'),
            ('fn main() { print(http.get("")) }','unknown_module'),
        ]:
            src = self.base / "invalid.vel"
            src.write_text(program)
            result = self.run_cmd(VELA, 'check', src, '--json', status=1)
            self.assertEqual(json.loads(result.stdout)['code'], code)

    @unittest.skipUnless(sys.platform == "darwin", "Mach-O runtime layout")
    def test_runtime_stripping(self):
        exe = self.build('fn main() { print(arg(1)) }')
        self.assertEqual(self.run_cmd(exe, "Pico").stdout, "Pico\n")
        symbols = self.run_cmd("/usr/bin/nm", exe).stdout
        self.assertNotIn("_vx_sort_words", symbols)
        asm = self.run_cmd(VELA, "asm", self.base / "example.vel").stdout
        self.assertIn("_vx_sort_words:", asm)
        self.assertNotIn(".subsections_via_symbols", asm)

    def test_native_symbol_collisions(self):
        exe = self.build('''
import http
fn request() -> u64 { return 7 }
fn close() -> u64 { return 1 }
fn main() {
    r = http.get("invalid")
    print(r.ok)
    print(request() + close())
    print("ok" + text(7))
}
''')
        expected = "false\n8\nok7\n"
        self.assertEqual(self.run_cmd(exe).stdout, expected)
        self.run_cmd(VELA, "asm", "example.vel", "-o", "example.s")
        self.run_cmd("/usr/bin/clang", "example.s", "-Wl,-dead_strip", "-o", exe)
        self.assertEqual(self.run_cmd(exe).stdout, expected)

    @unittest.skipUnless(sys.platform == "darwin", "Mach-O native linkage")
    def test_application_names_do_not_replace_native_functions(self):
        # Web uses the assembly path and calls pipe() in its native listener.
        # Also collide with an unrelated adapter function unknown to the compiler.
        (self.base / "main.vel").write_text("""
extern fn probe() -> u64
fn pipe(n: u64) -> u64 { return n | 1 }
fn custom(n: u64) -> u64 { return n + 4 }
fn apply(f: fn(u64) -> u64, n: u64) -> u64 { return f(n) }
fn main() {
    print(apply(pipe, 6))
    print(custom(8))
    print(probe())
}
""")
        (self.base / "probe.c").write_text("""
#include <stdint.h>
#include <unistd.h>
uint64_t custom(uint64_t n) { return n + 10; }
uint64_t vx_ext_probe(void) {
    int pair[2];
    if (pipe(pair) != 0) return 0;
    close(pair[0]);
    close(pair[1]);
    return custom(9);
}
""")
        (self.base / "vela.link").write_text("input probe.c\n")
        self.run_cmd(VELA, "asm", "main.vel", "-o", "main.s")
        self.run_cmd("/usr/bin/clang", "main.s", "probe.c", "-o", "app")
        self.assertEqual(self.run_cmd("./app").stdout, "7\n12\n19\n")
        self.assertEqual(self.run_cmd(VELA, "run", "main.vel", "--native", "vela.link").stdout,
                         "7\n12\n19\n")
        symbols = self.run_cmd("/usr/bin/nm", "-gU", "app").stdout
        self.assertIn(" _vx_user.pipe\n", symbols)
        self.assertNotIn(" _pipe\n", symbols)
        # Library-only units deliberately export their ordinary entry points.
        (self.base / "lib.vel").write_text("fn custom(n: u64) -> u64 { return n + 4 }")
        self.assertIn(".globl _custom\n", self.run_cmd(VELA, "asm", "lib.vel").stdout)

    def test_native_http_dependencies(self):
        for db in (False, True):
            for client in (False, True):
                with self.subTest(db=db, client=client):
                    source = 'import http\nimport sqlite\nfn main() {\n'
                    if db:
                        source += '    print(sqlite.query(":memory:", "select 1")?)\n'
                    if client:
                        source += '    item = http.get("invalid")\n    print(item.ok)\n'
                    source += '    if arg(1) == "serve" { http.serve(8080, "test", 1)? }\n}'
                    app = self.build(source)
                    linked = self.run_cmd("otool", "-L", app).stdout
                    for library in ("libcurl.", "libcrypto.", "libssl.", "libnghttp", "libquiche"):
                        self.assertNotIn(library, linked)
                    symbols = self.run_cmd("nm", app).stdout
                    self.assertNotIn("vx_http_", symbols)
                    self.assertNotIn("vela_http_transport", symbols)
                    if not db:
                        self.assertIn("_vx_new", symbols)
                        self.assertNotIn("_vx_io_error", symbols)
                    self.assertEqual("libsqlite3." in linked, db)
                    self.run_cmd(app)

    @unittest.skipUnless(sys.platform == "darwin", "Mach-O symbol names")
    def test_json_follows_runtime(self):
        # HTTP and JSON alone need no C runtime. Beside SQLite, which links it,
        # JSON must use its native scanner. Both must accept the same input.
        for db in (False, True):
            with self.subTest(db=db):
                source = 'import http\nimport json\nimport sqlite\nfn main() {\n'
                if db:
                    source += '    print(sqlite.query(":memory:", "select 1")?)\n'
                source += '''    doc = json.parse(readFile(arg(1))?)
    print(doc.ok)
    print(json.quote("a\\tb"))
    if arg(2) == "serve" { http.serve(8080, "test", 1)? }
}'''
                app = self.build(source)
                symbols = self.run_cmd("/usr/bin/nm", app).stdout
                self.assertEqual("_json.portableScan" in symbols, not db)
                self.assertEqual("_vx_json_scan" in symbols, db)
                first = '[{"1":1}]\n' if db else ""
                for text, valid in [('[{"a":"\\u00e9","b":-1.5e3},null]', "true"), ("[1,]", "false"),
                                    ("[" * 128 + "]" * 128, "true"), ("[" * 129 + "]" * 129, "false")]:
                    (self.base / "in.json").write_text(text)
                    self.assertEqual(self.run_cmd(app, "in.json").stdout,
                                     first + valid + '\n"a\\u0009b"\n')

    def test_discovery(self):
        exe = self.build('''
fn main() {
    print(files(arg(1), arg(2))?)
}
''')
        tree = self.base / "logs"
        tree.mkdir()
        (tree / "b").touch()
        (tree / "a").touch()
        (tree / "child").symlink_to(self.base)
        self.assertEqual(self.run_cmd(exe, ".", "logs").stdout, "./logs/a\n./logs/b\n")
        for path in ["", "logs/.", "logs/..", "/logs", "logs/child", "logs//a", "missing"]:
            self.run_cmd(exe, ".", path, status=1)

    def test_discovery_order_and_file_types(self):
        exe = self.build("""
fn main() {
    if arg(2) == "" { print(files(arg(1))?) }
    else { print(files(arg(1), arg(2))?) }
}
""")
        tree = self.base / "tree"
        (tree / "a" / "sub").mkdir(parents=True)
        for name in ("z", "a.txt", "a/y", "a/sub/one", "a/sub/two", ".hidden", "bad\nname"):
            (tree / name).touch()
        (tree / "alias").symlink_to(tree / "a")
        (tree / "loop").symlink_to(tree)
        (tree / "file-link").symlink_to(tree / "z")
        (tree / "broken").symlink_to(tree / "absent")
        os.mkfifo(tree / "pipe")
        if sys.platform == "linux":
            (tree / os.fsdecode(b"invalid-\xff")).touch()
        # Sort sibling names before visiting a subtree. A global sort would
        # put a.txt before a/sub/one. A file root is also a valid discovery.
        expected = "tree/.hidden\ntree/a/sub/one\ntree/a/sub/two\ntree/a/y\ntree/a.txt\ntree/z\n"
        self.assertEqual(self.run_cmd(exe, "tree/").stdout, expected)
        self.assertEqual(self.run_cmd(exe, "tree", "a/sub/one").stdout, "tree/a/sub/one\n")
        self.assertEqual(self.run_cmd(exe, "tree/file-link").stdout, "\n")
        for path in ("alias/sub", "file-link", "broken", "loop/z"):
            self.assertIn("symbolic link", self.run_cmd(exe, "tree", path, status=1).stderr)
        invalid = self.run_cmd(exe, "tree", "z/missing", status=1)
        self.assertIn("tree/z/missing", invalid.stderr)
        if os.geteuid() != 0:
            (tree / "a").chmod(0o400)
            try:
                self.run_cmd(exe, "tree", status=1)
            finally:
                (tree / "a").chmod(0o700)

    def test_utf8_block_boundaries(self):
        exe = self.build('fn main() { print(readFile(arg(1))?) }')
        for i in [0, 1, 7, 14, 15, 16, 17, 31, 32]:
            path = self.base / "text"
            sample = "a" * i + "🌊" + "B" * 24
            path.write_text(sample)
            self.assertEqual(self.run_cmd(exe, path).stdout, sample + "\n")
            for bad in [b'\0', b'\xed\xa0\x80']:
                path.write_bytes(b"a" * i + bad + b"b" * 24)
                self.run_cmd(exe, path, status=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
