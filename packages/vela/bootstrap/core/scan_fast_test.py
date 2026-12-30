"""Differential checks for hosted scan.utf8, including short and tagged inputs."""
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from toolchain import EMULATE, ROOT, X86


PROGRAM = """
import scan

fn probe(data: u8[], expected: bool, at: u64) {
    if scan.utf8(data, 0, data.len) != expected { fail("view at " + text(at)) }
    if scan.utf8(data, 0, data.len + 1) { fail("outside view") }
    if scan.utf8(data, 1, 0) || scan.utf8(data, ~0, ~0) { fail("bad range") }
}

fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    i = 0
    while i < data.len {
        n = data[i] + data[i + 1] * 256
        expected = data[i + 2] == 1
        start = i + 4
        if scan.utf8(data, start, start + n) != expected { fail("range at " + text(i)) }
        probe(view(data, start, n), expected, i)
        i = start + n + 1
    }
    print(i)
}
"""


def cases():
    for n in range(260):
        yield bytes(n)
        yield b"x" * n + b"\xe2\x82"
        yield b"x" * n + b"\xf0\x90\x80\x80"
    # Valid limits, overlong encodings, surrogates, and out-of-range scalars
    # at every position around each 16-, 32- and 64-byte boundary.
    for cut in (0, 16, 32, 64, 128, 192, 256):
        for i in range(max(0, cut - 4), cut + 2):
            for seq in ("80", "c0 80", "c1 81", "c2 80", "df bf", "e0 9f bf",
                        "e0 a0 80", "ed 9f bf", "ed a0 80", "ef bf bf", "f0 8f bf bf",
                        "f0 90 80 80", "f4 8f bf bf", "f4 90 80 80", "f5 80 80 80",
                        "ff", "c3 00", "e1 80", "f1 81 82"):
                yield b"a" * i + bytes.fromhex(seq) + b"b" * 70
    rng = random.Random(27)
    for _ in range(500):
        raw = bytearray("".join(rng.choices("Aé京🚢\0", k=rng.randrange(16, 500))), "utf8")
        yield bytes(raw)
        raw[rng.randrange(len(raw))] = rng.randrange(256)
        yield bytes(raw)


class Scan(unittest.TestCase):
    def test_utf8(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "main.vel"
            source.write_text(PROGRAM)
            app = folder / "app"
            subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", app],
                           cwd=ROOT, timeout=90, check=True)
            data = bytearray()
            for raw in cases():
                try:
                    raw.decode("utf8")
                    valid = True
                except UnicodeDecodeError:
                    valid = False
                # Invalid guards must stay outside the validated range.
                data.extend(len(raw).to_bytes(2, "little") + bytes((valid, 255)) + raw + b"\xff")
            corpus = folder / "corpus"
            corpus.write_bytes(data)
            runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []

            def compare(binary):
                p = subprocess.run([*runner, binary, corpus], capture_output=True, timeout=30)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stdout, f"{len(data)}\n".encode())

            compare(app)
            if X86:
                code = app.read_bytes()
                self.assertIn(bytes.fromhex("c4 e2 35 00 c9"), code)  # vpshufb ymm
                self.assertIn(bytes.fromhex("62 f2 35 48 00 c9"), code)  # vpshufb zmm
                # Mask feature bits in temporary copies. Never enable an
                # instruction set unsupported by the actual CPU or OS.
                for name, mask in (("avx2", "81 e3 00 00 01 40"), ("scalar", "81 e1 00 00 00 18")):
                    check = bytes.fromhex(mask)
                    self.assertEqual(code.count(check), 1)
                    limited = folder / name
                    limited.write_bytes(code.replace(check, check[:2] + bytes(4)))
                    limited.chmod(0o700)
                    compare(limited)


if __name__ == "__main__":
    unittest.main(verbosity=2)
