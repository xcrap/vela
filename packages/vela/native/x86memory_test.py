"""Native execution of the memory, floating point and byte-vector lowerings."""
import math
from pathlib import Path
import platform
import random
import struct
import tempfile
import unittest

from x86integer_test import SCRATCH, Translator, run_x86


MASK = (1 << 64) - 1
SIGN = 1 << 63


def bits(value):
    return struct.unpack("<Q", struct.pack("<d", value))[0]


@unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64",
                     "executes Linux x86-64 ELF")
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name) / "native"
        cls.tool = Translator(temp.name, "x86integer", "x86float", "x86memory")

    def code(self, *lines):
        return self.tool.compile(lines)[1]

    def test_register_assignment(self):
        # Exercise GPR, XMM and bank operands in both directions. Exclude
        # only the explicit fill/spill wrappers from the code shape check.
        seed = [0x8899aabbccdd0000 + i for i in range(65)]
        lines = ["mov x0, x19", "mov x6, x0", "mov x12, x6",
                 "movk w12, #0x1234, lsl #16", "mov x26, x12",
                 "movk x26, #0xfedc, lsl #48", "mov x27, x26",
                 "mov x1, x27", "mov x29, x1", "mov sp, x29"]
        got = run_x86(self.path, self.code(*lines), seed)
        seed[0] = seed[6] = seed[19]
        seed[12] = 0x12340013
        seed[1] = seed[26] = seed[27] = seed[29] = seed[31] = 0xfedc000012340013
        self.assertEqual(got, seed)
        plain = self.code()
        body = self.code("mov x0, x19", "mov x1, x0", "mov x19, x1")
        self.assertEqual(len(body) - len(plain), 9)

    def test_in_place_and_compare(self):
        code = self.code(
            "mov x19, #0", "mov x20, #-1", "movz x21, #0x8000, lsl #48",
            "subs x19, x19, x20", "cset x1, lo", "cmp x21, x20", "cset x2, lt",
            "add x19, x19, #4095", "sub sp, sp, #128", "cmp sp, #0",
            "cset x0, eq", "add x20, x20, xzr", "sub x21, xzr, x21")
        bank = [0] * 65
        bank[31] = 128
        got = run_x86(self.path, code, bank)
        self.assertEqual(got[:3], [1, 1, 1])
        self.assertEqual(got[19:22], [4096, MASK, SIGN])
        self.assertEqual(got[31], 0)

    def test_stack_and_pairs(self):
        code = self.code(
            "stp x0, x30, [sp, #-512]!", "ldp x4, x5, [sp], #496",
            "stp xzr, xzr, [sp, #-496]", "ldp x6, x7, [sp, #-496]",
            "str x0, [sp, #-16]!", "ldr x8, [sp], #32",
            "stur x0, [sp, #-255]", "ldur x9, [sp, #-255]",
            "stp d31, d30, [sp, #16]", "ldp d1, d2, [sp, #16]",
            "str d2, [sp, #520]", "ldr d3, [sp, #520]",
            "stp w0, w30, [sp, #128]", "ldp w10, w11, [sp, #128]",
            "stp x0, x30, [x1]", "ldp x1, x2, [x1]")
        bank = [MASK] * 65
        bank[0], bank[30] = 0x1234567887654321, 0x2222222233333333
        bank[1], bank[31] = SCRATCH, SCRATCH + 1024
        bank[63], bank[62] = bits(1.5), bits(-9.0)
        got = run_x86(self.path, code, bank)
        self.assertEqual(got[1:3], [bank[0], bank[30]])
        self.assertEqual(got[4:10], [bank[0], bank[30], 0, 0, bank[0], bank[0]])
        self.assertEqual(got[10:12], [0x87654321, 0x33333333])
        self.assertEqual(got[31], bank[31])
        self.assertEqual(got[33:36], [bits(1.5), bits(-9.0), bits(-9.0)])
        self.assertEqual(got[64], bank[64])

    def test_direct_stack_transfers(self):
        code = self.code(
            "stp x29, x30, [sp, #-16]!", "stp x19, x20, [sp, #-16]!",
            "stp x22, x23, [sp, #-16]!", "sub sp, sp, #256",
            "stp x4, xzr, [sp, #120]", "ldp x27, x28, [sp, #120]",
            "str x27, [sp, #128]", "ldp xzr, x5, [sp, #120]",
            "add sp, sp, #256", "mov x29, #0", "mov x30, #0",
            "mov x19, #0", "mov x20, #0", "mov x22, #0", "mov x23, #0",
            "ldp x22, x23, [sp], #16", "ldp x19, x20, [sp], #16",
            "ldp x29, x30, [sp], #16")
        bank = [0x8899aabbccdd0000 + i for i in range(65)]
        bank[31] = SCRATCH + 1024
        got = run_x86(self.path, code, bank)
        bank[27], bank[28], bank[5] = bank[4], 0, bank[4]
        self.assertEqual(got, bank)
        # Direct GPR and MOVQ stores, with LEA writeback after the pair.
        self.assertIn(bytes.fromhex("4d 89 4e f0 4d 89 66 f8 4d 8d 76 f0"), code)
        self.assertIn(bytes.fromhex("66 4d 0f 7e 5e f0 66 4d 0f 7e 66 f8"), code)
        # The second store needs a 32-bit displacement and a literal zero.
        self.assertIn(bytes.fromhex("66 49 0f 7e 5e 78 49 c7 86 80 00 00 00 00 00 00 00"), code)

    def test_frame_pointer_displacements_and_alias(self):
        code = self.code(
            "str x0, [x29]", "ldr x1, [x29]",
            "stur x22, [x29, #-8]", "ldur x27, [x29, #-8]",
            "str xzr, [x29, #128]", "ldr x23, [x29, #128]",
            "stp x0, x4, [x29, #120]", "ldp x29, x5, [x29, #120]")
        bank = [0x8899aabbccdd0000 + i for i in range(65)]
        bank[29] = SCRATCH + 1024
        got = run_x86(self.path, code, bank)
        bank[1] = bank[29] = bank[0]
        bank[27], bank[23], bank[5] = bank[22], 0, bank[4]
        self.assertEqual(got, bank)
        # RBP needs a displacement even for the first slot.
        self.assertIn(bytes.fromhex("48 89 5d 00 48 8b 75 00"), code)
        self.assertIn(bytes.fromhex("66 4c 0f 7e 5d f8"), code)

    def test_direct_word_transfers(self):
        # X20 lives in R12, which needs a SIB. X21 lives in R13, which
        # needs a displacement even when zero. X12 and X19 use R8/R9.
        code = self.code(
            "str x0, [x1]", "ldr x2, [x1]",
            "str x19, [x21]", "ldr x4, [x21]",
            "stur x22, [x12, #-9]", "ldur x27, [x12, #-9]",
            "str x27, [x19, #128]", "ldr x5, [x20, #128]",
            "str xzr, [x19, #128]", "ldr x6, [x19, #128]",
            "stp x0, x22, [x12, #16]", "ldp x7, x12, [x12, #16]",
            "str x0, [x21]", "ldr x21, [x21]")
        bank = [0x8899aabbccdd0000 + i for i in range(65)]
        for base in (1, 12, 19, 20, 21):
            bank[base] = SCRATCH + 1024
        got = run_x86(self.path, code, bank)
        bank[2] = bank[7] = bank[21] = bank[0]
        bank[4] = bank[19]
        bank[5] = bank[12] = bank[27] = bank[22]
        bank[6] = 0
        self.assertEqual(got, bank)
        self.assertIn(bytes.fromhex("48 89 1e 48 8b 3e"), code)
        self.assertIn(bytes.fromhex("4d 89 4d 00"), code)
        self.assertIn(bytes.fromhex("66 4d 0f 7e 58 f7"), code)

    def test_indexed_and_narrow(self):
        code = self.code(
            "str x0, [x1, w2, uxtw #3]", "ldr x5, [x1, #24]",
            "strh w3, [x1, #26]", "ldrh w6, [x1, x4, lsl #1]",
            "strb wzr, [x1], #24", "ldrb w7, [x1], #1",
            "ldrb w8, [x1, #1]!", "ldur w9, [x1, #-2]",
            "strb w0, [x1, x4]", "ldrb w10, [x1, #13]",
            "str x0, [x1, x4, lsl #3]", "ldr x11, [x1, #104]",
            "ldr xzr, [x1], #8")
        bank = [0x8877665544332211, SCRATCH, 0x7654321000000003, MASK, 13]
        got = run_x86(self.path, code, bank)
        self.assertEqual(got[1], SCRATCH + 34)
        self.assertEqual(got[5:12], [bank[0], 65535, 17, 255, 0xffff2211, 17, bank[0]])

    def test_acquire_release_widths(self):
        code = self.code("stlr x0, [x1]", "ldar x2, [x1]", "stlr wzr, [x1]",
                         "ldar x3, [x1]", "stlr w0, [x1]", "ldar w4, [x1]")
        got = run_x86(self.path, code, [MASK, SCRATCH])
        self.assertEqual(got[2:5], [MASK, 0xffffffff00000000, 0xffffffff])

    def test_rounded_integer_conversions_and_bit_moves(self):
        code = self.code("ucvtf d1, x0", "scvtf d2, x0", "fmov d31, x0",
                         "fmov d30, d31", "fmov x1, d30", "fmov w2, s31",
                         "fmov d3, xzr", "fmov xzr, d2")
        rng = random.Random(46523)
        inputs = [0, 1, MASK, SIGN - 1, SIGN, SIGN + 1024, SIGN + 1025, SIGN + 3071]
        for n in inputs + [rng.getrandbits(64) for _ in range(32)]:
            bank = [n] + [MASK] * 64
            got = run_x86(self.path, code, bank)
            self.assertEqual(got[1:3], [n, n & 0xffffffff])
            self.assertEqual(got[31], MASK)
            self.assertEqual(got[33:36], [bits(n), bits((n ^ SIGN) - SIGN), 0])

    def test_truncate_and_saturate(self):
        code = self.code("fcvtzu x4, d0", "fcvtzs x5, d0")
        for value in (0.0, -0.0, -7.9, 7.9, -SIGN, SIGN - 1024, SIGN, SIGN + 2048,
                      (1 << 64) - 2048, 1 << 64, 1e100, -1e100, math.inf, -math.inf, math.nan):
            bank = [0] * 65
            bank[32] = bits(value)
            got = run_x86(self.path, code, bank)
            clipped = 0 if math.isnan(value) else min(max(value, -SIGN), MASK)
            self.assertEqual(got[4], int(max(0, clipped)), value)
            self.assertEqual(got[5], int(min(SIGN - 1, clipped)) & MASK, value)

    def test_arithmetic_and_unordered_comparisons(self):
        code = self.code("fadd d3, d1, d2", "fsub d4, d1, d2", "fmul d5, d1, d2",
                         "fdiv d6, d1, d2", "fsqrt d7, d2", "fcmp d1, d2",
                         "cset x0, eq", "cset x1, ne", "cset x2, lo", "cset x3, ls",
                         "cset x4, gt", "cset x5, ge")
        b = 2.0
        for a in (-1.5, 0.0, -0.0, b, 7.5, math.nan, math.inf, -math.inf):
            bank = [0] * 65
            bank[33:35] = [bits(a), bits(b)]
            got = run_x86(self.path, code, bank)
            self.assertEqual(got[:6], [a == b, a != b, a < b, a <= b, a > b, a >= b], a)
            self.assertEqual(got[35:40], list(map(bits, [a+b, a-b, a*b, a/b, math.sqrt(b)])))

    def test_popcount(self):
        code = self.code("fmov d0, x0", "cnt v2.8b, v0.8b", "addv b0, v2.8b",
                         "umov w1, v0.b[0]", "addv b3, v4.8b")
        for n in (0, 1, SIGN, 0xff00ff0012345678, MASK):
            got = run_x86(self.path, code, [n] + [MASK] * 64)
            lanes = n.to_bytes(8, "little")
            self.assertEqual(got[34], int.from_bytes(bytes(b.bit_count() for b in lanes), "little"))
            self.assertEqual(got[1], n.bit_count())
            self.assertEqual(got[35], (255 * 8) % 256)


if __name__ == "__main__":
    unittest.main()
