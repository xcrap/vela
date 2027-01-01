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

# sort on strings shares its code with files(). One line per item.
SORT = r"""
import fs
import scan

fn main() {
    state = array(1)
    out = byteVector()
    fs.contents(arg(1), fs.every(), mut state, mut out, fn[](entry, data, mut state, mut out) {
        names = stringVector()
        start = 0
        for i in 0..data.len + 1 {
            if i == data.len || data[i] == '\n' {
                name = scan.asText(view(data, start, i - start))?
                push(mut names, name)
                start = i + 1
            }
        }
        sort(mut names)
        print(joinText(names, "\n"))
        return success(true)
    })?
}
"""

# One line per entry: kind, depth, size, digest and path, then any error.
WALK = r"""
import fs

fn digest(data: u8[]) -> u64 {
    h = 5381
    for c in data { h = (h * 33) ^ c }
    return h
}

fn run(mut out: byteVector) -> Result<u64> {
    flags = arg(3)
    filter = fs.every()
    filter.hidden = contains(flags, "h")
    filter.folders = contains(flags, "d")
    filter.others = contains(flags, "o")
    filter.sizes = contains(flags, "s")
    filter.errors = contains(flags, "e")
    filter.endings = arg(4)
    filter.skip = arg(5)
    limit = 1_000_000
    if arg(6) != "" { limit = arg(6).len }
    refuse = contains(flags, "x")
    state = array(2)
    done = success(0)
    if arg(1) == "walk" {
        done = fs.walk(arg(2), filter, mut state, mut out, fn[limit, refuse](entry, mut state, mut out) {
            state[0] = state[0] + 1
            push(mut out, text(u64(entry.kind)) + " " + text(entry.depth) + " " + text(entry.size) + " 0 " + entry.path + "|" + entry.error + "\n")
            if state[0] == limit && refuse { return failure("refused " + entry.path) }
            return success(state[0] != limit)
        })
    } else {
        done = fs.contents(arg(2), filter, mut state, mut out, fn[limit, refuse](entry, data, mut state, mut out) {
            state[0] = state[0] + 1
            if entry.size != data.len { return failure("size") }
            push(mut out, text(u64(entry.kind)) + " " + text(entry.depth) + " " + text(data.len) + " " + text(digest(data)) + " " + entry.path + "|" + entry.error + "\n")
            if state[0] == limit && refuse { return failure("refused " + entry.path) }
            return success(state[0] != limit)
        })
    }
    if done.ok && done.value != state[0] { return failure("count") }
    return done
}

fn main() {
    times = 1
    if contains(arg(3), "r") { times = 200 }
    for i in 1..times {
        scratch = byteVector()
        again = run(mut scratch)
        if contains(again.error, "Too many open files") { fail("leak") }
    }
    out = byteVector()
    done = run(mut out)
    data = heap(out.len)
    for i in 0..out.len { data[i] = out[i] }
    lines = slice(scanText(data), 0, out.len)?
    print(lines)
    if !done.ok { fail("ERROR " + done.error) }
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
// Linux returns batches until nothing is left. macOS returns everything in
// one marked piece, or ERANGE while the buffer is too small.
fn directoryRead(fd: u64, mut data: u8[]) -> u64 {
    if arg(2) != "parts" {
        if arg(2) == "small" && data.len < 200_000 { return 0 - 34 }
        size = entries(fd, mut data)
        if size > data.len { return size }
        return size + (1 << 62)
    }
    if data[data.len - 1] == fd {
        data[data.len - 1] = 0
        return 0
    }
    data[data.len - 1] = fd
    return entries(fd, mut data)
}
fn entries(fd: u64, mut data: u8[]) -> u64 {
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

    @unittest.skipUnless(sys.platform == "darwin", "about libSystem")
    def test_public_symbols(self):
        """App Store checks reject programs that import the private directory call."""
        used = subprocess.run(["/usr/bin/nm", "-u", self.exe], capture_output=True, text=True, check=True).stdout
        self.assertIn("_readdir", used)
        self.assertNotIn("getdirentries", used)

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

    def test_failure_leaves_no_state(self):
        """A listing that stops early must not affect the next one."""
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        for name in ("bad/x", "bad/y", "good/a", "good/b/c", "good/d"):
            (self.tree / name).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / name).touch()
        exe = build(self.base / "again.vel", """
