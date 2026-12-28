// Linux AArch64 argument, text file and line output adapters. All input
// strings are borrowed. File contents and arguments go through the same
// NUL-free UTF-8 conversion as bytesText before becoming managed strings.

entry _vx_arg
    adrp x9, .Linitial_stack
    ldr x9, [x9, :lo12:.Linitial_stack]
    ldr x10, [x9], #8
    cmp x0, x10
    b.hs .Lfile_empty
    ldr x0, [x9, x0, lsl #3]
    mov x1, #0
1:  ldrb w9, [x0, x1]
    cbz w9, 2f
    add x1, x1, #1
    b 1b
2:  cbz x1, .Lfile_empty
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    bl _vx_blob_to_text
    ldp x29, x30, [sp], #16
    ldur x9, [x1, #-8]
    cbnz x9, .Lfile_bad_argument
    ret
.Lfile_empty:
    adrp x0, .Lempty
    add x0, x0, :lo12:.Lempty
    ret
.Lfile_bad_argument:
    adrp x0, .Lfile_argument
    add x0, x0, :lo12:.Lfile_argument
    b _vx_fail

// x0 = fd, x1 = borrowed bytes, x2 = count. Linux can report a partial
// write even for blocking descriptors. Return zero or a negative errno.
.section .text.file_write_all,"ax",@progbits
.p2align 2
.Lfile_write_all:
    mov x9, x0
    mov x10, x2
    mov x8, #64
1:  cbz x10, 4f
    mov x0, x9
    mov x2, #0x7fffffff
    cmp x10, x2
    csel x2, x10, x2, lo
    svc #0
    cmn x0, #4                     // EINTR
    b.eq 1b
    tbnz x0, #63, 3f
    cbz x0, 2f
    add x1, x1, x0
    sub x10, x10, x0
    b 1b
2:  mov x0, #-5                    // no progress: EIO
3:  ret
4:  mov x0, #0
    ret

entry _puts
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    mov x1, x0
    ldur x2, [x1, #-8]
    mov x0, #1
    bl .Lfile_write_all
    ldp x29, x30, [sp], #16
    cbnz x0, 1f
    mov x0, #1
    adrp x1, .Lfile_lf
    add x1, x1, :lo12:.Lfile_lf
    mov x2, #1
    b .Lfile_write_all
1:  ret

entry _vx_write_file
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    str x21, [sp, #32]
    mov x19, x0                     // path
    mov x20, x1                     // borrowed contents
1:  mov x0, #-100                   // AT_FDCWD
    mov x1, x19
    mov x2, #0x241                  // O_WRONLY | O_CREAT | O_TRUNC
    movk x2, #8, lsl #16            // O_CLOEXEC
    mov x3, #438                    // 0666, filtered by umask
    mov x8, #56                     // openat
    svc #0
    cmn x0, #4
    b.eq 1b
    tbnz x0, #63, 3f
    mov x21, x0
    mov x1, x20
    ldur x2, [x1, #-8]
    bl .Lfile_write_all
    mov x20, x0
    mov x0, x21
    mov x8, #57                     // close exactly once
    svc #0
    cbz x20, 2f
    mov x0, x20
2:  cbnz x0, 3f
    adrp x0, .Lempty
    add x0, x0, :lo12:.Lempty
    mov x1, x0
    b 4f
3:  mov x1, x0
    mov x0, x19
    bl .Lfile_error
4:  ldr x21, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    ret

entry _vx_read_file
    stp x29, x30, [sp, #-192]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    mov x19, x0
1:  mov x0, #-100
    mov x1, x19
    mov x2, #0x80000                // O_RDONLY | O_CLOEXEC
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq 1b
    tbnz x0, #63, .Lfile_open_failed
    mov x20, x0                     // fd
    mov x21, #0                     // unowned until allocation succeeds
    mov x22, #8192                  // capacity
    mov x23, #0                     // actual length
    // sizeof(struct stat) = 128. Use the regular file's size as a hint
    // and reserve one extra byte to detect growth without doubling at EOF.
    add x1, sp, #64
    mov x8, #80                     // fstat
    svc #0
    cbnz x0, 2f
    ldr w9, [sp, #80]               // st_mode
    and w9, w9, #0xf000
    cmp w9, #0x8000
    b.ne 2f
    ldr x9, [sp, #112]              // st_size
    cmp x9, #0
    b.le 2f
    adds x22, x9, #1
    b.vs .Lfile_too_large
    adds x10, x22, #17
    b.vs .Lfile_too_large
2:  mov x0, x22
    bl _malloc
    cbz x0, .Laborted
    mov x21, x0
.Lfile_read_again:
    mov x0, x20
    add x1, x21, x23
    sub x9, x22, x23
    mov x2, #0x7fffffff
    cmp x9, x2
    csel x2, x9, x2, lo
    mov x8, #63
    svc #0
    cmn x0, #4
    b.eq .Lfile_read_again
    tbnz x0, #63, .Lfile_read_failed
    cbz x0, .Lfile_finish_read
    add x23, x23, x0
    cmp x23, x22
    b.lo .Lfile_read_again
    // Non-seekable files and files that grew since fstat are ordinary
    // inputs. Grow only after consuming every byte of the current extent.
    adds x22, x22, x22
    b.vs .Lfile_too_large
    adds x9, x22, #17
    b.vs .Lfile_too_large
    mov x0, x22
    bl _malloc
    cbz x0, .Laborted
    mov x24, x0
    mov x1, x21
    mov x2, x23
    bl _memcpy
    mov x0, x21
    bl _free
    mov x21, x24
    b .Lfile_read_again
.Lfile_finish_read:
    mov x0, x20
    mov x8, #57
    svc #0
    mov x0, x21
    mov x1, x23
    bl _vx_blob_to_text
    mov x19, x0
    mov x20, x1
    mov x0, x21
    bl _free
    mov x0, x19
    mov x1, x20
    b .Lfile_read_return
.Lfile_too_large:
    mov x0, #-27                    // EFBIG
.Lfile_read_failed:
    mov x24, x0
    mov x0, x20
    mov x8, #57
    svc #0
    mov x0, x21
    bl _free
    mov x0, x24
.Lfile_open_failed:
    mov x1, x0
    mov x0, x19
    bl .Lfile_error
.Lfile_read_return:
    ldp x23, x24, [sp, #48]
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #192
    ret

// Build a result with an owned error string. Avoid libc strerror and
// preserve the full UTF-8 path even when it contains multibyte characters.
.section .text.file_error,"ax",@progbits
.p2align 2
.Lfile_error:
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    mov x19, x0
    neg x1, x1
    adrp x20, .Lfile_errors
    add x20, x20, :lo12:.Lfile_errors
1:  ldr w9, [x20]
    add x20, x20, #4
    cbz w9, 2f
    cmp x1, x9
    b.eq 2f
    add x20, x20, #32
    b 1b
2:  mov x9, #0
3:  ldrb w10, [x20, x9]
    cbz w10, 4f
    add x9, x9, #1
    b 3b
4:  ldur x21, [x19, #-8]
    add x0, x21, x9
    bl _vx_new
    mov x22, x0
    mov x1, x19
    mov x2, x21
    bl _memcpy
    add x0, x22, x21
    mov x1, x20
    ldur x2, [x22, #-8]
    sub x2, x2, x21
    bl _memcpy
    mov x1, x22
    adrp x0, .Lempty
    add x0, x0, :lo12:.Lempty
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    ret

.section .rodata.files,"a",@progbits
.p2align 3
    .quad 0, .Lfile_argument_end - .Lfile_argument
.Lfile_argument:
    .ascii "argument is not UTF-8"
.Lfile_argument_end:
    .byte 0
.Lfile_lf:
    .byte 10
.p2align 2
.Lfile_errors:
    .word 2
    .ascii ": No such file or directory"
    .zero 32 - (. - .Lfile_errors - 4)
    .word 13
1:  .ascii ": Permission denied"
    .zero 32 - (. - 1b)
    .word 20
1:  .ascii ": Not a directory"
    .zero 32 - (. - 1b)
    .word 21
1:  .ascii ": Is a directory"
    .zero 32 - (. - 1b)
    .word 24
1:  .ascii ": Too many open files"
    .zero 32 - (. - 1b)
    .word 27
1:  .ascii ": File too large"
    .zero 32 - (. - 1b)
    .word 28
1:  .ascii ": No space left on device"
    .zero 32 - (. - 1b)
    .word 30
1:  .ascii ": Read-only file system"
    .zero 32 - (. - 1b)
    .word 36
1:  .ascii ": File name too long"
    .zero 32 - (. - 1b)
    .word 0
    .asciz ": Input/output error"

// Decimal conversion and line output have no dependency on printf.
entry _vx_print_u64
    stp x19, x30, [sp, #-16]!
    bl _vx_text
    mov x19, x0
    bl _puts
    mov x0, x19
    ldp x19, x30, [sp], #16
    b _vx_release
