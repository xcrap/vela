"""Check a loop-carried shift against a scalar fold and an invariant operand."""
import ctypes as c
from pathlib import Path
import platform
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Folds(NativeCase):
    def test_shifted_operand(self):
        src = self.base / "fold.vel"
        src.write_text("""
fn shifted(words: u64[], seed: u64, salt: u64, step: u64) -> u64 {
    x = seed
    carry = salt
    for word in words {
        m = (x ^ word ^ carry) * step
        x = (m ^ (m >> 19)) * 0x7ab5
        carry = x >> 13
    }
    return x ^ carry
}

fn independent(words: u64[], seed: u64, salt: u64, step: u64) -> u64 {
    x = seed
    for word in words {
        m = (x ^ word ^ salt) * step
        x = (m ^ (m >> 19)) * 0x7ab5
    }
    return x ^ salt
}
""")
        self.run_cmd(VELA, "asm", src, "-o", "fold.s")
        self.run_cmd("cc", "-shared", "fold.s", "-o", "fold.so")
        lib = c.CDLL(str(self.base / "fold.so"))
        word = c.c_uint64
        mask = 2**64 - 1
        values = [0, 1, 2**63 - 1, mask, 2**63, 22, 111, mask - 1, 0]
        for name in ("shifted", "independent"):
            fold = getattr(lib, "vx_user." + name)
            fold.argtypes, fold.restype = [c.c_void_p] + [word] * 4, word
            for n in range(len(values) + 1):
                data = (word * n)(*values[:n])
                for pad in range(8):
                    raw = c.create_string_buffer(bytes(pad) + bytes(data))
                    for step in (0, 1, 7, 2**63, mask):
                        seed, salt = mask - n, 2**63 + pad
                        x, carry = seed, salt
                        for value in values[:n]:
                            m = ((x ^ value ^ carry) * step) & mask
                            x = ((m ^ (m >> 19)) * 0x7ab5) & mask
                            if name == "shifted":
                                carry = x >> 13
                        self.assertEqual(fold(c.byref(raw, pad), n, seed, salt, step),
                                         x ^ carry, (name, n, pad, step))

        # In this configuration GCC used to XOR the carry first, making
        # the load-dependent XOR also wait for the previous shift.
        macros = self.run_cmd("cc", "-march=native", "-dM", "-E", "-x", "c", "/dev/null").stdout
        if "#define __GNUC__ 14\n" in macros and "__tune_sapphirerapids__" in macros:
            assembly = (self.base / "fold.s").read_text()
            body = assembly.split("vx_user.shifted:", 1)[1].split(".size", 1)[0]
            xors = re.findall(r"\bxorq\s+([^,]+),", body.split("imulq", 1)[0])
            self.assertIn("(", xors[0], body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
