// Shared bounds checks keep conditional branches close to their targets
// even when the program is larger than AArch64's conditional branch range.
.text
vc_word_at:
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .Kbad_index
    add x0, x0, x1, lsl #3
    ret

vc_byte_at:
    and x2, x0, #0x7fffffffffffffff
    ldur x3, [x2, #-8]
    cmp x1, x3
    b.lo .Kbyte_valid
    mov x2, x3
    b .Kbad_index
.Kbyte_valid:
    tbz x0, #63, .Kbyte_index
    ldr x0, [x2]
.Kbyte_index:
    add x0, x0, x1
    ret

// The optimizer proves the entire span is readable. x0 is the seed,
// x1 the element count and x2 the first address. Integer addition wraps.
// The native x86-64 prefix consumes whole blocks before this scalar tail.
.Ksum_words:
    cmp x1, #4
    b.lo .Ksum_word_tail
    mov x5, #0
.Ksum_four:
    ldp x3, x4, [x2], #16
    add x0, x0, x3
    add x5, x5, x4
    ldp x3, x4, [x2], #16
    add x0, x0, x3
    add x5, x5, x4
    sub x1, x1, #4
    cmp x1, #4
    b.hs .Ksum_four
    add x0, x0, x5
.Ksum_word_tail:
    cbz x1, .Ksum_done
.Ksum_word:
    ldr x3, [x2], #8
    add x0, x0, x3
    sub x1, x1, #1
    cbnz x1, .Ksum_word
    ret

.Ksum_bytes:
    cbz x1, .Ksum_done
.Ksum_byte:
    ldrb w3, [x2], #1
    add x0, x0, x3
    sub x1, x1, #1
    cbnz x1, .Ksum_byte
.Ksum_done:
    ret

vc_check_byte:
    cmp x0, #255
    b.hi .Vpush_invalid
    ret

vc_check_u32:
    lsr x9, x0, #32
    cbnz x9, .Ku32_overflow
    ret
.Ku32_overflow:
    adrp x1, .Ku32_msg
    add x1, x1, :lo12:.Ku32_msg
    b .Kdiagnostic

vc_nonzero1:
    cbz x1, .Kzero_divisor
    ret
vc_nonzero2:
    cbz x2, .Kzero_divisor
    ret

// Append immutable text with one capacity check and a bounded copy.
// On growth preserve the old count until its bytes have been copied.
// The stack holds the vector header and text across any collection.
vc_push_text:
    ldur x2, [x1, #-8]
    cbz x2, .Kpush_empty
    ldp x9, x10, [x0]
    adds x11, x9, x2
    b.cs vc_trap
    cmp x11, x10
    b.hi .Kpush_grow
    str x11, [x0]
    ldr x0, [x0, #16]
    add x0, x0, x9
    b .Kcopy
.Kpush_empty:
    ret

.Kpush_grow:
    stp x0, x1, [sp, #-32]!
    stp x11, x30, [sp, #16]
    mov x0, x10
    cbnz x0, .Kpush_capacity
    mov x0, #8
.Kpush_capacity:
    cmp x0, x11
    b.hs .Kpush_allocate
    adds x0, x0, x0
    b.cs vc_trap
    b .Kpush_capacity
.Kpush_allocate:
    bl vc_bytes
    ldr x9, [sp]
    ldur x10, [x0, #-8]
    ldr x1, [x9, #16]
    ldr x2, [x9]
    stp x10, x0, [x9, #8]
    bl .Kcopy
    ldp x9, x1, [sp]
    ldp x10, x30, [sp, #16]
    add sp, sp, #32
    str x10, [x9]
    ldur x2, [x1, #-8]
    b .Kcopy

.section .rodata
.p2align 3
    .quad .Ku32_msg_end - .Ku32_msg
.Ku32_msg:
    .ascii "u32 out of range"
.Ku32_msg_end:
.text
