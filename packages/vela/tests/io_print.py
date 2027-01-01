"""print: one write per line on macOS, and the same output, order and failures everywhere."""
from collections import Counter
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import tempfile
import unittest

from io_stream import DARWIN, ROOT, build

SOURCE = Path(__file__).with_suffix(".vel")


class Print(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp(prefix="vela-print-"))
        cls.program = build(ROOT, cls.work / "print", SOURCE)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def call(self, *args, status=0, **options):
        options = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": 120, **options}
        done = subprocess.run([self.program, *map(str, args)], **options)
        self.assertEqual(done.returncode, status, (args, done.stderr))
        return done

    def test_output(self):
        for text in ("", "a", "two words", "é", "line\nfeed", "x" * 5000):
            self.assertEqual(self.call("text", text).stdout, text.encode() + b"\n")
        self.assertEqual(self.call("values").stdout, "\n0\n18446744073709551615\n-5\n1.5\nfalse\né\n".encode())
        letters = b"abcdefghijklmnopqrstuvwxyz"
        for n in (1, 511, 512, 65535, 65536, 65537, 3000000):
            self.assertEqual(self.call("long", n).stdout, (letters * (n // 26 + 1))[:n] + b"\nend\n")

    def test_order(self):
        """Both outputs share one pipe and one file, and nothing is held back."""
        want = b"".join(b"out %d\nerr %d\n" % (i, i) for i in range(500)) + b"last\nstopped\n"
        self.assertEqual(self.call("order", 500, status=1, stderr=subprocess.STDOUT).stdout, want)
        with (self.work / "both").open("wb") as f:
            self.call("order", 500, status=1, stdout=f, stderr=f)
        self.assertEqual((self.work / "both").read_bytes(), want)

    def test_closed_pipe(self):
        for ignored, mode, name, status in (
                (False, ("text", "x"), "stdout", -signal.SIGPIPE), (False, ("fail", "x"), "stderr", -signal.SIGPIPE),
                # Python ignores SIGPIPE, and here the program inherits that.
                (True, ("text", "x"), "stdout", 70), (True, ("fail", "x"), "stderr", 1)):
            a, b = os.pipe()
            os.close(a)
            self.call(*mode, status=status, restore_signals=not ignored, **{name: b})
            os.close(b)
        self.call("text", "x", status=70, stdout=None, preexec_fn=lambda: os.close(1))

    def test_full_file(self):
        """A file size limit cuts a write short. The bytes that fit stay."""
        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))
        for text, kept in (("x" * 9, b"xxxxxxxxx\n" * 410), ("y" * 5000, b"y" * 5000), ("z" * 4096, b"z" * 4096)):
            path = self.work / "full"
            with path.open("wb") as f:
                self.call("many", 500, text, status=70, stdout=f, preexec_fn=limit)
            self.assertEqual(path.read_bytes(), kept[:4096])

    def test_slow_reader(self):
        """The pipe fills up, so the program waits in the middle of lines."""
        line = b"0123456789" * 30
        with subprocess.Popen([self.program, "many", "2000", line.decode()], stdout=subprocess.PIPE) as p:
            self.assertEqual(p.stdout.read(7), line[:7])
            self.assertEqual(p.stdout.read(), ((line + b"\n") * 2000)[7:])
        self.assertEqual(p.returncode, 0)

    @unittest.skipUnless(DARWIN, "Linux sends the line feed separately")
    def test_whole_lines(self):
        """Lines from processes that share a pipe or a file stay whole."""
        # 511 bytes and the line feed fill the 512 that a pipe takes at once.
        words = [c * 511 for c in "abcdefgh"]
        want = Counter(words * 1500 + [""])
        path = self.work / "shared"
        with path.open("ab") as f:
            jobs = [subprocess.Popen([self.program, "many", "1500", w], stdout=f) for w in words]
            self.assertEqual([p.wait() for p in jobs], [0] * 8)
        # Comparing counts keeps a failure short.
        self.assertEqual(Counter(path.read_text().split("\n")), want)
        a, b = os.pipe()
        jobs = [subprocess.Popen([self.program, "many", "1500", w], stdout=b) for w in words]
        os.close(b)
        with os.fdopen(a) as f:
            self.assertEqual(Counter(f.read().split("\n")), want)
        self.assertEqual([p.wait() for p in jobs], [0] * 8)

    @unittest.skipUnless(DARWIN, "interposing needs dyld")
    def test_calls(self):
        """Count the calls, cut them short at every length and interrupt them."""
        library = self.work / "shorter.dylib"
        subprocess.run(["/usr/bin/cc", "-O1", "-Wall", "-dynamiclib", "-o", library, SOURCE.with_suffix(".c")], check=True)

        def run(limit, *args, status=0):
            log = self.work / "log"
            with log.open("wb") as f:
                env = {"DYLD_INSERT_LIBRARIES": str(library), "LIMIT": str(limit), "LOG": str(f.fileno())}
                done = self.call(*args, status=status, env=env, pass_fds=[f.fileno()])
            return done, log.read_bytes().split(b"\n")[:-1]

        # Every third call reports EINTR and is repeated.
        done, calls = run(0, "many", 10, "hello")
        self.assertEqual((done.stdout, calls), (b"hello\n" * 10, [b"1 6"] * 14))
        for limit in range(1, 9):
            for text in ("", "a", "hello", "seven c"):
                done, calls = run(limit, "many", 4, text)
                self.assertEqual(done.stdout, (text.encode() + b"\n") * 4, (limit, text))
                self.assertGreaterEqual(len(calls), 4)
            done, _ = run(limit, "fail", "a message", status=1)
            self.assertEqual(done.stderr, b"a message\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
