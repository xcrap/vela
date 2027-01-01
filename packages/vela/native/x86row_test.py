"""Native register loops preserve wrapping arithmetic, joins and alternate entries."""
import platform
import unittest

import x86comparison_test

BACKEDGE = bytes.fromhex("49 83 ea 01 0f 85")  # sub r10,1 then jnz
MASK = (1 << 64) - 1


def load(reg, value):
    lines = [f"movz x{reg}, #{value & 65535}"]
    for shift in (16, 32, 48):
        part = (value >> shift) & 65535
        if part:
            lines.append(f"movk x{reg}, #{part}, lsl #{shift}")
    return lines


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class Rows(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def test_strided_wrap_and_reflect(self):
        points = [(2, -3), (0, 0), (9, 2), (MASK, 2), (1 << 63, 0), (3, 1 << 63),
                  (11, 0), (10, 0), (1 << 32, -32769), (0, -1), (12, -42)]
        lines = ["sub sp, sp, #256", "mov x2, sp", f"mov x3, #{len(points)}"]
        expected = []
        for i, (x, v) in enumerate(points):
            for j, value in enumerate((x, v)):
                lines += load(0, value) + [f"str x0, [x2, #{16*i + 8*j}]"]
            x = (x + v) & MASK
            if x >> 63:
                x, v = -x & MASK, -v
            if x >= 11:
                x, v = 20 - x, -v
            expected += [x & MASK, v & MASK]
        lines += """
.Lrow42:
    ldr x22, [x2, #0]
    ldr x23, [x2, #8]
    mov x1, x23
    add x22, x22, x1
    movz x1, #11
    mov x0, x22
    tbz x0, #63, .nonnegative
    movz x0, #0
    sub x0, x0, x22
    mov x22, x0
    movz x0, #0
    sub x0, x0, x23
    mov x23, x0
.nonnegative:
    mov x0, x22
    cmp x0, x1
    b.lo .store
    movz x0, #42
    movk x0, #20
    sub x0, x0, x22
    mov x22, x0
    movz x0, #0
    sub x0, x0, x23
    mov x23, x0
.store:
    mov x0, x22
    str x0, [x2, #0]
    mov x0, x23
    str x0, [x2, #8]
    add x2, x2, #16
    sub x3, x3, #1
    cbnz x3, .Lrow42
    cmp x3, #0
    b.ne vc_trap
    mov x0, sp
""".strip().splitlines()
        lines += [f"add x1, x0, #{len(points)*16}", "cmp x1, x2", "b.ne vc_trap"]
        for i, value in enumerate(expected):
            lines += [f"ldr x1, [x0, #{i*8}]"] + load(4, value) + ["cmp x1, x4", "b.ne vc_trap"]
        lines += ["cmp x23, x1", "b.ne vc_trap", "add sp, sp, #256"]
        self.assertIn(BACKEDGE, self.execute("\n".join(lines)))

    def loop(self, code, before="", after="cmp x3, #0\nb.ne vc_trap", expected=7):
        return self.execute(f"""
    sub sp, sp, #256
    mov x2, sp
    mov x3, #1
    mov x0, #7
    str x0, [x2, #128]
    {before}
.Lrow81:
    ldr x0, [x2, #128]
    {code}
    str x0, [x2, #128]
    movz x0, #9
    add x2, x2, #160
    sub x3, x3, #1
    cbnz x3, .Lrow81
    {after}
    ldr x1, [sp, #128]
    cmp x1, #{expected}
    b.ne vc_trap
    add sp, sp, #256
""")

    def test_row_word_arithmetic_and_live_temporaries(self):
        # Four borrowed registers, including RAX. The sign mask is
        # applied before a wrapping product and a logical shift.
        values = {23: MASK - 2, 26: MASK - 31, 27: 53, 28: (1 << 63) + 71}
        expected = []
        lines = ["sub sp, sp, #64", "mov x2, sp", "mov x3, #4"]
        for reg, value in values.items():
            lines += load(reg, value)
        for i, x in enumerate((0, MASK, 1 << 63, 5123)):
            lines += load(0, x) + [f"str x0, [x2, #{i*16}]"]
            x ^= values[28]
            x ^= MASK if x >> 63 else 0
            product = (x * values[23]) & MASK
            shifted = product >> 17
            expected.append(((product | shifted) & values[26]) ^ values[27])
        lines += """
.Lrow113:
    ldr x0, [x2]
    eor x0, x0, x28
    mov x12, x0
    asr x0, x0, #63
    mov x1, x0
    mov x0, x12
    eor x0, x0, x1
    mov x1, x23
    mul x0, x0, x1
    mov x12, x0
    lsr x0, x0, #17
    mov x1, x0
    mov x0, x12
    orr x0, x0, x1
    and x0, x0, x26
    eor x0, x0, x27
    str x0, [x2, #8]
    add x2, x2, #16
    sub x3, x3, #1
    cbnz x3, .Lrow113
    cmp x3, #0
    b.ne vc_trap
""".strip().splitlines()
        for reg, value in ((0, expected[-1]), (1, shifted), (12, product), *values.items()):
            lines += load(4, value) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
        for i, value in enumerate(expected):
            lines += [f"ldr x1, [sp, #{16*i+8}]"] + load(4, value) + ["cmp x1, x4", "b.ne vc_trap"]
        image = self.execute("\n".join(lines + ["add sp, sp, #64"]))
        self.assertIn(BACKEDGE, image)
        self.assertIn(bytes.fromhex("49 0f af db"), image)  # imul rbx,r11

    def test_reloaded_shift_preserves_source_and_internal_entries(self):
        for source, edge, rhs in ((19, "", 17), (1, "", 5), (12, "", 3),
                                  (19, "tbz x0, #63, .restore", 10)):
            image = self.loop(f"""
    eor x0, x0, x20
    {edge}
    mov x12, x0
    mov x0, x{source}
    lsr x0, x0, #1
    mov x1, x0
.restore:
    mov x0, x12
    eor x0, x0, x1
""", before="mov x20, #0\nmov x19, #34\nmov x1, #10\nmov x12, #51", after=f"""
    cmp x12, #{51 if edge else 7}
    b.ne vc_trap
    cmp x1, #{rhs}
    b.ne vc_trap
""", expected=(51 if edge else 7) ^ rhs)
            self.assertIn(BACKEDGE, image)
            # Read the local directly into RSI only for an uninterrupted shift.
            direct = bytes.fromhex("49 89 d8 4c 89 ce 48 c1 ee 01")
            self.assertEqual(direct in image, source == 19 and not edge)

    def test_shift_join_and_live_multiplier(self):
        image = self.loop("""
    tbz x0, #63, .operand
    mov x12, x0
    lsr x0, x0, #2
.operand:
    mov x1, x0
    mov x0, x12
    eor x0, x0, x1
    mov x1, x23
    mul x0, x0, x1
    lsr x0, x0, #1
    mov x19, x1
    mov x1, x12
""", before="mov x12, #11\nmov x23, #5", after="cmp x19, #5\nb.ne vc_trap", expected=30)
        self.assertIn(BACKEDGE, image)
        self.assertNotIn(BACKEDGE, self.loop("mul x0, x0, x3"))
        self.assertNotIn(BACKEDGE, self.loop("lsr x0, x19, #1", before="mov x19, #14"))

    def test_joins_and_alternate_entry(self):
        for before in ("", "b .join"):
            image = self.loop("""
    movz x22, #12
    cmp x0, x22
    b.lo .join
    mov x0, x22
.join:
""", before=before)
            self.assertIn(BACKEDGE, image)

    def test_preserve_flags_and_reject_external_edges(self):
        image = self.loop("cmp x0, x0", after="b.ne vc_trap")
        self.assertNotIn(BACKEDGE, image)
        self.assertNotIn(BACKEDGE, self.loop("tbnz x0, #63, vc_trap"))
        self.assertNotIn(BACKEDGE, self.loop("mov x0, x3", expected=1))
        self.assertNotIn(BACKEDGE, self.loop("cmp x0, x0\nb.eq .Ldone", after=".Ldone:\nnop"))

    def test_redirected_operands_before_both_sign_edges(self):
        for start in (2, MASK-4):
            for observe in ("", "positive", "negative"):
                x = (start + 3) & MASK
                negative = bool(x >> 63)
                body = ["sub sp, sp, #32", "mov x2, sp", "mov x3, #1",
                        "mov x22, #3", "mov x23, #5", "mov x21, #0"]
                body += load(0, start) + ["str x0, [x2]", "str x22, [x2, #8]",
                    ".Lrow91:", "ldr x0, [x2]", "mov x1, x22", "add x0, x0, x1", "mov x19, x0",
                    "ldr x0, [x2, #8]", "mov x1, x23", "add x0, x0, x1", "mov x20, x0",
                    "mov x0, x19", "tbz x0, #63, .positive", "movz x0, #0"]
                if observe == "negative":
                    body += ["mov x21, x1"]
                body += ["mov x1, x19", "sub x0, x0, x1", "mov x19, x0", ".positive:",
                         "mov x0, x19"]
                if observe == "positive":
                    body += ["mov x21, x1"]
                body += ["movz x1, #8", "str x19, [x2]", "str x20, [x2, #8]",
                         "add x2, x2, #16", "sub x3, x3, #1", "cbnz x3, .Lrow91",
                         "cmp x1, #8", "b.ne vc_trap", "cmp x20, #8", "b.ne vc_trap"]
                seen = x if negative else 5
                if not observe or (observe == "negative" and not negative):
                    seen = 0
                elif observe == "negative":
                    seen = 5
                for reg, value in ((19, -x if negative else x), (21, seen)):
                    body += load(27, value & MASK) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
                body += ["add sp, sp, #32"]
                image = self.execute("\n".join(body))
                self.assertIn(BACKEDGE, image)
                self.assertTrue(bytes.fromhex("4c 8b 0f 4d 01 d9") in image)  # add r9,r11
                self.assertEqual(bytes.fromhex("4c 8b 67 08 49 01 d4") in image, not observe)

    def test_load_coalescing(self):
        image = self.loop("""
    mov x20, x0
    movz x0, #9
    mov x0, x20
""")
        direct = bytes.fromhex("4c 8b a7 80 00 00 00")  # mov r12,[rdi+128]
        self.assertIn(direct, image)
        image = self.loop("""
    mov x1, x21
    sub x0, x0, x1
    mov x20, x0
    movz x0, #7
""", before="movz x21, #9", after="cmp x1, #9\nb.ne vc_trap\nadd x20, x20, #2\ncbnz x20, vc_trap")
        self.assertIn(direct, image)
        # Destination still needed as an operand, or an edge enters the copy.
        self.assertNotIn(direct, self.loop("""
    mov x1, x20
    add x0, x0, x1
    mov x20, x0
    movz x0, #7
""", before="movz x20, #11", after="cmp x20, #18\nb.ne vc_trap"))
        self.assertNotIn(direct, self.loop("""
    mov x20, x0
    add x0, x0, #3
""", expected=10))
        self.assertNotIn(direct, self.loop("""
    tbz x0, #63, .assign
    ldr x0, [x2, #128]
.assign:
    mov x20, x0
    movz x0, #7
"""))

    def guarded(self, limit=16, cold="mov x1, x20", first=-1, second=14,
                last="mov x0, x20", check=None):
        # Both outcomes must preserve scratch registers and rebound values.
        body = ["sub sp, sp, #32", "mov x2, sp", "mov x3, #1", "mov x1, #7"]
        body += load(20, first) + load(21, second)
        body += [".Lrow93:", "str x20, [x2]", "str x21, [x2, #8]"]
        for reg in (20, 21):
            adjust = cold if reg == 20 else "mov x1, x21"
            body += [f"mov x0, x{reg}", f"tbz x0, #63, .positive{reg}",
                     "movz x0, #0", adjust, "sub x0, x0, x1", f"mov x{reg}, x0",
                     f".positive{reg}:", f"mov x0, x{reg}", f"movz x1, #{limit}",
                     "cmp x0, x1", f"b.lo .next{reg}", f"sub x{reg}, x{reg}, #1",
                     f".next{reg}:"]
        body += [last, "str x0, [x2]", "add x2, x2, #16", "sub x3, x3, #1",
                 "cbnz x3, .Lrow93", f"cmp x1, #{limit}", "b.ne vc_trap"]
        for reg, value in [(20, first), (21, second)]:
            v = abs(value)
            if reg == 20 and check is not None:
                v = check
            body += load(4, v - int(v >= limit)) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
        body += ["add sp, sp, #32"]
        return self.execute("\n".join(body))

    def test_combine_unsigned_and_sign_guards(self):
        combined = bytes.fromhex("4c 89 e3 4c 09 eb be 10 00 00 00 48 39 f3 0f 82")
        for a, b in [(1, 15), (-1, 2), (0, -17), (16, 16), (-(1 << 63), 5), (7, 16)]:
            self.assertIn(combined, self.guarded(first=a, second=b))
        # OR can mix different low bits even when both values are in range.
        self.assertNotIn(combined[:6], self.guarded(limit=15, first=1, second=14))
        # Do not speculate when a conditional path observes the old threshold
        # register, or the common successor reads the temporary.
        self.assertNotIn(combined, self.guarded(cold="mov x1, x1", check=MASK-6))
        self.assertNotIn(combined, self.guarded(last="mov x20, x20"))

    def test_short_store_tail_and_scratch_on_exit(self):
        for cold_last, live, save_k in ((False, False, False), (True, False, False),
                                        (False, True, False), (False, False, True)):
            rows = [(0, 15), (16, -3), (-(1 << 63), 6), (9, 12)]
            if cold_last:
                rows.reverse()
                rows.append((-3, 18))
            body = ["sub sp, sp, #128", "mov x2, sp", f"mov x3, #{len(rows)}", "mov x1, #7"]
            expected = []
            for i, pair in enumerate(rows):
                for j, v in enumerate(pair):
                    body += load(0, v & MASK) + [f"str x0, [x2, #{16*i + 8*j}]"]
                    expected.append(abs(v) - int(abs(v) >= 16) if j == 0 or not save_k else 16)
            body += [".Lrow23:", "ldr x0, [x2]", "mov x20, x0", "ldr x0, [x2, #8]", "mov x21, x0"]
            if live:
                body.append("mov x19, x1")
            body += ["movz x1, #123"]
            for reg in (20, 21):
                body += [f"mov x0, x{reg}", f"tbz x0, #63, .check{reg}", "movz x0, #0",
                         f"mov x1, x{reg}", "sub x0, x0, x1", f"mov x{reg}, x0", f".check{reg}:",
                         f"mov x0, x{reg}", "movz x1, #16", "cmp x0, x1", f"b.lo .next{reg}",
                         f"sub x{reg}, x{reg}, #1", f".next{reg}:"]
            body += ["mov x0, x20", "str x0, [x2]", "mov x0, x1" if save_k else "mov x0, x21",
                     "str x0, [x2, #8]", "add x2, x2, #16", "sub x3, x3, #1", "cbnz x3, .Lrow23",
                     "cmp x3, #0", "b.ne vc_trap", "cmp x1, #16", "b.ne vc_trap",
                     f"cmp x0, #{expected[-1]}", "b.ne vc_trap", "mov x4, sp",
                     f"add x4, x4, #{len(rows)*16}", "cmp x2, x4", "b.ne vc_trap"]
            if live:
                body += ["cmp x19, #16", "b.ne vc_trap"]
            for i, value in enumerate(expected):
                body += [f"ldr x1, [sp, #{i*8}]"] + load(4, value) + ["cmp x1, x4", "b.ne vc_trap"]
            body += ["add sp, sp, #128"]
            image = self.execute("\n".join(body))
            self.assertIn(BACKEDGE, image)
            self.assertEqual(bytes.fromhex("49 83 ea 01 75") in image, not live and not save_k)

    def test_bank_and_excess_pressure(self):
        image = self.loop("""
    mov x22, x0
    mov x23, x0
    mov x24, x0
    mov x27, x0
    add x27, x27, #200
    mov x0, x27
""", after="cmp x27, #207\nb.ne vc_trap", expected=207)
        self.assertIn(BACKEDGE, image)
        self.assertNotIn(BACKEDGE, self.loop("\n".join(f"mov x{n}, x0" for n in range(22, 27))))


if __name__ == "__main__":
    unittest.main(verbosity=2)
