"""Buffered streams: the Apple kernels, their Vela bodies and Python must agree."""
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).with_name("io_stream.vel")
WINDOW, LARGEST, MASK = 131072, 64 << 20, (1 << 64) - 1
DARWIN = sys.platform == "darwin"


def build(root, output, source=SOURCE):
    done = subprocess.run([root / "vela", "build", source, "-o", output], capture_output=True, text=True, cwd=root)
    if done.returncode:
        raise RuntimeError(done.stderr[-2000:])
    return output


def lines(data):
    parts = data.split(b"\n")
    return parts if parts[-1] else parts[:-1]


def blocks(data, size):
    found, held = [], b""
    while data or len(held) >= size:
        take = size - len(held)
        held, data = held + data[:take], data[take:]
        if len(held) < size:
            break
        cut = held.rfind(b"\n") + 1
        if cut:
            found.append(held[:cut])
            held = held[cut:]
        else:
            size *= 2
    return found + [held] * bool(held)


def digest(parts):
    total = 0
    for part in parts:
        total = (total * 31 + len(part)) & MASK
        for c in part:
            total = (total * 31 + c) & MASK
    return f"{len(parts)} {total}\n".encode()


def shown(parts):
    return b"".join(b"%d:%s;" % (len(p), p) for p in parts)


class Stream:
    """Shared builds. The subclasses run side by side in tools/darwin/io_parts.txt."""
    source, kernel, label = SOURCE, "stream.s", b"Nstream_split"

    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp(prefix="vela-stream-"))
        cls.programs = [build(ROOT, cls.work / "native", cls.source)]
        if DARWIN:  # The same compiler without the kernels runs the Vela bodies.
            plain = cls.work / "plain"
            for name in ("packages/vela", "tools"):
                subprocess.run(["/bin/mkdir", "-p", (plain / name).parent], check=True)
                subprocess.run(["/bin/cp", "-Rc", ROOT / name, plain / name], check=True)
            shutil.copy2(ROOT / "vela", plain / "vela")
            kept = plain / ".build/darwin-arm64"
            kept.mkdir(parents=True)
            for path in (ROOT / ".build/darwin-arm64").iterdir():
                if path.is_file():
                    shutil.copy2(path, kept)
            (plain / "tools/darwin/native" / cls.kernel).unlink(missing_ok=True)
            cls.programs.append(build(plain, cls.work / "bodies", cls.source))
            kernels = [cls.label in subprocess.check_output(["/usr/bin/nm", p]) for p in cls.programs]
            assert kernels == [(ROOT / "tools/darwin/native" / cls.kernel).exists(), False]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def run_all(self, *args, status=0, **options):
        """Run every build. They must agree on the status and both outputs."""
        seen = []
        for program in self.programs:
            if "make" in options:
                done = options["make"](program, [str(a) for a in args])
            else:
                done = subprocess.run([program, *map(str, args)], capture_output=True, timeout=120, **options)
            if status is not None:
                self.assertEqual(done.returncode, status, (args, done.stdout[-300:], done.stderr[-300:]))
            seen.append((done.returncode, done.stdout, done.stderr))
        for other in seen[1:]:
            self.assertEqual(seen[0], other, args)
        return seen[0]

    def file(self, data, name="input"):
        path = self.work / name
        path.unlink(missing_ok=True)
        path.write_bytes(data)
        return path

    def check(self, data):
        path, out = self.file(data), self.work / "out"
        want = lines(data)
        self.assertEqual(self.run_all("lines", path)[1], b"ok %d\n" % len(want) + digest(want))
        self.assertEqual(self.run_all("editLines", path, out)[1], b"ok %d\n%d 0\n" % (len(want), len(want)))
        self.assertEqual(out.read_bytes(), shown(want))


