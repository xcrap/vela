"""Linux managed services, exercised with and without a bundled HTTP import."""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest

from hosted_http import VELA, audit

SOURCE = r"""
import net

// Service symbols must remain private even for direct JSON builtin calls.
fn portableQuote(s: string) -> string { return "private" }
fn sortStrings() -> u64 { return 12 }
fn size(row: byteVector) -> u64 { return row.len }
fn put(mut row: vector, value: u64) { push(mut row, value) }
fn main() {
    action = arg(1)
    if action == "home" { print(home()) }
    if action == "list" { print(files(arg(2))?) }
    if action == "under" { print(files(arg(2), arg(3))?) }
    if action == "reuse" {
        for i in 0..128 {
            result = files(arg(2), "sub/one")
            if !result.ok { fail(result.error) }
            bad = files(arg(2), "sub/broken/child")
            if bad.ok || !contains(bad.error, "symbolic link") { fail("link") }
        }
        print("done")
    }
    if action == "json" {
        doc = arg(2)
        if jsonUnquote(jsonQuote(doc))? != doc || jsonScan(doc, 0, 0) != doc.len { fail("json") }
        fields = dict()
        fields["old"] = 1
        if jsonFields(doc, 0, true, false, mut fields) != doc.len { fail("index") }
        if fields.len != 1 || doc[fields["data"]] != '[' { fail("stale index") }
        tape = array(32)
        print(jsonEvents(doc, mut tape))
        columns = dict()
        columns["n"] = 99
        print(jsonRows(doc, "data", mut columns, mut tape))
        print(jsonNumericRows(doc, "data", 1, mut columns, mut tape))
        print(tape[0])
        print(portableQuote(doc))
    }
    if action == "zero" {
        for power in 4..18 {
            for edge in 0..4 {
                count = (1 << power) + edge - 16
                for pass in 0..20 {
                    buf = heap(count)
                    for i in 0..count {
                        if buf[i] != 0 { fail("reused payload") }
                        buf[i] = 123
                    }
                }
            }
        }
        print("cleared")
    }
    if action == "large" {
        impossible = vectors(~0)
        print(impossible.len)
    }
    if action == "values" {
        start = net.now()
        sort = stringVector()
        for i in 0..300 { push(mut sort, "🌊" + text(i % 41)) }
        clone = stringVector(sort)
        sort(mut clone)
        clear(mut sort)
        for i in 1..clone.len {
            if clone[i] < clone[i - 1] { fail("sort") }
        }
        push(mut clone, "after")
        print(clone.len)
        print(sortStrings())
        table = byteVectors(3)
        for i in 0..100 {
            v = byteVector()
            for j in 0..i { push(mut v, j) }
            swapRow(mut table[i % 3], mut v)
            if i >= 3 && v.len != i - 3 { fail("wrong owner") }
        }
        print(size(table[0]))
        words = vectors(2)
        put(mut words[0], ~0)
        moved = move words
        v = vector()
        swapRow(mut moved[0], mut v)
        print(pop(mut v))
        print(net.workerId())
        print(start > 0 && net.now() >= start)
    }
}
"""


@unittest.skipUnless(sys.platform == "linux", "Linux descriptor and process ABI")
class ManagedServices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.base = Path(directory.name)
        cls.runner = [] if platform.machine() == "aarch64" else ["qemu-aarch64"]
        for name, prefix in [("plain", ""), ("web", "import http\n")]:
            source = cls.base / (name + ".vel")
            source.write_text(prefix + SOURCE)
            run = subprocess.run([VELA, "build", source, "--no-foreign", "-o", cls.base / name],
                                 text=True, capture_output=True, timeout=120)
            if run.returncode:
                raise AssertionError(run.stderr)

    def execute(self, *args, status=0, binary="plain", env=None):
        if self.runner and not shutil.which(self.runner[0]):
            self.skipTest("requires qemu-aarch64 on a cross host")
        run = subprocess.run([*self.runner, self.base / binary, *args], cwd=self.base, env=env,
                             text=True, capture_output=True, timeout=30)
        self.assertEqual(run.returncode, status, run.stderr)
        return run.stdout if not status else run.stderr

    def test_build_boundary(self):
        for binary in ("plain", "web"):
            audit(self, self.base / binary)

    def test_owned_collections_and_clock(self):
        for binary in ("plain", "web"):
            self.assertEqual(self.execute("values", binary=binary),
                             "301\n12\n99\n18446744073709551615\n0\ntrue\n")
            self.assertIn("allocation failed", self.execute("large", binary=binary, status=70))

    def test_zero_on_reuse(self):
        self.assertEqual(self.execute("zero"), "cleared\n")

    def test_strict_policy(self):
        path = self.base / "strict.vel"
        path.write_text('import sqlite\nfn main() { print(sqlite.query(":memory:", "select 1")?) }')
        dest = self.base / "older"
        dest.write_bytes(b"older")
        for extra, message in [([], "vx_sql"), (["--native", "absent.link"], "--native"),
                               (["--target", "aarch64-linux-gnu", "--sysroot", "."], "--sysroot")]:
            p = subprocess.run([VELA, "build", path, "--no-foreign", *extra, "-o", dest],
                               capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(message, p.stderr)
            self.assertEqual(dest.read_bytes(), b"older")

    def test_direct_json(self):
        for binary in ("plain", "web"):
            self.assertEqual(self.execute("json", '{"data":[{"n":99}]}', binary=binary),
                             "6\n2\n2\n99\nprivate\n")

    def test_home(self):
        env = dict(os.environ, HOME_EXTRA="unused", H="x", HOM="y")
        env.pop("HOME", None)
        self.assertEqual(self.execute("home", env=env), "\n")
        for value in ("", "São Miguel/🌊", "x" * 800):
            self.assertEqual(self.execute("home", env=dict(env, HOME=value)), value + "\n")
        self.assertEqual(self.execute("home", env=dict(env, HOME=os.fsdecode(b"/bad/\xff"))), "\n")

    def test_descriptor_walk(self):
        tree = self.base / "tree"
        sub = tree / "sub"
        sub.mkdir(parents=True)
        (sub / "one").touch()
        (sub / "broken").symlink_to(self.base)
        (tree / "alias").symlink_to(sub)
        (tree / "bad\nname").touch()
        (tree / os.fsdecode(b"\xff")).touch()
        os.mkfifo(tree / "pipe")
        # Enough entries to span multiple getdents64 buffers.
        names = [f"file-{i:04d}" for i in range(330)]
        for name in reversed(names):
            (tree / name).touch()
        expected = ["tree/" + name for name in names] + ["tree/sub/one"]
        self.assertEqual(self.execute("list", "tree/").splitlines(), expected)
        self.assertEqual(self.execute("under", "tree", "sub/one"), "tree/sub/one\n")
        self.assertEqual(self.execute("reuse", "tree"), "done\n")
        for name in ("alias", "alias/one", "sub/broken/one"):
            self.assertIn("symbolic link", self.execute("under", "tree", name, status=1))
        for name in ("/absolute", "sub/..", ".", "sub//one", "sub/"):
            self.assertIn("dot components", self.execute("under", "tree", name, status=1))
        self.assertIn("invalid discovery path", self.execute("under", "tree", "x" * 4096, status=1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
