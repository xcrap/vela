"""Appending text grows at most once and respects both byte ranges."""
from unittest.mock import patch
import unittest

import arena_test


class AppendText(unittest.TestCase):
    probe = arena_test.Arena.probe

    def test_sizes_and_capacity(self):
        # Multi-byte characters, embedded register boundaries, a spare
        # byte before growth, and a reuse of the same allocation.
        runtime = arena_test.kernel(8192)
        runtime += "\n" + (arena_test.HERE / "checks.s").read_text()
        runtime = runtime.replace("vc_push_byte:\n", "vc_push_byte:\n    b vc_trap\n")
        with patch.object(arena_test, "kernel", return_value=runtime):
            self.probe("""
    .section .rodata
    .p2align 3
    .quad 0
.empty:
    .quad 3
.three:
    .byte 195, 169, 33
    .p2align 3
    .quad 33
.more_text:
    .ascii "123456789012345678901234567890123"
    .text
    mov x0, #4
    bl vc_byte_vector
    mov x19, x0
    ldr x20, [x19, #16]
    adrp x1, .empty
    add x1, x1, :lo12:.empty
    bl vc_push_text
    ldr x1, [x19]
    cbnz x1, vc_trap
    mov x0, x19
    adrp x1, .three
    add x1, x1, :lo12:.three
    bl vc_push_text
    ldr x1, [x19, #16]
    cmp x1, x20
    b.ne vc_trap
    mov x0, x19
    adrp x1, .more_text
    add x1, x1, :lo12:.more_text
    bl vc_push_text
    ldp x1, x2, [x19]
    cmp x1, #36
    b.ne vc_trap
    cmp x2, #64
    b.ne vc_trap
    ldr x0, [x19, #16]
    ldrb w1, [x0]
    cmp x1, #195
    b.ne vc_trap
    ldrb w1, [x0, #1]
    cmp x1, #169
    b.ne vc_trap
    ldrb w1, [x0, #2]
    cmp x1, #33
    b.ne vc_trap
    adrp x1, .more_text
    add x1, x1, :lo12:.more_text
    add x0, x0, #3
    mov x2, #33
.verify_text:
    ldrb w3, [x1], #1
    ldrb w4, [x0], #1
    cmp x3, x4
    b.ne vc_trap
    subs x2, x2, #1
    b.ne .verify_text
    ldrb w1, [x0]
    cbnz x1, vc_trap
""", capacity=8192)


if __name__ == "__main__":
    unittest.main(verbosity=2)
