"""Loop if-conversion keeps the tested temporary, outputs, flags and entries."""
import platform
import unittest

import x86loop_test
from x86row_test import load, MASK

SAVE_PRIOR = bytes.fromhex("4d 0f 43 c1")  # cmovae r8,r9


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class Choices(unittest.TestCase):
    execute = x86loop_test.ScalarLoops.execute
    counted = x86loop_test.ScalarLoops.counted

    def choice(self, value, branch="cbnz", before="", prefix="", first="lsr x0, x0, #3",
               second="add x0, x0, x0, lsl #2\n    sub x0, x0, #131",
               output=19, mask=4, expected=None, count=1):
        if expected is None:
            expected = value
            for _ in range(count):
                taken = bool(expected & mask) == (branch == "cbnz")
                expected = (5 * expected - 131) & MASK if taken else expected >> 3
        check = load(2, expected) + ["cmp x0, x2", "b.ne vc_trap", "cmp x19, x2", "b.ne vc_trap"]
        return self.counted(f"""
    {prefix}
    mov x0, x19
.test:
    and x0, x0, #{mask}
    {branch} x0, .right
    mov x0, x19
    {first}
    mov x19, x0
    b .done
.right:
    mov x0, x19
    {second}
    mov x{output}, x0
.done:
""", "\n".join(load(19, value)) + "\n" + before, "\n".join(check), count)

    def test_batch_parity_with_exit_and_reset(self):
        # The table must be a function of the emitted instructions. Exercise
        # alternate coefficients, reset branches, short tails and wrapping.
        marker = bytes.fromhex("8b 1c c2 8b 44 c2 04")
        for power, bias, pivot in [(2, 7, 3), (3, 2047, 0), (1, 1, 1), (2, 2, 7), (3, 2049, 9)]:
            for start, n in [(0, 1), (1, 5), (1234, 14), (98765, 15), (65535, 401),
                             (MASK, 330), (1 << 44, 91), (pivot, 321)]:
                x, hits, tmp = start, 0, 0
                for i in range(n):
                    if x == pivot:
                        x, hits, tmp = i + 1234, hits + 1, hits + 1
                    else:
                        x = ((x + (x << power) + bias) & MASK) if x & 1 else x >> 1
                        tmp = x
                init = load(19, start) + load(8, n)
                check = []
                for reg, value in [(0, tmp), (1, n), (19, x), (20, n), (21, hits), (8, n)]:
                    check += load(2, value) + [f"cmp x{reg}, x2", "b.ne vc_trap"]
                body = f"""
    {chr(10).join(init)}
    mov x20, #0
    mov x21, #0
.Lrepeat43:
    mov x0, x19
    cmp x0, #{pivot}
    b.ne .choose
    add x19, x20, #1234
    mov x0, x21
    add x0, x0, #1
    mov x21, x0
    b .done
.choose:
    mov x0, x19
    and x0, x0, #1
    cbnz x0, .odd
    mov x0, x19
    lsr x0, x0, #1
    mov x19, x0
    b .done
.odd:
    mov x0, x19
    add x0, x0, x0, lsl #{power}
    add x0, x0, #{bias}
    mov x19, x0
.done:
    add x20, x20, #1
    mov x1, x8
    cmp x20, x1
    b.lo .Lrepeat43
    b.ne vc_trap
    b.lo vc_trap
    {chr(10).join(check)}
"""
                with self.subTest(power=power, bias=bias, start=start, n=n):
                    image = self.execute(body)
                    self.assertEqual(image.count(marker), (bias & 1) and bias <= 2047)


    def test_batch_parity_all_low_bits(self):
        # Seven halvings depend only on these low bits. Check the
        # coefficient on nonzero high words, too, without a reset arm.
        lines = []
        for i in range(128):
            state = (1234567 << 7) + i
            lines += load(22, state) + ["mov x7, #0", "mov x8, #15", "bl .step"]
            for _ in range(15):
                state = 9*state + 2047 if state & 1 else state >> 1
            lines += load(2, state) + ["cmp x22, x2", "b.ne vc_trap"]
        image = self.execute(f"""
    stp x29, x30, [sp, #-16]!
    {chr(10).join(lines)}
    ldp x29, x30, [sp], #16
    ret
.step:
.Lrepeat42:
    mov x0, x22
    and x0, x0, #1
    cbnz x0, .odd
    mov x0, x22
    lsr x0, x0, #1
    mov x22, x0
    b .done
.odd:
    mov x0, x22
    add x0, x0, x0, lsl #3
    add x0, x0, #2047
    mov x22, x0
.done:
    add x7, x7, #1
    mov x1, x8
    cmp x7, x1
    b.lo .Lrepeat42
    b.ne vc_trap
""")
        self.assertIn(bytes.fromhex("8b 1c c2 8b 44 c2 04"), image)

    def fold(self, threshold, n=17, *, combine="eor", tail="mul", factor=0x100007f777,
             mask=255, entry="", skip="", alias=False, observe=None, shorten=False):
        def apply(op, left, right):
            return {"eor": left ^ right, "add": left + right, "mul": left * right,
                    "sub": left - right, "and": left & right, "orr": left | right}[op] & MASK

        values = [((i + 123) * 0x7ab5fd71441) & MASK for i in range(max(n, 1))]
        seed, prior = MASK-21, 513
        product, salt = 0xff0134000652, 0x10012345675
        limit = n
        for i, word in enumerate(values):
            if i == limit:
                break
            first, second = word & mask, threshold
            if first >= threshold or (entry and not i):
                prior = seed
                mapped = apply("mul", word, prior if alias else product) ^ salt
                first, second = apply(combine, seed, mapped), mapped
                if tail:
                    second = factor if factor is not None else salt
                    first = apply(tail, first, second)
                seed = first
                if shorten:
                    limit -= 1
        init = load(19, MASK-21) + load(7, threshold) + load(8, product) + load(9, salt)
        check = []
        if observe is not None:
            check += load(27, (first, second)[observe]) + ["cmp x2, x27", "b.ne vc_trap"]
        for reg, value in ((0, limit), (1, limit), (6, values[max(limit-1, 0)]), (7, threshold), (8, product), (9, salt),
                           (10, limit), (12, prior), (19, seed), (20, limit)):
            check.extend(load(27, value) + [f"cmp x{reg}, x27", "b.ne vc_trap"])
        init = "\n".join(init)
        check = "\n".join(check)
        data = "\n".join(f".quad {v}" for v in values)
        operand = "\n".join(load(1, factor)) if factor is not None else "mov x1, x9"
        suffix = f"{operand}\n{tail} x0, x0, x1" if tail else ""
        return self.execute(f"""
    {init}
    adrp x21, .words
    add x21, x21, :lo12:.words
    mov x10, #{n}
    mov x12, #513
    mov x0, #0
    mov x20, #0
    ldr x6, [x21]
    mov x1, x10
    cmp x0, x1
    b.hs .done
    {entry}
.Lrepeat31:
    mov x1, x0
    mov x0, x21
    add x0, x0, x1, lsl #3
    ldr x0, [x0]
    mov x6, x0
    {skip}
    mov x0, x6
    and x0, x0, #{mask}
    mov x1, x7
    cmp x0, x1
    b.lo .next
.apply:
    mov x0, x19
    mov x12, x0
    mov x0, x6
    mov x1, x{12 if alias else 8}
    mul x0, x0, x1
    mov x1, x9
    eor x0, x0, x1
    mov x1, x0
    mov x0, x12
    {combine} x0, x0, x1
    {"sub x10, x10, #1" if shorten else ""}
    {suffix}
    mov x19, x0
.next:
    {f"mov x2, x{observe}" if observe is not None else ""}
    add x0, x20, #1
    mov x20, x0
    mov x1, x10
    cmp x0, x1
    b.lo .Lrepeat31
.done:
    b.lo vc_trap
    b.ne vc_trap
    {check}
    ret
    .section .rodata
    .byte 0
.words:
    {data}
    .text
""")

    def test_conditional_fold_identities(self):
        # The prior accumulator in X12 is observable even after rejected inputs.
        for threshold in (0, 1, 128, 255, 256, MASK):
            for op in ("eor", "add", "mul", "sub", "and", "orr"):
                image = self.fold(threshold, combine=op)
                self.assertTrue(SAVE_PRIOR in image, (threshold, op))
                self.assertTrue(bytes.fromhex("49 0f b6 da") in image)
        for n in (0, 1, 2, 33):
            for tail, factor in (("", None), ("and", None), ("eor", MASK), ("mul", 0)):
                image = self.fold(32123, n, mask=65535, tail=tail, factor=factor)
                self.assertTrue(SAVE_PRIOR in image, (n, tail, factor))
                self.assertTrue(bytes.fromhex("49 0f b7 da") in image)

    def test_conditional_fold_entry_and_fallback(self):
        self.fold(256, entry="b .apply")
        # Reject local jumps past the compare, reads of the saved X12,
        # live comparison temporaries, and writes to the loop bound.
        for image in (self.fold(0, skip="b .apply"), self.fold(128, alias=True),
                      self.fold(0, observe=0), self.fold(256, observe=1),
                      self.fold(0, n=2, shorten=True)):
            self.assertFalse(SAVE_PRIOR in image)

    def test_select_by_last_shifted_bit(self):
        for op, cc in (("cbnz", "42"), ("cbz", "43")):
            for value in (0, 4, 17, MASK, 1 << 63):
                with self.subTest(op=op, value=value):
                    image = self.choice(value, branch=op, count=7)
                    # Shift in the final register and copy the result back to X0.
                    self.assertTrue(bytes.fromhex(f"49 c1 e9 03 4c 0f {cc} c8 4c 89 cb") in image)

    def test_select_destructive_shift_on_taken_side(self):
        for value in (0, 4, 17, MASK, 1 << 63):
            expected = value
            for _ in range(7):
                expected = expected >> 3 if expected & 4 else (5*expected-131) & MASK
            image = self.choice(value, first="add x0, x0, x0, lsl #2\nsub x0, x0, #131",
                                second="lsr x0, x0, #3", expected=expected, count=7)
            self.assertTrue(bytes.fromhex("49 c1 e9 03 4c 0f 43 c8 4c 89 cb") in image)

    def test_multiple_mask_bits_and_alternate_entry(self):
        for value in (0, 2, 8, MASK):
            image = self.choice(value, mask=7)
            self.assertTrue(bytes.fromhex("49 f7 c1 07 00 00 00 48 0f 45 d8") in image)
        self.choice(8, before="b .right", expected=(40 - 131) & MASK)

    def test_local_entries_and_different_outputs(self):
        # A local edge into an arm must keep its original branch target.
        for image in (
            self.choice(8, prefix="b .right", expected=(40 - 131) & MASK),
            self.choice(8, output=20),
        ):
            self.assertFalse(bytes.fromhex("48 0f 42 d8 49 89 d9") in image)
            self.assertFalse(bytes.fromhex("4c 0f 42 c8 4c 89 cb") in image)
        # A jump past the preparatory MOV changes the tested value only.
        self.choice(8, prefix="mov x0, #4\nb .test", expected=(40 - 131) & MASK)

    def test_shift_offset_and_separate_scaled_index(self):
        for value in (0, 5, 1 << 63, MASK):
            signed = value - (1 << 64) if value >> 63 else value
            expected = value + 56 if value & 4 else (signed >> 3) + 9
            init = load(21, value) + ["mov x20, #7"]
            check = load(2, expected & MASK) + [
                "cmp x19, x2", "b.ne vc_trap", "cmp x0, x2", "b.ne vc_trap",
                "cmp x20, #7", "b.ne vc_trap"]
            image = self.counted("""
    and x0, x21, #4
    cbnz x0, .right
    mov x0, x21
    asr x0, x0, #3
    add x0, x0, #9
    mov x19, x0
    b .done
.right:
    mov x0, x21
    add x0, x0, x20, lsl #3
    mov x19, x0
.done:
""", "\n".join(init), "\n".join(check))
            self.assertTrue(bytes.fromhex("48 0f 42 d8 49 89 d9") in image)

    def test_arms_reading_the_mask_or_writing_another_register(self):
        for code, expected, counter in (("mov x0, x0", 4, 0), ("mov x0, x19", 12, 1)):
            check = f"cmp x19, #{expected}\nb.ne vc_trap\ncmp x1, #{counter}\nb.ne vc_trap"
            extra = "add x1, x1, #1" if counter else ""
            image = self.counted(f"""
    and x0, x19, #4
    cbnz x0, .right
    mov x0, x19
    lsr x0, x0, #3
    mov x19, x0
    b .done
.right:
    {code}
    {extra}
    mov x19, x0
.done:
""", "mov x19, #12\nmov x1, #0", check, 1)
            self.assertFalse(bytes.fromhex("48 0f 42 d8 49 89 d9") in image)
            self.assertFalse(bytes.fromhex("4c 0f 42 c8 4c 89 cb") in image)

    def test_no_final_copy_preserves_source_and_nzcv(self):
        image = self.execute("""
    mov x5, #3
    mov x19, #5
    cmp x19, #6
.Lfields7:
    and x0, x19, #1
    cbz x0, .right
    mov x0, x19
    sub x0, x0, #9
    b .done
.right:
    mov x0, x19
    asr x0, x0, #1
.done:
    sub x5, x5, #1
    cbnz x5, .Lfields7
    b.hs vc_trap
    cmp x19, #5
    b.ne vc_trap
    add x0, x0, #4
    cbnz x0, vc_trap
""")
        self.assertTrue(bytes.fromhex("48 0f 43 d8") in image)


if __name__ == "__main__":
    unittest.main()
