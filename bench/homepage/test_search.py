"""Check the Vela literal search against byte-by-byte line splitting, without timing."""
import random
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class SearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        cls.exe = cls.work / "search"
        subprocess.run([ROOT / "vela", "build", HERE / "cli.vel", "-o", cls.exe],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)

    def search(self, body, needle):
        path = self.work / "sample"
        path.write_bytes(body)
        return subprocess.run([self.exe, "words", path.name, needle],
                              cwd=self.work, capture_output=True, timeout=10)

    def assert_lines(self, body, needle):
        actual = self.search(body, needle)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        expected = b"".join(b"sample:%d:%s\n" % (n, line)
                            for n, line in enumerate(body.split(b"\n"), 1)
                            if needle.encode() in line)
        self.assertEqual(actual.stdout, expected)

    def test_sparse_dense_and_unterminated(self):
        # Cross scalar, vector and multi-batch boundaries in the skipped gaps.
        body = bytearray(b"match match\nmatch\n")
        for size in (1, 15, 16, 17, 63, 64, 65, 16319, 16320, 16321, 65536):
            body.extend(b"\n" * size + b"match\n")
        body.extend(b"x" * 32768 + b"match")
        self.assert_lines(bytes(body), "match")
        self.assert_lines(b"", "match")
        self.assert_lines(b"\n" * 65536, "match")

    def test_chunk_tails_and_buffer_order(self):
        for size in (65535, 65536, 65537, 131072):
            self.assert_lines(b"match\r\n" * 129 + b"x" * size + b"match\n\nmatch", "match")
            self.assert_lines(b"x" * size + b"\nmatch", "match")
        actual = self.search(b"match\nmatch\xff", "match")
        self.assertNotEqual(actual.returncode, 0)
        self.assertEqual(actual.stdout, b"sample:1:match\n")

    def test_count_bytes_and_reject_invalid_needles(self):
        path = self.work / "sample"
        for body in (b"", b"xyxy\n\n", b"\xff\x00xy\nxyx\nxy", b"xx\n\ry", b"xy" * 32768):
            path.write_bytes(body)
            count = sum(b"xy" in line for line in body.split(b"\n"))
            expected = b"sample:%d\n" % count if count else b""
            self.assertEqual(subprocess.check_output([self.exe, "count", path.name, "xy"],
                                                     cwd=self.work), expected)
        for needle in ("", "a\nb"):
            self.assertNotEqual(self.search(b"a\nb\n", needle).returncode, 0)

    def test_short_needles_and_overlapping_candidates(self):
        for needle in ("a", "ab", "aba"):
            body = b"\n".join(b"a" * n + b"ababa" for n in range(96))
            self.assert_lines(body + b"\n" + b"a" * 256, needle)

    def test_sorted_directory_entries_and_skipped_links(self):
        root = self.work / "tree"
        root.mkdir()
        expected = []
        # Alternate even and odd merge pass counts, including incomplete runs.
        for n in (0, 1, 2, 3, 5, 8, 9, 17, 33, 65):
            folder = root / f"d{n:02}"
            folder.mkdir()
            names = [f"file-{i}-雪" for i in reversed(range(n))]
            for name in names:
                (folder / name).write_bytes(b"xyxy\nxy")
            expected.extend(f"tree/{folder.name}/{name}:2\n" for name in sorted(names))
        (root / "link").symlink_to("d01")
        (root / "other").symlink_to("d01/file-0-雪")
        (root / "bad\nname").write_bytes(b"xy")
        actual = subprocess.check_output([self.exe, "count", root.name, "xy"], cwd=self.work)
        self.assertEqual(actual, "".join(expected).encode())

    def test_random_newlines_and_utf8(self):
        rng = random.Random(351)
        body = "".join(rng.choices("xyø🚲\n\n\r", k=80000)).encode()
        for needle in ("ø", "x🚲", "yy", "\r"):
            self.assert_lines(body, needle)

    def test_utf8_and_binary_gaps(self):
        self.assert_lines("São\nSão São\nPico\n___São".encode(), "São")
        self.assert_lines(b"\xff\x00\nmatch\n\xff", "match")
        for bad in (b"\x00", b"\xff"):
            actual = self.search(b"match" + bad, "match")
            self.assertNotEqual(actual.returncode, 0)
            self.assertEqual(actual.stdout, b"")


if __name__ == "__main__":
    unittest.main()
