"""Small allocations, decimal widths and bounded forward copies."""
import random
import unittest
from unittest.mock import patch

import arena_test
from toolchain import X86


class RuntimeFast(unittest.TestCase):
    probe = arena_test.Arena.probe

    @unittest.skipUnless(X86, "requires the x86-64 linker")
    def test_native_ordered_entries(self):
        # Trap on any ordinary access while inserting across growth and
        # batch boundaries. Invalid indices must take the real diagnostic.
        runtime = arena_test.kernel(16384)
        guarded = runtime.replace(".Kentry_at:\n", ".Kentry_at:\n    b vc_trap\n")
        for constructor, convert, tag in (("vc_dict_capacity", "bl vc_number", 4), ("vc_word_map", "", 5)):
            setup = f".Lmanaged_pair_scans:\n    mov x0, #8\n    bl {constructor}"
            with patch.object(arena_test, "kernel", return_value=guarded):
                self.probe(f"""
    {setup}
    mov x19, x0
    mov x20, #0
.insert_ordered:
    sub x0, xzr, x20
    {convert}
    mov x21, x0
    mov x0, x19
    mov x1, x21
    add x2, x20, #41
    bl vc_set
    mov x0, x19
    mov x1, x20
    bl vc_key_at
    b.hs vc_trap
    b.eq vc_trap
    b.pl vc_trap
    b.vs vc_trap
    cbnz x2, vc_trap
    cmp x9, #{tag}
    b.ne vc_trap
    cmp x0, x21
    b.ne vc_trap
    mov x0, x19
    mov x1, x20
    bl vc_value_at
    b.hs vc_trap
    b.eq vc_trap
    b.pl vc_trap
    b.vs vc_trap
    cmp x2, #8
    b.ne vc_trap
    cmp x9, #{tag}
    b.ne vc_trap
    sub x0, x0, #41
    cmp x0, x20
    b.ne vc_trap
    add x20, x20, #1
    cmp x20, #81
    b.lo .insert_ordered
""", capacity=16384)
            for op in ("vc_key_at", "vc_value_at"):
                for bad in (0, -1):
                    self.probe(f"{setup}\n    mov x1, #{bad}\n    bl {op}", status=70)

    @unittest.skipUnless(X86, "requires the x86-64 linker")
    def test_native_word_map_probes(self):
        # Every key hashes to the last bucket. Exercise wraparound,
        # growth, replacement, zero values and a missing key. Only
        # growth may use the ordinary loop with the v1 layout present.
        runtime = arena_test.kernel(8192)
        guarded = runtime.replace(".Kword_slot:\n", ".Kword_slot:\n    cbnz x25, vc_trap\n")
        for code in (guarded, runtime.replace(".Kword_pairs_v1:", "")):
            with patch.object(arena_test, "kernel", return_value=code):
                self.probe("""
.Lmanaged_pair_scans:
    mov x0, #0
    bl vc_word_map
    mov x19, x0
    mov x20, #0
.collide:
    orr x21, x20, x20, lsl #32
    eor x21, x21, #255
    ldr x9, [x19, #8]
    sub x25, x9, x20
    mov x0, x19
    mov x1, x21
    bl vc_intern
    cmp x0, x20
    b.ne vc_trap
    mov x25, #1
    mov x0, x19
    mov x1, x21
    bl vc_get
    cbnz x0, vc_trap
    mov x0, x19
    mov x1, x21
    add x2, x20, #1
    bl vc_set
    add x20, x20, #1
    cmp x20, #65
    b.lo .collide
    mov x0, x19
    mov x1, #-1
    bl vc_has
    cbnz x0, vc_trap
    mov x0, x19
    mov x1, #-1
    mov x2, #-1
    bl vc_set
    mov x0, x19
    mov x1, #-1
    bl vc_get
    cmn x0, #1
    b.ne vc_trap
.check_word_map:
    sub x20, x20, #1
    mov x0, x19
    mov x1, x20
    bl vc_key_at
    mov x21, x0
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
    sub x0, x0, #1
    cmp x0, x20
    b.ne vc_trap
    cbnz x20, .check_word_map
""", capacity=8192)

    @unittest.skipUnless(X86, "requires the x86-64 linker")
    def test_native_string_entry_batches(self):
        # Distinct keys 2 and 3 have equal FNV-1a hashes. Neither their
        # collision nor an equal key at another address needs a fallback.
        # Index 3 fits a batch. Key 5 is too long for the bounded probe.
        keys = [b"", b"x", b"abcda03fd209", b"abcd5d18a202",
                b"\0" * 16, b"\0" * 17, b"abcda03fd209", b"abcd5d18a202"]
        data = ["    .section .rodata"]
        for i, key in enumerate(keys):
            data += ["    .p2align 3", f"    .quad {len(key)}", f".key{i}:"]
            if key:
                data.append("    .byte " + ", ".join(map(str, key)))
        code = ["    .text", ".Lmanaged_pair_scans:", "    bl vc_dict", "    mov x19, x0"]
        def operation(op, key, value, native):
            code.extend([f"    mov x25, #{int(native)}", "    mov x0, x19",
                         f"    adrp x1, .key{key}", f"    add x1, x1, :lo12:.key{key}",
                         f"    mov x2, #{value}", f"    bl vc_{op}"])
            if op != "set":
                code.extend([f"    cmp x0, #{value}", "    b.ne vc_trap"])
        for i in range(6):
            operation("intern", i, i, i == 3)
            operation("get", i, 0, i < 5)
            operation("set", i, i+7, i < 5)
        for i in (6, 7):
            operation("intern", i, i-4, True)
            operation("set", i, i+31, True)
        for i in range(6):
            operation("get", i, i+35 if i in (2, 3) else i+7, i < 5)
        runtime = arena_test.kernel(4096)
        guarded = runtime.replace(".Kfind:\n", ".Kfind:\n    cbnz x25, vc_trap\n")
        # A stale hint must branch directly to the full native probe.
        guarded = guarded.replace(".Kupdate_string_v2:\n", ".Kupdate_string_v2:\n    cbnz x25, vc_trap\n")
        with patch.object(arena_test, "kernel", return_value=guarded):
            self.probe("\n".join(data + code))

    def test_dictionary_hash_and_index_share_one_word(self):
        # Check both halves of a compact entry and the stride between
        # two keys in one batch. Retain all bits in the separate value.
        for marker in (".Lmanaged_pair_scans:", ""):
            self.probe(f"""
{marker}
    bl vc_dict
    mov x19, x0
    mov x20, #0
.compact:
    mov x0, x20
    bl vc_number
    mov x21, x0
    mov x0, x19
    mov x1, x21
    mov x2, #-1
    bl vc_set
    mov x0, x19
    mov x1, x21
    bl .Kfind
    cbz x0, vc_trap
    ldr w9, [x0, #16]
    cmp x9, x1
    b.ne vc_trap
    ldr w9, [x0, #20]
    cmp x9, x20
    b.ne vc_trap
    ldr x9, [x0, #8]
    add x9, x9, #1
    cbnz x9, vc_trap
    add x20, x20, #1
    cmp x20, #4
    b.lo .compact
    ldr x9, [x19, #16]
    ldp x10, x11, [x9, #16]
    sub x11, x11, x10
    cmp x11, #32
    b.ne vc_trap
""")

    def test_dictionary_range_collection(self):
        # Force collection between batches. The destination must keep
        # shared keys alive even when the source table is later cleared.
        runtime = arena_test.kernel(524288)
        runtime = runtime.replace(".Krange_batch:\n", ".Krange_batch:\n    bl .pressure\n")
        if X86:
            # Exercise the native batch rather than the portable loop.
            runtime = runtime.replace(".Krange_insert:\n", ".Krange_insert:\n    b vc_trap\n")
        with patch.object(arena_test, "kernel", return_value=runtime):
            self.probe(f"""
.Lmanaged_pair_scans:
    mov x0, #2050
    bl vc_dict_capacity
    mov x19, x0
    mov x20, #0
.fill_range:
    mov x0, x20
    bl vc_number
    mov x1, x0
    mov x0, x19
    bl vc_intern
    add x20, x20, #1
    cmp x20, #2050
    b.lo .fill_range
    mov x0, #2048
    bl vc_dict_capacity
    mov x21, x0
    mov x0, x19
    mov x1, #2
    mov x2, x21
    mov x3, #2050
    mov x4, #0
    bl vc_index_range
    cbz x0, vc_trap
    mov x9, #2047
    lsl x9, x9, #10
    cmp x2, x9
    b.ne vc_trap
    mov x22, x1
    mov x0, x19
    mov x1, #2049
    bl vc_key_at
    cmp x0, x22
    b.ne vc_trap
    mov x0, x19
    mov x1, #0
    bl vc_reset_dict
    {arena_test.clear(21)}
    bl .pressure
    mov x20, #2
.check_range:
    mov x0, x20
    bl vc_number
    mov x1, x0
    mov x0, x21
    bl vc_get
    cmp x0, x20
    b.ne vc_trap
    add x20, x20, #1
    cmp x20, #2050
    b.lo .check_range
""", capacity=524288)

    def test_dictionary_shared_order_survives_collection_and_reset(self):
        # Reset the source and force collection before probing the copy.
        # The old order must also survive collections between detach batches.
        runtime = arena_test.kernel(327680)
        runtime = runtime.replace(".Krange_batch:\n", ".Krange_batch:\n    bl .pressure\n")
        for native in (False, True):
            marker = ".Lmanaged_pair_scans:" if native else ""
            code = runtime
            if native and X86:
                code = code.replace(".Kshared_index_v1:\n", ".Kshared_index_v1:\n    b vc_trap\n")
            with patch.object(arena_test, "kernel", return_value=code):
                self.probe(f"""
{marker}
    mov x0, #1025
    bl vc_dict_capacity
    mov x19, x0
    mov x20, #0
.fill_order:
    mov x0, x20
    bl vc_number
    mov x1, x0
    mov x0, x19
    bl vc_intern
    add x20, x20, #1
    cmp x20, #1025
    b.lo .fill_order
    mov x0, #1025
    bl vc_dict_capacity
    mov x21, x0
    mov x0, x19
    mov x1, #0
    mov x2, x21
    mov x3, #1025
    mov x4, #0
    bl vc_index_range
    cbz x0, vc_trap
    ldur x9, [x21, #-8]
    cmp x9, #6
    b.ne vc_trap
    mov x0, x19
    mov x1, #0
    bl vc_reset_dict
    {arena_test.clear(21)}
    bl .pressure
    mov x0, x21
    mov x1, #1024
    bl vc_key_at
    mov x22, x0
    mov x0, x21
    mov x1, x22
    bl vc_get
    cmp x0, #1024
    b.ne vc_trap
    mov x0, x21
    mov x1, #1
    bl vc_reset_dict
    mov x0, x21
    mov x1, x22
    bl vc_get
    cbnz x0, vc_trap
    mov x0, x21
    mov x1, x22
    mov x2, #77
    bl vc_set
    mov x0, #1025
    bl vc_number
    mov x1, x0
    mov x0, x21
    bl vc_intern
    cmp x0, #1025
    b.ne vc_trap
    mov x0, x21
    mov x1, #1024
    bl vc_value_at
    cmp x0, #77
    b.ne vc_trap
""", capacity=327680)

    def test_dictionary_batches_survive_collection(self):
        # A reserved 256-key dictionary fits here only if entries share
        # storage. Reprobe by value after collection and reset all values
        # without losing keys, insertion order or the final partial batch.
        self.assertEqual(self.probe(f"""
    mov x0, #256
    bl vc_dict_capacity
    mov x19, x0
    mov x20, #0
.fill_dict:
    mov x0, x20
    bl vc_number
    mov x1, x0
    mov x0, x19
    add x2, x20, #1
    bl vc_set
    add x20, x20, #1
    cmp x20, #255
    b.lo .fill_dict
    {arena_test.clear(19)}
    bl .pressure
    mov x20, #0
.check_dict:
    mov x0, x20
    bl vc_number
    mov x21, x0
    mov x0, x19
    mov x1, x21
    bl vc_intern
    cmp x0, x20
    b.ne vc_trap
    mov x0, x19
    mov x1, x21
    bl vc_get
    sub x0, x0, #1
    cmp x0, x20
    b.ne vc_trap
    add x20, x20, #1
    cmp x20, #255
    b.lo .check_dict
    mov x0, x19
    mov x1, #1
    bl vc_reset_dict
    mov x0, x19
    mov x1, #254
    bl vc_value_at
    cbnz x0, vc_trap
    mov x0, x19
    mov x1, #254
    bl vc_key_at
    bl vc_print
""", capacity=25600), b"254\n")

    def test_read_modify_write_short_keys(self):
        # A distinct but equal temporary must hit without another probe.
        # The arena stores the original immutable key, never the temporary.
        # Use unaligned lengths, embedded zeroes and unequal padding.
        runtime = arena_test.kernel(16384)
        guarded = runtime.replace(".Kfind:\n", ".Kfind:\n    cbnz x25, vc_trap\n")
        with patch.object(arena_test, "kernel", return_value=guarded):
            for constructor in ("bl vc_dict", "mov x0, #8\n    bl vc_dict_capacity"):
                self.probe(f"""
    mov x25, #0
    {constructor}
    mov x19, x0
    sub sp, sp, #64
    add x20, sp, #9
    add x21, sp, #41
    mov x22, #0
.each_length:
    stur x22, [x20, #-8]
    stur x22, [x21, #-8]
    mov x9, #42
    str x9, [x20]
    str x9, [x21]
    str x9, [x20, #8]
    str x9, [x21, #8]
    mov x0, x19
    mov x1, x20
    mov x2, #1
    bl vc_set_local
    mov x0, x19
    mov x1, x20
    bl vc_get
    cmp x0, #1
    b.ne vc_trap
    mov x9, #99
    strb w9, [x21, x22]
    mov x25, #1
    mov x0, x19
    mov x1, x21
    mov x2, #2
    bl vc_set_local
    mov x25, #0
    mov x0, x19
    mov x1, x20
    bl vc_get
    cmp x0, #2
    b.ne vc_trap
    add x22, x22, #1
    cmp x22, #17
    b.lo .each_length
    add sp, sp, #64
    ldr x0, [x19]
    cmp x0, #17
    b.ne vc_trap
""", capacity=16384)

    def test_reused_key_storage_and_reset(self):
        # Same address, same length, differing bytes at every offset.
        # A reset must discard the previous entry even for the same key.
        body = """
    bl vc_dict
    mov x19, x0
    sub sp, sp, #32
    add x20, sp, #8
    mov x21, #1
.next_length:
    mov x0, x19
    mov x1, #0
    bl vc_reset_dict
    stur x21, [x20, #-8]
    stp xzr, xzr, [x20]
    mov x0, x19
    mov x1, x20
    mov x2, #55
    bl vc_set_local
    mov x22, #0
.each_byte:
    mov x0, x19
    mov x1, x20
    bl vc_get
    cmp x0, #55
    b.ne vc_trap
    mov x9, #1
    strb w9, [x20, x22]
    mov x0, x19
    mov x1, x20
    mov x2, #33
    bl vc_set_local
    strb wzr, [x20, x22]
    add x22, x22, #1
    cmp x22, x21
    b.lo .each_byte
    ldr x0, [x19]
    sub x0, x0, #1
    cmp x0, x21
    b.ne vc_trap
    mov x0, x19
    mov x1, x20
    bl vc_get
    cmp x0, #55
    b.ne vc_trap
    add x21, x21, #1
    cmp x21, #17
    b.lo .next_length
    mov x0, x19
    mov x1, #0
    bl vc_reset_dict
    mov x0, x19
    mov x1, x20
    mov x2, #33
    bl vc_set_local
    ldr x0, [x19]
    cmp x0, #1
    b.ne vc_trap
    add sp, sp, #32
"""
        self.probe(body, capacity=32768)
        if X86:
            # vc_set_local must still copy on insertion when the native
            # miss skips the second hint check. Remove the version marker
            # separately to exercise the old, ordinary miss path as well.
            runtime = arena_test.kernel(32768)
            guarded = runtime.replace(".Kupdate_string_v2:\n", ".Kupdate_string_v2:\n    b vc_trap\n")
            for code in (guarded, runtime.replace(".Kentry_batches_v3:", "")):
                with patch.object(arena_test, "kernel", return_value=code):
                    self.probe(".Lmanaged_pair_scans:\n" + body, capacity=32768)

    def test_ordinary_write_after_hash_collision(self):
        # Both keys hash to 1103204420 under 32-bit FNV-1a. A second
        # key differing only in the middle byte of 17 also needs a
        # complete comparison, beyond the two-word fast path.
        for a, b in (("abcda03fd209", "abcd5d18a202"),
                     ("12345678xabcdefgh", "12345678yabcdefgh")):
            self.probe(f"""
    .section .rodata
    .p2align 3
    .quad {len(a)}
.first_key:
    .ascii "{a}"
    .p2align 3
    .quad {len(b)}
.second_key:
    .ascii "{b}"
    .text
    bl vc_dict
    mov x19, x0
    adrp x20, .first_key
    add x20, x20, :lo12:.first_key
    adrp x21, .second_key
    add x21, x21, :lo12:.second_key
    mov x1, x20
    mov x2, #5
    bl vc_set
    mov x0, x19
    mov x1, x20
    bl vc_get
    mov x0, x19
    mov x1, x21
    mov x2, #9
    bl vc_set
    mov x0, x19
    mov x1, x20
    bl vc_get
    cmp x0, #5
    b.ne vc_trap
    mov x0, x19
    mov x1, x21
    bl vc_get
    cmp x0, #9
    b.ne vc_trap
""")

    def test_small_allocations_skip_full_spill(self):
        # Warm the limit, then trap if any of the three calls enters
        # the full register save. The total stays below capacity / 8.
        runtime = arena_test.kernel(4096)
        self.assertIn(".Asave:\n", runtime)
        guarded = runtime.replace(".Asave:\n", ".Asave:\n    cbnz x28, vc_trap\n")
        with patch.object(arena_test, "kernel", return_value=guarded):
            self.probe("""
    mov x28, #0
    mov x0, #8
    bl vc_bytes
    mov x0, #8
    bl vc_bytes
    mov x28, #1
    mov x0, #8
    bl vc_array
    mov x0, #-1
    bl vc_number
    bl vc_success
""")

    def test_decimal_widths(self):
        # Both sides of every bit-count and decimal-width transition.
        values = {0, 2**64 - 1}
        for base, count in ((2, 64), (10, 20)):
            for i in range(count):
                values.update(base**i + delta for delta in (-1, 0, 1))
        rng = random.Random(187)
        numbers = sorted(values) + [rng.getrandbits(64) for _ in range(512)]
        table = "".join(f".quad {n}\n" for n in numbers)
        output = self.probe(f"""
    .section .rodata
    .p2align 3
.numbers:
    {table}
    .text
    adrp x19, .numbers
    add x19, x19, :lo12:.numbers
    mov x20, #{len(numbers)}
.next_number:
    ldr x0, [x19], #8
    bl vc_number
    ldur x9, [x0, #-8]
    ldrb w9, [x0, x9]
    cbnz w9, vc_trap
    bl vc_print
    subs x20, x20, #1
    b.ne .next_number
""")
        self.assertEqual(output, b"".join(f"{n}\n".encode() for n in numbers))

        # Exercise the portable formatter and the managed native entry.
        # Dirty all 32 bytes before each call, including the length and NUL.
        for marker in ("", ".Lmanaged_scans:"):
            output = self.probe(f"""
    .section .rodata
    .p2align 3
.numbers:
    {table}
    .text
{marker}
    adrp x19, .numbers
    add x19, x19, :lo12:.numbers
    mov x20, #{len(numbers)}
    sub sp, sp, #32
.next_number:
    mov x9, #-1
    stp x9, x9, [sp]
    stp x9, x9, [sp, #16]
    ldr x0, [x19], #8
    add x1, sp, #8
    bl vc_local_number
    ldur x9, [x0, #-8]
    ldrb w9, [x0, x9]
    cbnz w9, vc_trap
    bl vc_print
    subs x20, x20, #1
    b.ne .next_number
    add sp, sp, #32
""")
            self.assertEqual(output, b"".join(f"{n}\n".encode() for n in numbers))

    def test_scratch_roots_and_reused_tail(self):
        # The four allocator scratch registers are the only roots.
        # Cycle between bytes and words and dirty the entire last chunk.
        registers = (1, 2, 9, 10)
        keep = "".join(f"""
    mov x0, #8
    bl vc_bytes
    mov x{reg}, x0
    mov x3, #{reg}
    str x3, [x0]
""" for reg in registers)
        check = "".join(f"""
    ldr x3, [x{reg}]
    cmp x3, #{reg}
    b.ne vc_trap
""" for reg in registers)
        self.probe(f"""
    {keep}
    {arena_test.clear(*registers)}
    mov x19, #500
.next_block:
    mov x0, #16
    bl vc_bytes
    ldp x3, x4, [x0]
    cbnz x3, vc_trap
    cbnz x4, vc_trap
    ldp x3, x4, [x0, #16]
    cbnz x3, vc_trap
    cbnz x4, vc_trap
    stp x19, x19, [x0]
    stp x19, x19, [x0, #16]
    mov x0, #16
    bl .Kwords_allocate
    ldp x3, x4, [x0]
    cbnz x3, vc_trap
    cbnz x4, vc_trap
    stp x19, x19, [x0]
    subs x19, x19, #1
    b.ne .next_block
    {check}
""")

    def test_hard_limit_after_collection(self):
        # After the first collection 4064 bytes are live. The growth
        # allowance is 128 bytes, but only one 32-byte block fits.
        self.probe("""
    mov x0, #4032
    bl vc_bytes
    mov x19, x0
    mov x0, #0
    bl vc_array
    mov x20, x0
    mov x0, #1
    bl vc_bytes
""", status=70)

    def test_forward_overlap(self):
        # Unaligned destination one byte before the source. Check both
        # sentinels and every possible remainder after word copies.
        self.probe("""
    mov x0, #36
    bl vc_bytes
    mov x19, x0
    mov x20, #0
.next_length:
    mov x3, #0
.fill:
    strb w3, [x19, x3]
    add x3, x3, #1
    cmp x3, #36
    b.lo .fill
    add x0, x19, #1
    add x1, x19, #2
    mov x2, x20
    bl .Kcopy
    sub x3, x0, x19
    sub x3, x3, #1
    cmp x3, x20
    b.ne vc_trap
    mov x3, #0
.verify:
    ldrb w4, [x19, x3]
    mov x5, x3
    cbz x3, .unchanged
    cmp x3, x20
    b.hi .unchanged
    add x5, x5, #1
.unchanged:
    cmp x4, x5
    b.ne vc_trap
    add x3, x3, #1
    cmp x3, #36
    b.lo .verify
    add x20, x20, #1
    cmp x20, #34
    b.lo .next_length
""")


if __name__ == "__main__":
    unittest.main(verbosity=2)
