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
