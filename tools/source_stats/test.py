"""Binary input checks for the Git source report."""
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HEADER = b"language\textension\tfiles\tbytes\n"


def entry(path, size=1, mode=b"100644 blob", width=40):
    return mode + b" " + b"a" * width + b" %7s\t%s\0" % (str(size).encode(), path)


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.exe = Path(tmp.name) / "report"
        subprocess.run([ROOT / "vela", "build", HERE / "main.vel", "-o", cls.exe],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)

    def test_raw_paths_and_modes(self):
        tree = (entry(b"src/a b.vel", 21) + entry(b"src/\xff\n\t.vel", 4, width=64)
                + entry(b"src/test.py", 0, b"100755 blob") + entry(b"img.png")
                + entry(b"d.vel/unrelated") + entry(b"ignored.vel.txt")
                + entry(b"ignored.\xff") + entry(b"link.vel", 9, b"120000 blob")
                + entry(b"pkg.vel", "-", b"160000 commit"))
        expected = HEADER + b"Python\t.py\t1\t0\nVela\t.vel\t2\t25\n"
        self.assertEqual(subprocess.check_output([self.exe], input=tree), expected)
        saved = self.exe.with_name("tree")
        saved.write_bytes(tree)
        self.assertEqual(subprocess.check_output([self.exe, saved]), expected)
        self.assertEqual(subprocess.check_output([self.exe], input=b""), HEADER)

    def test_bad_input_never_emits_partial_totals(self):
        for bad in (b"\0", entry(b"test.vel")[:-1], entry(b"test.vel", "-"),
                    entry(b"test.vel", 2**64 - 1), entry(b"test.vel", 2**64)):
            with self.subTest(bad=bad):
                r = subprocess.run([self.exe], input=entry(b"ok.vel") + bad, capture_output=True)
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse(r.stdout)
                self.assertTrue(r.stderr)


if __name__ == "__main__":
    unittest.main()
