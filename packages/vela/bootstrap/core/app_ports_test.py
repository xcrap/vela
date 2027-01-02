"""Public driver checks for numeric tables, record vectors and file updates."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from toolchain import ROOT


class AppPorts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.main = self.directory / "main.vel"

    def invoke(self, source, *args, command="run", status=0):
        self.main.write_text(source)
        cmd = [ROOT / "vela", command, self.main, "--self-hosted"]
        if command in ("map", "check"):
            cmd.append("--json")
        if args:
            cmd.extend(["--", *args])
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=90)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        return proc.stdout if not status or command == "check" else proc.stderr

    def reject(self, source):
        data = json.loads(self.invoke(source, command="check", status=1))
        self.assertFalse(data["ok"])
        self.assertTrue(data["message"])
        return data

    def test_constants(self):
        (self.directory / "catalog.vel").write_text("""const words = [
    0, // a comment with ] in it
    0xfe, 300, 18446744073709551615,
]
const weights = [-1.25, 0.5]
const letters = "AZ"
""")
        source = """import catalog
const alias = catalog.words
fn first(v: u64[]) -> u64 { return v[0] }
fn main() {
    print(alias.len)
    print(catalog.words[3])
    print(first(view(alias, 2, 1)))
    print(catalog.letters[1])
    print(catalog.weights[0] + catalog.weights[1])
    for n in alias { print(n) }
    copy = alias
    copy[0] = 900
    print(copy[0])
    print(first(alias))
}
"""
        self.assertEqual(self.invoke(source),
                         "4\n18446744073709551615\n300\n90\n-0.75\n0\n254\n300\n18446744073709551615\n900\n0\n")
        report = json.loads(self.invoke(source, command="map"))
        types = {s["name"]: s["type"] for s in report["symbols"] if s["kind"] == "const"}
        self.assertEqual(types["catalog.words"], "u64[]")
        self.assertEqual(types["alias"], "u64[]")
        self.assertEqual(types["catalog.weights"], "f64[]")

    def test_constant_errors(self):
        for value in ("[]", "[1, -2]", "[1.0, 0]", "[true]", '["x"]', "[1, 2", "[3, 5 + 2]"):
            with self.subTest(value=value):
                self.reject(f"const values = {value}\nfn main() {{}}\n")
        for code in ("values[1] = 3", "change(mut values)", "print(values[true])"):
            with self.subTest(code=code):
                self.reject("const values = [1, 2]\nfn change(mut a: u64[]) { a[0] = 7 }\n"
                            "fn main() { " + code + " }\n")
        for value in ("[1, 2]", '"AB"'):
            with self.subTest(value=value):
                self.assertIn("index 2, length 2", self.invoke(
                    f"const values = {value}\nfn main() {{ print(values[2]) }}\n", status=70))

    def test_operands(self):
        self.assertEqual(self.invoke("""fn main() {
    b = -3
    print(5 * b)
    print(0 > b)
    print(u64(b == -3))
    print(u64(false))
}
"""), "-15\ntrue\n1\n0\n")
        for n in ("9223372036854775808", "number", "(number + 1)"):
            self.reject("fn main() { number = 1\nb = -3\nprint(" + n + " * b) }\n")

    def test_rows(self):
        (self.directory / "models.vel").write_text("struct Row { name: string, count: u64 }\n")
        source = """import models
fn append(mut rows: models.Row[], item: models.Row) { push(mut rows, item) }
fn first(rows: models.Row[]) -> models.Row { return rows[0] }
fn main() {
    rows = vector(models.Row)
    r = models.Row("a", 3)
    append(mut rows, r)
    r.count = 4
    push(mut rows, r)
    copy = rows[0]
    copy.count = 10
    print(rows[0].count)
    rows[0] = copy
    copy.count = 100
    print(first(rows).count)
    for row in rows { print(row.name) }
    print(pop(mut rows).count)
    clear(mut rows)
    print(rows.len)
}
"""
        self.assertEqual(self.invoke(source), "3\n10\na\na\n4\n0\n")

    def test_row_ownership_and_nominal_types(self):
        prefix = """struct Row { n: u64 }
struct Other { n: u64 }
"""
        for code in ("push(mut rows, Other(1))", "rows[0] = Other(1)", "push(mut rows, 0)",
                     "sort(mut rows)", "for mut item in rows { item.n = 3 }"):
            with self.subTest(code=code):
                self.reject(prefix + "fn main() { rows = vector(Row)\n" + code + " }\n")
        self.reject(prefix + "fn edit(rows: Row[]) { clear(mut rows) }\nfn main() {}\n")
        self.reject(prefix + "fn edit(mut rows: Row[], other: Row[]) {}\n"
                    "fn main() { rows = vector(Row)\nedit(mut rows, rows) }\n")
        self.assertIn("index 0, length 0", self.invoke(
            prefix + "fn main() { rows = vector(Row)\nprint(rows[0].n) }\n", status=70))

    def test_file_changes(self):
        folder = self.directory / "docs"
        path = folder / "test"
        output = self.invoke("""import fs
