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

// _vela_darwin_syscall has preserved the runtime's live x1..x17 and
// passes the internal service number in x6. Use libSystem's public ABI.
// Directory iteration is synchronous and drains one descriptor at a time.
// Retain the DIR between batches so buffered entries are never skipped.
.zerofill __DATA,__bss,Lservice_dir,16,3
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

Lservice_names:
    mov w19, w0                     // original fd
    mov x20, x1                     // output cursor
    mov x21, x2                     // bytes remaining
    adrp x22, Lservice_dir@PAGE
    add x22, x22, Lservice_dir@PAGEOFF
    ldr x9, [x22]
    cbz x9, Lservice_new_dir
    ldr w9, [x22, #8]
    cmp w9, w19
    b.ne Lservice_invalid
    b Lservice_batch
Lservice_new_dir:
    bl _dup
    tbnz w0, #31, Lservice_error
    mov w23, w0                     // fdopendir owns the copy on success
    bl _fdopendir
    cbz x0, Lservice_dir_failed
    str x0, [x22]
    str w19, [x22, #8]
Lservice_batch:
    mov x23, #0                     // bytes returned by this call
    bl ___error
    mov x24, x0
Lservice_next:
    // Reserve room for the 19-byte header, all of d_name and padding.
    cmp x21, #1050
    b.lo Lservice_full
    str wzr, [x24]
    ldr x0, [x22]
    bl _readdir
    cbz x0, Lservice_dir_end

    // Darwin arm64 dirent has d_namlen at 18 and d_name[1024] at 21.
    // The consumer wants Linux dirent64 with the terminated name at 19.
    ldrh w9, [x0, #18]
    cmp w9, #1024
    b.hs Lservice_bad_name
    add x10, x0, #21
    ldrb w11, [x10, x9]
    cbnz w11, Lservice_bad_name
    add x11, x9, #27                // align(19 + name length + 1, 8)
    and x11, x11, #-8
    stp xzr, xzr, [x20]
    strh w11, [x20, #16]
    strb wzr, [x20, #18]
    add x12, x20, #19
    add x20, x20, x11
    add x23, x23, x11
    sub x21, x21, x11
    cbz x9, Lservice_pad
Lservice_copy:
    ldrb w13, [x10], #1
    strb w13, [x12], #1
    subs x9, x9, #1
    b.ne Lservice_copy
Lservice_pad:
    strb wzr, [x12], #1
    cmp x12, x20
    b.lo Lservice_pad
    b Lservice_next

Lservice_dir_failed:
    bl _vela_darwin_errno
    mov x19, x0
    mov w0, w23
    bl _close
    mov x0, x19
    b Lservice_done
Lservice_full:
    mov x19, #-22
    cbz x23, Lservice_close_dir
Lservice_return_batch:
    mov x0, x23
    b Lservice_done
Lservice_dir_end:
    ldr w9, [x24]
    cbnz w9, Lservice_dir_error
    cbnz x23, Lservice_return_batch
    mov x19, #0
    b Lservice_close_dir
Lservice_dir_error:
    bl _vela_darwin_errno
    mov x19, x0
    b Lservice_close_dir
Lservice_bad_name:
    mov x19, #-5                    // malformed dirent
Lservice_close_dir:
    ldr x0, [x22]
    stp xzr, xzr, [x22]
    bl _closedir
    mov x0, x19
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
