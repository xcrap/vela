"""Directory traversal against an independent reference and a simulated kernel."""
import errno
import os
from pathlib import Path
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SERVICES = ROOT / "packages/vela/src/runtime/services.vel"

LIST = """
fn main() {
    found = files(arg(1))
    if arg(2) != "" { found = files(arg(1), arg(2)) }
    if !found.ok { fail("ERROR " + found.error) }
    print(found.value)
}
"""

# A kernel made of Vela functions. Each letter of the scenario is one entry of
# the root. Descriptor 9 is the root, 10 + i is the directory at entry i, and
# the last byte of the buffer remembers which descriptor was just drained.
KERNEL = r"""
fn directoryOpen(parent: u64, name: string, search: u64) -> u64 {
    if name == "root" { print("open 9")
        return 9 }
    i = name[0] - 'a'
    c = scene(i)
    if c == 'X' { return 0 - 13 }
    print("open " + text(10 + i))
    return 10 + i
}
fn directoryClose(fd: u64) { print("close " + text(fd)) }
fn scene(i: u64) -> u64 { s = arg(1)
    return s[i] }
fn put(mut data: u8[], at: u64, kind: u64, name: string) -> u64 {
    width = (name.len + 27) / 8 * 8
    for i in 0..width { data[at + i] = 0 }
    data[at + 16] = width
    data[at + 18] = kind
    for i in 0..name.len { data[at + 19 + i] = name[i] }
    return at + width
}
fn directoryRead(fd: u64, mut data: u8[]) -> u64 {
    if data[data.len - 1] == fd {
        data[data.len - 1] = 0
        return 0
    }
    data[data.len - 1] = fd
    at = put(mut data, 0, 4, ".")
    at = put(mut data, at, 4, "..")
    if fd != 9 { return put(mut data, at, 8, "leaf") }
    names = "abcdefghijklmnop"
    s = arg(1)
    for j in 0..s.len {
        i = s.len - 1 - j
        name = slice(names, i, i + 1)
        kind = 0
        if s[i] == 'F' { kind = 8 }
        if s[i] == 'D' || s[i] == 'C' || s[i] == 'X' { kind = 4 }
        if s[i] == 'L' { kind = 10 }
        if s[i] == 'P' { kind = 1 }
        if s[i] == 'E' { return 0 - 5 }
        start = at
        at = put(mut data, at, kind, name.value)
        if s[i] == '0' { data[start + 16] = 0 }
        if s[i] == '1' { data[start + 16] = 19 }
        if s[i] == '9' { data[start + 17] = 255 }
        if s[i] == 'N' { data[start + 19] = 0 }
        if s[i] == 'T' { for k in start + 19..at { data[k] = 'x' } }
        if s[i] == 'U' { data[start + 19] = 255 }
    }
    return at
}
fn identity(mut data: u8[], node: u64, kind: u64) {
    for i in 0..24 { data[i] = 0 }
    data[0] = 7
    data[8] = node
    data[17] = kind << 4
}
fn directoryStat(fd: u64, mut data: u8[]) -> u64 {
    if fd >= 10 && scene(fd - 10) == 'S' { return 0 - 5 }
    node = fd
    if fd >= 10 && scene(fd - 10) == 'C' { node = 9 }
    identity(mut data, node, 4)
    return 0
}
fn directoryEntry(parent: u64, name: string, mut data: u8[]) -> u64 {
    if name == "root" { identity(mut data, 9, 4)
        return 0 }
    print("look " + name)
    c = 'F'
    if name != "leaf" { c = scene(name[0] - 'a') }
    if c == 'V' { return 0 - 2 }
    if c == 'x' { return 0 - 13 }
    kind = 8
    if c == 'd' || c == 'D' || c == 'S' || c == 'C' || c == 'X' { kind = 4 }
    if c == 'L' || c == 'l' { kind = 10 }
    if c == 'P' { kind = 1 }
    identity(mut data, 50, kind)
    return 0
}
fn directoryError(path: string, code: u64) -> Result { return failure(path + " " + text(0 - code)) }
fn main() {
    found = listFiles("root")
    if found.ok { print("= " + found.value) } else { print("! " + found.error) }
}
"""


