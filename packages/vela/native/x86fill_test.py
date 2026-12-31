"""Checked byte streams, fixed sums and word loops preserve their scalar results."""
import operator
import platform
import subprocess
import tempfile
import unittest
from pathlib import Path

import x86comparison_test
from x86row_test import load, MASK


BATCH = bytes.fromhex("49 83 c3 04 48 83 e9 04 48 83 f9 04 0f 87")
AVX2 = bytes.fromhex("c5 f9 6e c0 c4 e2 7d 58 c0")
PROBE = bytes.fromhex("31 c0 0f a2 83 f8 07 0f 82")


def stream(start, count, seed, factor, bias, shift, *, header=120, index=None, direct=False):
    """Emit the for-mut loop with a real runtime and check bytes against Python."""
    end = start + count
    frame = "#128" if end < 120 else f"#{(end + 9 + 4095) // 4096}, lsl #12"
    state = seed
    values = []
    for _ in range(count):
        state = (state * factor + bias) & MASK
        values.append((state >> shift) & 255)
    increment = [f"add x0, x0, #{bias}"] if bias < 4096 else load(1, bias) + ["add x0, x0, x1"]
    code = [
        "stp x29, x30, [sp, #-16]!", f"sub sp, sp, {frame}",
        f"mov x0, #{header}", "str x0, [sp]", "add x19, sp, #8",
        f"mov x20, #{start}", *load(21, seed), f"mov x24, #{end}",
        "mov x0, #241", f"strb w0, [x19, #{start-1}]", "strb w0, [x19, x24]",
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
    # Keep assembly size bounded for long streams. Check both guard bytes
    # and every output against the independent recurrence, including the tail.
    expected = [241, *values, 241]
    code.extend(["adrp x6, .expected", "add x6, x6, :lo12:.expected",
                 f"add x7, x19, #{start-1}", f"mov x8, #{len(expected)}",
                 ".verify:", "sub x8, x8, #1", "ldrb w9, [x6, x8]",
                 "ldrb w10, [x7, x8]", "cmp x9, x10", "b.ne vc_trap", "cbnz x8, .verify",
                 f"add sp, sp, {frame}", "ldp x29, x30, [sp], #16", "ret",
                 ".section .rodata", ".expected:"])
    for i in range(0, len(expected), 32):
        code.append("    .byte " + ", ".join(map(str, expected[i:i+32])))
    code.append("    .text")
    return "\n".join(code)


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class AffineFill(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def merge_words(self, count, op="and", start=1, *, short=None, alternate=False, alias=None):
        # The stack arrays have spare storage beyond the logical end. Check
        # every result and both guard regions against independent operations.
        stop = start + count
        size = stop + 2
        frame = (24 * (size + 1) + 15) & ~15
        left = [((i + 1) * 0x9e3779b97f4a7c15) & MASK for i in range(size)]
        right = [((i + 9) * 0x4b1f4d0cdeadbeef) & MASK for i in range(size)]
        out = [0xbacc0ffee] * size
        if alias == "shift":
            left[0] = size - 1  # header of destination, one word into left
        if alias == "header":
            out[-1], left[0] = size, 0
        code = ["stp x29, x30, [sp, #-16]!", f"sub sp, sp, #{frame}"]
        for k, (reg, array) in enumerate([(6, out), (7, left), (8, right)]):
            base = k * (size + 1) * 8
            header = stop - 1 if k == short else size
            code.extend([f"mov x3, #{header}", f"str x3, [sp, #{base}]", f"add x{reg}, sp, #{base+8}"])
            for index, value in enumerate(array):
                code.extend([*load(4, value), f"str x4, [x{reg}, #{index * 8}]"])
        if alias == "same":
            code.append("mov x6, x7")
            out = list(left)
        if alias == "shift":
            code.append("add x6, x7, #8")
            out = left[1:]
        if alias == "header":
            code.append("sub x6, x7, #8")
        code.extend([f"mov x19, #{start}", f"mov x10, #{stop}", "mov x0, x19", "mov x1, x10",
                     "cmp x0, x1", "b.hs .finish"])
        if alternate:
            code.extend(["mov x1, x19", "b .within"])
        code.extend([".Lrepeat17:", "mov x1, x19", ".within:", "mov x0, x6"])
        for k, reg in enumerate((6, 7, 8)):
            if k:
                code.extend(["str x0, [sp, #-16]!", "mov x1, x19", f"mov x0, x{reg}"])
            code.extend(["ldur x2, [x0, #-8]", "cmp x1, x2", "b.hs vc_trap",
                         "add x0, x0, x1, lsl #3"])
            if k:
                code.append("ldr x0, [x0]")
        code.extend(["mov x1, x0", "ldr x0, [sp], #16", f"{op} x0, x0, x1",
                     "ldr x1, [sp], #16", "str x0, [x1]", "add x0, x19, #1",
                     "mov x19, x0", "mov x1, x10", "cmp x0, x1", "b.lo .Lrepeat17", ".finish:"])
        epilogue = [f"add sp, sp, #{frame}", "ldp x29, x30, [sp], #16", "ret"]
        if short is not None or alias == "header":
            # A missed fault must return success, never a later assertion.
            return "\n".join(code + epilogue)
        code.extend(["b.ne vc_trap", "b.lo vc_trap"])
        if count:
            code.extend([f"cmp x2, #{size}", "b.ne vc_trap"])
        for reg in (0, 1, 10, 19):
            code.extend([f"cmp x{reg}, #{stop}", "b.ne vc_trap"])
        operation = {"and": operator.and_, "orr": operator.or_, "eor": operator.xor,
                     "add": operator.add, "sub": operator.sub}[op]
        for i in range(start, stop):
            out[i] = operation(left[i], right[i]) & MASK
            if alias == "shift":
                left[i + 1] = out[i]
        for i, value in enumerate(out):
            code.extend([*load(4, value), f"ldr x5, [x6, #{8*i}]", "cmp x5, x4", "b.ne vc_trap"])
        return "\n".join(code + epilogue)

    def test_word_prefix(self):
        mark = bytes.fromhex("6a 3c 58 6a 2a 5f 0f 05 90 90")
        for op, opcode in (("and", 0xdb), ("orr", 0xeb), ("eor", 0xef), ("add", 0xd4), ("sub", 0xfb)):
            for n in (0, 1, 2, 3, 10, 11, 37):
                with self.subTest(op=op, n=n):
                    image = self.execute(self.merge_words(n, op, start=1+n%2))
                    self.assertIn(bytes.fromhex(f"66 0f {opcode:02x} c1 f3 41 0f 7f 04 ca"), image)
                    if n == 37:
                        # Lower only the probe threshold in two private copies
                        # to test AVX2 and forced SSE2 with the same oracle.
                        threshold = bytes.fromhex("48 81 fa 00 10 00 00 0f 82")
                        self.assertEqual(image.count(threshold), 1)
                        wide = image.replace(threshold, bytes.fromhex("48 81 fa 11 00 00 00 0f 82"))
                        self.check_copy(wide, 0)
                        fallback = wide.replace(PROBE, PROBE[:-2] + b"\x90\xe9")
                        self.check_copy(fallback, 0)
                        # Confirm real SIMD entries, even if a mistaken
                        # preflight could produce correct scalar answers.
                        pair = bytes.fromhex("f3 0f 6f 04 ce f3 0f 6f 0c cf")
                        self.check_copy(fallback.replace(pair, mark), 42)
                        if Path("/proc/cpuinfo").exists():
                            avx2 = "avx2" in Path("/proc/cpuinfo").read_text().split()
                            block = bytes.fromhex(f"c5 fe 6f 44 ce 00 c5 fd {opcode:02x} 44")
                            self.check_copy(wide.replace(block, mark), 42 if avx2 else 0)

    def test_word_aliases_and_refusals(self):
        prefix = bytes.fromhex("66 0f db c1 f3 41 0f 7f 04 ca")
        for alias in ("same", "shift"):
            self.assertIn(prefix, self.execute(self.merge_words(19, alias=alias)))
        self.assertIn(prefix, self.execute(self.merge_words(19, start=0, alias="header"), status=70))
        self.assertIn(prefix, self.execute(self.merge_words(17, alternate=True)))
        for k in range(3):
            self.assertIn(prefix, self.execute(self.merge_words(18, short=k), status=70))
        code = self.merge_words(11)
        self.assertNotIn(prefix, self.execute(code.replace(".within:", ".within:\nnop")))
        # Reversing both operands and the condition preserves the answer
        # but violates this proof's expected shape without changing length.
        reverse = code.replace("cmp x1, x2", "cmp x2, x1").replace("b.hs vc_trap", "b.ls vc_trap")
        self.assertNotIn(prefix, self.execute(reverse))
        wrong = code.replace("mov x1, x19\nmov x0, x7", "mov x1, x10\nmov x0, x7")
        self.assertNotIn(prefix, self.execute(wrong, status=70))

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

    def test_aligned_byte_selection_in_wide_fills(self):
        for shift in (0, 7, 8, 15, 16, 23, 24):
            with self.subTest(shift=shift):
                body = stream(9, 16403, MASK-76, 0x1234567887654321, 0x314159265,
                              shift, header=16412)
                image = self.execute(body)
                index = 0 if shift % 8 else shift // 8
                gather = bytes(range(index, 16, 4)) + bytes([128])*12
                self.assertIn(gather * 2, image)
                vector_shift = bytes.fromhex("c5 fd 72 d0") + bytes([shift])
                self.assertEqual(vector_shift in image, bool(shift % 8))
                self.check_copy(image.replace(PROBE, PROBE[:-2] + b"\x90\xe9"), 0)

    def test_large_unaligned_stream_and_dispatch(self):
        # The threshold counts bytes remaining, not the absolute end index.
        # Verify every residue of the sixteen-lane path and its full-width state.
        start = 11
        for extra in range(-1, 16):
            count = 16384 + extra
            with self.subTest(count=count):
                body = stream(start, count, MASK-6, 0x1234567887654321, 0x80300001234,
                              (0, 11, 24)[extra % 3], header=start+count)
                image = self.execute(body)
                self.assertEqual(image.count(AVX2), 1)
                self.assertIn(bytes.fromhex("c5 f9 6c c1 c4 c1 7a 7f 04 3a"), image)
                self.assertEqual(image.count(PROBE), 1)
                if extra == 0:
                    # Make the first CPUID guard unconditional in a private
                    # copy. The grouped scalar path must pass the same checks.
                    self.check_copy(image.replace(PROBE, PROBE[:-2] + b"\x90\xe9"), 0)
                if extra in (-1, 0) and Path("/proc/cpuinfo").exists():
                    # In a second copy, exit(42) at the vector entry to
                    # distinguish a real AVX2 run from silent scalar fallback.
                    entry = bytes.fromhex("6a 3c 58 6a 2a 5f 0f 05 90")
                    avx2 = "avx2" in Path("/proc/cpuinfo").read_text().split()
                    self.check_copy(image.replace(AVX2, entry), 42 if extra == 0 and avx2 else 0)

    def check_copy(self, image, status):
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "probe"
            exe.write_bytes(image)
            exe.chmod(0o700)
            result = subprocess.run([exe], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)

    def test_long_stream_short_buffer(self):
        # One byte short must reach the original checked access and trap.
        body = stream(7, 16391, MASK, 12345, 70, 17, header=16397)
        self.assertIn(AVX2, self.execute(body, status=70))

    def fixed_sum(self, width, *, start=3, skip=5, spare=0, alternate=False):
        # Start near the wrapping boundary. For a short header, retain
        # all bytes in storage to distinguish skipped checks from a fault.
        stop = start + skip + width
        raw = bytes((i * 197 + 98) & 255 for i in range(stop + max(spare, 0)))
        val = sum(raw[start+skip:stop]) - 17
        code = [
            ".Lmanaged_scans:", "stp x29, x30, [sp, #-16]!",
            "adrp x25, .data50", "add x25, x25, :lo12:.data50",
            f"mov x19, #{start}", "mov x23, #-17",
            "mov x0, x19\nb .alternate" if alternate else "",
            "mov x0, x19", ".alternate:", f"add x0, x0, #{skip}",
            "mov x12, x0", "mov x0, x19", f"add x0, x0, #{skip + width}",
            "mov x21, x0", "mov x0, x12", "mov x24, x0", "mov x1, x21", "mov x0, x24",
            "cmp x0, x1", "b.hs vc_trap", ".Lrepeat321:", "mov x2, x25",
            "and x3, x2, #0x7fffffffffffffff", "ldur x4, [x3, #-8]",
            "cmp x4, x1", "b.lo vc_trap", "tbz x2, #63, .raw50", "ldr x2, [x3]",
            ".raw50:", "add x2, x2, x0", "sub x1, x1, x0",
            "mov x0, x23", "bl .Ksum_bytes",
            "b.ne vc_trap" if spare == 0 else "b.ls vc_trap",
            f"add x5, x25, #{stop}", "cmp x2, x5", "b.ne vc_trap", "cbnz x1, vc_trap",
        ]
        for reg, value in [(0, val), (3, raw[stop-1]),
                           (4, stop + spare), (12, start + skip), (21, stop), (24, start + skip)]:
            code.extend([*load(5, value), f"cmp x{reg}, x5", "b.ne vc_trap"])
        code.extend(["ldp x29, x30, [sp], #16", "ret", ".section .rodata",
                     f".quad {stop + spare}", ".data50:", ".byte " + ", ".join(map(str, raw)), ".text"])
        return "\n".join(code)

    def test_fixed_byte_range_sums(self):
        prefix = bytes.fromhex("f3 0f 6f 07 66 0f f6 c1")
        for width in range(15, 66):
            with self.subTest(width=width):
                image = self.execute(self.fixed_sum(width, spare=width % 3))
                self.assertEqual(prefix in image, 16 <= width <= 64)
        self.assertIn(prefix, self.execute(self.fixed_sum(27, alternate=True)))
        self.assertIn(prefix, self.execute(self.fixed_sum(29, spare=-1), status=70))
        code = self.fixed_sum(32)
        # A changed operation or an inserted instruction defeats the proof.
        self.assertNotIn(prefix, self.execute(code.replace("mov x0, x12", "mov x0, x12\nnop")))
        self.assertNotIn(prefix, self.execute(code.replace("mov x0, x23", "mov x0, x21"), status=70))
        self.assertNotIn(prefix, self.execute(code, replace=(
            b".Ksum_byte:\n    ldrb w3, [x2], #1",
            b".Ksum_byte:\n    nop\n    ldrb w3, [x2], #1")))
        # Wrapped stop would make the original unsigned range empty.
        self.assertIn(prefix, self.execute(code.replace("mov x19, #3", "mov x19, #-20"), status=70))
        # A tagged view points through the descriptor to unaligned storage.
        tagged = code.replace("mov x19, #3", """
    mov x26, x25
    sub sp, sp, #16
    mov x0, #40
    stp x0, x25, [sp]
    add x25, sp, #8
    movz x0, #32768, lsl #48
    add x25, x25, x0
    mov x19, #3""").replace("add x5, x25, #40", "add x5, x26, #40\nadd sp, sp, #16")
        self.assertIn(prefix, self.execute(tagged))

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
    cmp x20, #65
    b.lo .head
    ldp x29, x30, [sp], #16
""")
        self.assertTrue(bytes.fromhex("f3 0f 7e 07 66 0f f6 c1") in image)
        self.assertTrue(bytes.fromhex("48 8b 44 37 f8 8d 0c f5") in image)


if __name__ == "__main__":
    unittest.main()
