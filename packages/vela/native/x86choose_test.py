"""Loop if-conversion keeps the tested temporary, outputs, flags and entries."""
import platform
import unittest

import x86loop_test
from x86row_test import load, MASK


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
