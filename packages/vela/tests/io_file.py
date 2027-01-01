"""Whole-file reads and writes on macOS, from empty files to 1 GiB, and
sizes and ranges on every system.

The reader trusts nothing about a file except what read returns. These tests
change the size behind its back, both with a synthetic fstat result and with a
second process, and interrupt it with signals.
"""
import filecmp
import os
from pathlib import Path
import platform
import random
import resource
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[3]
DRIVER = ROOT / ".build/darwin-arm64/vela-darwin"
MIB = 1 << 20
GIB = 1 << 30
PROGRAM = """fn number(s: string) -> u64 {
    n = 0
    for c in s { n = n * 10 + c - '0' }
    return n
}

// Hold address space without touching it, then read.
fn crowded(path: string, small: string) -> Result {
    a = heap(1073741824)
    b = heap(1073741824)
    c = heap(1073741824)
    a[0] = 1
    b[1] = 2
    c[2] = 3
    big = readBlob(path)
    print("big " + big.error)
    text = readFile(path)
    print("text " + text.error)
    next = readBlob(small)?
    print(next.len)
    print(a[0] + b[1] + c[2])
    return success("")
}

// Hold one file per frame while deeper frames read, recycle and collect.
fn nest(folder: string, depth: u64) -> Result<u64> {
    if depth == 0 { return success(0) }
    path = folder + "/" + text(depth)
    data = readBlob(path)?
    words = readFile(path)?
    below = nest(folder, depth - 1)?
    again = readBlob(path)?
    if data != again { return failure("lost " + path) }
    if words != readFile(path)? { return failure("lost the text of " + path) }
    return success(below + data.len)
}

fn ends(s: string) -> u64 { return s.len + s[0] + s[s.len - 1] }

fn main() {
    mode = arg(1)
    if mode == "signals" {
        // The altered runtime installs its handler on the first read.
        ready = readBlob(arg(4))?
        print("ready " + text(ready.len))
    }
    if mode == "text" {
        read = readFile(arg(2))
        if !read.ok { print("error " + read.error) }
        else {
            print(read.value.len)
            if arg(3) != "" { writeFile(arg(3), read.value)? }
        }
    } else if mode == "write" {
        // Write the whole of one file to another path and report the result.
        written = writeBlob(arg(3), readBlob(arg(2))?)
        if written.ok { print("ok") } else { print("error " + written.error) }
    } else if mode == "crowded" {
        crowded(arg(2), arg(3))?
    } else if mode == "nest" {
        print(nest(arg(2), number(arg(3)))?)
    } else if mode == "each" {
        // One pass over a folder of numbered files, holding none of them.
        total = 0
        for i in 1..number(arg(3)) + 1 {
            data = readBlob(arg(2) + "/" + text(i))?
            total = total + data.len + data[data.len - 1]
        }
        print(total)
    } else if mode == "texts" {
        // No name ever holds a text.
        total = 0
        for i in 0..number(arg(3)) { total = total + ends(readFile(arg(2))?) }
        print(total)
    } else if mode == "many" {
        // Early results must survive the collections of later reads.
        first = readBlob(arg(2))?
        text = readFile(arg(2))?
        total = 0
        for i in 0..number(arg(4)) {
            next = readBlob(arg(3))?
            words = readFile(arg(3))?
            total = total + next.len + words.len + next[next.len - 1]
        }
        print(total)
        writeBlob(arg(5), first)?
        writeFile(arg(5) + ".text", text)?
    } else {
        read = readBlob(arg(2))
        if !read.ok { print("error " + read.error) }
        else {
            print(read.value.len)
            if arg(3) != "" { writeBlob(arg(3), read.value)? }
        }
    }
}
"""

