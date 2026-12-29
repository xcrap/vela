// Anonymous private mappings provide zero-filled heap() and array() storage.
// Store the original extent before a 16-byte aligned allocation, including
// for a zero-length buffer. Return null on overflow or a failed mapping.
entry _calloc
    umulh x9, x0, x1
    cbnz x9, 1f
    mul x1, x0, x1
    adds x1, x1, #16
    b.cs 1f
    tbnz x1, #63, 1f
    mov x0, #0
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
    mov x8, #215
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
