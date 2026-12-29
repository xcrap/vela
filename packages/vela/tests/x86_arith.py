"""Checked unsigned remainder folds on Linux x86-64."""
import ctypes as c
from pathlib import Path
import platform
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Arithmetic(NativeCase):
    def test_remainder_fold(self):
        src = self.base / "reduce.vel"
        src.write_text("""
fn rolling(n: u64, seed: u64, step: u64, start: u64, mask: u64, offset: u64) -> u64 {
    x = seed
    for i in 0..n {
        x = (x * step + i) % (((start + i) & mask) + offset)
    }
    return x
}

fn tied(n: u64, seed: u64, step: u64) -> u64 {
    x = seed
    for i in 0..n {
        x = (x * step + i) % (((x + i) & 255) + 1)
    }
    return x
}
""")
        self.run_cmd(VELA, "asm", src, "-o", "reduce.s")
        self.run_cmd("cc", "-shared", "reduce.s", "-o", "reduce.so")
        lib = c.CDLL(str(self.base / "reduce.so"))
        rolling = getattr(lib, "vx_user.rolling")
        tied = getattr(lib, "vx_user.tied")
        rolling.argtypes, rolling.restype = [c.c_uint64] * 6, c.c_uint64
        tied.argtypes, tied.restype = [c.c_uint64] * 3, c.c_uint64
        top = 2**64 - 1
        edges = [0, 1, 2, 3, 2**31, 2**32-1, 2**32, 2**32+1, 2**63, top]
        rng = random.Random(505)
        pairs = [(x, y) for x in edges for y in edges if y]
        for width in (32, 64):
            pairs.extend((rng.getrandbits(width), rng.getrandbits(width) or 1)
                         for _ in range(512))
        for a, b in pairs:
            self.assertEqual(rolling(1, a, 1, b, top, 0), a % b, (a, b))
        for n in (0, 1, 2, 73):
            for seed in edges:
                for step in (0, 1, 7, 2**32-1, top):
                    x = y = seed
                    for i in range(n):
                        x = ((x * step + i) & top) % (((top - 3 + i) & 63) + 1)
                        y = ((y * step + i) & top) % (((y + i) & 255) + 1)
                    self.assertEqual(rolling(n, seed, step, top-3, 63, 1), x)
                    self.assertEqual(tied(n, seed, step), y)

        # Only the independent divisor should allow the divider off
        # the loop-carried path. Full-width inputs still need DIVQ.
        asm = (self.base / "reduce.s").read_text()
        body = asm.split("vx_user.rolling:", 1)[1].split(".size", 1)[0]
        self.assertRegex(body, r"\bmul(?:q|xq?)?\b")
        self.assertRegex(body, r"\bdivq\b")
        body = asm.split("vx_user.tied:", 1)[1].split(".size", 1)[0]
        self.assertNotRegex(body, r"\bmul(?:q|xq?)?\b")

    def test_remainder_guard(self):
        program = self.build("""fn main() {
    input = arg(1)
    x = 97
    for i in 0..input.len {
        x = (x * 7 + i) % (2 - i)
    }
    print(x)
}
""")
        self.assertEqual(self.run_cmd(program).stdout, "97\n")
        self.assertEqual(self.run_cmd(program, "ab").stdout, "0\n")
        result = self.run_cmd(program, "abc", status=70)
        self.assertIn("division by zero", result.stderr)
        self.assertIn("example.vel:5:", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