HANDLES = """import fs

fn number(s: string) -> u64 {
    n = 0
    for c in s { n = n * 10 + c - '0' }
    return n
}

fn show(what: string, found: Result<u64>) {
    if found.ok { print(what + " " + text(found.value)) }
    else { print(what + " error " + found.error) }
}

fn attempt(file: u64, offset: u64, mut buffer: u8[]) {
    show(text(file) + " " + text(offset), fs.readAt(file, offset, mut buffer))
}

fn main() {
    mode = arg(1)
    path = arg(2)
    none = bytes(0)
    if mode == "size" {
        show("size", fs.size(path))
    } else if mode == "range" {
        // Print what readAt found and keep the whole buffer, filled with 238 before.
        offset = number(arg(3))
        buffer = heap(number(arg(4)))
        for i in 0..buffer.len { buffer[i] = 238 }
        show("range", fs.open(path, mut buffer, fn[offset](file, size, mut buffer) {
            return fs.readAt(file, offset, mut buffer)
        }))
        writeBlob(arg(5), freeze(buffer))?
    } else if mode == "random" {
        // Compare many ranges with the same bytes of the whole file.
        whole = readFile(path)?
        turns = number(arg(3))
        buffer = bytes(5000)
        bad = fs.open(path, mut buffer, fn[whole, turns](file, size, mut buffer) {
            if size != whole.len { return failure("size") }
            seed = 7
            wrong = 0
            for turn in 0..turns {
                seed = seed * 6364136223846793005 + 1442695040888963407
                at = (seed >> 20) % (size + 2)
                found = fs.readAt(file, at, mut buffer)?
                want = 0
                if at < size { want = size - at }
                if want > buffer.len { want = buffer.len }
                if found != want { wrong = wrong + 1 }
                for i in 0..found {
                    if buffer[i] != whole[at + i] { wrong = wrong + 1 }
                }
            }
            return success(wrong)
        })?
        print(bad)
    } else if mode == "closed" {
        // Every way out of use closes the file, so its number comes back.
        seen = 0
        for turn in 0..3000 {
            result = fs.open(path, mut none, fn[turn](file, size, mut buffer) {
                if turn % 3 == 0 { return failure(text(file)) }
                if turn % 3 == 1 { fs.readAt(1 << 40, 0, mut buffer)? }
                return success(file)
            })
            if turn == 2 { seen = result.value }
            if turn % 3 == 2 && result.value != seen { fail("descriptor " + text(result.value)) }
        }
        print("closed")
    } else if mode == "hostile" {
        // None of these may reach memory outside the buffer.
        small = bytes(8)
        attempt(99, 0, mut small)
        attempt(0x7fffffff, 0, mut small)
        for bit in 31..64 { attempt(1 << bit, 0, mut small) }
        attempt(~0, 0, mut small)
        show("open", fs.open(path, mut small, fn[](file, size, mut small) {
            top = 1 << 63
            attempt(file, size, mut small)
            attempt(file, size - 3, mut small)
            attempt(file, size + 1, mut small)
            for i in 0..20 { attempt(file, top - 10 + i, mut small) }
            for i in 0..10 { attempt(file, ~0 - i, mut small) }
            return fs.readAt(file, 0, mut small)
        }))
        attempt(0, ~0, mut none)
        show("name", fs.fileOpen(""))
        show("length", fs.fileLength("made up", ~0))
        show("length", fs.fileLength("made up", 99))
        for byte in small { print(byte) }
    } else if mode == "text" {
        // The last bytes of a file from a recycled buffer stay out of sight.
        for turn in 0..number(arg(3)) {
            data = readBlob(path)?
            words = readFile(path)? + "!"
            if words.len != data.len + 1 || words[data.len] != '!' { fail("length") }
            for i in 0..3 {
                if data.len > i && words[data.len - 1 - i] != data[data.len - 1 - i] { fail("contents") }
            }
        }
        print("same")
    }
}
"""


APPLE = platform.system() == "Darwin" and platform.machine() == "arm64"
apple = unittest.skipUnless(APPLE, "about the whole-file reader and writer of a Mac")


