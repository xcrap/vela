"""Native compare/branch fusion must retain every alternate entry and NZCV use."""
import platform
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LINKER = ROOT / ".build/x86_64/vela-core-link"
CORE = ROOT / "packages/vela/bootstrap/core"


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class Comparisons(unittest.TestCase):
    def execute(self, body, status=0, *, replace=None):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            kernel = folder / "kernel.s"
            kernel.write_bytes(b"".join((CORE / f"{name}.s").read_bytes() for name in
                                        ("program", "kernel", "collections", "io", "values", "checks")))
            if replace is not None:
                runtime = kernel.read_bytes()
                self.assertEqual(runtime.count(replace[0]), 1)
                kernel.write_bytes(runtime.replace(*replace))
            source = folder / "probe.s"
            source.write_text(".text\nvc_main:\n" + body + "\n    ret\n")
            exe = folder / "probe"
            subprocess.run([LINKER, source, "-o", exe, "--kernel", kernel], check=True, timeout=30)
            exe.chmod(0o700)
            result = subprocess.run([exe], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)
            return exe.read_bytes()

    def test_checked_word_reduction(self):
        def loop(step, limit, modify=False, op="eor"):
            body = f"""
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #99
    bl vc_bytes
    mov x21, x0
    mov x19, #1
    mov x20, #17
    mov x22, #{limit}
    mov x23, #3
    mov x0, #19
    strb w0, [x21, #9]
    strb w0, [x21, #57]
.Lcore_word_fold:
    mov x0, x19
    add x0, x0, #{step}
    mov x1, x22
    cmp x0, x1
    b.hi .Lfold_done
    mov x0, x20
"""
            for offset in range(0, step, 8):
                body += """    str x0, [sp, #-16]!
    mov x0, x21
    mov x12, x0
    mov x0, x19
"""
                if offset:
                    body += "    add x0, x0, #8\n"
                body += """    mov x1, x0
    mov x0, x12
    bl vc_little64
    mov x1, x0
    ldr x0, [sp], #16
    eor x0, x0, x1
    mov x1, x23
    mul x0, x0, x1
    mov x20, x0
"""
            h = 17
            end = 1 + max(0, (limit - 1) // step) * step
            for i in range(1, end, 8):
                word = 19 if i in (9, 57) else 0
                next_h = {"eor": h ^ word, "sub": h - word, "add": h + word,
                          "and": h & word, "orr": h | word}[op]
                h = next_h * 3 & 0xffffffffffffffff
            body = body.replace("    eor x0, x0, x1", f"    {op} x0, x0, x1")
            if modify:
                body = body.replace("    mov x1, x23", "    mov x1, #3", 1)
            return body + f"""    mov x0, x19
    add x0, x0, #{step}
    mov x19, x0
    b .Lcore_word_fold
.Lfold_done:
    b.ls vc_trap
    cmp x19, #{end}
    b.ne vc_trap
    movz x0, #{h & 65535}
    movk x0, #{(h >> 16) & 65535}, lsl #16
    movk x0, #{(h >> 32) & 65535}, lsl #32
    movk x0, #{h >> 48}, lsl #48
    cmp x20, x0
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
        pattern = bytes.fromhex("4d 33 1c 02 4c 0f af da")
        for step in (8, 16):
            for limit in (0, 1, step + 1, 2 * step + 1, 85, 99):
                self.assertIn(pattern, self.execute(loop(step, limit)))
            self.assertNotIn(pattern, self.execute(loop(step, 99, modify=True)))
            self.execute(loop(step, 113), status=70)
            for op in ("add", "sub", "and", "orr"):
                self.execute(loop(step, 97, op=op))

    def test_grouped_stack_pairs(self):
        # The alternate path skips the first save and last restore. A
        # branch into the middle of either group must use its incoming SP.
        body = """
    mov x19, #5
    mov x20, #6
    mov x22, #7
    mov x27, #8
    mov x10, sp
    cmp x19, #5
    mov x11, #{skip}
    cbnz x11, .Lsecond
    stp x29, x30, [sp, #-16]!
.Lsecond:
    stp x19, x20, [sp, #-16]!
    stp x22, x27, [sp, #-16]!
    mov x19, #0
    mov x20, #0
    mov x22, #0
    mov x27, #0
    cbnz x11, .Lpop
    stp xzr, xzr, [sp, #-16]!
    ldp xzr, xzr, [sp], #16
.Lpop:
    ldp x22, x27, [sp], #16
    ldp x19, x20, [sp], #16
    cbnz x11, .Lcheck
    ldp x29, x30, [sp], #16
.Lcheck:
    b.ne vc_trap
    mov x12, sp
    cmp x10, x12
    b.ne vc_trap
    cmp x19, #5
    b.ne vc_trap
    cmp x20, #6
    b.ne vc_trap
    cmp x22, #7
    b.ne vc_trap
    cmp x27, #8
    b.ne vc_trap
"""
        for skip in (0, 1):
            code = self.execute(body.format(skip=skip))
            # X19 and X20 followed immediately by X22 and the banked
            # X27. No intermediate LEA for the second save.
            self.assertIn(bytes.fromhex("4d 89 4e e0 4d 89 66 e8 66 4d 0f 7e 5e d0"), code)
            self.assertIn(bytes.fromhex("4d 8b 4e 20 4d 8b 66 28 4d 8d 76 30"), code)

    def test_grouped_stack_returns(self):
        # A nested call replaced X30. The final LDP must publish the
        # original link register even on the forwarded return path.
        # Also enter the last LDP and the RET as independent suffixes.
        for alternate in (0, 1):
            body = f"""
    stp x29, x30, [sp, #-16]!
    mov x22, sp
    mov x19, #37
    mov x20, #{alternate}
    bl .wrapper
    b.ne vc_trap
    cmp x30, x21
    b.ne vc_trap
    cmp x19, #37
    b.ne vc_trap
    mov x0, sp
    cmp x0, x22
    b.ne vc_trap
    bl .direct
    ldp x29, x30, [sp], #16
    ret
.wrapper:
    mov x21, x30
    stp x29, x30, [sp, #-16]!
    stp x19, x20, [sp, #-16]!
    mov x19, #0
    bl .leaf
    cmp x19, #0
    cbz x20, .normal
    ldp x19, x20, [sp], #16
    b .last
.normal:
    ldp x19, x20, [sp], #16
.last:
    ldp x29, x30, [sp], #16
.direct:
    ret
.leaf:
"""
            marker = bytes.fromhex("49 8b 4e 18 49 89 8f f0 00 00 00 4d 8d 76 20 ff e1")
            fast = self.execute(body)
            plain = self.execute(body.replace(".direct:", ".direct:\n    nop"))
            self.assertEqual(fast.count(marker), plain.count(marker) + 1)

    def test_text_copy_layout_guards(self):
        # Custom kernels with identical labels but changed instructions
        # must retain their own copy, append and join implementations.
        managed = ".Lmanaged_pair_scans:\nret"
        copy = bytes.fromhex("0f b7 06 66 89 03")
        push = bytes.fromhex("4c 89 13 48 8b 5b 10")
        join = bytes.fromhex("4b 8b 14 d1 48 03 42 f8")
        for old, new, skipped in (
            (b".Kcopy_one:\n    tbz x2, #0", b".Kcopy_one:\n    tbz x2, #1", (copy, push, join)),
            (b"adds x11, x9, x2", b"adds x11, x9, x3", (push,)),
            (b".Vjoin_copy:\n    ldr x1,", b".Vjoin_copy:\n    ldr x2,", (join,)),
        ):
            image = self.execute(managed, replace=(old, new))
            for pattern in skipped:
                self.assertNotIn(pattern, image)

    def test_sse_word_count_carries_separators_across_blocks(self):
        # Every byte, not only printable ASCII. Vary all block boundaries,
        # including a word that spans the last block and the scalar tail.
        cases = [bytes(range(256)) + bytes(reversed(range(256)))]
        for n in range(65):
            cases.extend((b"a" * n, b" " * n, b"word " * (n // 5) + b"x" * (n % 5),
                          b"x" * n + b"\t\n\v\f\r\x0e \x08" + b"y" * 17))
        code = [".Lmanaged_pair_scans:", "stp x29, x30, [sp, #-16]!"]
        data = []
        for i, raw in enumerate(cases):
            data += [f".quad {len(raw)}", f".sample{i}:",
                     ".byte " + ", ".join(map(str, raw + b"\x00"))]
            code += [f"adrp x0, .sample{i}", f"add x0, x0, :lo12:.sample{i}",
                     "bl user_9600_scan_words", f"cmp x0, #{len(raw.split())}", "b.ne vc_trap"]
        code += ["ldp x29, x30, [sp], #16", "ret", "user_9600_scan_words:", "b vc_trap",
                 ".section .rodata", *data, ".text"]
        self.execute("\n".join(code))
        self.execute("b user_9600_scan_words\nuser_9600_scan_words:\nret")

    def test_text_validation_at_ascii_boundaries(self):
        # Include every position within two unaligned SSE blocks, valid
        # multi-byte scalars crossing their ends, and broken sequences.
        cases = [(b"a" * n, True) for n in range(34)]
        for i in range(32):
            for token, valid in ((b"\0", False), (b"\x80", False),
                                 (b"\xf0\x9f\x8c\x8a", True), (b"\xe2", False)):
                cases.append((b"x" * i + token + b"Y" * 34, valid))
        # Large borrowed ranges. Check NULs in the first, interior and
        # overlapping last blocks separately from invalid UTF-8. Leave a
        # complete scalar at the end for each of the four possible widths.
        for n in (4095, 4096, 4097, 4159, 4160, 4161):
            for token in (b"x", "ñ".encode(), "海".encode(), "🌊".encode()):
                cases.append((b"t" * (n - len(token)) + token, True))
        for at in (0, 31, 63, 128, 4095, 4118):
            for token in (b"\0", b"\xed\xa0\x80", b"\xc0\x80", b"\x80", b"\xf4\x90\x80\x80"):
                cases.append((b"a" * at + token + b"b" * (4118 - at), False))
        cases += [(b"a" * 4128 + b"\xf0\x9f", False), ("雪".encode() * 2048, True)]
        code = [".Lmanaged_pair_scans:", "    stp x29, x30, [sp, #-16]!"]
        data = []
        for i, (raw, valid) in enumerate(cases):
            data.extend(["    .p2align 3", f"    .quad {len(raw)}", f".sample{i}:",
                         "    .byte " + ", ".join(map(str, raw + b"\x00"))])
            code.extend([f"    adrp x0, .sample{i}", f"    add x0, x0, :lo12:.sample{i}",
                         "    mov x19, x0", "    bl vc_as_text", "    ldp x0, x1, [x0]"])
            if valid:
                code.extend(["    cbnz x1, vc_trap", "    mov x1, x19",
                             "    bl vc_equal", "    cbz x0, vc_trap"])
            else:
                code.append("    cbz x1, vc_trap")
        code.extend(["    ldp x29, x30, [sp], #16", "    ret",
                     "    .section .rodata", *data, "    .text"])
        image = self.execute("\n".join(code))
        self.assertTrue(bytes.fromhex("66 0f 64 c1 66 0f d7 c0") in image)

        self.assertIn(bytes.fromhex("c5 d5 da 2f"), image)  # packed NUL check

    def test_float_pairs_keep_bits_and_flags(self):
        for op, value in (("fadd", 0x401c), ("fsub", 0x4008), ("fmul", 0x4024), ("fdiv", 0x4004)):
            body = f"""
    movz x0, #0x4014, lsl #48
    movz x1, #0x4000, lsl #48
    cmp x0, x1
    fmov d0, x0
    fmov d1, x1
    {op} d0, d0, d1
    fmov x0, d0
    b.ls vc_trap
    fmov x2, d0
    fmov x3, d1
    cmp x3, x1
    b.ne vc_trap
    cmp x2, x0
    b.ne vc_trap
    movz x4, #{value}, lsl #48
    cmp x0, x4
    b.ne vc_trap
"""
            image = self.execute(body)
            code = {"fadd": "58", "fsub": "5c", "fmul": "59", "fdiv": "5e"}[op]
            self.assertTrue(bytes.fromhex(f"f2 0f {code} c1") in image, op)

    def test_float_chain_keeps_both_inputs_and_visible_copies(self):
        image = self.execute("""
    mov x0, #9
    cmp x0, #8
    ucvtf d0, x0
    fmov x0, d0
    fmov d0, x0
    fsqrt d0, d0
    fmov x0, d0
    mov x10, x0
    mov x27, x10
    movz x0, #0x4010, lsl #48
    mov x19, x0
    mov x0, x27
    mov x1, x19
    fmov d0, x0
    fmov d1, x1
    fsub d0, d0, d1
    fmov x0, d0
    mov x1, x0
    mov x0, x10
    fmov d0, x0
    fmov d1, x1
    fdiv d0, d0, d1
    fmov x0, d0
    fmov d0, x0
    fcvtzs x0, d0
    b.ls vc_trap
    add x0, x0, #3
    cbnz x0, vc_trap
    fmov x2, d0
    fmov x3, d1
    movz x4, #0xc008, lsl #48
    cmp x2, x4
    b.ne vc_trap
    movz x4, #0xbff0, lsl #48
    cmp x3, x4
    b.ne vc_trap
    cmp x1, x4
    b.ne vc_trap
    movz x4, #0x4008, lsl #48
    cmp x10, x4
    b.ne vc_trap
    cmp x27, x4
    b.ne vc_trap
    movz x4, #0x4010, lsl #48
    cmp x19, x4
    b.ne vc_trap
""")
        # No D0 spill or reload between division and the final truncation.
        self.assertIn(bytes.fromhex("f2 0f 5e c1 f2 41 0f 11 87 00 01 00 00 f2 48 0f 2c c0"), image)

    def test_float_chain_aliases_and_overwrites(self):
        # Copy into every class of register. Replace the first operand
        # while the second still holds a copy of the previous result.
        lines = []
        for reg in (2, 5, 12, 14, 19, 21, 24, 28):
            lines.append(f"""
    mov x0, #3
    ucvtf d0, x0
    fmov x0, d0
    mov x{reg}, x0
    mov x1, x{reg}
    movz x0, #0x4010, lsl #48
    fmov d0, x0
    fmov d1, x1
    fsub d0, d0, d1
    fmov x0, d0
    mov x1, x0
    movz x1, #0x4000, lsl #48
    fmov d0, x0
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    cmp x0, x1
    b.ne vc_trap
    movz x0, #0x4008, lsl #48
    cmp x{reg}, x0
    b.ne vc_trap
""")
        self.execute("".join(lines))

    def test_float_chain_alternate_entries(self):
        for entry, result in ((0, 6), (1, 10), (2, 15), (3, 9)):
            jump = f"b .part{entry}" if entry else ""
            self.execute(f"""
    mov x0, #3
    ucvtf d0, x0
    movz x0, #0x4014, lsl #48
    movz x1, #0x4008, lsl #48
    {jump}
    mov x0, #3
    ucvtf d0, x0
    fmov x0, d0
.part1:
    movz x1, #0x4000, lsl #48
.part2:
    fmov d0, x0
.part3:
    fmov d1, x1
    fmul d0, d0, d1
    fmov x0, d0
    fmov d0, x0
    fcvtzu x0, d0
    cmp x0, #{result}
    b.ne vc_trap
""")

    def test_float_alternate_entries(self):
        # Enter at each interior instruction. The input X0/X1 intentionally
        # disagrees with the initial D0/D1 values at the skipped moves.
        for enter, expected in ((1, 7), (2, 8), (3, 5)):
            jump = f"b .middle{enter}"
            if enter == 2:
                jump = "adrp x6, .middle2\n    add x6, x6, :lo12:.middle2\n    br x6"
            self.execute(f"""
    mov x2, #5
    mov x3, #3
    ucvtf d0, x2
    ucvtf d1, x3
    mov x0, #0
    movz x1, #0x4000, lsl #48
    {jump}
    fmov d0, x0
.middle1:
    fmov d1, x1
.middle2:
    fadd d0, d0, d1
.middle3:
    fmov x0, d0
    fmov d2, x0
    fcvtzu x4, d2
    cmp x4, #{expected}
    b.ne vc_trap
""")

    def test_float_conversion_rounding_and_special_values(self):
        self.execute("""
    mov x0, #-1
    ucvtf d0, x0
    fmov x0, d0
    movz x1, #0x43f0, lsl #48
    cmp x0, x1
    b.ne vc_trap
    fmov d0, x0
    fcvtzu x0, d0
    fmov x2, d0
    cmp x2, x1
    b.ne vc_trap
    add x0, x0, #1
    cbnz x0, vc_trap
    mov x0, #-4
    scvtf d0, x0
    fmov x0, d0
    fmov d0, x0
    fcvtzs x0, d0
    add x0, x0, #4
    cbnz x0, vc_trap
    movz x0, #0x7ff8, lsl #48
    fmov d0, x0
    fcvtzu x0, d0
    cbnz x0, vc_trap
    movz x0, #0x8000, lsl #48
    fmov d0, x0
    fsqrt d0, d0
    fmov x0, d0
    movz x1, #0x8000, lsl #48
    cmp x0, x1
    b.ne vc_trap
""")

    def test_staged_arguments_keep_stack_flags_and_suffix_entries(self):
        # Exercise GPR, XMM and banked locals. Entering a suffix uses the
        # caller's stack and x0/x1 at that exact instruction.
        for reg, copy in ((19, "4c 89 ce"), (23, "66 4c 0f 7e e6"), (28, "49 8b b7 e0 00 00 00")):
            for entry, second in (("", 88), (".get", 88), (".copy", 19), (".restore", 31)):
                with self.subTest(local=reg, entry=entry):
                    jump = ""
                    if entry:
                        jump = f"str x0, [sp, #-16]!\n    mov x0, #19\n    b {entry}"
                    body = f"""
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    mov x{reg}, #88
    mov x0, #42
    mov x1, #31
    stur x1, [sp, #-16]
    cmp x1, x0
    {jump}
    str x0, [sp, #-16]!
.get:
    mov x0, x{reg}
.copy:
    mov x1, x0
.restore:
    ldr x0, [sp], #16
    b.hs vc_trap
    b.pl vc_trap
    cmp x0, #42
    b.ne vc_trap
    cmp x1, #{second}
    b.ne vc_trap
    cmp x{reg}, #88
    b.ne vc_trap
    mov x2, sp
    cmp x2, x29
    b.ne vc_trap
    ldur x2, [sp, #-16]
    cmp x2, #42
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
                    image = self.execute(body)
                    plain = self.execute(body.replace(".copy:", ".copy:\n    nop"))
                    pair = bytes.fromhex("49 89 5e f0 " + copy)
                    self.assertEqual(image.count(pair), plain.count(pair) + 1)

    def test_literal_arguments_keep_stack_flags_and_suffix_entries(self):
        # x0 was staged before the group. The next three values are
        # forwarded, while the last one arrives from a callee-saved local.
        steps = [
            "str x0, [sp, #-16]!", "movz x0, #4660", "movk x0, #3, lsl #32",
            "str x0, [sp, #-16]!", "movz x0, #5, lsl #16", "str x0, [sp, #-16]!",
            "mov x0, x21", "mov x4, x0", "ldr x3, [sp], #16", "ldr x2, [sp], #16",
            "ldr x1, [sp], #16", "ldr x0, [sp], #16",
        ]
        group = "\n".join(f".arg{i}:\n    {op}" for i, op in enumerate(steps))
        marker = bytes.fromhex("49 89 5e f0 48 89 de 48 bf 34 12 00 00 03 00 00 00")
        for start in range(len(steps)):
            prefix = "".join(f"    {op}\n    nop\n" for op in steps[:start])
            if start:
                prefix += f"    b .arg{start}\n"
            body = f"""
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    mov x21, #29
    mov x1, #7
    str x1, [sp, #-16]!
    mov x0, #11
    cmp x1, x0
{prefix}{group}
    b.hs vc_trap
    b.pl vc_trap
    mov x5, sp
    cmp x5, x29
    b.ne vc_trap
    cmp x0, #7
    b.ne vc_trap
    cmp x1, #11
    b.ne vc_trap
    movz x5, #4660
    movk x5, #3, lsl #32
    cmp x2, x5
    b.ne vc_trap
    movz x5, #5, lsl #16
    cmp x3, x5
    b.ne vc_trap
    cmp x4, #29
    b.ne vc_trap
"""
            for i in range(4):
                body += f"    ldur x5, [sp, #-{16 * (i + 1)}]\n    cmp x5, x{i}\n    b.ne vc_trap\n"
            body += "    ldp x29, x30, [sp], #16\n"
            with self.subTest(start=start):
                self.assertEqual(self.execute(body).count(marker), 1)
            # Interrupt each pattern in turn. No partial forwarding
            # through the intervening instruction may survive.
            if start:
                plain = body.replace(f".arg{start}:", f".arg{start}:\n    nop")
                self.assertEqual(self.execute(plain).count(marker), 0)

    def test_final_length_after_staging(self):
        # The last argument reads back the new second word via a
        # different register. An early read would see the old sentinel.
        steps = [
            "str x0, [sp, #-16]!", "movz x0, #7", "str x0, [sp, #-16]!",
            "mov x0, x21", "ldur x0, [x0, #-8]", "mov x2, x0",
            "ldr x1, [sp], #16", "ldr x0, [sp], #16",
        ]
        group = "\n".join(f".arg{i}:\n    {op}" for i, op in enumerate(steps))
        marker = bytes.fromhex("49 89 76 e0 4c 89 e8 48 8b 78 f8")
        for start in range(len(steps)):
            prefix = "".join(f"    {op}\n    nop\n" for op in steps[:start])
            if start:
                prefix += f"    b .arg{start}\n"
            body = f"""
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    sub x21, x29, #24
    mov x0, #91
    stur x0, [sp, #-32]
    cmp x0, #100
{prefix}{group}
    b.hs vc_trap
    b.pl vc_trap
    cmp x0, #91
    b.ne vc_trap
    cmp x1, #7
    b.ne vc_trap
    cmp x2, #7
    b.ne vc_trap
    mov x5, sp
    cmp x5, x29
    b.ne vc_trap
    ldur x5, [sp, #-16]
    cmp x5, x0
    b.ne vc_trap
    ldur x5, [sp, #-32]
    cmp x5, x1
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
            with self.subTest(start=start):
                self.assertEqual(self.execute(body).count(marker), 1)
                plain = body.replace(".arg4:", ".arg4:\n    nop")
                self.assertEqual(self.execute(plain).count(marker), 0)

    def test_length_through_saved_register(self):
        body = """
    stp x29, x30, [sp, #-16]!
    mov x0, #41
    bl vc_bytes
    mov x19, x0
    mov x0, #37
    cmp x0, #40
    mov x12, x0
    mov x0, x19
    ldur x0, [x0, #-8]
    mov x1, x0
    mov x0, x12
    b.hs vc_trap
    cmp x0, #37
    b.ne vc_trap
    cmp x12, #37
    b.ne vc_trap
    cmp x1, #41
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
        marker = bytes.fromhex("49 89 d8 4c 89 c8 48 8b 70 f8")
        self.assertIn(marker, self.execute(body))
        self.assertNotIn(marker, self.execute(body.replace("mov x1, x0", "nop\n    mov x1, x0")))

    def test_token_link_across_arguments(self):
        # A read of X30 before the following call must force publication
        # of the preceding return address, even after a wide argument.
        for read in ("", "mov x2, x30"):
            image = self.execute(f"""
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #1
    bl vc_bytes
    mov x1, #1
    mov x2, #1
    mov x30, #0
    bl user_9600_json_skip
    str x0, [sp, #-16]!
    movz x0, #1
    movk x0, #9, lsl #32
    ldr x3, [sp], #16
    {read}
    bl .take
    ldp x29, x30, [sp], #16
    ret
.take:
    cbz x2, vc_trap
    cmp x3, #1
    b.ne vc_trap
    ret
user_9600_json_skip:
    b vc_trap
""")
            jump = "16" if read else "08"
            self.assertIn(bytes.fromhex(f"48 3b 73 f8 73 06 80 3c 33 20 76 {jump} 48 89 f3"), image)

    def test_whole_utf8_link_and_suffixes(self):
        direct = [
            "mov x0, x19", "str x0, [sp, #-16]!", "movz x0, #0", "str x0, [sp, #-16]!",
            "mov x0, x19", "ldur x0, [x0, #-8]", "mov x2, x0", "ldr x1, [sp], #16",
            "ldr x0, [sp], #16", "bl user_9600_scan_utf8",
        ]
        masked = direct[:5] + ["and x0, x0, #0x7fffffffffffffff"] + direct[5:]
        marker = bytes.fromhex("49 89 5e f0 31 f6 49 89 76 e0 48 8b 7b f8")
        for steps, start in [(seq, i) for seq in (direct, masked) for i in range(len(seq))]:
            group = "\n".join(f".arg{i}:\n    {op}" for i, op in enumerate(steps))
            prefix = "".join(f"    {op}\n    nop\n" for op in steps[:start])
            if start:
                prefix += f"    b .arg{start}\n"
            body = f"""
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    mov x0, #15
    bl vc_bytes
    mov x19, x0
    mov x20, #0
    mov x30, #0
{prefix}{group}
    eor x0, x0, #1
    cbz x0, .valid
    cbz x20, vc_trap
    cmp x0, #1
    b.ne vc_trap
    ldp x29, x30, [sp], #16
    ret
.valid:
    cbnz x0, vc_trap
    cbnz x20, vc_trap
    cbnz x1, vc_trap
    cmp x2, #15
    b.ne vc_trap
    mov x4, sp
    cmp x4, x29
    b.ne vc_trap
    ldur x4, [sp, #-16]
    cmp x4, x19
    b.ne vc_trap
    ldur x4, [sp, #-32]
    cbnz x4, vc_trap
    mov x20, #1
    ret
user_9600_scan_utf8:
    b vc_trap
"""
            # RET must re-enter the EOR with X0 zero. Landing at the
            # folded branch destination would enter .valid a second time.
            with self.subTest(start=start, masked=steps is masked):
                image = self.execute(body)
                self.assertIn(marker, image)
                self.assertIn(bytes.fromhex("31 db 48 8d 05"), image)
                self.assertNotIn(marker, self.execute(body.replace(".arg4:", ".arg4:\n    nop")))

    def test_literal_argument_widths(self):
        # All one-to-seven push groups with all possible numbers of
        # preceding arguments. Probe the actual slots, including XMM homes.
        code = ["stp x29, x30, [sp, #-16]!", "mov x29, sp"]
        for last in range(1, 8):
            for first in range(last):
                base = 256 * last
                for i in range(first):
                    code += [f"movz x12, #{base+i}", "str x12, [sp, #-16]!"]
                for i in range(first, last):
                    code += [f"movz x0, #{base+i}", "str x0, [sp, #-16]!"]
                code += [f"movz x0, #{base+last}", f"mov x{last}, x0"]
                code += [f"ldr x{i}, [sp], #16" for i in reversed(range(last))]
                code += ["mov x8, sp", "cmp x8, x29", "b.ne vc_trap"]
                for i in range(last+1):
                    code += [f"cmp x{i}, #{base+i}", "b.ne .wrong"]
                    if i < last:
                        code += [f"ldur x8, [sp, #-{16 * (i+1)}]", f"cmp x8, x{i}", "b.ne vc_trap"]
        code += ["ldp x29, x30, [sp], #16", "ret", ".wrong:", "mov x0, x1", "b .Kexit"]
        image = self.execute("\n".join(code))
        # Corrupt only the forwarded X1 in a private executable. Require
        # the exact changed exit code, not just a crash or a failed check.
        marker = bytes.fromhex("49 89 5e f0 be 01 07 00 00")
        self.assertEqual(image.count(marker), 1)
        damaged = bytearray(image)
        damaged[image.index(marker)+5] = 238
        with tempfile.TemporaryDirectory() as work:
            program = Path(work) / "fault"
            program.write_bytes(damaged)
            program.chmod(0o700)
            self.assertEqual(subprocess.run([program], timeout=5).returncode, 238)

    def test_checked_index_preserves_wrapping_flags_and_suffixes(self):
        for jump, index in (("", 2), ("b .offset", 4), ("b .copy", 1),
                            ("b .base", 3), ("mov x0, x19\n    b .length", 3)):
            body = f"""
    sub sp, sp, #64
    mov x19, sp
    add x19, x19, #8
    mov x3, #5
    stur x3, [x19, #-8]
    mov x21, #-1
    mov x0, #1
    mov x1, #3
    cmp x0, x1
    {jump}
    mov x0, x21
.offset:
    add x0, x0, #3
.copy:
    mov x1, x0
.base:
    mov x0, x19
.length:
    ldur x2, [x0, #-8]
    b.hs vc_trap
    cmp x1, x2
    b.hs .outside
    b.pl vc_trap
    cmp x0, x19
    b.ne vc_trap
    cmp x1, #{index}
    b.ne vc_trap
    cmp x2, #5
    b.ne vc_trap
    add sp, sp, #64
    ret
.outside:
    b.ne vc_trap
    cmp x0, x19
    b.ne vc_trap
    cmp x2, #5
    b.ne vc_trap
    mov x0, #42
    b .Kexit
"""
            code = self.execute(body)
            self.assertTrue(bytes.fromhex("49 8d 75 03 4c 89 cb 48 8b 7b f8") in code)
            if not jump:
                self.execute(body.replace("mov x21, #-1", "mov x21, #2"), status=42)
                for reg in (23, 28):
                    self.execute(body.replace("x21", f"x{reg}"))
                self.execute(body.replace("mov x21, #-1", "mov x21, #5")
                             .replace("add x0, x0, #3", "sub x0, x0, #3"))
                short = body[:body.index("    mov x0, x21")] + "    mov x1, x21\n" + body[body.index(".base:"):]
                plain = self.execute(short.replace("mov x21, #-1", "mov x21, #2"))
                self.assertTrue(bytes.fromhex("4c 89 ee 4c 89 cb 48 8b 7b f8") in plain)

    def test_indexed_store_keeps_addresses_and_suffixes(self):
        # Compute X12 in one scaled LEA. Every interior instruction
        # remains independently reachable with the caller's own values.
        signature = bytes.fromhex("4c 8d 04 f3")
        for entry in range(5):
            for source in (19, 20, 25, 28):
                slot = (8, 0, 24, 24, 8)[entry]
                value = "x3" if entry >= 3 else f"x{source}"
                jump = f"b .part{entry}" if entry else ""
                body = f"""
    sub sp, sp, #32
    mov x3, sp
    mov x0, x3
    mov x1, #1
    add x12, x3, #24
    mov x{source}, #37
    {"add x1, x3, #8" if entry == 4 else ""}
    cmp x3, x3
    {jump}
    add x0, x0, x1, lsl #3
.part1:
    mov x12, x0
.part2:
    mov x0, x{source}
.part3:
    mov x1, x12
.part4:
    str x0, [x1]
    b.ne vc_trap
    b.lo vc_trap
    b.mi vc_trap
    b.vs vc_trap
    add x4, x3, #{slot}
    cmp x1, x4
    b.ne vc_trap
    {"add x4, x3, #24" if entry == 4 else ""}
    cmp x12, x4
    b.ne vc_trap
    cmp x0, {value}
    b.ne vc_trap
    ldr x5, [x3, #{slot}]
    cmp x5, {value}
    b.ne vc_trap
    cmp x{source}, #37
    b.ne vc_trap
    add sp, sp, #32
"""
                with self.subTest(entry=entry, source=source):
                    self.assertIn(signature, self.execute(body))
        for change in (body.replace("lsl #3", "lsl #2"),
                       body.replace("mov x0, x28", "mov x0, x12"),
                       body.replace("mov x1, x12", "mov x1, x0"),
                       body.replace("str x0, [x1]", "str x3, [x1]")):
            self.assertNotIn(signature, self.execute(change))

    def test_consecutive_checked_reads(self):
        # The guard covers the largest index and rejects spans that wrap.
        # An invalid range must still execute the successful prefix, then
        # report the first failing index, flags, base and length.
        def read(k):
            return f"""
    mov x0, x20
    add x0, x0, #{3+k}
    mov x1, x0
    mov x0, x19
    ldur x2, [x0, #-8]
    cmp x1, x2
.branch{k}:
    b.hs .bad{k}
    add x0, x0, x1, lsl #3
.load{k}:
    ldr x0, [x0]
    mov x{25+k}, x0
"""

        setup = """
    sub sp, sp, #64
    add x19, sp, #16
    mov x20, #-3
    mov x3, #4
    stur x3, [x19, #-8]
    mov x25, #0
    mov x26, #0
    mov x27, #0
    mov x28, #0
"""
        for k in range(4):
            setup += f"    mov x4, #{20+k}\n    str x4, [x19, #{8*k}]\n"
        group = "".join(read(k) for k in range(4))
        signature = bytes.fromhex("48 8b 5c f2 f8")
        for form in ("ok", "wrap", "branch", "load", 0, 1, 2, 3):
            start = setup
            failed = form if isinstance(form, int) else None
            if form == "wrap":
                start += "    mov x20, #-6\n"
                failed = 0
            elif form == "branch":
                start += "    mov x0, x19\n    mov x1, x3\n    mov x2, x3\n    cmp x1, x2\n    b .branch1\n"
                failed = 1
            elif form == "load":
                start += "    add x0, x19, #16\n    b .load1\n"
            elif failed is not None:
                start += f"    mov x3, #{failed}\n    stur x3, [x19, #-8]\n"
            tail = "    b.hs vc_trap\n    cmp x1, #3\n    b.ne vc_trap\n    b .done\n"
            for k in range(4):
                tail += f".bad{k}:\n"
                if k != failed:
                    tail += "    b vc_trap\n"
                    continue
                tail += "    b.lo vc_trap\n    b.eq vc_trap\n" if form == "wrap" else "    b.ne vc_trap\n"
                tail += "    cmp x0, x19\n    b.ne vc_trap\n"
                tail += "    mov x4, #-3\n    cmp x1, x4\n" if form == "wrap" else "    cmp x1, x3\n"
                tail += "    b.ne vc_trap\n    b .done\n"
            tail += ".done:\n    cmp x2, x3\n    b.ne vc_trap\n"
            for k in range(4):
                value = 20+k
                if (failed is not None and k >= failed) or form == "branch":
                    value = 0
                if form == "load" and k < 2:
                    value = (0, 22)[k]
                tail += f"    cmp x{25+k}, #{value}\n    b.ne vc_trap\n"
            with self.subTest(form=form):
                image = self.execute(start + group + tail + "    add sp, sp, #64\n")
                self.assertIn(signature, image)

        # A local update can change the next index or base. A gap in
        # displacements also invalidates the consecutive-range proof.
        pair = read(0) + read(1) + "    add sp, sp, #64\n    ret\n.bad0:\n.bad1:\n    b vc_trap\n"
        self.assertIn(signature, self.execute(setup + pair))
        for change in (pair.replace("mov x25, x0", "mov x20, x0"),
                       pair.replace("mov x25, x0", "mov x19, x0"),
                       pair.replace("add x0, x0, #4", "add x0, x0, #5")):
            self.assertNotIn(signature, self.execute("    ret\n" + setup + change))

    def test_repeated_checked_address_after_push(self):
        # The push can replace the array header or the element being read.
        # Keep distinct exits, including the SP and header on the second.
        prefix = bytes.fromhex("48 8d 14 f3 4d 8d 76 f0 49 89 16 48 8b 7b f8")
        for form in ("short", "offset", "header", "element", "first", "second", "suffix", "other",
                     "constant", "constant_header", "constant_element", "constant_first"):
            constant = form.startswith("constant")
            form = form.removeprefix("constant_")
            index = "mov x1, x21"
            value = 1
            base = "add x19, x29, #16"
            expected = "cmp x0, #37"
            length = "cmp x2, #3"
            jump = ""
            if form == "offset":
                index = "mov x0, x21\n    add x0, x0, #2\n    mov x1, x0"
                value = -1
            elif form in ("header", "second"):
                base = "sub x19, x29, #8"
                length = "cmp x2, x23"
                if form == "second":
                    value = -2
            elif form == "element":
                base = "sub x19, x29, #24"
                expected = "cmp x0, x23"
            elif form == "first":
                value = 3
            elif form == "suffix":
                jump = "str x23, [sp, #-16]!\n    b .second"
            elif form == "other":
                expected = "cmp x0, #99"
            if constant:
                index = f"movz x1, #{value}"
            length_init = f"mov x3, #{-1 if form == 'second' else 3}"
            if constant and form == "first":
                index = "movz x1, #32768, lsl #48"
                length_init = "movz x3, #32768, lsl #48"
            body = f"""
    stp x29, x30, [sp, #-16]!
    sub sp, sp, #64
    mov x29, sp
    {base}
    mov x21, #{value}
    mov x22, #0
    {length_init}
    stur x3, [x19, #-8]
    mov x4, #37
    str x4, [x19, #8]
    mov x4, #99
    str x4, [x19]
    add x23, x19, #8
    {jump}
    {index}
    mov x0, x19
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .first_exit
    add x0, x0, x1, lsl #3
    str x0, [sp, #-16]!
.second:
    {"mov x1, x22" if form == "other" else index}
    mov x0, x19
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .second_exit
    add x0, x0, x1, lsl #3
    ldr x0, [x0]
    b.hs vc_trap
    {expected}
    b.ne vc_trap
    {length}
    b.ne vc_trap
    cmp x1, #{0 if form == "other" else 1}
    b.ne vc_trap
    ldr x4, [sp], #16
    cmp x4, x23
    b.ne vc_trap
    mov x4, sp
    cmp x4, x29
    b.ne vc_trap
    add sp, sp, #64
    ldp x29, x30, [sp], #16
    ret
.first_exit:
    b.ne vc_trap
    mov x4, sp
    cmp x4, x29
    b.ne vc_trap
    mov x0, #41
    b .Kexit
.second_exit:
    b.lo vc_trap
    cmp x0, x19
    b.ne vc_trap
    sub x23, x19, #16
    cmp x2, x23
    b.ne vc_trap
    ldr x4, [sp]
    cmp x4, x23
    b.ne vc_trap
    mov x0, #42
    b .Kexit
"""
            with self.subTest(form=form, constant=constant):
                image = self.execute(body, status={"first": 41, "second": 42}.get(form, 0))
                self.assertEqual(prefix in image, form != "other")

    def test_indexed_reads_and_independent_load_entries(self):
        for byte in (False, True):
            add = "add x0, x0, x1" + ("" if byte else ", lsl #3")
            load = "ldrb w0, [x0]" if byte else "ldr x0, [x0]"
            store = "strb w3, [x0, #1]" if byte else "str x3, [x0, #8]"
            pattern = bytes.fromhex("0f b6 1c 33" if byte else "48 8b 1c f3")
            for jump in ("", "b .read", "adrp x4, .read\n    add x4, x4, :lo12:.read\n    br x4"):
                # Jumping directly to the load reads the zero at the base.
                # A normal entry reads the high-bit element at index one.
                body = f"""
    stp x29, x30, [sp, #-16]!
    mov x0, #2
    bl {"vc_bytes" if byte else "vc_array"}
    mov x3, #{255 if byte else -1}
    {store}
    mov x1, #1
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs vc_trap
    {jump}
    {add}
.read:
    {load}
    b.hs vc_trap
    b.pl vc_trap
    cmp x0, {"#0" if jump else "x3"}
    b.ne vc_trap
    cmp x1, #1
    b.ne vc_trap
    cmp x2, #2
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
                image = self.execute(body)
                separate = self.execute(body.replace(".read:", "nop\n.read:"))
                self.assertEqual(image.count(pattern), separate.count(pattern) + 1)
            # A unique exit status distinguishes the bounds edge from
            # any trap in the later assertions.
            checked = body.replace("b.hs vc_trap", "b.hs .outside", 1)
            checked += "    ret\n.outside:\n    mov x0, #42\n    b .Kexit\n"
            for index in ("2", "-1"):
                self.execute(checked.replace("mov x1, #1", "mov x1, #" + index), status=42)

    def test_checked_byte_calls_keep_link_flags_and_load_entry(self):
        # The link must point at the separate load, even if a successful
        # direct call reads the byte itself. Return there with a new base.
        body = """
    stp x29, x30, [sp, #-16]!
    mov x0, #6
    bl vc_bytes
    mov x19, x0
    mov x20, #0
    mov x3, #255
    strb w3, [x0, #5]
    mov x1, #5
    bl vc_byte_at
    ldrb w0, [x0]
    b.hs vc_trap
    b.pl vc_trap
    b.eq vc_trap
    b.vs vc_trap
    cbnz x20, .again
    cmp x0, #255
    b.ne vc_trap
    mov x20, #1
    mov x0, x19
    cmp x1, x3
    ret
.again:
    cbnz x0, vc_trap
    cmp x1, #5
    b.ne vc_trap
    cmp x2, x19
    b.ne vc_trap
    cmp x3, #6
    b.ne vc_trap
    mov x0, x19
    mov x1, #3
    bl vc_byte_at
    add x4, x19, #3
    cmp x0, x4
    b.ne vc_trap
    mov x0, x19
    mov x1, #4
    mov x2, #2
    bl vc_view
    mov x21, x0
    mov x1, #1
    bl vc_byte_at
    ldrb w0, [x0]
    cmp x0, #255
    b.ne vc_trap
    cmp x3, #2
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
        plain = self.execute(body)
        direct = ".Lmanaged_pair_scans:\n" + body
        image = self.execute(direct)
        for form, count in (("0f b6 1c 33", 2), ("48 8d 1c 33", 1)):
            pattern = bytes.fromhex("48 89 df 66 48 0f 6e d0 " + form)
            self.assertEqual(image.count(pattern), plain.count(pattern) + count)
        for reg, offset in ((19, 6), (19, -1), (21, 2)):
            self.execute(direct.replace("    ldp x29, x30, [sp], #16",
                                        f"    mov x0, x{reg}\n    mov x1, #{offset}\n"
                                        "    bl vc_byte_at\n    ldrb w0, [x0]"),
                         status=70)

    def test_checked_byte_calls_respect_custom_kernel(self):
        self.execute("""
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #2
    bl vc_bytes
    mov x1, #42
    strb w1, [x0]
    mov x1, #1
    bl vc_byte_at
    ldrb w0, [x0]
    cmp x0, #42
    b.ne vc_trap
    ldp x29, x30, [sp], #16
""", replace=(b".Kbyte_index:\n    add x0, x0, x1", b".Kbyte_index:\n    nop"))

    def test_checked_little_word_calls(self):
        # The last eight bytes are unaligned. Check the indexed word,
        # live compare flags, offset, remaining length and link register.
        body = """
    stp x29, x30, [sp, #-16]!
    mov x0, #11
    bl vc_bytes
    mov x19, x0
    mov x20, #0
    mov x1, #42
    strb w1, [x0, #3]
    mov x1, #3
    bl vc_little64
    b.ne vc_trap
    b.lo vc_trap
    cbnz x20, .again
    mov x20, #1
    ret
.again:
    cmp x0, #42
    b.ne vc_trap
    cmp x2, #3
    b.ne vc_trap
    cmp x1, #8
    b.ne vc_trap
    mov x0, x19
    mov x1, #1
    bl vc_little64
    cmp x0, #672, lsl #12
    b.ne vc_trap
    cmp x1, #10
    b.ne vc_trap
    cmp x2, #1
    b.ne vc_trap
    mov x0, x19
    mov x1, #1
    mov x2, #9
    bl vc_view
    mov x21, x0
    mov x1, #1
    bl vc_little64
    b.ne vc_trap
    mov x9, #10752
    cmp x0, x9
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
        plain = self.execute(body)
        direct = ".Lmanaged_pair_scans:\n" + body
        image = self.execute(direct)
        pattern = bytes.fromhex("48 89 f7 48 89 c6 48 8b 1c 3b")
        self.assertEqual(image.count(pattern), plain.count(pattern) + 3)
        for reg, offset in ((19, 4), (19, -1), (21, 2)):
            self.execute(direct.replace("    ldp x29, x30, [sp], #16",
                                        f"    mov x0, x{reg}\n    mov x1, #{offset}\n    bl vc_little64"),
                         status=70)

    def test_little_word_respects_custom_kernel(self):
        # Same labels and code length, different behavior at the load.
        self.execute("""
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #8
    bl vc_bytes
    mov x1, #0
    bl vc_little64
    cmp x0, #42
    b.ne vc_trap
    ldp x29, x30, [sp], #16
""", replace=(b"    ldr x0, [x0, x2]\n    ret\n.Vread_error:",
              b"    mov x0, #42\n    ret\n.Vread_error:"))

    def test_vector_calls_keep_slow_path_and_registers(self):
        for push, load, store in (("vc_push", "ldr x9, [x12, #8]", "49 89 34 f8"),
                                  ("vc_push_byte", "ldrb w9, [x12, #1]", "41 88 34 38")):
            make = "vc_byte_vector" if push == "vc_push_byte" else "vc_vector_capacity"
            body = f"""
    stp x29, x30, [sp, #-16]!
    mov x0, #1
    bl {make}
    mov x1, #26
    bl {push}
    b.hs vc_trap
    cmp x2, #1
    b.ne vc_trap
    mov x1, #37
    bl {push}
    {load}
    cmp x9, #37
    b.ne vc_trap
    cmp x2, #2
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
            plain = self.execute(body)
            fast = self.execute(".Lmanaged_pair_scans:\n" + body)
            self.assertGreater(fast.count(bytes.fromhex(store)), plain.count(bytes.fromhex(store)))

    def test_reserved_byte_push_still_checks_range(self):
        for value in (256, -1):
            self.execute(f"""
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #8
    bl vc_byte_vector
    mov x1, #{value}
    bl vc_push_byte
    ldp x29, x30, [sp], #16
""", status=70)

    def test_pop_registers_empty_and_vacated_slots(self):
        for suffix, make, inspect, opcode in (
                ("", "vc_vector_capacity", "cmp x2, x12\n    b.ne vc_trap\n"
                 "    ldr x9, [x2, #8]\n    cbnz x9, vc_trap", "48 8b 1c f7"),
                ("_byte", "vc_byte_vector", "cmp x2, #42\n    b.ne vc_trap", "0f b6 1c 30")):
            body = f"""
    stp x29, x30, [sp, #-16]!
    mov x0, #2
    bl {make}
    mov x19, x0
    mov x1, #64
    bl vc_push{suffix}
    mov x1, #255
    bl vc_push{suffix}
    mov x2, #42
    cmp x2, #42
    bl vc_pop{suffix}
    b.ne vc_trap
    cmp x0, #255
    b.ne vc_trap
    cmp x1, #1
    b.ne vc_trap
    {inspect}
    mov x0, x19
    bl vc_pop{suffix}
    cmp x0, #64
    b.ne vc_trap
    ldr x9, [x19]
    cbnz x9, vc_trap
    ldp x29, x30, [sp], #16
"""
            plain = self.execute(body)
            managed = ".Lmanaged_pair_scans:\n" + body
            fast = self.execute(managed)
            self.assertGreater(fast.count(bytes.fromhex(opcode)), plain.count(bytes.fromhex(opcode)))
            self.execute(managed + f"    mov x0, x19\n    bl vc_pop{suffix}", status=70)

    def test_text_push_and_join_lengths(self):
        # Ascending lengths include every short tail, exact words, odd UTF-8
        # and empty elements. Exercise an exact-capacity append and growth.
        pieces = [b"", b" ", "á".encode(), b"ccc", b"dddd", b"abcde",
                  b"6" * 6, b"7" * 7, b"8" * 8, b"9" * 15, b"A" * 16,
                  b"B" * 17, b"C" * 63, b"D" * 104, b""]
        data, code = [], ["stp x29, x30, [sp, #-16]!", "mov x0, #6", "bl vc_byte_vector",
                          "mov x19, x0", "mov x0, #0", "bl vc_vector", "mov x20, x0"]

        def literal(raw):
            name = ".part" + str(len(data))
            data.extend([f".quad {len(raw)}", name + ":",
                         ".byte " + ", ".join(map(str, raw + b"\x00"))])
            return [f"adrp x1, {name}", f"add x1, x1, :lo12:{name}"]

        def join(parts, sep):
            return [*literal(sep), "mov x0, x20", "bl vc_join_text",
                    *literal(sep.join(parts)), "bl vc_equal", "cbz x0, vc_trap"]

        code += join([], b",")
        for i, part in enumerate(pieces):
            ref = literal(part)
            code += [*ref, "mov x0, x19", "bl vc_push_text", *ref,
                     "mov x0, x20", "bl vc_push"]
            if i < 3 or i+2 == len(pieces):
                for separator in pieces:
                    code += join(pieces[:i+1], separator)
        code += ["ldr x4, [x19]", f"cmp x4, #{len(b''.join(pieces))}", "b.ne vc_trap",
                 "ldr x2, [x19, #16]", *literal(b"".join(pieces)), "mov x3, #0", ".verify:",
                 "ldrb w5, [x2, x3]", "ldrb w6, [x1, x3]", "cmp x5, x6", "b.ne vc_trap",
                 "add x3, x3, #1", "cmp x3, x4", "b.lo .verify"]
        for sep in pieces:
            code += join(pieces, sep)
        # Short-field prefix, followed by a width change and a final
        # nonempty item. Verify resumption at the first unhandled item.
        code += ["mov x0, #0", "bl vc_vector", "mov x20, x0"]
        fields = [b"wide", b"seven77", b"eight888", b"five5", b"!", b"tail"]
        for i, part in enumerate(fields):
            code += [*literal(part), "mov x0, x20", "bl vc_push"]
            for sep in (b"|", b"->", b" =>", b" and", b" plus "):
                code += join(fields[:i+1], sep)
        code += ["ldp x29, x30, [sp], #16", "ret", ".section .rodata", *data, ".text"]
        body = "\n".join(code)
        plain = self.execute(body)
        fast = self.execute(".Lmanaged_pair_scans:\n" + body)
        for signature in ("4c 89 13 48 8b 5b 10", "4b 8b 14 d1 48 03 42 f8", "66 89 13 66 89 44 0b fe",
                          "66 0f 6e 06 66 0f 6e 0c 0e"):
            pattern = bytes.fromhex(signature)
            self.assertGreater(fast.count(pattern), plain.count(pattern))

    def test_repeated_literal_appends(self):
        # The length check can invoke arbitrary code. Count each hit and
        # compare every surviving byte across growth, clears and tails.
        def loop(data, n, threshold, initial, *, change="", branch="b.ne", cap=9):
            expect = bytearray(b"!" * initial)
            hits = 0
            for _ in range(n):
                expect.extend(data)
                if threshold and len(expect) == threshold:
                    expect.clear()
                    hits += 1
            body = [".Lmanaged_pair_scans:", "stp x29, x30, [sp, #-16]!",
                    f"mov x0, #{cap}", "bl vc_byte_vector", "mov x19, x0"]
            for _ in range(initial):
                body += ["mov x0, x19", "mov x1, #33", "bl vc_push_byte"]
            body += [f"mov x23, #{n + 4}", "mov x20, #4", "mov x21, #0",
                     "cmp x20, x23", "b.hs .finish", ".Lrepeat_push:",
                     "adrp x0, .piece", "add x0, x0, :lo12:.piece",
                     "mov x1, x0", "mov x0, x19", "bl vc_push_text"]
            if threshold:
                body += ["mov x0, x19", "ldr x0, [x0]", f"movz x1, #{threshold}",
                         "cmp x0, x1", f"{branch} .step", "add x21, x21, #1",
                         "str xzr, [x19]"]
            body += [".step:", change, "add x0, x20, #1", "mov x20, x0",
                     "mov x1, x23", "cmp x0, x1", "b.lo .Lrepeat_push", ".finish:",
                     "b.ne vc_trap", "cmp x20, x23", "b.ne vc_trap",
                     f"cmp x21, #{hits}", "b.ne vc_trap", "ldr x4, [x19]",
                     f"cmp x4, #{len(expect)}", "b.ne vc_trap"]
            if expect:
                body += ["ldr x2, [x19, #16]", "adrp x1, .expect",
                         "add x1, x1, :lo12:.expect", "mov x3, #0", ".verify:",
                         "ldrb w5, [x2, x3]", "ldrb w6, [x1, x3]", "cmp x5, x6",
                         "b.ne vc_trap", "add x3, x3, #1", "cmp x3, x4", "b.lo .verify"]
            body += ["ldp x29, x30, [sp], #16", "ret", ".section .rodata",
                     ".expect:", ".byte " + ", ".join(map(str, expect + b"!")),
                     f".quad {len(data)}", ".piece:", ".byte " + ", ".join(map(str, data)),
                     ".text"]
            return "\n".join(body)
        guard = bytes.fromhex("f3 41 0f 7f 02 f3 41 0f 7f 42")
        for width in range(1, 17):
            raw = bytes(range(20, 20 + width))
            for n, threshold, initial in ((0, 0, 0), (1, 0, 1), (63, 0, 3),
                                          (97, 12 * width, 0), (65, 16 * width, 1)):
                image = self.execute(loop(raw, n, threshold, initial))
                self.assertIn(guard, image, (width, n))
        text = "àbcd€".encode()
        # A partial final block has an unaligned start. The limit can
        # be UINT64_MAX; no loop counter may wrap inside the batch.
        high = loop(text, 29, 0, 3, cap=256).replace(
            "mov x23, #33\nmov x20, #4", "mov x23, #0\nsub x23, x23, #1\nsub x20, x23, #29")
        self.assertIn(guard, self.execute(high))
        # Entering after ADRP must execute the original push with x0
        # supplied by the alternate predecessor.
        alt = loop(text, 11, 0, 0, cap=128).replace(
            ".Lrepeat_push:", "adrp x0, .piece\nadd x0, x0, :lo12:.piece\nb .alt\n.Lrepeat_push:").replace(
            "mov x1, x0", ".alt:\nmov x1, x0", 1)
        self.assertIn(guard, self.execute(alt))
        self.assertNotIn(guard, self.execute(loop(text, 21, 64, 0, change="mov x5, x0")))
        self.assertNotIn(guard, self.execute(loop(text, 21, 64, 0, branch="b.lo")))
        self.assertNotIn(guard, self.execute(loop(text, 0, 64, 0), replace=(
            b"adds x11, x9, x2", b"adds x11, x9, x3")))

    def test_literal_push_header_alias_and_overflow(self):
        # A deliberately overlapping assembly header. Every scalar
        # eight-byte store sets count back to zero. The same loop with
        # count = UINT64_MAX must take the ordinary carry trap.
        body = """
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #128
    bl vc_bytes
    mov x19, x0
    mov x20, #0
    mov x21, #12
    mov x1, #128
    str x1, [x19, #8]
    str x19, [x19, #16]
.Lrepeat_alias:
    adrp x0, .zero
    add x0, x0, :lo12:.zero
    mov x1, x0
    mov x0, x19
    bl vc_push_text
    add x0, x20, #1
    mov x20, x0
    mov x1, x21
    cmp x0, x1
    b.lo .Lrepeat_alias
    ldr x0, [x19]
    cbnz x0, vc_trap
    ldp x29, x30, [sp], #16
    ret
.section .rodata
    .quad 8
.zero:
    .quad 0
.text
"""
        self.execute(body)
        self.execute(body.replace(".Lrepeat_alias:",
                                  "sub x1, x20, #1\nstr x1, [x19]\n.Lrepeat_alias:"), status=70)

    def test_forward_words_and_partial_tails(self):
        # Source and destination are both unaligned. Check the untouched
        # boundaries, pointers, count, last load and flags after every call.
        body = ["    stp x29, x30, [sp, #-16]!", "    mov x0, #160",
                "    bl vc_bytes", "    mov x19, x0", "    mov x20, #0", ".fill:",
                "    strb w20, [x19, x20]", "    add x20, x20, #1",
                "    cmp x20, #80", "    b.lo .fill"]
        for n in range(66):
            last = 0 if n == 0 else min(n & -n, 8)
            body.append(f"""
    add x0, x19, #81
    add x1, x19, #3
    mov x2, #{n}
    mov x9, #0
    bl .Kcopy
    b.hs vc_trap
    b.pl vc_trap
    cbnz x2, vc_trap
    add x3, x19, #{81 + n}
    cmp x0, x3
    b.ne vc_trap
    add x3, x19, #{3 + n}
    cmp x1, x3
    b.ne vc_trap
    ldrb w3, [x19, #80]
    cbnz x3, vc_trap
    ldrb w3, [x0]
    cbnz x3, vc_trap
""")
            if last:
                load = {1: "ldrb w3", 2: "ldrh w3", 4: "ldr w3", 8: "ldr x3"}[last]
                body.append(f"    sub x3, x1, #{last}\n    {load}, [x3]\n"
                            "    cmp x3, x9\n    b.ne vc_trap")
            else:
                body.append("    cbnz x9, vc_trap")
        body.append("""
    mov x20, #0
    add x0, x19, #81
.check:
    ldrb w3, [x0, x20]
    add x4, x20, #3
    cmp x3, x4
    b.ne vc_trap
    add x20, x20, #1
    cmp x20, #65
    b.lo .check
    ldp x29, x30, [sp], #16
""")
        source = "\n".join(body)
        plain = self.execute(source)
        fast = self.execute(".Lmanaged_pair_scans:\n" + source)
        self.assertGreater(fast.count(bytes.fromhex("f3 48 a5")), plain.count(bytes.fromhex("f3 48 a5")))
        self.assertIn(bytes.fromhex("0f b7 06 66 89 03"), fast)  # two-byte final transfer

    def test_overlapping_forward_copies(self):
        # .Kcopy works in forward 8/4/2/1-byte transfers. Public copyBytes
        # chooses its own backward loop for a later overlapping destination.
        for src, dst in ((3, 0), (0, 3), (0, 0)):
            expected = bytearray(range(40))
            for i, j in ((0, 8), (8, 16), (16, 24), (24, 28), (28, 30), (30, 31)):
                expected[dst+i:dst+j] = expected[src+i:src+j]
            body = f"""
    stp x29, x30, [sp, #-16]!
    mov x0, #40
    bl vc_bytes
    mov x19, x0
    mov x20, #0
.init:
    strb w20, [x19, x20]
    add x20, x20, #1
    cmp x20, #40
    b.lo .init
    add x0, x19, #{dst}
    add x1, x19, #{src}
    mov x2, #31
    bl .Kcopy
"""
            for i, b in enumerate(expected):
                body += f"    ldrb w9, [x19, #{i}]\n    cmp w9, #{b}\n    b.ne vc_trap\n"
            body += "    ldp x29, x30, [sp], #16"
            self.execute(body)
            self.execute(".Lmanaged_pair_scans:\n" + body)

    def test_string_contains_exact_endpoints(self):
        # The last vector may overlap the first. Compare every possible
        # start on both sides of each 16-lane boundary with Python bytes.
        data, code = [], ["    stp x29, x30, [sp, #-16]!"]
        def literal(value):
            name = f".text_literal_{len(data)}"
            data.extend(["    .p2align 3", f"    .quad {len(value)}", f"{name}:"])
            if value:
                data.append("    .byte " + ", ".join(map(str, value)))
            return name
        for needle in (b"", b"\x80", b"\x00\xff", b"aaa"):
            symbol = literal(needle)
            for size in (0, 15, 16, 17, 18, 30, 31, 32, 33, 50):
                variants = [b"a" * size]
                if 1 <= len(needle) <= 2:
                    for i in range(size - len(needle) + 1):
                        variants.append(b"b" * i + needle + b"b" * (size - i - len(needle)))
                for value in variants:
                    haystack = literal(value)
                    code.extend([f"    adrp x0, {haystack}", f"    add x0, x0, :lo12:{haystack}",
                                 f"    adrp x1, {symbol}", f"    add x1, x1, :lo12:{symbol}",
                                 "    bl vc_contains", f"    cmp x0, #{int(needle in value)}",
                                 "    b.ne vc_trap"])
        code.extend(["    ldp x29, x30, [sp], #16", "    ret", "    .section .rodata", *data, "    .text"])
        image = self.execute(".Lmanaged_pair_scans:\n" + "\n".join(code))
        self.assertIn(bytes.fromhex("f3 0f 6f 13 f3 0f 6f 1c 0b"), image)

    def test_managed_dictionary_probes_and_updates(self):
        # The first two keys collide under FNV-1a. Compare every length
        # through the first wider fallback, including an empty literal.
        keys = [b"abcda03fd209", b"abcd5d18a202"] + [bytes(range(n)) for n in range(18)]
        data, code = [], ["    stp x29, x30, [sp, #-16]!", "    bl vc_dict", "    mov x19, x0"]
        def operation(op, index, value):
            code.extend(["    mov x0, x19", f"    adrp x1, .key_{index}",
                         f"    add x1, x1, :lo12:.key_{index}", f"    mov x2, #{value}", f"    bl vc_{op}"])
            if op == "get":
                code.extend([f"    cmp x0, #{value}", "    b.ne vc_trap"])
        for i, key in enumerate(keys):
            data.extend(["    .p2align 3", f"    .quad {len(key)}", f".key_{i}:"])
            if key:
                data.append("    .byte " + ", ".join(map(str, key)))
            operation("get", i, 0)
            operation("set_local", i, i+1)
        for i in range(len(keys)):
            operation("get", i, i+1)
            operation("set_local", i, i+100)
        operation("get", 0, 100)
        operation("set", 1, 101)
        for i in range(len(keys)):
            operation("get", i, i+100)
        code.extend(["    ldp x29, x30, [sp], #16", "    ret", "    .section .rodata", *data, "    .text"])
        image = self.execute(".Lmanaged_pair_scans:\n" + "\n".join(code))
        self.assertIn(bytes.fromhex("44 31 d8 69 c0 93 01 00 01"), image)
        self.assertIn(bytes.fromhex("49 89 7a 08 4c 89 d3"), image)

    def test_hash_and_compare_embedded_zero(self):
        key = b"\x80zero\0extended\xff"
        h = 0x811c9dc5
        for b in key:
            h = (h ^ b) * 0x1000193 & 0xffffffff
        h ^= h >> 16
        body = f"""
    stp x29, x30, [sp, #-16]!
    bl vc_dict
    adrp x19, .key
    add x19, x19, :lo12:.key
    mov x1, x19
    bl .Kfind
    cbnz x0, vc_trap
    movz x2, #{h & 65535}
    movk x2, #{h >> 16}, lsl #16
    cmp x1, x2
    b.ne vc_trap
    mov x0, x19
    mov x1, x19
    bl vc_equal
    b.ne vc_trap
    cbz x0, vc_trap
    cbnz x9, vc_trap
    mov x0, x19
    adrp x1, .other
    add x1, x1, :lo12:.other
    bl vc_equal
    b.hs vc_trap
    cbnz x0, vc_trap
    cmp x9, #{len(key) - 6}
    b.ne vc_trap
    ldp x29, x30, [sp], #16
    ret
.section .rodata
.p2align 3
    .quad {len(key)}
.key:
    .byte {", ".join(map(str, key))}
.p2align 3
    .quad {len(key)}
.other:
    .byte {", ".join(map(str, key.replace(b"extended", b"fxtended")))}
.text
"""
        plain = self.execute(body)
        fast = self.execute(".Lmanaged_pair_scans:\n" + body)
        for opcode in ("41 31 c5 44 0f af ea",          # FNV multiply
                       "48 8b 04 13 48 33 04 16 75",  # compare one complete word
                       "0f b6 04 13 3a 04 16 75"):    # compare the bounded tail
            self.assertGreater(fast.count(bytes.fromhex(opcode)), plain.count(bytes.fromhex(opcode)))

    def test_conditional_increment_keeps_flags_and_independent_entry(self):
        image = self.execute("""
    mov x0, #-1
    cmp x0, #0
    cinc x0, x0, lt
    b.ge vc_trap
    cbnz x0, vc_trap
    mov x25, #9
    cmp x0, #1
    cinc x25, x25, gt
    cmp x25, #9
    b.ne vc_trap
    cmp x25, #1
    cinc x25, x25, gt
    cmp x25, #10
    b.ne vc_trap
    mov x27, #9
    cmp x0, #0
    cinc x27, x27, hs
    adc x9, xzr, xzr
    cbz x9, vc_trap
    cmp x27, #10
    b.ne vc_trap
    mov x19, #3
    cmp x19, #2
    b .enter_inc
    cmp x19, #5
.enter_inc:
    cinc x19, x19, hi
    cmp x19, #4
    b.ne vc_trap
    cmp x19, #3
    cinc x19, x19, hi
    cmp x19, #5
    b.ne vc_trap
""")
        self.assertIn(bytes.fromhex("0f 9f c0 0f b6 c0"), image)
        self.assertIn(bytes.fromhex("0f 97 c0 0f b6 c0"), image)

    def test_bounds_flags_on_cold_exit(self):
        # The fast CMP/JAE enters a CMC/PUSHF save just before the
        # independent B.HS suffix. A direct jump enters after the save.
        cold = bytes.fromhex("f5 9c 41 8f 87 00 02 00 00 41 f6 87 00 02 00 00 01")
        hot = bytes.fromhex("48 39 fe 0f 83")
        for value, entry, check in (
                ("mov x1, #0", "", "b vc_trap"),
                ("mov x1, #1", "", "b.ne vc_trap"),
                ("mov x1, #-1", "", "b.eq vc_trap\n    b.pl vc_trap"),
                ("movz x1, #0x8000, lsl #48", "", "b.vc vc_trap"),
                ("mov x1, #0", "cmp x1, x1\n    b .enter", "b.ne vc_trap")):
            body = f"""
    {value}
    mov x2, #1
    cmp xzr, x2
    {entry}
    cmp x1, x2
.enter:
    b.hs .bounds
    nop
    cmp x1, #0
    b.ne vc_trap
    ret
.bounds:
    b.lo vc_trap
    adc x9, xzr, xzr
    cbz x9, vc_trap
    {check}
    mov x0, #42
    b .Kexit
"""
            status = 0 if check == "b vc_trap" else 42
            image = self.execute(body, status=status)
            # If the fallthrough consumes carry, the save must stay eager.
            live = self.execute(body.replace("    nop", "    adc x9, xzr, xzr\n    cbnz x9, vc_trap"),
                                status=status)
            self.assertEqual(image.count(cold), live.count(cold) + 1)
            self.assertEqual(image.count(hot), live.count(hot) + 1)

    def test_direct_call_replaces_flags_only_at_exact_target(self):
        early = bytes.fromhex("48 83 fb 2a 0f 82")
        for entry in ("cmp x0, #43", "ldr x2, [sp]\n    cmp x2, x0",
                      "ldp x2, x3, [sp]\n    cmp x0, x2"):
            with self.subTest(entry=entry):
                body = f"""
    mov x0, #43
    stp x0, x30, [sp, #-16]!
    cmp x0, #42
    b.lo vc_trap
    bl .check
    b.ne vc_trap
    ldp x0, x30, [sp], #16
    ret
.check:
    {entry}
    ret
"""
                self.assertIn(early, self.execute(body))
                for use in ("b.ls vc_trap", "adc x8, xzr, xzr\n    cbz x8, vc_trap",
                            "cset x8, hi\n    cbz x8, vc_trap",
                            "ldr x9, [sp]\n    b.ls vc_trap",
                            "b .other\n    cmp x0, x0\n.other:\n    b.ls vc_trap"):
                    custom = body.replace(".check:\n", ".check:\n    " + use + "\n")
                    self.assertNotIn(early, self.execute(custom))

    def test_call_does_not_skip_an_alternate_entry(self):
        # Enter the branch inside a different function. The adjacent CMP
        # at its public entry must not hide a live carry on this path.
        self.execute("""
    stp x29, x30, [sp, #-16]!
    mov x0, #43
    cmp x0, #42
    b.lo vc_trap
    bl .second
    ldp x29, x30, [sp], #16
    ret
.first:
    cmp x0, x0
.second:
    b.ls vc_trap
    ret
""")

    def test_boolean_branch(self):
        # Both outcomes discard X0 and immediately replace NZCV.
        image = self.execute("""
    mov x0, #21
    cmp x0, #37
    cset x0, lo
    cbz x0, .false
    movz x0, #41
    cmp x0, #41
    b.ne vc_trap
    ret
.false:
    movz x0, #42
    cmp x0, #42
    b vc_trap
""")
        self.assertIn(bytes.fromhex("48 83 fb 25 0f 83"), image)
        # Keep X0 and the carry on either edge. A branch into the last
        # instruction must see its supplied X0, independent of NZCV.
        for value in (1, 3):
            for op in ("cbz", "cbnz"):
                for entry in ("", "b .set", "b .test"):
                    truth = int(value < 2)
                    selected = (op == "cbnz") == bool(truth)
                    self.execute(f"""
    mov x1, #{value}
    mov x0, #{truth if entry == "b .test" else 17}
    cmp x1, #2
    {entry}
    cmp x1, #2
.set:
    cset x0, lo
.test:
    {op} x0, .taken
    {"b vc_trap" if selected else "b .check"}
.taken:
    {"nop" if selected else "b vc_trap"}
.check:
    {"b.hs" if truth else "b.lo"} vc_trap
    cmp x0, #{truth}
    b.ne vc_trap
""")

    def test_register_splits_need_flags_only_if_a_path_uses_them(self):
        # The split reads a register, never the incoming carry. Both
        # outgoing paths must replace the flags before any observer.
        direct = bytes.fromhex("48 83 fb 2a 0f 82")
        for split in ("cbz x4", "cbnz x4", "tbz x4, #1", "tbnz x4, #1"):
            for value in (0, 2):
                body = f"""
    mov x0, #43
    mov x4, #{value}
    cmp xzr, x0
    cmp x0, #42
    b.lo vc_trap
    {split}, .taken
    {{fall}}
    cmp x0, #43
    b.ne vc_trap
    ret
.taken:
    {{taken}}
    cmp x0, #43
    b.ne vc_trap
"""
                image = self.execute(body.format(fall="", taken=""))
                self.assertIn(direct, image, split)
                read = "adc x3, xzr, xzr\n    cbz x3, vc_trap"
                for fall, taken in ((read, ""), ("", read)):
                    image = self.execute(body.format(fall=fall, taken=taken))
                    self.assertNotIn(direct, image, split)

    def test_register_split_cycle_is_conservative(self):
        image = self.execute("""
    mov x0, #43
    mov x4, #1
    cmp x0, #42
    b.lo vc_trap
.again:
    cbz x4, .again
    cmp x0, #43
    b.ne vc_trap
""")
        self.assertNotIn(bytes.fromhex("48 83 fb 2a 0f 82"), image)

    def test_branch_only_boolean_can_skip_plain_jumps(self):
        direct = bytes.fromhex("48 83 fb 2a 0f 85")
        for value in (41, 42):
            body = f"""
    mov x0, #{value}
    cmp x0, #42
    cset x0, eq
    cbz x0, .false
    b .yes
    nop
.false:
    {{zero}}
    mov x0, #0
    b .done
.yes:
    {{one}}
    mov x0, #1
.done:
    cmp x0, #{int(value == 42)}
    b.ne vc_trap
"""
            self.assertIn(direct, self.execute(body.format(zero="", one="")))
            for zero, one in (("cbnz x0, vc_trap", ""), ("", "cbz x0, vc_trap")):
                self.assertNotIn(direct, self.execute(body.format(zero=zero, one=one)))

    def test_boolean_jump_keeps_independent_jump_entry(self):
        for op, branch in (("cbz", "84"), ("cbnz", "85")):
            for value in (41, 42):
                for entry in ("", "b .jump"):
                    yes = bool(entry) or ((op == "cbz") == (value == 42))
                    body = f"""
    mov x0, #{value}
    {entry}
    cmp x0, #42
    cset x0, eq
    {op} x0, .fall
.jump:
    b .yes
.fall:
    mov x0, #0
    b .done
.yes:
    mov x0, #1
.done:
    cmp x0, #{int(yes)}
    b.ne vc_trap
"""
                    image = self.execute(body)
                    self.assertIn(bytes.fromhex(f"48 83 fb 2a 0f {branch}"), image)

    def test_hot_branch_and_set(self):
        image = self.execute("""
    mov x0, #43
    cmp x0, #42
    b.lo vc_trap
    cmp x0, #42
    cset x0, hi
    cmp x0, #1
    b.ne vc_trap
""")
        # No PUSHF, flag store, or jump over the old consumer on the hot path.
        self.assertIn(bytes.fromhex("48 83 fb 2a 0f 82"), image)
        self.assertIn(bytes.fromhex("48 83 fb 2a 0f 97 c3 0f b6 db 48 83 fb 01"), image)

    def test_independent_conditional_entries(self):
        self.execute("""
    mov x1, #2
    cmp x1, #3
    b .enter_set
    cmp x1, #1
.enter_set:
    cset x0, lo
    cbz x0, vc_trap
    cmp x1, #2
    b .enter_branch
    cmp x1, #3
.enter_branch:
    b.ne vc_trap
    cmp x1, #0
    b .taken
    cmp x1, #3
.taken:
    b.hs .ok
    b vc_trap
.ok:
    nop
""")

    def test_live_flags_on_either_edge(self):
        self.execute("""
    mov x1, #2
    cmp x1, #3
    b.hs vc_trap
    adc x9, xzr, xzr
    cbnz x9, vc_trap
    cmp x1, #2
    b.eq .check
    cmp x1, #0
    b vc_trap
.check:
    b.ne vc_trap
    cmp x1, #1
    cset x0, gt
    mov x2, #0
    adc x2, x2, xzr
    cbz x2, vc_trap
    cmp x1, #3
    b.lo .success
    b vc_trap
.success:
    ret
""")

    def test_all_conditions_and_integer_extremes(self):
        lines = []
        for a in (0, 1, (1 << 63) - 1, 1 << 63, (1 << 64) - 1):
            for b in (0, 1, 1 << 63, (1 << 64) - 1):
                sign = 1 << 63
                neg = bool((a - b) & sign)
                overflow = bool((a ^ b) & (a ^ (a - b)) & sign)
                for i, value in ((1, a), (2, b)):
                    lines.append(f"    movz x{i}, #{value & 65535}")
                    for shift in (16, 32, 48):
                        lines.append(f"    movk x{i}, #{(value >> shift) & 65535}, lsl #{shift}")
                tests = (("eq", a == b), ("ne", a != b), ("hs", a >= b), ("lo", a < b),
                         ("mi", neg), ("pl", not neg), ("vs", overflow), ("vc", not overflow),
                         ("hi", a > b), ("ls", a <= b), ("ge", neg == overflow),
                         ("lt", neg != overflow), ("gt", a != b and neg == overflow),
                         ("le", a == b or neg != overflow))
                for cond, expected in tests:
                    lines.extend(["    cmp x1, x2", f"    cset x0, {cond}",
                                  f"    cmp x0, #{int(expected)}", "    b.ne vc_trap"])
        self.execute("\n".join(lines))


if __name__ == "__main__":
    unittest.main(verbosity=2)
