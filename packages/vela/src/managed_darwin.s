// Darwin ARM64 adapters for managed text. The program startup vector and
// allocation services belong to libSystem. Files use Darwin descriptors.
// The descriptor APIs used by HTTP uploads have their own stricter policy.
.const
.p2align 3
    .quad 0, Lmanaged_arg_end - Lmanaged_arg_error
Lmanaged_arg_error:
    .ascii "argument is not UTF-8"
Lmanaged_arg_end:
    .byte 0
Lmanaged_lf:
    .byte 10
.text

hos_entry _vx_arg
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    str x0, [sp, #16]
    bl __NSGetArgc
    ldr w9, [x0]
    ldr x10, [sp, #16]
    cmp x10, x9
    b.hs 1f
    bl __NSGetArgv
    ldr x9, [x0]
    ldr x10, [sp, #16]
    ldr x0, [x9, x10, lsl #3]
    str x0, [sp, #16]
    bl _strlen
    cbz x0, 1f
    mov x1, x0
    ldr x0, [sp, #16]
    bl _vx_blob_to_text
    ldur x9, [x1, #-8]
    cbz x9, 2f
    adrp x0, Lmanaged_arg_error@PAGE
    add x0, x0, Lmanaged_arg_error@PAGEOFF
    b _vx_fail
1:  adrp x0, Lmanaged_empty@PAGE
    add x0, x0, Lmanaged_empty@PAGEOFF
2:  ldp x29, x30, [sp], #32
    ret

// Return a nonnegative descriptor or a negated Darwin errno.
Lmanaged_file_open:
    mov x9, x0
    mov x10, x1
1:  mov x0, x9
    mov x1, x10
    mov x2, #438                     // 0666, filtered by umask
    hos_sys 5
    b.cc 2f
    cmp x0, #4                       // EINTR
    b.eq 1b
    neg x0, x0
2:  ret

// x0 = fd, x1 = bytes, x2 = count. Darwin's maximum write count is
// INT_MAX. Return a positive errno on failure, zero after the final byte.
Lmanaged_file_write_all:
    mov x9, x0
    mov x10, x1
    mov x11, x2
1:  cbz x11, 4f
    mov x0, x9
    mov x1, x10
    mov x2, #0x7fffffff
    cmp x11, x2
    csel x2, x11, x2, lo
    hos_sys 4
    b.cc 2f
    cmp x0, #4
    b.eq 1b
    ret
2:  cbz x0, 3f
    add x10, x10, x0
    sub x11, x11, x0
    b 1b
3:  mov x0, #5                       // no progress: EIO
    ret
4:  mov x0, #0
    ret

hos_entry _vx_fail_owned
    mov x1, #1
    b Lmanaged_report
hos_entry _vx_fail
    mov x1, #0
Lmanaged_report:
    // Only an uncaught result in main transfers ownership of its error.
    stp x0, x1, [sp, #-16]!
    mov x1, x0
    ldur x2, [x1, #-8]
    mov x0, #2
    bl Lmanaged_file_write_all
    mov x0, #2
    adrp x1, Lmanaged_lf@PAGE
    add x1, x1, Lmanaged_lf@PAGEOFF
    mov x2, #1
    bl Lmanaged_file_write_all
    ldp x0, x1, [sp], #16
    cbz x1, 1f
    bl _vx_release
1:  mov x0, #1
    bl _exit
    brk #0

hos_entry _vx_write_file
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    str x21, [sp, #32]
    mov x19, x0
    mov x20, x1
    mov x1, #0x601                   // O_WRONLY | O_CREAT | O_TRUNC
    movk x1, #0x100, lsl #16         // O_CLOEXEC
    bl Lmanaged_file_open
    tbnz x0, #63, 2f
    mov x21, x0
    mov x1, x20
    ldur x2, [x1, #-8]
    bl Lmanaged_file_write_all
    mov x20, x0
    mov x0, x21
    hos_sys 6                        // close exactly once
    cbnz x20, 1f
    b.cs 3f
    adrp x0, Lmanaged_empty@PAGE
    add x0, x0, Lmanaged_empty@PAGEOFF
    mov x1, x0
    b 4f
1:  mov x0, x20
    b 3f
2:  neg x0, x0
3:  mov x1, x0
    mov x0, x19
    bl Lmanaged_file_error
4:  ldr x21, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    ret

hos_entry _vx_read_blob
    stp x29, x30, [sp, #-208]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    mov x19, x0                      // path
    mov x1, #0x1000000               // O_RDONLY | O_CLOEXEC
    bl Lmanaged_file_open
    tbnz x0, #63, Lmanaged_open_failed
    mov x20, x0                      // fd
    mov x21, #0                      // buffer
    mov x22, #8192                   // capacity
    mov x23, #0                      // used
    // A regular file size is only a hint. Reserve a byte for detecting
    // growth, then use the same short-read loop for files and streams.
    add x1, sp, #64
    hos_sys 339                      // Darwin stat64, 144 bytes
    b.cs 1f
    ldrh w9, [sp, #68]               // st_mode
    and w9, w9, #0xf000
    cmp w9, #0x8000
    b.ne 1f
    ldr x9, [sp, #160]               // st_size
    cmp x9, #0
    b.le 1f
    adds x22, x9, #1
    b.vs Lmanaged_too_large
    adds x10, x22, #17
    b.vs Lmanaged_too_large
1:  mov x0, x22
    bl _vx_new
    mov x21, x0
Lmanaged_read_again:
    mov x0, x20
    add x1, x21, x23
    sub x9, x22, x23
    mov x2, #0x7fffffff
    cmp x9, x2
    csel x2, x9, x2, lo
    hos_sys 3
    b.cc 1f
    cmp x0, #4
    b.eq Lmanaged_read_again
    b Lmanaged_read_failed
1:  cbz x0, Lmanaged_read_complete
    add x23, x23, x0
    cmp x23, x22
    b.lo Lmanaged_read_again
    adds x22, x22, x22
    b.vs Lmanaged_too_large
    adds x9, x22, #17
    b.vs Lmanaged_too_large
    sub x0, x21, #16                // Keep the managed header and terminator.
    mov x1, x9                      // capacity + 17, checked above
    bl _realloc
    cbz x0, Lvx_failure
    add x21, x0, #16
    b Lmanaged_read_again
Lmanaged_read_complete:
    mov x0, x20
    hos_sys 6
    // Transfer the allocation directly, exposing only the bytes read.
    stur x23, [x21, #-8]
    strb wzr, [x21, x23]
    mov x0, x21
    adrp x1, Lmanaged_empty@PAGE
    add x1, x1, Lmanaged_empty@PAGEOFF
    b Lmanaged_read_return
Lmanaged_too_large:
    mov x0, #27                      // EFBIG
Lmanaged_read_failed:
    mov x24, x0
    mov x0, x20
    hos_sys 6
    cbz x21, 1f
    mov x0, x21
    bl _vx_release
1:
    mov x1, x24
    b Lmanaged_read_error
Lmanaged_open_failed:
    neg x1, x0
Lmanaged_read_error:
    mov x0, x19
    bl Lmanaged_file_error
Lmanaged_read_return:
    ldp x23, x24, [sp, #48]
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #208
    ret

// Match the hosted path + Darwin error diagnostic. Preserve the 1024-byte
// bound and let the normal UTF-8 check catch a truncated multibyte path.
Lmanaged_file_error:
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    str x0, [sp, #16]
    mov x0, x1
    bl _strerror
    sub sp, sp, #1040
    ldr x9, [x29, #16]
    stp x9, x0, [sp]                 // Darwin variadic arguments
    add x0, sp, #16
    mov x1, #1024
    adrp x2, Lmanaged_file_fmt@PAGE
    add x2, x2, Lmanaged_file_fmt@PAGEOFF
    bl _snprintf
    cmp w0, #0
    b.le 1f
    mov w9, #1023
    cmp w0, w9
    csel w1, w0, w9, lo
    add x0, sp, #16
    bl _vx_blob_to_text
    ldur x9, [x1, #-8]
    cbnz x9, 1f
    mov x1, x0
    adrp x0, Lmanaged_empty@PAGE
    add x0, x0, Lmanaged_empty@PAGEOFF
    b 2f
1:  adrp x0, Lmanaged_empty@PAGE
    add x0, x0, Lmanaged_empty@PAGEOFF
    bl _vx_failure_result
2:  mov sp, x29
    ldp x29, x30, [sp], #32
    ret
.const
Lmanaged_file_fmt:
    .asciz "%s: %s"
.text
