"""Linux bitset reductions, with and without native vector popcount."""
from pathlib import Path
import platform
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Bitsets(NativeCase):
    def test_scratch_allocation(self):
        src = self.base / "sets.vel"
        src.write_text("""fn scratch(a: u64[], b: u64[], n: u64) -> u64 {
    c = array(n)
    for i in 0..n { c[i] = a[i] & b[i] }
    sum = 0xffffffffffffffff
    for word in c { sum = sum + popcount(word) }
    return sum
}

fn alias(a: u64[], n: u64) -> u64 {
    c = array(n)
    for i in 0..n { c[i] = a[i] ^ c[i] }
    sum = 5
    for word in c { sum = sum + popcount(word) }
    return sum
}

fn fixed(a: u64[], b: u64[]) -> u64 {
    c = array(7)
    for i in 0..7 { c[i] = a[i] | b[i] }
    sum = 3
    for word in c { sum = sum + popcount(word) }
    return sum
}
""")
        self.run_cmd(VELA, "asm", src, "-o", "sets.s")
        probe = Path(__file__).with_name("x86_bitsets_alloc.c")
        self.run_cmd("cc", "-O2", "-march=native", "sets.s", probe,
                     "-Wl,--wrap=malloc,--wrap=calloc,--wrap=free", "-o", "sets")
        self.run_cmd("./sets")
        for mode, fault, location in (
            ("large", "buffer is too large", "2:15"),
            ("fail", "allocation failed", "2:9"),
            ("left", "array index out of bounds", "3:30"),
            ("right", "array index out of bounds", "3:37"),
        ):
            with self.subTest(mode=mode):
                output = self.run_cmd("./sets", mode, status=70).stderr
                self.assertIn(fault, output)
                self.assertIn("sets.vel:" + location, output)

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
