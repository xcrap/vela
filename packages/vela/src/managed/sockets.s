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
