// Extra hosted Linux AArch64 primitives. The common descriptor adapters,
// validation macros and EINVAL return are supplied by freestanding.s.
// argv belongs to the hosted runtime's arg() builtin. There is no
// freestanding process-start stack, so this adapter reports no argument.
entry _vx_ext_osArg
    mov x0, #0
    ret

// Only integer-valued options accepted here. No kernel option can treat
// the four borrowed bytes as a pointer to an additional user buffer.
entry _vx_ext_osSetOption
    nonnegative_int x0
    cmp x4, #4
    b.ne .Linvalid
    cmn x3, x4
    b.cs .Linvalid
    cmp x1, #6                       // IPPROTO_TCP
    b.ne 3f
    cmp x2, #1                       // TCP_NODELAY
    b.ne .Linvalid
    b 2f
3:  cmp x1, #41                      // IPPROTO_IPV6
    b.ne 1f
    cmp x2, #26                      // IPV6_V6ONLY
    b.ne .Linvalid
    b 2f
1:  cmp x1, #1                       // SOL_SOCKET
    b.ne .Linvalid
    cmp x2, #2                       // SO_REUSEADDR
    b.ne .Linvalid
2:  invoke 208

entry _vx_ext_osDatagramPair
    span x0, x1, 8
    mov x3, x0
    mov x0, #1                       // AF_UNIX
    mov x1, #2050                    // SOCK_DGRAM | SOCK_NONBLOCK
    orr x1, x1, #524288              // SOCK_CLOEXEC
    mov x2, #0
    invoke 199

entry _vx_ext_osPollMany
    cmp x2, #4096
    b.hi .Linvalid
    cmn x0, x1
    b.cs .Linvalid
    cmp x1, x2, lsl #3
    b.lo .Linvalid
    span x3, x4, 16
    mov x1, x2
    mov x2, x3
    mov x3, #0
    mov x4, #0
    invoke 73                         // ppoll

entry _vx_ext_osLocal
    mov x8, #204
    b .Lhost_name
entry _vx_ext_osPeer
    mov x8, #205
.Lhost_name:
    nonnegative_int x0
    span x1, x2, 16
    cmp x2, #16
    b.eq 1f
    cmp x2, #28
    b.ne .Linvalid
