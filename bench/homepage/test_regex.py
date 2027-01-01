"""Differential checks against Python re, no benchmark clocks or external tools."""
import random
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import run


class RegexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        cls.log = cls.work / "log"
        exe, errors, _ = run.build(cls.work, ["regex"])
        if errors:
            raise AssertionError(errors)
        cls.commands = [[exe["regex"]], [exe["rust"], "regex"]]

    def invoke(self, cmd, expr):
        return subprocess.run([*cmd, self.log, expr], capture_output=True, timeout=30)

    def verify(self, body, expr=run.REGEX):
        self.log.write_bytes(body)
        pattern = re.compile(expr.encode("ascii"))
        expected = b"".join(line + b"\n" for line in body.split(b"\n") if pattern.search(line))
        for cmd in self.commands:
            with self.subTest(expr=expr, cmd=cmd):
                proc = self.invoke(cmd, expr)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout, expected)

    def test_numeric_boundaries_and_tail(self):
        body = [f"π svc-{svc:02d} ms={ms:03d} 🌊\r".encode() for svc in range(32)
                for ms in (0, 7, 799, 800, 801, 899, 900, 999, 1000)]
        self.verify(b"\n".join(body + [b"svc-10ms=900 svc-00 ms=800"]))
        self.verify(b"svc-00\nms=999\nsvc-16ms=899\nsvc-15ms=89\nsvc-15ms=890")
        self.verify(b"")

    def test_chunk_boundary_and_long_line(self):
        n = 1 << 20
        self.verify(b"x" * (n - 6) + b"\nsvc-15ms=876\n" + b"x" * n + b"svc-00ms=888\n")
        self.verify(b"x" * (n - 1) + "π\nsvc-01ms=809".encode())

    def test_split_lines_and_unterminated_tail(self):
        n = 1 << 18
        for pad in (n - 2, n - 1, n):
            self.verify(b"a" * pad + b"\nxy\nx" + b"a" * (2 * n) + b"y", "x.*y")
        self.verify(b"x" + b"a" * (n - 1) + b"\ny\nx\ny", "x.*y")

    def test_overlap_cached_suffixes_and_choices(self):
        self.verify(b"a\na\naz\naaz\nzz\nza\nzaaz\nz\nza", "a.*z")
        self.verify(b"aaa\naaaa\naaaaa\nabaaba\n", "aa.*aa")
        self.verify(b"ax:5\nay:4\nby:5\nbx:6\nxxby:5", "(ax|by).*:[5-6]")
        self.verify(b"abcdd\nabcddd\naaccdd\nabccdd", "[ab]{2}.*c{2}d{2}")
        self.verify(b"x" * 64 + b"y", "x" * 64 + ".*y")
        self.verify(b"a1\nb1\nz1", "(" + "|".join(["a"] * 63 + ["z"]) + ").*1")

    def test_right_prefixes_in_order_and_on_one_line(self):
        # The earliest right hit can precede the left. Keep later hits on
        # that line eligible and never mix the bytes of two alternatives.
        lines = [b"xb2", b"xa1", b"b2xa1", b"a1xb2", b"a1x", b"xa2xb1",
                 b"xb2a1", b"xb2b2", b"xa1a1", b"xa1", b"xb2"]
        self.verify(b"\n".join(lines), "x.*(a1|b2)")
        for expr in ("x.*v[ab]", "x.*v[a]", "x.*v[abc]", "x.*v{2}"):
            self.verify(b"xva\nxvb\nxvc\nxvva\nxavb", expr)
        for width in (31, 32, 63):
            prefix = "p" * width
            self.verify(("x" + prefix + "b\nx" + prefix + "a").encode(),
                        "x.*" + prefix + "[ab]")

    def test_reverse_scan_word_boundaries(self):
        # Backwards word loads may see vertical tabs adjacent to the LF
        # or a partial first word. Only LF delimits a line.
        lines = [b"x" + b"\x0b" * n + b"y" for n in range(35)]
        lines.extend([b"x", b"\x0by", b"xy", b"y", b"xy"])
        self.verify(b"\n".join(lines), "x.*y")

    def test_random_ascii(self):
        rng = random.Random(351)
        lines = [bytes(rng.choices(b" -aabbcc0123", k=rng.randrange(128))) for _ in range(1000)]
        for expr in ("ab.*[01]a", "[0-3].*(01|1b)", "a(bc|aa).*a{2}", "(0[01]|1[23]).*[0-2]{2}"):
            self.verify(b"\n".join(lines), expr)

    def test_bad_programs(self):
        self.log.write_bytes(b"xxxy\n")
        for expr in ("", "x", ".*x", "x.*", "x.*y.*z", "x\n.*y", "x.*é", "x.*[]",
                     "x.*[", "x.*[z-a]", "x.*[a-]", "x.*y{0}", "x.*y{10}", "x.*y{",
                     "x.*(a|bb)", "x.*(a|)", "x.*()", "x.*(y", "x.*y({2})", "x" * 65 + ".*y",
                     "(" + "|".join(["a"] * 65) + ").*y"):
            for cmd in self.commands:
                with self.subTest(expr=expr, cmd=cmd):
                    result = self.invoke(cmd, expr)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(result.stdout)

    def test_vela_rejects_bad_match_and_large_file(self):
        for byte in (b"\xff", b"\x00"):
            self.log.write_bytes(byte + b"\nxy\nx" + byte + b"y\n")
            proc = self.invoke(self.commands[0], "x.*y")
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, b"xy\n")
        with self.log.open("wb") as stream:
            stream.truncate((64 << 20) + 1)
        proc = self.invoke(self.commands[0], "x.*y")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(b"64 MiB", proc.stderr)


if __name__ == "__main__":
    unittest.main()
