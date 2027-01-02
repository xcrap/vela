// The bootstrap runtime keeps live values in x1..x17 across a Linux svc.
// Preserve them across the call to libSystem, including the allocator's
// table cursor in x16. The translated call site saves its own link register.
.text
.p2align 2
.globl _vela_darwin_syscall
.private_extern _vela_darwin_syscall
_vela_darwin_syscall:
    stp x29, x30, [sp, #-160]!
    mov x29, sp
    stp x1, x2, [sp, #16]
    stp x3, x4, [sp, #32]
    stp x5, x6, [sp, #48]
    stp x7, x8, [sp, #64]
    stp x9, x10, [sp, #80]
    stp x11, x12, [sp, #96]
    stp x13, x14, [sp, #112]
    stp x15, x16, [sp, #128]
    str x17, [sp, #144]

    cmp x8, #35
    b.eq Labi_unlink
    cmp x8, #56
    b.eq Labi_open
    cmp x8, #57
    b.eq Labi_close
    cmp x8, #63
    b.eq Labi_read
    cmp x8, #64
    b.eq Labi_write
    cmp x8, #79
    b.eq Labi_statat
    cmp x8, #80
    b.eq Labi_stat
    cmp x8, #93
    b.eq Labi_exit
    cmp x8, #215
    b.eq Labi_unmap
    cmp x8, #222
    b.eq Labi_map
    cmp x8, #512
    b.eq Labi_line
.ifdef VELA_HOSTED
    mov x6, x8
    bl _vela_darwin_service
.else
    mov x0, #-38                    // ENOSYS
.endif
    b Labi_done

Labi_exit:
.ifdef VELA_GPU
    str x0, [sp, #-16]!
    bl _vela_gpu_exit               // _exit skips every atexit handler
    ldr x0, [sp], #16
.endif
    bl __exit
    brk #0
Labi_close:
    bl _close
    b Labi_int
Labi_read:
    bl _read
    b Labi_long
Labi_write:
    bl _write
    b Labi_long
Labi_unmap:
.ifdef VELA_GPU
    // A Metal buffer may still wrap these pages.
    stp x0, x1, [sp, #-16]!
    bl _vela_gpu_unmap
    ldp x0, x1, [sp], #16
.endif
    bl _munmap
    b Labi_int

// Number 512 is not a Linux call. assembly.vel uses it for print: write the
// x2 bytes of text at x1 and a line feed to the descriptor in x0. One writev
// sends both, so lines up to PIPE_BUF from several processes never mix.
// Return zero once everything is written, or a negative errno.
Labi_line:
    sub sp, sp, #48
    adrp x9, Labi_lf@PAGE
    add x9, x9, Labi_lf@PAGEOFF
    mov x10, #1
    stp x1, x2, [sp]
    stp x9, x10, [sp, #16]
    str x0, [sp, #32]
1:  ldr x0, [sp, #32]
    mov x1, sp
    mov w2, #2
    bl _writev
    cmp x0, #0
    b.le 2f
    ldp x1, x2, [sp]
    add x1, x1, x0
    subs x2, x2, x0                 // a borrow means the line feed is out
    stp x1, x2, [sp]
    b.hs 1b
    mov x0, #0
    b Labi_done
2:  b.eq Labi_error
3:  bl _vela_darwin_errno
    cmn x0, #4
    b.eq 1b
    cmn x0, #11
    b.ne Labi_done
    // A nonblocking pipe or terminal is full. Wait for room, as a blocking
    // one does, and write again. The eight bytes at sp + 40 are one pollfd.
    ldr w9, [sp, #32]
    mov w10, #4                     // POLLOUT
    stp w9, w10, [sp, #40]
    add x0, sp, #40
    mov w1, #1
    mov w2, #-1
    bl _poll
    tbnz w0, #31, 3b
    b 1b

// Only anonymous private read/write allocations are used by arena.s.
Labi_map:
    cbnz x0, Labi_invalid
    cmp x2, #3
    b.ne Labi_invalid
    cmp x3, #34
    b.ne Labi_invalid
    cmn x4, #1
    b.ne Labi_invalid
    cbnz x5, Labi_invalid
    mov x3, #0x1002                 // MAP_ANON | MAP_PRIVATE
    bl _mmap
    cmn x0, #1                      // MAP_FAILED
    b.eq Labi_error
    b Labi_done

// Linux AT_FDCWD is -100, Darwin AT_FDCWD is -2.
Labi_unlink:
.ifdef VELA_HOSTED
    cbz x2, Labi_unlink_file
    cmp x2, #512
    b.ne Labi_invalid
    mov x2, #128                    // Darwin AT_REMOVEDIR
Labi_unlink_file:
.else
    cbnz x2, Labi_invalid
.endif
    cmn x0, #100
    b.ne 1f
    mov x0, #-2
1:  bl _unlinkat
    b Labi_int

// io.s walks one path component at a time. Only hosted readFile may
// follow links. Keep O_NOFOLLOW for the loader, outputs and FIFO writes.
Labi_open:
    cmn x0, #100
    b.ne 1f
    mov x0, #-2
1:  mov w9, #0x1000000              // O_CLOEXEC
.ifdef VELA_HOSTED
    cmp x2, #0x80, lsl #12          // hosted readFile
    b.eq Labi_open_plain
.endif
    orr w9, w9, #0x100              // O_NOFOLLOW
    cmp x2, #0x28c, lsl #12         // path walk
    b.eq Labi_open_dir
.ifdef VELA_HOSTED
    cmp x2, #0x8c, lsl #12          // directory enumeration
    b.eq Labi_open_dir
.endif
    subs x10, x2, #0x88, lsl #12
    b.eq Labi_open_plain            // bootstrap input
    cmp x10, #0x900
    b.eq Labi_open_source
.ifdef VELA_HOSTED
    cmp x10, #0x901                // update an existing regular file
    b.ne Labi_check_fifo
    orr w9, w9, #1                  // O_WRONLY
    b Labi_open_source
Labi_check_fifo:
    cmp x10, #0x101
    b.eq Labi_open_fifo
.endif
    cmp x10, #0xc1
    b.ne Labi_invalid
    cmp x3, #384                    // exclusive creation, mode 0600
    b.ne Labi_invalid
    add w2, w9, #0xa01              // O_WRONLY | O_CREAT | O_EXCL
    // Apple arm64 passes variadic arguments on the stack, including
    // openat's optional mode. The shared epilogue restores sp from x29.
    str x3, [sp, #-16]!
    bl _openat
    b Labi_int
Labi_open_source:
    orr w9, w9, #0x20000            // O_NOCTTY
    orr w9, w9, #4                  // O_NONBLOCK
    b Labi_open_plain
.ifdef VELA_HOSTED
Labi_open_fifo:
    orr w9, w9, #0x20000            // O_NOCTTY
    orr w9, w9, #1                  // O_WRONLY
    b Labi_open_plain
.endif
Labi_open_dir:
    orr w9, w9, #0x100000           // O_DIRECTORY
Labi_open_plain:
    mov w2, w9
    bl _openat
    b Labi_int

// Darwin arm64 struct stat is 144 bytes. Expose just st_dev, st_ino and
// st_mode as three words in the layout used by files.s and services.vel.
// A lookup by name also gets st_size, at the same offset as on Linux.
Labi_statat:
    cmp x3, #256
    b.ne Labi_invalid
    cmn x0, #100
    b.ne 1f
    mov x0, #-2
1:  sub sp, sp, #160
    str x2, [sp, #144]
    mov x2, sp
    mov w3, #32                     // AT_SYMLINK_NOFOLLOW
    bl _fstatat
    tbnz w0, #31, Labi_error
    ldr x9, [sp, #144]
    ldr x10, [sp, #96]
    str x10, [x9, #48]
    ldp x10, x11, [sp, #48]        // mtime in Linux struct stat layout
    stp x10, x11, [x9, #88]
    b Labi_stat_done
Labi_stat:
    sub sp, sp, #160
    str x1, [sp, #144]
    mov x1, sp
    bl _fstat
Labi_stat_done:
    tbnz w0, #31, Labi_error
    ldr x9, [sp, #144]
    ldrsw x10, [sp]
    ldr x11, [sp, #8]
    ldrh w12, [sp, #4]
    stp x10, x11, [x9]
    str x12, [x9, #16]
    mov x0, #0
    b Labi_done

Labi_invalid:
    mov x0, #-22
    b Labi_done
Labi_int:
    sxtw x0, w0
Labi_long:
    tbz x0, #63, Labi_done
Labi_error:
    bl _vela_darwin_errno
Labi_done:
    mov sp, x29
    ldr x17, [sp, #144]
    ldp x15, x16, [sp, #128]
    ldp x13, x14, [sp, #112]
    ldp x11, x12, [sp, #96]
    ldp x9, x10, [sp, #80]
    ldp x7, x8, [sp, #64]
    ldp x5, x6, [sp, #48]
    ldp x3, x4, [sp, #32]
    ldp x1, x2, [sp, #16]
    ldp x29, x30, [sp], #160
    ret

// Convert the errno values handled by the file and socket services.
// Unknown failures are EIO. Only ENOENT may enable import fallback.
.const
Labi_lf:
    .ascii "\n"
Labi_errors:
    .byte   5,  5,  2,  5,  4,  5,  5,  5,  5,  9
    .byte  10,  5,  5, 13,  5,  5,  5, 17,  5,  5
    .byte  20, 21, 22,  5, 24,  5,  5, 27, 28,  5
    .byte  30,  5, 32,  5,  5, 11,  5,  5,  5,  5
    .byte  90,  5,  5,  5,  5,  5,  5,  5,  5,  5
    .byte   5,  5,  5,  5,104,105,  5,107,  5,  5
    .byte 110,111, 40, 36,  5,  5, 39
.text
.p2align 2
.globl _vela_darwin_errno
.private_extern _vela_darwin_errno
_vela_darwin_errno:
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    bl ___error
    ldr w9, [x0]
    mov x0, #-5
    cmp w9, #67
    b.hs 1f
    adrp x10, Labi_errors@PAGE
    add x10, x10, Labi_errors@PAGEOFF
    ldrb w9, [x10, x9]
    neg x0, x9
1:  ldp x29, x30, [sp], #16
    ret