def build(path, source):
    path.write_text(source)
    exe = path.with_suffix("")
    run = subprocess.run([ROOT / "vela", "build", path, "-o", exe], cwd=ROOT, text=True, capture_output=True, timeout=200)
    if run.returncode:
        raise AssertionError(run.stdout + run.stderr)
    return exe


def reference(top):
    """Sorted siblings, depth first, regular files only. Bytes in and out."""
    shown = top if top.endswith(b"/") else top + b"/"
    mode = os.lstat(top).st_mode
    if stat.S_ISREG(mode):
        return [top] if b"\n" not in top else []
    found = []
    if stat.S_ISDIR(mode):
        for name in sorted(os.listdir(top)):
            kind = os.lstat(shown + name).st_mode
            if stat.S_ISDIR(kind):
                found += reference(shown + name)
            elif stat.S_ISREG(kind) and b"\n" not in shown + name:
                try:
                    name.decode()
                except UnicodeDecodeError:
                    continue
                found.append(shown + name)
    return found


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="vela-walk-")
        cls.addClassCleanup(folder.cleanup)
        cls.base = Path(folder.name).resolve()

    def setUp(self):
        self.tree = self.base / "tree"
        self.tree.mkdir()
        self.addCleanup(shutil.rmtree, self.tree)


class Files(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.exe = build(cls.base / "list.vel", LIST)

    def listing(self, *args, status=0):
        run = subprocess.run([self.exe, *args], cwd=self.base, capture_output=True, timeout=60)
        self.assertEqual(run.returncode, status, run.stderr)
        return run.stderr if status else run.stdout

    def agree(self, top=b"tree"):
        os.chdir(self.base)
        self.assertEqual(self.listing(top), b"\n".join(reference(top)) + b"\n")

    def test_order_and_types(self):
        for name in ("z", "a.txt", "a/y", "a/sub/one", "a/sub/two", ".hidden", "bad\nname", "a!/b", "a0/b", "é", "e\u0301x",
                     "🌊", "a/\x01", "in\nside/file", "sp ace", "-n"):
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (self.tree / "empty").mkdir()
        (self.tree / "loop").symlink_to(self.tree)
        (self.tree / "broken").symlink_to("absent")
        (self.tree / "link").symlink_to("z")
        os.mkfifo(self.tree / "pipe")
        for top in (b"tree", b"tree/", b"tree//", b"tree/a", b"tree/z", b"tree/pipe", b"tree/link", b"tree/loop", b"tree/empty", b"."):
            self.agree(top)
        self.assertEqual(self.listing("tree", "a/sub"), b"tree/a/sub/one\ntree/a/sub/two\n")

    def test_random_trees(self):
        rng = random.Random(5)
        for turn in range(12):
            top = self.tree / str(turn)
            folders = [top]
            top.mkdir()
            for i in range(rng.randrange(400)):
                name = "".join(rng.choice("ab.-_é~ Z0") for _ in range(rng.randrange(1, 14)))
                path = rng.choice(folders) / name
                if name in (".", "..") or os.path.lexists(path):
                    continue
                kind = rng.randrange(10)
                if kind < 2:
                    path.mkdir()
                    folders.append(path)
                elif kind == 2:
                    path.symlink_to(rng.choice(folders))
                else:
                    path.touch()
            self.agree(os.fsencode(top))

    def test_batches(self):
        # Every name length, and enough entries to refill the buffer often.
        for size in range(1, 256):
            (self.tree / ("n" * size)).touch()
        wide = self.tree / "wide"
        wide.mkdir()
        for i in range(3000):
            (wide / f"{i * 7919 % 3000:04d}").touch()
        self.agree()

    def test_long_paths(self):
        # Descend by descriptor, since the whole path exceeds PATH_MAX.
        part = "d" * 200
        fd = os.open(self.tree, os.O_RDONLY)
        for i in range(22):
            os.mkdir(part, dir_fd=fd)
            below = os.open(part, os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = below
        os.close(fd)
        self.assertIn(b"File name too long", self.listing("tree", status=1))

    def test_errors(self):
        self.assertIn(b"ERROR absent: No such file", self.listing("absent", status=1))
        self.assertIn(b"No such file", self.listing("", status=1))
        (self.tree / "file").touch()
        self.assertIn(b"Not a directory", self.listing("tree/file/x", status=1))
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        closed = self.tree / "closed"
        closed.mkdir()
        (closed / "x").touch()
        # Readable without search, searchable without read, and neither.
        for mode in (0o400, 0o100, 0):
            closed.chmod(mode)
            try:
                self.assertIn(b"ERROR tree: Permission denied", self.listing("tree", status=1))
            finally:
                closed.chmod(0o700)
        (closed / "x").unlink()
        closed.chmod(0o400)
        try:  # Nothing inside needs a lookup.
            self.assertEqual(self.listing("tree"), b"tree/file\n")
        finally:
            closed.chmod(0o700)

    def test_changing_tree(self):
        names = [self.tree / f"{i:03d}" for i in range(300)]
        for path in names:
            path.touch()
        keep = self.tree / "zz"
        keep.touch()
        worker = subprocess.Popen([sys.executable, "-c", "import os,sys\nwhile True:\n for p in sys.argv[1:]:\n  "
                                   "try: os.unlink(p)\n  except OSError: open(p, 'w').close()", *map(str, names)])
        try:
            for _ in range(60):
                lines = self.listing("tree").decode().split()
                self.assertEqual(lines, sorted(set(lines)))
                self.assertIn("tree/zz", lines)
        finally:
            worker.kill()
            worker.wait()


class Simulated(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        source = re.sub(r"^extern fn .*\n", "", SERVICES.read_text(), flags=re.M)
        for name in ("clockMilliseconds", "listUnder"):
            source = re.sub(rf"^fn {name}\(.*?^}}\n", "", source, flags=re.M | re.S)
        cls.exe = build(cls.base / "sim.vel", source + KERNEL)

    def scene(self, letters):
        run = subprocess.run([self.exe, letters], text=True, capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = run.stdout.splitlines()
        opened = [x[5:] for x in lines if x.startswith("open ")]
        closed = [x[6:] for x in lines if x.startswith("close ")]
        self.assertEqual(sorted(opened), sorted(closed), "leaked descriptor in " + letters)
        looked = [x[5:] for x in lines if x.startswith("look ")]
        answer = run.stdout[max(run.stdout.rfind("\n= "), run.stdout.rfind("\n! ")) + 1:].rstrip("\n")
        return answer, looked

    def test_one_lookup_when_types_are_known(self):
        answer, looked = self.scene("FDFLPF")
        self.assertEqual(answer, "= root/a\nroot/b/leaf\nroot/c\nroot/f")
        self.assertEqual(looked, ["f", "leaf"])

    def test_unknown_types(self):
        answer, looked = self.scene("fdflpd")
        self.assertEqual(answer, "= root/a\nroot/b/leaf\nroot/c\nroot/e\nroot/f/leaf")
        self.assertEqual(sorted(looked), sorted(["a", "b", "c", "d", "e", "f", "leaf", "leaf"]))

    def test_cycles_and_vanished_names(self):
        self.assertEqual(self.scene("FCF")[0], "= root/a\nroot/c")
        self.assertEqual(self.scene("FV")[0], "= root/a")
        self.assertEqual(self.scene("V")[0], "= ")

    def test_failures_close_everything(self):
        for letters, code in (("FFX", 13), ("FSf", 5), ("FFx", 13), ("FE", 5), ("DDX", 13)):
            self.assertEqual(self.scene(letters)[0], f"! root {code}", letters)

    def test_malformed_records(self):
        for bad in "019NT":
            for letters in (bad, "F" + bad, bad + "F", "D" + bad + "D"):
                self.assertEqual(self.scene(letters)[0], "! root 5", letters)
        self.assertEqual(self.scene("FUF")[0], "= root/a\nroot/c")


if __name__ == "__main__":
    unittest.main(verbosity=2)
