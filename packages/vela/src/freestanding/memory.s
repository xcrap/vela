// One private cache per process. The managed and freestanding Linux ABIs
// have no shared-memory threads. Fork inherits a copy-on-write snapshot.
// Retain at most eight mappings per size class (64 through 65536 bytes).
// Each mapping has a 16-byte header with its extent and free list link.
// Clear the payload before caching it, including any previous secrets.
.bss
.p2align 4
.Lsmall_cache:
    .skip 176

entry _calloc
    umulh x9, x0, x1
    cbnz x9, 1f
    mul x1, x0, x1
    adds x1, x1, #16
    b.cs 1f
    tbnz x1, #63, 1f
    cmp x1, #65536
    b.hi 2f
    // Round up to a power of two. n = max(6, 64 - clz(size-1)).
    sub x9, x1, #1
    clz x9, x9
    mov x10, #58
    subs x9, x10, x9
    csel x9, x9, xzr, hs
    adrp x10, .Lsmall_cache
    add x10, x10, :lo12:.Lsmall_cache
    add x10, x10, x9, lsl #4
    ldp x0, x11, [x10]
    cbz x0, 3f
    ldr x12, [x0, #8]
    sub x11, x11, #1
    stp x12, x11, [x10]
    add x0, x0, #16
    ret
3:  mov x1, #64
    lsl x1, x1, x9
2:  mov x0, #0
    mov x2, #3
    mov x3, #34
    mov x4, #-1
    mov x5, #0
    mov x8, #222
    svc #0
    cmn x0, #4095
    b.cs 1f
    str x1, [x0], #16
    ret
1:  mov x0, #0
    ret

entry _free
    cbz x0, 1f
    ldr x1, [x0, #-16]!
    cmp x1, #65536
    b.hi 2f
    clz x9, x1
    mov x10, #57
    sub x9, x10, x9
    adrp x10, .Lsmall_cache
    add x10, x10, :lo12:.Lsmall_cache
    add x10, x10, x9, lsl #4
    ldp x11, x12, [x10]
    cmp x12, #8
    b.hs 2f
    add x9, x0, #16
    add x13, x0, x1
3:  stp xzr, xzr, [x9], #16
    cmp x9, x13
    b.lo 3b
    str x11, [x0, #8]
    add x12, x12, #1
    stp x0, x12, [x10]
    ret
2:  mov x8, #215
    svc #0
    cbnz x0, .Laborted
1:  ret

// libc-free support for runtime.s. Allocation and release use the same
// mapping extent as heap(), even when the payload length is zero.
entry _malloc
    mov x1, #1
    b _calloc

entry _memcmp
    cbz x2, 2f
1:  ldrb w3, [x0], #1
    ldrb w4, [x1], #1
    subs w5, w3, w4
    b.ne 3f
    subs x2, x2, #1
    b.ne 1b
2:  mov x0, #0
    ret
3:  mov w0, w5
    ret

entry _memmove
    cmp x0, x1
    b.ls _memcpy
    cbz x2, 2f
1:  subs x2, x2, #1
    ldrb w9, [x1, x2]
    strb w9, [x0, x2]
    b.ne 1b
2:  ret

entry _memcpy
    mov x9, x0
    cmp x2, #16
    b.lo 2f
1:  ldr q0, [x1], #16
    str q0, [x9], #16
    sub x2, x2, #16
    cmp x2, #16
    b.hs 1b
2:  cbz x2, 4f
3:  ldrb w10, [x1], #1
    strb w10, [x9], #1
    subs x2, x2, #1
    b.ne 3b
4:  ret

entry _strstr
1:  mov x2, #0
2:  ldrb w3, [x1, x2]
    cbz w3, 4f
    ldrb w4, [x0, x2]
    cbz w4, 3f
    add x2, x2, #1
    cmp w3, w4
    b.eq 2b
    add x0, x0, #1
    b 1b
3:  mov x0, #0
4:  ret

entry _vx_fail_owned
    b _vx_fail
