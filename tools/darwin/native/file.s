// Sizes and positioned reads for fs.vel. native/search.s explains the ABI.
// Anything unusual runs the Vela body, which also words every error.
//
// hook user_9600_fs_size .Nfile_size
// hook user_9600_fs_readAt .Nfile_read
.text
.p2align 2

// size(x0 path): one stat of a terminated copy, without opening the file.
.Nfile_size:
    tbnz x0, #63, .Nfile_size_body
    ldur x9, [x0, #-8]
    sub x10, x9, #1
    cmp x10, #1023                  // 1 to 1023 bytes and a NUL
    b.hs .Nfile_size_body
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    str x0, [sp, #16]
    sub sp, sp, #1184               // struct stat at 0, the path at 144
    add x10, sp, #144
    strb wzr, [x10, x9]
1:  subs x9, x9, #1
    b.lo 2f
    ldrb w11, [x0, x9]
    strb w11, [x10, x9]
    cbnz w11, 1b
    b 3f
2:  add x0, sp, #144
    mov x1, sp
    bl _stat
    cbnz w0, 3f
    ldrh w9, [sp, #4]               // st_mode
    and w9, w9, #0xf000
    cmp w9, #0x8000                 // S_IFREG
    b.ne 3f
    ldr x0, [sp, #96]               // st_size
    mov sp, x29
    ldp x29, x30, [sp], #32
    b vc_success
3:  mov sp, x29
    ldr x0, [sp, #16]
    ldp x29, x30, [sp], #32
    b .Nfile_size_body

// readAt(x0 file, x1 offset, x2 buffer): pread until the buffer is full or
// the file ends. The caller's frame owns the buffer, and nothing allocates
// before the result does.
.Nfile_read:
    lsr x9, x0, #31
    cbnz x9, .Nfile_read_body       // no descriptor is this large
    tbnz x2, #63, .Nfile_read_body  // a read-only view
    ldur x3, [x2, #-8]
    cbz x3, .Nfile_read_body
    lsr x9, x3, #31
    cbnz x9, .Nfile_read_body       // more than one pread accepts
    tbnz x1, #63, .Nfile_read_body
    add x9, x1, x3                  // below 2^63 + 2^31, so it cannot wrap
    tbnz x9, #63, .Nfile_read_body
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    str x23, [sp, #48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    mov x23, #0
1:  mov x0, x19
    add x1, x21, x23
    sub x2, x22, x23
    add x3, x20, x23
    bl _pread
    cmp x0, #0
    b.lt 3f
    b.eq 2f
    add x23, x23, x0
    cmp x23, x22
    b.lo 1b
2:  mov x0, x23
    ldr x23, [sp, #48]
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #64
    b vc_success
3:  bl ___error
    ldr w9, [x0]
    cmp w9, #4                      // EINTR
    b.eq 1b
    mov x0, x19
    mov x1, x20
    mov x2, x21
    ldr x23, [sp, #48]
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #64
    b .Nfile_read_body
