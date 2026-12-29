"""Linux bitset reductions, with and without native vector popcount."""
from pathlib import Path
import platform
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Bitsets(NativeCase):
    def test_population_counts(self):
        src = Path(__file__).with_suffix(".c")
        for arch in ("x86-64", "native"):
            with self.subTest(arch=arch):
                flags = ["-O3", "-march=" + arch, "-fno-strict-aliasing"]
                self.run_cmd("cc", *flags, "-S", src, "-o", "bits.s")
                self.run_cmd("cc", "bits.s", "-o", "bits")
                self.run_cmd("./bits")
                macros = self.run_cmd("cc", *flags, "-dM", "-E", "-x", "c", "/dev/null").stdout
                if "__AVX512VPOPCNTDQ__" in macros:
                    assembly = (self.base / "bits.s").read_text()
                    for op in ("and", "or", "xor"):
                        body = assembly.split("vx_bits_" + op + ":", 1)[1].split(".size", 1)[0]
                        self.assertRegex(body, r"\bvpopcntq\b.*%zmm")


if __name__ == "__main__":
    unittest.main(verbosity=2)
