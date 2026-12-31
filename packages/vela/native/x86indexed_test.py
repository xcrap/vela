"""Checked word loads can share an address, including in a register loop."""
import platform
import unittest

import x86comparison_test
from x86row_test import load, MASK

# MOV [R14-16],R13 keeps the actual spill without changing SP on success.
FOLD = bytes.fromhex("4d 89 6e f0")
# A second identical check lets the linker subtract the memory operand in place.
REUSE = bytes.fromhex("4c 2b 2b")
DIRECT = bytes.fromhex("49 89 d8 4c 89 0b")


def probe(length, iterations, mask, addend, subtract=True, destination=21, entry="", self_add=False):
    """Build a checked update with a changing index and five non-GPR locals."""
    words = [MASK - 5, 19, 0x8000000000000000, 0, 177]
    body = ["sub sp, sp, #64", "mov x25, sp", "add x25, x25, #8"]
    body += load(0, length) + ["stur x0, [x25, #-8]"]
    for i, value in enumerate(words):
        body += load(0, value) + [f"str x0, [x25, #{8*i}]"]
    initial = MASK - 16
    body += load(21, initial) + load(24, mask) + load(19, addend)
    body += load(22, 0) + load(20, 0) + load(28, iterations)
    op = "sub" if subtract else "add"
    body.append(f"""
    {entry}
.Lrepeat21:
    mov x0, x20
    mov x1, x24
    and x0, x0, x1
    mov x26, x0
.body:
    mov x0, x21
    str x0, [sp, #-16]!
    mov x1, x26
    mov x0, x25
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .bad
    add x0, x0, x1, lsl #3
    ldr x0, [x0]
    mov x1, x0
    ldr x0, [sp], #16
    {op} x0, x0, x1
    mov x1, x{21 if self_add else 19}
    add x0, x0, x1
    mov x{destination}, x0
    mov x1, x26
    mov x0, x25
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .bad
    add x0, x0, x1, lsl #3
    mov x12, x0
    mov x0, x19
    mov x1, x12
    str x0, [x1]
    mov x0, x22
    mov x1, x21
    add x0, x0, x1
    mov x22, x0
    add x20, x20, #1
    mov x1, x28
    cmp x20, x1
    b.lo .Lrepeat21
""")
    total = initial
    score = 0
    for i in range(iterations):
        slot = i & mask
        before = total
        if slot >= length:
            break
        rhs = total if self_add else addend
        value = (total + (-words[slot] if subtract else words[slot]) + rhs) & MASK
        if destination == 26:
            slot = value
            if slot >= length:
                break
        else:
            total = value
        words[slot] = addend
        score = (score + total) & MASK
    failed = slot >= length
    if failed:
        body += ["b vc_trap", ".bad:", "b.lo vc_trap", "cmp x0, x25", "b.ne vc_trap",
                 "cmp x1, x26", "b.ne vc_trap"]
        if destination == 21:
            body += ["ldr x0, [sp], #16", "cmp x0, x21", "b.ne vc_trap"]
    else:
        body += ["b.ne vc_trap", "b.lo vc_trap", "b .ok", ".bad:", "b vc_trap", ".ok:"]
    body += ["mov x0, sp", "add x0, x0, #8", "cmp x0, x25", "b.ne vc_trap",
             "ldur x0, [x0, #-24]"]
    for reg, value in [(0, before), (2, length), (20, i if failed else iterations),
                       (21, total), (22, score), (26, slot), (28, iterations)]:
        body += load(4, value) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
    for i, value in enumerate(words):
        body += load(4, value) + [f"ldr x0, [x25, #{8*i}]", "cmp x0, x4", "b.ne vc_trap"]
    body.append("add sp, sp, #64")
    return "\n".join(body)


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class IndexedLoops(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def test_frame_transfers_with_five_temporary_registers(self):
        for slot in (0, 120, 128, 1272):
            image = self.execute(f'''
    sub sp, sp, #1280
    mov x29, sp
    mov x6, #0
    mov x7, #11
    mov x8, #2
    mov x9, #3
    mov x10, #4
    mov x0, #7
    str x0, [x29, #{slot}]
.Lrepeat310:
    ldr x1, [x29, #{slot}]
    add x0, x1, x8
    add x0, x0, x9
    add x0, x0, x10
    str x0, [x29, #{slot}]
    add x6, x6, #1
    cmp x6, x7
    b.lo .Lrepeat310
    b.ne vc_trap
    cmp x1, #97
    b.ne vc_trap
    ldr x0, [x29, #{slot}]
    cmp x0, #106
    b.ne vc_trap
    mov x1, sp
    cmp x29, x1
    b.ne vc_trap
    add sp, sp, #1280
''')
            # The register loop holds a guest value in RBP. Both
            # transfers must fetch the saved frame base from native RSP.
            self.assertIn(bytes.fromhex("48 8b 04 24 48 8b"), image)
            self.assertIn(bytes.fromhex("48 8b 04 24 48 89"), image)

    def test_byte_update_wraps_and_preserves_neighbors(self):
        for start, amount, count in ((255, 1, 1), (0, -1, 1), (128, 128, 3),
                                     (0, 511, 5), (128, -4095, 6), (17, -256, 2)):
            for mask, prefix in ((255, ""), (127, ""), (255, "b .checked")):
                with self.subTest(start=start, amount=amount, count=count, mask=mask, prefix=prefix):
                    contents = 0x9000776600cc6633 | (start << 24)
                    final = start
                    for _ in range(count):
                        final = (final + amount) & mask
                    expected = (contents & ~(255 << 24)) | (final << 24)
                    op = "add" if amount > 0 else "sub"
                    code = ["sub sp, sp, #16", "add x19, sp, #8", "mov x0, #4", "str x0, [sp]",
                            *load(0, contents), "str x0, [sp, #8]", "mov x7, #0", f"mov x8, #{count}",
                            ".Lrepeat9:", "mov x0, x19", "mov x1, #3", "ldur x2, [x0, #-8]",
                            "cmp x1, x2", "b.hs .bad", prefix, ".checked:",
                            "add x0, x0, x1", "mov x1, x0", "ldrb w0, [x0]",
                            f"{op} x0, x0, #{abs(amount)}", f"and x0, x0, #{mask}", "strb w0, [x1]",
                            "add x7, x7, #1", "cmp x7, x8", "b.lo .Lrepeat9", "b .ok", ".bad:", "b vc_trap", ".ok:",
                            "b.ne vc_trap",
                            "b.lo vc_trap", f"cmp x0, #{final}", "b.ne vc_trap", "add x19, x19, #3",
                            "cmp x1, x19", "b.ne vc_trap", "cmp x2, #4", "b.ne vc_trap",
                            "ldr x0, [sp, #8]", *load(4, expected), "cmp x0, x4", "b.ne vc_trap",
                            "add sp, sp, #16"]
                    self.execute("\n".join(code))

    def test_checked_updates_and_external_entry(self):
        for count, mask, value, subtract in [(1, 0, MASK, True), (7, 3, 83, True),
                                             (27, 1, 0, False), (50, 3, MASK-7, True)]:
            for entry in ("", "mov x26, #0\n    b .body"):
                image = self.execute(probe(4, count, mask, value, subtract, entry=entry))
                self.assertIn(FOLD, image)
                self.assertIn(DIRECT, image)
                if subtract:
                    self.assertIn(REUSE, image)

    def test_failure_after_writes_preserves_sp_and_registers(self):
        for length in (0, 1, 3):
            image = self.execute(probe(length, 11, 3, 43))
            self.assertIn(FOLD, image)

    def test_spill_aliases_the_header_before_the_check(self):
        for length in (0, 1):
            # The push changes an out-of-range access into an in-range
            # one, or vice versa. A bounds exit must expose the pushed SP.
            code = f"""
    sub sp, sp, #32
    add x25, sp, #8
    mov x0, #{1-length}
    str x0, [sp]
    mov x0, #46
    str x0, [sp, #8]
    add sp, sp, #16
    mov x21, #{length}
    mov x26, #0
    mov x7, #0
    mov x8, #1
.Lrepeat43:
    mov x0, x21
    str x0, [sp, #-16]!
    mov x1, x26
    mov x0, x25
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .bad
    add x0, x0, x1, lsl #3
    ldr x0, [x0]
    mov x1, x0
    ldr x0, [sp], #16
    add x0, x0, x1
    add x7, x7, #1
    cmp x7, x8
    b.lo .Lrepeat43
    b.ne vc_trap
    cmp x0, #47
    b.ne vc_trap
    b .done
.bad:
    b.lo vc_trap
    b.ne vc_trap
    cmp x0, x25
    b.ne vc_trap
    mov x0, sp
    add x0, x0, #8
    cmp x0, x25
    b.ne vc_trap
    ldr x0, [sp], #16
    cbnz x0, vc_trap
.done:
    cmp x7, #{length}
    b.ne vc_trap
    mov x0, sp
    sub x0, x0, #8
    cmp x0, x25
    b.ne vc_trap
    ldur x0, [x25, #-8]
    cmp x0, x21
    b.ne vc_trap
    add sp, sp, #16
"""
            self.assertIn(FOLD, self.execute(code))

    def test_second_operand_needs_old_accumulator(self):
        image = self.execute(probe(4, 17, 3, 5, self_add=True))
        self.assertIn(DIRECT, image)
        self.assertNotIn(REUSE, image)

    def test_store_preserves_live_address(self):
        source = probe(4, 17, 3, 5)
        image = self.execute(source.replace("mov x0, x22", "mov x0, x1\n    mov x0, x22"))
        self.assertIn(REUSE, image)
        self.assertNotIn(DIRECT, image)

    def test_changed_index_must_check_again(self):
        image = self.execute(probe(4, 9, 3, 42, destination=26))
        self.assertIn(FOLD, image)
        self.assertNotIn(REUSE, image)


if __name__ == "__main__":
    unittest.main()