class Lines(Stream, unittest.TestCase):
    def test_line_shapes(self):
        for data in (b"", b"\n", b"a", b"a\n", b"\n\n\n", b"\na", b"a\r\nb\r\n", b"\0\n\0\0\na\0b", b"\r", b"\xff\xfe\n\x80",
                     b"x" * 63 + b"\n", b"x" * 64 + b"\n", b"\n" * 200, b"y" * 65 + b"\n" + b"z" * 127):
            with self.subTest(data=data[:40]):
                self.check(data)

    def test_window_edges(self):
        for size in (WINDOW - 1, WINDOW, WINDOW + 1, 2 * WINDOW, 2 * WINDOW + 1):
            self.check(b"x" * size)
            self.check(b"x" * (size - 1) + b"\n")
            self.check(b"ab\n" + b"x" * size + b"\n" + b"tail")
        # A line that ends around each read, at each offset in a block.
        for shift in range(-3, 4):
            self.check((b"q" * 90 + b"\n") * 1441 + b"w" * (shift + 3) + b"\n" + b"short\n" * 60)

    def test_random(self):
        rng = random.Random(5)
        for turn in range(40):
            longest = rng.choice((1, 3, 20, 90, 700, 50000, 300000))
            data = b"".join(rng.randbytes(rng.randrange(longest)).replace(b"\n", b"") + b"\n"
                            for _ in range(rng.randrange(1, 3 + 600000 // (longest + 100))))
            self.check(data + rng.choice((b"", b"end")))

    def test_blocks_and_chunks(self):
        rng = random.Random(6)
        data = b"".join(b"k" * rng.randrange(90) + b"\n" for _ in range(3000)) + b"tail"
        for data in (b"", b"a", b"\n", data, data + b"\n", b"v" * 5000 + b"\n" + data):
            path, out = self.file(data), self.work / "out"
            for size in (1, 2, 64, 100, 4096, 200000):
                if size < 64 and len(data) > 9000:
                    continue
                parts = [data[i:i + size] for i in range(0, len(data), size)]
                want = b"ok %d\n" % len(data)
                self.assertEqual(self.run_all("chunks", path, size)[1], want + digest(parts))
                parts = blocks(data, size)
                self.assertEqual(self.run_all("blocks", path, size)[1], want + digest(parts))
                self.assertEqual(self.run_all("editBlocks", path, out, 0, 0, size)[1], want + b"%d 0\n" % len(parts))
                self.assertEqual(out.read_bytes(), shown(parts))
        for size in (0, LARGEST + 1, MASK):
            for mode, rest in (("chunks", (size,)), ("blocks", (size,)), ("editBlocks", ("unused", 0, 0, size))):
                size = size if size != MASK else (1 << 63) - 1
                self.assertIn(b"must be 1 byte to 64 MiB", self.run_all(mode, path, *rest)[1])
        self.assertFalse((ROOT / "unused").exists())

    def test_next_block(self):
        rng = random.Random(12)
        data = b"".join(b"n" * rng.randrange(90) + b"\n" for _ in range(2000))
        for data in (b"", b"a", b"\n", b"ab\n", data, data + b"tail", b"u" * 5000 + b"\n" + data):
            path = self.file(data)
            for size in (1, 64, 90, 91, 4096, len(data) or 1, len(data) + 1):
                if size == 1 and len(data) > 9000:
                    continue
                want = b"ok %d\n" % len(data) + digest(blocks(data, size)) + b"%d\nend\n" % len(data)
                for name in (path, "/dev/stdin"):
                    with open(path, "rb") as f:
                        found = self.run_all("pull", name, size, 3, 0, 0, 0, make=lambda p, a: (
                            f.seek(0), subprocess.run([p, *a], stdin=f, capture_output=True))[1])[1]
                    self.assertEqual(found.rsplit(b"\n", 2)[0] + b"\n", want, (len(data), size, name))
        # A start that the program chose, and places that do not fit.
        path, top = self.file(b"one\ntwo\nthree\n"), (1 << 63) - 1
        self.assertEqual(self.run_all("pull", path, 20, 3, 4, 0, 0)[1].splitlines()[0], b"ok 10")
        for past in (99, top - 20, top - 19, top):
            self.assertEqual(self.run_all("pull", path, 20, 3, past, 0, 0)[1].splitlines()[0], b"ok 0")
        for name in (path, "/dev/stdin"):
            for place in ((0, 1, 0), (0, 0, 21), (0, top, top), (0, 21, 22)):
                found = self.run_all("pull", name, 20, 3, *place, stdin=subprocess.DEVNULL)[1]
                self.assertIn(b"failed place does not fit the buffer", found)
            for cells in range(3):
                found = self.run_all("pull", name, 20, cells, 0, 0, stdin=subprocess.DEVNULL)[1]
                self.assertIn(b"failed place must be array(3)", found)
            self.assertIn(b"does not fit", self.run_all("pull", name, 0, 3, 0, 0, 0, stdin=subprocess.DEVNULL)[1])
        self.assertIn(b"Is a directory", self.run_all("pull", self.work, 20, 3, 0, 0, 0)[1])
        self.assertIn(b"No such file", self.run_all("pull", self.work / "missing", 20, 3, 0, 0, 0)[1])

    def test_long_lines(self):
        path = self.work / "long"
        with open(path, "wb") as f:
            f.write(b"a" * (LARGEST - 1) + b"\n" + b"b\n")
        found = self.run_all("lines", path, 0, 1)[1]
        self.assertTrue(found.startswith(b"ok 1\n"))
        with open(path, "wb") as f:
            f.write(b"a" * LARGEST + b"\n")
        for mode in ("lines", "editLines"):
            found = self.run_all(mode, path, self.work / "out")[1]
            self.assertEqual(found, f"failed {path}: line exceeds 64 MiB\n0 0\n".encode())
        path.unlink()

    def test_collection(self):
        rng = random.Random(9)
        data = b"".join(b"g" * rng.randrange(120) + b"\n" for _ in range(60000))
        self.run_all("busy", self.file(data))


class CountLines(Stream, unittest.TestCase):
    """Run the chunk counter with and without the scan.count kernel."""
    source, kernel, label = ROOT / "bench/io/programs/stream.vel", "search.s", b"Ncount"

    def test_count_chunks(self):
        for data in (b"", b"\n", b"a", b"\n\n", b"a\r\nb\0\xff", b"\xff\n\x80\n",
                     b"\n" * (2 * WINDOW + 63), b"z" * (3 * WINDOW + 1)):
            self.check_count(data)
        for n in (WINDOW - 1, WINDOW, WINDOW + 1):
            self.check_count(b"x" * n)
            self.check_count(b"x" * (n - 1) + b"\n")
            self.check_count(b"x" * n + b"\n\ntail")

    def check_count(self, data):
        with self.subTest(length=len(data), tail=data[-8:]):
            expected = b"%d\n" % len(lines(data))
            self.assertEqual(self.run_all("countChunks", self.file(data))[1], expected)
            self.assertEqual(self.run_all("countChunks", "/dev/stdin", input=data)[1], expected)


class Files(Stream, unittest.TestCase):
    def test_stop_and_failure(self):
        data = b"one\ntwo\nthree\nfour"
        path, out = self.file(data), self.work / "out"
        for n in range(1, 5):
            want = lines(data)[:n]
            self.assertEqual(self.run_all("lines", path, 0, n, 0)[1], b"ok %d\n" % n + digest(want))
            self.assertEqual(self.run_all("lines", path, 0, 0, n)[1], b"failed handler stopped\n" + digest(want))
            for stop, fail in ((n, 0), (0, n)):
                self.run_all("editLines", path, out, stop, fail)
                self.assertEqual(out.read_bytes(), shown(want))
                self.run_all("editBlocks", path, out, stop, fail, 5)
                self.assertEqual(out.read_bytes(), shown(blocks(data, 5)[:n]))

    def test_descriptors_close(self):
        # With 20 descriptors allowed, a leak on any exit would surface.
        path = self.file(b"a\nb\nc")
        program = self.work / "leaks.vel"
        program.write_text("""import fs
fn stop(line: u8[], mut n: u64[]) -> Result<bool> { return success(false) }
fn bad(line: u8[], mut n: u64[]) -> Result<bool> { return failure("no") }
fn each(line: u8[], mut n: u64[], mut out: byteVector) -> Result<bool> { return failure("no") }
fn main() {
    n = array(1)
    for i in 0..200 {
        a = fs.lines(arg(1), mut n, stop)
        b = fs.lines(arg(1), mut n, bad)
        c = fs.chunks(arg(1), 2, mut n, bad)
        d = fs.blocks(arg(1), 2, mut n, bad)
        e = fs.editLines(arg(1), arg(2), mut n, each)
        f = fs.editBlocks(arg(1), arg(2), 2, mut n, each)
        g = fs.editLines(arg(1), "/no/such/place", mut n, each)
        h = fs.copy(arg(1), arg(2))
        k = fs.copy(arg(1), arg(1))
        block = heap(2)
        place = array(3)
        m = fs.nextBlock(arg(1), mut block, mut place)
        o = fs.nextBlock("/no/such/place", mut block, mut place)
        if !m.ok || o.ok { fail("wrong block") }
        if !a.ok || b.error != "no" || c.error != "no" || d.error != "no" || e.error != "no" || f.error != "no" { fail("wrong result") }
        if g.ok || !h.ok || k.ok { fail("wrong copy") }
    }
    print("done")
}
""")
        binary = self.work / "leaks"
        subprocess.run([ROOT / "vela", "build", program, "-o", binary], check=True, capture_output=True, cwd=ROOT)
        done = subprocess.run(["/bin/sh", "-c", 'ulimit -n 20; exec "$0" "$@"', binary, path, self.work / "out"],
                              capture_output=True)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"done\n", b""))

    def test_open_errors(self):
        secret = self.file(b"x", "secret")
        secret.chmod(0)
        (self.work / "folder").mkdir(exist_ok=True)
        loop = self.work / "loop"
        if not loop.is_symlink():
            loop.symlink_to(loop)
        for path, reason in ((self.work / "missing", "No such file or directory"), ("", "Invalid argument"),
                             (self.work / "folder", "Is a directory"), (secret, "Permission denied"),
                             (loop, "Too many levels of symbolic links"), ("x" * 300, "File name too long")):
            for mode in ("lines", "copy", "editLines"):
                found = self.run_all(mode, path, self.work / "never")[1]
                self.assertEqual(found.splitlines()[0], f"failed {path}: {reason}".encode())
        good = self.file(b"a\n")
        found = self.run_all("editLines", good, self.work / "folder")[1]
        self.assertIn(b"folder: ", found)
        for other in (good, self.work / "again"):
            if other != good:
                os.link(good, other)
            self.assertIn(b"Invalid argument", self.run_all("editLines", good, other)[1])
            self.assertIn(b"Invalid argument", self.run_all("copy", good, other)[1])
            self.assertEqual(good.read_bytes(), b"a\n")

    def test_streams(self):
        rng = random.Random(7)
        data = b"".join(b"p" * rng.randrange(200) + b"\n" for _ in range(5000)) + b"last"

        def dribble(program, args):
            done = subprocess.Popen([program, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

            def feed():
                at, steps = 0, random.Random(8)
                while at < len(data):
                    size = steps.choice((1, 7, 300, 5000, 70000))
                    done.stdin.write(data[at:at + size])
                    done.stdin.flush()
                    at += size
                done.stdin.close()
            thread = threading.Thread(target=feed)
            thread.start()
            out, err = done.stdout.read(), done.stderr.read()
            thread.join()
            done.stdout.close()
            done.stderr.close()
            return subprocess.CompletedProcess(args, done.wait(), out, err)
        want = lines(data)
        self.assertEqual(self.run_all("lines", "/dev/stdin", make=dribble)[1], b"ok %d\n" % len(want) + digest(want))
        parts = blocks(data, 1000)
        self.assertEqual(self.run_all("blocks", "/dev/stdin", 1000, make=dribble)[1], b"ok %d\n" % len(data) + digest(parts))
        parts = [data[i:i + 999] for i in range(0, len(data), 999)]
        self.assertEqual(self.run_all("chunks", "/dev/stdin", 999, make=dribble)[1], b"ok %d\n" % len(data) + digest(parts))
        self.assertTrue(self.run_all("editLines", "/dev/stdin", "/dev/stdout", make=dribble)[1].startswith(shown(want)))
        out = self.work / "out"
        self.assertEqual(self.run_all("copy", "/dev/stdin", out, make=dribble)[1], b"ok %d\n0 0\n" % len(data))
        self.assertEqual(out.read_bytes(), data)
        # A symbolic link and a named pipe work as input.
        link, pipe = self.work / "link", self.work / "pipe"
        link.unlink(missing_ok=True)
        link.symlink_to(self.file(data))
        self.assertEqual(self.run_all("lines", link)[1], b"ok %d\n" % len(want) + digest(want))
        pipe.unlink(missing_ok=True)
        os.mkfifo(pipe)

        def fifo(program, args):
            thread = threading.Thread(target=pipe.write_bytes, args=(data,))
            thread.start()
            done = subprocess.run([program, *args], capture_output=True, timeout=60)
            thread.join()
            return done
        self.assertEqual(self.run_all("lines", pipe, make=fifo)[1], b"ok %d\n" % len(want) + digest(want))
        # Nonblocking descriptors from another program only mean waiting.

        def nonblocking(program, args):
            r, w = os.pipe()
            r2, w2 = os.pipe()
            os.set_blocking(r, False)
            os.set_blocking(w2, False)
            done = subprocess.Popen([program, *args], stdin=r, stdout=w2)
            os.close(r)
            os.close(w2)
            thread = threading.Thread(target=lambda: (os.write(w, data[:60000]), threading.Event().wait(.2),
                                                      os.write(w, data[60000:120000]), os.close(w)))
            thread.start()
            threading.Event().wait(.3)
            with os.fdopen(r2, "rb") as f:
                out = f.read()
            thread.join()
            return subprocess.CompletedProcess(args, done.wait(), out, b"")
        out = self.run_all("editLines", "/dev/stdin", "/dev/stdout", make=nonblocking)[1]
        self.assertTrue(out.startswith(shown(lines(data[:120000]))))

    def test_output(self):
        for count, least in ((0, 0), (1, 1000), (5, 0), (30000, 1), (30000, 65536), (30000, 1 << 40)):
            self.assertEqual(self.run_all("drain", count, least)[1], b"".join(b"%d\n" % i for i in range(count)))
        out = self.work / "appended"
        out.unlink(missing_ok=True)
        self.assertEqual(self.run_all("append", out, "abc", 3)[1], b"ok 3\n0 0\n0\n")
        self.assertEqual(self.run_all("append", out, "abc", 4)[1], b"ok 0\n0 0\n3\n")
        self.assertEqual(out.read_bytes(), b"abc" * len(self.programs))
        self.assertEqual(self.run_all("append", "/dev/stderr", "abc", 0)[1:], (b"ok 3\n0 0\n0\n", b"abc"))
        self.assertEqual(self.run_all("append", "/dev/stdout", "abc", 0)[1], b"abcok 3\n0 0\n0\n")
        self.assertEqual(self.run_all("copy", out, "/dev/stderr")[2], out.read_bytes())
        self.assertEqual(self.run_all("editLines", out, "/dev/stderr")[2], shown([out.read_bytes()]))
        found = self.run_all("append", self.work / "none/x", "abc", 0)[1]
        self.assertIn(b"none/x: No such file or directory\n0 0\n3\n", found)

    def test_broken_output(self):
        def closed(program, args):
            r, w = os.pipe()
            os.close(r)
            done = subprocess.run([program, *args], stdout=w, stderr=subprocess.PIPE, timeout=60, restore_signals=False)
            os.close(w)
            return subprocess.CompletedProcess(args, done.returncode, b"", done.stderr)
        # Python ignores SIGPIPE, so with restore_signals off the write reports EPIPE.
        found = self.run_all("drain", 30000, 1000, make=closed, status=1)
        self.assertEqual(found[2], b"/dev/stdout: Broken pipe\n")
        done = subprocess.run(["/bin/sh", "-c", f'"{self.programs[0]}" drain 100000000 65536 | head -1'],
                              capture_output=True, timeout=60)
        self.assertEqual(done.stdout, b"0\n")
        if DARWIN:
            return
        def full(program, args):
            with open("/dev/full", "wb") as sink:
                done = subprocess.run([program, *args], stdout=sink, stderr=subprocess.PIPE, timeout=60)
            return subprocess.CompletedProcess(args, done.returncode, b"", done.stderr)
        found = self.run_all("drain", 30000, 1000, make=full, status=1)
        self.assertEqual(found[2], b"/dev/stdout: No space left on device\n")

    def test_batch_error_without_other_writers(self):
        """The line kernel falls back to streamEmit's body, which must survive
        in a program that never names another function that writes."""
        source = self.work / "only.vel"
        source.write_text("""import fs
fn each(line: u8[], mut n: u64[], mut out: byteVector) -> Result<bool> {
    fs.put(mut out, line)
    return success(true)
}
fn main() {
    n = array(1)
    print(fs.editLines(arg(1), "/dev/stdout", mut n, each)?)
}
""")
        path = self.file(b"x" * 999 + b"\n" + b"y" * 999 + b"\n" * 2 + b"z" * 400000 + b"\n" + b"w\n" * 200000)
        subprocess.run([ROOT / "vela", "build", source, "-o", self.work / "only"], check=True, capture_output=True, cwd=ROOT)
        r, w = os.pipe()
        os.close(r)
        done = subprocess.run([self.work / "only", path], stdout=w, stderr=subprocess.PIPE, timeout=60, restore_signals=False)
        os.close(w)
        self.assertEqual((done.returncode, done.stderr), (1, b"/dev/stdout: Broken pipe\n"))

    @unittest.skipUnless(DARWIN, "needs a small disk image")
    def test_full_disk(self):
        image, mount = self.work / "small.dmg", self.work / "small"
        subprocess.run(["/usr/bin/hdiutil", "create", "-quiet", "-size", "2m", "-fs", "HFS+", "-volname", "small", image], check=True)
        mount.mkdir()
        subprocess.run(["/usr/bin/hdiutil", "attach", "-quiet", "-nobrowse", "-mountpoint", mount, image], check=True)
        try:
            path = self.file(b"0123456789abcde\n" * 300000)
            for mode in ("editLines", "copy"):
                found = self.run_all(mode, path, mount / "out", status=None, make=lambda p, a: (
                    (mount / "out").unlink(missing_ok=True), subprocess.run([p, *a], capture_output=True))[1])
                self.assertIn(b"small/out: No space left on device\n", found[1])
        finally:
            subprocess.run(["/usr/bin/hdiutil", "detach", "-quiet", "-force", mount], check=True)

    def test_copy(self):
        rng = random.Random(10)
        for size in (0, 1, 4096, 1 << 20, (1 << 20) + 1, 3_000_001):
            data = rng.randbytes(size)
            path, out = self.file(data), self.work / "copied"
            path.chmod(0o444)
            for fresh in (True, False):
                def copy(program, args):
                    out.unlink(missing_ok=True)
                    if not fresh:
                        out.write_bytes(b"old" * 1000000)
                    done = subprocess.run([program, *args], capture_output=True)
                    self.assertEqual(out.read_bytes(), data)
                    self.assertEqual(out.stat().st_mode & 0o777, 0o600 if fresh else 0o644)
                    self.assertGreater(out.stat().st_mtime, 1_500_000_000)
                    return done
                os.utime(path, (1, 1))
                self.assertEqual(self.run_all("copy", path, out, make=copy)[1], b"ok %d\n0 0\n" % size)
            path.chmod(0o644)
            out.unlink()


class Direct(Stream, unittest.TestCase):
    def test_direct_calls(self):
        """Every kernel, called with positions that do and do not fit."""
        top = (1 << 63) - 1
        for n in (0, 65, 130):
            for start, stop in ((0, n), (1, n), (n, n), (n, 0), (0, n + 1), (n + 1, n + 2), (0, 1 << 62), (top - 1, top)):
                for cells in (2, 1, 0):
                    self.run_all("split", n, 7, start, stop, cells, status=None)
                    self.run_all("edit", n, 7, start, stop, cells + 1, 0, 0, 1, status=None)
        self.run_all("splitView", 130, 7, 0, 64, 2, 0, 0, 3, 64)
        self.run_all("splitView", 130, 7, 0, 64, 2, 0, 0, 3, 127)
        self.run_all("splitView", 130, 7, 0, 65, 2, 0, 0, 3, 64, status=None)
        for stop in range(1, 12):
            self.run_all("split", 130, 3, 5, 130, 2, stop, 0)
            self.run_all("split", 130, 3, 5, 130, 2, 0, stop)
            self.run_all("edit", 130, 3, 5, 130, 3, 0, stop, 1)
        # A batch for a descriptor that cannot be written keeps the output.
        for fd in (77, 1 << 31, 1 << 40, (1 << 63) - 1):
            self.run_all("edit", 200000, 2000, 0, 200000, 3, 0, 0, fd)
            for count in (0, 1, 15, 16, 100000):
                found = self.run_all("emit", fd, count)[1]
                self.assertEqual(int(found.split()[1]), count)
        self.run_all("put")
        want, n, step = [], 0, 1
        for _ in range(65):
            want += [(n + d - 2) & MASK for d in range(5)]
            n, step = step, step * 2 & MASK
        want += [10 ** i + d - 1 for i in range(20) for d in range(3)]
        n = 1
        for i in range(20000):
            n = n * 6364136223846793005 + 1442695040888963407 & MASK
            want.append(n >> i % 64)
        want = "".join(f"{v} " for v in want)
        want += "".join(f"{i * 7919} {-i}\n" for i in range(12000))
        self.assertEqual(self.run_all("decimal")[1].decode(), want)

    def test_every_length_and_offset(self):
        data = bytes(10 if i % 9 == 4 or i % 31 == 30 else 97 + i % 26 for i in range(200))
        total = 0
        for start in range(64):
            for n in range(131):
                part = data[start:start + n]
                for line in part.split(b"\n")[:-1]:
                    total = (total * 31 + len(line)) & MASK
                    for c in line:
                        total = (total * 31 + c) & MASK
        self.assertEqual(self.run_all("offsets")[1], b"%d\n" % total)

    def test_clone(self):
        """The kernel makes a plain private copy or refuses and creates nothing."""
        path, out = self.file(b"clone me\n" * 5000), self.work / "cloned"

        def made(fd, to, source=path):
            found = set()
            for program in self.programs:
                out.unlink(missing_ok=True)
                f = os.open(source, os.O_RDONLY)
                done = subprocess.run([program, "clone", str(fd), to], stdin=f, capture_output=True)
                os.close(f)
                self.assertEqual((done.returncode, done.stderr), (0, b""))
                if done.stdout == b"true\n":
                    self.assertTrue(DARWIN and program == self.programs[0])
                    self.assertEqual(out.read_bytes(), Path(source).read_bytes())
                    self.assertEqual(out.stat().st_mode & 0o7777, 0o600)
                    self.assertGreater(out.stat().st_mtime, 1_500_000_000)
                else:
                    self.assertFalse(out.exists())
                found.add(done.stdout)
            return b"true\n" in found
        os.utime(path, (1, 1))
        path.chmod(0o755)
        plain = made(0, out)
        if DARWIN and b"apfs" in subprocess.check_output(["/bin/df", "-T", "apfs", self.work]):
            self.assertTrue(plain)
        for fd in (77, 1 << 31, 1 << 32, (1 << 63) - 1):
            self.assertFalse(made(fd, out))
        for to in ("", str(self.work / "no/where"), "x" * 1023, "x" * 1024, "x" * 5000, str(self.work), str(path)):
            self.assertFalse(made(0, to))
        self.assertEqual(path.read_bytes(), b"clone me\n" * 5000)
        self.assertFalse(made(0, out, self.work))
        self.assertFalse(made(0, out, "/dev/null"))
        if DARWIN:  # Flags and attributes do not belong to the contents.
            subprocess.run(["/usr/bin/xattr", "-w", "vela.test", "1", path], check=True)
            self.assertFalse(made(0, out))
            subprocess.run(["/usr/bin/xattr", "-d", "vela.test", path], check=True)
            subprocess.run(["/usr/bin/chflags", "hidden", path], check=True)
            self.assertFalse(made(0, out))
            subprocess.run(["/usr/bin/chflags", "nohidden", path], check=True)
            self.assertEqual(made(0, out), plain)


if __name__ == "__main__":
    unittest.main()