fn main() {
    for i in 0..300 {
        bad = files("tree/bad")
        if bad.ok || !contains(bad.error, "Permission denied") { fail("bad " + bad.error) }
        good = files("tree/good")
        if !good.ok { fail(good.error) }
        if good.value != "tree/good/a\\ntree/good/b/c\\ntree/good/d" { fail("stale " + good.value) }
    }
}
""")
        (self.tree / "bad").chmod(0o400)
        try:
            run = subprocess.run(["/bin/sh", "-c", 'ulimit -n 20; exec "$0"', exe], cwd=self.base, text=True, capture_output=True)
            self.assertEqual((run.returncode, run.stderr), (0, ""))
        finally:
            (self.tree / "bad").chmod(0o700)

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


def model(top, flags="h", endings="", skip="", contents=False):
    """What fs.walk should deliver, as tuples of kind, depth, size, digest, path."""
    ends = tuple(e for e in endings.split("/") if e)
    skips = {e for e in skip.split("/") if e}
    found = []

    def digest(path):
        h = 5381
        for c in Path(path).read_bytes():
            h = (h * 33) % (1 << 64) ^ c
        return h

    def visit(path, name, depth):
        info = os.lstat(path)
        kind = 0 if stat.S_ISREG(info.st_mode) else 1 if stat.S_ISDIR(info.st_mode) else 2
        if depth:
            if name in skips or (name.startswith(".") and "h" not in flags):
                return
            if kind == 0 and endings and not name.endswith(ends):
                return
        if kind == 0:
            size = info.st_size if contents or "s" in flags else 0
            found.append((0, depth, size, digest(path) if contents else 0, path))
        elif not contents and (kind == 1 and "d" in flags or kind == 2 and "o" in flags):
            found.append((kind, depth, 0, 0, path))
        if kind == 1:
            for child in sorted(os.listdir(path), key=os.fsencode):
                visit(path + ("" if path.endswith("/") else "/") + child, child, depth + 1)
    visit(top, top, 0)
    return found


class Walk(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        source = WALK.replace("slice(scanText(data), 0, out.len)?", "scan.asText(data)?").replace("import fs\n", "import fs\nimport scan\n")
        source = source.replace("arg(6).len", "scan.integer(arg(6), 0).end")
        source = source.replace("limit = scan.integer(arg(6), 0).end", "limit = number(arg(6))")
        source += "\nfn number(s: string) -> u64 {\n    v = scan.integer(s, 0)\n    return u64(v.value)\n}\n"
        cls.exe = build(cls.base / "walk.vel", source)

    def call(self, what, top, flags="h", endings="", skip="", limit="", status=0, files=None):
        def low():
            import resource
            resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))
        run = subprocess.run([self.exe, what, top, flags, endings, skip, limit], cwd=self.base, capture_output=True,
                             text=True, timeout=120, preexec_fn=low if files else None)
        self.assertEqual(run.returncode, status, run.stderr)
        rows = []
        for line in run.stdout.split("|"):
            rows.append(line)
        # Paths may hold spaces and newlines, never a bar. Errors end the line.
        rows, text = [], run.stdout[:-1]
        while text:
            head, _, text = text.partition("|")
            error, _, text = text.partition("\n")
            kind, depth, size, digest, path = head.split(" ", 4)
            rows.append((int(kind), int(depth), int(size), int(digest), path) + ((error,) if error else ()))
        return (rows, run.stderr) if status else rows

    def grow(self):
        for name in ("z.c", "a.h", "a/y.c", "a/sub/one.c", "a/sub/.two.c", ".git/config", ".hid", "b.git/x.c", "new\nline.c",
                     "é.c", "🌊/c", "target/t.c", "a/target/t.c", ".c", "c", "a!", "a0/k"):
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode() * len(name))
        (self.tree / "empty").mkdir()
        (self.tree / "none.c").touch()
        (self.tree / "loop").symlink_to(self.tree)
        (self.tree / "broken.c").symlink_to("absent")
        os.mkfifo(self.tree / "pipe.c")

    def test_filters(self):
        self.grow()
        os.chdir(self.base)
        for flags in ("", "h", "hd", "ho", "hs", "hdose", "dos"):
            for endings, skip in (("", ""), (".c", ""), (".c/.h", ".git"), ("/", "/"), ("", "target/a0/.git"), ("one.c", "sub"), (".c", "z.c")):
                self.assertEqual(self.call("walk", "tree", flags, endings, skip), model("tree", flags, endings, skip), (flags, endings, skip))
                self.assertEqual(self.call("contents", "tree", flags, endings, skip), model("tree", flags, endings, skip, True))

    def test_roots(self):
        self.grow()
        os.chdir(self.base)
        for top in ("tree", "tree/", "tree//", ".", "tree/z.c", "tree/empty", "tree/pipe.c", "/dev/null", str(self.tree), "tree/loop/"):
            self.assertEqual(self.call("walk", top, "hdos"), model(top, "hdos"), top)
            self.assertEqual(self.call("contents", top), model(top, "h", contents=True), top)
        for what in ("walk", "contents"):
            self.assertIn("symbolic link", self.call(what, "tree/loop", status=1)[1])
            self.assertIn("absent: No such file", self.call(what, "absent", status=1)[1])
            self.assertEqual(self.call(what, "absent", "he"), [(2, 0, 0, 0 if what == "walk" else 5381, "absent", "absent: No such file or directory")])
            self.assertIn("No such file", self.call(what, "", status=1)[1])
            self.assertIn("File name too long", self.call(what, "x/" * 3000, status=1)[1])

    def test_early_exit_closes_directories(self):
        folder = self.tree
        for i in range(8):
            folder = folder / "deep"
            folder.mkdir()
            (folder / "a").touch()
        os.chdir(self.base)
        for what in ("walk", "contents"):
            whole = model("tree", contents=what == "contents")
            for limit in range(1, 9):
                # 200 walks with at most twenty descriptors would expose a leak.
                self.assertEqual(self.call(what, "tree", "hr", limit=str(limit), files=20), whole[:limit])
                rows, error = self.call(what, "tree", "hrx", limit=str(limit), status=1, files=20)
                self.assertEqual(rows, whole[:limit])
                self.assertIn("ERROR refused " + whole[limit - 1][4], error)
            self.assertIn("Too many open files", self.call(what, "tree", status=1, files=8)[1])

    def test_sizes_around_the_buffer(self):
        edge = 1 << 20
        for i, size in enumerate((0, 1, 4096, edge - 1, edge, edge + 1, 2 * edge - 1, 2 * edge, 2 * edge + 1, 5_000_001)):
            (self.tree / f"{i}").write_bytes(os.urandom(1000) * (size // 1000) + b"x" * (size % 1000))
        os.chdir(self.base)
        self.assertEqual(self.call("contents", "tree"), model("tree", contents=True))

    def test_large_directories(self):
        """More names than any buffer holds at first, between two small directories."""
        for name in ("a/one", "z/two"):
            (self.tree / name).parent.mkdir()
            (self.tree / name).write_text(name)
        for i in range(6000):
            path = self.tree / "m" / f"{i:04d}{'n' * 200}"
            path.parent.mkdir(exist_ok=True)
            path.touch()
        os.chdir(self.base)
        for what in ("walk", "contents"):
            self.assertEqual(self.call(what, "tree"), model("tree", contents=what == "contents"))

    def test_huge_file_is_an_error(self):
        with open(self.tree / "a", "wb") as sparse:
            sparse.truncate(1 << 30)
        (self.tree / "b").write_text("x")
        self.assertIn("tree/a: File too large", self.call("contents", "tree", status=1)[1])
        rows = self.call("contents", "tree", "he")
        self.assertEqual([r[4:] for r in rows], [("tree/a", "tree/a: File too large"), ("tree/b",)])

    def test_unreadable(self):
        if os.geteuid() == 0:
            self.skipTest("root ignores permissions")
        for name in ("a/x", "b", "c/y", "d"):
            (self.tree / name).parent.mkdir(exist_ok=True)
            (self.tree / name).write_text(name)
        for mode in (0o400, 0o100, 0):
            (self.tree / "a").chmod(mode)
            (self.tree / "b").chmod(0)
            try:
                for what in ("walk", "contents"):
                    self.assertIn("tree/a: Permission denied", self.call(what, "tree", status=1)[1])
                    rows = self.call(what, "tree", "he")
                    bad = [r[4:] for r in rows if len(r) > 5]
                    self.assertEqual(bad, [("tree/a", "tree/a: Permission denied")] +
                                     ([("tree/b", "tree/b: Permission denied")] if what == "contents" else []))
                    self.assertEqual([r[4] for r in rows], ["tree/a", "tree/b", "tree/c/y", "tree/d"])
            finally:
                (self.tree / "a").chmod(0o700)
                (self.tree / "b").chmod(0o600)

    def test_short_reads(self):
        """Only APFS and HFS+ may end a file at a short read."""
        exe = build(self.base / "settled.vel", "import fs\nfn main() {\n" + "".join(
            f"    print(fs.walkSettled({fd}))\n" for fd in ("0", "99", "0x7fffffff", "0x80000000", "0xffffffff", "1 << 63", "~0")) + "}\n")
        (self.tree / "a").write_text("x")
        for source, expected in ((self.tree / "a", sys.platform == "darwin"), ("/dev/null", False)):
            with open(source) as given:
                run = subprocess.run([exe], stdin=given, capture_output=True, text=True)
            self.assertEqual((run.returncode, run.stdout.split()), (0, [str(expected).lower()] + ["false"] * 6))
        read, write = os.pipe()
        try:
            run = subprocess.run([exe], stdin=read, capture_output=True, text=True)
            self.assertEqual(run.stdout.split(), ["false"] * 7, run.stderr)
        finally:
            os.close(read)
            os.close(write)

    def test_compressed_files(self):
        """macOS stores these system files compressed. A short read must still be the end."""
        tested = 0
        for top in ("/usr/share/sandbox", "/usr/lib/system/introspection"):
            if sys.platform == "darwin" and os.path.isdir(top):
                expected = model(top, contents=True)
                tested += sum(bool(os.lstat(row[4]).st_flags & stat.UF_COMPRESSED) for row in expected)
                self.assertEqual(self.call("contents", top), expected)
        if not tested:
            self.skipTest("no compressed files here")

    def test_files_that_change(self):
        """Truncation, growth and replacement by a pipe or a link never trap or hang."""
        names = [str(self.tree / f"{i:02d}") for i in range(40)]
        outside = self.base / "outside"
        outside.write_text("secret")
        self.addCleanup(outside.unlink)
        worker = subprocess.Popen([sys.executable, "-c", """
