// Reuse the checked Darwin descriptor API with the common hosted runtime.
// The remaining internal service calls go through the libSystem adapter.
.text
.macro nonnegative_int value
    hos_uint \value
.endm
.macro host_path value
    hos_path \value
.endm
.macro span base, length, minimum
    hos_span \base, \length, \minimum
.endm
.macro slice
    hos_slice
.endm
.macro invoke number
    mov x8, #\number
    b _vela_darwin_syscall
.endm

// No child-side runtime after fork, including in an AppKit process.
// posix_spawn receives the exact path, argument list and environment.
.Slaunch:
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    mov x5, x2
    mov x4, x1
    mov x3, #0
    mov x2, #0
    mov x1, x0
    add x0, sp, #16
    bl _posix_spawn
    mov x1, #0
    cbnz w0, Lspawn_error
    ldr w0, [sp, #16]
    ldp x29, x30, [sp], #32
    ret
Lspawn_error:
    uxtw x0, w0
    neg x0, x0
    ldp x29, x30, [sp], #32
    ret

// _vela_darwin_syscall has preserved the runtime's live x1..x17 and
// passes the internal service number in x6. Use libSystem's public ABI.
.text
.p2align 2
.globl _vela_darwin_service
.private_extern _vela_darwin_service
_vela_darwin_service:
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    cmp x6, #34
    b.eq Lservice_mkdir
    cmp x6, #68
    b.eq Lservice_pwrite
    cmp x6, #61
    b.eq Lservice_names
    cmp x6, #95
    b.eq Lservice_waitid
    cmp x6, #129
    b.eq Lservice_kill
    cmp x6, #206
    b.eq Lservice_send
    cmp x6, #207
    b.eq Lservice_recv
    cmp x6, #208
    b.eq Lservice_option
    cmp x6, #260
    b.eq Lservice_waitpid
    mov x0, #-38                    // ENOSYS
    b Lservice_done

Lservice_mkdir:
    cmn x0, #100
    b.ne 1f
    mov x0, #-2                     // AT_FDCWD
1:  bl _mkdirat
    b Lservice_int
Lservice_pwrite:
    bl _pwrite
    b Lservice_long

// List a whole directory in one call, so that no DIR outlives it and the
// next directory cannot see what is left of this one. fdopendir takes over
// a copy, which shares its position with the caller's descriptor. Bit 62 of
// the result says that nothing follows. If the entries do not fit, rewind
// and return ERANGE for the caller to repeat with a larger buffer.
//
// A Darwin dirent has d_namlen at 18, d_type at 20 and d_name at 21. The
// consumer wants Linux dirent64, with d_reclen at 16, d_type at 18 and the
// terminated name at 19.
Lservice_names:
    mov w19, w0
    mov x23, x1                     // first entry
    add x21, x1, x2                 // end of the buffer
Lservice_list:
    mov w0, w19
    bl _dup
    tbnz w0, #31, Lservice_error
    mov w24, w0
    bl _fdopendir
    cbz x0, Lservice_dir_failed
    mov x22, x0
    mov x20, x23                    // output cursor
    bl ___error
    mov x24, x0
Lservice_next:
    str wzr, [x24]
    mov x0, x22
    bl _readdir
    cbz x0, Lservice_dir_end
    ldrh w9, [x0, #18]
    cmp w9, #1024
    b.hs Lservice_bad_name
    add x10, x0, #21
    ldrb w11, [x10, x9]
    cbnz w11, Lservice_bad_name
    add x11, x9, #27                // align(19 + name length + 1, 8)
    and x11, x11, #-8
    sub x12, x21, x20
    cmp x11, x12
    b.hi Lservice_small
    stp xzr, xzr, [x20]
    strh w11, [x20, #16]
    ldrb w12, [x0, #20]             // DT values match Linux, zero is unknown
    strb w12, [x20, #18]
    add x12, x20, #19
    add x20, x20, x11
    add x9, x9, #1                  // include the NUL
Lservice_words:
    subs x9, x9, #8
    b.lo Lservice_tail
    ldr x13, [x10], #8
    str x13, [x12], #8
    b Lservice_words
Lservice_tail:
    adds x9, x9, #8
    b.eq Lservice_next
Lservice_copy:
    ldrb w13, [x10], #1
    strb w13, [x12], #1
    subs x9, x9, #1
    b.ne Lservice_copy
    b Lservice_next

Lservice_dir_failed:
    bl _vela_darwin_errno
    mov x19, x0
    mov w0, w24
    bl _close
    mov x0, x19
    b Lservice_done
Lservice_dir_end:
    ldr w9, [x24]
    cbnz w9, Lservice_dir_error
    sub x20, x20, x23
    orr x20, x20, #0x4000000000000000
    b Lservice_close_dir
Lservice_dir_error:
    bl _vela_darwin_errno
    mov x20, x0
    b Lservice_close_dir
Lservice_bad_name:
    mov x20, #-5                    // malformed dirent
    b Lservice_close_dir
Lservice_small:
    mov x20, #-34                   // ERANGE
Lservice_close_dir:
    mov x0, x22
    bl _closedir
    cmn x20, #34
    b.eq Lservice_rewind
    cmn x20, #4                     // EINTR
    b.eq Lservice_rewind
    mov x0, x20
    b Lservice_done
Lservice_rewind:
    mov w0, w19
    mov x1, #0
    mov w2, #0                      // SEEK_SET
    bl _lseek
    tbnz x0, #63, Lservice_error
    cmn x20, #4
    b.eq Lservice_list
    mov x0, x20
    b Lservice_done

// The reactor observes an exit without consuming the wait status. A
// pending child leaves si_pid zero. Darwin puts that field at offset 12.
Lservice_waitid:
    cmp x0, #1                      // P_PID
    b.ne Lservice_invalid
    cmp x1, #0
    b.le Lservice_invalid
    mov x9, #5
    movk x9, #0x100, lsl #16
    cmp x3, x9
    b.ne Lservice_invalid
    mov x19, x2
    sub sp, sp, #128
    stp xzr, xzr, [sp]
    mov x2, sp
    mov w3, #0x25                   // WEXITED | WNOHANG | WNOWAIT
    bl _waitid
    tbnz w0, #31, Lservice_error
    ldr w9, [sp, #12]
    str w9, [x19, #16]
    mov x0, #0
    b Lservice_done
Lservice_waitpid:
    cmp x0, #0
    b.le Lservice_invalid
    cmp x2, #1                      // zero or WNOHANG
    b.hi Lservice_invalid
    cbnz x3, Lservice_invalid
    bl _waitpid
    b Lservice_int
Lservice_kill:
    cmp x0, #0
    b.le Lservice_invalid
    cmp x1, #9                      // SIGKILL
    b.ne Lservice_invalid
    bl _kill
    b Lservice_int

Lservice_option:
    cmp x1, #1
    b.ne Lservice_invalid
    cmp x4, #4
    b.ne Lservice_invalid
    mov w1, #0xffff                 // SOL_SOCKET
    cmp x2, #8
    b.eq 1f
    cmp x2, #18
    b.ne Lservice_invalid
    mov w2, #0x1004                 // SO_RCVLOWAT
    b 2f
1:  mov w2, #0x1002                 // SO_RCVBUF
2:  bl _setsockopt
    b Lservice_int
Lservice_send:
    cmp x3, #0x4000
    b.ne Lservice_invalid
    cbnz x4, Lservice_invalid
    cbnz x5, Lservice_invalid
    mov w3, #0x80000                // MSG_NOSIGNAL
    bl _send
    b Lservice_long
Lservice_recv:
    cmp x3, #66
    b.ne Lservice_datagram
    cbnz x4, Lservice_invalid
    cbnz x5, Lservice_invalid
    mov w3, #0x82                   // MSG_PEEK | MSG_DONTWAIT
    bl _recv
    b Lservice_long
Lservice_datagram:
    cmp x3, #32
    b.ne Lservice_invalid
    cbz x4, Lservice_invalid
    cbz x5, Lservice_invalid
    ldr w9, [x5]
    cmp w9, #28
    b.ne Lservice_invalid
    mov x19, x4                     // output peer
    mov x20, x2                     // payload capacity
    // msghdr (48 bytes), one iovec (16), sockaddr_storage (128).
    sub sp, sp, #192
    add x9, sp, #64
    mov x10, #128
    stp x9, x10, [sp]               // msg_name, msg_namelen
    add x9, sp, #48
    mov x10, #1
    stp x9, x10, [sp, #16]          // msg_iov, msg_iovlen
    stp xzr, xzr, [sp, #32]         // control, controllen, flags
    stp x1, x2, [sp, #48]
    mov x1, sp
    mov w2, #0
    bl _recvmsg
    tbnz x0, #63, Lservice_error
    stp xzr, xzr, [x19]
    str xzr, [x19, #16]
    str wzr, [x19, #24]
    ldr w9, [sp, #8]
    cmp w9, #16
    b.lo Lservice_bad_peer
    ldrb w10, [sp, #65]
    cmp w10, #2                     // AF_INET
    b.eq Lservice_peer
    cmp w10, #30                    // Darwin AF_INET6
    b.ne Lservice_bad_peer
    cmp w9, #28
    b.lo Lservice_bad_peer
    ldr x11, [sp, #80]
    ldr w12, [sp, #88]
    str x11, [x19, #16]
    str w12, [x19, #24]
    mov w10, #10                    // Linux AF_INET6
Lservice_peer:
    ldp x11, x12, [sp, #64]
    stp x11, x12, [x19]
    strh w10, [x19]                 // replace sa_len and sa_family
    // Darwin reports truncation in msg_flags. Signal one byte beyond
    // capacity so the caller rejects the entire truncated datagram.
    ldr w9, [sp, #44]
    tbz w9, #4, Lservice_done       // MSG_TRUNC
    add x0, x20, #1
    b Lservice_done
Lservice_bad_peer:
    mov x0, #-97                    // EAFNOSUPPORT
    b Lservice_done

Lservice_invalid:
    mov x0, #-22
    b Lservice_done
Lservice_int:
    sxtw x0, w0
Lservice_long:
    tbz x0, #63, Lservice_done
Lservice_error:
    bl _vela_darwin_errno
Lservice_done:
    mov sp, x29
    ldp x23, x24, [sp, #48]
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #64
    ret

// x0 = word/string vector, x1 and x2 = items. The checked growth path
// keeps the second item rooted on the managed stack while the first push
// can collect. A full or one-slot buffer uses ordinary push semantics.
.text
.p2align 2
vc_push_pair:
    ldp x9, x10, [x0]
    cmp x9, x10
    b.hi vc_trap
    sub x11, x10, x9
    cmp x11, #2
    b.lo Lpush_pair_grow
    ldr x12, [x0, #16]
    add x12, x12, x9, lsl #3
    stp x1, x2, [x12]
    add x9, x9, #2
    str x9, [x0]
    ret
Lpush_pair_grow:
    stp x0, x2, [sp, #-32]!
    str x30, [sp, #16]
    bl vc_push
    ldr x30, [sp, #16]
    ldp x0, x1, [sp], #32
    b vc_push

// readBlob and readFile. x0 = path, x2 = 1 for a Blob and 0 for text.
// Read a regular file straight into its final storage, sized by fstat.
// Always ask for one byte more than the expected rest. A short count that
// ends exactly at the expected size then proves the end of the file, so an
// unchanged file needs open, fstat, read and close. A file that shrank
// reads on to a zero count, and one that grew moves to a larger buffer.
// Streams and empty files start in the shared 16 MiB area, like files.s.
// /dev/stdin may share an offset with its parent, so never use pread.
//
// x19 path, x20 fd, x21 buffer, x22 bytes read, x23 capacity without the
// spare byte, x24 Blob flag, x25 regular file, x26 private buffer.
Lread_file:
    stp x19, x20, [sp, #-80]!
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x30, xzr, [sp, #64]         // the collector scans this whole frame
    mov x19, x0
    mov x24, x2
    // Copy the path to the stack with a terminator and refuse a NUL.
    ldur x2, [x19, #-8]
    mov x0, #-36                    // ENAMETOOLONG
    cmp x2, #4096
    b.hs Lread_error
    sub sp, sp, #1, lsl #12
    mov x9, #0
1:  cmp x9, x2
    b.eq 2f
    ldrb w10, [x19, x9]
    strb w10, [sp, x9]
    add x9, x9, #1
    cbnz w10, 1b
    add sp, sp, #1, lsl #12
    mov x0, #-22                    // EINVAL
    b Lread_error
2:  strb wzr, [sp, x9]
3:  mov x0, sp
    mov w1, #0x1000000              // O_RDONLY | O_CLOEXEC, follow links
    mov x2, #0
    hos_sys 5
    b.cc 4f
    cmp x0, #4                      // EINTR
    b.eq 3b
    add sp, sp, #1, lsl #12
    bl Lhos_error
    b Lread_error
4:  add sp, sp, #1, lsl #12
    mov x20, x0
    mov x22, #0
    mov x25, #0
    mov x26, #0
    adrp x21, .Ksource@PAGE
    add x21, x21, .Ksource@PAGEOFF
    adrp x23, .Kinput_limit@PAGE
    ldr x23, [x23, .Kinput_limit@PAGEOFF]
    sub sp, sp, #144
    mov x1, sp
    hos_sys 339                     // fstat64
    ldrh w9, [sp, #4]               // st_mode
    ldr x10, [sp, #96]              // st_size
    add sp, sp, #144
    b.cs Lread_more
    and w9, w9, #0xf000
    cmp w9, #0x8000                 // S_IFREG
    b.ne Lread_more
    mov x25, #1
    cbz x10, Lread_more
    mov x23, x10
    bl Lread_storage
Lread_more:
    mov x0, x20
    add x1, x21, x22
    sub x2, x23, x22
    add x2, x2, #1
    hos_sys 3
    b.cs Lread_failed
    cbz x0, Lread_end
    add x22, x22, x0
    cmp x22, x23
    b.lo Lread_more
    b.hi Lread_grow
    cbz x25, Lread_more             // only a regular file ends this way
Lread_end:
    // The data is complete, so a close error has nothing to add.
    mov x0, x20
    hos_sys 6
    cbz x22, Lread_empty
    cbz x26, Lread_shared
    // Shorten the buffer if the file did. Bytes past the end were never
    // read and stay invisible behind the new length.
    stur x22, [x21, #-8]
    strb wzr, [x21, x22]
    mov x0, x21
    cbnz x24, Lread_success
    bl .Vowned_text
    b Lread_done
Lread_empty:
    bl vc_empty
Lread_success:
    bl vc_success
    b Lread_done
Lread_shared:
    cbnz x24, Lread_copy
    // A temporary read-only view lets vc_as_text validate and copy once.
    stp x22, x21, [sp, #-16]!
    add x0, sp, #8
    orr x0, x0, #0x8000000000000000
    bl vc_as_text
    add sp, sp, #16
    b Lread_done
Lread_copy:
    mov x1, x21
    mov x2, x22
    bl .Kstring
    b Lread_success

// The spare byte is part of the data. Keep it and continue from the same
// descriptor in a buffer with room for more, up to 1 GiB.
Lread_grow:
    mov x9, #0x40000000
    cmp x23, x9
    b.hs Lread_large
    lsl x23, x23, #2
    mov x10, #0x200000
    cmp x23, x10
    csel x23, x23, x10, hi
    cmp x23, x9
    csel x23, x23, x9, lo
    str x21, [sp, #72]              // keep the old data reachable
    bl Lread_storage
    mov x0, x21
    ldr x1, [sp, #72]
    mov x2, x22
    bl .Kcopy
    b Lread_more

// Replace x21 with x23 private bytes plus a spare one. The caller has
// filled every byte that becomes visible, so skip the initial clearing.
Lread_storage:
    stp x30, xzr, [sp, #-16]!
    mov x0, x23
    mov x26, #1
    cmp x0, #1, lsl #12
    b.hs 1f
    bl vc_bytes
    b 2f
1:  mov x9, #0x40000000
    cmp x0, x9
    b.hi Lread_oversize
    // The allocator saves and scans every register. Clear what earlier calls
    // left here, such as a cursor into the last validated text.
    .irp r, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17
    mov x\r, #0
    .endr
    bl .Atry_bytes_v1
    cbz x0, Lread_memory
2:  mov x21, x0
    ldr x30, [sp], #16
    ret
Lread_oversize:
    add sp, sp, #16
Lread_large:
    mov x0, #-27                    // EFBIG
    b Lread_abort
Lread_memory:
    add sp, sp, #16
    mov x0, #-12                    // ENOMEM
    b Lread_abort
Lread_failed:
    cmp x0, #4
    b.eq Lread_more
    bl Lhos_error
Lread_abort:
    mov x23, x0
    mov x0, x20
    hos_sys 6
    mov x0, x23
Lread_error:
    mov x1, x0
    mov x0, x19
    bl .Freport
Lread_done:
    ldr x30, [sp, #64]
    ldp x25, x26, [sp, #48]
    ldp x23, x24, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #80
    ret

// writeFile and writeBlob(x0 path, x1 contents) -> Result. One open empties a
// regular file and has no effect on the contents of anything else, which is
// then refused or, for a pipe, written to. A named pipe without a reader
// refuses a nonblocking open, and the shared path in files.s waits for one.
Lwrite_file:
    stp x19, x20, [sp, #-48]!
    stp x21, x22, [sp, #16]
    stp x23, x30, [sp, #32]
    mov x19, x0
    mov x21, x1
    ldur x2, [x19, #-8]
    mov x0, #-36                    // ENAMETOOLONG
    cmp x2, #4096
    b.hs Lwrite_error
    mov x0, #-22                    // EINVAL
    cbz x2, Lwrite_error
    sub sp, sp, #1, lsl #12
    mov x9, #0
1:  cmp x9, x2
    b.eq 2f
    ldrb w10, [x19, x9]
    strb w10, [sp, x9]
    add x9, x9, #1
    cbnz w10, 1b
    add sp, sp, #1, lsl #12
    mov x0, #-22                    // EINVAL
    b Lwrite_error
2:  strb wzr, [sp, x9]
3:  mov x0, sp
    mov w1, #0x705                  // WRONLY | NONBLOCK | NOFOLLOW | CREAT | TRUNC
    movk w1, #0x100, lsl #16        // CLOEXEC
    mov x2, #384                    // 0600
    hos_sys 5
    b.cc 4f
    cmp x0, #4                      // EINTR
    b.eq 3b
    add sp, sp, #1, lsl #12
    cmp x0, #6                      // ENXIO: a pipe nobody reads yet
    b.eq Lwrite_wait
    bl Lhos_error
    b Lwrite_error
4:  add sp, sp, #1, lsl #12
    mov x20, x0
    sub sp, sp, #144
    mov x1, sp
    hos_sys 339                     // fstat64
    ldrh w9, [sp, #4]               // st_mode
    add sp, sp, #144
    b.cs Lwrite_failed
    and w9, w9, #0xf000
    cmp w9, #0x8000                 // S_IFREG
    b.eq Lwrite_start
    // A pipe that already has a reader. Wait for room from here on.
    cmp w9, #0x1000                 // S_IFIFO
    mov x0, #22
    b.ne Lwrite_failed
    mov x0, x20
    mov x1, #4                      // F_SETFL
    mov x2, #0
    hos_sys 92                      // fcntl
    b.cs Lwrite_failed
Lwrite_start:
    mov x22, #0
    ldur x23, [x21, #-8]
Lwrite_more:
    subs x2, x23, x22
    b.eq Lwrite_end
    mov x0, x20
    add x1, x21, x22
    hos_sys 4
    b.cs 6f
    add x22, x22, x0
    cbnz x0, Lwrite_more
    mov x0, #5                      // EIO
    b Lwrite_failed
6:  cmp x0, #4
    b.eq Lwrite_more
Lwrite_failed:
    bl Lhos_error
    mov x23, x0
    mov x0, x20
    hos_sys 6
    mov x0, x23
Lwrite_error:
    mov x1, x0
    mov x0, x19
    bl .Freport
Lwrite_done:
    ldp x23, x30, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #48
    ret
Lwrite_end:
    mov x0, x20
    hos_sys 6
    b.cs 7f
    bl vc_empty
    bl vc_success
    b Lwrite_done
7:  bl Lhos_error                   // a delayed write error
    b Lwrite_error
Lwrite_wait:
    mov x0, x19
    mov x1, x21
    ldp x23, x30, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #48
    b Lwrite_shared

// Add bytes for a loop whose whole range the optimizer has proven readable.
// x0 = seed, x1 = count of at least 16, x2 = first address at any alignment.
// Widen pairs of bytes to 16, 32 and then 64 bits. Four vectors reach at most
// 2040 per 16-bit lane, so no lane can overflow. The 64-bit totals wrap like
// the loop. The shared scalar loop adds the last 0 to 15 bytes from x1 and x2.
Lsum_bytes:
    movi v16.2d, #0
    movi v17.2d, #0
    subs x1, x1, #128
    b.lo 2f
1:  ldp q0, q1, [x2]
    ldp q2, q3, [x2, #32]
    ldp q4, q5, [x2, #64]
    ldp q6, q7, [x2, #96]
    add x2, x2, #128
    uaddlp v0.8h, v0.16b
    uaddlp v4.8h, v4.16b
    uadalp v0.8h, v1.16b
    uadalp v4.8h, v5.16b
    uadalp v0.8h, v2.16b
    uadalp v4.8h, v6.16b
    uadalp v0.8h, v3.16b
    uadalp v4.8h, v7.16b
    uaddlp v0.4s, v0.8h
    uaddlp v4.4s, v4.8h
    uadalp v16.2d, v0.4s
    uadalp v17.2d, v4.4s
    subs x1, x1, #128
    b.hs 1b
2:  add x1, x1, #128
    subs x1, x1, #16
    b.lo 4f
3:  ldr q0, [x2], #16
    uaddlp v0.8h, v0.16b
    uaddlp v0.4s, v0.8h
    uadalp v16.2d, v0.4s
    subs x1, x1, #16
    b.hs 3b
4:  add x1, x1, #16
    add v16.2d, v16.2d, v17.2d
    addp d0, v16.2d
    fmov x3, d0
    add x0, x0, x3
    b .Ksum_bytes_tail
