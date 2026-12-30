"""Small word arrays use exactly the managed allocator's physical layout."""
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

from x86comparison_test import CORE, LINKER

PAIR = bytes.fromhex("49 c7 02 31 00 00 00 49 c7 42 08 03 00 00 00")
FAST = bytes.fromhex("66 0f ef c0 f3 0f 7f 03 f3 41 0f 7f 44 12 ef")


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class SmallArrays(unittest.TestCase):
    def execute(self, body, *, marker=True, capacity=4096, status=0, changed=False,
                pair=True, exact=True, carve=True):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            kernel = folder / "kernel.s"
            runtime = "".join((CORE / f"{name}.s").read_text() for name in
                              ("linker", "kernel", "collections", "io", "values", "checks"))
            runtime = runtime.replace(".skip 234881024", f".skip {capacity}")
            runtime += "\n.bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n" + (CORE / "arena.s").read_text()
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
            kernel.write_text(runtime)
            source = folder / "probe.s"
            source.write_text(".text\n.Lmanaged_pair_scans:\nvc_main:\n"
                              "    stp x29, x30, [sp, #-16]!\n" + body +
                              "\n    ldp x29, x30, [sp], #16\n    ret\n")
            exe = folder / "probe"
            subprocess.run([LINKER, source, "-o", exe, "--kernel", kernel], check=True, timeout=30)
            exe.chmod(0o700)
            result = subprocess.run([exe], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)
            image = exe.read_bytes()
            self.assertEqual(FAST in image, marker)
            self.assertEqual(PAIR in image, marker and pair and exact and carve and not changed)
            self.assertEqual(bytes.fromhex("31 c0 f3 48 ab 49 89 f8 48 89 d7") in image,
                             marker and not changed)

    def test_vector_pair(self):
        for size in (1, 16, 111, 112, 256, 4015):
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
    // Below the cached minimum, the empty exact bin and full tail miss.
    mov x4, #208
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
        for size in (128, 240, 256, 272, 384, 512, 1024):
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
        for count in range(5):
            size = (count * 8 + 32) & ~15
            zeroes = "\n".join(f"    ldr x7, [x0, #{i}]\n    cbnz x7, vc_trap"
                               for i in range(0, size - 16, 8))
            with self.subTest(count=count):
                self.execute(f"""
    adrp x19, .Karena
    add x19, x19, :lo12:.Karena
    mov x1, #17
    mov x2, #18
    mov x10, #123
    stp x1, x2, [x19, #16]
    stp x1, x2, [x19, #32]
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
        self.execute("""
    mov x0, #2
    bl vc_array
    mov x19, x0
    sub x1, x0, #16
    mov x2, #48
    stp x2, xzr, [x1]
    str x2, [x0, #24]
    adrp x3, .Abins
    add x3, x3, :lo12:.Abins
    str x1, [x3, #2184]
    mov x0, #3
    bl vc_array
    cmp x0, x19
    b.ne vc_trap
    ldr x4, [x0, #24]
    cbnz x4, vc_trap
    ldr x4, [x3, #2184]
    cbnz x4, vc_trap
""")

    def test_fallbacks(self):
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
