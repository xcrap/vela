"""End-to-end tests for dependency resolution and source locations."""
import json
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest

VELA = Path(__file__).resolve().parents[3] / "vela"


class Modules(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Vela imports ")
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name).resolve()
        self.src = self.cwd / "Açores"
        self.src.mkdir()
        self.main = self.src / "main.vel"

    def write(self, name, text):
        path = self.src / (name + ".vel")
        path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
        return path

    def invoke(self, command, *args):
        return subprocess.run(
            [VELA, command, self.main, *args], cwd=self.cwd,
            capture_output=True, encoding="utf-8", timeout=30,
        )

    def run_program(self, program, output):
        self.write("main", program)
        result = self.invoke("run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, output)

    def rejected(self, code, name="main", line=None, column=None):
        result = self.invoke("check", "--json")
        self.assertEqual(result.returncode, 1, (result.stdout, result.stderr))
        reply = json.loads(result.stdout or result.stderr)
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["code"], code, reply)
        self.assertEqual(Path(reply["file"]).resolve(), self.src / (name + ".vel"))
        if line is not None:
            self.assertEqual(reply["line"], line, reply)
        if column is not None:
            self.assertEqual(reply["column"], column, reply)

    def test_graph_and_local_names(self):
        # The same symbol spelling lives in four scopes. Two imports share
        # one dependency. Each module calls its own helper and the shared one.
        self.write("base", "fn score() -> u64 { return 7 }")
        for mod, offset in [("west", 1), ("east", 2)]:
            self.write(mod, f"""
                import base
                fn score() -> u64 {{ return {offset} }}
                fn total() -> u64 {{ return score() + base.score() }}
            """)
        (self.cwd / "base.vel").write_text("wrong file", encoding="utf-8")
        self.run_program("""
            import west
            import east
            fn score() -> u64 { return 25 }
            fn main() {
                print(score() + west.total() + east.total())
            }
        """, "42\n")

    def test_structs_across_modules(self):
        self.write("labels", """
            struct Item {
                name: string
                count: u64,
            }
            fn create(name: string) -> Item { return Item(name, 2) }
            fn show(item: Item) { print(item.name) }
        """)
        self.run_program("""
            import labels
            struct Item { count: u64 }
            fn count(item: labels.Item) -> u64 { return item.count }
            fn main() {
                a = labels.create("Terceira")
                labels.show(a)
                b = labels.Item("Pico", 3)
                b.count = b.count + count(a)
                local = Item(7)
                print(b.count + local.count)
            }
        """, "Terceira\n12\n")

        # Identical layouts still have distinct module-qualified types.
        self.write("main", """
            import labels
            struct Item { name: string, count: u64 }
            fn main() {
                local = Item("Faial", 5)
                labels.show(local)
            }
        """)
        self.rejected("type_mismatch", line=5)

    def test_transitive_visibility(self):
        self.write("tools", "fn value() -> u64 { return 1 }")
        self.write("lib", "import tools\nfn f() -> u64 { return tools.value() }")
        self.write("main", "import lib\nfn main() { print(tools.value()) }")
        self.rejected("unknown_module", line=2, column=19)
        self.write("main", "import lib\nfn use(p: tools.User) {}")
        self.rejected("unknown_module", line=2)

    def test_dependency_cannot_call_entry_implicitly(self):
        self.write("main", "import lib\nfn entryOnly() {}\nfn main() { lib.f() }")
        self.write("lib", "fn f() { entryOnly() }")
        self.rejected("unknown_function", "lib", 1, 10)

    def test_diagnostics_in_nested_imports(self):
        self.write("main", "import outer\nfn main() {}")
        self.write("outer", "import inner\nfn outer() {}")
        self.write("inner", '// São Miguel\nfn inner() {\n    print("🌊") @\n}')
        self.rejected("invalid_character", "inner", 3, 16)
        self.write("inner", "fn inner() {\n")
        self.rejected("syntax_error", "inner", 2, 1)
        self.write("inner", "// UTF-8\nfn ok() {}\nfn broken() { print(nothing) }")
        self.rejected("unknown_name", "inner", 3, 21)

    def test_bad_imports(self):
        self.write("util", "fn unused() {}")
        for program, code in [
            ("import unknown", "missing_module"),
            ("import util\nimport util", "duplicate_import"),
            ("import main", "import_cycle"),
            ("fn main() {}\nimport util", "import_order"),
            ("import ../util", "syntax_error"),
            ("import lib.util", "syntax_error"),
            ("import util fn main() {}", "syntax_error"),
            ('import "util"', "syntax_error"),
        ]:
            with self.subTest(program=program):
                self.write("main", program)
                self.rejected(code)

    def test_cycle_reports_last_import(self):
        self.write("main", "import a")
        self.write("a", "import b")
        self.write("b", "import c")
        self.write("c", "// cyclic import\nimport a")
        self.rejected("import_cycle", "c", 2, 8)

    def test_path_escape(self):
        outside = self.cwd / "outside.vel"
        outside.write_text("fn main() {}", encoding="utf-8")
        self.write("main", "import linked")
        (self.src / "linked.vel").symlink_to(outside)
        self.rejected("module_path", line=1, column=8)

    def test_shared_import_paths(self):
        # Finishing one branch must not mask another spelling that resolves
        # to the same file, nor turn a dangling link into a package import.
        module = self.write("shared", "fn value() -> u64 { return 7 }")
        self.write("first", "import shared")
        self.write("other", "import alias")
        self.write("main", "import first\nimport other")
        alias = self.src / "alias.vel"
        alias.symlink_to(module)
        self.rejected("module_alias", "other", 1, 8)
        alias.unlink()
        package = self.src / "packages" / "alias"
        package.mkdir(parents=True)
        (package / "alias.vel").write_text("fn ok() {}")
        alias.symlink_to(self.src / "absent.vel")
        self.rejected("missing_module", "other", 1, 8)

    def test_shared_package_is_local_to_each_load(self):
        package = self.src / "packages" / "leaf"
        package.mkdir(parents=True)
        leaf = package / "leaf.vel"
        leaf.write_text("fn value() -> u64 { return 3 }")
        for mod in ("left", "right"):
            self.write(mod, "import leaf\nfn get() -> u64 { return leaf.value() }")
        main = "import left\nimport right\nfn main() { print(left.get() + right.get()) }"
        self.run_program(main, "6\n")
        self.write("leaf", "fn value() -> u64 { return 9 }")
        self.run_program(main, "18\n")

    def test_depth_limit(self):
        self.write("main", "import file1")
        for i in range(1, 66):
            self.write(f"file{i}", f"import file{i+1}" if i < 65 else "fn last() {}")
        self.rejected("import_depth", "file63", 1, 8)

    def test_source_size_limit(self):
        # The files are sparse and refused by their size, so nothing reads them.
        source = "fn main() { x = 1 }\n// "
        self.write("main", source)
        with self.main.open("r+b") as file:
            file.truncate(1 << 31)
        self.rejected("source_limit", line=1, column=1)
        self.write("main", "// São\nimport large\n" + source)
        with self.write("large", "// ").open("r+b") as file:
            file.truncate((1 << 32) + 64)
        self.rejected("source_limit", line=2, column=8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
