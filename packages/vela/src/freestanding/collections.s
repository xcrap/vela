// Vector headers are three words owned by the caller: data, length, capacity.
// The stride is 1 for bytes and 8 for words and immutable string pointers.
// Only the live prefix is initialized. Moving a pointer table transfers its
// owned references, so growth must neither retain nor release the elements.
entry _vx_vector_reserve
    ldp x9, x10, [x0, #8]
    subs x11, x10, x9
    b.lo .Laborted
    cmp x2, x11
    b.hi 1f
    ret
1:  cbz x1, .Laborted
    mov x12, #0x7fffffffffffffff
    udiv x12, x12, x1
    adds x11, x9, x2
    b.cs .Lvector_large
    cmp x11, x12
    b.hi .Lvector_large
    cbnz x10, 2f
    // A single initial push gets eight slots. An explicit reserve gets
    // its requested capacity, including when that capacity is below eight.
    cmp x11, #1
    mov x10, #8
    csel x10, x10, x11, eq
    b 3f
2:  lsl x10, x10, #1
    cmp x10, x11
    csel x10, x11, x10, lo
3:  cmp x10, x12
    csel x10, x12, x10, hi
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    mov x19, x0
    mov x20, x10
    mul x21, x9, x1
    mul x0, x10, x1
    bl _malloc
    cbz x0, .Laborted
    mov x22, x0
    cbz x21, 4f
    ldr x1, [x19]
    mov x2, x21
    bl _memcpy
4:  ldr x0, [x19]
    str x22, [x19]
    str x20, [x19, #16]
    bl _free
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    ret

// An impossible extent is distinct from an in-range allocation failure.
.Lvector_large:
    mov x0, #2
    adrp x1, .Lvector_message
    add x1, x1, :lo12:.Lvector_message
    mov x2, #35
    bl _write
    mov x0, #70
    b _exit
.section .rodata.vectors,"a",@progbits
.Lvector_message:
    .ascii "runtime error: vector is too large\n"

// Return the start of the newly reserved suffix. The compiler emits this
// helper only for loops proven to initialize every new element.
entry _vx_vector_extend
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    str x2, [sp, #32]
    bl _vx_vector_reserve
    ldp x9, x10, [sp, #16]
    ldr x11, [sp, #32]
    ldp x12, x13, [x9]
    madd x0, x13, x10, x12
    add x13, x13, x11
    str x13, [x9, #8]
    ldp x29, x30, [sp], #48
    ret

entry _vx_vector_drop
    ldr x9, [x0]
    stp xzr, xzr, [x0]
    str xzr, [x0, #16]
    mov x0, x9
    b _free

entry _vx_append_bytes
    ldur x2, [x1, #-8]
    cbnz x2, 1f
    ret
1:  stp x29, x30, [sp, #-32]!
    mov x29, sp
    stp x1, x2, [sp, #16]
    mov x1, #1
    bl _vx_vector_extend
    ldp x1, x2, [sp, #16]
    ldp x29, x30, [sp], #32
    b _memcpy

// copyBytes(dst, to, src, from, count). The two slice lengths are in
// x1 and x4. Validate both extents by subtraction before forming addresses.
entry _vx_byte_copy
    subs x1, x1, x2
    b.lo 2f
    cmp x6, x1
    b.hi 2f
    subs x4, x4, x5
    b.lo 2f
    cmp x6, x4
    b.hi 2f
    cbz x6, 1f
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    add x0, x0, x2
    add x1, x3, x5
    mov x2, x6
    bl _memmove
    ldp x29, x30, [sp], #16
1:  mov x0, #1
    ret
2:  mov x0, #0
    ret

entry _vx_strings_clear
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    ldp x19, x20, [x0]
    str xzr, [x0, #8]
    cbz x20, 2f
1:  ldr x0, [x19], #8
    bl _vx_release
    subs x20, x20, #1
    b.ne 1b
2:  ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #32
    ret

entry _vx_strings_free
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    str x0, [sp, #16]
    bl _vx_strings_clear
    ldr x0, [sp, #16]
    ldp x29, x30, [sp], #32
    b _vx_vector_drop

// The destination starts empty. A clone shares immutable values but
// owns an independent allocation and one reference per copied slot.
entry _vx_strings_clone
    ldr x2, [x1, #8]
    cbnz x2, 1f
    ret
1:  stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    ldp x19, x20, [x1]
    mov x1, #8
    bl _vx_vector_extend
    mov x21, x0
2:  ldr x0, [x19], #8
    str x0, [x21], #8
    bl _vx_retain
    subs x20, x20, #1
    b.ne 2b
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    ret

entry _vx_strings_join
    mov x2, #0
    mov x3, #0
    b _vx_strings_join_into

// A singleton escapes as an extra owned reference. For longer joins, an
// optional compiler scratch header is usable only through its byte limit.
// Reference count zero makes that short-lived result non-releasable.
entry _vx_strings_join_into
    ldp x9, x10, [x0]
    cbnz x10, 1f
    adrp x0, .Lempty
    add x0, x0, :lo12:.Lempty
    ret
1:  cmp x10, #1
    b.ne 2f
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    ldr x0, [x9]
    str x0, [sp, #16]
    bl _vx_retain
    ldr x0, [sp, #16]
    ldp x29, x30, [sp], #32
    ret
2:  stp x29, x30, [sp, #-80]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    mov x19, x9
    mov x20, x10
    mov x21, x1
    ldur x22, [x21, #-8]
    sub x9, x20, #1
    umulh x10, x9, x22
    cbnz x10, .Laborted
    mul x0, x9, x22
    mov x9, #0
3:  ldr x10, [x19, x9, lsl #3]
    ldur x10, [x10, #-8]
    adds x0, x0, x10
    b.cs .Laborted
    add x9, x9, #1
    cmp x9, x20
    b.lo 3b
    cmp x0, #0
    b.mi .Laborted
    cbz x2, 4f
    cmp x0, x3
    b.hi 4f
    stp xzr, x0, [x2]
    add x23, x2, #16
    strb wzr, [x23, x0]
    b 5f
4:  bl _vx_new
    cbz x0, .Laborted
    mov x23, x0
5:  mov x24, x23
    mov x25, #0
6:  ldr x1, [x19, x25, lsl #3]
    ldur x26, [x1, #-8]
    mov x0, x24
    mov x2, x26
    bl _memcpy
    add x24, x24, x26
    add x25, x25, #1
    cmp x25, x20
    b.hs 7f
    cbz x22, 6b
    mov x0, x24
    mov x1, x21
    mov x2, x22
    bl _memcpy
    add x24, x24, x22
    b 6b
7:  mov x0, x23
    ldp x25, x26, [sp, #64]
    ldp x23, x24, [sp, #48]
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #80
    ret
