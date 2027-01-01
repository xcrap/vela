"""Native allocations must preserve the layout and behavior of the managed arena."""
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

from x86comparison_test import CORE, LINKER

CONSTRUCTOR = bytes.fromhex("49 89 5e f0 4d 89 5e f8")
PAIR = bytes.fromhex("49 c7 02 31 00 00 00 49 c7 42 08 03 00 00 00")
FAST = bytes.fromhex("48 81 fb fc 01 00 00 0f 83")


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class SmallArrays(unittest.TestCase):
    def execute(self, body, *, marker=True, capacity=4096, status=0, changed=False,
                pair=True, exact=True, carve=True, wrappers=True, bound=True, collector=True,
                sweep_probe=False, split=True, mapped_bounds=True, mark=True, live=True,
                trap=True, initializers=0, index_probe=False, low_stack=False, growth=True):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            kernel = folder / "kernel.s"
            runtime = "".join((CORE / f"{name}.s").read_text() for name in
                              ("linker", "kernel", "collections", "io", "values", "checks"))
            runtime = runtime.replace(".skip 234881024", f".skip {capacity}")
            runtime += "\n.bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n" + (CORE / "arena.s").read_text()
            if low_stack:
                runtime = runtime.replace(".Karena:", ".skip 4096\n.Karena:")
            if not marker:
                runtime = runtime.replace(".Aword_tail_v1:", "")
            if changed:
                runtime = runtime.replace(".Azero_bulk:\n    stp xzr, xzr, [x12]",
                                          ".Azero_bulk:\n    stp x2, xzr, [x12]")
            if not pair:
                runtime = runtime.replace("add x1, x9, #80", "add x1, x9, #96")
            if not exact:
                runtime = runtime.replace("str x12, [x10, #2240]", "str x12, [x10, #2248]")
            if not carve:
                runtime = runtime.replace("ldr x10, [x10, #2216]", "ldr x10, [x10, #2224]")
            if not split:
                runtime = runtime.replace(".Asplit:\n    sub x12, x11, x20\n    cmp x12, #32",
                                          ".Asplit:\n    sub x12, x11, x20\n    cmp x12, #48")
            if not bound:
                runtime = runtime.replace("cmp x0, #4064", "cmp x0, #4048")
            if not growth:
                runtime = runtime.replace("mov x0, #8\n    b .Knew_data",
                                          "mov x0, #16\n    b .Knew_data")
            if not collector:
                runtime = runtime.replace("lsr x11, x6, #7", "lsr x11, x6, #6")
                runtime = runtime.replace("and x2, x2, #0x7fffffffffffffff", "mov x2, x2")
                runtime = runtime.replace("mov x14, #276", "mov x14, #275")
                runtime = runtime.replace("tbz x6, #1, .Asweep_next", "tbz x6, #0, .Asweep_next")
            if not trap:
                runtime = runtime.replace("cmp x9, #32\n    b.lo vc_trap",
                                          "cmp x9, #32\n    b.lo .other_trap")
                runtime += "\n.text\n.other_trap:\n    b vc_trap\n"
            if not mapped_bounds:
                runtime = runtime.replace("cmp x2, x13\n    b.hs .Ascan", "cmp x2, x13\n    b.hi .Ascan")
            if not mark:
                runtime = runtime.replace("str w26, [x5, #4]", "str wzr, [x5, #4]")
            if not live:
                runtime = runtime.replace("orr x7, x7, #1\n    str x7, [x5]",
                                          "orr x7, x7, #2\n    str x7, [x5]")
            if index_probe:
                runtime = runtime.replace(".Aroots:\n", ".Aroots:\n    ret\n")
            if sweep_probe:
                # Exit at the region boundary to inspect the sweep loop's
                # registers, including the last loaded size and next address.
                runtime = runtime.replace(".Asweep_region:\n",
                                          ".Asweep_region:\n    ldp x29, x30, [sp], #16\n    ret\n")
                runtime += "\n.text\n.probe_sweep:\n    stp x29, x30, [sp, #-16]!\n    b .Asweep_block\n"
            if not wrappers:
                runtime = runtime.replace(".Kpair_ready:\n", ".Kpair_ready:\n    mov x0, x0\n")
            kernel.write_text(runtime)
            source = folder / "probe.s"
            source.write_text(".text\n.Lmanaged_pair_scans:\nvc_main:\n"
                              "    stp x29, x30, [sp, #-16]!\n" + body +
                              "\n    ldp x29, x30, [sp], #16\n    ret\n")
            exe = folder / "probe"
            subprocess.run([LINKER, source, "-o", exe, "--kernel", kernel], check=True, timeout=30)
            if low_stack:
                # Mark the fused path in header padding. Ordinary constructors
                # leave it zero, so both sides of the guard are observable.
                padding = bytes.fromhex("4d 89 46 10 49 c7 46 18 00 00 00 00")
                image = exe.read_bytes()
                self.assertEqual(image.count(padding), 1)
                exe.write_bytes(image.replace(padding, padding[:-4] + b"\x01\0\0\0"))
            exe.chmod(0o700)
            result = subprocess.run([exe], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)
            image = exe.read_bytes()
            arena = marker and exact and carve and not changed
            indexed = arena and collector and trap
            self.assertEqual(bytes.fromhex("44 8d 41 7f 41 c1 e8 07") in image, indexed)
            self.assertEqual(bytes.fromhex("8d 57 7f c1 ea 07 41 83 c2 08 45 39 c2 77") in image,
                             indexed)
            self.assertEqual(bytes.fromhex("f3 43 0f 7f 4c 93 e0 f3 43 0f 7f 4c 93 f0") in image,
                             indexed)
            self.assertEqual(bytes.fromhex("66 43 0f 7e 0c 93 41 ff c2 41 39 d2 72") in image, indexed)
            lookahead = bytes.fromhex(
                "8d ba 00 10 00 00 39 cf 73 1c "
                "0f 18 8c 10 00 02 00 00 0f 18 8c 10 00 04 00 00 "
                "0f 18 8c 10 00 08 00 00 0f 18 0c 38")
            self.assertEqual(lookahead in image, indexed)
            self.assertEqual(bytes.fromhex("48 8b 3b 48 0f ba f7 3f 48 89 fa 48 29 c2 48 39 ca 72") in image, arena and collector)
            self.assertEqual(bytes.fromhex("4c 39 c7 72 05 4c 39 df 72") in image,
                             arena and collector and mapped_bounds)
            self.assertEqual(bytes.fromhex("45 89 1a 66 4d 0f 7e fb 45 89 5a 04") in image,
                             arena and collector and mapped_bounds and mark)
            self.assertEqual(bytes.fromhex("4c 8b 1c c1 4c 89 02 4c 89 5a 08") in image,
                             arena and collector)
            self.assertEqual(bytes.fromhex("8b 08 f6 c1 02 75") in image, arena and collector)
            self.assertEqual(bytes.fromhex("83 ca 01 48 89 10 48 8d 44 10 ff") in image,
                             arena and collector and live)
            arrays = arena and bound
            recycle = arrays and collector and split
            self.assertEqual(bytes.fromhex("4d 0f bd db 41 83 f3 3f 44 29 d8") in image, recycle)
            self.assertEqual(FAST in image, arrays)
            matched = arena and pair
            self.assertEqual(PAIR in image, matched)
            self.assertEqual(bytes.fromhex("f3 0f 7f 44 13 f0 83 ea 40 77") in image, arrays or matched)
            self.assertEqual(bytes.fromhex("48 81 fb e0 0f 00 00 0f 83") in image, arrays)
            self.assertEqual(bytes.fromhex("48 81 fb f8 03 00 00 0f 83") in image, arrays)
            emitted = 3 * int(arrays) + int(matched) * (3 if wrappers else 1)
            self.assertEqual(image.count(bytes.fromhex("48 ff c8 48 39 d0 73")), emitted + initializers)
            self.assertEqual(image.count(bytes.fromhex("49 83 ee 20 49 89 1e 49 89 5e 08 4d 89 46 10")),
                             initializers)
            ends = bytes.fromhex("f3 0f 7f 03 f3 0f 7f 44 13 f0 83 ea 20 76")
            probe = bytes.fromhex("b8 40 11 00 00 29 d0 c1 e8 04 4c 8b 14 c1")
            self.assertEqual(image.count(probe), emitted + initializers)
            self.assertEqual(image.count(bytes.fromhex("4e 8d 94 19")), emitted + initializers)
            self.assertEqual(image.count(ends), emitted + int(recycle))
            self.assertEqual(image.count(CONSTRUCTOR), 2 if matched and wrappers else 0)
            self.assertEqual(bytes.fromhex("31 c0 f3 48 ab 49 89 f8 48 89 d7") in image,
                             marker and not changed)
            return image

    def test_drop_vector_reuse(self):
        # Two 160-byte extents share bin 266. Reuse must restore the
        # exact chain and clear large dirty payloads before any sweep.
        self.execute("""
    adrp x21, .Abins
    add x21, x21, :lo12:.Abins
    mov x0, #4096
    str x0, [x21, #2304]
    mov x0, #16
    bl vc_array
    mov x19, x0
    mov x0, #16
    bl vc_array
    mov x20, x0
    mov x7, #-1
    str x7, [x19]
    str x7, [x20, #136]
    mov x8, #16
    stp x8, x8, [sp, #-32]!
    stp x19, xzr, [sp, #16]
    stp x8, x8, [sp, #-32]!
    stp x20, xzr, [sp, #16]
    str x8, [x21, #2200]
    mov x0, #47
    mov x1, #93
    cmp x0, x1
.Lvector_drop_v1_1:
    add sp, sp, #32
.Lvector_drop_v1_2:
    add sp, sp, #32
    b.hs vc_trap
    cmp x0, #47
    b.ne vc_trap
    cmp x1, #93
    b.ne vc_trap
    ldr x8, [x21, #2200]
    cbnz x8, vc_trap
    ldr x8, [x21, #2272]
    cmp x8, #1024
    b.ne vc_trap
    ldr x8, [x21, #2312]
    add x7, x20, #144
    cmp x8, x7
    b.ne vc_trap
    mov x0, #16
    bl vc_array
    cmp x0, x19
    b.ne vc_trap
    ldr x8, [x0]
    cbnz x8, vc_trap
    ldr x8, [x21, #2272]
    cmp x8, #1024
    b.ne vc_trap
    mov x0, #16
    bl vc_array
    cmp x0, x20
    b.ne vc_trap
    ldr x8, [x0, #136]
    cbnz x8, vc_trap
    ldr x8, [x21, #2272]
    cbnz x8, vc_trap
""")

    def test_drop_vector_guards(self):
        # An unknown marker, different stack operation, invalid header,
        # missing owner or changed free-list contract must do nothing.
        body = """
    mov x0, #16
    bl vc_array
    mov x19, x0
    mov x8, #16
    stp x8, x8, [sp, #-32]!
    stp x19, xzr, [sp, #16]
.Lvector_drop_v1_7:
    add sp, sp, #32
    ldur x9, [x19, #-16]
    cmp x9, #161
    b.ne vc_trap
"""
        self.execute(body, split=False)
        self.execute(body, marker=False)
        self.execute(body.replace("v1_7:", "v1_bad:"))
        self.execute(body.replace("#32\n    ldur", "#16\n    add sp, sp, #16\n    ldur"))
        self.execute(body.replace("mov x8, #16", "mov x8, #17"))
        self.execute(body.replace("stp x19, xzr", "stp xzr, xzr"))
        for size in (1, 16, 160, 162, 163, 177, 4097):
            changed = body.replace("mov x8, #16", f"mov x9, #{size}\n    stur x9, [x19, #-16]\n    mov x8, #16")
            self.execute(changed.replace("cmp x9, #161", f"mov x8, #{size}\n    cmp x9, x8"))

    @staticmethod
    def word_series(count):
        return f"""
    movz x22, #{count & 65535}
    movk x22, #{count >> 16}, lsl #16
    stp xzr, xzr, [sp, #-32]!
    stp xzr, xzr, [sp, #16]
    mov x0, sp
    mov x21, x0
    movz x0, #0
    mov x12, x0
    mov x0, x22
    mov x20, x0
    mov x0, x12
    mov x19, x0
    mov x1, x20
    mov x0, x19
    cmp x0, x1
    b.hs .done
.Lrepeat932:
    mov x0, x19
    mov x1, x0
    mov x0, x21
    bl vc_push
    add x19, x19, #1
    mov x1, x20
    cmp x19, x1
    b.lo .Lrepeat932
.done:
"""

    def test_word_vector_tail_reuse(self):
        # Drop a dirty allocation, then grow a new vector over it.
        # Check every word, spare slot, padding and the first word
        # past the physical extent. An ordinary array reusing the
        # second vector's storage must also see a zeroed payload.
        for count in (65536, 65537, 131071, *range(131072, 131080), 4194304):
            capacity = 1 << (count - 1).bit_length()
            extent = 8 * capacity + 32
            body = f"""
    movz x26, #{capacity >> 16}, lsl #16
    mov x0, x26
    bl vc_array
    mov x24, x0
    add x23, x24, x26, lsl #3
    mov x25, #-1
    stp x25, x25, [x23]
    str x25, [x23, #16]
    stur x25, [x23, #-8]
    stp x26, x26, [sp, #-32]!
    stp x24, xzr, [sp, #16]
    cmp x24, x0
.Lvector_drop_v1_47:
    add sp, sp, #32
    b.ne vc_trap
    cmp x24, x0
    b.ne vc_trap
    adrp x27, .Kused
    ldr x7, [x27, :lo12:.Kused]
    cbnz x7, vc_trap
    adrp x28, .Adirty_end
    ldr x7, [x28, :lo12:.Adirty_end]
    add x6, x23, #16
    cmp x7, x6
    b.ne vc_trap
""" + self.word_series(count) + """
    b.ne vc_trap
    cmp x19, x22
    b.ne vc_trap
    ldp x4, x5, [sp]
    cmp x4, x22
    b.ne vc_trap
    cmp x5, x26
    b.ne vc_trap
    ldp x6, x7, [sp, #16]
    cbnz x7, vc_trap
    cmp x6, x24
    b.ne vc_trap
    ldur x9, [x6, #-8]
    cmp x9, x26
    b.ne vc_trap
    mov x8, #0
.active:
    ldr x9, [x6, x8, lsl #3]
    cmp x9, x8
    b.ne vc_trap
    add x8, x8, #1
    cmp x8, x22
    b.lo .active
    add x7, x26, #2
.spare:
    ldr x9, [x6, x8, lsl #3]
    cbnz x9, vc_trap
    add x8, x8, #1
    cmp x8, x7
    b.lo .spare
    ldr x9, [x23, #16]
    cmp x9, x25
    b.ne vc_trap
.Lvector_drop_v1_48:
    add sp, sp, #32
    ldr x7, [x27, :lo12:.Kused]
    cbnz x7, vc_trap
    mov x0, x26
    bl vc_array
    ldr x9, [x0, #8]
    cbnz x9, vc_trap
    sub x22, x22, #1
    ldr x9, [x0, x22, lsl #3]
    cbnz x9, vc_trap
"""
            with self.subTest(count=count):
                image = self.execute(body, capacity=extent+16)
                self.assertIn(bytes.fromhex("49 8d 5a 10 48 8d 3c c3 29 c1 31 c0 f3 48 ab"), image)

    def test_word_reserve_guards(self):
        probe = bytes.fromhex("ff c8 0f bd c8 ff c1 bb 01 00 00 00 d3 e3")
        for count in (0, 1, 16, 65537):
            body = self.word_series(count) + """
    ldr x8, [sp]
    cmp x8, x22
    b.ne vc_trap
    add sp, sp, #32
"""
            with self.subTest(count=count):
                self.assertIn(probe, self.execute(body, capacity=2097152))
                self.assertNotIn(probe, self.execute(body, capacity=2097152, marker=False))
                self.assertNotIn(probe, self.execute(body, capacity=2097152, bound=False))
                self.assertNotIn(probe, self.execute(body, capacity=2097152, split=False))
                self.assertNotIn(probe, self.execute(body, capacity=2097152, growth=False))
                altered = body.replace("mov x0, sp", "mov x0, sp\n    mov x0, x0")
                self.assertNotIn(probe, self.execute(altered, capacity=2097152))
        # One byte short of the final allocation. Above the largest
        # power of two, preserve the original failing growth step.
        for count, size in ((65537, 8*131072+31), (4194305, 8*4194304+32)):
            body = self.word_series(count) + "    add sp, sp, #32\n"
            self.execute(body, capacity=size, status=70)

    def test_word_drop_guards(self):
        # A later allocation or an inconsistent owner must prevent
        # rewinding the arena, including at the first large size.
        for change in ("mov x0, #1\n    bl vc_array", "mov x7, #509", "mov x8, #507",
                       "mov x9, #4098\n    stur x9, [x19, #-16]",
                       "mov x9, #1\n    stur w9, [x19, #-12]"):
            body = f"""
    mov x0, #508
    bl vc_array
    mov x19, x0
    mov x7, #508
    mov x8, #508
    {change}
    adrp x20, .Kused
    ldr x21, [x20, :lo12:.Kused]
    stp x7, x8, [sp, #-32]!
    stp x19, xzr, [sp, #16]
.Lvector_drop_v1_55:
    add sp, sp, #32
    ldr x9, [x20, :lo12:.Kused]
    cmp x9, x21
    b.ne vc_trap
"""
            with self.subTest(change=change):
                self.execute(body, capacity=16384)

    def test_empty_byte_vector_growth(self):
        # The large cases cannot fit in this regular arena. A proven
        # series requests the final mapping directly, with ordinary
        # zeroed spare capacity and the same power-of-two header.
        probe = bytes.fromhex("ff c8 0f bd c8 ff c1 bb 01 00 00 00 d3 e3")
        for count in (9, 511, 524289, 1048576, 1048577, 4194304):
            capacity = 1 << (count - 1).bit_length()
            body = f"""
    movz x22, #{count & 65535}
    movk x22, #{count >> 16}, lsl #16
    stp xzr, xzr, [sp, #-32]!
    stp xzr, xzr, [sp, #16]
    mov x0, sp
    mov x21, x0
    movz x0, #0
    mov x12, x0
    mov x0, x22
    mov x20, x0
    mov x0, x12
    mov x19, x0
    mov x1, x20
    mov x0, x19
    cmp x0, x1
    b.hs .done
.Lrepeat931:
    mov x0, x19
    and x0, x0, #255
    mov x1, x0
    mov x0, x21
    bl vc_push_byte
    add x19, x19, #1
    mov x1, x20
    cmp x19, x1
    b.lo .Lrepeat931
.done:
    b.ne vc_trap
    cmp x19, x22
    b.ne vc_trap
    ldp x4, x5, [sp]
    cmp x4, x22
    b.ne vc_trap
    movz x8, #{capacity & 65535}
    movk x8, #{capacity >> 16}, lsl #16
    cmp x5, x8
    b.ne vc_trap
    ldp x6, x7, [sp, #16]
    cbnz x7, vc_trap
    ldur x9, [x6, #-8]
    cmp x9, x8
    b.ne vc_trap
    add x6, x6, x22
    sub x9, x6, #1
    ldrb w7, [x9]
    cmp x7, #{(count - 1) & 255}
    b.ne vc_trap
    ldrb w7, [x6]
    cbnz x7, vc_trap
    add sp, sp, #32
"""
            with self.subTest(count=count):
                self.assertIn(probe, self.execute(body))
                if count == 9:
                    self.assertNotIn(probe, self.execute(body.replace("mov x0, sp", "mov x0, sp\n    mov x0, x0")))
                    self.assertNotIn(probe, self.execute(body, marker=False))

    def test_local_initializers(self):
        # Dirty every payload byte. Check active values, unused capacity,
        # the spare NUL and padding, and the sentinel after the extent.
        for mode, capacity, count in (("pair", 2, 2), ("pair", 4, 2), ("words", 5, 3),
                                     *(("words", n, n) for n in range(1, 18)), ("words", 32, 32),
                                     *(("words", n, n) for n in (23, 24, 31, 33, 48, 49)),
                                     ("bytes", 1, 1), ("bytes", 15, 15), ("bytes", 16, 16),
                                     ("bytes", 33, 33), ("bytes", 40, 37),
                                     *(("bytes", n, n) for n in (63, 64, 65, 127, 128, 129)),
                                     *(("seeded", n, n) for n in (1, 15, 64, 65, 144))):
            byte = mode in ("bytes", "seeded")
            width = 1 if byte else 8
            extent = (capacity * width + 32) & -16
            allocate = ["bl vc_bytes"] if byte else [
                "lsr x9, x0, #23", "cbz x9, .fits", "b .Kallocation_error", ".fits:", "bl vc_array"]
            code = ["adrp x24, .Karena", "add x24, x24, :lo12:.Karena", "mov x25, #-1",
                    *(f"str x25, [x24, #{i}]" for i in range(16, extent+1, 8)),
                    f"mov x4, #{extent}", "adrp x5, .Alimit", "str x4, [x5, :lo12:.Alimit]",
                    "add x4, x24, x4", "adrp x5, .Adirty_end", "str x4, [x5, :lo12:.Adirty_end]",
                    "sub sp, sp, #16", "mov x29, sp", "mov x23, #17", "mov x28, #0", "mov x9, #91",
                    f"mov x22, #{count}", f"mov x0, #{capacity}", "stp xzr, x0, [sp, #-32]!",
                    "stp xzr, xzr, [sp, #16]", "cbz x0, .empty", *allocate, "str x0, [sp, #16]",
                    ".empty:", "mov x0, sp"]
            if mode == "pair":
                code.extend(["mov x21, x0", "mov x0, x23", "add x0, x0, #1", "mov x1, x0",
                             "mov x0, x21", "bl vc_push", "mov x0, x23", "mov x1, x22",
                             "eor x0, x0, x1", "mov x1, x0", "mov x0, x21", "bl vc_push",
                             "b.pl vc_trap", "b.hs vc_trap", "cmp x1, #19", "b.ne vc_trap"])
                values = [18, 19]
            else:
                value = ["mov x0, x19", "and x0, x0, #15"] if byte else [
                    "mov x0, x23", "mov x12, x0", "mov x0, x19", "movz x1, #3", "mul x0, x0, x1",
                    "mov x1, x0", "mov x0, x12", "eor x0, x0, x1"]
                if mode == "seeded":
                    value = ["movz x0, #86", "mov x12, x0", "mov x0, x23", "mov x1, x19",
                             "add x0, x0, x1", "and x0, x0, #7", "mov x1, x0", "mov x0, x12",
                             "add x0, x0, x1"]
                code.extend(["mov x21, x0" if byte else "str x0, [x29, #8]", "movz x0, #0",
                             "mov x12, x0", "mov x0, x22", "mov x20, x0", "mov x0, x12",
                             "mov x19, x0", "mov x1, x20", "mov x0, x19", "cmp x0, x1",
                             "b.hs .done", ".Lrepeat93:", *value, "mov x1, x0",
                             "mov x0, x21" if byte else "ldr x0, [x29, #8]",
                             "bl vc_push_byte" if byte else "bl vc_push", "add x19, x19, #1",
                             "mov x1, x20", "cmp x19, x1", "b.lo .Lrepeat93", ".done:",
                             "b.ne vc_trap", "b.lo vc_trap", "cmp x1, x22", "b.ne vc_trap",
                             "cmp x19, x22", "b.ne vc_trap", "cmp x20, x22", "b.ne vc_trap",
                             "cbnz x28, .checked", "mov x28, #1", "sub x19, x19, #1", "ret",
                             ".checked:", "mov x21, x21" if byte else "ldr x21, [x29, #8]"])
                values = [i & 15 if byte else 17 ^ (i * 3) for i in range(count)]
                if mode == "seeded":
                    values = [86 + ((17 + i) & 7) for i in range(count)]
            code.extend(["mov x4, sp", "cmp x0, x4", "b.ne vc_trap", "cmp x21, x4", "b.ne vc_trap",
                         "cmp x2, x22", "b.ne vc_trap", f"cmp x9, #{91 if byte else capacity}",
                         "b.ne vc_trap", "ldp x4, x5, [sp]", "cmp x4, x22", "b.ne vc_trap",
                         f"cmp x5, #{capacity}", "b.ne vc_trap", "ldp x6, x7, [sp, #16]",
                         "cbnz x7, vc_trap", "cmp x6, x12", "b.ne vc_trap", "add x4, x24, #16",
                         "cmp x4, x6", "b.ne vc_trap", "ldp x4, x5, [x24]",
                         f"cmp x4, #{extent+1}", "b.ne vc_trap", f"cmp x5, #{capacity}", "b.ne vc_trap"])
            for i, value in enumerate(values):
                read = f"ldrb w4, [x6, #{i}]" if byte else f"ldr x4, [x6, #{8*i}]"
                code.extend([read, f"cmp x4, #{value}", "b.ne vc_trap"])
            for i in range(count * width, extent - 16):
                code.extend([f"ldrb w4, [x6, #{i}]", "cbnz x4, vc_trap"])
            code.extend([f"ldr x4, [x24, #{extent}]", "cmp x4, x25", "b.ne vc_trap", "add sp, sp, #48"])
            with self.subTest(mode=mode, capacity=capacity, count=count):
                body = "\n".join(code)
                image = self.execute(body, initializers=1)
                guard = bytes.fromhex("4d 89 c3 83 f8 03 0f 85")
                self.assertEqual(image.count(guard), int(mode == "words"))
                if byte:
                    guard = bytes.fromhex("83 f8 03 0f 85")
                    self.assertIn(bytes.fromhex("62 c1 7f 49 7f 02"), image)
                    self.assertEqual(image.count(guard), 1)
                if (mode == "words" and count in (3, 8, 17, 33)) or (byte and count in (1, 64, 65)):
                    # Exercise the original paths even on AVX-512 hosts.
                    # Force the width test to decline, never to accept.
                    with tempfile.TemporaryDirectory() as work:
                        exe = Path(work) / "probe"
                        exe.write_bytes(image.replace(guard, guard[:-2] + b"\x90\xe9"))
                        exe.chmod(0o700)
                        subprocess.run([exe], check=True, timeout=5)
                if capacity in (2, 7, 15):
                    self.execute(body, marker=False)
                    self.execute(body.replace("mov x0, sp", "mov x0, sp\nmov x0, x0"))
                    self.execute(body, bound=False)
                if mode == "words" and count == 7:
                    # An alternate entry inside the constructor must run
                    # the complete scalar path, including the original BL.
                    alternate = body.replace("stp xzr, x0, [sp, #-32]!",
                                             "stp xzr, x0, [sp, #-32]!\nb .alt\n"
                                             "stp xzr, x0, [sp, #-32]!\n.alt:")
                    self.execute(alternate, initializers=1)
                    # Direct the frame slot at the header padding. Its
                    # original store must still be visible on a miss.
                    alias = body.replace("mov x29, sp", "sub x29, sp, #16")
                    self.execute(alias.replace("cbnz x7, vc_trap", "cmp x7, x21\nb.ne vc_trap"),
                                 initializers=1)
                    # Model the bridge stack. The eight-byte frame slot ends
                    # exactly at the start of the arena. Moving it a byte
                    # farther would let the slot overwrite the block header.
                    low = body.replace("sub sp, sp, #16", "mov x27, sp\nsub x26, x24, #16\nmov sp, x26")
                    low = low.replace("add sp, sp, #48", "mov sp, x27")
                    hit = low.replace("cbnz x7, vc_trap", "cmp x7, #1\nb.ne vc_trap")
                    self.execute(hit, initializers=1, low_stack=True)
                    # Preserve the original frame store on the overlapping
                    # edge. Check the first byte it wrote into the arena.
                    overlap = low.replace("mov x29, sp", "sub x29, x24, #15")
                    overlap = overlap.replace(f"cmp x4, #{extent+1}", "lsr x7, x21, #56\ncmp x4, x7")
                    self.execute(overlap, initializers=1, low_stack=True)
                if mode == "pair" and capacity == 2:
                    # An empty vector must grow on its first push. One
                    # free slot still requires growth on the second push.
                    for small in (0, 1):
                        growing = body.replace("mov x0, #2", f"mov x0, #{small}")
                        growing = growing.split("b.pl vc_trap")[0] + """
    ldp x4, x5, [sp]
    cmp x4, #2
    b.ne vc_trap
    ldr x6, [sp, #16]
    ldp x7, x8, [x6]
    cmp x7, #18
    b.ne vc_trap
    cmp x8, #19
    b.ne vc_trap
    add sp, sp, #48
"""
                        self.execute(growing, initializers=1)

    def test_vector_pair(self):
        # Exercise every small payload extent, including coincident and
        # adjacent endpoint stores and the first nonempty middle range.
        # Check every aligned tail of a 64-byte middle group, the
        # transition to bulk clearing, and its maximum dirty size.
        for size in (1, 15, 16, 31, 47, 63, 79, 111, *range(32, 273, 16), 239, 4015):
            extent = (size + 80) & -16
            for dirty in (False, True):
                flags = "b.hs vc_trap\n    b.pl vc_trap"
                if not dirty and size >= 112:
                    flags = "b.lo vc_trap\n    b.mi vc_trap"
                setup = """
    adrp x3, .Adirty_end
    add x4, x19, #4096
    str x4, [x3, :lo12:.Adirty_end]
    mov x5, x19
.dirty:
    stp x4, x4, [x5], #16
    cmp x5, x4
    b.lo .dirty
""" if dirty else ""
                with self.subTest(size=size, dirty=dirty):
                    self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    {setup}
    mov x1, #99
    mov x2, #17
    mov x9, #{size}
    mov x10, #123
    mov x12, #35
    mov x0, #7
    mov x3, #{extent}
    adrp x4, .Alimit
    str x3, [x4, :lo12:.Alimit]
    str x1, [x19, #{extent}]
    bl .Kvector_pair
    {flags}
    b.eq vc_trap
    b.vs vc_trap
    cmp x1, #99
    b.ne vc_trap
    cmp x2, #17
    b.ne vc_trap
    cmp x9, #{size}
    b.ne vc_trap
    cmp x10, #123
    b.ne vc_trap
    cmp x12, #35
    b.ne vc_trap
    add x4, x19, #64
    cmp x0, x4
    b.ne vc_trap
    ldp x5, x6, [x19]
    cmp x5, #49
    b.ne vc_trap
    cmp x6, #3
    b.ne vc_trap
    ldr x5, [x19, #16]
    cbnz x5, vc_trap
    ldr x5, [x19, #40]
    cbnz x5, vc_trap
    ldp x5, x6, [x19, #48]
    cmp x5, #{extent-47}
    b.ne vc_trap
    cmp x6, #7
    b.ne vc_trap
    adrp x4, .Kused
    ldr x4, [x4, :lo12:.Kused]
    cmp x4, #{extent}
    b.ne vc_trap
    add x4, x19, x4
.check:
    ldp x5, x6, [x0], #16
    cbnz x5, vc_trap
    cbnz x6, vc_trap
    cmp x0, x4
    b.lo .check
    ldr x5, [x0]
    cmp x5, #99
    b.ne vc_trap
""")

    def test_pair_exact_chain(self):
        self.execute("    mov x0, #0", exact=False)
        for index in (21, 63, 64, 127, 128, 191, 192, 255, 256, 270, 271):
            extent = (276 - index) * 16
            bitmap = 2240 + 8 * (index // 64)
            # Two dirty holes. Preserve other bits even on the last pop.
            with self.subTest(index=index):
                self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    adrp x20, .Abins
    add x20, x20, :lo12:.Abins
    mov x21, #{extent}
    add x22, x19, x21
    stp x21, x22, [x19]
    stp x21, xzr, [x22]
    str x21, [x19, #64]
    str x21, [x22, #{extent-8}]
    str x19, [x20, #{index*8}]
    mov x23, #-1
    str x23, [x20, #{bitmap}]
    add x24, x22, x21
    str x24, [x20, #2312]
    mov x9, #{extent-80}
    mov x0, x9
    bl .Kvector_pair
    b.hs vc_trap
    add x4, x19, #64
    cmp x0, x4
    b.ne vc_trap
    ldr x5, [x0]
    cbnz x5, vc_trap
    ldr x5, [x20, #{index*8}]
    cmp x5, x22
    b.ne vc_trap
    ldr x5, [x20, #{bitmap}]
    cmp x5, x23
    b.ne vc_trap
    mov x0, x9
    bl .Kvector_pair
    b.hs vc_trap
    add x4, x22, #64
    cmp x0, x4
    b.ne vc_trap
    ldur x5, [x24, #-8]
    cbnz x5, vc_trap
    ldr x5, [x20, #{index*8}]
    cbnz x5, vc_trap
    ldr x5, [x20, #{bitmap}]
    mov x4, #1
    lsl x4, x4, #{index%64}
    eor x4, x4, x23
    cmp x4, x5
    b.ne vc_trap
    adrp x4, .Kused
    ldr x4, [x4, :lo12:.Kused]
    cbnz x4, vc_trap
""", capacity=8192)

    def test_pair_cached_split(self):
        self.execute("    mov x0, #0", carve=False)
        # 4288 - 192 lands exactly at the bin floor. The next request
        # would change classes and must return zero without a write.
        self.execute("""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    adrp x20, .Abins
    add x20, x20, :lo12:.Abins
    mov x21, #4288
    add x22, x19, x21
    stp x21, x22, [x19]
    mov x23, #4096
    stp x23, xzr, [x22]
    str x21, [x19, #64]
    str x21, [x19, #184]
    add x24, x22, x23
    str x24, [x20, #2312]
    mov x25, #8384
    adrp x26, .Kused
    str x25, [x26, :lo12:.Kused]
    add x27, x20, #152
    str x19, [x27]
    str x27, [x20, #2208]
    str x23, [x20, #2216]
    mov x28, #524288
    str x28, [x20, #2240]
    mov x9, #112
    mov x12, #35
    mov x13, #37
    // Disabled cache with a stale head, then a request one below
    // the cached minimum. Neither may consume the head.
    str xzr, [x20, #2200]
    mov x0, x9
    bl .Kvector_pair
    cbnz x0, vc_trap
    mov x4, #193
    str x4, [x20, #2200]
    mov x0, x9
    bl .Kvector_pair
    cbnz x0, vc_trap
    mov x4, #192
    str x4, [x20, #2200]
    mov x0, x9
    bl .Kvector_pair
    b.hs vc_trap
    add x4, x19, #64
    cmp x0, x4
    b.ne vc_trap
    ldr x5, [x0]
    cbnz x5, vc_trap
    ldr x5, [x0, #120]
    cbnz x5, vc_trap
    mov x0, x9
    bl .Kvector_pair
    cbnz x0, vc_trap
    add x4, x19, #192
    ldr x5, [x27]
    cmp x5, x4
    b.ne vc_trap
    ldp x5, x6, [x4]
    cmp x5, x23
    b.ne vc_trap
    cmp x6, x22
    b.ne vc_trap
    ldr x5, [x20, #2240]
    cmp x5, x28
    b.ne vc_trap
    ldr x5, [x26, :lo12:.Kused]
    cmp x5, x25
    b.ne vc_trap
    cmp x12, #35
    b.ne vc_trap
    cmp x13, #37
    b.ne vc_trap
""", capacity=16384)

    def test_vector_constructors(self):
        for name, width in (("vc_vector_capacity", 8), ("vc_byte_vector", 1)):
            for n in (1, 2, 112 // width, 4015 // width):
                extent = (n * width + 80) & -16
                for dirty in (False, True):
                    setup = """
    add x4, x19, #4096
    str x4, [x20, #2312]
    mov x5, x19
.poison:
    stp x4, x4, [x5], #16
    cmp x5, x4
    b.lo .poison
""" if dirty else ""
                    flags = "b.hs vc_trap\n    b.pl vc_trap"
                    if not dirty and n*width >= 112:
                        flags = "b.lo vc_trap\n    b.mi vc_trap"
                    with self.subTest(name=name, n=n, dirty=dirty):
                        self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    adrp x20, .Abins
    add x20, x20, :lo12:.Abins
    {setup}
    mov x3, #{extent}
    str x3, [x20, #2304]
    mov x21, sp
    mov x2, #99
    mov x12, #35
    mov x0, #{n}
    bl {name}
    {flags}
    b.eq vc_trap
    b.vs vc_trap
    mov x4, sp
    cmp x4, x21
    b.ne vc_trap
    ldp x5, x6, [sp, #-16]
    cmp x5, #{n}
    b.ne vc_trap
    cmp x6, x30
    b.ne vc_trap
    cmp x9, x5
    b.ne vc_trap
    cmp x2, #99
    b.ne vc_trap
    cmp x12, #35
    b.ne vc_trap
    add x4, x19, #16
    cmp x0, x4
    b.ne vc_trap
    cmp x1, x0
    b.ne vc_trap
    ldp x5, x6, [x0]
    cbnz x5, vc_trap
    cmp x6, x9
    b.ne vc_trap
    ldr x5, [x0, #16]
    add x6, x19, #64
    cmp x5, x6
    b.ne vc_trap
    add x4, x19, x3
.check_data:
    ldp x6, x7, [x5], #16
    cbnz x6, vc_trap
    cbnz x7, vc_trap
    cmp x5, x4
    b.lo .check_data
""")

    def test_constructor_fallbacks(self):
        self.execute("    mov x0, #0", wrappers=False)
        self.execute("    mov x0, #-1\n    bl vc_vector_capacity", status=70)
        for name, width in (("vc_vector_capacity", 8), ("vc_byte_vector", 1)):
            # An empty vector has no backing storage. The next request
            # is just too large for a pair and uses the ordinary helpers.
            self.execute(f"""
    mov x0, #0
    bl {name}
    ldp x4, x5, [x0, #8]
    cbnz x4, vc_trap
    cbnz x5, vc_trap
    mov x0, #{4016//width}
    bl {name}
    ldp x4, x5, [x0, #8]
    cmp x4, #{4016//width}
    b.ne vc_trap
    cbz x5, vc_trap
""", capacity=16384)

    def test_pair_fallback(self):
        self.execute("    mov x0, #0", pair=False)
        self.execute("""
    mov x0, #2
    mov x9, #16
    bl .Kvector_pair
    cbnz x0, vc_trap
    adrp x3, .Alimit
    mov x4, #4096
    str x4, [x3, :lo12:.Alimit]
    mov x0, #4016
    mov x9, x0
    bl .Kvector_pair
    cbnz x0, vc_trap
    mov x0, #64
    bl vc_bytes
    mov x19, x0
    sub x1, x0, #16
    mov x2, #96
    stp x2, xzr, [x1]
    adrp x3, .Abins
    add x3, x3, :lo12:.Abins
    str x1, [x3, #2160]
    mov x0, #2
    bl vc_vector_capacity
    cmp x0, x19
    b.ne vc_trap
    ldr x4, [x3, #2160]
    cbnz x4, vc_trap
""")

    def test_bulk_clear(self):
        for size in (*range(128, 273, 16), 384, 512, 1024, 2304):
            stores = "\n".join(f"    str x2, [x19, #{i}]" for i in range(0, size+16, 8))
            checked = "\n".join(f"    ldr x7, [x19, #{i}]\n    cbnz x7, vc_trap"
                                for i in range(8, size+8, 8))
            with self.subTest(size=size):
                self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    mov x2, #45
{stores}
    add x12, x19, #8
    mov x9, #{size}
    bl .Azero_bulk
    b.pl vc_trap
    b.eq vc_trap
    b.vs vc_trap
    b.hs vc_trap
    cbnz x9, vc_trap
    cmp x2, #45
    b.ne vc_trap
    add x5, x19, #{size+8}
    cmp x12, x5
    b.ne vc_trap
    ldr x7, [x19]
    cmp x7, #45
    b.ne vc_trap
    ldr x7, [x5]
    cmp x7, #45
    b.ne vc_trap
{checked}
""")
        self.execute("    mov x0, #0", changed=True)

    def test_padding_headers_and_registers(self):
        for count in (*range(16), 28, 29, 30, 31, 32, 506, 507):
            size = (count * 8 + 32) & ~15
            dirty = "\n".join(f"    str x1, [x19, #{i}]" for i in range(16, size, 8))
            zeroes = "\n".join(f"    ldr x7, [x0, #{i}]\n    cbnz x7, vc_trap"
                               for i in range(0, size - 16, 8))
            with self.subTest(count=count):
                self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    mov x1, #17
    mov x2, #18
    mov x10, #123
{dirty}
    add x4, x19, #{size}
    adrp x5, .Adirty_end
    str x4, [x5, :lo12:.Adirty_end]
    str x1, [x19, #{size}]
    adrp x20, .Alimit
    mov x3, #{size}
    str x3, [x20, :lo12:.Alimit]
    mov x0, #{count}
    bl vc_array
    b.pl vc_trap
    b.hs vc_trap
    b.eq vc_trap
    b.vs vc_trap
    cmp x1, #17
    b.ne vc_trap
    cmp x2, #18
    b.ne vc_trap
    cmp x9, #{count}
    b.ne vc_trap
    cmp x10, #123
    b.ne vc_trap
    ldur x4, [x0, #-8]
    cmp x4, #{count}
    b.ne vc_trap
    ldur x4, [x0, #-16]
    cmp x4, #{size+1}
    b.ne vc_trap
    ldr x4, [x19, #{size}]
    cmp x4, #17
    b.ne vc_trap
    adrp x20, .Kused
    ldr x5, [x20, :lo12:.Kused]
    cmp x5, #{size}
    b.ne vc_trap
{zeroes}
""")

    def test_exact_hole_before_tail(self):
        for count in (*range(1, 14, 2), 14, 127, 507):
            size = (count * 8 + 32) & ~15
            self.execute(f"""
    mov x0, #{count - 1}
    bl vc_array
    mov x19, x0
    sub x1, x0, #16
    mov x2, #{size}
    stp x2, xzr, [x1]
    str x2, [x0, #{size-24}]
    adrp x3, .Abins
    add x3, x3, :lo12:.Abins
    str x1, [x3, #{8*(276 - size//16)}]
    add x4, x1, x2
    str x4, [x3, #2312]
    mov x0, #{count}
    bl vc_array
    cmp x0, x19
    b.ne vc_trap
    ldr x4, [x0, #{size-24}]
    cbnz x4, vc_trap
    ldr x4, [x3, #{8*(276 - size//16)}]
    cbnz x4, vc_trap
""", capacity=65536)

    def test_nearest_hole(self):
        # A full tail and a request of extent 96. Ignore the 80-byte
        # hole and choose the closest larger class across all five
        # bitmap words. Compare the native path with the ordinary one.
        self.execute("    mov x0, #0", split=False)
        for size in (112, 128, 192, 336, 1360, 2384, 3408, 4080, 4096,
                     4176, 4192, 8192, 8448, 16384):
            for native in (False, True):
                with self.subTest(size=size, native=native):
                    self.check_nearest(size, native)

    def check_nearest(self, size, native):
        def slot(n):
            return 276 - n // 16 if n < 4096 else 32 - n.bit_length()

        used = 96 if size >= 128 else size
        left = size - used
        checks = ""
        heads = {slot(80): "x24", slot(65536): "x25"}
        if left:
            heads[slot(left)] = "x21"
            checks = f"""
    add x21, x19, #{used}
    ldp x5, x6, [x21]
    mov x7, #{left}
    cmp x5, x7
    b.ne vc_trap
    cbnz x6, vc_trap
"""
        if left >= 4096:
            checks += f"""
    ldr x5, [x27, #2208]
    add x6, x27, #{slot(left)*8}
    cmp x5, x6
    b.ne vc_trap
    ldr x5, [x27, #2216]
    mov x6, #{1 << (left.bit_length()-1)}
    cmp x5, x6
    b.ne vc_trap
"""
        for index in sorted(set(heads) | {slot(size)}):
            checks += f"""
    ldr x5, [x27, #{8*index}]
    cmp x5, {heads.get(index, 'xzr')}
    b.ne vc_trap
"""
        for word in range(5):
            checks += "    mov x5, #0\n    mov x6, #1\n"
            for index in heads:
                if index // 64 == word:
                    checks += f"    orr x5, x5, x6, lsl #{index % 64}\n"
            checks += f"""
    ldr x6, [x27, #{2240+8*word}]
    cmp x5, x6
    b.ne vc_trap
"""
        self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    adrp x27, .Abins
    add x27, x27, :lo12:.Abins
    add x25, x19, #16, lsl #12
    sub x24, x25, #80
    mov x13, x24
    mov x12, #80
    bl .Afree
    mov x13, x25
    mov x12, #65536
    bl .Afree
    mov x13, x19
    mov x12, #{size}
    bl .Afree
    mov x22, #131072
    adrp x23, .Kused
    str x22, [x23, :lo12:.Kused]
    str x22, [x27, #2304]
    add x4, x19, x22
    str x4, [x27, #2312]
    str x22, [x19, #16]
    str x22, [x19, #{used-8}]
    str x22, [x19, #{size}]
    mov x2, #79
    mov x9, #81
    stur x22, [sp, #-256]
    mov x0, #64
    bl vc_bytes
    b.hs vc_trap
    b.pl vc_trap
    b.eq vc_trap
    b.vs vc_trap
    cmp x2, #79
    b.ne vc_trap
    cmp x9, #81
    b.ne vc_trap
    ldur x5, [sp, #-256]
    cmp x5, #{131072 if native else 64}
    b.ne vc_trap
    add x5, x19, #16
    cmp x0, x5
    b.ne vc_trap
    ldp x5, x6, [x19]
    cmp x5, #{used+1}
    b.ne vc_trap
    cmp x6, #64
    b.ne vc_trap
    ldr x5, [x19, #16]
    cbnz x5, vc_trap
    ldr x5, [x19, #{used-8}]
    cbnz x5, vc_trap
    ldr x5, [x19, #{size}]
    cmp x5, x22
    b.ne vc_trap
    ldr x5, [x23, :lo12:.Kused]
    cmp x5, x22
    b.ne vc_trap
    ldr x5, [x27, #2200]
    cmp x5, #{96 if left >= 4096 else 0}
    b.ne vc_trap
{checks}
""", capacity=131072, marker=native)

    def test_split_preserves_both_chains(self):
        # A request in bin 63 starts with a zero shift. Split the head
        # of bin 61 and push the 32-byte remainder into occupied bin 274.
        for name, count in (("vc_array", 422), ("vc_array32", 844)):
            self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    adrp x27, .Abins
    add x27, x27, :lo12:.Abins
    add x20, x19, #3440
    add x21, x20, #3440
    mov x13, x21
    mov x12, #32
    bl .Afree
    mov x13, x20
    mov x12, #3440
    bl .Afree
    mov x13, x19
    bl .Afree
    mov x3, #6912
    adrp x4, .Kused
    str x3, [x4, :lo12:.Kused]
    str x3, [x27, #2304]
    add x4, x19, x3
    str x4, [x27, #2312]
    str x3, [x19, #3400]
    mov x0, #{count}
    bl {name}
    cmp x9, #{count}
    b.ne vc_trap
    add x5, x19, #16
    cmp x0, x5
    b.ne vc_trap
    ldr x5, [x19, #3400]
    cbnz x5, vc_trap
    ldr x5, [x27, #488]
    cmp x5, x20
    b.ne vc_trap
    ldr x5, [x27, #2240]
    mov x6, #1
    lsl x6, x6, #61
    cmp x5, x6
    b.ne vc_trap
    mov x0, #0
    bl vc_bytes
    add x5, x19, #3424
    cmp x0, x5
    b.ne vc_trap
    ldr x5, [x27, #2192]
    cmp x5, x21
    b.ne vc_trap
""", capacity=8192)

    def test_managed_sizes(self):
        for name, width in (("vc_bytes", 1), ("vc_array32", 4), ("vc_array", 8)):
            self.check_sizes(name, width)
            self.execute(f"    mov x0, #-1\n    bl {name}", status=70)

    def check_sizes(self, name, width):
        for size in (0, 1, 15, 16, 111, 112, 239, 240, 4063, 4064):
            count = size // width
            extent = (count * width + 32) & -16
            with self.subTest(name=name, count=count):
                self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    adrp x20, .Abins
    add x20, x20, :lo12:.Abins
    mov x21, #{extent}
    str x21, [x20, #2304]
    add x22, x19, x21
    str x22, [x20, #2312]
    mov x3, x19
.poison:
    stp x21, x21, [x3], #16
    cmp x3, x22
    b.lo .poison
    str x21, [x22]
    mov x9, #29
    mov x2, #35
    mov x0, #{count}
    bl {name}
    cmp x9, #{29 if width == 1 else count}
    b.ne vc_trap
    cmp x2, #35
    b.ne vc_trap
    ldp x3, x4, [x19]
    add x5, x21, #1
    cmp x3, x5
    b.ne vc_trap
    cmp x4, #{count}
    b.ne vc_trap
    add x3, x19, #16
    cmp x3, x0
    b.ne vc_trap
.zero:
    ldp x3, x4, [x0], #16
    cbnz x3, vc_trap
    cbnz x4, vc_trap
    cmp x0, x22
    b.lo .zero
    ldr x3, [x22]
    cmp x3, x21
    b.ne vc_trap
""", capacity=8192)

    def test_first_clean_payload(self):
        for name, count in (("vc_bytes", 112), ("vc_array32", 28), ("vc_array", 14)):
            # Payload starts exactly on the first clean byte. The dirty
            # limit comparison must leave carry and zero set on return.
            with self.subTest(name=name):
                self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    add x19, x19, #16
    adrp x20, .Abins
    add x20, x20, :lo12:.Abins
    mov x21, #144
    str x21, [x20, #2304]
    str x19, [x20, #2312]
    mov x0, #{count}
    bl {name}
    b.ne vc_trap
    b.lo vc_trap
    b.mi vc_trap
    b.vs vc_trap
    cmp x0, x19
    b.ne vc_trap
""")

    def test_collected_bytes_keep_owned_child_live(self):
        # The child has only an arena owner. Reclaim far more than the
        # whole arena, checking recycled byte storage and both live marks.
        self.execute("""
    mov x0, #3
    bl vc_array
    mov x19, x0
    mov x0, #200
    bl vc_bytes
    str x0, [x19]
    mov x3, #77
    str x3, [x0, #192]
    mov x20, #1000
.churn:
    mov x0, #63
    bl vc_array32
    ldr x3, [x0, #248]
    cbnz x3, vc_trap
    str x20, [x0, #248]
    mov x0, #255
    bl vc_bytes
    ldr x3, [x0, #248]
    cbnz x3, vc_trap
    str x20, [x0, #248]
    subs x20, x20, #1
    b.ne .churn
    ldr x1, [x19]
    ldr x2, [x1, #192]
    cmp x2, #77
    b.ne vc_trap
    // Release the last root and require the entire arena back.
    mov x1, #0
    mov x19, #0
    mov x0, #4064
    bl vc_bytes
    ldr x1, [x0, #240]
    cbnz x1, vc_trap
""", capacity=4096)

    def test_medium_rewind(self):
        # The second extent is well below the ordinary soft limit.
        # A dead buffer should be reused, including its dirty last word.
        self.execute("""
    mov x0, #32768
    bl vc_array
    mov x1, #17
    str x1, [x0]
    add x2, x0, #64, lsl #12
    stur x1, [x2, #-8]
    mov x2, #0
    mov x0, #32768
    bl vc_array
    adrp x3, .Karena
    add x3, x3, :lo12:.Karena
    add x3, x3, #16
    cmp x0, x3
    b.ne vc_trap
    ldr x1, [x0]
    cbnz x1, vc_trap
    add x2, x0, #64, lsl #12
    ldur x1, [x2, #-8]
    cbnz x1, vc_trap
""", capacity=8 << 20)

    def test_medium_live_interior_owner(self):
        # The only reference to the buffer is a tagged interior address
        # in a live child. Exercise the final index entry of a large block.
        self.execute("""
    mov x0, #32768
    bl vc_array
    add x1, x0, #64, lsl #12
    sub x1, x1, #1
    mov x2, #77
    strb w2, [x1]
    orr x1, x1, #0x8000000000000000
    mov x0, #3
    bl vc_array
    mov x19, x0
    str x1, [x19, #16]
    mov x1, #0
    mov x0, #32768
    bl vc_array
    ldr x1, [x19, #16]
    and x1, x1, #0x7fffffffffffffff
    ldrb w2, [x1]
    cmp x2, #77
    b.ne vc_trap
    cmp x0, x1
    b.ls vc_trap
""", capacity=8 << 20)

    def test_mapped_bounds(self):
        self.execute("    mov x0, #0", mapped_bounds=False)
        # Scan non-pointers around tagged and endpoint pointers.
        # Let only the array retain the two mappings at the final GC.
        self.execute("""
    mov x0, #32768
    bl vc_array
    mov x19, x0
    mov x0, #1048576
    bl vc_bytes
    mov x20, x0
    mov x0, #1048576
    bl vc_bytes
    mov x20, #0
    adrp x3, .Amaps
    add x3, x3, :lo12:.Amaps
    ldr x4, [x3]
    ldp x5, x6, [x3, #16]
    orr x4, x4, #0x8000000000000000
    str x4, [x19, #16384]
    add x5, x5, x6
    sub x5, x5, #17
    mov x7, #37
    strb w7, [x5]
    str x5, [x19, #32760]
    mov x4, #0
    mov x5, #0
    mov x0, #32768
    bl vc_array
    ldur x4, [x3, #-24]
    cmp x4, #2
    b.ne vc_trap
    ldr x4, [x19, #16384]
    and x4, x4, #0x7fffffffffffffff
    ldr x5, [x3]
    cmp x4, x5
    b.ne vc_trap
    ldr x4, [x19, #32760]
    ldrb w5, [x4]
    cmp x5, #37
    b.ne vc_trap
""", capacity=8 << 20)

    def test_medium_live_mapped_child(self):
        # With a mapping, values outside the ordinary arena may be
        # pointers too. Keep this interior pointer only in the array.
        self.execute("""
    mov x0, #32768
    bl vc_array
    mov x19, x0
    mov x0, #1048576
    bl vc_bytes
    add x1, x0, #33
    mov x2, #79
    strb w2, [x1]
    str x1, [x19]
    mov x1, #0
    mov x0, #32768
    bl vc_array
    ldr x1, [x19]
    ldrb w2, [x1]
    cmp x2, #79
    b.ne vc_trap
""", capacity=8 << 20)

    def test_chunk_index_boundaries(self):
        # The second header starts 48 bytes into the first chunk. Land
        # the end either side of the single-entry fast path and of the
        # first and second groups of eight subsequent entries.
        # Check both sides of the 4096-byte prefetch guard at each header.
        for end in (112, 128, 144, 240, 256, 272, 496, 512, 528, 624, 640, 656,
                    752, 768, 784, 880, 896, 912, 1008, 1024, 1040, 1056, 1072, 1088, 1152, 1168,
                    1264, 1280, 1296, 1904, 1920, 1936, 2032, 2048, 2064, 2544, 2560, 2576,
                    4080, 4096, 4112, 4128, 4144, 4160, 4592, 4608, 4624):
            with self.subTest(end=end):
                chunks = (end + 127) // 128
                checks = "\n".join(
                    f"    ldr w7, [x22, #{4*i}]\n    cmp x7, #48\n    b.ne vc_trap"
                    for i in range(1, chunks))
                self.execute(f"""
    mov x0, #3
    bl vc_array
    mov x19, x0
    mov x0, #{(end-48-32)//8}
    bl vc_array
    mov x20, x0
    adrp x22, .Aindex
    add x22, x22, :lo12:.Aindex
    mov x7, #987
    str w7, [x22, #{4*chunks}]
    adrp x5, .Alimit
    mov x6, #1
    str x6, [x5, :lo12:.Alimit]
    mov x0, #8
    bl vc_array
    ldr w7, [x22]
    cbnz x7, vc_trap
{checks}
    ldr w7, [x22, #{4*chunks}]
    cmp x7, #987
    b.ne vc_trap
""", capacity=65536)

    def test_chunk_index_registers(self):
        # The second block can begin after the last chunk boundary.
        # Check both scratch registers and the last computed extent
        # on return from the index loop, before root scanning begins.
        for first in (32, 992, 1024, 2016, 2048):
            used = first + 48
            chunks = (used + 127) // 128
            with self.subTest(first=first):
                self.execute(f"""
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    adrp x25, .Aindex
    add x25, x25, :lo12:.Aindex
    mov x0, #{first | 1}
    str x0, [x23]
    mov x0, #49
    str x0, [x23, #{first}]
    mov x2, #-1
    mov x12, #875
    mov x4, #{used}
    mov x5, #0
    mov x6, #0
    bl .Ablock
    b.ne vc_trap
    add x2, x2, #1
    cbnz x2, vc_trap
    cmp x12, #875
    b.ne vc_trap
    cmp x5, #{used}
    b.ne vc_trap
    cmp x6, #{chunks * 128}
    b.ne vc_trap
    cmp x9, #48
    b.ne vc_trap
    cmp x10, #{used}
    b.ne vc_trap
    cmp x11, #{chunks-1}
    b.ne vc_trap
""", index_probe=True)

    def test_dense_chunk_index(self):
        # The first four blocks share a chunk. Several later headers
        # straddle boundaries and the last chunk is only partly occupied.
        # Each entry must name the block containing its first byte.
        sizes = (32, 32, 32, 32, 48, 32, 32, 32, 272, 48, 512, 32, 288, 32, 32, 32)
        starts = [sum(sizes[:i]) for i in range(len(sizes))]
        headers = [f"mov x0, #{size | 1}\nstr x0, [x19, #{start}]"
                   for start, size in zip(starts, sizes)]
        chunks = range(0, sum(sizes), 128)
        checks = [f"ldr w0, [x22, #{4*i}]\ncmp x0, #{max(s for s in starts if s <= chunk)}\nb.ne vc_trap"
                  for i, chunk in enumerate(chunks)]
        body = "\n".join([
            "adrp x19, .Karena", "add x19, x19, :lo12:.Karena", *headers,
            "adrp x22, .Aindex", "add x22, x22, :lo12:.Aindex", "mov x0, #987",
            f"str w0, [x22, #{4*len(chunks)}]", "adrp x5, .Kused", f"mov x0, #{sum(sizes)}",
            "str x0, [x5, :lo12:.Kused]", "adrp x5, .Alimit", "mov x0, #1",
            "str x0, [x5, :lo12:.Alimit]", "mov x0, #8", "bl vc_array", *checks,
            f"ldr w0, [x22, #{4*len(chunks)}]", "cmp x0, #987", "b.ne vc_trap"])
        for trap in (True, False):
            with self.subTest(trap=trap):
                self.execute(body, trap=trap)

    def test_mark_chain_and_interior_addresses(self):
        self.execute("    mov x0, #0", mark=False)
        # Two allocations in one chunk with a free block in between.
        # The tagged last byte must mark the real header, never the fake
        # one in the payload. Reject free and header addresses, then mark
        # the lower object and revisit the first object without relinking.
        for native in (False, True):
            with self.subTest(native=native):
                self.execute("""
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    add x24, x23, #128
    adrp x25, .Aindex
    add x25, x25, :lo12:.Aindex
    adrp x15, .Afirst
    add x15, x15, :lo12:.Afirst
    mov x17, #0
    mov x26, #0
    mov x9, #33
    str x9, [x23]
    str x9, [x23, #96]
    mov x9, #32
    str x9, [x23, #32]
    mov x9, #65
    str x9, [x23, #64]
    sub sp, sp, #48
    sub x9, x24, #1
    orr x9, x9, #0x8000000000000000
    add x10, x23, #49
    stp x9, x10, [sp]
    add x10, x23, #15
    add x11, x23, #64
    stp x10, x11, [sp, #16]
    add x10, x23, #17
    stp x10, x9, [sp, #32]
    mov x0, sp
    add x1, sp, #48
    bl .Ascan
    b.ne vc_trap
    b.lo vc_trap
    add sp, sp, #48
    cmp x0, x1
    b.ne vc_trap
    add x2, x2, #1
    cmp x2, x24
    b.ne vc_trap
    cmp x3, #127
    b.ne vc_trap
    cbnz x4, vc_trap
    add x9, x23, #64
    cmp x5, x9
    b.ne vc_trap
    cmp x6, #67
    b.ne vc_trap
    cmp x7, #64
    b.ne vc_trap
    cmp x8, x24
    b.ne vc_trap
    cmp x26, #16
    b.ne vc_trap
    ldr w9, [x15]
    cmp x9, #16
    b.ne vc_trap
    ldr w9, [x23, #4]
    cmp x9, #80
    b.ne vc_trap
    ldr x9, [x23, #32]
    cmp x9, #32
    b.ne vc_trap
    ldr x9, [x23, #64]
    cmp x9, #67
    b.ne vc_trap
    ldr x9, [x23, #96]
    cmp x9, #33
    b.ne vc_trap
""", marker=native)

    def test_reversed_mark_range(self):
        # A custom caller can supply reversed arena bounds. The unsigned
        # offset filter may stop here, but the original comparisons never
        # admit an address. The plausible header must remain untouched.
        self.execute("""
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    sub x24, x23, #16
    adrp x25, .Aindex
    add x25, x25, :lo12:.Aindex
    adrp x15, .Afirst
    add x15, x15, :lo12:.Afirst
    mov x17, #0
    mov x26, #0
    mov x9, #33
    str x9, [x23]
    add x9, x23, #17
    str x9, [sp, #-16]!
    mov x0, sp
    add x1, sp, #8
    bl .Ascan
    add sp, sp, #16
    cbnz x26, vc_trap
    ldr x9, [x23]
    cmp x9, #33
    b.ne vc_trap
""")

    def test_adjacent_survivors(self):
        self.execute("    mov x0, #0", live=False)
        # A run of marked blocks ends with one crossing the boundary.
        # Both marking links must disappear. Leave the following mark alone.
        for native in (False, True):
            with self.subTest(native=native):
                self.execute("""
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    mov x0, #51
    mov x1, #35
    str w0, [x23]
    str w1, [x23, #4]
    str w1, [x23, #48]
    str w0, [x23, #52]
    str x0, [x23, #80]
    mov x12, #123
    mov x13, #456
    mov x4, x23
    mov x5, x23
    add x2, x23, #64
    bl .probe_sweep
    b.ls vc_trap
    add x9, x23, #80
    cmp x4, x9
    b.ne vc_trap
    cmp x5, x9
    b.ne vc_trap
    cmp x6, #35
    b.ne vc_trap
    cmp x7, #33
    b.ne vc_trap
    cmp x8, x9
    b.ne vc_trap
    cbnz x12, vc_trap
    cmp x13, #456
    b.ne vc_trap
    ldr x0, [x23]
    cmp x0, #49
    b.ne vc_trap
    ldr x0, [x23, #48]
    cmp x0, #33
    b.ne vc_trap
    ldr x0, [x23, #80]
    cmp x0, #51
    b.ne vc_trap
""", marker=native, sweep_probe=True)

    def test_sweep_runs(self):
        # A dead block ending at the boundary, a survivor spanning the
        # boundary and a trailing run of allocated and free dead blocks.
        for limit, next_block, last, extent, live_end in (
                (48, 48, 49, 48, 0), (64, 144, 99, 97, 144), (144, 144, 99, 97, 144),
                (160, 176, 33, 32, 144), (224, 224, 48, 48, 144)):
            with self.subTest(limit=limit):
                self.execute(f"""
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    adrp x27, .Abins
    add x27, x27, :lo12:.Abins
    mov x0, #49
    str x0, [x23]
    mov x0, #99
    str x0, [x23, #48]
    mov x0, #33
    str x0, [x23, #144]
    mov x0, #48
    str x0, [x23, #176]
    mov x4, x23
    mov x5, x23
    add x2, x23, #{limit}
    bl .probe_sweep
    b.lo vc_trap
    cmp x6, #{last}
    b.ne vc_trap
    cmp x7, #{extent}
    b.ne vc_trap
    add x0, x23, #{next_block}
    cmp x5, x0
    b.ne vc_trap
    cmp x8, x0
    b.ne vc_trap
    add x0, x23, #{live_end}
    cmp x4, x0
    b.ne vc_trap
    ldr x0, [x23, #48]
    cmp x0, #{97 if live_end else 99}
    b.ne vc_trap
""", sweep_probe=True)

    def test_collector_invalid_extent(self):
        for size in (16, -16):
            # A large 32-bit physical size could wrap if added to the
            # second block offset at the wrong width.
            self.execute(f"""
    mov x0, #32
    bl vc_bytes
    mov x0, #32
    bl vc_bytes
    mov x2, #{size}
    stur w2, [x0, #-16]
    mov x0, #4064
    bl vc_bytes
""", status=70)

    def test_prefetch_does_not_skip_extent_check(self):
        # Both hints and the regular header checks must run before
        # the invalid second size can be used to index the next block.
        for size in (16, -16):
            self.execute(f"""
    mov x0, #32
    bl vc_bytes
    mov x0, #32
    bl vc_bytes
    mov x19, x0
    mov x0, #4096
    bl vc_bytes
    mov x2, #{size}
    stur w2, [x19, #-16]
    adrp x5, .Alimit
    mov x6, #1
    str x6, [x5, :lo12:.Alimit]
    mov x0, #8
    bl vc_array
""", capacity=65536, status=70)

    def test_free_chain(self):
        # Cross a bitmap word boundary and the exact/large transition.
        # The second insertion into a bin leaves its bitmap untouched.
        for size in (32, 3392, 3408, 4080, 4096, 8192):
            index = 276 - size // 16 if size < 4096 else 32 - size.bit_length()
            flags = "hs" if size < 4096 else "lo"
            self.execute(f"""
    adrp x27, .Abins
    add x27, x27, :lo12:.Abins
    adrp x13, .Karena
    add x13, x13, :lo12:.Karena
    mov x12, #{size}
    bl .Afree
    b.{flags} vc_trap
    cmp x14, #{index}
    b.ne vc_trap
    mov x1, #1
    lsl x1, x1, #{index % 64}
    ldr x2, [x27, #{2240 + 8 * (index // 64)}]
    cmp x1, x2
    b.ne vc_trap
    mov x3, x13
    add x13, x13, x12
    mov x16, #88
    mov x17, #99
    bl .Afree
    b.{flags} vc_trap
    cmp x15, x3
    b.ne vc_trap
    cmp x16, #88
    b.ne vc_trap
    cmp x17, #99
    b.ne vc_trap
    ldr x4, [x27, #{8 * index}]
    cmp x4, x13
    b.ne vc_trap
    ldp x5, x6, [x4]
    cmp x5, x12
    b.ne vc_trap
    cmp x6, x3
    b.ne vc_trap
""", capacity=16384)

    def test_fallbacks(self):
        self.execute("    mov x0, #2\n    bl vc_array", collector=False)
        self.execute("    mov x0, #64\n    bl vc_bytes", bound=False)
        self.execute("    mov x0, #2\n    bl vc_array", marker=False)
        self.execute("    mov x0, #-1\n    bl vc_array", status=70)
        self.execute("""
    mov x0, #2
    bl vc_array
    mov x19, x0
    mov x21, #42
    str x21, [x19]
    mov x20, #1000
.more:
    mov x0, #3
    bl vc_array
    ldr x1, [x0]
    cbnz x1, vc_trap
    str x20, [x0]
    subs x20, x20, #1
    b.ne .more
    ldr x1, [x19]
    cmp x1, #42
    b.ne vc_trap
""", capacity=512)


if __name__ == "__main__":
    unittest.main()
