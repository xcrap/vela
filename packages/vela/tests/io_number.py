"""scan.unsigned: the Apple kernel, its Vela body, Python and a C loop must agree."""
import importlib.util
from pathlib import Path
import random
import subprocess
import unittest

from io_stream import DARWIN, MASK, ROOT, Stream

KERNEL = ROOT / "tools/darwin/native/number.s"
PLACES = (1 << 32, 1 << 62, (1 << 63) - 1, 1 << 63, (1 << 64) - 8, MASK)


def unsigned(data, start, stop):
    if start < stop <= len(data):
        part = data[start:stop]
        if all(48 <= c <= 57 for c in part) and int(part) <= MASK:
            return b"%d ok\n" % int(part)
    return b"0 no\n"


def spans(data):
    return [unsigned(data, a, a + n) for a in range(len(data) + 2) for n in range(27)]


def hostile(data):
    places = (0, 1, 2, len(data), len(data) + 1, *PLACES)
    return [unsigned(data, a, b) for a in places for b in places]


def expected(data):
    found = spans(data) + spans(data[3:-4])
    for a in range(40):
        for n in range(26):
            found += [unsigned(data[a:a + n], 0, n), unsigned(data[a:a + n], 0, n + 1)]
    return b"".join(found + hostile(data) + hostile(b"") + hostile(b"") + hostile(data[-1:]))


class Number(Stream, unittest.TestCase):
    source, kernel, label = Path(__file__).with_suffix(".vel"), "number.s", b"Nnumber_unsigned"

    def check(self, data):
        # Views of up to 25 bytes start at the first 40 positions.
        data = data + b"7" * (70 - len(data))
        got, want = self.run_all(self.file(data))[1], expected(data)
        if got != want:
            for i, (a, b) in enumerate(zip(got.splitlines(), want.splitlines())):
                self.assertEqual(a, b, (data, i))
        self.assertEqual(got, want)

    def test_limits(self):
        top = 1 << 64
        for number in (top - 1, top, top + 1, top - 6, top + 9, top // 10, top // 10 * 10, 2 * top, 10 ** 19, 10 ** 20 - 1,
                       1844 * 10 ** 16, 1845 * 10 ** 16, 10 ** 16 - 1, 10 ** 8, 10 ** 8 - 1, 0):
            for zeros in (0, 1, 3, 4, 5, 20, 41):
                self.check(b"," + b"0" * zeros + b"%d" % number + b",")

    def test_bad_bytes(self):
        """Every byte value, at every position of each group."""
        digits = b"18446744073709551615" * 4
        for c in range(256):
            at = 20 + c % 27
            self.check(digits[:at] + bytes([c]) + digits[at + 1:])
        for c in b"/:\x00\xff\xb0\xba\xf9\xfa -+":
            for at in range(20, 47):
                self.check(digits[:at] + bytes([c]) + digits[at + 1:])

    def test_random(self):
        rng = random.Random(3)
        for turn in range(60):
            odd = rng.choice((0, 0, 3, 30))
            self.check(bytes(rng.randrange(256) if rng.randrange(100) < odd else rng.choice(b"0000123456789")
                             for _ in range(rng.randrange(70, 400))))

    @unittest.skipUnless(DARWIN and KERNEL.exists(), "needs the Apple kernel")
    def test_page_edges(self):
        """Ranges that touch an unmapped page on either side."""
        spec = importlib.util.spec_from_file_location("assembly", ROOT / "tools/darwin/assembly.py")
        assembly = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(assembly)
        source = self.work / "number.s"
        source.write_text("\n".join(assembly.apple(KERNEL.read_text())) +
                          "\n.text\n.globl _kernel\n_kernel:\n    b .Nnumber_unsigned\n.Nnumber_unsigned_body:\n    brk #1\n")
        program = self.work / "edges"
        subprocess.run(["/usr/bin/cc", "-O1", "-Wall", "-Werror", "-o", program, Path(__file__).with_suffix(".c"), source],
                       check=True)
        done = subprocess.run([program], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, "ok\n"), done.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
