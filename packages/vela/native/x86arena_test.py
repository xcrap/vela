"""Small word arrays use exactly the managed allocator's physical layout."""
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

from x86comparison_test import CORE, LINKER

FAST = bytes.fromhex("66 0f ef c0 f3 0f 7f 03 f3 41 0f 7f 44 12 ef")


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class SmallArrays(unittest.TestCase):
    def execute(self, body, *, marker=True, capacity=4096, status=0, changed=False):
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
            self.assertEqual(bytes.fromhex("31 c0 f3 48 ab 49 89 f8 48 89 d7") in image,
                             marker and not changed)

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