def pattern(size, seed=0):
    block = random.Random(size ^ seed).randbytes(min(size, 1 << 16))
    return (block * (size // max(len(block), 1) + 1))[:size]


class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".build").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT / ".build")
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.source = cls.work / "probe.vel"
        cls.source.write_text(PROGRAM)
        cls.app = cls.work / "probe"
        cls.handles = cls.work / "handles"
        cls.handles.with_suffix(".vel").write_text(HANDLES)
        for source, app in ((cls.source, cls.app), (cls.handles.with_suffix(".vel"), cls.handles)):
            subprocess.run([ROOT / "vela", "build", source, "-o", app], cwd=ROOT, check=True,
                           capture_output=True, env=dict(os.environ, VELA_DRIVER="self-hosted"))

    def setUp(self):
        self.out = self.work / (self._testMethodName + ".out")

    def call(self, *args, app=None, **options):
        run = subprocess.run([app or self.app, *map(str, args)], cwd=self.work, capture_output=True,
                             timeout=120, **options)
        self.assertEqual((run.returncode, run.stderr), (0, b""), run.stdout[:300])
        return run.stdout.decode().rstrip("\n")

    def same(self, path, size, mode="blob", app=None):
        self.assertEqual(self.call(mode, path, self.out, app=app), str(size))
        self.assertTrue(filecmp.cmp(path, self.out, shallow=False), (mode, size))

    @apple
    def test_sizes(self):
        path = self.work / "sizes"
        sizes = [*range(0, 40), 4095, 4096, 4097, 16383, 16384, 16385, 65535, 65536, 65537,
                 MIB - 1, MIB, MIB + 1, 2 * MIB, 16 * MIB - 1, 16 * MIB, 16 * MIB + 1, 119_000_000]
        for size in sizes:
            path.write_bytes(pattern(size))
            self.same(path, size)
            path.write_bytes(pattern(size).translate(bytes(32 + i % 90 for i in range(256))))
            self.same(path, size, "text")

    @apple
    def test_text_is_checked_at_every_size(self):
        path = self.work / "words"
        bad = "error expected NUL-free UTF-8 text"
        for size in (1, 2, 17, 18, 19, 20, 33, 64, 4096, 65536, MIB - 1, MIB, MIB + 1, 17 * MIB):
            for tail in (b"\0", b"\xe2", b"\x80", b"\xc0\x80", b"\xf4\x90\x80\x80", b"\xed\xa0\x80"):
                path.write_bytes(b"a" * (size - 1) + tail)
                self.assertEqual(self.call("text", path), bad)
            path.write_bytes(b"\0" + b"a" * (size - 1))
            self.assertEqual(self.call("text", path), bad)
            data = ("é" * (size // 2)).encode().ljust(size, b".")
            path.write_bytes(data)
            self.same(path, size, "text")

    @apple
    def test_limit(self):
        path = self.work / "sparse"
        for size in (GIB, GIB + 1, 3 * GIB):
            with open(path, "wb") as file:
                file.truncate(size)
            want = str(GIB) if size == GIB else f"error {path}: File too large"
            self.assertEqual(self.call("blob", path), want)
        self.assertEqual(self.call("text", path), f"error {path}: File too large")
        with open(path, "wb") as file:
            file.truncate(GIB)
        small = self.work / "small"
        small.write_bytes(b"x" * 20_000_000)
        refused = f"{path}: Cannot allocate memory"
        self.assertEqual(self.call("crowded", path, small).splitlines(),
                         [f"big {refused}", f"text {refused}", "20000000", "6"])
        path.unlink()

    @apple
    def test_errors_and_links(self):
        target = self.work / "target"
        target.write_bytes(b"contents")
        (self.work / "link").symlink_to("target")
        (self.work / "loop").symlink_to("loop")
        locked = self.work / "locked"
        locked.write_bytes(b"secret")
        locked.chmod(0)
        for mode in ("blob", "text"):
            self.assertEqual(self.call(mode, "link", self.out), "8")
            self.assertEqual(self.out.read_bytes(), b"contents")
            for name, error in (("absent", "No such file or directory"), ("", "No such file or directory"),
                                (".", "Is a directory"), ("target/below", "Not a directory"),
                                ("loop", "Too many levels of symbolic links"), ("locked", "Permission denied"),
                                ("x" * 300, "File name too long"), ("./" * 600 + "target", "File name too long"),
                                ("x" * 5000, "File name too long"), ("né/雪", "No such file or directory")):
                if name == "locked" and os.geteuid() == 0:
                    continue
                with self.subTest(mode=mode, name=name[:20]):
                    self.assertEqual(self.call(mode, name), f"error {name}: {error}")
        # The longest path that Darwin accepts has 1023 bytes.
        path = "./" * 508 + "target"
        self.assertEqual(self.call("blob", "." + "/" * (1023 - 7) + "target"), "8")
        self.assertEqual(self.call("blob", path), "8")

    @apple
    def test_streams(self):
        gate = self.work / "gate"
        os.mkfifo(gate)
        for size in (0, 1, 5000, 100_000, 16 * MIB, 16 * MIB + 1, 40_000_001):
            data = b"p" * size
            writer = threading.Thread(target=lambda: gate.write_bytes(data))
            writer.start()
            self.assertEqual(self.call("blob" if size % 2 else "text", gate, self.out), str(size))
            writer.join()
            self.assertEqual(self.out.read_bytes(), data)
            self.assertEqual(self.call("blob", "/dev/stdin", self.out, input=data), str(size))
            self.assertEqual(self.out.read_bytes(), data)
        self.assertEqual(self.call("blob", "/dev/null"), "0")

    @apple
    def test_writes_replace_contents(self):
        path, source = self.work / "replaced", self.work / "contents"
        old_mask = os.umask(0o022)
        self.addCleanup(os.umask, old_mask)
        for before in (None, 0, 1, 100, 70_000, 3 * MIB):
            for size in (0, 1, 99, 4096, 65_537, 2 * MIB):
                path.unlink(missing_ok=True)
                if before is not None:
                    path.write_bytes(b"o" * before)
                    path.chmod(0o640)
                source.write_bytes(pattern(size))
                with self.subTest(before=before, size=size):
                    inode = path.stat().st_ino if before is not None else None
                    self.assertEqual(self.call("write", source, path), "ok")
                    self.assertTrue(filecmp.cmp(path, source, shallow=False))
                    found = path.stat()
                    # New files are private. Old ones keep their mode and identity.
                    self.assertEqual(found.st_mode & 0o777, 0o600 if before is None else 0o640)
                    if inode is not None:
                        self.assertEqual(found.st_ino, inode)

    @apple
    def test_write_errors(self):
        source = self.work / "contents"
        source.write_bytes(b"new")
        target = self.work / "kept"
        (self.work / "way").symlink_to("kept")
        fixed = self.work / "fixed"
        fixed.write_bytes(b"old")
        fixed.chmod(0o400)
        for name, error in (("way", "Too many levels of symbolic links"), (".", "Is a directory"),
                            ("none/file", "No such file or directory"), ("", "Invalid argument"),
                            ("contents/below", "Not a directory"), ("x" * 300, "File name too long"),
                            ("x" * 5000, "File name too long"), ("fixed", "Permission denied"),
                            ("/dev/null", "Invalid argument")):
            if name == "fixed" and os.geteuid() == 0:
                continue
            target.write_bytes(b"old")
            with self.subTest(name=name[:20]):
                self.assertEqual(self.call("write", source, name), f"error {name}: {error}")
                self.assertEqual(target.read_bytes(), b"old")
        self.assertEqual(fixed.read_bytes(), b"old")
        # A full disk, as far as the process can tell, after part of the data.
        source.write_bytes(b"n" * 100_000)

        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (40_000, 40_000))
        self.assertEqual(self.call("write", source, target, preexec_fn=limit), f"error {target}: File too large")
        self.assertEqual(target.read_bytes(), b"n" * 40_000)

    @apple
    def test_writes_wait_for_a_pipe(self):
        gate, source = self.work / "sink", self.work / "contents"
        os.mkfifo(gate)
        for size in (0, 1, 1_000_000):
            source.write_bytes(pattern(size))
            for reader_first in (True, False):
                with self.subTest(size=size, reader_first=reader_first):
                    read = lambda: subprocess.Popen(["/bin/cat", gate], stdout=subprocess.PIPE)
                    write = lambda: subprocess.Popen([self.app, "write", source, gate], stdout=subprocess.PIPE)
                    first = read() if reader_first else write()
                    time.sleep(.1)
                    second = write() if reader_first else read()
                    reader, writer = (first, second) if reader_first else (second, first)
                    data, _ = reader.communicate(timeout=20)
                    out, _ = writer.communicate(timeout=20)
                    self.assertEqual((data, out), (source.read_bytes(), b"ok\n"))

    @apple
    def test_standard_input_keeps_its_offset(self):
        # Opening /dev/stdin can share the descriptor's position, so fstat
        # reports more bytes than remain.
        path = self.work / "input"
        for size in (100, 100_000, 3 * MIB):
            data = pattern(size)
            path.write_bytes(data)
            for start in (0, 1, size // 2, size):
                with open(path, "rb", buffering=0) as file:
                    file.seek(start)
                    self.assertEqual(self.call("blob", "/dev/stdin", self.out, stdin=file), str(size - start))
                self.assertEqual(self.out.read_bytes(), data[start:])

    @apple
    def test_collections_keep_results(self):
        first, other = self.work / "first", self.work / "other"
        for size in (3000, 200_000, MIB, 9 * MIB):
            first.write_bytes(b"k" * size)
            other.write_bytes(b"\x07" * size)
            rounds = 60 if size >= MIB else 600
            self.assertEqual(self.call("many", first, other, rounds, self.out), str(rounds * (2 * size + 7)))
            self.assertEqual(self.out.read_bytes(), b"k" * size)
            self.assertEqual(Path(f"{self.out}.text").read_bytes(), b"k" * size)

    def peak(self, answer, *args):
        """Check a program's answer and return the most memory it held."""
        out = self.work / "usage"
        with open(out, "wb") as sink:
            pid = os.posix_spawn(self.app, [str(a) for a in (self.app, *args)], os.environ,
                                 file_actions=[(os.POSIX_SPAWN_DUP2, sink.fileno(), 1)])
            _, status, usage = os.wait4(pid, 0)
        self.assertEqual((status, out.read_bytes()), (0, b"%d\n" % answer))
        return usage.ru_maxrss

    @apple
    def test_large_reads_recycle_memory(self):
        folder = self.work / "folder"
        folder.mkdir()
        sizes = [20_000_000, 20_000_000, 19_000_000, 12_000_000, 20_000_000, 9 * MIB, 17_000_000, 30_000_000]
        for turn in range(1, 41):
            size = sizes[turn % len(sizes)]
            (folder / str(turn)).write_bytes(bytes([97 + turn % 26]) * size)
        total = sum(sizes[t % len(sizes)] + 97 + t % 26 for t in range(1, 41))
        # A buffer per file would touch 720 MB before the first collection
        # at 128 MiB of new mappings.
        self.assertLess(self.peak(total, "each", folder, 40), 128 * MIB)
        # Checking a text must not leave a cursor that keeps it alive.
        words = self.work / "words"
        words.write_bytes(b"w" * 64 * MIB)
        self.assertLess(self.peak(6 * (64 * MIB + 2 * ord("w")), "texts", words, 6), 96 * MIB)
        # Every live buffer keeps its contents, whatever gets recycled.
        self.assertEqual(self.call("nest", folder, 24), str(sum(sizes[t % len(sizes)] for t in range(1, 25))))
        shutil.rmtree(folder)

    def altered(self, name, before, after, source=None, kernels=True):
        """Link a program with one change to the Darwin runtime."""
        env = dict(os.environ, VELA_DRIVER="self-hosted")
        listing = self.work / "probe.s"
        listing.write_bytes(subprocess.run([ROOT / "vela", "asm", source or self.source], cwd=ROOT, env=env, check=True,
                                           capture_output=True).stdout)
        kernels = sorted((ROOT / "tools/darwin/native").glob("*.s")) if kernels else []
        runtime = subprocess.check_output([DRIVER, "render", ROOT, "hosted", "vector"])
        program = subprocess.check_output([DRIVER, "program", listing, "vector", *kernels])
        app = self.work / name
        self.assertEqual((runtime + program).count(before), 1)
        (self.work / "altered.s").write_bytes((runtime + program).replace(before, after))
        (self.work / "abi.s").write_text(".set VELA_HOSTED, 1\n" + (ROOT / "tools/darwin/abi.s").read_text())
        subprocess.run(["/usr/bin/clang", "-arch", "arm64", "-Wl,-stack_size,0x2000000", self.work / "altered.s",
                        self.work / "abi.s", "-o", app], check=True, capture_output=True)
        return app

    def both(self, *args):
        """Run the handle probe with its kernels and, on a Mac, with the Vela bodies alone."""
        if not APPLE:
            return self.call(*args, app=self.handles)
        if not hasattr(Files, "plain"):
            Files.plain = self.altered("plain", b"Lread_file:\n", b"Lread_file:\n",
                                       source=self.handles.with_suffix(".vel"), kernels=False)
            symbols = [subprocess.check_output(["/usr/bin/nm", app]).decode() for app in (self.handles, self.plain)]
            self.assertEqual([".Nfile_read" in names for names in symbols], [True, False])
        found = [self.call(*args, app=app) for app in (self.handles, self.plain)]
        self.assertEqual(found[0], found[1], args)
        return found[0]

    def test_sizes_by_name(self):
        path = self.work / "measured"
        for size in (0, 1, 4095, 70_000, 5 * GIB):
            with open(path, "wb") as file:
                file.truncate(size)
            self.assertEqual(self.both("size", path), f"size {size}")
        (self.work / "measured-link").symlink_to("measured")
        self.assertEqual(self.both("size", self.work / "measured-link"), f"size {5 * GIB}")
        path.unlink()
        gate = self.work / "measured-gate"
        os.mkfifo(gate)
        (self.work / "circle").symlink_to("circle")
        for name, error in ((gate, "Not a regular file"), (self.work, "Not a regular file"),
                            ("/dev/null", "Not a regular file"), ("circle", "Too many levels of symbolic links"),
                            ("measured-link", "No such file or directory"), ("", "No such file or directory"),
                            ("x" * 300, "File name too long"), ("x" * 1023, "File name too long"),
                            ("x" * 1024, "File name too long"), ("x" * 5000, "File name too long")):
            with self.subTest(name=str(name)[:20]):
                self.assertEqual(self.both("size", name), f"size error {name}: {error}")
        if not APPLE:
            return
        # A Mac needs no permission to read the contents. The Vela body does.
        path.write_bytes(b"secret")
        path.chmod(0)
        self.assertEqual(self.call("size", path, app=self.handles), "size 6")

    def test_ranges(self):
        path = self.work / "ranged"
        data = pattern(200_003)
        path.write_bytes(data)
        for offset in (0, 1, 4095, 131_072, 200_002, 200_003, 200_004, 1 << 40, (1 << 63) - 1):
            for count in (0, 1, 2, 130, 4096, 70_000, 300_000):
                with self.subTest(offset=offset, count=count):
                    want = data[offset:offset + count]
                    self.assertEqual(self.both("range", path, offset, count, self.out)
                                     if offset + count < 1 << 63 else f"range {len(want)}", f"range {len(want)}")
                    if offset + count < 1 << 63:
                        self.assertEqual(self.out.read_bytes(), want + b"\xee" * (count - len(want)))
        path.write_bytes(b"".join(b"%07d\n" % i for i in range(20_000)))
        self.assertEqual(self.both("random", path, 20_000), "0")
        # A pipe never gets as far as the handler, and nothing waits for it.
        gate = self.work / "ranged-gate"
        os.mkfifo(gate)
        self.assertEqual(self.both("range", gate, 0, 8, self.out), f"range error {gate}: Not a regular file")

    @apple
    def test_short_reads_continue(self):
        # Let the kernel return at most 1000 bytes at a time.
        path = self.work / "short"
        path.write_bytes(b"".join(b"%07d\n" % i for i in range(20_000)))
        source = self.handles.with_suffix(".vel")
        cap = b"    mov w9, #1000\n    cmp x2, x9\n    csel x2, x2, x9, lo\n"
        before = b"    sub x2, x22, x23\n    add x3, x20, x23\n"
        kernel = self.altered("short-kernel", before, before + cap, source=source)
        before = b"    mov x1, x2\n    mov x2, x4\n"
        body = self.altered("short-body", before, before + cap, source=source, kernels=False)
        for app in (kernel, body):
            self.assertEqual(self.call("random", path, 3000, app=app), "0")

    def test_handles_close_and_refuse(self):
        path = self.work / "handled"
        path.write_bytes(b"0123456789")
        self.assertEqual(self.both("closed", path), "closed")
        lines = self.both("hostile", path).splitlines()
        # Only these three calls name a readable range. All others say so.
        good = [line for line in lines if " error " not in line and " " in line]
        self.assertEqual([line.split()[-1] for line in good[:3]], ["0", "3", "0"])
        self.assertTrue(all(line.split()[-1] == "0" for line in good[3:-2]), good)
        self.assertEqual(good[-2:], ["open 8", f"0 {(1 << 64) - 1} 0"])
        self.assertEqual(lines[-8:], [str(c) for c in b"01234567"])

    @apple
    def test_recycled_buffers_hide_old_bytes(self):
        path = self.work / "recycled"
        for size in (4063, 4064, 4095, 4096, 4097, 5000, 65_535, 65_536, MIB - 33, MIB - 1, MIB):
            path.write_bytes(bytes(33 + i % 90 for i in range(size)))
            self.assertEqual(self.call("text", path, 200 if size < 9000 else 30, app=self.handles), "same")

    def resized(self, size):
        """Make fstat report another size than the file has."""
        return self.altered(f"resized-{size}", b"    ldr x10, [sp, #96]              // st_size\n",
                            b"    ldr x10, =%d\n" % size)

    @apple
    def test_reported_size_is_only_a_hint(self):
        # Every length below was shorter, equal or longer when fstat ran.
        path = self.work / "changing"
        for size in (1, 100, 65536, MIB, 3 * MIB):
            app = self.resized(size)
            for length in sorted({0, 1, size - 1, size, size + 1, size + 2, 4 * size, 4 * size + 1,
                                  2 * MIB, 2 * MIB + 1, 17 * MIB}):
                with self.subTest(reported=size, length=length):
                    path.write_bytes(pattern(length))
                    self.same(path, length, app=app)
                    path.write_bytes(b"t" * length)
                    self.same(path, length, "text", app=app)
            # The probe byte can split a character or hide a NUL.
            path.write_bytes(b"x" * (size - 1) + "á".encode() + b"tail")
            self.same(path, size + 5, "text", app=app)
            path.write_bytes(b"x" * size + b"\0tail")
            self.assertEqual(self.call("text", path, app=app), "error expected NUL-free UTF-8 text")
        app = self.resized(GIB)
        path.write_bytes(b"short")
        self.same(path, 5, app=app)

    @apple
    def test_concurrent_changes(self):
        # Every byte equals its offset modulo 251, so any prefix is checkable.
        path = self.work / "racing"
        unit = bytes(range(251))
        full = (unit * (6 * MIB // 251 + 1))[:6 * MIB]
        stop = threading.Event()

        def change():
            while not stop.is_set():
                with open(path, "wb", buffering=0) as file:
                    for at in range(0, len(full), MIB // 2):
                        file.write(full[at:at + MIB // 2])
                    for size in (5 * MIB, 3 * MIB + 7, MIB, 4097, 1, 0):
                        file.truncate(size)

        path.write_bytes(full)
        worker = threading.Thread(target=change)
        worker.start()
        try:
            for _ in range(150):
                size = int(self.call("blob", path, self.out))
                data = self.out.read_bytes()
                self.assertEqual(len(data), size)
                self.assertEqual(data, full[:size])
        finally:
            stop.set()
            worker.join()

    @apple
    def test_signals(self):
        # The handler has no SA_RESTART. Interrupt both open and read.
        app = self.altered("signals", b"\nLread_file:\n", b"""
Lread_file:
    stp x0, x2, [sp, #-32]!
    str x30, [sp, #16]
    mov x0, #1
    bl _vx_ext_osDrain
    ldr x30, [sp, #16]
    ldp x0, x2, [sp], #32
""")
        small = self.work / "calm"
        small.write_bytes(b"abc")
        gate = self.work / "interrupted"
        os.mkfifo(gate)
        for _ in range(4):
            process = subprocess.Popen([app, "signals", gate, self.out, small], cwd=self.work,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            # It ignores SIGTERM, so a failed check must not leave it behind.
            self.addCleanup(lambda p=process: p.poll() is None and p.kill())
            self.assertEqual(process.stdout.readline(), b"ready 3\n")
            for _ in range(5):
                time.sleep(.01)
                process.send_signal(signal.SIGTERM)
            # Let the reader settle in open. A signal that lands during the
            # rendezvous makes it retry after the writer has paired up.
            time.sleep(.1)
            with open(gate, "wb", buffering=0) as file:
                for part in range(10):
                    file.write(bytes([part]) * 1000)
                    time.sleep(.005)
                    process.send_signal(signal.SIGTERM)
            out, err = process.communicate(timeout=10)
            self.assertEqual((process.returncode, out, err), (0, b"10000\n", b""))
            self.assertEqual(self.out.read_bytes(), b"".join(bytes([p]) * 1000 for p in range(10)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
