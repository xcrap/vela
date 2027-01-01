"""Mapped files: contents, errors, file changes, faults and the collector.
Every scenario also runs on the plain Vela bodies, which are the only
implementation outside macOS. Run with python3.12 -B, optionally with the
names of single tests."""
import os
from pathlib import Path
import platform
import random
import shutil
import signal
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MIB = 1 << 20
DARWIN = platform.system() == "Darwin" and platform.machine() == "arm64"


def build(root, out):
    env = dict(os.environ, VELA_DRIVER="self-hosted")
    proc = subprocess.run([root / "vela", "build", HERE / "io_map/probe.vel", "-o", out], cwd=root, env=env,
                          capture_output=True, text=True)
    if proc.returncode or not out.exists():
        raise AssertionError(proc.stdout + proc.stderr)
    return out


def regions(pid, name):
    text = subprocess.run(["/usr/bin/vmmap", str(pid)], capture_output=True, text=True).stdout
    return [line for line in text.splitlines() if name in line]


class Maps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.temp.name).resolve()
        cls.probes = {"native": build(ROOT, cls.dir / "native")}
        if DARWIN:
            # The same checkout without this kernel runs the Vela bodies.
            plain = cls.dir / "plain"
            for part in ("vela", "tools", "packages", ".build/darwin-arm64"):
                (plain / part).parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["cp", "-cR", ROOT / part, plain / part], check=True)
            (plain / "tools/darwin/native/map.s").unlink()
            cls.probes["body"] = build(plain, cls.dir / "body")
            shutil.rmtree(plain)
            cls.inject = cls.dir / "inject.dylib"
            subprocess.run(["/usr/bin/clang", "-O1", "-dynamiclib", HERE / "io_map/inject.c", "-o", cls.inject],
                           check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def file(self, name, data):
        path = self.dir / name
        path.write_bytes(data)
        return path

    def run_probe(self, *args, which="native", inject="", env=None, **options):
        env = dict(os.environ, **(env or {}))
        if inject:
            env.update(INJECT=inject, DYLD_INSERT_LIBRARIES=str(self.inject))
        return subprocess.run([self.probes[which], *map(str, args)], env=env, capture_output=True, timeout=120, **options)

    def output(self, *args, **options):
        proc = self.run_probe(*args, **options)
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        return proc.stdout.decode()

    def start(self, *args, inject=""):
        env = dict(os.environ)
        if inject:
            env.update(INJECT=inject, DYLD_INSERT_LIBRARIES=str(self.inject))
        proc = subprocess.Popen([self.probes["native"], *map(str, args)], env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.communicate() if not proc.stdin.closed else None))
        self.assertEqual(proc.stdout.readline(), b"mapped\n")
        return proc

    def compare(self, sizes, inject="", which=("native", "body"), modes=("map", "sparse")):
        rng = random.Random(7)
        block = rng.randbytes(3 * MIB + 70000)
        cases = []
        for n in sizes:
            at = rng.randrange(len(block) - n)
            cases.append((self.file(f"in{n}", block[at:at + n]), self.dir / f"out{n}", block[at:at + n]))
        for probe in which:
            for mode in modes:
                args = [x for source, target, _ in cases for x in (source, target)]
                text = self.output(mode, *args, which=probe, inject=inject)
                self.assertEqual(text, "ok\n" * len(cases))
                for source, target, want in cases:
                    self.assertEqual(target.read_bytes(), want, (probe, mode, source.name))
                    target.unlink()

    def test_contents(self):
        sizes = [0, 1, 2, 15, 16, 17, 4095, 4096, 16383, 16384, 16385, 65535, 65536, 65537, MIB - 1]
        # Every position of the end within a page and of the extent within 64 KiB.
        for pages in range(6):
            sizes += [MIB + pages * 16384 + extra for extra in (0, 1, 7, 8, 9, 8191, 16383)]
        sizes += [2 * MIB - 32768, 2 * MIB - 1, 2 * MIB, 2 * MIB + 1, 3 * MIB, 3 * MIB + 65535]
        sizes += random.Random(11).sample(range(MIB, 3 * MIB), 20)
        self.compare(sorted(set(sizes)))

    def test_errors(self):
        d = self.dir
        big = self.file("big", bytes(2 * MIB))
        locked = self.file("locked", bytes(2 * MIB))
        locked.chmod(0)
        os.mkfifo(d / "pipe")
        (d / "folder").mkdir()
        for name, target in (("to_big", big), ("to_folder", d / "folder"), ("dangling", d / "none"), ("loop", d / "loop")):
            (d / name).symlink_to(target)
        unicode_name = self.file("café 🗺", b"map")
        refused = "error {}: Not a regular file"
        want = [
            (big, "ok"), (d / "to_big", "ok"), (unicode_name, "ok"),
            (d / "none", "error {}: No such file or directory"), (d / "dangling", "error {}: No such file or directory"),
            (big / "x", "error {}: Not a directory"), (d / "loop", "error {}: Too many levels of symbolic links"),
            (d / "folder", refused), (d / "pipe", refused), ("/dev/null", refused), ("/dev/zero", refused),
        ]
        if os.getuid():
            want.append((locked, "error {}: Permission denied"))
        for probe in self.probes:
            for mode in ("map", "sparse"):
                args = [x for path, _ in want for x in (path, d / "copy")]
                lines = self.output(mode, *args, which=probe).splitlines()
                self.assertEqual(lines, [text.format(path) for path, text in want], probe)
            huge = self.file("huge", b"")
            os.truncate(huge, (1 << 30) + 1)  # a hole, without blocks on disk
            self.assertEqual(self.output("map", huge, d / "copy", which=probe), f"error {huge}: File too large\n")
        # A link hides its target from the Vela body, which then reads it.
        self.assertEqual(self.output("map", d / "to_folder", d / "copy"), f"error {d / 'to_folder'}: Not a regular file\n")
        (d / "to_pipe").symlink_to(d / "pipe")
        self.assertEqual(self.output("map", d / "to_pipe", d / "copy"), f"error {d / 'to_pipe'}: Not a regular file\n")

    def test_hostile_paths(self):
        # The path is the only argument of both functions. Try every length
        # around the kernel's own buffer and the limits of the system.
        for probe in self.probes:
            for mode in ("map", "sparse"):
                self.assertEqual(self.output("length", mode, which=probe), "ok\n")

    def test_bounds(self):
        path = self.file("bounds", b"x" * (MIB + 5))
        for probe in self.probes:
            proc = self.run_probe("index", path, which=probe)
            self.assertEqual((proc.returncode, proc.stderr), (70, b"index 1048581, length 1048581\n"))

    def test_uses(self):
        data = random.Random(3).randbytes(2 * MIB + 12345) + b"needle at the end"
        path, copy = self.file("uses", data), self.dir / "uses.copy"
        for probe in self.probes:
            self.assertEqual(self.output("uses", path, copy, which=probe), "ok\n")
            self.assertEqual(copy.read_bytes(), data)

    def test_writes_its_own_file(self):
        for probe in self.probes:
            for size in (100, MIB, 3 * MIB + 77):
                data = random.Random(size).randbytes(size)
                self.assertEqual(self.output("itself", self.file("itself", data), which=probe), "5\n")

    def test_churn(self):
        # Extents near the sizes of the buffers that the probe allocates.
        for size in (MIB, MIB + 32768, MIB + 65536 - 1):
            self.assertEqual(self.output("churn", self.file("churn", random.Random(size).randbytes(size))), "ok\n")

    def test_mixed_lifetimes(self):
        rng = random.Random(9)
        path, other = self.file("mix", rng.randbytes(MIB + 5)), self.file("mix2", rng.randbytes(2 * MIB + 9))
        faults = ("", "scatter") if DARWIN else ("",)
        for inject in faults:
            self.assertEqual(self.output("mix", path, other, inject=inject), "60\n" * 6)

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_dead_mappings(self):
        # Dropping 1000 mappings of 1 MiB must not leave them all behind. A
        # larger heap may keep more, in proportion to its size. A collection
        # may have just run, so look after several counts and take the most.
        def left(*args):
            proc = self.start(args[0], path, *args[1:])
            found = regions(proc.pid, "dead_ones")
            out, err = proc.communicate(b"")
            self.assertEqual((proc.returncode, out, err), (0, b"", b""))
            return len(found)
        path = self.file("dead_ones", b"y" * MIB)
        self.assertIn(left("dead"), range(1, 129))
        self.assertIn(max(left("live", n) for n in (200, 350, 500, 700, 900, 1200)), range(129, 401))

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_budget(self):
        path = self.file("budget", b"y" * 64 * MIB)
        # 3 GiB hold 47 extents of 64 MiB and 32 KiB. A buffer still fits.
        self.assertEqual(self.output("nest", path), f"{path}: Too much file data is mapped\n47\n")
        small = self.file("budget_small", b"y" * MIB)
        self.assertEqual(self.output("nest", small), f"{small}: Too much file data is mapped\n2978\n")

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_is_mapped(self):
        path = self.file("mapped_here", bytes(2 * MIB + 1))
        proc = self.start("hold", path, self.dir / "copy")
        found = regions(proc.pid, "mapped_here")
        proc.communicate(b"")
        self.assertEqual(len(found), 1, found)
        self.assertIn("r--/", found[0])

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_other_writers(self):
        # Apple does not document this. Fail here if a release changes it.
        old = random.Random(5).randbytes(4 * MIB + 999)
        new = bytes(b ^ 255 for b in old)

        def rewrite(path, flags=os.O_WRONLY, nocache=False):
            fd = os.open(path, flags)
            if nocache:
                import fcntl
                fcntl.fcntl(fd, 48, 1)
            os.pwrite(fd, new, 0)
            os.fsync(fd)
            os.close(fd)

        def through_map(path):
            import mmap
            with open(path, "r+b") as f, mmap.mmap(f.fileno(), 0) as shared:
                shared[:] = new
                shared.flush()

        def append(path):
            with open(path, "ab") as f:
                f.write(new)

        changes = {
            "overwrite": rewrite, "uncached": lambda p: rewrite(p, nocache=True),
            "recreate": lambda p: rewrite(p, os.O_WRONLY | os.O_TRUNC), "shared": through_map,
            "empty": lambda p: os.truncate(p, 0), "shorten": lambda p: os.truncate(p, 70000),
            "append": append, "delete": os.unlink, "replace": lambda p: os.replace(self.file("next", new), p),
        }
        for mode in ("hold", "write"):
            for name, change in changes.items():
                for cold in (False, True):
                    path, copy = self.file("writers", old), self.dir / "copy"
                    if cold:  # A clone has its own, empty page cache.
                        clone = self.dir / "clone"
                        subprocess.run(["cp", "-c", path, clone], check=True)
                        path = clone
                    proc = self.start(mode, path, copy)
                    change(path)
                    out, err = proc.communicate(b"")
                    self.assertEqual((proc.returncode, err), (0, b""), (mode, name, cold))
                    self.assertEqual(copy.read_bytes(), old, (mode, name, cold))
                    for p in (path, copy):
                        p.unlink(missing_ok=True)

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_interrupted(self):
        sizes = [1, 1000, 100000, MIB - 1, MIB, MIB + 5000, MIB + 65535]
        for fault in ("eintr", "short", "eintr short", "nomap", "nomap eintr short"):
            self.compare(sizes, inject=fault, which=("native",))
        for size in (5000, MIB + 5):
            path = self.file("eio", bytes(size))
            self.assertEqual(self.output("map", path, self.dir / "copy", inject="eio"), "ok\n")

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_shrinks_before_mapping(self):
        for to in (0, 1, 16384, MIB, 2 * MIB, 2 * MIB + 99):
            data = random.Random(to).randbytes(2 * MIB + 100)
            path, copy = self.file("cut", data), self.dir / "copy"
            text = self.output("map", path, copy, inject="cut", env={"CUT": str(path), "CUT_TO": str(to)})
            self.assertEqual(text, "ok\n")
            self.assertEqual(copy.read_bytes(), data[:to])
        # Without a partial page only the second look at the size can tell.
        data = random.Random(1).randbytes(2 * MIB)
        for to in (0, 100, MIB, 2 * MIB - 1):
            path = self.file("cut", data)
            text = self.output("map", path, copy, inject="cut", env={"CUT": str(path), "CUT_TO": str(to)})
            self.assertEqual((text, copy.read_bytes()), ("ok\n", data[:to]))
        # A small file can shrink between its size and its contents.
        for to in (0, 1, 50000):
            path = self.file("cut", data[:70000])
            text = self.output("map", path, copy, inject="shrink", env={"CUT": str(path), "CUT_TO": str(to)})
            self.assertEqual((text, copy.read_bytes()), ("ok\n", data[:to]))

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_lost_page(self):
        # A shared mapping loses its pages when the file is cut.
        for to in (0, MIB):
            path = self.file("lost", b"z" * 3 * MIB)
            proc = self.start("touch", path, inject="shared")
            os.truncate(path, to)
            out, err = proc.communicate(b"")
            self.assertEqual((proc.returncode, out), (70, b""))
            self.assertEqual(err.decode(), f"{path}: Mapped file can no longer be read\n")
        # A system call that meets the same page is an ordinary error.
        path = self.file("lost", b"z" * 3 * MIB)
        proc = self.start("write", path, self.dir / "copy", inject="shared")
        os.truncate(path, 0)
        out, err = proc.communicate(b"")
        self.assertEqual((proc.returncode, err), (0, b""))
        self.assertEqual(out.decode(), f"{self.dir / 'copy'}: Input/output error\n")

    @unittest.skipUnless(DARWIN, "needs the native kernel")
    def test_unrelated_signals(self):
        path = self.file("signals", bytes(2 * MIB))
        # Sent by another process.
        for sig in (signal.SIGBUS, signal.SIGSEGV):
            proc = self.start("touch", path)
            proc.send_signal(sig)
            proc.wait(20)
            self.assertEqual(proc.returncode, -sig)
        # Raised by a stray access outside every mapped file.
        proc = self.run_probe("map", path, self.dir / "copy", inject="stray")
        self.assertEqual((proc.returncode, proc.stderr), (-signal.SIGBUS, b""))
        # An earlier handler still gets both kinds.
        proc = self.run_probe("map", path, self.dir / "copy", inject="stray earlier")
        self.assertEqual((proc.returncode, proc.stderr), (5, b"earlier handler\n"))
        proc = self.start("touch", path, inject="earlier")
        proc.send_signal(signal.SIGBUS)
        out, err = proc.communicate(b"")
        self.assertEqual((proc.returncode, err), (5, b"earlier handler\n"))


if __name__ == "__main__":
    unittest.main()
