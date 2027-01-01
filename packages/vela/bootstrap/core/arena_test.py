"""Force collection in small bootstrap arenas and through the last page."""
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from toolchain import MACHINE
from values_test import HERE, BIN, LINKER, RUN


def kernel(capacity):
    # Exercise the actual kernel ABI with only the allocator substituted.
    source = (HERE / "kernel.s").read_text()
    source += (HERE / "arena.s").read_text()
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
            linked = subprocess.run([*RUN, LINKER, src, "-o", exe, "--kernel", runtime],
                                    cwd=folder, capture_output=True, timeout=30)
            self.assertEqual(linked.returncode, 0, linked.stderr)
            exe.chmod(0o700)
            elf = exe.read_bytes()
            self.assertEqual(struct.unpack_from("<HH", elf, 16), (3, MACHINE))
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

    def test_intern_probes_once(self):
        # The key is a managed string. Keep it alive only through the
        # dictionary after insertion. A repeated intern must not reset
        # the value, even when passed a distinct but equal string.
        runtime = kernel(4096)
        watched = runtime.replace(".Kfind:\n", ".Kfind:\n    add x25, x25, #1\n")
        watched = watched.replace("vc_equal:\n", "vc_equal:\n    cmp x0, x1\n    b.eq vc_trap\n")
        with patch(__name__ + ".kernel", return_value=watched):
            self.assertEqual(self.probe(f"""
    bl vc_dict
    mov x19, x0
    mov x25, #0
    mov x20, #0
.intern_next:
    mov x0, x20
    bl vc_number
    mov x1, x0
    mov x0, x19
    bl vc_intern
    cmp x0, x20
    b.ne vc_trap
    add x20, x20, #1
    cmp x25, x20
    b.ne vc_trap
    cmp x20, #10
    b.lo .intern_next
    mov x0, #9
    bl vc_number
    mov x1, x0
    mov x0, x19
    mov x2, #71
    bl vc_set
    mov x0, x19
    mov x1, #9
    bl vc_key_at
    mov x1, x0
    mov x0, x19
    bl vc_get
    cmp x0, #71
    b.ne vc_trap
    {clear(19)}
    bl .pressure
    mov x0, #9
    bl vc_number
    mov x1, x0
    mov x0, x19
    bl vc_intern
    cmp x0, #9
    b.ne vc_trap
    mov x1, x0
    mov x0, x19
    bl vc_value_at
    cmp x0, #71
    b.ne vc_trap
    mov x0, x19
    mov x1, #9
    bl vc_key_at
    bl vc_print
"""), b"9\n")

    def test_word_map_tail(self):
        # A map header and the 16-pair backing fit in 480 bytes. The
        # old 8-pair allocation and a new one cannot coexist here.
        code = """
    mov x0, #8
    bl vc_word_map
    mov x19, x0
    ldr x20, [x19, #16]
    mov x21, #0
.fill_words:
    mov x0, x19
    mov x1, x21
    add x2, x21, #1
    bl vc_set
    add x21, x21, #1
    cmp x21, #9
    b.lo .fill_words
    ldr x9, [x19, #16]
    cmp x9, x20
    b.ne vc_trap
    ldur x9, [x20, #-8]
    cmp x9, #384
    b.ne vc_trap
    // Buckets 4 and 5 were nonzero. They are unused pair slots now.
    ldr x9, [x20, #144]
    cbnz x9, vc_trap
    mov x0, x19
    mov x1, #7
    bl vc_get
    cmp x0, #8
    b.ne vc_trap
"""
        self.probe(code, capacity=480)
        self.probe(code, capacity=464, status=70)

    def test_word_map_collisions(self):
        # Both halves of each key cancel except for 255, so every probe
        # starts in the last bucket even after the map grows. Keep the
        # entire ordered table live where 128 separate entries cannot fit.
        # Reserving eight puts the separator between the original
        # storage and the tail, forcing a copy on the first growth.
        for reserve in (0, 8, 65):
            with self.subTest(reserve=reserve):
                self.probe(f"""
    mov x0, #{reserve}
    bl vc_word_map
    mov x19, x0
    mov x0, #8
    bl vc_bytes
    mov x0, x19
    mov x1, #255
    bl vc_get
    cbnz x0, vc_trap
    mov x0, x19
    mov x1, #255
    bl vc_has
    cbnz x0, vc_trap
    mov x20, #0
.insert_word:
    orr x21, x20, x20, lsl #32
    eor x21, x21, #255
    mov x0, x19
    mov x1, x21
    bl vc_intern
    cmp x0, x20
    b.ne vc_trap
    mov x0, x19
    mov x1, x21
    mov x2, x20
    bl vc_set
    add x20, x20, #1
    cmp x20, #128
    b.lo .insert_word
    {clear(19)}
    bl .pressure
    ldr x9, [x19]
    cmp x9, #128
    b.ne vc_trap
    mov x20, #0
.check_word:
    orr x21, x20, x20, lsl #32
    eor x21, x21, #255
    mov x0, x19
    mov x1, x20
    bl vc_key_at
    cmp x0, x21
    b.ne vc_trap
    mov x0, x19
    mov x1, x20
    bl vc_value_at
    cmp x0, x20
    b.ne vc_trap
    mov x0, x19
    mov x1, x21
    bl vc_has
    cbz x0, vc_trap
    mov x0, x19
    mov x1, x21
    bl vc_intern
    cmp x0, x20
    b.ne vc_trap
    mov x0, x19
    mov x1, x21
    bl vc_get
    cmp x0, x20
    b.ne vc_trap
    add x20, x20, #1
    cmp x20, #128
    b.lo .check_word
    mov x0, x19
    mov x1, #0
    bl vc_has
    cbnz x0, vc_trap
""", capacity=8192)

    def test_word_map_grows_into_mapping(self):
        # The arena could hold both capacities, but only the smaller
        # table is below the 1 MiB threshold for separate mappings.
        self.probe("""
    mov x0, #32768
    bl vc_word_map
    mov x19, x0
    mov x20, #0
.fill_to_mapping:
    mov x0, x19
    mov x1, x20
    add x2, x20, #1
    bl vc_set
    cmp x20, #32768
    add x20, x20, #1
    b.lo .fill_to_mapping
    adrp x9, .Amap_count
    ldr x9, [x9, :lo12:.Amap_count]
    cmp x9, #1
    b.ne vc_trap
    mov x0, x19
    mov x1, #37
    bl vc_get
    cmp x0, #38
    b.ne vc_trap
""", capacity=2097152)

    def test_mapped_word_map(self):
        # Numeric backing storage may be mapped. Only the map header
        # retains the two arrays while the arena collects repeatedly.
        self.probe(f"""
    mov x0, #65536
    bl vc_word_map
    mov x19, x0
    mov x1, #0
    mov x2, #-1
    bl vc_set
    mov x0, x19
    mov x1, #-1
    mov x2, #0
    bl vc_set
    {clear(19)}
    bl .pressure
    mov x0, x19
    mov x1, #-1
    bl vc_has
    cbz x0, vc_trap
    mov x0, x19
    mov x1, #0
    bl vc_get
    cmn x0, #1
    b.ne vc_trap
    {clear()}
    bl .pressure
    adrp x9, .Amap_count
    ldr x9, [x9, :lo12:.Amap_count]
    cbnz x9, vc_trap
""")

    def test_word_map_bounds(self):
        self.probe("mov x0, #4194304\nbl vc_word_map", status=70)
        for op in ("vc_key_at", "vc_value_at"):
            self.probe(f"mov x0, #1\nbl vc_word_map\nmov x1, #0\nbl {op}", status=70)

    def test_fresh_tail_skips_bulk_clear(self):
        # The first allocation, a warm fast probe and in-place growth
        # all draw from untouched BSS. None should copy zeros over it.
        runtime = kernel(131072)
        self.assertIn(".Azero_bulk:\n", runtime)
        watched = runtime.replace(".Azero_bulk:\n", ".Azero_bulk:\n    b vc_trap\n")
        with patch(__name__ + ".kernel", return_value=watched):
            self.probe("""
    mov x0, #4096
    bl vc_bytes
    mov x0, #8
    bl vc_bytes
    mov x0, #256
    bl vc_bytes
    mov x1, x0
    mov x0, #512
    mov x2, x0
    bl .Kvector_extend
    cbz x1, vc_trap
    ldr x2, [x1, #504]
    cbnz x2, vc_trap
""")

    def test_collection_budget_follows_live_bytes(self):
        # Force one sweep. The first direct allocation bypasses the soft
        # limit, then a second request sets it and starts the collector.
        # A self-reference and two roots must still count only once.
        capacity = 128 << 20
        for live in (1 << 20, 3 << 20, 18 << 20, 112 << 20):
            with self.subTest(live=live):
                expected = min(capacity, live + min(live, capacity // 8))
                self.probe(f"""
    mov x0, #{live}
    sub x0, x0, #32
    bl .Kwords_allocate
    mov x19, x0
    mov x20, x0
    str x0, [x0]
    mov x0, #16
    bl vc_bytes
    adrp x9, .Alimit
    ldr x9, [x9, :lo12:.Alimit]
    mov x10, #{expected}
    cmp x9, x10
    b.ne vc_trap
    ldr x1, [x20]
    cmp x1, x19
    b.ne vc_trap
""", capacity=capacity)

    def test_small_live_set_reuses_dirty_tail(self):
        # A large dead temporary should recycle even when there is plenty
        # of address space. The survivor is separated from its old tail
        # by a real block boundary. Check the first and last dirty words.
        self.probe(f"""
    mov x0, #32
    bl vc_bytes
    mov x19, x0
    mov x0, #1048576
    sub x0, x0, #96
    bl .Kwords_allocate
    mov x1, #123
    str x1, [x0]
    mov x2, #1048576
    sub x2, x2, #104
    str x1, [x0, x2]
    {clear(19)}
    mov x0, #1048576
    sub x0, x0, #96
    bl .Kwords_allocate
    add x9, x19, #64
    cmp x0, x9
    b.ne vc_trap
    ldr x9, [x0]
    cbnz x9, vc_trap
    mov x2, #1048576
    sub x2, x2, #104
    ldr x9, [x0, x2]
    cbnz x9, vc_trap
    adrp x9, .Alimit
    ldr x9, [x9, :lo12:.Alimit]
    // A full first window must still allow one 64 KiB region of
    // small allocations without immediately scanning the new block.
    mov x10, #1048576
    add x10, x10, #16, lsl #12
    cmp x9, x10
    b.ne vc_trap
""", capacity=128 << 20)

    def test_growing_word_array_probe(self):
        # A 512 KiB extent can reuse an arena up to 1/32 shorter.
        # Try the last eligible size and one alignment step below it.
        # A live interior pointer must prevent reuse even inside the window.
        for extra, held in ((0, False), (16, False), (0, True)):
            previous = (512 << 10) - (16 << 10) - extra
            with self.subTest(extra=extra, held=held):
                self.probe(f"""
    mov x0, #{(previous - 32) // 8}
    bl vc_array
    mov x1, #79
    str x1, [x0]
    mov x2, #{(previous - 40) // 8}
    add x19, x0, x2, lsl #3
    str x1, [x19]
    {clear(19) if held else clear()}
    mov x0, #65532
    bl vc_array
    adrp x9, .Karena
    add x9, x9, :lo12:.Karena
    add x9, x9, #16
    mov x2, #{previous // 8 if extra or held else 0}
    add x9, x9, x2, lsl #3
    cmp x0, x9
    b.ne vc_trap
    ldr x1, [x0]
    cbnz x1, vc_trap
    mov x2, #{(previous - 40) // 8}
    ldr x1, [x0, x2, lsl #3]
    cbnz x1, vc_trap
    mov x2, #65531
    ldr x1, [x0, x2, lsl #3]
    cbnz x1, vc_trap
    cbz x19, .done_growing
    ldr x1, [x19]
    cmp x1, #79
    b.ne vc_trap
.done_growing:
""", capacity=128 << 20)

    def test_deep_rewind_after_shallow_collection(self):
        # Fill the arena, collect it, then collect a much shorter prefix.
        # The *first* collection still determines how far the dirty tail
        # reaches, even when extending from a low address on the next pass.
        self.probe(f"""
    mov x0, #65504
    bl vc_bytes
    mov x1, #99
    mov x2, #64000
    str x1, [x0, x2]
    {clear()}
    bl vc_bytes
    {clear()}
    mov x0, #4064
    bl vc_bytes
    mov x1, x0
    mov x0, #65504
    mov x2, x0
    bl .Kvector_extend
    cbz x1, vc_trap
    mov x2, #64000
    ldr x3, [x1, x2]
    cbnz x3, vc_trap
""", capacity=65536)

    def test_skip_dead_sweep_regions(self):
        # Four 64 KiB regions. Retain two objects at the beginning
        # and end of the last region, discovered in reverse order.
        # Drop both roots and reclaim all four regions on the next sweep.
        runtime = kernel(4 * 65536)
        read = runtime.index("    ldr w6, [x5]", runtime.index(".Asweep_block:"))
        watched = runtime[:read] + """
    sub x9, x5, x23
    lsr x9, x9, #16
    cmp x9, #2
    b.eq vc_trap
""" + runtime[read:]
        with patch(__name__ + ".kernel", return_value=watched):
            self.probe(f"""
    adrp x9, .Alimit
    mov x10, #262144
    str x10, [x9, :lo12:.Alimit]
    mov x0, #65504
    bl vc_bytes
    mov x0, #65504
    bl vc_bytes
    mov x0, #65504
    bl vc_bytes
    mov x0, #8
    bl vc_bytes
    mov x20, x0
    mov x1, #123
    str x1, [x20]
    mov x0, #65440
    bl vc_bytes
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    mov x1, #456
    str x1, [x19]
    {clear(19, 20)}
    mov x0, #196608
    sub x0, x0, #32
    bl vc_bytes
    ldr x1, [x20]
    cmp x1, #123
    b.ne vc_trap
    ldr x1, [x19]
    cmp x1, #456
    b.ne vc_trap
    {clear()}
    mov x0, #262144
    sub x0, x0, #32
    bl vc_bytes
""")

    def test_bulk_zero_recycled_tail(self):
        # Every 16-byte remainder after a 128-byte span, including the
        # extra zeroed storage following a whole number of payload words.
        self.probe("""
    mov x19, #4064
    mov x20, #16
.next_size:
    mov x0, x19
    bl vc_bytes
    add x1, x19, #16
.check_zero:
    ldp x2, x3, [x0]
    cbnz x2, vc_trap
    cbnz x3, vc_trap
    stp x19, x19, [x0], #16
    subs x1, x1, #16
    b.ne .check_zero
    add x19, x19, #16
    subs x20, x20, #1
    b.ne .next_size
""", capacity=8192)

    def test_limit_cell_scan(self):
        # Reject a traversal of the empty table or the unused suffix.
        # Neither an out-of-range store nor a clear publishes a new root.
        for limit in (0, 3):
            runtime = kernel(4096)
            watched = runtime.replace(".Ascan:\n", f""".Ascan:
    adrp x7, .Kblobs
    add x7, x7, :lo12:.Kblobs
    cmp x0, x7
    b.ne .scan_word
    add x7, x7, #{8 * limit}
    cmp x1, x7
    b.hi vc_trap
.scan_word:
""")
            with self.subTest(limit=limit), patch(__name__ + ".kernel", return_value=watched):
                self.assertEqual(self.probe(f"""
    mov x0, #345
    bl vc_number
    mov x1, x0
    mov x0, #{limit - 1 if limit else 65536}
    bl vc_osCellStore
    mov x0, #65535
    mov x1, #0
    bl vc_osCellStore
    {clear()}
    bl .pressure
    mov x0, #2
    bl vc_osCellBlob
    bl vc_print
"""), b"345\n" if limit else b"\n")

    def test_cell_roots(self):
        self.assertEqual(self.probe(f"""
    mov x0, #9876
    bl vc_number
    mov x1, x0
    mov x0, #65535
    bl vc_osCellStore
    // A lower write and clear must not hide a high live root.
    mov x0, #123
    bl vc_number
    mov x1, x0
    mov x0, #0
    bl vc_osCellStore
    mov x1, #0
    mov x0, #0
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

    def test_skip_empty_bins(self):
        # A collection leaves one large hole before a pinned block. Dirty
        # pressure repeatedly splits the hole and eventually collects again.
        # Fail on a linear scan, a stale bit, or visiting a smaller class.
        runtime = kernel(8192)
        self.assertIn(".Abin:\n", runtime)
        watched = runtime.replace(".Abin:\n", """.Abin:
    cmp x9, x19
    b.hi vc_trap
    ldr x7, [x27, x9, lsl #3]
    cbz x7, vc_trap
""")
        with patch(__name__ + ".kernel", return_value=watched):
            self.probe(f"""
    mov x0, #8128
    bl vc_bytes
    mov x20, x0
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    {clear(19)}
    bl .pressure
""", capacity=8192)

    def test_vector_pair(self):
        # A warm arena can reserve both extents with one probe. The
        # old constructor would always visit vc_vector for the header.
        runtime = kernel(65536)
        self.assertIn("vc_vector:\n", runtime)
        watched = runtime.replace("vc_vector:\n", "vc_vector:\n    cbnz x24, vc_trap\n")
        for constructor, width, n in (("vc_vector_capacity", 8, 2),
                                      ("vc_vector_capacity", 8, 501),
                                      ("vc_byte_vector", 1, 15),
                                      ("vc_byte_vector", 1, 4015)):
            with self.subTest(width=width, n=n), patch(__name__ + ".kernel", return_value=watched):
                size = (n * width + 32) & -16
                self.probe(f"""
    mov x0, #8
    bl vc_bytes
    mov x0, #8
    bl vc_bytes
    mov x24, #1
    mov x0, #{n}
    bl {constructor}
    ldur x9, [x0, #-16]
    cmp x9, #49
    b.ne vc_trap
    ldur x9, [x0, #-8]
    cmp x9, #3
    b.ne vc_trap
    ldp x9, x10, [x0]
    cbnz x9, vc_trap
    cmp x10, #{n}
    b.ne vc_trap
    ldp x1, x9, [x0, #16]
    cbnz x9, vc_trap
    add x9, x0, #48
    cmp x1, x9
    b.ne vc_trap
    ldur x9, [x1, #-16]
    cmp x9, #{size + 1}
    b.ne vc_trap
    ldur x9, [x1, #-8]
    cmp x9, #{n}
    b.ne vc_trap
    mov x2, #{size - 16}
.check_pair:
    ldp x9, x10, [x1], #16
    cbnz x9, vc_trap
    cbnz x10, vc_trap
    subs x2, x2, #16
    b.ne .check_pair
""", capacity=65536)

    def test_vector_pair_fragmented(self):
        # Exhaust the arena, retaining only the separator. Two disjoint
        # 48-byte holes must still satisfy a vector of capacity two.
        self.probe(f"""
    mov x0, #24
    bl vc_bytes
    mov x20, x0
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    mov x9, #127
    str x9, [x19]
    mov x0, #24
    bl vc_bytes
    {clear(19)}
    mov x0, #2
    bl vc_vector_capacity
    ldr x1, [x0, #16]
    sub x9, x19, #48
    cmp x0, x9
    b.ne vc_trap
    add x9, x19, #32
    cmp x1, x9
    b.ne vc_trap
    ldr x9, [x19]
    cmp x9, #127
    b.ne vc_trap
""", capacity=128)

    def test_repeated_large_hole_splits(self):
        # Pin the last block, forcing all later allocations into the
        # leading 65504-byte hole. Only allow the full spill for the
        # initial collection, first lookup and changes of size class.
        runtime = kernel(65536)
        self.assertIn(".Asave:\n", runtime)
        watched = runtime.replace(".Asave:\n", ".Asave:\n    cbnz x24, vc_trap\n")
        with patch(__name__ + ".kernel", return_value=watched):
            self.probe(f"""
    mov x24, #0
    mov x0, #65472
    bl vc_bytes
    mov x20, x0
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    mov x9, #42
    str x9, [x19]
    {clear(19)}
    mov x0, #32
    bl vc_bytes
    mov x0, #32
    bl vc_bytes
    add x20, x0, #64
    mov x24, #1
    mov x21, #127
    mov x12, #123
    mov x13, #456
.carve:
    mov x0, #224
    bl vc_bytes
    cmp x0, x20
    b.ne vc_trap
    cmp x12, #123
    b.ne vc_trap
    cmp x13, #456
    b.ne vc_trap
    ldur x9, [x0, #-8]
    cmp x9, #224
    b.ne vc_trap
    mov x1, #240
.carve_check:
    ldp x2, x3, [x0], #16
    cbnz x2, vc_trap
    cbnz x3, vc_trap
    subs x1, x1, #16
    b.ne .carve_check
    add x20, x20, #256
    subs x21, x21, #1
    b.ne .carve
    // The next split crosses the 32768 boundary. It must move
    // the free block from bin 16 to 17 and keep its new head valid.
    mov x24, #0
    mov x0, #224
    bl vc_bytes
    cmp x0, x20
    b.ne vc_trap
    adrp x22, .Abins
    add x22, x22, :lo12:.Abins
    ldr x9, [x22, #2240]
    tbnz x9, #16, vc_trap
    tbz x9, #17, vc_trap
    mov x24, #1
    mov x0, #224
    bl vc_bytes
    add x20, x20, #256
    cmp x0, x20
    b.ne vc_trap
    ldr x9, [x19]
    cmp x9, #42
    b.ne vc_trap
""", capacity=65536)

    def test_small_request_during_large_hole_splits(self):
        # A pinned block separates the large hole from 96 bytes of
        # tail space. Pin the final 32 bytes to turn the first 64 into
        # an exact hole instead. Neither case disturbs the large bin.
        runtime = kernel(65536)
        watched = runtime.replace(".Asave:\n", ".Asave:\n    cbnz x24, vc_trap\n")
        for exact in (False, True):
            pin = """
    mov x0, #32
    bl vc_bytes
    mov x0, #8
    bl vc_bytes
    mov x20, x0
""" if exact else "mov x20, #0"
            with self.subTest(exact=exact), patch(__name__ + ".kernel", return_value=watched):
                self.probe(f"""
    mov x24, #0
    mov x0, #65376
    bl vc_bytes
    mov x21, x0
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    {pin}
    {clear(19, 20)}
    mov x0, #224
    bl vc_bytes
    mov x0, #224
    bl vc_bytes
    add x21, x0, #256
    mov x24, #1
    mov x0, #32
    bl vc_bytes
    add x9, x19, #32
    cmp x0, x9
    b.ne vc_trap
    mov x0, #224
    bl vc_bytes
    cmp x0, x21
    b.ne vc_trap
""", capacity=65536)

    def test_exact_holes_skip_full_spill(self):
        # Two separated 96-byte gaps. Reuse the first for a vector and
        # the second for a byte buffer. Only the last pop clears bit 270.
        runtime = kernel(384)
        guarded = runtime.replace(".Asave:\n", ".Asave:\n    cbnz x28, vc_trap\n")
        with patch(__name__ + ".kernel", return_value=guarded):
            self.probe(f"""
    mov x28, #0
    mov x0, #64
    bl vc_bytes
    mov x22, x0
    mov x1, #-1
    str x1, [x0]
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    mov x0, #64
    bl vc_bytes
    mov x23, x0
    mov x1, #-1
    str x1, [x0, #48]
    mov x0, #8
    bl vc_bytes
    mov x20, x0
    mov x0, #96
    bl vc_bytes
    {clear(19, 20)}
    mov x0, #96
    bl vc_bytes
    adrp x21, .Abins
    add x21, x21, :lo12:.Abins
    mov x28, #1
    mov x0, #2
    bl vc_vector_capacity
    sub x9, x20, #96
    cmp x0, x9
    b.ne vc_trap
    ldr x9, [x0, #48]
    cbnz x9, vc_trap
    ldr x9, [x21, #2272]
    tbz x9, #14, vc_trap
    mov x0, #64
    bl vc_bytes
    sub x9, x19, #96
    cmp x0, x9
    b.ne vc_trap
    ldr x9, [x0]
    cbnz x9, vc_trap
    ldr x9, [x21, #2272]
    tbnz x9, #14, vc_trap
""", capacity=384)

    def test_bitmap_boundaries(self):
        # Select the only occupied bin on either side of each word edge.
        # Each split must move its bit to bin 274. The exact-size request
        # takes the final block from the direct path and clears that bit.
        for index in (63, 64, 127, 128, 191, 192, 255, 256):
            size = (276 - index) * 16
            with self.subTest(index=index):
                self.probe(f"""
    mov x0, #{size - 32}
    bl vc_bytes
    mov x20, x0
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    {clear(19)}
    mov x0, #{size - 64}
    bl vc_bytes
    sub x9, x19, #{size}
    cmp x0, x9
    b.ne vc_trap
    adrp x21, .Abins
    add x21, x21, :lo12:.Abins
    ldr x9, [x21, #{2240 + 8 * (index // 64)}]
    tbnz x9, #{index % 64}, vc_trap
    ldr x9, [x21, #2272]
    tbz x9, #18, vc_trap
    mov x0, #8
    bl vc_bytes
    sub x9, x19, #32
    cmp x0, x9
    b.ne vc_trap
    ldr x9, [x21, #2272]
    cbnz x9, vc_trap
""", capacity=size + 32)

    def test_bitmap_chain_removal(self):
        # A single logarithmic bin has a 6144-byte tail and two 4096-byte
        # blocks. Removing the tail and then the first head retains the bit.
        setup = ""
        for i, size in enumerate((6144, 4096, 4096)):
            setup += f"""
    mov x0, #{size - 32}
    bl vc_bytes
    mov x{22 + i}, x0
    mov x0, #8
    bl vc_bytes
    mov x{19 + i}, x0
"""
        self.probe(f"""
    {setup}
    {clear(19, 20, 21)}
    adrp x22, .Abins
    add x22, x22, :lo12:.Abins
    mov x0, #6112
    bl vc_bytes
    sub x9, x19, x0
    mov x10, #6144
    cmp x9, x10
    b.ne vc_trap
    ldr x9, [x22, #2240]
    tbz x9, #19, vc_trap
    mov x0, #4064
    bl vc_bytes
    sub x9, x21, #4096
    cmp x0, x9
    b.ne vc_trap
    ldr x9, [x22, #2240]
    tbz x9, #19, vc_trap
    mov x0, #4064
    bl vc_bytes
    sub x9, x20, #4096
    cmp x0, x9
    b.ne vc_trap
    ldr x9, [x22, #2240]
    cbnz x9, vc_trap
""", capacity=6144 + 4096 * 2 + 32 * 3)

    def test_fast_bulk_zero_after_rewind(self):
        # Rewind into dirty payload. All eight 16-byte remainders after
        # a 128-byte span fit inside the new 2048-byte soft bump limit.
        self.probe(f"""
    mov x0, #65504
    bl vc_bytes
    mov x1, #65520
.dirty_tail:
    stp x1, x1, [x0], #16
    subs x1, x1, #16
    b.ne .dirty_tail
    {clear()}
    bl vc_bytes
    mov x19, #112
    mov x12, #123
.next_fast:
    mov x0, x19
    bl vc_bytes
    cmp x12, #123
    b.ne vc_trap
    add x1, x19, #16
.check_fast:
    ldp x2, x3, [x0], #16
    cbnz x2, vc_trap
    cbnz x3, vc_trap
    subs x1, x1, #16
    b.ne .check_fast
    add x19, x19, #16
    cmp x19, #240
    b.lo .next_fast
""", capacity=65536)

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
    bl .Kwords_allocate
    mov x0, #8
    bl vc_bytes
    mov x19, x0
    mov x9, #42
    str x9, [x19]
    {clear(19)}
    mov x0, #234881024
    sub x0, x0, #64
    bl .Kwords_allocate
    ldr x9, [x19]
    cmp x9, #42
    b.ne vc_trap
""", capacity=234881024)

    def test_sparse_multiplex_buffers(self):
        # Two buffers larger than the HTTP/2 and /3 multiplex windows.
        # Keep the first through a tagged view and the second only via a
        # raw interior address. Churn >4 GiB without touching entire maps.
        self.probe(f"""
    mov x0, #538968064
    bl vc_bytes
    mov x9, #538968064
    ldur x10, [x0, #-8]
    cmp x9, x10
    b.ne vc_trap
    ldrb w10, [x0, x9]
    cbnz w10, vc_trap
    sub x1, x9, #1
    mov w10, #93
    strb w10, [x0, x1]
    mov x2, #1
    bl vc_view
    mov x19, x0
    mov x0, #538968064
    bl vc_bytes
    mov x9, #538968064
    sub x9, x9, #3
    add x20, x0, x9
    mov w10, #47
    strb w10, [x20]
    {clear(19, 20)}
    mov x21, #300
.churn:
    mov x0, #16777216
    bl vc_bytes
    ldr x1, [x0]
    cbnz x1, vc_trap
    str x21, [x0]
    subs x21, x21, #1
    b.ne .churn
    mov x0, x19
    bl vc_byte_data
    cmp x1, #1
    b.ne vc_trap
    ldrb w2, [x0]
    cmp w2, #93
    b.ne vc_trap
    ldrb w2, [x20]
    cmp w2, #47
    b.ne vc_trap
    adrp x9, .Amap_count
    ldr x9, [x9, :lo12:.Amap_count]
    cmp x9, #10
    b.hi vc_trap
    {clear()}
    bl .pressure
    adrp x9, .Amap_count
    ldr x9, [x9, :lo12:.Amap_count]
    cbnz x9, vc_trap
    adrp x9, .Amap_total
    ldr x9, [x9, :lo12:.Amap_total]
    cbnz x9, vc_trap
""")

    def test_exact_mapping_among_live_neighbors(self):
        # The only reference to a live mapping is a tagged interior
        # pointer in an array. A second mapping of the same extent is
        # dead, with dirty bytes spanning the new logical end.
        self.probe(f"""
    mov x0, #1
    bl vc_array
    mov x19, x0
    mov x0, #2097152
    bl vc_bytes
    mov x1, #93
    strb w1, [x0, #137]
    add x2, x0, #137
    orr x2, x2, #0x8000000000000000
    str x2, [x19]
    {clear(19)}
    mov x0, #2097152
    add x0, x0, #8
    bl vc_bytes
    mov x1, #-1
    str x1, [x0]
    mov x2, #2097152
    str x1, [x0, x2]
    {clear(19)}
    mov x0, #2097152
    add x0, x0, #3
    bl vc_bytes
    ldr x1, [x0]
    cbnz x1, vc_trap
    mov x2, #2097152
    ldr x1, [x0, x2]
    cbnz x1, vc_trap
    ldr x1, [x19]
    and x1, x1, #0x7fffffffffffffff
    ldrb w2, [x1]
    cmp x2, #93
    b.ne vc_trap
    adrp x9, .Amaps
    add x9, x9, :lo12:.Amaps
    ldur x10, [x9, #-24]
    cmp x10, #2
    b.ne vc_trap
    ldp x10, x11, [x9, #-16]
    mov x12, #4325376
    cmp x10, x12
    b.ne vc_trap
    cbnz x11, vc_trap
""")

    def test_mapping_probe_window(self):
        # Beyond one matching extent, use the conservative map-only
        # scan up to four extents. Bound work even on an empty root set.
        for scale, padding, expected in ((1, 32, 1), (1, 16, 1), (4, 32, 1), (4, 16, 2)):
            with self.subTest(scale=scale, padding=padding):
                self.probe(f"""
    mov x0, #{1114112 * scale}
    sub x0, x0, #{padding}
    bl .Kwords_allocate
    mov x0, #1048576
    bl vc_bytes
    {clear()}
    mov x0, #1048576
    bl vc_bytes
    adrp x9, .Amap_count
    ldr x10, [x9, :lo12:.Amap_count]
    cmp x10, #{expected}
    b.ne vc_trap
""", capacity=8 << 20)

    def test_wide_mapping_probe_roots(self):
        # Make the only surviving reference a tagged interior pointer
        # at the end of the ordinary payload or in the caller's frame.
        for owner in ("arena", "stack", "none"):
            with self.subTest(owner=owner):
                self.probe(f"""
    mov x0, #2097152
    bl .Kwords_allocate
    mov x19, x0
    mov x0, #1048576
    bl vc_bytes
    mov x3, #57
    strb w3, [x0, #117]
    add x2, x0, #117
    orr x2, x2, #0x8000000000000000
    add x4, x19, #512, lsl #12
    stur {'x2' if owner == 'arena' else 'xzr'}, [x4, #-8]
    stp {'x2' if owner == 'stack' else 'xzr'}, xzr, [sp, #-16]!
    {clear(19)}
    mov x0, #1048576
    bl vc_bytes
    ldrb w9, [x0, #117]
    cbnz w9, vc_trap
    adrp x9, .Amap_count
    ldr x10, [x9, :lo12:.Amap_count]
    cmp x10, #{1 if owner == 'none' else 2}
    b.ne vc_trap
    ldp x2, x3, [sp], #16
    add x4, x19, #512, lsl #12
    ldur x4, [x4, #-8]
    orr x2, x2, x4
    cbz x2, .done_root
    and x2, x2, #0x7fffffffffffffff
    ldrb w3, [x2]
    cmp x3, #57
    b.ne vc_trap
.done_root:
""", capacity=8 << 20)

    def test_wide_mapping_probe_cell(self):
        # A managed cell is the only root. A miss must clear its mark
        # and account for both mappings before the next collection.
        self.probe(f"""
    mov x0, #2097152
    bl .Kwords_allocate
    mov x0, #1048576
    bl vc_bytes
    mov x2, #73
    str x2, [x0]
    adrp x9, .Kblobs_end
    add x9, x9, :lo12:.Kblobs_end
    stur x0, [x9, #-8]
    str x9, [x9]
    {clear()}
    mov x0, #1048576
    bl vc_bytes
    adrp x9, .Kblobs_end
    ldr x10, [x9, :lo12:.Kblobs_end]
    ldur x11, [x10, #-8]
    ldr x12, [x11]
    cmp x12, #73
    b.ne vc_trap
    adrp x9, .Amaps
    add x9, x9, :lo12:.Amaps
    ldp x10, x11, [x9, #-16]
    mov x12, #2228224
    cmp x10, x12
    b.ne vc_trap
    cmp x11, x12
    b.ne vc_trap
    ldr x10, [x9, #8]
    ldr x11, [x9, #24]
    tbnz x10, #0, vc_trap
    tbnz x11, #0, vc_trap
""", capacity=8 << 20)

    def test_mapping_reuse_after_ordinary_collection(self):
        # A small allocation collects between two requests for the same
        # physical extent. A new mmap would increment .Amap_since even
        # if the kernel happened to return the same virtual address.
        self.probe(f"""
    mov x0, #1048576
    add x0, x0, #17
    bl vc_bytes
    mov x1, #-1
    str x1, [x0]
    mov x2, #1114112
    sub x2, x2, #24
    str x1, [x0, x2]
    {clear()}
    bl .pressure
    adrp x9, .Amap_count
    ldr x10, [x9, :lo12:.Amap_count]
    cbnz x10, vc_trap
    mov x0, #1048576
    bl vc_bytes
    ldur x1, [x0, #-8]
    cmp x1, #256, lsl #12
    b.ne vc_trap
    ldr x1, [x0]
    cbnz x1, vc_trap
    mov x2, #1114112
    sub x2, x2, #24
    ldr x1, [x0, x2]
    cbnz x1, vc_trap
    adrp x9, .Amap_count
    ldr x10, [x9, :lo12:.Amap_count]
    cmp x10, #1
    b.ne vc_trap
    adrp x9, .Amap_since
    ldr x10, [x9, :lo12:.Amap_since]
    cbnz x10, vc_trap
""")

    def test_spare_mapping_mismatch(self):
        # A different rounded size must release the spare before the
        # new allocation. Larger sparse mappings never enter the cache.
        self.probe(f"""
    mov x0, #1048576
    bl vc_bytes
    {clear()}
    bl .pressure
    adrp x9, .Amap_spare
    add x9, x9, :lo12:.Amap_spare
    ldr x10, [x9, #8]
    mov x11, #1114112
    cmp x10, x11
    b.ne vc_trap
    mov x0, #2097152
    bl vc_bytes
    ldp x10, x11, [x9]
    cbnz x10, vc_trap
    cbnz x11, vc_trap
    adrp x9, .Amap_total
    ldr x10, [x9, :lo12:.Amap_total]
    mov x11, #2162688
    cmp x10, x11
    b.ne vc_trap
    {clear()}
    bl .pressure
    adrp x9, .Amap_spare
    ldr x10, [x9, :lo12:.Amap_spare]
    cbnz x10, vc_trap
""")

    def test_spare_rejoins_sorted_mappings(self):
        # Retain both neighbors of a dead mapping. A reused extent
        # must rejoin them in address order for interior-root searches.
        self.probe(f"""
    mov x0, #1048576
    bl vc_bytes
    mov x19, x0
    mov x0, #1048576
    bl vc_bytes
    mov x20, x0
    mov x0, #1048576
    bl vc_bytes
    adrp x3, .Amaps
    add x3, x3, :lo12:.Amaps
    ldr x19, [x3]
    ldr x20, [x3, #32]
    {clear(19, 20)}
    bl .pressure
    mov x0, #1048576
    bl vc_bytes
    adrp x3, .Amaps
    add x3, x3, :lo12:.Amaps
    ldur x4, [x3, #-24]
    cmp x4, #3
    b.ne vc_trap
    ldur x4, [x3, #-16]
    mov x5, #3342336
    cmp x4, x5
    b.ne vc_trap
    ldur x4, [x3, #-8]
    cbnz x4, vc_trap
    ldr x4, [x3]
    cmp x4, x19
    b.ne vc_trap
    ldr x4, [x3, #16]
    cmp x4, x0
    b.ne vc_trap
    ldr x4, [x3, #32]
    cmp x4, x20
    b.ne vc_trap
""")

    def test_reuse_dead_mapping(self):
        # The second request has the same rounded extent but a shorter
        # logical length. Both the new last byte and its spare NUL are dirty.
        self.probe(f"""
    mov x0, #1048576
    add x0, x0, #2
    bl vc_bytes
    mov x1, #1048576
    mov x2, #-1
    str x2, [x0]
    strh w2, [x0, x1]
    {clear()}
    mov x0, #1048576
    add x0, x0, #1
    bl vc_bytes
    ldur x9, [x0, #-8]
    mov x1, #1048576
    sub x9, x9, #1
    cmp x9, x1
    b.ne vc_trap
    ldr x2, [x0]
    cbnz x2, vc_trap
    ldrh w2, [x0, x1]
    cbnz w2, vc_trap
    adrp x9, .Amap_count
    ldr x10, [x9, :lo12:.Amap_count]
    cmp x10, #1
    b.ne vc_trap
    adrp x9, .Amap_since
    ldr x10, [x9, :lo12:.Amap_since]
    cbnz x10, vc_trap
""")

    def test_mapping_reuse_keeps_transitive_interior_root(self):
        # Only the array owns an interior address of the first mapping.
        self.probe(f"""
    mov x0, #1
    bl vc_array
    mov x19, x0
    mov x0, #1048576
    bl vc_bytes
    add x1, x0, #193
    mov x2, #77
    strb w2, [x1]
    str x1, [x19]
    {clear(19)}
    mov x0, #1048576
    bl vc_bytes
    ldr x1, [x19]
    ldrb w2, [x1]
    cmp x2, #77
    b.ne vc_trap
    adrp x9, .Amap_count
    ldr x10, [x9, :lo12:.Amap_count]
    cmp x10, #2
    b.ne vc_trap
""")

    def test_mapping_and_array_ownership(self):
        # A >1 MiB word array must remain scannable. Its final element is
        # the only reference to a mapped payload. A pointer-like word in
        # that byte payload must not retain an unrelated arena object.
        self.probe(f"""
    mov x0, #131072
    bl vc_array
    mov x19, x0
    mov x0, #1048576
    bl vc_bytes
    mov x1, #1048576
    sub x1, x1, #8
    str x0, [x19, x1]
    mov x20, x0
    mov x0, #1048576
    sub x0, x0, #64
    bl vc_bytes
    str x0, [x20]
    mov x1, #1234
    str x1, [x20, #8]
    {clear(19)}
    mov x0, #1048576
    sub x0, x0, #64
    bl vc_bytes
    mov x1, #1048576
    sub x1, x1, #8
    ldr x2, [x19, x1]
    ldr x3, [x2, #8]
    cmp x3, #1234
    b.ne vc_trap
""", capacity=2097152)

    def test_mapping_limits(self):
        self.probe("mov x0, #1073741824\nadd x0, x0, #1\nbl vc_bytes\n", status=70)
        held = "".join(f"mov x0, #1073741824\nbl vc_bytes\nmov x{i}, x0\n" for i in range(19, 23))
        self.probe(held, status=70)

    def test_traps(self):
        for request in ("mov x0, #-1", "mov x0, #4096",
                        "mov x0, #256\nbl vc_bytes\nmov x19, x0\nmov x0, #4064"):
            with self.subTest(request=request):
                self.probe(request + "\nbl vc_bytes\n", status=70)


if __name__ == "__main__":
    unittest.main(verbosity=2)