import os, random, sys
outside, *names = sys.argv[1:]
while True:
    p = random.choice(names)
    try: os.unlink(p)
    except OSError: pass
    k = random.randrange(5)
    if k == 0: os.mkfifo(p)
    elif k == 1: os.symlink(outside, p)
    elif k == 2: os.mkdir(p); os.rmdir(p)
    else:
        with open(p, "wb") as f: f.write(b"y" * random.randrange(3 << 20)); f.truncate(random.randrange(1 << 20))
""", str(outside), *names])
        try:
            for _ in range(40):
                for row in self.call("contents", "tree", "he"):
                    self.assertNotEqual(row[2], 6, "followed a link")
        finally:
            worker.kill()
            worker.wait()


def grep(top, pattern, mode="", **filters):
    """What bench/io/programs/grep.vel should print for one tree."""
    out, pattern = b"", os.fsencode(pattern)
    for row in model(top, filters.get("flags", "h"), filters.get("endings", ""), filters.get("skip", ""), contents=True):
        path, data = os.fsencode(row[4]), Path(row[4]).read_bytes()
        if pattern not in data:
            continue
        lines = [(i, line) for i, line in enumerate(data.split(b"\n"), 1) if pattern in line]
        if mode == "-l":
            out += path + b"\n"
        elif mode == "-c":
            out += b"%s:%d\n" % (path, len(lines))
        elif b"\0" in data:
            out += b"Binary file " + path + b" matches\n"
        else:
            out += b"".join(path + b":" + (b"%d:" % i if mode == "-n" else b"") + line + b"\n" for i, line in lines)
    return out


class Grep(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.exe = cls.base / "grep"
        done = subprocess.run([ROOT / "vela", "build", ROOT / "bench/io/programs/grep.vel", "-o", cls.exe],
                              cwd=ROOT, capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError(done.stderr)

    def call(self, *argv, status=0, **options):
        run = subprocess.run([self.exe, *argv], cwd=self.base, capture_output=True, timeout=120, **options)
        self.assertEqual(run.returncode, status, (argv, run.stderr[-500:]))
        return run.stdout if status != 2 else (run.stdout, run.stderr.decode())

    def compare(self, pattern, **filters):
        extra = []
        for key, option in (("endings", "-e"), ("skip", "-s")):
            extra += [option, filters[key]] if key in filters else []
        extra += ["-H"] if filters.get("flags") == "" else []
        for mode in ("", "-n", "-c", "-l"):
            expected = grep("tree", pattern, mode, **filters)
            found = self.call(*extra, *([mode] if mode else []), "--", pattern, "tree", status=0 if expected else 1)
            self.assertEqual(found, expected, (pattern, mode, filters))

    def test_line_shapes(self):
        os.chdir(self.base)
        cases = (b"", b"\n", b"x", b"ab", b"ab\n", b"\nab", b"\n\nab\n\n", b"abab\nab", b"a\nb", b"ab\r\nab", b"\0ab", b"ab\n\0", b"\0",
                 b"x" * 200_000 + b"ab" + b"y" * 200_000, b"ab\n" * 50_000, b"ab\xff\xfe\n\xffab", b"aab\naaab\n", b"a" * 1000)
        for i, data in enumerate(cases):
            (self.tree / f"{i:02d}").write_bytes(data)
        for pattern in ("ab", "a", "b", "aab", "abab", "missing", "\r", "ab\r", "x" * 300):
            self.compare(pattern)

    def test_random_text(self):
        os.chdir(self.base)
        rng = random.Random(5)
        for i in range(120):
            path = self.tree / rng.choice((".", "a", "b/c", ".h", "skip")) / f"{i}{rng.choice(('.c', '.h', ''))}"
            path.parent.mkdir(parents=True, exist_ok=True)
            letters = rng.choice(("ab\n", "abc \n", "a\n", "abcdefgh\n\0"))
            path.write_text("".join(rng.choices(letters, k=rng.choice((0, 1, 15, 16, 17, 64, 200, 5000)))))
        for pattern in ("a", "ab", "aa", "abc", "b a", "hgfe", "aaaaaaaa"):
            self.compare(pattern)
            self.compare(pattern, endings=".c/.h", skip="skip")
            self.compare(pattern, flags="", endings=".c")

    def test_boundaries_of_the_shared_buffer(self):
        os.chdir(self.base)
        edge = 1 << 20
        for size in (edge - 1, edge, edge + 1, 2 * edge + 3):
            (self.tree / f"{size}").write_bytes(b"z\n" * ((size - 6) // 2) + b"z" * (size % 2) + b"needle")
        (self.tree / "after").write_text("nothing")
        self.compare("needle")

    def test_usage_and_errors(self):
        (self.tree / "a").write_text("-n word\n")
        os.chdir(self.base)
        self.assertEqual(self.call("-n", "--", "-n", "tree"), b"tree/a:1:-n word\n")
        self.assertEqual(self.call("word", "tree/a"), b"tree/a:-n word\n")
        self.assertEqual(subprocess.run([self.exe, "-l", "word"], cwd=self.tree, capture_output=True).stdout, b"./a\n")
        for bad in ((), ("",), ("-x", "word"), ("a\nb", "tree")):
            self.call(*bad, status=1)
        out, error = self.call("word", "absent", status=2)
        self.assertEqual((out, error), (b"", "grep: absent: No such file or directory\n"))
        if os.geteuid():
            (self.tree / "b").write_text("word")
            (self.tree / "c").write_text("word")
            (self.tree / "b").chmod(0)
            out, error = self.call("-l", "word", "tree", status=2)
            self.assertEqual((out, error), (b"tree/a\ntree/c\n", "grep: tree/b: Permission denied\n"))

    def test_closed_output(self):
        for i in range(50):
            (self.tree / f"{i}").write_text("word\n" * 20_000)
        read, write = os.pipe()
        os.close(read)
        try:
            run = subprocess.run([self.exe, "word", "tree"], cwd=self.base, stdout=write, stderr=subprocess.PIPE, timeout=60)
        finally:
            os.close(write)
        self.assertNotEqual(run.returncode, 0)


class Sorting(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.exe = build(cls.base / "sorted.vel", SORT)

    def check(self, items):
        (self.base / "items").write_bytes(b"\n".join(items))
        run = subprocess.run([self.exe, "items"], cwd=self.base, capture_output=True, timeout=60)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertTrue(run.stdout == b"\n".join(sorted(items)) + b"\n", items[:20])

    def test_shapes(self):
        """Shared starts, ties after six bytes, and items that start with each other."""
        rng = random.Random(8)
        letters = ("ab", "abc\x01", "\x01", "é\x7f\x80🌊z", "0123456789")
        for count in (*range(1, 24), 63, 64, 65, 200, 1000):
            for start in ("", "a", "shared/start/", "é" * 9):
                for text in letters:
                    size = rng.choice((1, 3, 6, 7, 20))
                    self.check([(start + "".join(rng.choices(text, k=rng.randrange(size + 1)))).encode() for _ in range(count)])

    def test_ties(self):
        rng = random.Random(9)
        for ties in (2, 15, 16, 17, 18, 40, 500):
            items = [b"start" + b"%06d" % group + b"%03d" % i for group in range(5) for i in range(ties)]
            for order in (items, items[::-1], rng.sample(items, len(items)), rng.choices(items, k=len(items))):
                self.check(order)

    def test_large(self):
        rng = random.Random(10)
        for count in (15, 16, 17, 65_535, 65_536, 65_537):
            self.check([b"%x" % rng.getrandbits(44) for _ in range(count)])
            self.check([b"tied by prefix %d" % rng.getrandbits(44) for _ in range(count)])


class Simulated(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        source = re.sub(r"^extern fn .*\n", "", SERVICES.read_text(), flags=re.M)
        for name in ("clockMilliseconds", "listUnder"):
            source = re.sub(rf"^fn {name}\(.*?^}}\n", "", source, flags=re.M | re.S)
        cls.exe = build(cls.base / "sim.vel", source + KERNEL)

    def scene(self, letters):
        """The same tree must look the same however the system lists it."""
        found = [self.listed(letters, style) for style in ("parts", "whole", "small")]
        self.assertEqual(found[0], found[1], letters)
        self.assertEqual(found[0], found[2], letters)
        return found[0]

    def listed(self, letters, style):
        run = subprocess.run([self.exe, letters, style], text=True, capture_output=True, timeout=30)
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
