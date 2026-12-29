"""Force collection in small bootstrap arenas and through the last page."""
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from values_test import HERE, BIN, RUN


def kernel(capacity):
    # Exercise the actual kernel ABI with only the allocator substituted.
    source = (HERE / "kernel.s").read_text()
    source = (source[:source.index("vc_bytes:")] + (HERE / "arena.s").read_text() +
              source[source.index("vc_array:"):])
    profile = (HERE / "linker.s").read_text().replace(".skip 234881024", f".skip {capacity}")
    # Include the real managed cell adapters. The other Linux syscalls
    # are unrelated to memory ownership and require separate assembly.
    cells = (HERE / "linux.s").read_text()
    return "\n".join((profile, source, (HERE / "collections.s").read_text(),
                      (HERE / "values.s").read_text(), cells[cells.index(".bss\n"):]))


def clear(*keep):
    # Avoid accidental roots in caller scratch registers.
    return "\n".join(f"mov x{i}, #0" for i in range(29) if i not in keep)


class Arena(unittest.TestCase):
    def probe(self, code, capacity=4096, status=0):
        with tempfile.TemporaryDirectory(dir=BIN) as work:
            folder = Path(work)
            src, runtime, exe = (folder / f for f in ("probe.s", "kernel.s", "probe"))
            runtime.write_text(kernel(capacity))
            src.write_text(f"""
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    {code}
    ldp x29, x30, [sp], #16
    ret

// Allocate much more than the small arena could hold without collection.
// Dirty every allocation and check both its contents and trailing NUL.
.pressure:
    stp x28, x30, [sp, #-16]!
    mov x28, #1500
.more:
    mov x0, #255
    bl vc_bytes
    ldur x1, [x0, #-8]
    cmp x1, #255
    b.ne vc_trap
    mov x1, #0
.dirty:
    ldrb w2, [x0, x1]
    cbnz w2, vc_trap
    strb w28, [x0, x1]
    add x1, x1, #1
    cmp x1, #255
    b.lo .dirty
    ldrb w2, [x0, #255]
    cbnz w2, vc_trap
    subs x28, x28, #1
    b.ne .more
    ldp x28, x30, [sp], #16
    ret
""")
            linked = subprocess.run([*RUN, BIN / "vela-link", src, "-o", exe, "--kernel", runtime],
                                    cwd=folder, capture_output=True, timeout=30)
            self.assertEqual(linked.returncode, 0, linked.stderr)
            exe.chmod(0o700)
            elf = exe.read_bytes()
            self.assertEqual(struct.unpack_from("<HH", elf, 16), (3, 183))
            for i in range(struct.unpack_from("<H", elf, 56)[0]):
                kind, flags = struct.unpack_from("<II", elf, 64 + i * 56)
                self.assertNotIn(kind, (2, 3))
                self.assertNotEqual(flags & 3, 3)
            proc = subprocess.run([*RUN, exe], cwd=folder, capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, status, proc.stderr)
            return proc.stdout

    def test_stack_and_registers(self):
        # The only reference to the first allocation is in a caller-saved
        # register. The second is an older caller's local stack word.
        self.assertEqual(self.probe(f"""
    mov x0, #222
    bl vc_number
    str x0, [sp, #-16]!
    mov x0, #111
    bl vc_number
    mov x9, x0
    {clear(9)}
    bl .pressure
    mov x0, x9
    bl vc_print
    ldr x0, [sp], #16
    bl vc_print
"""), b"111\n222\n")

    def test_transitive_interior_cycle(self):
        # The reachable cycle consists of two arrays. A raw, unaligned
        # reference is all that keeps the 2 KiB buffer alive. Fake headers
        # within the bytes and arbitrary non-pointer words are harmless.
        self.probe(f"""
    mov x0, #3
    bl vc_array
    mov x19, x0
    mov x0, #4
    bl vc_array
    mov x20, x0
    str x19, [x20]
    str x20, [x19]
    mov x0, #2048
    bl vc_bytes
    add x1, x0, #1901
    str x1, [x20, #8]
    mov w2, #99
    strb w2, [x1]
    mov x2, #33
    str x2, [x0, #1880]
    mov x2, #-1
    str x2, [x20, #16]
    mov x2, #0x8000000000000000
    str x2, [x20, #24]
    {clear(19)}
    bl .pressure
    ldr x1, [x19]
    ldp x2, x3, [x1]
    cmp x2, x19
    b.ne vc_trap
    ldrb w2, [x3]
    cmp w2, #99
    b.ne vc_trap
    ldur x2, [x3, #-21]
    cmp x2, #33
    b.ne vc_trap
    // Once unreachable the whole cycle and the buffer can be reclaimed.
    {clear()}
    mov x0, #4064
    bl vc_bytes
""")

    def test_nested_views_and_result(self):
        self.assertEqual(self.probe(f"""
    mov x0, #12345
    bl vc_number
    mov x1, #1
    mov x2, #4
    bl vc_view
    mov x1, #1
    mov x2, #2
    bl vc_view
    bl vc_success
    mov x19, x0
    {clear(19)}
    bl .pressure
    ldr x0, [x19]
    tbz x0, #63, vc_trap
    and x9, x0, #0x7fffffffffffffff
    ldr x0, [x9, #8]
    bl vc_print
    ldr x0, [x19]
    bl vc_freeze
    bl vc_print
"""), b"12345\n34\n")

    def test_dictionary(self):
        self.probe("""
    bl vc_dict
    mov x19, x0
    mov x20, #1
.insert:
    mov x0, x20
    bl vc_number
    mov x1, x0
    mov x0, x19
    mov x2, x20
    bl vc_set
    mov x0, #653
    bl vc_bytes
    add x20, x20, #1
    cmp x20, #81
    b.lo .insert
    bl .pressure
    mov x20, #1
.lookup:
    mov x0, x19
    sub x1, x20, #1
    bl vc_key_at
    mov x1, x0
    mov x0, x19
    bl vc_get
    cmp x0, x20
    b.ne vc_trap
    add x20, x20, #1
    cmp x20, #81
    b.lo .lookup
""", capacity=16384)

    def test_cell_roots(self):
        self.assertEqual(self.probe(f"""
    mov x0, #9876
    bl vc_number
    mov x1, x0
    mov x0, #65535
    bl vc_osCellStore
    {clear()}
    bl .pressure
    mov x0, #65535
    bl vc_osCellBlob
    bl vc_print
    bl vc_empty
    mov x1, x0
    mov x0, #65535
    bl vc_osCellStore
    {clear()}
    mov x0, #4064
    bl vc_bytes
"""), b"9876\n")

    def test_coalesce_and_split(self):
        # Four 128-byte blocks fill this arena. Two dead neighbors must
        # coalesce to satisfy a 176-byte request and leave 80 bytes free.
        self.probe(f"""
    mov x0, #96
    bl vc_bytes
    mov x19, x0
    mov x0, #96
    bl vc_bytes
    mov x21, x0
    mov x0, #96
    bl vc_bytes
    mov x22, x0
    mov x0, #96
    bl vc_bytes
    mov x20, x0
    {clear(19, 20)}
    mov x0, #144
    bl vc_bytes
    add x9, x19, #128
    cmp x0, x9
    b.ne vc_trap
    // Old header bytes were cleared as well as payload bytes.
    ldp x1, x2, [x0, #112]
    cbnz x1, vc_trap
    cbnz x2, vc_trap
    mov x0, #48
    bl vc_bytes
    sub x9, x20, #80
    cmp x0, x9
    b.ne vc_trap
""", capacity=512)

    def test_last_chunk_of_full_arena(self):
        # Pin the last (small) block and recycle the large leading one.
        self.probe(f"""
    mov x0, #234881024
    sub x0, x0, #64
    bl vc_bytes
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    mov x9, #42
    str x9, [x19]
    {clear(19)}
    mov x0, #234881024
    sub x0, x0, #64
    bl vc_bytes
    ldr x9, [x19]
    cmp x9, #42
    b.ne vc_trap
""", capacity=234881024)

    def test_traps(self):
        for request in ("mov x0, #-1", "mov x0, #4096",
                        "mov x0, #256\nbl vc_bytes\nmov x19, x0\nmov x0, #4064"):
            with self.subTest(request=request):
                self.probe(request + "\nbl vc_bytes\n", status=70)


if __name__ == "__main__":
    unittest.main(verbosity=2)
