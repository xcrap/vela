"""Linux x86-64 independent-row loops, including the ordinary checked paths."""
import ctypes
from pathlib import Path
import platform
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


SOURCE = """
fn advance(mut a: u64[], n: u64, turns: u64) {
    for step in 0..turns {
        for i in 0..n {
            j = i * 4
            dx = a[j + 2] + 3
            dy = a[j + 3]
            x = a[j] + dx
            y = a[j + 1] + dy
            if i64(x) < 0 {
                x = 0 - x
                dx = 0 - dx
            }
            if x >= 1024 {
                x = 2046 - x
                dx = 0 - dx
            }
            if i64(y) < 0 {
                y = 0 - y
                dy = 0 - dy
            }
            if y > 255 {
                y = 510 - y
                dy = 0 - dy
            }
            a[j] = x
            a[j + 1] = y
            a[j + 2] = dx
            a[j + 3] = dy
        }
    }
}

fn update(mut a: u64[], n: u64, turns: u64) {
    for step in 0..turns {
        for i in 0..n {
            j = i * 2
            x = a[j]
            y = a[j + 1]
            if x >= 16 { y = y - x }
            x = x + y
            if y >= 32 { x = x - y }
            a[j] = x
            a[j + 1] = y
        }
    }
}
"""


def step(name, words):
    mask = 2**64 - 1
    if name == "update":
        x, y = words
        if x >= 16:
            y = (y - x) & mask
        x = (x + y) & mask
        if y >= 32:
            x = (x - y) & mask
        return [x, y]
    x, y, dx, dy = words
    dx = (dx + 3) & mask
    x, y = (x + dx) & mask, (y + dy) & mask
    if x >= 2**63:
        x, dx = -x & mask, -dx & mask
    if x >= 1024:
        x, dx = (2046 - x) & mask, -dx & mask
    if y >= 2**63:
        y, dy = -y & mask, -dy & mask
    if y > 255:
        y, dy = (510 - y) & mask, -dy & mask
    return [x, y, dx, dy]


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class Rows(NativeCase):
    def test_sweeps(self):
        path = self.base / "updates.vel"
        path.write_text(SOURCE)
        self.run_cmd(VELA, "check", path, "--json")
        self.run_cmd(VELA, "asm", path, "-o", "updates.s")
        self.run_cmd("cc", "-shared", "updates.s", "-o", "updates.so")
        lib = ctypes.CDLL(str(self.base / "updates.so"))
        word = ctypes.c_uint64
        rng = random.Random(755)
        for name, width in (("advance", 4), ("update", 2)):
            call = getattr(lib, "vx_user." + name)
            call.argtypes = [ctypes.c_void_p, word, word, word]
            call.restype = None
            for n in (0, 1, 3, 4, 7, 8, 9, 15, 16, 24, 31):
                for turns in (0, 1, 2, 17, 91):
                    values = [rng.getrandbits(64) for _ in range(n * width)]
                    for i in range(0, len(values), 2 * width):
                        values[i:i + width] = [rng.randrange(10) for _ in range(width)]
                    if n == 24:
                        # All conditions initially skip. A later turn can
                        # require updates, including tests of updated values.
                        values = [1] * (n * width)
                    elif n >= 4:
                        values[width:2 * width] = [2**63, 2**64 - 1, 2**64 - 3, 1][:width]
                    data = (word * (len(values) + 2))(123, *values, 456)
                    call(ctypes.byref(data, 8), len(values), n, turns)
                    for i in range(0, len(values), width):
                        row = values[i:i + width]
                        for _ in range(turns):
                            row = step(name, row)
                        values[i:i + width] = row
                    self.assertEqual(list(data), [123, *values, 456], (name, n, turns))

        # Check the emitted grouped predicate on GCC targets that support it.
        macros = self.run_cmd("cc", "-march=native", "-dM", "-E", "-x", "c", "/dev/null").stdout
        if "__AVX2__" in macros and "__clang__" not in macros:
            assembly = (self.base / "updates.s").read_text()
            self.assertRegex(assembly, r"\bvpaddq\b")
            self.assertRegex(assembly, r"\bvptest(mq|md)?\b")

    def test_short_buffer(self):
        exe = self.build(SOURCE + """
fn main() {
    a = array(31)
    advance(mut a, 8, 0)
    advance(mut a, 8, 2)
}
""")
        self.assertIn("array index out of bounds", self.run_cmd(exe, status=70).stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