1:  sub sp, sp, #48
    stp x1, x2, [sp, #32]
    str w2, [sp, #44]
    mov x1, sp
    add x2, sp, #40
    svc #0
    cbnz x0, 4f
    ldr x9, [sp, #32]
    ldp w10, w11, [sp, #40]
    cmp w10, w11
    b.hi 3f
    ldrh w11, [sp]
    cmp w10, #16
    b.ne 2f
    cmp w11, #2
    b.eq 5f
    b 3f
2:  cmp w10, #28
    b.ne 3f
    cmp w11, #10
    b.ne 3f
    ldr x10, [sp, #16]
    ldr w11, [sp, #24]
    str x10, [x9, #16]
    str w11, [x9, #24]
5:  ldp x10, x11, [sp]
    stp x10, x11, [x9]
    b 4f
3:  mov x0, #-97                     // EAFNOSUPPORT
4:  add sp, sp, #48
    ret

// Check the complete Vela string. The kernel stops at the first NUL.
.macro host_path value
    cbz \value, .Linvalid
    ldur x9, [\value, #-8]
    cbz x9, .Linvalid
    cmp x9, #4096
    b.hs .Lhost_long_path
    mov x10, #0
1:  ldrb w11, [\value, x10]
    cbz w11, .Linvalid
    add x10, x10, #1
    cmp x10, x9
    b.lo 1b
    ldrb w11, [\value, x9]
    cbnz w11, .Linvalid
.endm
.Lhost_long_path:
    mov x0, #-36
    ret

// NOFOLLOW protects the final path component. NONBLOCK avoids waiting on
// FIFOs. Truncation happens only after fstat verifies the open descriptor.
entry _vx_ext_osOpen
    host_path x0
    cmp x1, #4                       // input stream: follow links, any type
    b.ne 6f
    mov x1, x0
    mov x0, #-100                    // AT_FDCWD
    mov x2, #0x80000                 // CLOEXEC
    mov x3, #0
    invoke 56                        // openat
6:  cmp x1, #5                       // input file: follow links, never wait
    b.ne 7f
    mov x9, #0
    mov x1, x0
    mov x0, #-100                    // AT_FDCWD
    mov x2, #0x800
    movk x2, #8, lsl #16             // NONBLOCK | CLOEXEC
    b 1f
7:  cmp x1, #3
    b.hi .Linvalid
    mov x9, x1
    mov x1, x0
    mov x0, #-100                    // AT_FDCWD
    mov x2, #0x8800
    movk x2, #8, lsl #16             // NONBLOCK | NOFOLLOW | CLOEXEC
    cbz x9, 1f
    add x2, x2, #65                  // WRONLY | CREAT
    cmp x9, #2
    b.ne 2f
    orr x2, x2, #1024                // APPEND
    b 1f
2:  cmp x9, #3
    b.ne 1f
    orr x2, x2, #128                 // EXCL
1:  mov x3, #384                     // 0600
    mov x8, #56                      // openat
    svc #0
    tbnz x0, #63, 5f
    mov x10, x0
    sub sp, sp, #128
    mov x1, sp
    mov x8, #80                      // fstat
    svc #0
    ldr w11, [sp, #16]
    add sp, sp, #128
    cbnz x0, 4f
    and w11, w11, #0xf000
    cmp w11, #0x8000
    mov x0, #-22
    b.ne 4f
    cmp x9, #1
    b.ne 3f
    mov x0, x10
    mov x1, #0
    mov x8, #46                      // ftruncate
    svc #0
    cbnz x0, 4f
3:  mov x0, x10
    ret
4:  mov x9, x0
    mov x0, x10
    mov x8, #57
    svc #0
    mov x0, x9
5:  ret

entry _vx_ext_osFileRead
    nonnegative_int x0
    tbnz x1, #63, .Linvalid
    cmn x2, x3
    b.cs .Linvalid
    cmp x4, x3
    b.hi .Linvalid
    mov x3, x1
    mov x1, x2
    mov x2, x4
    invoke 67                         // pread64

entry _vx_ext_osFileWrite
    slice
    invoke 64

// Linux arm64 stat is 128 bytes. Emit the same eight words on both hosts.
entry _vx_ext_osFileInfo
    nonnegative_int x0
    span x1, x2, 64
    mov x9, x1
    sub sp, sp, #128
    mov x1, sp
    mov x8, #80
    svc #0
    cbnz x0, 1f
    ldr x10, [sp, #48]
    ldr x11, [sp, #88]
    stp x10, x11, [x9]
    ldr w10, [sp, #16]
    ldr x11, [sp]
    stp x10, x11, [x9, #16]
    ldr x10, [sp, #8]
    ldr x11, [sp, #96]
    stp x10, x11, [x9, #32]
    ldp x10, x11, [sp, #104]
    stp x10, x11, [x9, #48]
1:  add sp, sp, #128
    ret

entry _vx_ext_osRename
    host_path x0
    host_path x1
    mov x3, x1
    mov x1, x0
    mov x0, #-100
    mov x2, #-100
    invoke 38                         // renameat

entry _vx_ext_osUnlink
    host_path x0
    mov x1, x0
    mov x0, #-100
    mov x2, #0
    invoke 35                         // unlinkat

// Only an aligned pending flag is touched in signal context. The caller
// that starts the listener saves and restores both previous actions.
.bss
.p2align 3
.Lhost_drain:
    .skip 72                         // flag, installed, two kernel sigactions

entry _vx_ext_osDraining
    adrp x9, .Lhost_drain
    add x9, x9, :lo12:.Lhost_drain
    ldar w0, [x9]
    ret
.Lhost_stop:
    adrp x9, .Lhost_drain
    add x9, x9, :lo12:.Lhost_drain
    mov w10, #1
    stlr w10, [x9]
    ret

entry _vx_ext_osDrain
    cmp x0, #1
    b.hi .Linvalid
    adrp x9, .Lhost_drain
    add x9, x9, :lo12:.Lhost_drain
    ldr w10, [x9, #4]
    mov x11, #0
    mov x3, #8                       // kernel sigset_t size
    mov x8, #134                     // rt_sigaction
    cbz x0, 2f
    cbnz w10, 4f
    stlr wzr, [x9]
    adrp x10, .Lhost_stop
    add x10, x10, :lo12:.Lhost_stop
    stp x10, xzr, [sp, #-32]!
    stp xzr, xzr, [sp, #16]
    mov x0, #2
    mov x1, sp
    add x2, x9, #8
    svc #0
    cbnz x0, 1f
    mov x0, #15
    add x2, x9, #40
    svc #0
    add sp, sp, #32
    mov x11, x0
    cbnz x11, 3f
    mov w10, #1
    str w10, [x9, #4]
    ret
1:  add sp, sp, #32
    ret
2:  cbz w10, 4f
    mov x0, #15
    add x1, x9, #40
    mov x2, #0
    svc #0
    cbnz x0, 5f
3:  mov x0, #2
    add x1, x9, #8
    mov x2, #0
    svc #0
    cbnz x0, 5f
    str wzr, [x9, #4]
    stlr wzr, [x9]
4:  mov x0, x11
5:  ret
