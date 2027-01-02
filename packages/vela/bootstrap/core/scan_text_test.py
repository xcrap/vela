"""Exercise the hosted scan module with ASCII and UTF-8 strings."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import EMULATE, ROOT


PROGRAM = """
import scan

fn main() {
    input = arg(1)
    pattern = arg(2)
    print(scan.starts(input, pattern))
    print(scan.ends(input, pattern))
    print(scan.trim(input))
    print(scan.lower(input))
    print(scan.findText(input, 0, pattern))
    print(scan.findText(input, 1, pattern))
    print(scan.findText(input, input.len, pattern))
    print(scan.findText(input, input.len + 1, pattern))
    parts = stringVector()
    push(mut parts, "before")
    scan.split(input, pattern, mut parts)
    print(parts.len)
    for field in parts { print(field) }
}
"""


class ScanText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        path = Path(work.name)
        source = path / "probe.vel"
        source.write_text(PROGRAM)
        exe = path / "probe"
        subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", exe],
                       cwd=ROOT, timeout=120, check=True)
        cls.command = ["qemu-aarch64", "-L", "/", exe] if EMULATE else [exe]

    def compare(self, value, pattern):
        data, needle = value.encode(), pattern.encode()
        fields = [b"before"] + (data.split(needle) if needle else [data])
        expected = [str(data.startswith(needle)).lower().encode(), str(data.endswith(needle)).lower().encode(),
                    data.strip(), data.lower()]
        for start in (0, 1, len(data), len(data) + 1):
            position = data.find(needle, start)
            expected.append(str(len(data) if position == -1 else position).encode())
        expected.extend([str(len(fields)).encode(), *fields])
        output = subprocess.check_output([*self.command, value, pattern], timeout=15)
        self.assertEqual(output, b"\n".join(expected) + b"\n")

    def test_empty_and_overlapping_fields(self):
        for pair in (("", ""), ("", "a"), ("a", ""), ("a", "abc"), ("a", "a"),
                     ("ababa", "aba"), ("::a::::b::", "::"), ("::::", "::")):
            with self.subTest(pair=pair):
                self.compare(*pair)

    def test_ascii_only_transformations_and_byte_offsets(self):
        for pair in ((" \t\r\n\v\f", " "), (" \tAz-09_Z\nB\r ", "Z"),
                     ("\u00a0ÁÉ ABC\u00a0", "ABC"), ("📁A📁B📁", "📁"),
                     ("Été/東京/ß/Été", "Été"), ("e\u0301", "é"), ("A" * 2048 + "B", "A" * 100 + "B")):
            with self.subTest(pair=pair):
                self.compare(*pair)


if __name__ == "__main__":
    unittest.main(verbosity=2)
