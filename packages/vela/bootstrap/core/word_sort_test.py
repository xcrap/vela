"""Compare hosted array and vector sorts with Python's sorted."""
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest

from toolchain import EMULATE, ROOT


PROGRAM = """
import scan

fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    at = 0
    while at < data.len {
        n = scan.little64(data, at)
        at = at + 8
        words = array(n)
        values = vector(n + 11)
        for i in 0..n {
            value = scan.little64(data, at)
            at = at + 8
            words[i] = value
            push(mut values, value)
        }
        // Leave an inactive zero in the reserved capacity before sorting.
        push(mut values, 0)
        if pop(mut values) != 0 { fail("pop") }
        sort(mut words)
        sort(mut values)
        if values.len != n { fail("length") }
        for i in 0..n {
            expected = scan.little64(data, at)
            if words[i] != expected { fail("array at " + text(at)) }
            if values[i] != expected { fail("vector at " + text(at)) }
            at = at + 8
        }
        // Use the rest of the capacity, grow, and recheck the boundary.
        for i in 0..12 { push(mut values, ~i) }
        if values[n] != ~0 || values[n + 11] != ~11 { fail("append") }
        if n > 0 && values[n - 1] != words[n - 1] { fail("last word") }
    }
    print(at)
}
"""


def cases():
    rng = random.Random(731)
    for n in (*range(70), 127, 128, 129, 255, 256, 257, 1023, 2048, 4095, 4096,
              4097, 8191, 8192, 8193, 16383, 16384, 16385, 262144, 262145):
        yield [rng.getrandbits(64) for _ in range(n)]
    yield [0, 2**64 - 1, 2**63, 2**63 - 1, 1] * 100
    yield [1 << bit for bit in reversed(range(64))] * 3
    yield [42] * 1024
    yield list(range(1024))
    yield list(reversed(range(1024)))
    yield list(range(1024)) + [0]
    # One to eight varying bytes, interleaved with constant digits.
    mask = 0
    for byte in (3, 6, 0, 5, 2, 7, 4, 1):
        mask |= 255 << (8 * byte)
        yield [0x55AA55AA55AA55AA ^ (rng.getrandbits(64) & mask) for _ in range(1024)]
    # Exactly at and above the limit for insertion within a high bucket.
    for count in (24, 25):
        yield [(i // count << 57) + count - i % count for i in range(count * 4)]


class WordSort(unittest.TestCase):
    def test_string_order_and_capacity(self):
        # Repeated keys and shared references must survive alternating
        # merge destinations. The second sort sees an ordered list.
        names = ["雪", "", "é", "x", "xy", "x", "zz", "x1", "x10"]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source, app = folder / "main.vel", folder / "app"
            source.write_text("""
fn main() {
    names = stringVector()
    for i in 1..10 { push(mut names, arg(i)) }
    for n in 0..67 {
        items = stringVector(n + 2)
        for i in 0..n { push(mut items, names[i % names.len]) }
        sort(mut items)
        sort(mut items)
        if items.len != n { fail("length") }
        push(mut items, "after")
        for item in items { print(item) }
    }
}
""")
            subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", app],
                           cwd=ROOT, timeout=90, check=True)
            runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []
            proc = subprocess.run([*runner, app, *names], capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            expected = "".join(name + "\n" for n in range(67)
                               for name in sorted((names * 8)[:n]) + ["after"])
            self.assertEqual(proc.stdout, expected.encode())

    def test_unsigned_order_and_capacity(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "main.vel"
            source.write_text(PROGRAM)
            app = folder / "app"
            subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", app],
                           cwd=ROOT, timeout=90, check=True)
            corpus = folder / "corpus"
            with corpus.open("wb") as stream:
                for values in cases():
                    n = len(values)
                    stream.write(struct.pack("<Q", n))
                    stream.write(struct.pack(f"<{n}Q", *values))
                    stream.write(struct.pack(f"<{n}Q", *sorted(values)))
            runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []
            proc = subprocess.run([*runner, app, corpus], capture_output=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, f"{corpus.stat().st_size}\n".encode())


if __name__ == "__main__":
    unittest.main(verbosity=2)
