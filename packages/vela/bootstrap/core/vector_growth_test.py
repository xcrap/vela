"""Vector reservations, tail growth and the ordinary copying path."""
import unittest

import arena_test


class VectorGrowth(unittest.TestCase):
    probe = arena_test.Arena.probe

    def test_reserved_tail(self):
        # The arena fits one header and the final allocation. Keeping the
        # old buffer live across a second allocation would exceed it.
        for make, push, pop, n, size, load in (
            ("vc_vector_capacity", "vc_push", "vc_pop", 8, 208, "ldr x9, [x20, #96]"),
            ("vc_byte_vector", "vc_push_byte", "vc_pop_byte", 32, 144, "ldrb w9, [x20, #49]"),
        ):
            with self.subTest(make=make):
                self.probe(f"""
    // Dirty the tail before collection rewinds the arena.
    mov x0, #{size - 32}
    bl vc_bytes
    mov x1, #-1
    mov x2, #{(size - 32) // 16}
.dirty_tail:
    stp x1, x1, [x0], #16
    subs x2, x2, #1
    b.ne .dirty_tail
    {arena_test.clear()}
    mov x0, #{n}
    bl {make}
    mov x19, x0
    ldr x9, [x19]
    cbnz x9, vc_trap
    ldr x20, [x19, #16]
    cbz x20, vc_trap
    mov x21, #1
.fill:
    mov x0, x19
    mov x1, x21
    bl {push}
    ldr x9, [x19, #16]
    cmp x9, x20
    b.ne vc_trap
    add x21, x21, #1
    cmp x21, #{n + 2}
    b.lo .fill
    ldr x9, [x19, #8]
    cmp x9, #{2 * n}
    b.ne vc_trap
    ldur x9, [x20, #-8]
    cmp x9, #{2 * n}
    b.ne vc_trap
    {load}
    cbnz x9, vc_trap
.drain:
    sub x21, x21, #1
    mov x0, x19
    bl {pop}
    cmp x0, x21
    b.ne vc_trap
    cmp x21, #1
    b.hi .drain
    ldr x9, [x19]
    cbnz x9, vc_trap
""", capacity=size)

    def test_hard_limit(self):
        # The ninth element needs a 208-byte arena after doubling.
        self.probe("""
    mov x0, #8
    bl vc_vector_capacity
    mov x1, #8
    str x1, [x0]
    bl vc_push
""", capacity=192, status=70)

    def test_byte_mapping_threshold(self):
        # Even with abundant tail space, a 1 MiB byte vector uses a
        # separate mapping. The old bytes survive the transition.
        self.probe("""
    mov x0, #524288
    bl vc_byte_vector
    mov x19, x0
    mov x1, #524288
    str x1, [x0]
    ldr x9, [x0, #16]
    mov x1, #47
    strb w1, [x9]
    mov x1, #255
    bl vc_push_byte
    adrp x9, .Amap_count
    ldr x9, [x9, :lo12:.Amap_count]
    cmp x9, #1
    b.ne vc_trap
    ldr x9, [x19, #16]
    ldrb w9, [x9]
    cmp x9, #47
    b.ne vc_trap
    mov x0, x19
    bl vc_pop_byte
    cmp x0, #255
    b.ne vc_trap
""", capacity=2097152)

    def test_non_tail_and_managed_words(self):
        # The second string blocks extension. Keep both strings alive
        # through a collection using only the relocated backing store.
        output = self.probe(f"""
    mov x0, #111
    bl vc_number
    mov x20, x0
    mov x0, #1
    bl vc_vector_capacity
    mov x19, x0
    mov x1, x20
    bl vc_push
    mov x0, #222
    bl vc_number
    mov x1, x0
    mov x0, x19
    bl vc_push
    {arena_test.clear(19)}
    bl .pressure
    mov x0, x19
    bl vc_pop
    bl vc_print
    ldr x9, [x19, #16]
    ldr x9, [x9, #8]
    cbnz x9, vc_trap
    mov x0, x19
    bl vc_pop
    bl vc_print
""")
        self.assertEqual(output, b"222\n111\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
