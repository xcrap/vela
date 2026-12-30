"""Batch only checked affine byte streams, preserving every final output."""
import platform
import unittest

import x86comparison_test
from x86row_test import load, MASK


BATCH = bytes.fromhex("49 83 c3 04 48 83 e9 04 48 83 f9 04 0f 87")


def stream(start, count, seed, factor, bias, shift, *, header=120, index=None, direct=False):
    """Emit the for-mut loop with a real runtime and check bytes against Python."""
    end = start + count
    state = seed
    values = []
    for _ in range(count):
        state = (state * factor + bias) & MASK
        values.append((state >> shift) & 255)
    increment = [f"add x0, x0, #{bias}"] if bias < 4096 else load(1, bias) + ["add x0, x0, x1"]
    code = [
        "stp x29, x30, [sp, #-16]!", "sub sp, sp, #128",
        f"mov x0, #{header}", "str x0, [sp]", "add x19, sp, #8",
        f"mov x20, #{start}", *load(21, seed), f"mov x24, #{end}",
        "mov x0, #241", f"strb w0, [x19, #{start-1}]", f"strb w0, [x19, #{end}]",
        "mov x0, x20" if index is None else f"mov x0, #{index}",
        "mov x1, x0\nb .inside" if direct else "",
        ".Lrepeat21:", "mov x1, x0", ".inside:", "mov x0, x19",
        "bl vc_byte_at", "ldrb w0, [x0]", "mov x25, x0",
        "mov x0, x21", *load(1, factor), "mul x0, x0, x1", *increment,
        "mov x21, x0", f"lsr x0, x0, #{shift}", "and x0, x0, #255",
        "mov x25, x0", "bl vc_check_byte", "mov x2, x0", "mov x0, x20",
        "mov x1, x0", "mov x0, x19", "strb w2, [x0, x1]",
        "add x0, x20, #1", "mov x20, x0", "mov x1, x24", "cmp x0, x1",
        "b.lo .Lrepeat21", "b.ne vc_trap", "b.lo vc_trap",
    ]
    for reg, value in [(0, end), (1, end), (2, values[-1]), (3, header),
                       (20, end), (21, state), (24, end), (25, values[-1])]:
        code.extend([*load(4, value), f"cmp x{reg}, x4", "b.ne vc_trap"])
    for i, value in enumerate([241, *values, 241], start-1):
        code.extend([f"ldrb w5, [x19, #{i}]", f"cmp x5, #{value}", "b.ne vc_trap"])
    code.extend(["add sp, sp, #128", "ldp x29, x30, [sp], #16"])
    return "\n".join(code)


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class AffineFill(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def test_partial_groups_and_wrapping(self):
        for count in (1, 4, 5, 6, 7, 8, 41, 101):
            with self.subTest(count=count):
                image = self.execute(stream(7, count, MASK-6, 0x1234fedc, 0x8910abcd, 16))
                self.assertTrue(BATCH in image)

    def test_constants_and_alternate_entry(self):
        for m, c, bits in [(9, 0, 0), (0, 37, 5), (MASK-2, MASK-46, 24),
                           (0x900000009, 0x80300001234, 11)]:
            with self.subTest(factor=m, addend=c):
                image = self.execute(stream(3, 73, MASK//3, m, c, bits, direct=True))
                self.assertTrue(BATCH in image)

    def test_refuse_high_bits_and_keep_checks(self):
        code = stream(2, 26, 123, 12345, 70, 31)
        self.assertTrue(BATCH not in self.execute(code))
        for kw in (dict(index=121), dict(header=18)):
            code = stream(2, 26, 123, 12345, 70, 17, **kw)
            # A bad first read or short span must take the ordinary fault path.
            self.assertTrue(BATCH in self.execute(code, status=70))


    def test_short_sums_between_unmapped_pages(self):
        # Guard both sides. A partial group may overlap earlier bytes only
        # if they belong to the span. The empty span may point off the page.
        image = self.execute("""
.Lmanaged_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #0
    mov x1, #12288
    mov x2, #3
    mov x3, #34
    mov x4, #-1
    mov x5, #0
    mov x8, #222
    svc #0
    tbnz x0, #63, vc_trap
    mov x19, #4096
    add x22, x0, x19
    add x19, x22, x19
    mov x1, #4096
    mov x8, #215
    svc #0
    cbnz x0, vc_trap
    mov x0, x19
    mov x1, #4096
    mov x8, #215
    svc #0
    cbnz x0, vc_trap
    mov x20, #0
    mov x21, #-1001
.tail:
    mov x0, #-1001
    mov x1, x20
    sub x2, x19, x20
    mov x3, #711
    mov x4, #911
    cmp x20, x20
    bl .Ksum_bytes
    b.ne vc_trap
    cbnz x1, vc_trap
    cmp x2, x19
    b.ne vc_trap
    cmp x0, x21
    b.ne vc_trap
    cmp x4, #911
    b.ne vc_trap
    cbnz x20, .last
    cmp x3, #711
    b.ne vc_trap
    b .more
.last:
    cmp x3, #43
    b.ne vc_trap
.more:
    add x20, x20, #1
    mov x5, #43
    mul x5, x20, x5
    and x5, x5, #255
    add x21, x21, x5
    sub x2, x19, x20
    strb w5, [x2]
    cmp x20, #193
    b.lo .tail
    mov x20, #0
    mov x21, #0
.head:
    mov x5, #255
    strb w5, [x22, x20]
    add x20, x20, #1
    add x21, x21, x5
    mov x0, #0
    mov x1, x20
    mov x2, x22
    bl .Ksum_bytes
    cmp x0, x21
    b.ne vc_trap
    cmp x20, #16
    b.lo .head
    ldp x29, x30, [sp], #16
""")
        self.assertTrue(bytes.fromhex("f3 0f 7e 07 66 0f f6 c1") in image)
        self.assertTrue(bytes.fromhex("48 8b 44 37 f8 8d 0c f5") in image)


if __name__ == "__main__":
    unittest.main()
