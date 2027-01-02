"""A register-resident floating recurrence must keep every rounded result."""
import platform
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

import x86comparison_test
from x86row_test import MASK, load

CACHE = bytes.fromhex("66 4d 0f 7e fb 66 4d 0f 6e")  # save X26, initialize XMM15
COUNTER = bytes.fromhex("49 ff c2 4c 89 d3")  # inc r10 / mov rbx,r10
FUSED = bytes.fromhex("c4 62 f9 b9 f9")  # vfmadd231sd xmm15,xmm0,xmm1


def bits(x):
    return int.from_bytes(struct.pack("<d", x), "little")


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class FloatLoops(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def recurrence(self, carry, seed, steps, initial, factor, mask, extra="", alternate=False, shift=7,
                   signed=False, subtract=False, intervene="", multiplier=173299, addend=None, keep=False,
                   trace=False, stage=12, add_carry=False, keep_product=False, live_d1=False):
        state, value = seed, initial
        total = 0
        for _ in range(steps):
            state = (state * multiplier + (13 if addend is None else addend)) & MASK
            sample = float((state >> shift) & mask)
            previous = value
            delta = (sample + value if add_carry else sample - value) * factor
            left = value if stage == 12 else sample if stage == 10 else delta
            value = left - delta if subtract else left + delta
            total = (total + bits(value)) & MASK
        entry = "b .interior" if alternate else ""
        pre = load(20, seed) + load(carry, bits(initial)) + load(26, MASK-119)
        converted = 0 if math.isnan(value) else min(MASK, max(0, int(value)))
        if signed and not math.isnan(value):
            converted = min(2**63-1, max(-2**63, int(value))) & MASK
        post = []
        if trace:
            pre += ["mov x2, #42", "mov x11, #0"]
            extra += f"\n    add x11, x11, x{carry}"
            post += load(27, total) + ["cmp x11, x27", "b.ne vc_trap"]
        update = load(1, multiplier) + ["mul x0, x0, x1"]
        update += ["add x0, x0, #13"] if addend is None else load(1, addend) + ["add x0, x0, x1"]
        if keep:
            update.append("mov x7, x1")
            post += load(27, addend) + ["cmp x7, x27", "b.ne vc_trap"]
        if keep_product:
            post += load(27, bits(delta)) + ["cmp x7, x27", "b.ne vc_trap"]
        tail = "" if live_d1 else """
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0"""
        update = "\n".join(update)
        for reg, expected in ((20, state), (carry, bits(value)), (26, MASK-119), (10, bits(sample)),
                              (6, steps), (0, steps), (1, steps), (2, bits(value)), (3, bits(delta if live_d1 else 1.0)),
                              (12, bits(previous)), (8, converted)):
            post += load(27, expected) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
        return self.execute("\n".join(pre) + f"""
    mov x6, #0
    mov x9, #{steps}
    mov x0, x20
    {entry}
.Lrepeat8:
    mov x0, x20
.interior:
    {update}
    mov x20, x0
    lsr x0, x0, #{shift}
    and x0, x0, #{mask}
    ucvtf d0, x0
    fmov x0, d0
    mov x10, x0
    mov x0, x{carry}
    mov x12, x0
    mov x0, x10
    mov x1, x{carry}
    fmov d0, x0
    fmov d1, x1
    {"fadd" if add_carry else "fsub"} d0, d0, d1
    fmov x0, d0
    movz x1, #{bits(factor)>>48}, lsl #48
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    mov x1, x0
    mov x0, x{stage}
    fmov d0, x0
    fmov d1, x1
    {"fsub" if subtract else "fadd"} d0, d0, d1
    fmov x0, d0
    {intervene}
    mov x{carry}, x0
    {"mov x7, x1" if keep_product else ""}
    movz x1, #0x3ff0, lsl #48
    {tail}
    fmov d0, x0
    {"fcvtzs" if signed else "fcvtzu"} x0, d0
    mov x8, x0
    {extra}
    add x0, x6, #1
    mov x6, x0
    mov x1, x9
    cmp x0, x1
    b.lo .Lrepeat8
    b.ne vc_trap
    b.lo vc_trap
    fmov x2, d0
    fmov x3, d1
""" + "\n".join(post))

    def test_separate_rounding_and_loop_exit(self):
        for carry in (19, 21):
            for seed, count, initial, weight in ((0, 1, -3.0, .25), (49, 35, .1, .375),
                                                (MASK, 157, 5e20, .5), (11, 2, 1e30, .25)):
                code = self.recurrence(carry, seed, count, initial, weight, 4095)
                self.assertIn(CACHE, code)
                self.assertIn(COUNTER, code)

    def test_exact_power_scaling(self):
        # With x=3 ulps of zero, round(x + round(-x/2)) is 1 ulp,
        # while round(x-x/2) is 2. Compare the sum of all result bits
        # as well as both final samples, D registers and conversion.
        tiny = math.ldexp(1.0, -1074)
        for scale in (.5, .125, 2.0**-200, 2.0**-1022):
            for value in (0., -0., tiny, 3*tiny, -3*tiny, 2.0**-1022,
                          2.0**-1019, 1.0, -1.0, 1.5e308, math.inf, math.nan):
                image = self.recurrence(19, 0, 83, value, scale, 255, multiplier=0, addend=0, trace=True)
                self.assertIn(FUSED, image)
        self.assertIn(FUSED, self.recurrence(21, 17, 81, -7.5, .25, 4095, trace=True, add_carry=True))
        for options in ({"factor": .375}, {"factor": -.5}, {"factor": 1.}, {"factor": 2.},
                        {"factor": .25, "subtract": True}, {"factor": .25, "stage": 1},
                        {"factor": .25, "stage": 10}, {"factor": .25, "keep_product": True},
                        {"factor": .25, "live_d1": True},
                        {"factor": .25, "intervene": "mov x7, x1"}):
            image = self.recurrence(21, 17, 81, -7.5, mask=4095, trace=True, **options)
            self.assertNotIn(FUSED, image)

    def test_fma_feature_and_range_guards(self):
        def marked(image):
            self.assertEqual(image.count(FUSED), 1)
            # The probe initializes X2 (RDI) to 42. Exit there if the
            # selected path runs. Leave the full SSE2 fallback intact.
            return image.replace(FUSED, bytes.fromhex("6a 3c 58 0f 05"))

        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "probe"

            def expect(image, status):
                exe.write_bytes(image)
                exe.chmod(0o700)
                self.assertEqual(subprocess.run([exe], timeout=5).returncode, status)

            normal = marked(self.recurrence(21, MASK, 129, -3., .125, 4095, trace=True))
            features = set(Path("/proc/cpuinfo").read_text().split())
            expect(normal, 42 if {"avx", "fma"} <= features else 0)
            cache = bytes.fromhex("41 0f b6 87 1d 02 00 00")
            self.assertEqual(normal.count(cache), 1)
            for value, status in ((1, 0), (2, 42)):
                expect(normal.replace(cache, bytes([0xb8, value, 0, 0, 0, 0x90, 0x90, 0x90])), status)
            short = self.recurrence(21, MASK, 3, -3., .125, 4095, trace=True)
            check = bytes.fromhex("53 b8 01 00 00 00 0f a2")
            self.assertEqual(short.count(check), 1)
            expect(short.replace(check, bytes.fromhex("b8 3c 00 00 00 0f 05 90")), 0)
            for check, masked in (("81 e1 00 10 00 18", "81 e1 00 00 00 18"),  # FMA
                                  ("81 e1 00 10 00 18", "81 e1 00 10 00 10"),  # OSXSAVE
                                  ("81 e1 00 10 00 18", "81 e1 00 10 00 08"),  # AVX
                                  ("83 e0 06 83 f8 06", "83 e0 02 83 f8 06")):  # XCR0
                self.assertEqual(normal.count(bytes.fromhex(check)), 1)
                expect(normal.replace(bytes.fromhex(check), bytes.fromhex(masked)), 0)
            for value in (0., 3 * math.ldexp(1., -1074), math.inf, math.nan):
                small = self.recurrence(19, 0, 129, value, .5, 255, multiplier=0, addend=0, trace=True)
                expect(marked(small), 0)
            for sign in (-1., 1.):
                for exponent, status in ((-1021, 0), (-1020, 42)):
                    image = self.recurrence(19, 0, 2, math.ldexp(sign, exponent), .25, 255,
                                            multiplier=0, addend=0, trace=True)
                    expect(marked(image).replace(cache, bytes.fromhex("b8 02 00 00 00 90 90 90")), status)

    def test_terminal_counter_liveness_and_wrapping(self):
        for extra, bound in (("", 9), ("mov x7, x6", 9), ("mov x6, x6", 9), ("", 6)):
            # Start at UINT64_MAX. X0 wraps to zero on the first step,
            # then supplies the next sample. Comparing to X6 exits early.
            final = int(bound == 9)
            init = load(6, MASK) + ["mov x0, #7", "mov x19, #0", "mov x9, #1"]
            post = load(27, bits(7.0)) + ["cmp x19, x27", "b.ne vc_trap"]
            for reg in (0, 1, 6):
                post += [f"cmp x{reg}, #{final}", "b.ne vc_trap"]
            if extra == "mov x7, x6":
                post += ["cmp x7, #0", "b.ne vc_trap"]
            image = self.execute("\n".join(init) + f"""
.Lrepeat23:
    ucvtf d0, x0
    fmov x0, d0
    mov x1, x19
    fmov d0, x0
    fmov d1, x1
    fadd d0, d0, d1
    fmov x0, d0
    mov x19, x0
    fmov d0, x0
    fcvtzu x0, d0
    {extra}
    add x0, x6, #1
    mov x6, x0
    mov x1, x{bound}
    cmp x0, x1
    b.lo .Lrepeat23
    b.ne vc_trap
    b.lo vc_trap
""" + "\n".join(post))
            self.assertIn(CACHE, image)
            self.assertEqual(COUNTER in image, not extra and bound == 9)
        alternate = self.recurrence(19, 3, 5, 0.125, 0.5, 4095, alternate=True)
        self.assertIn(COUNTER, alternate)

    def test_loop_immediates_need_exact_sign_extension_and_dead_x1(self):
        for factor in (0x7fffffff, 0x80000000, 0xffffffff80000000, 0xffffffff7fffffff):
            for keep in (False, True):
                code = self.recurrence(19, MASK - 2, 5, 0.125, 0.25, 4095,
                                       multiplier=factor, addend=factor, keep=keep)
                self.assertIn(CACHE, code)
                immediate = (factor & 0xffffffff).to_bytes(4, "little")
                fits = factor in (0x7fffffff, 0xffffffff80000000)
                self.assertEqual(bytes.fromhex("48 69 db") + immediate in code, fits)
                self.assertEqual(bytes.fromhex("48 81 c3") + immediate in code, fits and not keep)
                self.assertIn(bytes.fromhex("66 0f ef c0 f2 48 0f 2a c3"), code)

    def test_in_place_carry_keeps_operand_order(self):
        for subtract in (False, True):
            for intervene in ("", "mov x7, x0"):
                image = self.recurrence(21, 17, 7, -2.0, .125, 1023,
                                        subtract=subtract, intervene=intervene)
                self.assertIn(CACHE, image)
                opcode = "5c" if subtract else "58"
                direct = bytes.fromhex(f"f2 44 0f {opcode} f8 66 41 0f 28 c7")
                self.assertEqual(direct in image, not intervene)

    def test_loop_float_state_published_once(self):
        publish = bytes.fromhex("9c 41 8f 87 00 02 00 00 f2 41 0f 11 87 00 01 00 00 "
                                "f2 41 0f 11 8f 08 01 00 00")
        for initial in (-1e12, 3.25, 1.5e20):
            for signed in (False, True):
                image = self.recurrence(19, 71, 2, initial, 0.125, 1023, signed=signed)
                self.assertIn(CACHE, image)
                self.assertEqual(publish in image, not signed)

    def test_unary_loop_does_not_replace_d1(self):
        body = ["mov x6, #0", "mov x9, #2", "mov x19, #0", "mov x3, #77", "fmov d1, x3",
                ".Lrepeat9:", "mov x0, #9", "ucvtf d0, x0", "fmov x0, d0", "mov x10, x0",
                "mov x0, x19", "mov x12, x0", "mov x0, x10", "fmov d0, x0", "fsqrt d0, d0",
                "fmov x0, d0", "mov x19, x0", "fmov d0, x0", "fcvtzu x0, d0",
                "add x0, x6, #1", "mov x6, x0", "mov x1, x9", "cmp x0, x1", "b.lo .Lrepeat9",
                "b.ne vc_trap", "fmov x4, d1", "cmp x4, x3", "b.ne vc_trap", "fmov x5, d0"]
        body += load(27, bits(3.0)) + ["cmp x5, x27", "b.ne vc_trap"]
        image = self.execute("\n".join(body))
        self.assertIn(CACHE, image)
        self.assertTrue(bytes.fromhex("9c 41 8f 87 00 02 00 00 f2 41 0f 11 87 00 01 00 00") in image)

    def test_unsigned_high_bit(self):
        image = self.recurrence(19, MASK, 1, .125, .5, MASK-1, shift=0)
        self.assertIn(CACHE, image)

    def test_unsigned_conversion_boundaries_preserve_the_input(self):
        patterns = [0, 1, 1 << 63, bits(-1.0), bits(-0.75), bits(0.75), bits(1.999),
                    bits(float("-inf")), bits(float("inf")), 0x7ff0000000000001,
                    0x7ffabcde00000001, 0xfffabcde00000001, MASK]
        for exponent in (0x43e, 0x43f):
            for delta in (-2, -1, 0, 1, 2, 0x123456789ab):
                patterns.append((exponent << 52) + delta)
        body = ["mov x2, #1", "cmp x2, #2"]
        for raw in patterns:
            value = struct.unpack("<d", raw.to_bytes(8, "little"))[0]
            expected = 0 if not value > 0 else MASK if value >= 2**64 else int(value)
            body += load(0, raw) + ["mov x3, x0", "fmov d0, x0", "fcvtzu x0, d0",
                                   "b.hs vc_trap", "fmov x4, d0", "cmp x3, x4", "b.ne vc_trap"]
            body += load(27, expected) + ["cmp x0, x27", "b.ne vc_trap", "cmp x2, #2"]
        image = self.execute("\n".join(body))
        # A nonnegative signed result needs no clamp or second conversion.
        self.assertTrue(bytes.fromhex("f2 41 0f 11 87 00 01 00 00 f2 48 0f 2c c0 48 85 c0 79") in image)

    def test_promoted_operand_and_overwritten_copies(self):
        for reg in (3, 22, 26):
            for observe in (False, True):
                a, b, scale, acc = 1.1, -3.25, .6, 4.25
                product = a * b * scale
                pre = load(0, bits(a)) + load(1, bits(b)) + load(reg, bits(scale)) + load(12, bits(acc))
                post = ["fmov x13, d0", "fmov x14, d1"]
                for dest, value in ((0, acc - product), (1, product), (13, acc - product),
                                    (14, product), (reg, scale), (12, acc)):
                    post += load(27, bits(value)) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
                if observe:
                    post += [f"cmp x15, x{reg}", "b.ne vc_trap"]
                code = self.execute("\n".join(pre) + f"""
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    mov x1, x{reg}
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    {"mov x15, x1" if observe else ""}
    mov x1, x0
    mov x0, x12
    fmov d0, x0
    fmov d1, x1
    fsub d0, d0, d1
    fmov x0, d0
""" + "\n".join(post))
                direct = {3: "f2 0f 59 c2", 22: "f2 41 0f 59 c3", 26: "f2 41 0f 59 c7"}[reg]
                self.assertEqual(bytes.fromhex(direct) in code, not observe)
                self.assertTrue(bytes.fromhex("66 49 0f 6e c0") in code)  # movq xmm0,r8

    def test_frame_operands_and_live_right_input(self):
        for jump in ("", "b .second"):
            for observe in (False, True):
                a, b, scale, acc = 1.1, -3.25, .6, 4.25
                product = (acc if jump else a) * b * scale
                pre = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #256", "mov x29, sp"]
                pre += load(0, bits(a)) + ["str x0, [x29, #16]"]
                pre += load(0, bits(b)) + ["str x0, [x29, #224]"]
                pre += load(22, bits(scale)) + load(12, bits(acc)) + ["mov x0, x12"]
                post = ["fmov x13, d0", "fmov x14, d1"]
                for dest, value in ((0, acc - product), (1, product), (13, acc - product), (14, product)):
                    post += load(27, bits(value)) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
                if observe:
                    post += load(27, bits(b)) + ["cmp x15, x27", "b.ne vc_trap"]
                post += ["add sp, sp, #256", "ldp x29, x30, [sp], #16"]
                image = self.execute("\n".join(pre) + f"""
    {jump}
    ldr x0, [x29, #16]
.second:
    ldr x1, [x29, #224]
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    {"mov x15, x1" if observe else ""}
    mov x1, x22
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    mov x1, x0
    mov x0, x12
    fmov d0, x0
    fmov d1, x1
    fsub d0, d0, d1
    fmov x0, d0
""" + "\n".join(post))
                direct = bytes.fromhex("f2 0f 10 45 10 f2 0f 59 85 e0 00 00 00")
                self.assertEqual(direct in image, not observe)

    def test_row_operands_and_forwarded_stores(self):
        for a, b, jump, observe in ((7.0, 3.25, "", False), (-0.0, 0.0, "", False),
                                     (1.0, math.nan, "", True), (7.0, 3.25, "b .rhs", False)):
            # Same displacement, different bases. Change the row pointer
            # between the operations and immediately reload the result.
            body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #96", "mov x29, sp",
                    "add x2, x29, #32", "add x6, x29, #64"]
            body += load(0, bits(a)) + ["str x0, [x29, #8]"]
            body += load(0, bits(b)) + ["str x0, [x2, #8]"]
            body += load(0, bits(2.0)) + ["str x0, [x6, #8]", "cmp x2, x6", jump]
            body += ["ldr x0, [x29, #8]", ".rhs:", "ldr x1, [x2, #8]",
                     "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0",
                     "mov x22, x0", "mov x2, x6"]
            if observe:
                body += ["mov x15, x1"]
            body += ["ldr x0, [x29, #8]", "ldr x1, [x2, #8]",
                     "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0",
                     "str x0, [x2, #16]", "ldr x12, [x2, #16]", "ldr x0, [x2, #16]", "b.hs vc_trap",
                     "cmp x12, x0", "b.ne vc_trap",
                     "fmov x13, d0", "fmov x14, d1", "cmp x2, x6", "b.ne vc_trap"]
            expected = [(22, (2.0 if jump else a)-b), (0, a-2.0), (1, 2.0), (13, a-2.0), (14, 2.0)]
            if observe:
                expected += [(15, b)]
            for reg, value in expected:
                body += load(27, bits(value)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            body += ["add sp, sp, #96", "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(body))
            direct = bytes.fromhex("f2 0f 10 45 08 f2 0f 5c 47 08")
            self.assertEqual(direct in image, not observe)
            self.assertIn(bytes.fromhex("f2 0f 11 47 10"), image)

    def test_row_transfers_require_a_fresh_x0(self):
        for live, alternate in ((True, False), (False, False), (False, True)):
            code = ["sub sp, sp, #256", "mov x2, sp"] + load(0, bits(-0.25))
            code += ["str x0, [x2, #240]"] + load(0, bits(3.0))
            code += ["b .copy" if alternate else "", "ldr x0, [x2, #240]", ".copy:", "mov x22, x0"]
            code += ["mov x17, x0" if live else "", "mov x0, x22", "str x0, [x2, #224]",
                     "mov x18, x0" if live else "", "ldr x0, [x2, #224]"]
            value = 3.0 if alternate else -0.25
            for reg in ([0, 17, 18, 22] if live else [0, 22]):
                code += load(27, bits(value)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #256"]))
            for op, disp in (("6e", "f0"), ("7e", "e0")):
                direct = bytes.fromhex(f"66 4c 0f {op} 9f {disp} 00 00 00")
                self.assertEqual(direct in image, not live)

    def test_promoted_and_banked_left_with_guarded_row(self):
        for lhs in (7, 20, 27):
            for jump, live in (("", False), ("b .rhs", False), ("", True)):
                a, b = 2.25, -0.5
                body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #256", "mov x29, sp", "mov x2, sp"]
                body += load(lhs, bits(a)) + load(0, bits(b)) + ["str x0, [x2, #240]"]
                body += load(0, bits(1.0)) + [jump, f"mov x0, x{lhs}", ".rhs:", "ldr x1, [x2, #240]",
                        "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0", "mov x24, x0"]
                if live:
                    body += ["mov x15, x1", "fmov x14, d1"]
                body += ["mov x0, x24", "mov x1, x24", "fmov d0, x0", "fmov d1, x1",
                         "fmul d0, d0, d1", "fmov x0, d0"]
                diff = (1.0 if jump else a)-b
                for reg, value in [(0, diff*diff), (24, diff), (lhs, a)] + ([(15, b), (14, b)] if live else []):
                    body += load(28, bits(value)) + [f"cmp x{reg}, x28", "b.ne vc_trap"]
                image = self.execute("\n".join(body + ["add sp, sp, #256", "ldp x29, x30, [sp], #16"]))
                # The row subtraction can finish directly in X24 (XMM13).
                self.assertEqual(bytes.fromhex("f2 44 0f 5c af f0 00 00 00") in image, not live)

    def test_staged_row_update_keeps_order_and_live_scratch(self):
        for live, alternate in ((True, False), (False, False), (False, True)):
            code = ["sub sp, sp, #256", "mov x2, sp"] + load(0, bits(7.5))
            code += ["str x0, [x2, #240]"] + load(22, bits(3.0)) + load(8, bits(0.5))
            code += load(12, bits(9.0)) + ["b .inner" if alternate else "", "ldr x12, [x2, #240]",
                    ".inner:", "mov x0, x22", "mov x1, x8", "fmov d0, x0", "fmov d1, x1",
                    "fmul d0, d0, d1", "fmov x0, d0", "mov x1, x0", "mov x0, x12",
                    "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0", "str x0, [x2, #240]",
                    "mov x18, x12" if live else "", "ldr x12, [x2, #240]", "mov x0, x22", "mov x1, x8",
                    "fmov d0, x0", "fmov d1, x1"]
            code += load(27, bits(7.5 if alternate else 6.0)) + ["cmp x12, x27", "b.ne vc_trap"]
            if live:
                code += load(27, bits(7.5)) + ["cmp x18, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #256"]))
            self.assertEqual(bytes.fromhex("f2 0f 10 8f f0 00 00 00") in image, not live)

    def test_last_row_update_checks_the_lifetime_of_x12(self):
        for read in ("", "mov x18, x12", "str x12, [x2]", "b .save"):
            code = ["sub sp, sp, #256", "mov x2, sp"] + load(0, bits(7.5))
            code += ["str x0, [x2, #240]"] + load(22, bits(3.0)) + load(8, bits(0.5))
            code += ["ldr x12, [x2, #240]", "mov x0, x22", "mov x1, x8", "fmov d0, x0",
                     "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0", "mov x1, x0",
                     "mov x0, x12", "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1",
                     "fmov x0, d0", "str x0, [x2, #240]", "mov x0, x22", "mov x1, x8",
                     "fmov d0, x0", "fmov d1, x1", "fadd d0, d0, d1", "fmov x0, d0",
                     read, "mov x12, x0", ".save:", "ldr x14, [x2, #240]"]
            if read.startswith("str"):
                code += ["ldr x18, [x2]"]
            if read.startswith("b"):
                code += ["mov x18, x12"]
            code += load(27, bits(6.0)) + ["cmp x14, x27", "b.ne vc_trap"]
            if read:
                code += load(27, bits(7.5)) + ["cmp x18, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #256"]))
            self.assertEqual(bytes.fromhex("f2 0f 10 8f f0 00 00 00") in image, not read)

    def test_row_loads_between_float_expressions_keep_live_operands(self):
        for read in ("", "mov x18, x1", "fmov x18, d1", "fmov x18, d0"):
            code = ["sub sp, sp, #256", "mov x2, sp"] + load(0, bits(2.0))
            code += ["str x0, [x2, #240]"] + load(23, bits(7.0))
            code += ["mov x0, x23", "ldr x1, [x2, #240]", "fmov d0, x0", "fmov d1, x1",
                     "fsub d0, d0, d1", "fmov x0, d0", "mov x24, x0"]
            for dest in range(3, 10):
                code += ["ldr x0, [x2, #240]", f"mov x{dest}, x0"]
            code += [read, "mov x0, x23", "mov x1, x24", "fmov d0, x0", "fmov d1, x1"]
            code += load(27, bits(5.0)) + ["cmp x24, x27", "b.ne vc_trap"]
            if read:
                code += load(27, bits(5.0 if read.endswith("d0") else 2.0))
                code += ["cmp x18, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #256"]))
            self.assertEqual(bytes.fromhex("f2 44 0f 5c af f0 00 00 00") in image, not read)

    def test_adjacent_row_updates_require_independent_fields(self):
        first_nan = 0x7ff8000000000031
        second_nan = 0xfff8000000000072
        for case in ("pair", "rounding", "nan", "overlap", "shift", "different", "factor", "entry", "live"):
            high = 120 if case == "overlap" else 128
            a, b = (-0.0, 7.5) if case != "rounding" else (5e-324, 1.0)
            x, y = (0.0, -3.25) if case != "rounding" else (5e-324, 1.0 + 2**-52)
            if case in ("overlap", "shift"):
                x = 1.5
            factor = 0.5 if case != "rounding" else 1.0 - 2**-52
            code = ["sub sp, sp, #160", "mov x2, sp", "cmp x2, x2"]
            code += load(0, first_nan if case == "nan" else bits(a)) + ["str x0, [x2, #120]"]
            code += load(0, bits(b)) + ["str x0, [x2, #128]"]
            code += load(7, second_nan if case == "nan" else bits(x)) + load(23, bits(y))
            code += load(24, bits(factor)) + load(6, bits(2.0)) + load(12, bits(9.0))
            if case == "entry":
                code += ["b .second"]
            for reg, offset in ((7, 120), (23, high)):
                op = "fsub" if case == "different" and reg == 23 else "fmul"
                scale = 6 if case == "factor" and reg == 23 else 24
                dest = 128 if case == "shift" else offset
                code += [f"ldr x12, [x2, #{offset}]", ".second:" if reg == 23 else "",
                         f"mov x0, x{reg}", f"mov x1, x{scale}", "fmov d0, x0", "fmov d1, x1",
                         "fmul d0, d0, d1", "fmov x0, d0", "mov x1, x6", "fmov d0, x0",
                         "fmov d1, x1", f"{op} d0, d0, d1", "fmov x0, d0", "mov x1, x0",
                         "mov x0, x12", "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1",
                         "fmov x0, d0", f"str x0, [x2, #{dest}]"]
            if case == "live":
                code += ["mov x18, x12"]
            code += ["ldr x12, [x2, #120]", "mov x0, x7", "mov x1, x23", "fmov d0, x0",
                     "fmov d1, x1", "ldr x13, [x2, #128]", "b.ne vc_trap"]
            low = a if case == "entry" else a - x*factor*2.0
            term = y * (2.0 if case == "factor" else factor)
            other = (9.0 if case == "entry" else b) - (term-2.0 if case == "different" else term*2.0)
            if case == "overlap":
                low, other = low - y*factor*2.0, b
            if case == "shift":
                low, other = a, low - y*factor*2.0
            expected = [(12, first_nan if case == "nan" else bits(low)), (13, bits(other))]
            if case == "live":
                expected += [(18, bits(b))]
            for reg, value in expected:
                code += load(27, value) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #160"]))
            packed = bytes.fromhex("66 41 0f 70 cd 44 66 0f 59 c1")
            self.assertEqual(packed in image, case in ("pair", "rounding", "nan", "entry"), case)

    def test_row_destination_matches_source(self):
        for lhs in (4, 25):
            for value in (8.0, -0.0, math.nan):
                code = ["sub sp, sp, #64", "mov x2, sp"] + load(lhs, bits(value))
                code += load(0, bits(-2.0)) + ["str x0, [x2]", f"mov x0, x{lhs}", "ldr x1, [x2]",
                        "fmov d0, x0", "fmov d1, x1", "fdiv d0, d0, d1", "fmov x0, d0",
                        f"mov x{lhs}, x0", "mov x0, x2", "mov x1, x2", "fmov d0, x0", "fmov d1, x1"]
                code += load(27, bits(value/-2.0)) + [f"cmp x{lhs}, x27", "b.ne vc_trap", "add sp, sp, #64"]
                image = self.execute("\n".join(code))
                self.assertIn(bytes.fromhex("f2 0f 5e 1f" if lhs == 4 else "f2 44 0f 5e 37"), image)

    def test_direct_accumulator_needs_independent_next_expression(self):
        for lhs, rhs in ((23, 24), (0, 24), (1, 24), (23, 1)):
            body = load(22, bits(8.0)) + load(23, bits(1.25)) + load(24, bits(0.5))
            body += ["mov x0, x23", "mov x1, x24", "fmov d0, x0", "fmov d1, x1",
                     "fmul d0, d0, d1", "fmov x0, d0", "mov x1, x0", "mov x0, x22",
                     "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0", "mov x22, x0",
                     f"mov x0, x{lhs}", f"mov x1, x{rhs}", "fmov d0, x0", "fmov d1, x1",
                     "fmul d0, d0, d1", "fmov x0, d0"]
            values = {0: 7.375, 1: 0.625, 23: 1.25, 24: 0.5}
            for reg, expected in ((22, 7.375), (0, values[lhs]*values[rhs]), (1, values[rhs])):
                body += load(28, bits(expected)) + [f"cmp x{reg}, x28", "b.ne vc_trap"]
            image = self.execute("\n".join(body))
            self.assertEqual(bytes.fromhex("f2 44 0f 5c d8") in image, lhs == 23 and rhs == 24)

    def test_row_access_fallback_and_live_result(self):
        for base, rhs, store in ((19, "[x2]", "[x2, #16]"),
                                 (29, "[x2], #8", "[x2], #8"),
                                 (29, "[x2]", "[x2, #16]")):
            body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #64", "mov x29, sp",
                    "mov x19, x29", "add x2, x29, #32"]
            body += load(0, bits(6.0)) + ["str x0, [x29]"]
            body += load(0, bits(2.0)) + ["str x0, [x2]"]
            body += [f"ldr x0, [x{base}]", f"ldr x1, {rhs}", "fmov d0, x0", "fmov d1, x1",
                     "fsub d0, d0, d1", "fmov x0, d0", f"str x0, {store}",
                     "mov x12, x0", "ldr x0, [x29]", "mov x3, x12",
                     "fmov x13, d0", "fmov x14, d1"]
            offset, end = (48, 32) if rhs == "[x2]" else (40, 48)
            body += [f"ldr x4, [x29, #{offset}]", f"add x5, x29, #{end}",
                     "cmp x2, x5", "b.ne vc_trap"]
            for reg, value in ((3, 4.0), (4, 4.0), (13, 4.0), (14, 2.0)):
                body += load(27, bits(value)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            body += ["add sp, sp, #64", "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(body))
            self.assertNotIn(bytes.fromhex("f2 0f 11 47 10"), image)

    def test_adjacent_frame_groups_preserve_partial_results(self):
        body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #32", "mov x29, sp"]
        values = (2.125, -1.75, .125)
        for i, value in enumerate(values):
            body += load(0, bits(value)) + [f"str x0, [x29, #{i*8}]"]
        body += ["cmp x0, #0"]
        for i in range(len(values)):
            if i:
                body += ["mov x12, x0"]
            body += [f"ldr x0, [x29, #{i*8}]", f"ldr x1, [x29, #{i*8}]",
                     "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0"]
            if i:
                body += ["mov x1, x0", "mov x0, x12", "fmov d0, x0", "fmov d1, x1",
                         "fadd d0, d0, d1", "fmov x0, d0"]
        body += ["b.eq vc_trap", "fmov x13, d0", "fmov x14, d1"]
        a, b, c = (x*x for x in values)
        for reg, expected in ((0, a+b+c), (12, a+b), (1, c), (13, a+b+c), (14, c)):
            body += load(27, bits(expected)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
        body += ["add sp, sp, #32", "ldp x29, x30, [sp], #16"]
        self.execute("\n".join(body))

    def test_long_frame_chain_keeps_final_accumulator_in_registers(self):
        body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #32", "mov x29, sp"]
        factors = (1.1, -3.25, .6)
        starts = (-4.2, 1.0, 7.5)
        scale = .03125
        body += load(22, bits(scale))
        for i, (factor, initial) in enumerate(zip(factors, starts)):
            body += load(0, bits(factor)) + [f"str x0, [x29, #{i*8}]"]
            body += load(23+i, bits(initial))
        for i in range(len(factors)):
            body += [f"mov x0, x{23+i}", "mov x12, x0",
                     f"ldr x0, [x29, #{i*8}]", f"ldr x1, [x29, #{i*8}]",
                     "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0",
                     "mov x1, x22", "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1",
                     "fmov x0, d0", "mov x1, x0", "mov x0, x12", "fmov d0, x0",
                     "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0", f"mov x{23+i}, x0"]
        body += ["fmov x13, d0", "fmov x14, d1"]
        products = [x*x*scale for x in factors]
        results = [a-b for a, b in zip(starts, products)]
        expected = [(0, results[-1]), (1, products[-1]), (12, starts[-1]),
                    (13, results[-1]), (14, products[-1]), *enumerate(results, 23)]
        for reg, value in expected:
            body += load(27, bits(value)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
        body += ["add sp, sp, #32", "ldp x29, x30, [sp], #16"]
        image = self.execute("\n".join(body))
        self.assertEqual(image.count(bytes.fromhex("f2 41 0f 59 c3")), 3)  # mulsd xmm0,xmm11

    def test_promoted_left_and_frame_right(self):
        for a, b, jump, observe in ((1.1, 0.125, "", False), (-0.0, 0.0, "", False),
                                     (math.nan, 0.25, "", False), (2.5, 0.75, "", True),
                                     (2.5, 0.75, "b .load", False)):
            body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #32", "mov x29, sp"]
            body += load(0, bits(b)) + ["str x0, [x29, #16]"] + load(24, bits(a))
            body += load(0, bits(7.5)) + load(19, bits(0.1))
            body += ["cmp x0, #0", jump, "mov x0, x24", ".load:", "ldr x1, [x29, #16]",
                     "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0"]
            if observe:
                body += ["mov x15, x1"]
            body += ["mov x1, x19", "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1",
                     "fmov x0, d0", "b.eq vc_trap", "fmov x13, d0", "fmov x14, d1"]
            result = ((7.5 if jump else a) - b) * 0.1
            expected = [(0, result), (1, 0.1), (13, result), (14, 0.1), (24, a)]
            if observe:
                expected += [(15, b)]
            for reg, value in expected:
                body += load(27, bits(value)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            body += ["add sp, sp, #32", "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(body))
            direct = bytes.fromhex("66 41 0f 28 c5 f2 0f 5c 45 10")
            self.assertEqual(direct in image, not observe)

    def test_interior_register_operands_and_overwrites(self):
        for rhs, observe in ((25, False), (24, False), (0, False), (25, True)):
            body = load(0, bits(1.0)) + load(1, bits(5.5)) + load(19, bits(0.1))
            body += load(24, bits(4.5)) + load(25, bits(0.3))
            body += ["fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0",
                     "mov x22, x0", "mov x0, x24", f"mov x1, x{rhs}",
                     "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0"]
            if observe:
                body += ["mov x15, x1"]
            body += ["mov x1, x19", "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1",
                     "fmov x0, d0", "mov x1, x0", "mov x0, x22", "fmov d0, x0",
                     "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0",
                     "fmov x13, d0", "fmov x14, d1"]
            product = (4.5 - (0.3 if rhs == 25 else 4.5)) * 0.1
            expected = [(0, 5.5-product), (1, product), (13, 5.5-product), (14, product), (22, 5.5)]
            if observe:
                expected += [(15, 0.3)]
            for reg, value in expected:
                body += load(27, bits(value)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(body))
            direct = bytes.fromhex("66 41 0f 28 c5 f2 41 0f 5c")
            self.assertEqual(direct in image, bool(rhs) and not observe)

    def test_promoted_binary_prefix_and_independent_entries(self):
        for lhs, rhs, jump in ((24, 25, ""), (3, 26, ""), (24, 27, ""),
                               (24, 25, "b .right"), (24, 0, "")):
            a, b, acc = 1.1, -3.25, 4.25
            pre = load(0, bits(2.0)) + load(lhs, bits(a)) + load(22, bits(acc))
            if rhs:
                pre += load(rhs, bits(b))
            product = (2.0 if jump else a) * (b if rhs else a)
            post = ["fmov x13, d0", "fmov x14, d1"]
            for dest, value in ((0, acc-product), (1, product), (13, acc-product),
                                (14, product), (lhs, a), (22, acc)):
                post += load(28, bits(value)) + [f"cmp x{dest}, x28", "b.ne vc_trap"]
            image = self.execute("\n".join(pre) + f"""
    {jump}
    mov x0, x{lhs}
.right:
    mov x1, x{rhs}
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    mov x1, x0
    mov x0, x22
    fmov d0, x0
    fmov d1, x1
    fsub d0, d0, d1
    fmov x0, d0
""" + "\n".join(post))
            if rhs in (25, 26):
                direct = "66 41 0f 28 c5 f2 41 0f 59 c6" if lhs == 24 else "66 0f 28 c2 f2 41 0f 59 c7"
                self.assertTrue(bytes.fromhex(direct) in image)
            # The prior result must reach XMM1 before replacing XMM0.
            self.assertTrue(bytes.fromhex("66 0f 28 c8 66 41 0f 28 c3") in image)

    def test_cached_right_copy_across_integer_staging(self):
        for midway, tail, live in (
                ("", "mov x1, x0", False), ("", "ldr x1, [x29]", False),
                ("mov x8, x1", "mov x1, x0", True),
                ("str x1, [x29]", "mov x1, x0", True),
                ("b .read", "mov x1, x0", True), ("", "mov x1, x1", True)):
            body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #16", "mov x29, sp"]
            body += load(0, bits(2.0)) + load(1, bits(3.0)) + load(12, bits(-1.5))
            body += ["str x12, [x29]", "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1",
                     "fmov x0, d0", "mov x1, x0", "mov x0, x12", "fmov d0, x0", "fmov d1, x1",
                     "fsub d0, d0, d1", "fmov x0, d0", "mov x8, x0", midway, tail,
                     ".read:", "fmov x13, d0", "fmov x14, d1", "ldr x9, [x29]"]
            value = 6.0 if midway == "b .read" or tail == "mov x1, x1" else (
                -1.5 if tail.startswith("ldr") else -7.5)
            for reg, expected in ((0, -7.5), (1, value), (13, -7.5), (14, 6.0),
                                  (8, 6.0 if midway.startswith("mov") else -7.5),
                                  (9, 6.0 if midway.startswith("str") else -1.5)):
                body += load(27, bits(expected)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            body += ["add sp, sp, #16", "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(body))
            copy = bytes.fromhex("f2 0f 59 c1 66 48 0f 7e c6 66 0f 28 c8")
            self.assertEqual(copy in image, live)

    def test_dead_rhs_keeps_the_left_nan_payload(self):
        for op in ("fadd", "fsub", "fmul", "fdiv"):
            for lhs, rhs in ((0x7ff8000000000031, 0xfff8000000000072),
                             (0xfff8000000000072, 0x7ff8000000000031)):
                body = load(0, rhs) + load(1, bits(1.0)) + load(12, lhs)
                body += ["fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0",
                         "mov x1, x0", "mov x0, x12", "fmov d0, x0", "fmov d1, x1",
                         f"{op} d0, d0, d1", "fmov x0, d0", "fmov d0, x0", "fmov d1, x1",
                         "cmp x0, x12", "b.ne vc_trap"]
                body += load(27, rhs) + ["cmp x1, x27", "b.ne vc_trap"]
                image = self.execute("\n".join(body))
                opcode = {"fadd": "58", "fsub": "5c", "fmul": "59", "fdiv": "5e"}[op]
                self.assertIn(bytes.fromhex(f"66 49 0f 6e c8 f2 0f {opcode} c8"), image)

    def test_finish_in_dead_rhs_preserves_order_and_live_bank(self):
        for lhs, store, read in (
                (12, "str x0, [x29, #200]", "ldr x15, [x29, #200]"),
                (24, "str x0, [x2]", "ldr x15, [x2]"),
                (12, "mov x27, x0", "mov x15, x27"),
                (24, "mov x20, x0", "mov x15, x20"),
                (12, "mov x25, x0", "mov x15, x25")):
            for a, b, replace in ((7.25, 1.5, True), (-0.0, 0.0, True),
                                  (math.nan, -1.0, True), (7.25, 1.5, False)):
                pre = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #224", "mov x29, sp", "mov x2, sp"]
                pre += load(0, bits(b)) + load(1, bits(2.0)) + load(lhs, bits(a))
                body = ["cmp x2, x29", "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1",
                        "fmov x0, d0", "mov x1, x0", f"mov x0, x{lhs}", "fmov d0, x0",
                        "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0", store, f"mov x0, x{lhs}"]
                if replace:
                    body += ["mov x1, x0", "fmov d0, x0", "fmov d1, x1"]
                body += [read, "b.ne vc_trap", "fmov x13, d0", "fmov x14, d1"]
                result = a - b * 2.0
                for reg, value in ((15, result), (0, a), (1, a if replace else b*2.0),
                                   (13, a if replace else result), (14, a if replace else b*2.0)):
                    body += load(28, bits(value)) + [f"cmp x{reg}, x28", "b.ne vc_trap"]
                image = self.execute("\n".join(pre + body + ["add sp, sp, #224", "ldp x29, x30, [sp], #16"]))
                move = "66 49 0f 6e c8" if lhs == 12 else "66 41 0f 28 cd"
                self.assertEqual(bytes.fromhex(move + " f2 0f 5c c8") in image, replace)

    def test_floating_bank_liveness_at_stack_reload(self):
        for suffix, d0, d1 in (("", 8.5, 6.0), ("fmov d0, x0", 8.5, 6.0),
                               ("fmov d0, x0\nfmov d1, x1", 8.5, 2.0),
                               ("b .read\nfmov d0, x0\nfmov d1, x1", 8.5, 6.0)):
            pre = load(0, bits(2.0)) + load(1, bits(3.0)) + load(12, bits(14.5))
            post = ["fmov x3, d0", "fmov x4, d1"]
            for dest, value in ((0, 8.5), (1, 2.0), (3, d0), (4, d1)):
                post += load(27, bits(value)) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
            body = "\n".join(pre) + f"""
    str x0, [sp, #-16]!
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    mov x1, x0
    mov x0, x12
    fmov d0, x0
    fmov d1, x1
    fsub d0, d0, d1
    fmov x0, d0
    ldr x1, [sp], #16
    {suffix}
.read:
""" + "\n".join(post)
            image = self.execute(body)
            # A popped X1 does not replace D1. A branch ends the proof.
            staged = bytes.fromhex("f2 0f 59 c1 66 0f 28 c8")
            direct = bytes.fromhex("f2 0f 59 c1 66 49 0f 6e c8 f2 0f 5c c8 66 48 0f 7e cb")
            self.assertEqual(staged in image, d1 == 6.0)
            self.assertEqual(direct in image, d1 == 2.0)
            d0_store = bytes.fromhex("f2 0f 5c c1 f2 41 0f 11 87")
            self.assertEqual(d0_store in image, not suffix.startswith("fmov d0"))
            d1_store = bytes.fromhex("f2 41 0f 11 8f 08 01 00 00 f2 0f 5c c1")
            self.assertEqual(d1_store in image, d1 == 6.0)

    def test_staged_pair_and_root_preserve_aliases_and_order(self):
        for jump, alias in (("", 12), ("b .inside", 12), ("", 24)):
            a, b, c = 3.125, 0.1, 0.75
            x = a*a if not jump else 8.0
            y = b*c
            partial = x-y
            left = partial if alias == 12 else b
            result = left-math.sqrt(partial)
            body = load(23, bits(a)) + load(24, bits(b)) + load(7, bits(c))
            body += load(0, bits(8.0)) + [jump, "mov x0, x23", "mov x1, x23",
                     "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0",
                     ".inside:", "mov x12, x0", "mov x0, x24", "mov x1, x7",
                     "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0",
                     "mov x1, x0", "mov x0, x12", "fmov d0, x0", "fmov d1, x1",
                     "fsub d0, d0, d1", "fmov x0, d0", "mov x8, x12", "mov x9, x1",
                     "mov x12, x0", "fmov d0, x0", "fsqrt d0, d0", "fmov x0, d0",
                     "mov x1, x0", f"mov x0, x{alias}", "fmov d0, x0", "fmov d1, x1",
                     "fsub d0, d0, d1", "fmov x0, d0", "fmov x13, d0", "fmov x14, d1"]
            for dest, value in ((0, result), (1, math.sqrt(partial)), (8, x), (9, y),
                                (12, partial), (13, result), (14, math.sqrt(partial))):
                body += load(28, bits(value)) + [f"cmp x{dest}, x28", "b.ne vc_trap"]
            image = self.execute("\n".join(body))
            self.assertIn(bytes.fromhex("66 41 0f 28 cd f2 0f 59 ce"), image)
            self.assertEqual(bytes.fromhex("f2 0f 51 c8") in image, alias == 12)

    def test_repeated_frame_load_for_root_and_binary(self):
        for temp, offset, jump in ((12, 0, False), (25, 0, False), (27, 8, False), (12, 0, True)):
            pre = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #16", "mov x29, sp"]
            pre += load(0, bits(2.0)) + ["str x0, [x29]"] + load(1, bits(9.0)) + ["str x1, [x29, #8]"]
            if jump:
                pre += [f"mov x{temp}, x1", "b .reload"]
            left = 9.0 if jump else 2.0
            right = 3.0 if offset else math.sqrt(2.0)
            post = ["fmov x13, d0", "fmov x14, d1"]
            for dest, value in ((0, left-right), (1, right), (13, left-right), (14, right), (temp, left)):
                post += load(28, bits(value)) + [f"cmp x{dest}, x28", "b.ne vc_trap"]
            post += ["add sp, sp, #16", "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(pre) + f"""
    ldr x0, [x29]
    mov x{temp}, x0
.reload:
    ldr x0, [x29, #{offset}]
    fmov d0, x0
    fsqrt d0, d0
    fmov x0, d0
    mov x1, x0
    mov x0, x{temp}
    fmov d0, x0
    fmov d1, x1
    fsub d0, d0, d1
    fmov x0, d0
""" + "\n".join(post))
            self.assertEqual(bytes.fromhex("f2 0f 10 45 00 f2 0f 51 c8") in image, offset == 0)

    def test_result_copy_needs_independent_overwrite(self):
        for jump, reload in (("", "mov x0, x22"), ("b .copy", "mov x0, x22"),
                             ("", "mov x0, x0"), ("", "b .read")):
            pre = load(0, bits(5.5)) + load(1, bits(3.0))
            pre += ["fmov d0, x1", "fmov d1, x0", jump, "fmov d0, x0", "fmov d1, x1",
                    "fsub d0, d0, d1", "fmov x0, d0", ".copy:", "mov x22, x0", reload,
                    ".read:", "fmov x3, d0", "fmov x4, d1"]
            result = 5.5 if jump else 2.5
            for dest, value in ((0, result), (22, result), (1, 3.0),
                                (3, 3.0 if jump else result), (4, 5.5 if jump else 3.0)):
                pre += load(27, bits(value)) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(pre))
            self.assertEqual(bytes.fromhex("f3 44 0f 7e d8") in image, reload == "mov x0, x22")

    def test_checked_division_forwards_result_and_keeps_cold_return(self):
        body = ["stp x29, x30, [sp, #-16]!", "mov x9, #0", "cmp x9, #1"] + load(0, bits(5.0))
        for divisor in (0.0, -0.0, 3.0):
            code = body + load(1, bits(divisor))
            code += ["fmov d0, x0", "fmov d1, x1", "lsl x2, x1, #1", "bl vc_nonzero2",
                     "fdiv d0, d0, d1", "fmov x0, d0", "mov x22, x0", "mov x0, x9",
                     "b.hs vc_trap", "cbnz x0, .again", "fmov x3, d0", "fmov x4, d1"]
            for dest, value in ((3, 5.0/3.0), (4, 3.0), (22, 5.0/3.0)):
                code += load(27, bits(value)) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
            code += load(5, bits(4.0)) + ["mov x9, #1", "fmov d0, x5", "cmp x9, #2", "ret", ".again:"]
            code += load(27, bits(4.0/3.0)) + ["cmp x22, x27", "b.ne vc_trap", "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(code), status=0 if divisor else 70)
            self.assertIn(bytes.fromhex("f2 41 0f 11 87 00 01 00 00 f3 44 0f 7e d8"), image)

    def test_checked_division_with_saved_row_pointer(self):
        for chain, live, entry in ((True, False, ""), (False, False, ""), (False, True, ""),
                                   (True, False, "b .denom"), (True, False, "b .num")):
            for d in (0.0, -0.0, 3.0, math.inf, 5e-324):
                code = ["stp x29, x30, [sp, #-16]!", "mov x2, #47", "mov x4, #86",
                        "mov x8, #0", "cmp x8, #1"] + load(26, bits(5.0))
                code += load(0, bits(d)) + load(1, bits(2.0)) + [entry]
                if chain:
                    code += ["fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1", "fmov x0, d0"]
                code += [".denom:", "mov x1, x0", ".num:", "mov x0, x26", "mov x4, x2",
                         "fmov d0, x0", "fmov d1, x1", "lsl x2, x1, #1", "bl vc_nonzero2",
                         "fdiv d0, d0, d1", "fmov x0, d0", "mov x2, x4", "mov x6, x0",
                         "mov x0, x26", "mov x3, x1"]
                if live:
                    code += ["fmov x14, d0", "fmov x15, d1"]
                code += ["fmov d0, x0", "fmov d1, x1", "b.hs vc_trap", "cbnz x8, .second"]
                denom = 2.0 if entry == "b .num" else d*2.0 if chain and not entry else d
                quotient = 5.0 / denom if denom else math.inf
                expected = [(6, bits(quotient)), (2, 47), (3, bits(denom)), (4, 47)]
                if live:
                    expected += [(14, bits(quotient)), (15, bits(denom))]
                for dest, value in expected:
                    code += load(27, value) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
                # X30 must point at the independent FDIV, skipping the check.
                code += ["mov x8, #1", "cmp x8, #2"] + load(5, bits(10.0)) + load(7, bits(4.0))
                code += ["fmov d0, x5", "fmov d1, x7", "ret", ".second:"]
                code += load(27, bits(2.5)) + ["cmp x6, x27", "b.ne vc_trap", "ldp x29, x30, [sp], #16"]
                image = self.execute("\n".join(code), status=0 if denom else 70)
                self.assertEqual(bytes.fromhex("f2 0f 5e e8") in image, not live)
                if chain:
                    forwarded = bytes.fromhex("66 48 0f 7e c6 48 89 f0 48 01 c0 0f 84")
                    self.assertIn(forwarded, image)

    def test_row_quotient_with_replaced_temporaries(self):
        # A returning zero handler must see both saved partial results,
        # the denominator, and the saved row. Test the cold entry too.
        for case in ("fast", "entry", "zero", "negative", "read", "store", "link", "jump", "alias", "rhs"):
            negative = case == "negative"
            x = -0.0 if negative else 0.0 if case == "zero" else 3.0
            y = 0.0 if case == "zero" else 4.0
            body = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #16", "mov x2, sp", "cmp x2, x2",
                    "mov x12, #59", "mov x25, #47", "mov x4, #11", "mov x1, #3"]
            body += load(7, bits(x)) + load(23, bits(y)) + load(26, bits(5.0)) + ["mov x9, #0"]
            body += load(0, bits(2.0)) + ["b .inner" if case == "entry" else "",
                     "mov x0, x7", ".inner:", "mov x1, x23" if negative else "mov x1, x7",
                     "fmov d0, x0", "fmov d1, x1",
                     "fmul d0, d0, d1", "fmov x0, d0", "mov x12, x0", "mov x0, x23",
                     "mov x1, x23", "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1",
                     "fmov x0, d0", "mov x1, x0", "mov x0, x12", "fmov d0, x0", "fmov d1, x1",
                     "fmul d0, d0, d1" if negative else "fadd d0, d0, d1",
                     "fmov x0, d0", "mov x25, x0", "mov x0, x25",
                     "fmov d0, x0", "fsqrt d0, d0", "fmov x0, d0", "mov x1, x0", "mov x0, x25",
                     "fmov d0, x0", "fmov d1, x1", "fadd d0, d0, d1" if negative else "fmul d0, d0, d1",
                     "fmov x0, d0",
                     "mov x1, x0", "mov x0, x25" if case == "alias" else "mov x0, x26",
                     "mov x4, x2", "fmov d0, x0", "fmov d1, x1", "lsl x2, x1, #1",
                     "bl .check", "fdiv d0, d0, d1", "fmov x0, d0",
                     "mov x2, x4", "mov x6, x0", "mov x0, x26"]
            if case == "read":
                body += ["mov x10, x12"]
            if case == "rhs":
                body += ["mov x10, x1"]
            if case == "store":
                body += ["str x25, [x2]"]
            if case == "link":
                body += ["mov x10, x30", "mov x11, x4"]
            body += ["mov x1, x23", "fmov d0, x0", "fmov d1, x1",
                     "b .skip" if case == "jump" else "", "mov x12, x0", "mov x25, x0",
                     ".skip:", "mov x4, x2", "bl .done", "b.ne vc_trap"]
            square = (2.0 if case == "entry" else x)*x + y*y
            denominator = -0.0 if negative else square * math.sqrt(square)
            expected = [(6, (square if case == "alias" else 5.0)/(denominator or 1.0))]
            if case == "read":
                expected += [(10, x*x)]
            if case == "rhs":
                expected += [(10, denominator)]
            if case == "store":
                body += ["ldr x10, [x2]"]
                expected += [(10, square)]
            if case == "jump":
                expected += [(12, x*x), (25, square)]
            if case == "link":
                body += ["cmp x11, x2", "b.ne vc_trap", "cbnz x9, .returned", "mov x9, #1",
                         "mov x30, x10", "cmp x2, x2", "ret", ".returned:"]
                expected = [(6, 5.0/y)]
            for dest, value in expected:
                body += load(27, bits(value)) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
            body += ["b .exit", ".check:", "cbz x2, .zero", "ret", ".done:", "ret",
                     ".zero:", "cmp x25, x7", "b.ne vc_trap", "cmp x12, x7", "b.ne vc_trap",
                     "cmp x1, x7", "b.ne vc_trap", "mov x11, sp", "cmp x4, x11", "b.ne vc_trap"]
            body += load(9, bits(1.0)) + ["fmov d1, x9", "ret", ".exit:", "add sp, sp, #16",
                                         "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(body))
            self.assertEqual(bytes.fromhex("66 48 0f 7e f3 66 48 0f 7e c0") in image,
                             case in ("fast", "entry", "zero", "negative", "link"), case)

    def test_compiled_fixed_rows_with_pointer_cleanup(self):
        source = """
fn adjust(mut a: u64[]) {
    for i in 0..4 {
        row = i * 3
        x = fromBits(a[row])
        y = fromBits(a[row+1])
        d = fromBits(a[row+2])
        for j in i+1..4 {
            other = j * 3
            dx = x - fromBits(a[other])
            dy = y - fromBits(a[other+1])
            f = d / (dx*dx + dy*dy)
            x = x - dx*f
            y = y - dy*f
        }
        a[row] = floatBits(x)
        a[row+1] = floatBits(y)
    }
}
fn main() {
    a = array(12)
    for k in 0..a.len { a[k] = floatBits(f64(k) - 2.25) }
    adjust(mut a)
    for word in a { print(word) }
}
"""
        linker = x86comparison_test.LINKER
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            runtime = folder / "runtime.s"
            runtime.write_bytes(subprocess.check_output(["sh", x86comparison_test.CORE / "runtime.sh"]))
            entry = folder / "rows.vel"
            raw, final = folder / "raw.s", folder / "final.s"
            for case, code in (("normal", source), ("short", source.replace("array(12)", "array(11)")),
                               ("zero", source.replace("f64(k)", "0.0"))):
                entry.write_text(code)
                raw.write_bytes(subprocess.check_output([linker.parent / "vela-core", "--native", entry]))
                final.write_bytes(subprocess.check_output([linker.parent / "vela-optimize", raw]))
                self.assertIn(".Lfixed", final.read_text())
                self.assertIn("mov x2, #0\nmov x4, #0", final.read_text())
                results = []
                for listing in (raw, final):
                    exe = folder / (case + listing.stem)
                    subprocess.run([linker, listing, "-o", exe, "--kernel", runtime], check=True, timeout=30)
                    exe.chmod(0o700)
                    run = subprocess.run([exe], capture_output=True, timeout=5)
                    self.assertEqual(run.returncode == 0, case == "normal", run.stderr)
                    results.append((run.returncode, run.stdout, run.stderr))
                self.assertEqual(*results)
                # Packed subtraction must survive the actual compiler
                # and optimizer, including the row-pointer cleanup.
                packed = rb"\x66[\x40-\x45]?\x0f\x5c"
                self.assertTrue(re.search(packed, exe.read_bytes()), case)

    def test_counted_fixed_rows_restore_preceding_trip_on_error(self):
        for case in ("once", "repeat", "late_zero", "long_zero", "read_count", "different_target"):
            trips = 1 if case == "once" else 3
            if case == "long_zero":
                trips = 70
            start = 2 if case in ("late_zero", "long_zero") else 5
            code = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #48", "mov x19, sp"]
            for i, value in enumerate((start, 9.0, 1.0, 2.0), 1):
                code += load(0, bits(value)) + [f"str x0, [x19, #{8*i}]"]
            code += load(26, bits(8.0))
            code += [f"mov x3, #{trips}", "mov x6, #7", "mov x20, #9", "mov x27, #11",
                     "cmp x19, x19", ".again:", "mov x2, x19", ".Lfixed83:"]
            if case == "read_count":
                code += ["mov x13, x3"]
            for reg, off in ((7, 8), (8, 16)):
                code += [f"ldr x0, [x2, #{off}]", f"ldr x1, [x2, #{off+16}]", "fmov d0, x0",
                         "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0", f"mov x{reg}, x0",
                         f"str x0, [x2, #{off}]"]
            target = ".again" if case == "different_target" else ".Lfixed83"
            code += ["mov x1, x7", "mov x0, x26", "mov x4, x2", "fmov d0, x0", "fmov d1, x1",
                     "lsl x2, x1, #1", "bl .check", "fdiv d0, d0, d1", "fmov x0, d0",
                     "mov x2, x4", "mov x6, x0", "mov x20, x0", "mov x27, x0",
                     "sub x3, x3, #1", f"cbnz x3, {target}", "mov x2, #0", "mov x4, #0",
                     "b .done", ".check:", "cbz x2, .zero", "ret", ".zero:", "b.ne vc_trap",
                     f"cmp x3, #{trips-1}", "b.ne vc_trap", "cmp x4, x19", "b.ne vc_trap"]
            # The second check must see the preceding quotient in an
            # XMM home, a general register and a banked register.
            for r in (6, 20, 27):
                code += [f"cmp x{r}, x26", "b.ne vc_trap"]
            code += ["fmov d1, x26", "ret", ".done:", "b.ne vc_trap", "cbnz x3, vc_trap",
                     "cbnz x2, vc_trap", "cbnz x4, vc_trap", "ldr x9, [x19, #8]",
                     "ldr x10, [x19, #16]"]
            if case == "read_count":
                code += ["cmp x13, #1", "b.ne vc_trap"]
            for reg, value in ((6, 8.0/(start-trips)), (9, start-trips), (10, 9.0-2*trips)):
                code += load(28, bits(value)) + [f"cmp x{reg}, x28", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #48", "ldp x29, x30, [sp], #16"]))
            self.assertEqual(bytes.fromhex("49 ff 4f 18 0f 85") in image,
                             case in ("once", "repeat", "late_zero", "long_zero"), case)

    def test_fixed_rows_vex_operands_and_runtime_fallback(self):
        subtract = ["fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1", "fmov x0, d0"]
        first = 0x7ff8000000000031
        words = (first, bits(-0.0), 0xfff8000000000062, bits(0.0), bits(0.125), bits(-0.125))
        code = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #64", "mov x19, sp"]
        for i, word in enumerate(words, 1):
            code += load(0, word) + [f"str x0, [x19, #{8*i}]"]
        code += load(26, bits(2.0)) + ["mov x3, #64", "cmp x19, x19", "mov x2, x19", ".Lfixed93:",
                                     "ldr x0, [x2, #8]", "mov x7, x0", "ldr x0, [x2, #16]", "mov x8, x0"]
        # Keep each left operand live. Cover packed subtraction, a folded
        # scalar load and a divisor in XMM15 requiring a three-byte VEX.
        for reg, off in ((7, 24), (8, 32)):
            code += [f"mov x0, x{reg}", f"ldr x1, [x2, #{off}]"] + subtract + [f"mov x{reg+2}, x0"]
        code += ["ldr x0, [x2, #40]", "mov x11, x0", "ldr x1, [x2, #48]"] + subtract
        code += ["mov x1, x11", "fmov d0, x0", "fmov d1, x1", "fmul d0, d0, d1",
                 "fmov x0, d0", "mov x6, x0"]
        code += ["mov x1, x26", "mov x4, x2", "fmov d0, x0", "fmov d1, x1", "lsl x2, x1, #1",
                 "bl .check", "fdiv d0, d0, d1", "fmov x0, d0", "mov x2, x4", "sub x3, x3, #1",
                 "cbnz x3, .Lfixed93", "b .done", ".check:", "cbz x2, vc_trap", "ret",
                 ".done:", "b.ne vc_trap", "cbnz x3, vc_trap"]
        for reg, expected in ((7, first), (8, bits(-0.0)), (9, first), (10, bits(-0.0)),
                              (11, bits(0.125)), (6, bits(0.03125)), (0, bits(0.015625)), (26, bits(2.0))):
            code += load(27, expected) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
        image = self.execute("\n".join(code + ["add sp, sp, #64", "ldp x29, x30, [sp], #16"]))
        gate = image.index(bytes.fromhex("49 83 7f 18 40 0f 82"))
        start = gate + 11
        fallback = start + int.from_bytes(image[start-4:start], "little")
        fast = image[start:fallback]
        self.assertRegex(fast, rb"\xc5.\x5c[\x40-\x7f]\x18")
        self.assertRegex(fast, rb"\xc5.\x5c[\x40-\x7f]\x30")
        self.assertRegex(fast, rb"\xc4..\x5e[\xc0-\xff]")
        # Mark the AVX entry with exit(42). Force each feature test to
        # fail and execute the unmodified SSE2 arithmetic and assertions.
        entry = fast.index(bytes.fromhex("4c 89 d3"))
        mark = bytes.fromhex("bf 2a 00 00 00 b8 3c 00 00 00 0f 05")
        marked = fast[:entry] + mark + fast[entry+len(mark):]
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "dispatch"
            for before, after in (("81 e1 00 00 00 18", "81 e1 00 00 00 10"),
                                  ("83 e0 06 83 f8 06", "83 e0 02 83 f8 06"),
                                  ("f7 c3 20 00 00 00", "f7 c3 00 00 00 00")):
                self.assertEqual(marked.count(bytes.fromhex(before)), 1)
                masked = marked.replace(bytes.fromhex(before), bytes.fromhex(after))
                exe.write_bytes(image[:start] + masked + image[fallback:])
                exe.chmod(0o700)
                self.assertEqual(subprocess.run([exe], timeout=5).returncode, 0)
            exe.write_bytes(image[:start] + marked + image[fallback:])
            avx2 = "avx2" in Path("/proc/cpuinfo").read_text().split()
            self.assertEqual(subprocess.run([exe], timeout=5).returncode, 42 if avx2 else 0)

    def test_fixed_rows_broadcast_and_high_divisor(self):
        nan = 0x7ff8000000000031
        for high, root in ((bits(-0.0), bits(1.0)), (bits(0.0), bits(1.0)),
                           (1, bits(math.inf)), (nan, nan), (bits(4.0), bits(0.5))):
            low = bits(2.0) if root == bits(1.0) else bits(0.0)
            code = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #32", "mov x19, sp"]
            for i, word in enumerate((low, high, bits(1.0)), 1):
                code += load(0, word) + [f"str x0, [x19, #{8*i}]"]
            code += load(26, bits(1.0)) + ["mov x3, #64", "mov x2, x19", ".Lfixed83:",
                                          "ldr x0, [x2, #24]", "mov x12, x0"]
            for reg, off in ((7, 8), (8, 16)):
                code += [f"ldr x0, [x2, #{off}]", "mov x1, x12", "fmov d0, x0", "fmov d1, x1",
                         "fmul d0, d0, d1", "fmov x0, d0", f"mov x{reg}, x0"]
            # Only the high lane supplies the checked denominator. A returning
            # check substitutes 1 for either zero and leaves all other bits.
            code += ["mov x1, x8", "mov x0, x26", "mov x4, x2", "fmov d0, x0", "fmov d1, x1",
                     "lsl x2, x1, #1", "bl .check", "fdiv d0, d0, d1", "fmov x0, d0", "mov x2, x4",
                     "fmov d0, x0", "fsqrt d0, d0", "fmov x0, d0", "mov x6, x0", "sub x3, x3, #1",
                     "cbnz x3, .Lfixed83", "b .done", ".check:", "cbz x2, .zero", "ret",
                     ".zero:", "fmov d1, x26", "ret", ".done:", "cbnz x3, vc_trap"]
            for reg, expected in ((7, low), (8, high), (0, root)):
                code += load(27, expected) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #32", "ldp x29, x30, [sp], #16"]))
            self.assertRegex(image, rb"\xc5[\xfb\x7b]\x12.\x18")  # VMOVDDUP
            self.assertRegex(image, rb"\xc5.\x51[\xc0-\xff]")  # VSQRTSD

    def test_paired_roots_restore_the_first_check_on_either_zero(self):
        source = """
fn scatter(mut a: u64[], steps: u64) {
    rate = 0.125
    for step in 0..steps {
        for row in 0..4 {
            i = row*7
            x = fromBits(a[i])
            y = fromBits(a[i+1])
            z = fromBits(a[i+2])
            u = fromBits(a[i+3])
            v = fromBits(a[i+4])
            w = fromBits(a[i+5])
            m = fromBits(a[i+6])
            for next in row+1..4 {
                j = next*7
                dx = x - fromBits(a[j])
                dy = y - fromBits(a[j+1])
                dz = z - fromBits(a[j+2])
                length = dx*dx + dy*dy + dz*dz
                q = rate / (length * sqrt(length))
                n = fromBits(a[j+6])
                u = u - dx*n*q
                v = v - dy*n*q
                w = w - dz*n*q
                a[j+3] = floatBits(fromBits(a[j+3]) + dx*m*q)
                a[j+4] = floatBits(fromBits(a[j+4]) + dy*m*q)
                a[j+5] = floatBits(fromBits(a[j+5]) + dz*m*q)
            }
            a[i+3] = floatBits(u)
            a[i+4] = floatBits(v)
            a[i+5] = floatBits(w)
            a[i] = floatBits(x + rate*u)
            a[i+1] = floatBits(y + rate*v)
            a[i+2] = floatBits(z + rate*w)
        }
    }
}
fn main() {
    a = array(28)
    for i in 0..a.len { a[i] = floatBits(f64(i) * 0.25 - 2.0) }
    scatter(mut a, 65)
    for word in a { print(word) }
}
"""
        linker = x86comparison_test.LINKER
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            runtime = folder / "runtime.s"
            runtime.write_bytes(subprocess.check_output(["sh", x86comparison_test.CORE / "runtime.sh"]))
            entry = folder / "scatter.vel"
            raw, final = folder / "raw.s", folder / "final.s"
            for case in ("normal", "nan", "first", "second", "third", "both", "later", "underflow",
                         "dependent", "overlap", "live", "shuffle", "unaligned", "edge", "tail", "five"):
                # With zero weights, selected rows coincide after the first
                # iteration. A later collision needs forwarded registers.
                changed = ""
                if case == "nan":
                    changed = "a[14] = 0x7ff0000000000032\n    a[15] = 0xfff8000000000033"
                elif case in ("first", "second", "third", "both", "later", "underflow"):
                    changed = ("for i in 0..a.len { a[i] = 0 }\n    a[7] = floatBits(1.0)"
                               "\n    a[14] = floatBits(2.0)\n    a[21] = floatBits(8.0)")
                    if case in ("first", "both"):
                        changed += "\n    a[10] = floatBits(-8.0)"
                    if case in ("second", "both"):
                        changed += "\n    a[17] = floatBits(-16.0)"
                    if case == "third":
                        changed += "\n    a[24] = floatBits(-64.0)"
                    if case == "later":
                        changed += "\n    a[17] = floatBits(-8.0)"
                    if case == "underflow":
                        changed += "\n    a[14] = floatBits(1e-106)"
                trial = source
                if case == "unaligned":
                    # The first triple starts one word into the buffer.
                    trial = trial.replace("array(28)", "array(29)")
                if case == "five":
                    # Ten divisions exercise five pairs and high registers.
                    trial = trial.replace("..4 {", "..5 {").replace("array(28)", "array(35)")
                if case in ("edge", "tail"):
                    # Zero weights. A later pair collides only after many
                    # good iterations, including on the very last trip.
                    trial = trial.replace("65)", "64)")
                    start = 62 if case == "edge" else 63
                    changed = ("for i in 0..a.len { a[i] = 0 }\n    a[7] = floatBits(256.0)"
                               "\n    a[14] = floatBits(128.0)\n    a[21] = floatBits("
                               + str(128+start) + ".0)\n    a[24] = floatBits(-8.0)")
                entry.write_text(trial.replace("    scatter(mut a,", "    " + changed + "\n    scatter(mut a,"))
                raw.write_bytes(subprocess.check_output([linker.parent / "vela-core", "--native", entry]))
                listing = subprocess.check_output([linker.parent / "vela-optimize", raw]).decode()
                self.assertIn(".Lfixed", listing)
                # Force a store to a later input, keep the second ratio's
                # divisor alive, or require XMM0 to read a high lane. Each
                # change blocks lifting. A one-word shift remains eligible.
                if case in ("dependent", "overlap", "live", "shuffle", "unaligned"):
                    start, fixed = listing.split(".Lfixed", 1)
                    body, end = fixed.split("cbnz x3, .Lfixed", 1)
                    if case == "unaligned":
                        body = re.sub(r"\[x2, #(\d+)\]", lambda m: f"[x2, #{int(m[1])+8}]", body)
                    elif case == "dependent":
                        # The second norm uses the first updated triple.
                        for off in (112, 120, 128):
                            body = body.replace(f"ldr x1, [x2, #{off}]", f"ldr x1, [x2, #{off-32}]", 1)
                    elif case == "overlap":
                        body = body.replace("mov x2, x4\n", "mov x2, x4\nstr x0, [x2, #128]\n"
                                           "str x0, [x2, #184]\n")
                    elif case == "live":
                        body = body.replace("mov x2, x4\n", "mov x2, x4\nstr x1, [x2, #48]\n")
                    else:
                        body = body.replace("mov x6, x0\n", "mov x6, x0\nmov x0, x7\nmov x1, x8\n"
                                           "fmov d0, x0\nfmov d1, x1\nfadd d0, d0, d1\nfmov x0, d0\n")
                    listing = start + ".Lfixed" + body + "cbnz x3, .Lfixed" + end
                # The check returns after substituting 1.0 on zero. This also
                # verifies continuation through the rest of the original walk.
                listing = listing.replace("bl vc_nonzero2", "bl .recover")
                listing += ("\n.text\n.recover:\ncbz x2, .zero\nret\n.zero:\nmovz x2, #0x3ff0, lsl #48"
                            "\nfmov d1, x2\nmov x2, #0\nret\n")
                results = []
                for text in (listing.replace(".Lfixed", ".ordinary"), listing):
                    exe = folder / (case + str(len(results)))
                    final.write_text(text)
                    subprocess.run([linker, final, "-o", exe, "--kernel", runtime], check=True, timeout=30)
                    exe.chmod(0o700)
                    results.append(subprocess.check_output([exe], timeout=5))
                self.assertEqual(*results, case)
                image = exe.read_bytes()
                packed = bytes.fromhex("62 f2 fe 08 27 c8 c5 f8 98 c9")
                self.assertIn(bytes.fromhex("81 e3 00 00 01 80"), image, case)
                expected = case not in ("overlap", "live", "shuffle")
                self.assertEqual(packed in image, expected, case)
                triples = bytes.fromhex("b8 07 00 00 00 c5 f8 92 d0")  # kmovw k2,eax
                self.assertEqual(triples in image, expected, case)
                # VPSLLQ and VPTESTNMQ cover all four signs and zero divisors.
                wide = bytes.fromhex("c5 fd 73 f1 01 62 f2 fe 28 27 c8")
                groups = 2 if case == "five" else 1
                if not expected or case == "dependent":
                    groups = 0
                self.assertEqual(image.count(wide), groups, case)
                if case == "five":
                    # Force the CPU feature and OS state probes to fail.
                    for guard, reject in (("81 e3 00 00 01 80", "81 e3 00 00 01 00"),
                                          ("41 81 e3 e0 00 00 00", "41 81 e3 60 00 00 00")):
                        self.assertIn(bytes.fromhex(guard), image)
                        exe.write_bytes(image.replace(bytes.fromhex(guard), bytes.fromhex(reject)))
                        self.assertEqual(subprocess.check_output([exe], timeout=5), results[0])

    def test_retained_rows_publish_before_a_returning_check(self):
        for case in ("all", "partial", "late_zero", "short", "one", "live", "nan", "negative"):
            trips = 63 if case == "short" else 64
            start = 4 if case == "late_zero" else 137
            updates = 1 if case == "one" else 2
            code = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #48", "mov x19, sp"]
            high = 0xfff8000000000031 if case == "nan" else bits(-0.0 if case == "negative" else 16.0)
            factor = 0.0 if case == "negative" else 2.0
            for i, word in enumerate((bits(start), high, bits(1.0), bits(factor), bits(3.0)), 1):
                code += load(0, word) + [f"str x0, [x19, #{8*i}]"]
            code += load(26, bits(1.0)) + [f"mov x3, #{trips}", "cmp x19, x19", "mov x2, x19",
                                          ".Lfixed93:", "ldr x0, [x2, #24]", "mov x7, x0",
                                          "ldr x0, [x2, #32]", "mov x8, x0"]
            for _ in range(updates):
                for reg, off in ((7, 8), (8, 16)):
                    code += [f"ldr x0, [x2, #{off}]"]
                    if case == "live":
                        code += [f"mov x{reg+6}, x0"]
                    code += [f"mov x1, x{reg}", "fmov d0, x0", "fmov d1, x1", "fsub d0, d0, d1",
                             "fmov x0, d0", f"str x0, [x2, #{off}]"]
            # [40] is retained and [24] stays in memory. The first add
            # must still load its folded RHS before updating [40]. The
            # second add can read the retained RHS without a reload.
            add = ["fmov d0, x0", "fmov d1, x1", "fadd d0, d0, d1", "fmov x0, d0"]
            code += ["ldr x0, [x2, #40]", "ldr x1, [x2, #24]"] + add + ["str x0, [x2, #40]"]
            code += ["mov x0, x26", "ldr x1, [x2, #40]"] + add + ["mov x20, x0"]
            if case == "partial":
                code += ["ldr x13, [x2, #16]"]
            code += ["ldr x0, [x2, #8]", "mov x9, x0", "ldr x0, [x2, #16]", "mov x10, x0"]
            for r in (9, 10):
                code += [f"mov x0, x{r}", f"mov x1, x{r-2}", "fmov d0, x0", "fmov d1, x1",
                         "fmul d0, d0, d1", "fmov x0, d0", f"mov x{r+2}, x0"]
            code += ["mov x1, x9", "mov x0, x26", "mov x4, x2", "fmov d0, x0", "fmov d1, x1",
                     "lsl x2, x1, #1", "bl .check", "fdiv d0, d0, d1", "fmov x0, d0",
                     "mov x2, x4", "sub x3, x3, #1", "cbnz x3, .Lfixed93", "b .done",
                     ".check:", "cbz x2, .zero", "ret", ".zero:", "b.ne vc_trap",
                     "cmp x3, #63", "b.ne vc_trap", "ldr x16, [x19, #8]", "cbnz x16, vc_trap",
                     "ldr x16, [x19, #16]"]
            code += load(17, bits(8.0)) + ["cmp x16, x17", "b.ne vc_trap", "fmov d1, x26",
                                          "ret", ".done:", "b.ne vc_trap", "cbnz x3, vc_trap",
                                          "ldr x16, [x19, #8]", "ldr x17, [x19, #16]"]
            low = start - trips*updates
            if case not in ("nan", "negative"):
                high = bits(16.0 - 2*trips*updates)
            code += ["ldr x18, [x19, #40]"]
            expected = [(16, bits(low)), (17, high), (9, bits(low)), (10, high), (0, bits(1.0/low)),
                        (26, bits(1.0)), (18, bits(3.0+trips)), (20, bits(4.0+trips))]
            if case == "live":
                expected += [(13, bits(low+1)), (14, bits(18.0 - 2*trips*updates))]
            for reg, word in expected:
                code += load(27, word) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            image = self.execute("\n".join(code + ["add sp, sp, #48", "ldp x29, x30, [sp], #16"]))
            probe = bytes.fromhex("81 e3 00 00 01 80 81 fb 00 00 01 80")
            self.assertEqual(probe in image, case not in ("partial", "one", "live"), case)
            if case in ("all", "short"):
                self.retained_dispatch(image, trips)

    def retained_dispatch(self, image, trips):
        entry = image.index(bytes.fromhex("62 e1 fd 08 10 87 08 00 00 00"))
        # Mark the first high-register preload. Force each feature check
        # to fail and run all the unchanged arithmetic/exit assertions.
        mark = bytes.fromhex("bf 2a 00 00 00 b8 3c 00 00 00 0f 05")
        flagged = image[:entry] + mark + image[entry+len(mark):]
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "dispatch"
            for before, after in (("81 e3 00 00 01 80", "81 e3 00 00 00 80"),
                                  ("81 e3 00 00 01 80", "81 e3 00 00 01 00"),
                                  ("41 81 e3 e0 00 00 00", "41 81 e3 60 00 00 00")):
                self.assertEqual(flagged.count(bytes.fromhex(before)), 1)
                exe.write_bytes(flagged.replace(bytes.fromhex(before), bytes.fromhex(after)))
                exe.chmod(0o700)
                self.assertEqual(subprocess.run([exe], timeout=5).returncode, 0)
            exe.write_bytes(flagged)
            flags = Path("/proc/cpuinfo").read_text().split()
            active = trips >= 64 and all(f in flags for f in ("avx2", "avx512f", "avx512vl"))
            self.assertEqual(subprocess.run([exe], timeout=5).returncode, 42 if active else 0)

    def test_fixed_rows_pack_independent_values_and_preserve_checked_state(self):
        for case in ("direct", "zero", "negative", "nan", "entry", "overlap", "pressure",
                     "unknown", "changed_check", "input_written"):
            divisor = {"zero": 0.0, "negative": -0.0}.get(case, 2.0)
            a, b = 8.0, -0.0
            x, y = 2.0, 0.0
            if case == "nan":
                a, x = [struct.unpack("<d", struct.pack("<Q", n))[0]
                        for n in (0x7ff8000000000031, 0xfff8000000000062)]
            dest = 32 if case == "overlap" else 40
            code = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #80", "mov x19, sp"]
            for i, value in ((1, a), (2, b), (3, x), (4, y), (7, divisor)):
                code += load(0, bits(value)) + [f"str x0, [x19, #{8*i}]"]
            code += load(26, bits(5.0)) + load(7, bits(2.5)) + load(8, bits(3.0))
            code += ["mov x3, #27", "cmp x19, x19"]
            if case == "entry":
                code += ["mov x2, x19", "b .inner"]
                a, b = 2.5, 3.0
            code += ["mov x2, x19", ".Lfixed57:", "ldr x0, [x2, #8]", "mov x7, x0",
                     "ldr x0, [x2, #16]", "mov x8, x0", ".inner:"]
            for reg, src, dst in ((7, 24, dest), (8, 32, dest+8)):
                code += [f"mov x0, x{reg}", f"ldr x1, [x2, #{src}]", "fmov d0, x0", "fmov d1, x1",
                         "fsub d0, d0, d1", "fmov x0, d0", f"mov x{reg}, x0", f"str x0, [x2, #{dst}]"]
            if case == "pressure":
                code += [f"ldr x{r}, [x2, #16]" for r in range(9, 26) if r != 19]
            if case == "unknown":
                code += ["mov x17, #42"]
            code += ["ldr x1, [x2, #40]" if case == "overlap" else "ldr x1, [x2, #56]",
                     "mov x0, x26", "mov x4, x2", "fmov d0, x0", "fmov d1, x1",
                     "lsl x2, x1, #1", "bl .check", "fdiv d0, d0, d1", "fmov x0, d0",
                     "mov x2, x4", "mov x6, x0"]
            if case == "input_written":
                code += ["mov x26, x0"]
            code += ["b .done", ".check:", "cbz x2, .zero"]
            if case == "changed_check":
                code += ["mov x3, #91"]
            code += ["ret", ".zero:", "cmp x4, x19", "b.ne vc_trap", "fmov x9, d1",
                     "cmp x9, x1", "b.ne vc_trap"]
            code += load(9, bits(1.0)) + ["fmov d1, x9", "ret", ".done:", "b.ne vc_trap",
                     "cmp x2, x19", "b.ne vc_trap", "cmp x4, x19", "b.ne vc_trap",
                     f"ldr x9, [x2, #{dest}]", f"ldr x10, [x2, #{dest+8}]", "fmov x11, d0"]
            low, other = a-x, b-(a-x if case == "overlap" else y)
            quotient = 5.0/(other if case == "overlap" else divisor or 1.0)
            for reg, value in ((7, low), (8, other), (9, low), (10, other), (6, quotient), (11, quotient)):
                code += load(27, bits(value)) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
            code += [f"cmp x3, #{91 if case == 'changed_check' else 27}", "b.ne vc_trap",
                     "add sp, sp, #80", "ldp x29, x30, [sp], #16"]
            image = self.execute("\n".join(code))
            packed = bytes.fromhex("66 0f 5c") in image or bytes.fromhex("66 44 0f 5c") in image
            self.assertEqual(packed, case in ("direct", "zero", "negative", "nan", "entry"), case)

    def test_row_divide_can_reuse_a_promoted_input_or_pointer_save(self):
        for lhs, dst in ((4, 4), (4, 23), (25, 4), (25, 25), (25, 6)):
            code = ["stp x29, x30, [sp, #-16]!", "mov x2, #8"] + load(lhs, bits(13.0))
            code += load(0, bits(-2.0)) + ["mov x1, x0", f"mov x0, x{lhs}", "mov x4, x2",
                    "fmov d0, x0", "fmov d1, x1", "lsl x2, x1, #1", "bl vc_nonzero2",
                    "fdiv d0, d0, d1", "fmov x0, d0", "mov x2, x4", f"mov x{dst}, x0",
                    "mov x0, x2", "fmov d0, x0", "fmov d1, x1"]
            code += load(27, bits(-6.5)) + [f"cmp x{dst}, x27", "b.ne vc_trap", "cmp x2, #8", "b.ne vc_trap"]
            if dst != 4:
                code += ["cmp x4, #8", "b.ne vc_trap"]
            self.execute("\n".join(code + ["ldp x29, x30, [sp], #16"]))

    def test_checked_division_guards_and_return_address(self):
        guard = bytes.fromhex("48 89 f7 48 01 ff 0f 84")  # double the bits, branch on zero
        divide = """
    fmov d0, x0
    fmov d1, x1
    lsl x2, x1, #1
    bl vc_nonzero2
    fdiv d0, d0, d1
    fmov x0, d0
"""
        for value in (0.0, -0.0):
            body = "\n".join(load(0, bits(5.0)) + load(1, bits(value))) + divide
            self.assertTrue(guard in self.execute(body, status=70))
        custom = (b"vc_nonzero2:\n    cbz x2, vc_trap\n    ret",
                  b"vc_nonzero2:\n    mov x0, #42\n    b .Kexit")
        for divisor in (3.0, -7.0, 5e-324, float("inf"), float("nan")):
            pre = ["stp x29, x30, [sp, #-16]!", "mov x9, #0", "cmp x9, #1"]
            pre += load(0, bits(5.0)) + load(1, bits(divisor))
            post = ["cbnz x9, .again", "b.hs vc_trap", "b.pl vc_trap", "fmov x3, d0", "fmov x4, d1"]
            for dest, expected in ((0, bits(5.0/divisor)), (1, bits(divisor)), (2, bits(divisor) << 1),
                                   (3, bits(5.0/divisor)), (4, bits(divisor))):
                post += load(27, expected & MASK) + [f"cmp x{dest}, x27", "b.ne vc_trap"]
            # RET must run the division again with these fresh D registers.
            post += ["mov x9, #1"] + load(5, bits(42.0)) + load(6, bits(2.0))
            post += ["fmov d0, x5", "fmov d1, x6", "ret", ".again:"]
            post += load(27, bits(21.0)) + ["cmp x0, x27", "b.ne vc_trap", "ldp x29, x30, [sp], #16"]
            body = "\n".join(pre) + divide + "\n".join(post)
            self.assertTrue(guard in self.execute(body))
        self.assertFalse(guard in self.execute(body, status=42, replace=custom))

    def test_checked_stack_operand_and_alternate_entries(self):
        for op, result in (("fadd", 7.5), ("fsub", 2.5), ("fmul", 12.5), ("fdiv", 2.0)):
            for entry in ("", "b .read", "b .pop", "b .binary", "outside"):
                pre = ["stp x29, x30, [sp, #-16]!", "sub sp, sp, #64", "mov x29, sp",
                       "add x19, x29, #16", "mov x2, #2", "stur x2, [x19, #-8]"]
                pre += load(3, bits(5.0)) + load(4, bits(2.5)) + ["str x4, [x19, #8]", "mov x0, x3"]
                index = "mov x1, x21"
                if op in ("fsub", "fdiv"):
                    pre += [f"mov x21, #{1 if entry == 'outside' else 0}"]
                    index = "mov x0, x21\n    add x0, x0, #1\n    mov x1, x0"
                else:
                    pre += [f"mov x21, #{2 if entry == 'outside' else 1}"]
                if entry.startswith("b "):
                    pre += ["cmp x21, x2", "mov x1, x4"]
                    if entry != "b .binary":
                        pre += ["str x0, [sp, #-16]!", "add x0, x19, #8"]
                    pre += [entry]
                post = ["b.hs vc_trap", "b.pl vc_trap", "mov x5, sp", "cmp x5, x29", "b.ne vc_trap",
                        "fmov x6, d0", "fmov x7, d1", "cmp x7, x4", "b.ne vc_trap",
                        "cmp x1, x4", "b.ne vc_trap", "cmp x2, #2", "b.ne vc_trap"]
                post += load(27, bits(result)) + ["cmp x0, x27", "b.ne vc_trap", "cmp x6, x27", "b.ne vc_trap"]
                if entry != "b .binary":
                    post += ["ldur x5, [sp, #-16]", "cmp x5, x3", "b.ne vc_trap"]
                post += ["add sp, sp, #64", "ldp x29, x30, [sp], #16", "ret"]
                if op == "fsub":
                    post = ["str x0, [x29, #56]", "ldr x0, [x29, #56]"] + post
                body = "\n".join(pre) + f"""
    str x0, [sp, #-16]!
    {index}
    mov x0, x19
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .outside
    add x0, x0, x1, lsl #3
.read:
    ldr x0, [x0]
    mov x1, x0
.pop:
    ldr x0, [sp], #16
.binary:
    fmov d0, x0
    fmov d1, x1
    {op} d0, d0, d1
    fmov x0, d0
""" + "\n".join(post) + """
.outside:
    b.ne vc_trap
    cmp x0, x19
    b.ne vc_trap
    cmp x1, #2
    b.ne vc_trap
    cmp x2, #2
    b.ne vc_trap
    ldr x5, [sp], #16
    cmp x5, x3
    b.ne vc_trap
    mov x5, sp
    cmp x5, x29
    b.ne vc_trap
    mov x0, #42
    b .Kexit
"""
                image = self.execute(body, status=42 if entry == "outside" else 0)
                self.assertTrue(bytes.fromhex("f2 0f 10 0c f3 4d 8d 76 10") in image)
                self.assertEqual(bytes.fromhex("f2 0f 11 45 38") in image, op == "fsub")

    def test_alternate_entry_and_fallback(self):
        self.assertIn(CACHE, self.recurrence(19, MASK, 7, .125, .375, 255, alternate=True))
        for extra in ("mov x4, x26", "mov x19, x19", "cbnz x26, .skip\n.skip:"):
            self.assertNotIn(CACHE, self.recurrence(19, MASK, 9, .125, .25, 255, extra))


if __name__ == "__main__":
    unittest.main()
