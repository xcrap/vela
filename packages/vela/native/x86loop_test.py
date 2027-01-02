"""Check the register loop and ordinary entry points in the same native binary."""
import platform
import subprocess
import tempfile
from pathlib import Path
import unittest

import x86comparison_test
from x86row_test import load, MASK

# The register loop saves flags once on normal fallthrough after JB.
EXIT = bytes.fromhex("f5 9c 41 8f 87 00 02 00 00")
# CMC and PUSHF alone can appear in the ordinary CMP translation.
# Also require the writeback of guest x11 from RDX and the RBP pop.
FIFTH = bytes.fromhex("66 4c 0f 6e d2 5d e9")
WIDE_POP = bytes.fromhex("62 92 fd 48 55 0c d3")
COUNT = bytes.fromhex("66 0f 74 c8 66 0f f8 d1")
DIV = bytes.fromhex("31 d2 48 f7 f6 48 89 c7 48 89 d3")


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class ScalarLoops(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def test_byte_fold_keeps_checked_last_iteration(self):
        pattern = bytes.fromhex("41 0f b6 14 1a 49 01 d3 48 ff c3")
        body = """
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #3
    bl vc_bytes
    mov x21, x0
    mov x1, #11
    strb w1, [x0]
    mov x1, #21
    strb w1, [x0, #1]
    mov x1, #31
    strb w1, [x0, #2]
    mov x20, #0
    mov x23, #{limit}
    mov x19, #0
    mov x0, #{first}
.Lrepeat9:
    mov x1, x0
    mov x0, x21
    bl vc_byte_at
    ldrb w0, [x0]
    mov x{byte}, x0
    mov x0, x19
    mov x1, x{byte}
    add x0, x0, x1
    mov x19, x0
    add x0, x20, #1
    mov x20, x0
    mov x1, x23
    cmp x0, x1
    b.lo .Lrepeat9
    b.ne vc_trap
    cmp x19, #{total}
    b.ne vc_trap
    cmp x{byte}, #31
    b.ne vc_trap
    cmp x2, x21
    b.ne vc_trap
    cmp x3, #3
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
        for first in (0, 1, 2):
            for reg in (24, 17):
                code = body.format(limit=3, first=first, byte=reg, total=63+10*first)
                self.assertEqual(pattern in self.execute(code), reg == 24)
        for limit, first in ((4, 0), (3, 3)):
            code = body.format(limit=limit, first=first, byte=24, total=63)
            self.assertIn(pattern, self.execute(code, status=70))

    def test_population_group_preserves_entries_result_and_flags(self):
        for entry in ("", "b .count", "b .reduce", "b .low"):
            word = 0xffc7a1517abc0101
            prev = 0xfefe010202010101
            expected = {"": word.bit_count(), "b .count": prev.bit_count(),
                        "b .reduce": sum(prev.to_bytes(8, "little")) & 255,
                        "b .low": prev & 255}[entry]
            final = prev if entry == "b .low" else expected
            code = load(0, word) + load(7, prev) + load(8, final)
            image = self.execute("\n".join(code) + f"""
    fmov d0, x7
    cmp x0, x7
    {entry}
    fmov d0, x0
.count:
    cnt v0.8b, v0.8b
.reduce:
    addv b0, v0.8b
.low:
    umov w0, v0.b[0]
    b.ls vc_trap
    cmp x0, #{expected}
    b.ne vc_trap
    fmov x2, d0
    cmp x2, x8
    b.ne vc_trap
""")
            self.assertIn(bytes.fromhex("48 0f af c2 48 c1 e8 38"), image)

    def word_loop(self, n, *, first=None, mid=False, alias=False):
        start = 3
        stop = start + n
        first = start if first is None else first
        raw = [((i + 1) * 0x9e3779b97f4a7c15) & MASK for i in range(stop)]
        raw[stop-1] = MASK
        seed = MASK - 2
        total = seed
        for i in range(start, stop):
            prior = total
            value = prior if alias else raw[first if i == start else i]
            total = (total + value.bit_count()) & MASK
        slot = 12 if alias else 26
        before = load(20, seed)
        after = []
        for reg, expected in ((0, stop), (1, stop), (2, 67), (3, 83), (19, stop), (20, total),
                              (24, stop), (slot, value), (12, prior)):
            after += load(27, expected) + [f"cmp x{reg}, x27", "b.ne vc_trap"]
        after += ["fmov x1, d0", f"cmp x1, #{value.bit_count()}", "b.ne vc_trap", "ret",
                  ".section .rodata", ".byte 0", ".words:"]
        after += [f".quad {w}" for w in raw] + [".text"]
        return self.execute("\n".join(before) + f"""
    adrp x23, .words
    add x23, x23, :lo12:.words
    mov x2, #67
    mov x3, #83
    mov x19, #{stop}
    mov x24, #{start}
    mov x0, #{first}
    mov x1, x0
    {"b .inner" if mid else ""}
.Lrepeat92:
    mov x1, x0
.inner:
    mov x0, x23
    add x0, x0, x1, lsl #3
    ldr x0, [x0]
    mov x{slot}, x0
    mov x0, x20
    mov x12, x0
    mov x0, x{slot}
    fmov d0, x0
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    umov w0, v0.b[0]
    mov x1, x0
    mov x0, x12
    add x0, x0, x1
    mov x20, x0
    add x0, x24, #1
    mov x24, x0
    mov x1, x19
    cmp x0, x1
    b.lo .Lrepeat92
    b.ne vc_trap
    b.lo vc_trap
""" + "\n".join(after))

    def test_population_prefix_boundaries_and_register_state(self):
        for n in (1, 2, 7, 8, 9, 127, 128, *range(129, 138), 513):
            with self.subTest(n=n):
                image = self.word_loop(n)
                self.assertEqual(image.count(WIDE_POP), 1)
        for mid in (False, True):
            self.word_loop(209, first=2, mid=mid)
        self.assertNotIn(WIDE_POP, self.word_loop(199, alias=True))

    def test_population_prefix_fallbacks(self):
        # Force the vector and POPCNT guards to decline in turn. Neither
        # copy requires any feature the actual machine did not report.
        image = self.word_loop(241)
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "probe"
            for guard in ("f7 c1 00 40 00 00 0f 84", "f7 c1 00 00 80 00 0f 84"):
                test = bytes.fromhex(guard)
                self.assertEqual(image.count(test), 1)
                image = image.replace(test, test[:-2] + b"\x90\xe9")
                exe.write_bytes(image)
                exe.chmod(0o700)
                subprocess.run([exe], check=True, timeout=5)

    def byte_loop(self, n, needle, op, *, alias=False, start=0, first=None, mid=False, uniform=False,
                  mask=None, op_mask="and"):
        # Match every lane in alternating groups of sixteen, including
        # whole groups of 255 vectors before the final scalar iteration.
        raw = bytes(needle if uniform or (i // 16) % 3 != 1 else i & 255 for i in range(n + 1))
        expected = 13
        index = start
        current = start if first is None else first
        while index < n:
            last = raw[current]
            tested = last
            if mask is not None:
                tested = {"and": last & mask, "orr": last | mask, "eor": last ^ mask}[op_mask]
            hit = (tested == needle) == (op == "eq")
            if not alias:
                expected += hit
            index += 1 + int(alias and hit)
            current = index
        bitwise = "" if mask is None else f"movz x1, #{mask}\n    {op_mask} x0, x0, x1"
        count = "x21" if alias else "x20"
        return self.execute(f"""
    adrp x19, .sample
    add x19, x19, :lo12:.sample
    mov x23, #{n}
    mov x20, #13
    mov x21, #{start}
    mov x3, #91
    mov x4, #83
    mov x0, #{start if first is None else first}
    mov x1, x0
    {"b .mid" if mid else ""}
.Lrepeat881:
    mov x1, x0
.mid:
    mov x0, x19
    add x0, x0, x1
    ldrb w0, [x0]
    mov x24, x0
    mov x0, x24
    {bitwise}
    cmp x0, #{needle}
    cinc {count}, {count}, {op}
    add x0, x21, #1
    mov x21, x0
    mov x1, x23
    cmp x0, x1
    b.lo .Lrepeat881
    b.ne vc_trap
    cmp x0, x23
    b.ne vc_trap
    cmp x1, x23
    b.ne vc_trap
    cmp x21, x23
    b.ne vc_trap
    cmp x3, #91
    b.ne vc_trap
    cmp x4, #83
    b.ne vc_trap
    cmp x24, #{last}
    b.ne vc_trap
    mov x0, #{expected}
    cmp x20, x0
    b.ne vc_trap
    ret
    .section .rodata
    .byte 0
.sample:
    .byte {",".join(map(str, raw))}
    .text
""")

    def test_byte_counter_preserves_tail_and_flags(self):
        for size in (1, 15, 16, 17, 31, 32, 33, 255, 256, 4079, 4080, 4081, 4097, 8193):
            for op in ("eq", "ne"):
                with self.subTest(size=size, op=op):
                    image = self.byte_loop(size, (size * 15) & 255, op)
                    self.assertTrue(COUNT in image)

    def test_byte_counter_alternate_entries_and_full_lanes(self):
        for mid in (False, True):
            self.byte_loop(90, 1, "eq", start=4, first=19, mid=mid)
        for size in (4081, 4082, 8161, 8195):
            self.byte_loop(size, 255, "eq", uniform=True)

    def test_masked_byte_counts(self):
        for operator, mask, needle in (("and", 192, 128), ("and", 15, 2), ("orr", 32, 99),
                                       ("eor", 255, 0), ("and", 0, 0)):
            for size in (1, 16, 17, 33, 4081, 8195):
                for op in ("eq", "ne"):
                    with self.subTest(operator=operator, size=size, op=op, mask=mask):
                        image = self.byte_loop(size, needle, op, mask=mask, op_mask=operator)
                        self.assertTrue(COUNT in image)

    def test_masked_byte_counter_fallbacks(self):
        for mid in (False, True):
            self.byte_loop(90, 128, "ne", start=4, first=19, mid=mid, mask=192)
        self.byte_loop(8180, 128, "ne", uniform=True, mask=192)
        self.assertFalse(COUNT in self.byte_loop(50, 128, "ne", mask=192, alias=True))
        self.assertFalse(COUNT in self.byte_loop(55, 1, "eq", op_mask="orr", mask=256))

    def test_byte_counter_rejects_shared_induction(self):
        image = self.byte_loop(16, 10, "eq", alias=True)
        self.assertFalse(COUNT in image)

    def counted(self, body, before="", after="", count=5):
        return self.execute(f"""
    mov x7, #0
    mov x8, #{count}
    {before}
.Lrepeat21:
    {body}
    add x7, x7, #1
    cmp x7, x8
    b.lo .Lrepeat21
    b.ne vc_trap
    b.lo vc_trap
    {after}
""")

    def test_split_tail_preserves_back_edges_and_exit_flags(self):
        # A second JB after the equality arm, with a short jump around
        # that arm on exit. Both conditional edges return to the same CMP.
        marker = rb"(?s)\x0f\x82....\xeb.\x49\x83\xc1\x0b"
        for count, hit, edge, entry in ((1, 0, "", ""), (1, 7, "", ""), (9, 0, "", ""),
                                       (9, 4, "", ""), (9, 8, "", ""), (9, 0, "cbz x7, .other", ""),
                                       (9, 0, "", "b .other")):
            value = total = 0
            for i in range(count):
                matched = i == hit and (i != 0 or not (entry or edge))
                value = (value + (11 if matched else -1)) & MASK
                total = (total + value) & MASK
            check = []
            for reg, expected in ((19, value), (20, total)):
                check += load(2, expected) + [f"cmp x{reg}, x2", "b.ne vc_trap"]
            image = self.counted(f"""
    {edge}
    cmp x7, #{hit}
    b.ne .other
    add x19, x19, #11
    b .join
.other:
    sub x19, x19, #1
.join:
    add x20, x20, x19
""", f"mov x19, #0\nmov x20, #0\n{entry}", "\n".join(check), count)
            if edge:
                self.assertNotRegex(image, marker)
            else:
                self.assertRegex(image, marker)

    def test_split_tail_bounds_and_edge_over_join(self):
        # 16 additions in the first arm, 8 in the tail plus MOV, ADD,
        # CMP and JB give the largest permitted short exit (64 + 48).
        for left, tail, edge in ((16, 8, ""), (17, 8, ""), (16, 9, ""), (16, 8, "cbz x7, .after")):
            first = "add x19, x19, #11\n" * left
            shared = "add x20, x20, #1\n" * tail
            image = self.counted(f"""
    {edge}
    cmp x7, #0
    b.ne .other
    {first}
    b .join
.other:
    add x19, x19, #3
.join:
    {shared}
.after:
    mov x0, x19
""", "mov x19, #0\nmov x20, #0", f"""
    cmp x0, #{3 if edge else left * 11 + 3}
    b.ne vc_trap
    cmp x20, #{tail if edge else tail * 2}
    b.ne vc_trap
""", count=2)
            marker = rb"(?s)\x0f\x82....\xeb.\x49\x83\xc1\x0b"
            if left == 16 and tail == 8 and not edge:
                self.assertIn(bytes.fromhex("eb 70 49 83 c1 0b"), image)
            else:
                self.assertNotRegex(image, marker)

    def test_shifted_operand_keeps_both_temporaries_and_joins(self):
        for edge in ("", "cbz x7, .restore", "cbz x7, .operand", "cbz x7, .shift"):
            rhs = {"cbz x7, .restore": 7, "cbz x7, .operand": 71}.get(edge, 4)
            image = self.counted(f"""
    {edge}
    mov x12, x0
.shift:
    lsr x0, x0, #4
.operand:
    mov x1, x0
.restore:
    mov x0, x12
    eor x0, x0, x1
""", "mov x0, #71\nmov x1, #7\nmov x12, #29", f"""
    cmp x12, #{29 if edge else 71}
    b.ne vc_trap
    cmp x1, #{rhs}
    b.ne vc_trap
    cmp x0, #{(29 if edge else 71) ^ rhs}
    b.ne vc_trap
""", count=1)
            direct = bytes.fromhex("49 89 d8 48 89 de 48 c1 ee 04")
            self.assertEqual(direct in image, not edge)

    def test_copied_product_operand_live_or_entered(self):
        for edge, live in (("", False), ("", True), ("cbz x7, .mul", False)):
            image = self.counted(f"""
    {edge}
    mov x1, x19
.mul:
    mul x0, x0, x1
    lsr x0, x0, #1
    {"mov x20, x1" if live else ""}
    mov x1, x21
""", "mov x0, #13\nmov x1, #3\nmov x19, #7\nmov x20, #0\nmov x21, #91", f"""
    cmp x0, #{19 if edge else 45}
    b.ne vc_trap
    cmp x20, #{7 if live else 0}
    b.ne vc_trap
    cmp x1, #91
    b.ne vc_trap
""", count=1)
            self.assertEqual(bytes.fromhex("49 0f af d9") in image, not (edge or live))

    def test_indexed_load_with_alternate_address_and_base(self):
        for edge, value in (("", 17), ("cbz x7, .address", 13), ("cbz x7, .load", 11)):
            image = self.counted(f"""
    {edge}
    mov x0, x21
.address:
    add x0, x0, x1, lsl #3
.load:
    ldr x0, [x0]
""", """
    sub sp, sp, #32
    mov x0, sp
    add x21, sp, #8
    mov x1, #11
    str x1, [sp]
    mov x1, #13
    str x1, [sp, #8]
    mov x1, #17
    str x1, [sp, #16]
    mov x1, #1
""", f"""
    cmp x0, #{value}
    b.ne vc_trap
    cmp x1, #1
    b.ne vc_trap
    add sp, sp, #32
""", count=1)
            self.assertEqual(bytes.fromhex("49 8b 5c f5 00") in image, not edge)

    def test_commutative_frame_operand_keeps_store_and_entries(self):
        for op, edge, live, expected in (("eor", False, False, 6), ("sub", False, False, 2),
                                         ("eor", False, True, 6), ("eor", True, False, 4)):
            image = self.counted(f"""
    {"cbz x7, .use" if edge else ""}
    str x0, [x29, #8]
    mov x0, x20
    ldr x1, [x29, #8]
.use:
    {op} x0, x0, x1
    {"mov x21, x1" if live else ""}
    ldr x1, [x29, #0]
""", """
    sub sp, sp, #16
    mov x29, sp
    mov x20, #5
    mov x21, #0
    mov x0, #3
    mov x1, #7
    str x1, [x29, #0]
    str x1, [x29, #8]
""", f"""
    cmp x0, #{expected}
    b.ne vc_trap
    cmp x1, #7
    b.ne vc_trap
    cmp x21, #{3 if live else 0}
    b.ne vc_trap
    ldr x0, [x29, #8]
    cmp x0, #{7 if edge else 3}
    b.ne vc_trap
    add sp, sp, #16
""", count=1)
            direct = bytes.fromhex("48 89 5d 08 4c 31 e3")  # store RBX then XOR RBX,R12
            self.assertEqual(direct in image, not (edge or live) and op == "eor")

    def test_invariant_frame_operand_rejects_aliases_and_side_entries(self):
        for extra, expected, cached in (
            ("str x0, [x29, #16]", 75, True),
            ("str x0, [x29, #8]", 225, False),
            ("mov x1, x20\nstr x0, [x1]", 225, False),
            ("mov x21, x19", 75, False),
            ("add x29, x20, #8", 105, False),
            ("skip", 15, False),
        ):
            image = self.counted(f"""
    {"cbnz x7, .finish" if extra == "skip" else ""}
    ldr x1, [x29, #8]
    mul x0, x0, x1
    {extra if extra != "skip" else ""}
.finish:
    mov x1, #1
""", """
    sub sp, sp, #32
    mov x29, sp
    add x20, sp, #8
    mov x19, #61
    mov x0, #3
    mov x1, #5
    str x1, [x29, #8]
    mov x1, #7
    str x1, [x29, #24]
""", f"""
    cmp x0, #{expected}
    b.ne vc_trap
    cmp x19, #61
    b.ne vc_trap
    cmp x1, #1
    b.ne vc_trap
    add sp, sp, #32
""", count=2)
            # Push R9 and load it once from the invariant frame slot.
            self.assertEqual(bytes.fromhex("41 51 4c 8b 8d 08 00 00 00") in image, cached)

    def test_frame_store_forwarding(self):
        image = self.counted("""
    str x0, [x29, #8]
    mov x0, x19
    ldr x1, [x29, #8]
    add x0, x0, x1
    str x0, [x29, #0]
    ldr x0, [x29, #0]
    add x0, x0, #1
""", """
    sub sp, sp, #16
    mov x29, sp
    mov x19, #2
    mov x0, #3
""", """
    cmp x0, #18
    b.ne vc_trap
    cmp x1, #15
    b.ne vc_trap
    ldr x0, [x29, #8]
    cmp x0, #15
    b.ne vc_trap
    ldr x0, [x29, #0]
    cmp x0, #17
    b.ne vc_trap
    add sp, sp, #16
""")
        self.assertTrue(bytes.fromhex("48 89 5d 08 48 89 de 4c 89 cb") in image)

    def test_frame_forwarding_keeps_incoming_edges(self):
        for target in ("load", "move"):
            self.counted(f"""
    mov x0, #41
    b .{target}
    str x0, [x29, #8]
.move:
    mov x0, x19
.load:
    ldr x1, [x29, #8]
""", """
    sub sp, sp, #16
    mov x29, sp
    mov x19, #5
    mov x1, #7
    str x1, [x29, #8]
""", """
    cmp x1, #7
    b.ne vc_trap
    add sp, sp, #16
""")

    def test_frame_forwarding_keeps_register_and_slot_distinct(self):
        for slot, expected in ((8, 41), (0, 3)):
            self.counted(f"""
    str x0, [x29, #8]
    mov x0, x1
    ldr x1, [x29, #{slot}]
""", """
    sub sp, sp, #16
    mov x29, sp
    mov x0, #3
    str x0, [x29, #0]
    mov x1, #7
    mov x0, #41
""", f"""
    cmp x0, #7
    b.ne vc_trap
    cmp x1, #{expected}
    b.ne vc_trap
    add sp, sp, #16
""", count=1)

    def test_borrow_unused_x2_keeps_frame_and_restores_both_exits(self):
        for limit in (2, 4):
            image = self.execute(f"""
    sub sp, sp, #16
    mov x29, sp
    mov x2, #79
    mov x7, #0
    mov x8, #3
    mov x9, #7
    mov x10, #11
    mov x11, #{limit}
    mov x0, #9
    str x0, [x29, #8]
.Lrepeat182:
    ldr x0, [x29, #8]
    add x0, x0, x9
    add x0, x0, x10
    str x0, [x29, #8]
    add x7, x7, #1
    cmp x7, x11
    b.hs .checked
    cmp x7, x8
    b.lo .Lrepeat182
.checked:
    b.ne vc_trap
    b.lo vc_trap
    cmp x2, #79
    b.ne vc_trap
    cmp x7, #{min(limit, 3)}
    b.ne vc_trap
    mov x1, sp
    cmp x29, x1
    b.ne vc_trap
    ldr x0, [x29, #8]
    cmp x0, #{9 + 18*min(limit, 3)}
    b.ne vc_trap
    add sp, sp, #16
""")
            # Write X11 back from RDX and restore RDI on each exit.
            self.assertEqual(image.count(bytes.fromhex("66 4c 0f 6e d2 5f e9")), 2)

    def test_bounds_exit_restores_all_five_spills_flags_and_frame(self):
        image = self.execute("""
    sub sp, sp, #16
    mov x0, #1
    str x0, [sp]
    mov x0, #255
    str x0, [sp, #8]
    mov x29, #91
    mov x7, #0
    mov x8, #2
    mov x9, #7
    add x10, sp, #8
    mov x11, #80
.Lrepeat181:
    add x11, x11, #1
    and x1, x7, x9
    mov x0, x10
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .bad
    add x0, x0, x1
    mov x1, x0
    ldrb w0, [x0]
    add x0, x0, #3
    and x0, x0, #255
    strb w0, [x1]
    add x7, x7, #1
    cmp x7, x8
    b.lo .Lrepeat181
    b vc_trap
.bad:
    b.ne vc_trap
    b.lo vc_trap
    cmp x0, x10
    b.ne vc_trap
    cmp x1, #1
    b.ne vc_trap
    cmp x2, #1
    b.ne vc_trap
    cmp x7, #1
    b.ne vc_trap
    cmp x8, #2
    b.ne vc_trap
    cmp x9, #7
    b.ne vc_trap
    cmp x11, #82
    b.ne vc_trap
    cmp x29, #91
    b.ne vc_trap
    ldr x0, [sp, #8]
    cmp x0, #2
    b.ne vc_trap
    add sp, sp, #16
""")
        self.assertEqual(image.count(FIFTH), 2)

    def test_high_product_never_shares_fifth_spill(self):
        image = self.counted("""
    cmp x7, x8
    b.hs .bad
    umulh x9, x9, x10
    add x11, x11, #1
""", "mov x9, #5\nmov x10, #1\nmov x11, #7", """
    cmp x11, #12
    b.eq .done
.bad:
    b vc_trap
.done:
""")
        self.assertEqual(image.count(FIFTH), 0)

    def test_folded_integer_literals_and_width(self):
        for factor in (0, 0x7fffffff, 0x80000000, 0xffffffff, 1 << 63, MASK):
            seed = MASK-75
            final = seed
            for _ in range(9):
                final = (final*factor + 0x7fffffff) & MASK
            code = load(1, factor) + ["mul x0, x0, x1"] + load(1, 0x7fffffff)
            code += ["add x0, x0, x1", "mov x19, x0", "mov x2, x19", "sub x1, x7, #1"]
            check = load(4, final) + ["cmp x0, x4", "b.ne vc_trap", "cmp x2, x4",
                                      "b.ne vc_trap", "cmp x1, #7", "b.ne vc_trap"]
            image = self.counted("\n".join(code), "\n".join(load(0, seed)), "\n".join(check), 9)
            product = bytes.fromhex("48 69 db") + (factor & 0xffffffff).to_bytes(4, "little")
            self.assertEqual(product in image, factor <= 0x7fffffff or factor == MASK)
            self.assertIn(bytes.fromhex("48 81 c3 ff ff ff 7f"), image)

    def test_logical_register_loop_overlaps_and_high_bits(self):
        for op in ("orr", "eor"):
            for dest in (0, 1, 2):
                left = 0xff0000030000cbad
                right = 0x300000000000ecbd
                state = [left, right, 7]
                for _ in range(5):
                    a, b = state[:2]
                    state[dest] = (a ^ b) if op == "eor" else (a | b)
                init = load(0, left) + load(1, right) + ["mov x2, #7"]
                check = []
                for reg, value in enumerate(state):
                    check += load(4, value) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
                image = self.counted(f"{op} x{dest}, x0, x1", "\n".join(init), "\n".join(check))
                self.assertTrue(bytes.fromhex("49 83 c2 01 4d 39 da 0f 82") in image, (op, dest))

    def test_five_homes_keep_logical_operands_live(self):
        image = self.counted("""
    eor x11, x9, x11
    add x10, x10, x11
""", "mov x9, #7\nmov x10, #1\nmov x11, #3", """
    cmp x9, #7
    b.ne vc_trap
    cmp x10, #19
    b.ne vc_trap
    cmp x11, #4
    b.ne vc_trap
""")
        self.assertEqual(image.count(FIFTH), 1)

    def test_literal_live_or_entered_at_use(self):
        for prefix, suffix, result, literal in (("", "mov x2, x1", 59, 41),
                                                 ("b .use", "mov x1, #5", 97, 5)):
            image = self.counted(f"""
    {prefix}
    movz x1, #41
.use:
    sub x0, x0, x1
    {suffix}
""", "mov x0, #100\nmov x1, #3",
                f"cmp x0, #{result}\nb.ne vc_trap\ncmp x1, #{literal}\nb.ne vc_trap", 1)
            self.assertNotIn(bytes.fromhex("48 81 eb 29 00 00 00"), image)

    def test_copy_before_compare_requires_two_replacements(self):
        for limit in (1, 127, 128, 4095):
            signature = bytes.fromhex("49 83 f9") + bytes([limit]) if limit < 128 else (
                bytes.fromhex("49 81 f9") + limit.to_bytes(4, "little"))
            for value in (0, limit, MASK):
                code = f"""
    mov x0, x19
    cmp x0, #{limit}
    b.ne .other
    mov x0, x21
    b .done
.other:
    mov x0, x20
.done:"""
                init = load(19, value) + ["mov x20, #20", "mov x21, #21"]
                for live in (False, True):
                    expected = 21 if value == limit else (value if live else 20)
                    check = load(4, expected) + ["cmp x0, x4", "b.ne vc_trap"]
                    body = code.replace("mov x0, x20", "mov x1, x20") if live else code
                    image = self.counted(body, "\n".join(init), "\n".join(check))
                    self.assertEqual(signature in image, not live)

        # A local edge into CMP must compare the old temporary.
        body = "b .cmp\n" + code.replace("cmp x0", ".cmp:\ncmp x0")
        self.counted(body, "mov x0, #4095\nmov x19, #0\nmov x20, #20\nmov x21, #21",
                     "cmp x0, #21\nb.ne vc_trap", 1)

    def test_shift_choice_does_not_duplicate_the_test_copy(self):
        code = """
    mov x0, x19
.mask:
    and x0, x0, #1
    cbnz x0, .right
    mov x0, x19
    lsr x0, x0, #1
    mov x19, x0
    b .done
.right:
    mov x0, x19
    add x0, x0, x0, lsl #1
    add x0, x0, #1
    mov x19, x0
.done:"""
        select = bytes.fromhex("4b 8d 44 49 01 49 c1 e9 01 4c 0f 42 c8")
        for extra, expected in (("", 2), ("mov x0, #1\nb .mask\n", 13)):
            image = self.counted(extra + code, "mov x19, #4", f"cmp x19, #{expected}\nb.ne vc_trap", 1)
            if not extra:
                self.assertIn(select, image)
                self.assertNotIn(bytes.fromhex("4c 89 cb") + select, image)

    def test_copied_arithmetic_preserves_live_operands(self):
        for op, opcode in (("add", "01"), ("sub", "29")):
            for extra, branch in (("", ""), ("mov x2, x1", ""), ("", "b .op")):
                code = f"""
    mov x0, x19
    {branch}
    mov x1, x20
.op:
    {op} x0, x0, x1
    mov x19, x0
    {extra}
    add x20, x20, #1
    mov x1, x8
"""
                final = MASK-3
                for i in range(6):
                    rhs = (2 if i == 0 else 6) if branch else i+5
                    final = (final + (rhs if op == "add" else -rhs)) & MASK
                checks = load(4, final) + ["cmp x0, x4", "b.ne vc_trap", "cmp x19, x4",
                                          "b.ne vc_trap", "cmp x20, #11", "b.ne vc_trap",
                                          "cmp x1, #6", "b.ne vc_trap"]
                if extra:
                    checks.extend(["cmp x2, #10", "b.ne vc_trap"])
                init = load(19, MASK-3) + ["mov x20, #5", "mov x1, #2"]
                image = self.counted(code, "\n".join(init), "\n".join(checks), 6)
                signature = bytes.fromhex(f"4d {opcode} e1 4c 89 cb")
                self.assertEqual(signature in image, not (extra or branch))

    def test_adjusted_difference_reuses_sign_only_on_fallthrough(self):
        for a, b in [(5, 9), (MASK, 5), (9, 2), (1 << 63, 1), ((1 << 63) - 1, MASK)]:
            for jump in ("", "b .bias"):
                interim = a if jump else (a - b) & MASK
                adjusted = interim + (7 if interim >> 63 else 0)
                check = load(4, adjusted & MASK) + ["cmp x2, x4", "b.ne vc_trap"]
                init = load(0, a) + load(1, b)
                image = self.counted(f"""
    {jump}
    sub x0, x0, x1
.bias:
    asr x2, x0, #63
    add x2, x0, x2, lsr #61
""", "\n".join(init), "\n".join(check), 1)
                self.assertEqual(bytes.fromhex("48 8d 7b 07 48 29 f7 48 29 f3 48 0f 49 fb") in image, not jump)

    def test_parallel_bias_uses_wrapping_sign_and_preserves_aliases(self):
        for bits in (1, 3, 7, 8, 31, 32, 63):
            for left, right in ((0, 1), (MASK, 2), ((1 << 63)-1, MASK), (1 << 63, 1)):
                raw = (left - right) & MASK
                adjusted = (raw + ((1 << bits)-1 if raw >> 63 else 0)) & MASK
                quotient = (adjusted - ((adjusted >> 63) << 64)) >> bits
                for rhs in (1, 2):
                    # An alias of the temporary must be read before the bias.
                    code = f"""
    sub x0, x0, x{rhs}
    asr x2, x0, #63
    add x2, x0, x2, lsr #{64-bits}
    asr x20, x2, #{bits}
"""
                    check = []
                    for reg, want in ((0, raw), (2, adjusted), (20, quotient & MASK)):
                        check += load(4, want) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
                    image = self.counted(code, "\n".join(load(0, left) + load(rhs, right)),
                                         "\n".join(check), 1)
                    self.assertEqual(bytes.fromhex("48 29 f7 48 29 f3 48 0f 49 fb") in image,
                                     bits <= 31 and rhs == 1)

    def test_shifted_local_keeps_live_result_and_copy_entry(self):
        for shift in ("lsr", "asr"):
            word = (1 << 64) - 25
            result = (word if shift == "lsr" else -25) >> 3
            for edge, live in (("", False), ("", True), ("cbz x7, .copy", False)):
                body = f"""
    {edge}
    {shift} x0, x2, #3
.copy:
    mov x20, x0
    {"mov x9, x0" if live else "mov x0, x19"}
"""
                want = 7 if edge else result & MASK
                check = load(4, want) + ["cmp x20, x4", "b.ne vc_trap"]
                if live:
                    check += ["cmp x9, x4", "b.ne vc_trap"]
                else:
                    check += ["cmp x0, #8", "b.ne vc_trap"]
                init = load(2, word) + ["mov x0, #7", "mov x19, #8"]
                image = self.counted(body, "\n".join(init), "\n".join(check), 1)
                modrm = "fc" if shift == "asr" else "ec"
                self.assertEqual(bytes.fromhex(f"49 89 fc 49 c1 {modrm} 03") in image,
                                 not edge and not live)

    def test_adjusted_steps_and_magnitude_preserve_loop_state(self):
        for bits in (1, 4, 17, 31):
            body = f"""
    mov x0, x21
    mov x1, x22
    sub x0, x0, x1
    asr x2, x0, #63
    add x2, x0, x2, lsr #{64-bits}
    asr x0, x2, #{bits}
    mov x20, x0
    mov x0, x22
    mov x1, x20
    add x0, x0, x1
    mov x22, x0
    mov x0, x20
    movz x1, #0
    cmp x0, x1
    b.ge .positive
    mov x0, x19
    mov x1, x20
    neg x1, x1
    add x0, x0, x1
    mov x19, x0
    b .done
.positive:
    mov x0, x19
    mov x1, x20
    add x0, x0, x1
    mov x19, x0
.done:
    mov x0, x22
    add x21, x21, #37
"""
            for start, target in ((0, 0), (111, MASK - 2), (MASK, 1 << 63), (1 << 63, 0)):
                total = MASK - 17
                pos = start
                init = load(19, total) + load(21, target) + load(22, start)
                for _ in range(13):
                    diff = (target - pos) & MASK
                    diff -= (diff >> 63) << 64
                    adjusted = diff + ((1 << bits)-1 if diff < 0 else 0)
                    step = (abs(diff) >> bits) * (-1 if diff < 0 else 1)
                    pos = (pos + step) & MASK
                    total = (total + abs(step)) & MASK
                    target = (target + 37) & MASK
                checks = []
                for reg, want in ((0, pos), (1, abs(step)), (2, adjusted & MASK), (19, total),
                                  (20, step & MASK), (21, target), (22, pos)):
                    checks += load(4, want) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
                image = self.counted(body, "\n".join(init), "\n".join(checks), 13)
                self.assertIn(bytes.fromhex("48 29 cf 48 29 cb 48 0f 49 fb"), image)
                self.assertIn(bytes.fromhex("48 f7 de 49 0f 48 f4 49 01 f1"), image)

    def test_direct_counter_preserves_entries_operands_and_exit_flags(self):
        for edge in ("", "cbz x7, .save", "cbz x7, .bound", "cbz x7, .compare",
                     "mov x2, x0", "mov x2, x1", "alias"):
            alias = edge == "alias"
            live = {"mov x2, x0": 3, "mov x2, x1": 4}.get(edge)
            check = f"cmp x2, #{live}\n    b.ne vc_trap" if live else ""
            stop = 1 if alias else 4
            index = 0 if edge in ("cbz x7, .bound", "cbz x7, .compare") else stop
            image = self.execute(f"""
    mov x0, #0
    mov x1, #0
    mov x7, #0
    mov x8, #4
    mov x19, #4
    mov x20, #4
.Lrepeat52:
    {edge if live else ""}
    mov x0, x19
    mov x1, x20
    {edge if edge.startswith("cbz") else ""}
    add x0, x7, #1
.save:
    mov x7, x0
.bound:
    mov x1, x{7 if alias else 8}
.compare:
    cmp x0, x1
    b.lo .Lrepeat52
    b.ne vc_trap
    b.lo vc_trap
    cmp x0, #{stop}
    b.ne vc_trap
    cmp x1, #{stop}
    b.ne vc_trap
    cmp x7, #{index}
    b.ne vc_trap
    {check}
    mov x0, #0
""")
            self.assertEqual(bytes.fromhex("49 83 c2 01 4d 39") in image, not edge)

        image = self.execute("""
    mov x7, #0
    mov x8, #300
.Lrepeat53:
    mov x0, x7
    mov x1, x8
    add x0, x7, #128
    mov x7, x0
    mov x1, x8
    cmp x0, x1
    b.lt .Lrepeat53
    b.le vc_trap
    b.lo vc_trap
    cmp x0, #384
    b.ne vc_trap
    cmp x7, #384
    b.ne vc_trap
    cmp x1, #300
    b.ne vc_trap
    mov x0, #0
""")
        self.assertIn(bytes.fromhex("49 81 c2 80 00 00 00 4d 39 da 0f 8c"), image)

    def test_bias_follows_conditional_negation(self):
        for val in [-5, 5]:
            check = "cmp x2, #5\nb.ne vc_trap"
            self.counted("""
    cmp x0, #0
    b.ge .positive
    neg x0, x0
    asr x2, x0, #63
    add x2, x0, x2, lsr #61
    b .done
.positive:
    asr x2, x0, #63
    add x2, x0, x2, lsr #61
.done:
""", "\n".join(load(0, val & MASK)), check, 1)


    def recurrence(self, seed, start, length, mask, bias, multiplier, *, change="", fault=False, take=True):
        stop = start + length
        code = load(20, seed) + load(19, start) + load(23, stop)
        for i in range(start, stop):
            value = (seed * multiplier + i) & MASK
            divisor = (i & mask) + bias
            quotient, seed = divmod(value, divisor) if divisor else (0, value)
        check = ["b.ne vc_trap"]
        for reg, expected in ((0, seed), (1, stop), (2, quotient), (12, value),
                              (19, stop), (20, seed), (23, stop)):
            check += load(7, expected) + [f"cmp x{reg}, x7", "b.ne vc_trap"]
        body = f"""
.Lrepeat43:
    mov x0, x20
    movz x1, #{multiplier}
    madd x0, x0, x1, x19
    mov x12, x0
    mov x0, x19
    and x0, x0, #{mask}
    add x0, x0, #{bias}
    mov x1, x0
    mov x0, x12
    udiv x2, x0, x1
    msub x0, x2, x1, x0
    mov x20, x0
    add x19, x19, #1
    mov x1, x23
    cmp x19, x1
    b.lo .Lrepeat43
"""
        if change:
            body = body.replace("mov x0, x12", change)
        image = self.execute("\n".join(code) + body + "\n".join(check))
        pattern = bytes.fromhex("48 0f af fe 48 01 f8 48 f7 e1")
        if fault:
            # Subtract the state term instead of adding it. Only a
            # taken prefix should observe this planted machine error.
            self.assertEqual(image.count(pattern), 1)
            with tempfile.TemporaryDirectory() as work:
                probe = Path(work) / "fault"
                probe.write_bytes(image.replace(pattern, pattern.replace(b"\x01", b"\x29")))
                probe.chmod(0o700)
                result = subprocess.run([probe], capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 70 if take else 0)
        return pattern in image

    def test_masked_recurrence(self):
        for length in (1, 2, 7, 8, 9, 1024, 80000):
            self.assertTrue(self.recurrence(MASK-7, 37, length, 255, 91, 65535))
        for bias in (0, 1, 4095):
            self.assertEqual(self.recurrence(1 << 63, 0, 18000, 127, bias, 13), bias != 0)
        bound = MASK // (511 + 7) - (511 + 6) * 29
        for stop in (bound, bound + 1, MASK):
            self.assertTrue(self.recurrence(123, stop - 20000, 20000, 511, 7, 29,
                                            fault=True, take=stop <= bound))
        self.assertFalse(self.recurrence(971, 3, 512, 127, 5, 23, change="add x0, x12, #0"))
        self.assertFalse(self.recurrence(12, 0, 100, 0x7fffffff, 107, 65535))
        self.assertTrue(self.recurrence(991, 37, 10000, 0x3fc0, 1, 51, fault=True))

    def test_masked_divisor_proof(self):
        for delta, jump in [(1, ""), (0, ""), (37, "b .divide"), (37, "b .add")]:
            for seed in [0, MASK, 257]:
                init = load(0, seed) + load(1, 0) + load(19, MASK - 2)
                denom = (seed if jump else seed & 255) + delta
                denom = 0 if jump == "b .divide" else denom & MASK
                dividend = seed if jump == "b .divide" else MASK - 2
                q, r = divmod(dividend, denom) if denom else (0, dividend)
                check = load(4, r) + ["cmp x0, x4", "b.ne vc_trap"]
                check += load(4, q) + ["cmp x2, x4", "b.ne vc_trap"]
                image = self.counted(f"""
    {jump}
    and x0, x0, #255
.add:
    add x0, x0, #{delta}
    mov x1, x0
    mov x0, x19
.divide:
    udiv x2, x0, x1
    msub x0, x2, x1, x0
""", "\n".join(init), "\n".join(check), 1)
                self.assertIn(DIV, image)
                self.assertEqual(bytes.fromhex("48 31 ff 48 85 f6 0f 84") in image, bool(jump or not delta))


    def test_signed_bias_retains_adjusted_word(self):
        for bits in (1, 3, 31, 32, 63):
            for value in (0, 7, -1, -8, -(1 << 63), (1 << 63)-1):
                adjusted = value + ((1 << bits)-1 if value < 0 else 0)
                final = adjusted >> bits
                body = f"""
    asr x2, x0, #63
    add x2, x0, x2, lsr #{64-bits}
    asr x0, x2, #{bits}"""
                check = load(4, adjusted & MASK) + ["cmp x2, x4", "b.ne vc_trap"]
                check += load(4, final & MASK) + ["cmp x0, x4", "b.ne vc_trap"]
                image = self.counted(body, "\n".join(load(0, value & MASK)), "\n".join(check), 1)
                self.assertEqual(bytes.fromhex("48 85 db 48 0f 49 fb") in image, bits <= 31)

    def test_signed_bias_preserves_entry_and_original_operand(self):
        image = self.counted("""
    b .enter
    asr x2, x0, #63
.enter:
    add x2, x0, x2, lsr #61
""", "mov x0, #17\nmov x2, #-1", "cmp x2, #24\nb.ne vc_trap", 1)
        self.assertNotIn(bytes.fromhex("48 85 db 48 0f 49 fb"), image)
        self.counted("""
    asr x0, x0, #63
    add x0, x0, x0, lsr #61
""", "mov x0, #-85", "cmp x0, #6\nb.ne vc_trap", 1)

    def test_multiway_join_and_external_entry(self):
        for start in ("", "b .odd"):
            image = self.counted("""
    mov x0, x9
    and x0, x0, #1
    cbnz x0, .odd
    lsr x9, x9, #1
    b .done
.odd:
    mov x0, x9
    add x0, x0, x0, lsl #1
    add x9, x0, #1
.done:
""", f"mov x9, #7\n    {start}", "cmp x9, #52\n    b.ne vc_trap")
            self.assertIn(EXIT, image)

    def test_counter_exit_preserves_previous_flags(self):
        self.execute("""
    mov x5, #3
    mov x3, #27
    mov x2, #5
    cmp x3, x2
.Lfields2:
    add x0, x2, #17
    add x0, x0, x3, lsr #3
    and x2, x0, #255
    add x3, x3, x2
    sub x5, x5, #1
    cbnz x5, .Lfields2
    b.ls vc_trap
    cmp x3, #177
    b.ne vc_trap
""")

    def test_masked_sum_keeps_last_iteration_and_every_output(self):
        for start, n in [(5, 1), (0, 15), (1, 16), (4, 17), (8, 24), (10, 87),
                         (MASK - 999, 999), (MASK - 128, 128)]:
            seed = MASK - 17
            terms = [((j * 33 + 7) & 7) * 13 for j in range(start, start + n)]
            total = (seed + sum(terms)) & MASK
            code = load(19, start) + load(8, start + n) + load(20, seed)
            code += """
    mov x7, #7
.Lrepeat170:
    movz x0, #33
    madd x0, x19, x0, x7
    and x0, x0, #7
    movz x1, #13
    mul x0, x0, x1
    mov x12, x20
    add x0, x0, x12
    mov x20, x0
    add x19, x19, #1
    mov x1, x8
    cmp x19, x1
    b.lo .Lrepeat170
    b.ne vc_trap
    b.lo vc_trap
""".strip().splitlines()
            for reg, value in [(0, total), (20, total), (19, start+n), (1, start+n),
                               (8, start+n), (12, total-terms[-1]), (7, 7)]:
                code += load(2, value) + [f"cmp x{reg}, x2", "b.ne vc_trap"]
            image = self.execute("\n".join(code))
            self.assertIn(bytes.fromhex("48 ff c8 48 c1 e8 03 48 83 f8 01"), image)

    def test_masked_sum_requires_pure_periodic_increment(self):
        for extra in ("add x0, x0, x19", "add x0, x0, x8", "add x7, x7, #1",
                      "add x0, x0, x20", "add x0, x0, x1"):
            image = self.execute(f"""
    mov x19, #0
    mov x20, #10
    mov x7, #1
    mov x8, #47
    mov x1, #0
.Lrepeat171:
    and x0, x19, #7
    {extra}
    add x0, x20, x0
    mov x20, x0
    add x19, x19, #1
    mov x1, x8
    cmp x19, x1
    b.lo .Lrepeat171
    b.ne vc_trap
""")
            self.assertNotIn(bytes.fromhex("48 ff c8 48 c1 e8 03 48 83 f8 01"), image)

    def test_conditional_negation_preserves_wrapping(self):
        for value in (0, 6, MASK, 1 << 63):
            init = load(3, value) + ["mov x0, #0"]
            expected = min(value, -value & MASK)
            check = load(4, expected) + ["cmp x0, x4", "b.ne vc_trap"]
            image = self.counted("""
    cmp x3, #0
    b.ge .positive
    mov x1, x3
    neg x1, x1
    add x0, x0, x1
    b .done
.positive:
    mov x1, x3
    add x0, x0, x1
.done:
""", "\n".join(init), "\n".join(check), 1)
            self.assertIn(bytes.fromhex("48 0f 4c c6 48 01 c0 48 29 c6"), image)

    def test_staged_signed_magnitude_and_alternate_entries(self):
        body = """
    mov x0, x20
.zero:
    movz x1, #0
    cmp x0, x1
    b.{cond} .plain
    mov x0, x19
    mov x1, x20
.negative:
    neg x1, x1
    add x0, x0, x1
    mov x19, x0
    b .done
.plain:
    mov x0, x19
    mov x1, x20
    add x0, x0, x1
    mov x19, x0
.done:
"""
        for cond in ("ge", "gt", "lt", "le"):
            for value in (0, 7, MASK, 1 << 63, (1 << 63) - 1):
                sign = 1 if cond in ("ge", "gt") else -1
                term = (sign * min(value, -value & MASK)) & MASK
                total = (MASK - 8 + term * 3) & MASK
                init = load(19, MASK - 8) + load(20, value)
                check = []
                for reg, want in ((0, total), (1, term), (19, total), (20, value)):
                    check += load(2, want) + [f"cmp x{reg}, x2", "b.ne vc_trap"]
                image = self.counted(body.format(cond=cond), "\n".join(init), "\n".join(check), 3)
                select = "48" if sign == 1 else "49"
                self.assertIn(bytes.fromhex(f"48 f7 de 49 0f {select} f4"), image)

        # Enter each skipped region with independent temporaries.
        init = "mov x19, #10\nmov x20, #5\nmov x0, #9\nmov x1, #3"
        for label, want in (("zero", 15), ("negative", 6), ("plain", 15)):
            edge = f"cbz x7, .{label}\n"
            image = self.counted(edge + body.format(cond="ge"), init, f"cmp x19, #{want}\nb.ne vc_trap", 1)
            self.assertNotIn(bytes.fromhex("48 f7 de 49 0f 48 f4"), image)

    def test_upper_product_select_and_wide_immediate(self):
        body = "\n".join(load(3, MASK)) + """
    umulh x4, x3, x3
    cmp x7, #2
    csel x4, x3, x4, lo
    asr x0, x4, #1
    sub x4, x0, x4
"""
        for count, value in [(2, 0), (3, 1)]:
            image = self.counted(body, "mov x29, #97", f"""
    cmp x29, #97
    b.ne vc_trap
    cmp x4, #{value}
    b.ne vc_trap
""", count)
            self.assertIn(EXIT, image)

    def test_remainder_has_both_outputs_and_zero_divisor(self):
        for value, divisor in [(123, 0), (13, 5), (MASK, 65535), (MASK, MASK), (0, 7)]:
            q, r = divmod(value, divisor) if divisor else (0, value)
            init = load(0, value) + load(1, divisor)
            check = load(3, q) + ["cmp x2, x3", "b.ne vc_trap"] + load(3, r) + [
                "cmp x0, x3", "b.ne vc_trap"]
            image = self.counted("udiv x2, x0, x1\n    msub x0, x2, x1, x0",
                                 "\n".join(init), "\n".join(check), 1)
            self.assertIn(DIV, image)

    def test_entering_remainder_or_flag_consumer_uses_fallback(self):
        image = self.counted("""
    b .calc
    udiv x2, x0, x1
.calc:
    msub x0, x2, x1, x0
""", "mov x0, #27\nmov x1, #3\nmov x2, #4", "cmp x0, #15\nb.ne vc_trap", 1)
        self.assertNotIn(DIV, image)
        self.counted("""
    cmp x7, #1
    b.ne .choose
    cmp x7, #2
.choose:
    csel x0, x7, x8, lo
""", "", "cmp x0, #5\nb.ne vc_trap")


if __name__ == "__main__":
    unittest.main()