fn main() {
    path = arg(1)
    data = [97, 98, 99, 100]
    print(fs.makeFolder(path)?)
    print(fs.createPrivate(path + "/first", data)?)
    print(fs.rename(path + "/first", path + "/test")?)
    print(fs.writeAt(path + "/test", 1, view(data, 2, 2))?)
    print(fs.writeAt(path + "/test", 0, view(data, 0, 0))?)
    duplicate = fs.createPrivate(path + "/test", data)
    large = fs.writeAt(path + "/test", 0x7fffffffffffffff, data)
    print(duplicate.ok)
    print(large.ok)
    meta = fs.info(path + "/test")?
    print(meta.kind == fs.Kind.File)
    print(meta.size)
    print(meta.modified)
    print(meta.nanoseconds)
}
""", folder)
        self.assertEqual(output.splitlines()[:9], ["0", "4", "0", "2", "0", "false", "false", "true", "4"])
        self.assertEqual(path.read_bytes(), b"acdd")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(tuple(map(int, output.splitlines()[9:])), divmod(path.stat().st_mtime_ns, 10**9))

    def test_remove_stays_in_folder(self):
        folder = self.directory / "docs"
        folder.mkdir()
        (folder / "empty").mkdir()
        other = self.directory / "other"
        other.mkdir()
        target = other / "keep"
        target.write_bytes(b"safe")
        (folder / "link").symlink_to(target)
        (folder / "alias").symlink_to(other)
        output = self.invoke("""import fs
fn remove(fd: u64) -> Result<u64> {
    a = fs.removeAt(fd, "..")
    b = fs.removeAt(fd, "alias/keep")
    c = fs.removeAt(fd, "/other/keep")
    d = fs.removeAt(fd, "")
    e = fs.removeAt(fd, "empty")
    f = fs.removeFolderAt(fd, "alias")
    print(a.ok || b.ok || c.ok || d.ok || e.ok || f.ok)
    meta = fs.infoAt(fd, "link")?
    print(meta.kind == fs.Kind.Other)
    print(fs.removeAt(fd, "link")?)
    return fs.removeFolderAt(fd, "empty")
}
fn main() {
    path = arg(1)
    data = [33]
    update = fs.writeAt(path + "/link", 0, data)
    follow = fs.folder(path + "/alias", remove)
    print(update.ok || follow.ok)
    print(fs.folder(path, remove)?)
}
""", folder)
        self.assertEqual(output, "false\nfalse\ntrue\n0\n0\n")
        self.assertEqual(target.read_bytes(), b"safe")
        self.assertEqual(list(folder.iterdir()), [folder / "alias"])

    def test_file_error_messages(self):
        folder = self.directory / "docs"
        folder.mkdir()
        item = folder / "first"
        item.write_bytes(b"keep")
        output = self.invoke("""import fs
fn remove(fd: u64) -> Result<u64> { return fs.removeFolderAt(fd, "docs") }
fn main() {
    path = arg(1)
    duplicate = fs.makeFolder(path + "/docs")
    data = [1]
    existing = fs.createPrivate(path + "/docs/first", data)
    nonempty = fs.folder(path, remove)
    print(duplicate.error)
    print(existing.error)
    print(nonempty.error)
}
""", self.directory)
        self.assertEqual(output.splitlines(), [
            f"{folder}: File exists", f"{item}: File exists", "docs: Directory not empty"])
        self.assertEqual(item.read_bytes(), b"keep")

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("strace"), "needs Linux strace")
    def test_write_and_close_failures(self):
        self.main.write_text("""import fs
fn main() {
    data = [1]
    created = fs.createPrivate(arg(1), data)
    updated = fs.writeAt(arg(1), 0, data)
    print(created.error)
    print(updated.error)
}
""")
        app = self.directory / "app"
        subprocess.run([ROOT / "vela", "build", self.main, "--self-hosted", "-o", app],
                       check=True, timeout=90)
        # A failed close can report a delayed error. A previous write
        # failure takes precedence. Neither path may retry the close.
        for faults, message in [([], "No space left on device"),
                                (["-e", "inject=pwrite64:error=EFBIG"], "File too large")]:
            path = self.directory / ("partial" if faults else "complete")
            proc = subprocess.run(["strace", "-e", "trace=pwrite64,close", "-e", "inject=close:error=ENOSPC",
                                   *faults, app, path], capture_output=True, text=True, timeout=10)
            if "ptrace" in proc.stderr and "Operation not permitted" in proc.stderr:
                self.skipTest("tracing disabled on this host")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, f"{path}: {message}\n" * 2)
            self.assertEqual(proc.stderr.count("close("), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
