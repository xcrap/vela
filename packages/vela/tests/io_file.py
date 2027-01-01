"""Whole-file reads and writes on macOS, from empty files to 1 GiB.

The reader trusts nothing about a file except what read returns. These tests
change the size behind its back, both with a synthetic fstat result and with a
second process, and interrupt it with signals.
"""
import filecmp
import os
from pathlib import Path
import platform
import random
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


def pattern(size, seed=0):
    block = random.Random(size ^ seed).randbytes(min(size, 1 << 16))
    return (block * (size // max(len(block), 1) + 1))[:size]


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "requires Apple Silicon")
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
        subprocess.run([ROOT / "vela", "build", cls.source, "-o", cls.app], cwd=ROOT, check=True,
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

    def test_sizes(self):
        path = self.work / "sizes"
        sizes = [*range(0, 40), 4095, 4096, 4097, 16383, 16384, 16385, 65535, 65536, 65537,
                 MIB - 1, MIB, MIB + 1, 2 * MIB, 16 * MIB - 1, 16 * MIB, 16 * MIB + 1, 119_000_000]
        for size in sizes:
            path.write_bytes(pattern(size))
            self.same(path, size)
            path.write_bytes(pattern(size).translate(bytes(32 + i % 90 for i in range(256))))
            self.same(path, size, "text")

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

    def test_collections_keep_results(self):
        first, other = self.work / "first", self.work / "other"
        for size in (3000, 200_000, MIB, 9 * MIB):
            first.write_bytes(b"k" * size)
            other.write_bytes(b"\x07" * size)
            rounds = 60 if size >= MIB else 600
            self.assertEqual(self.call("many", first, other, rounds, self.out), str(rounds * (2 * size + 7)))
            self.assertEqual(self.out.read_bytes(), b"k" * size)
            self.assertEqual(Path(f"{self.out}.text").read_bytes(), b"k" * size)

    def test_large_reads_recycle_memory(self):
        folder = self.work / "folder"
        folder.mkdir()
        sizes = [20_000_000, 20_000_000, 19_000_000, 12_000_000, 20_000_000, 9 * MIB, 17_000_000, 30_000_000]
        for turn in range(1, 41):
            size = sizes[turn % len(sizes)]
            (folder / str(turn)).write_bytes(bytes([97 + turn % 26]) * size)
        total = sum(sizes[t % len(sizes)] + 97 + t % 26 for t in range(1, 41))
        out = self.work / "usage"
        with open(out, "wb") as sink:
            pid = os.posix_spawn(self.app, [str(self.app), "each", str(folder), "40"], os.environ,
                                 file_actions=[(os.POSIX_SPAWN_DUP2, sink.fileno(), 1)])
            _, status, usage = os.wait4(pid, 0)
        self.assertEqual((status, out.read_bytes()), (0, b"%d\n" % total))
        # A buffer per file would touch 720 MB before the first collection
        # at 128 MiB of new mappings.
        self.assertLess(usage.ru_maxrss, 128 * MIB)
        # Every live buffer keeps its contents, whatever gets recycled.
        self.assertEqual(self.call("nest", folder, 24), str(sum(sizes[t % len(sizes)] for t in range(1, 25))))
        shutil.rmtree(folder)

    def altered(self, name, before, after):
        """Link the probe with one change to the Darwin runtime."""
        env = dict(os.environ, VELA_DRIVER="self-hosted")
        listing = self.work / "probe.s"
        listing.write_bytes(subprocess.run([ROOT / "vela", "asm", self.source], cwd=ROOT, env=env, check=True,
                                           capture_output=True).stdout)
        kernels = sorted((ROOT / "tools/darwin/native").glob("*.s"))
        runtime = subprocess.check_output([DRIVER, "render", ROOT, "hosted", "vector"])
        self.assertEqual(runtime.count(before), 1)
        runtime = runtime.replace(before, after)
        program = subprocess.check_output([DRIVER, "program", listing, "vector", *kernels])
        app = self.work / name
        (self.work / "altered.s").write_bytes(runtime + program)
        (self.work / "abi.s").write_text(".set VELA_HOSTED, 1\n" + (ROOT / "tools/darwin/abi.s").read_text())
        subprocess.run(["/usr/bin/clang", "-arch", "arm64", "-Wl,-stack_size,0x2000000", self.work / "altered.s",
                        self.work / "abi.s", "-o", app], check=True, capture_output=True)
        return app

    def resized(self, size):
        """Make fstat report another size than the file has."""
        return self.altered(f"resized-{size}", b"    ldr x10, [sp, #96]              // st_size\n",
                            b"    ldr x10, =%d\n" % size)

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
