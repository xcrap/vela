// Managed runtime ABI. All offsets are byte lengths. The string and Blob
// layouts agree with runtime.s, including the zero reference count on
// immutable literals. Only the text conversion checks the payload as UTF-8.
.macro error_text label, message
    .p2align 3
    .quad 0, 1f-\label
\label:
    .ascii "\message"
1:  .byte 0
.endm
.section .rodata.managed,"a",@progbits
.p2align 3
.quad 0, 0
.Lempty: .byte 0
error_text .Lfailed, "operation failed"
error_text .LbadRange, "invalid byte range"
error_text .LbadSlice, "slice index out of bounds"
error_text .LbadSplit, "slice splits a UTF-8 character"
error_text .LbadBytes, "expected NUL-free UTF-8 text"

.macro address_of reg, sym
    adrp \reg, \sym
    add \reg, \reg, :lo12:\sym
.endm

entry _vx_new
    b Lvx_new

entry _vx_failure_result
    ldrb w9, [x0]
    cbnz w9, 1f
    address_of x0, .Lfailed
1:  stp x29, x30, [sp, #-16]!
    bl _vx_retain
    ldp x29, x30, [sp], #16
    mov x1, x0
    address_of x0, .Lempty
    ret

entry _vx_freeze
    stp x0, x1, [sp, #-32]!
    str x30, [sp, #16]
    mov x0, x1
    bl _vx_new
    ldp x1, x2, [sp]
    ldr x30, [sp, #16]
    add sp, sp, #32
    cbz x2, 1f
    b _memcpy
1:  ret

entry _vx_snapshot
    subs x9, x1, x2
    b.lo 1f
    cmp x3, x9
    b.hi 1f
    add x0, x0, x2
    mov x1, x3
    b .LcopyResult
1:  address_of x1, .LbadRange
    address_of x0, .Lempty
    ret

entry _vx_slice
    cmp x1, x2
    b.hi 2f
    ldur x9, [x0, #-8]
    cmp x2, x9
    b.hi 2f
    ldrb w9, [x0, x1]
    lsr w9, w9, #6
    cmp w9, #2
    b.eq 1f
    ldrb w9, [x0, x2]
    lsr w9, w9, #6
    cmp w9, #2
    b.eq 1f
    add x0, x0, x1
    sub x1, x2, x1
    b .LcopyResult
1:  address_of x1, .LbadSplit
    address_of x0, .Lempty
    ret
2:  address_of x1, .LbadSlice
    address_of x0, .Lempty
    ret

entry _vx_blob_from_text
    stp x29, x30, [sp, #-16]!
    bl _vx_retain
    ldp x29, x30, [sp], #16
    address_of x1, .Lempty
    ret

// Both file adapters return an owned Blob. Only readFile converts it to
// text. Keep a failed open or read intact, including its owned error.
entry _vx_read_file
    stp x19, x30, [sp, #-32]!
    bl _vx_read_blob
    ldur x9, [x1, #-8]
    cbnz x9, 1f
    mov x19, x0
    ldur x1, [x0, #-8]
    bl _vx_blob_to_text
    stp x0, x1, [sp, #16]
    mov x0, x19
    bl _vx_release
    ldp x0, x1, [sp, #16]
1:  ldp x19, x30, [sp], #32
    ret

entry _vx_blob_to_text
    // Reject NUL, overlong encodings, surrogates and non-scalar values.
    mov x2, #0
1:  cmp x2, x1
    b.hs .LcopyResult
    ldrb w3, [x0, x2]
    cbz w3, 9f
    add x2, x2, #1
    cmp w3, #128
    b.lo 1b
    cmp w3, #194
    b.lo 9f
    cmp w3, #244
    b.hi 9f
    mov x4, #1
    cmp w3, #224
    cinc x4, x4, hs
    cmp w3, #240
    cinc x4, x4, hs
    sub x5, x1, x2
    cmp x5, x4
    b.lo 9f
    ldrb w5, [x0, x2]
    cmp w3, #224
    b.ne 2f
    cmp w5, #160
    b.lo 9f
2:  cmp w3, #237
    b.ne 3f
    cmp w5, #160
    b.hs 9f
3:  cmp w3, #240
    b.ne 4f
    cmp w5, #144
    b.lo 9f
4:  cmp w3, #244
    b.ne 5f
    cmp w5, #144
    b.hs 9f
5:  ldrb w5, [x0, x2]
    lsr w5, w5, #6
    cmp w5, #2
    b.ne 9f
    add x2, x2, #1
    subs x4, x4, #1
    b.ne 5b
    b 1b
9:  address_of x1, .LbadBytes
    address_of x0, .Lempty
    ret

.LcopyResult:
    stp x29, x30, [sp, #-16]!
    bl _vx_freeze
    ldp x29, x30, [sp], #16
    address_of x1, .Lempty
    ret

entry _vx_text_less
1:  ldrb w2, [x0], #1
    ldrb w3, [x1], #1
    cmp w2, w3
    b.ne 2f
    cbnz w2, 1b
2:  cset x0, lo
    ret

entry _vx_concat_many
    stp x19, x30, [sp, #-96]!
    stp x20, x21, [sp, #16]
    stp x0, x1, [sp, #32]
    stp x2, x3, [sp, #48]
    stp x4, x5, [sp, #64]
    stp x6, x7, [sp, #80]
    mov x0, #0
    mov x19, #32
1:  ldr x9, [sp, x19]
    cbz x9, 2f
    ldur x10, [x9, #-8]
    adds x0, x0, x10
    b.cs .Laborted
    add x19, x19, #8
    cmp x19, #96
    b.lo 1b
2:  bl _vx_new
    mov x20, x0
    mov x21, #32
3:  cmp x21, x19
    b.hs 4f
    ldr x1, [sp, x21]
    ldur x2, [x1, #-8]
    bl _memcpy
    ldr x9, [sp, x21]
    ldur x10, [x9, #-8]
    add x0, x0, x10
    add x21, x21, #8
    b 3b
4:  mov x0, x20
    ldp x20, x21, [sp, #16]
    ldp x19, x30, [sp], #96
    ret
