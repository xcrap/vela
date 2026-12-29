// Private service adapters. The common slice and descriptor guards are
// identical to the ones used for the other hosted socket operations.
entry vx_ext_socketSend
    slice
    mov x3, #0x4000                 // MSG_NOSIGNAL even for fd 1 or 2
    mov x4, #0
    mov x5, #0
    invoke 206

// MSG_TRUNC returns the original datagram size even with a short buffer.
// The Vela caller commits the peer before reporting the truncation.
entry vx_ext_socketReceive
    slice
    span x5, x6, 28
    sub sp, sp, #16
    mov w9, #28
    str w9, [sp]
    mov x3, #32
    mov x4, x5
    mov x5, sp
    mov x8, #207
    svc #0
    add sp, sp, #16
    ret

// Only integer-valued SO_RCVBUF and SO_RCVLOWAT options are accepted.
entry vx_ext_socketThreshold
    nonnegative_int x0
    cmp x1, #8
    b.eq 1f
    cmp x1, #18
    b.ne .Linvalid
1:  nonnegative_int x2
    sub sp, sp, #16
    str w2, [sp]
    mov x2, x1
    mov x1, #1
    mov x3, sp
    mov x4, #4
    mov x8, #208
    svc #0
    add sp, sp, #16
    ret

// Only programs with reachable worker creation use this list. Its links
// are private, beyond the service's 40-byte loan. Previous points to the
// incoming link (either the head or another owner's next field).
.bss
.p2align 3
.Lsocket_owners:
    .skip 8
.Lsocket_worker:
    .skip 8

entry vx_socket_track
    adrp x9, .Lsocket_owners
    add x9, x9, :lo12:.Lsocket_owners
    ldr x10, [x9]
    stp x9, x10, [x0, #40]
    str x0, [x9]
    cbz x10, 1f
    add x11, x0, #48
    str x11, [x10, #40]
1:  ret

entry vx_socket_forget
    ldp x9, x10, [x0, #40]
    str x10, [x9]
    cbz x10, 1f
    str x9, [x10, #40]
1:  ret

entry vx_net_worker_id
    adrp x9, .Lsocket_worker
    ldr x0, [x9, :lo12:.Lsocket_worker]
    cbz x0, 1f
    invoke 172
1:  ret

entry vx_ext_workerCount
    adrp x9, .Lsocket_owners
    ldr x9, [x9, :lo12:.Lsocket_owners]
    mov x0, #0
1:  cbz x9, 3f
    ldr w10, [x9, #36]
    cbz w10, 2f
    add x0, x0, #1
2:  ldr x9, [x9, #48]
    b 1b
3:  ret

// After clone, retain only the handler's Socket. A sibling's copy of
// a channel, connection or listener must never extend its lifetime.
entry vx_ext_workerTake
    mov x10, x0
    adrp x11, .Lsocket_owners
    add x11, x11, :lo12:.Lsocket_owners
    ldr x12, [x11]
    str x10, [x11]
1:  cbz x12, 3f
    cmp x12, x10
    b.eq 2f
    ldrb w9, [x12, #4]
    cbz w9, 2f
    cmp w9, #5
    b.eq 2f
    ldr w0, [x12]
    mov x8, #57
    svc #0
2:  ldr x12, [x12, #48]
    b 1b
3:  stp x11, xzr, [x10, #40]
    mov x0, #1
    adrp x9, .Lsocket_worker
    str x0, [x9, :lo12:.Lsocket_worker]
    ret

entry vx_ext_workerPoll
    cbz x0, .Linvalid
    nonnegative_int x0
    span x1, x2, 4
    mov x2, #1                      // WNOHANG
    mov x3, #0
    invoke 260

// Reap an exited child first. Only send SIGKILL when wait4 confirmed a
// live child of this process. No allocation, even on a fatal error path.
entry vx_ext_workerStop
    cbz x0, .Linvalid
    nonnegative_int x0
    mov x9, x0
    mov x2, #1
1:  mov x0, x9
    mov x1, #0
    mov x3, #0
    mov x8, #260
    svc #0
    cmn x0, #4
    b.eq 1b
    cbnz x0, 2f
    mov x0, x9
    mov x1, #9
    mov x8, #129
    svc #0
    mov x2, #0
    b 1b
2:  ret

// Normal return, fail and runtime checks all reach this entry. On an
// abrupt signal the kernel's parent-death signal covers live children.
entry exit
    mov x19, x0
    adrp x20, .Lsocket_owners
    ldr x20, [x20, :lo12:.Lsocket_owners]
1:  cbz x20, 3f
    ldr w0, [x20, #36]
    cbz w0, 2f
    bl vx_ext_workerStop
2:  ldr x20, [x20, #48]
    b 1b
3:  mov x0, x19
    b vx_host_exit
