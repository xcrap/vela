// Darwin ARM64 implementation of the hosted descriptor API. The Vela-facing
// layout is the same as on Linux. Only this boundary uses Darwin sockaddr,
// errno and socket flag values. All descriptors and counts are checked
// before narrowing. A borrowed buffer is never retained past return.
.text
.macro hos_entry symbol
    .p2align 2
    .globl \symbol
\symbol:
.endm

.macro hos_sys number
    mov x16, #\number
    svc #0x80
.endm

.macro hos_invoke number
    hos_sys \number
    b.cs Lhos_error
    ret
.endm

.macro hos_uint value
    lsr x9, \value, #31
    cbnz x9, Lhos_invalid
.endm

.macro hos_span base, length, minimum
    cmp \length, #\minimum
    b.lo Lhos_invalid
    cmn \base, \length
    b.cs Lhos_invalid
.endm

// Convert Darwin error values to Linux errno, especially would-block,
// connect-in-progress and pending socket errors. Unknown errors are EIO.
.const
Lhos_errors:
    .byte   0,  1,  2,  3,  4,  5,  6,  7,  8,  9
    .byte  10, 35, 12, 13, 14, 15, 16, 17, 18, 19
    .byte  20, 21, 22, 23, 24, 25, 26, 27, 28, 29
    .byte  30, 31, 32, 33, 34, 11,115,114, 88, 89
    .byte  90, 91, 92, 93, 94, 95, 96, 97, 98, 99
    .byte 100,101,102,103,104,105,106,107,108,109
    .byte 110,111, 40, 36,112,113, 39, 11, 87,122
    .byte 116, 66,  5,  5,  5,  5,  5, 37, 38, 22
    .byte  13, 13,  5,  5, 75,  8,  8,  8,  8,125
    .byte  43, 42, 84, 61, 74, 72, 61, 67, 63, 60
    .byte  71, 62, 95,  1,131,130, 11,  1

Lhos_signals:
    .byte 0,1,2,3,4,5,6,10,8,9,30,11,31,13,14,15
    .byte 0,20,19,17,18,21,22,16,24,25,26,27,28,23,0,12

.text
.macro hos_errno value
    cmp \value, #107
    b.hi 8f
    adrp x11, Lhos_errors@PAGE
    add x11, x11, Lhos_errors@PAGEOFF
    ldrb w12, [x11, \value]
    b 9f
8:  mov w12, #5
9:
.endm

Lhos_error:
    hos_errno x0
    neg x0, x12
    ret
Lhos_invalid:
    mov x0, #-22
    ret

// Platform startup retains the process argument vector. Refuse missing
// or oversized values without copying a partial prefix.
hos_entry _vx_ext_osArg
    cmn x1, x2
    b.cs Lhos_invalid
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    str x2, [sp, #32]
    bl __NSGetArgc
    ldr w9, [x0]
    ldr x10, [sp, #16]
    cmp x10, x9
    b.hs 4f
    bl __NSGetArgv
    ldp x10, x1, [sp, #16]
    ldr x2, [sp, #32]
    ldr x9, [x0]
    ldr x9, [x9, x10, lsl #3]
    mov x0, #0
1:  ldrb w10, [x9, x0]
    cbz w10, 2f
    cmp x0, x2
    b.hs 4f
    add x0, x0, #1
    b 1b
2:  cbz x0, 4f
    mov x11, #0
3:  ldrb w10, [x9, x11]
    strb w10, [x1, x11]
    add x11, x11, #1
    cmp x11, x0
    b.lo 3b
    b 5f
4:  mov x0, #0
5:  ldp x29, x30, [sp], #48
    ret

hos_entry _vx_ext_osExit
    and x0, x0, #255
    hos_sys 1
    brk #0

.macro hos_slice
    hos_uint x0
    cmn x1, x2
    b.cs Lhos_invalid
    subs x2, x2, x3
    b.lo Lhos_invalid
    cmp x4, x2
    b.hi Lhos_invalid
    add x1, x1, x3
    mov x2, x4
.endm

hos_entry _vx_ext_osRead
    hos_slice
    hos_invoke 3

hos_entry _vx_ext_osWrite
    hos_slice
    cmp x0, #1
    b.eq 1f
    cmp x0, #2
    b.eq 1f
    mov x3, #0x80000                 // MSG_NOSIGNAL
    mov x4, #0
    mov x5, #0
    hos_invoke 133
1:  hos_invoke 4

hos_entry _vx_ext_osClose
    hos_uint x0
    hos_invoke 6

// Darwin socket and accept do not take SOCK_NONBLOCK or SOCK_CLOEXEC.
// Configure each new descriptor before publishing it. On failure close it.
Lhos_configure:
    stp x0, x1, [sp, #-16]!
    tbz x1, #19, 1f
    mov x1, #2                       // F_SETFD
    mov x2, #1                       // FD_CLOEXEC
    hos_sys 92
    b.cs 3f
1:  ldp x0, x1, [sp]
    tbz x1, #11, 2f
    mov x1, #4                       // F_SETFL
    mov x2, #4                       // O_NONBLOCK
    hos_sys 92
    b.cs 3f
2:  ldr x0, [sp], #16
    ret
3:  str x0, [sp, #8]
    ldr x0, [sp]
    hos_sys 6
    ldr x0, [sp, #8]
    add sp, sp, #16
    b Lhos_error

hos_entry _vx_ext_osSocket
    cmp x0, #2
    b.eq 1f
    cmp x0, #10
    b.ne Lhos_invalid
    mov x0, #30                      // AF_INET6
1:  mov x9, #2048
    orr x9, x9, #524288
    and x10, x1, x9
    bic x1, x1, x9
    cmp x1, #1
    b.ne 2f
    cbz x2, 3f
    cmp x2, #6
    b.ne Lhos_invalid
    b 3f
2:  cmp x1, #2
    b.ne Lhos_invalid
    cbz x2, 3f
    cmp x2, #17
    b.ne Lhos_invalid
3:  str x10, [sp, #-16]!
    hos_sys 97
    ldr x1, [sp], #16
    b.cs Lhos_error
    b Lhos_configure

hos_entry _vx_ext_osAccept
    hos_uint x0
    mov x9, #2048
    orr x9, x9, #524288
    bics xzr, x1, x9
    b.ne Lhos_invalid
    str x1, [sp, #-16]!
    mov x1, #0
    mov x2, #0
    hos_sys 30
    ldr x1, [sp], #16
    b.cs Lhos_error
    b Lhos_configure

hos_entry _vx_ext_osDatagramPair
    mov x2, #2                       // SOCK_DGRAM
    b Lhos_pair
hos_entry _vx_ext_osSocketPair
    mov x2, #1                       // SOCK_STREAM
Lhos_pair:
    hos_span x0, x1, 8
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    str x0, [sp, #16]
    str x2, [sp, #32]
    mov x0, #1                       // AF_UNIX
    mov x1, x2
    mov x2, #0
    add x3, sp, #24
    hos_sys 135
    b.cs 4f
    ldr x9, [sp, #32]
    cmp x9, #2
    b.ne 6f
    // Darwin's default 4 KiB datagram queue loses even short bursts.
    // Ask for room in each direction and keep the defaults on failure.
    mov w9, #65536
    str w9, [sp, #32]
    ldr w0, [sp, #24]
    bl Lhos_pair_buffer
    ldr w0, [sp, #28]
    bl Lhos_pair_buffer
6:
    ldr w0, [sp, #24]
    mov x1, #2048
    orr x1, x1, #524288
    bl Lhos_configure
    tbnz x0, #63, 1f
    ldr w0, [sp, #28]
    mov x1, #2048
    orr x1, x1, #524288
    bl Lhos_configure
    tbnz x0, #63, 2f
    ldp x9, x10, [sp, #16]
    str x10, [x9]
    mov x0, #0
    b 3f
1:  str x0, [sp, #16]
    ldr w0, [sp, #28]
    b 5f
2:  str x0, [sp, #16]
    ldr w0, [sp, #24]
5:  hos_sys 6
    ldr x0, [sp, #16]
3:  ldp x29, x30, [sp], #48
    ret
4:  ldp x29, x30, [sp], #48
    b Lhos_error

Lhos_pair_buffer:
    mov x1, #0xffff                  // SOL_SOCKET
    mov x2, #0x1002                  // SO_RCVBUF
    add x3, sp, #32
    mov x4, #4
    hos_sys 105
    ret

hos_entry _vx_ext_osShutdown
    hos_uint x0
    cmp x1, #2
    b.hi Lhos_invalid
    hos_invoke 134

hos_entry _vx_ext_osListen
    hos_uint x0
    hos_uint x1
    hos_invoke 106

// Linux uses a 16-bit address family. Darwin uses an 8-bit length and
// 8-bit family. Keep a copy on the stack, preserving the caller's bytes.
hos_entry _vx_ext_osBind
    mov x16, #104
    b Lhos_address

hos_entry _vx_ext_osConnect
    mov x16, #98
Lhos_address:
    hos_uint x0
    hos_span x1, x2, 16
    ldrh w9, [x1]
    cmp w9, #2
    b.ne 1f
    cmp x2, #16
    b.ne Lhos_invalid
    sub sp, sp, #32
    mov w9, #0x0210
    b 2f
1:  cmp w9, #10
    b.ne Lhos_invalid
    cmp x2, #28
    b.ne Lhos_invalid
    sub sp, sp, #32
    ldr x10, [x1, #16]
    ldr w11, [x1, #24]
    str x10, [sp, #16]
    str w11, [sp, #24]
    mov w9, #0x1e1c
2:  ldp x10, x11, [x1]
    stp x10, x11, [sp]
    strh w9, [sp]
    mov x1, sp
    svc #0x80
    add sp, sp, #32
    b.cs Lhos_error
    ret

hos_entry _vx_ext_osSendTo
    hos_uint x0
    cmn x1, x2
    b.cs Lhos_invalid
    cmp x3, x2
    b.hi Lhos_invalid
    hos_span x4, x5, 16
    ldrh w9, [x4]
    cmp x5, #16
    b.ne 1f
    cmp w9, #2
    b.ne Lhos_invalid
    sub sp, sp, #32
    mov w9, #0x0210
    b 2f
1:  cmp x5, #28
    b.ne Lhos_invalid
    cmp w9, #10
    b.ne Lhos_invalid
    sub sp, sp, #32
    ldr x10, [x4, #16]
    ldr w11, [x4, #24]
    str x10, [sp, #16]
    str w11, [sp, #24]
    mov w9, #0x1e1c
2:  ldp x10, x11, [x4]
    stp x10, x11, [sp]
    strh w9, [sp]
    mov x4, sp
    mov x2, x3
    mov x3, #0x80000
    hos_sys 133
    add sp, sp, #32
    b.cs Lhos_error
    ret

hos_entry _vx_ext_osRecvFrom
    hos_uint x0
    cmn x1, x2
    b.cs Lhos_invalid
    hos_span x3, x4, 16
    cmp x4, #16
    b.eq 1f
    cmp x4, #28
    b.ne Lhos_invalid
1:  sub sp, sp, #48
    stp x3, x4, [sp, #32]
    str w4, [sp, #44]
    mov x3, #0
    mov x4, sp
    add x5, sp, #40
    hos_sys 29
    b Lhos_return_address

hos_entry _vx_ext_osPeer
    mov x16, #31
    b Lhos_name
hos_entry _vx_ext_osLocal
    mov x16, #32
Lhos_name:
    hos_uint x0
    hos_span x1, x2, 16
    cmp x2, #16
    b.eq 1f
    cmp x2, #28
    b.ne Lhos_invalid
1:  sub sp, sp, #48
    stp x1, x2, [sp, #32]
    str w2, [sp, #44]
    mov x1, sp
    add x2, sp, #40
    svc #0x80
Lhos_return_address:
    b.cs 3f
    ldr x9, [sp, #32]
    ldp w10, w11, [sp, #40]
    cmp w10, w11
    b.hi 2f
    ldrh w11, [sp]
    cmp w10, #16
    b.ne 1f
    cmp w11, #0x210
    b.ne 2f
    mov w10, #2
    b 4f
1:  cmp w10, #28
    b.ne 2f
    mov w10, #0x1e1c
    cmp w10, w11
    b.ne 2f
    ldr x10, [sp, #16]
    ldr w11, [sp, #24]
    str x10, [x9, #16]
    str w11, [x9, #24]
    mov w10, #10
4:  strh w10, [sp]
    ldp x10, x11, [sp]
    stp x10, x11, [x9]
    add sp, sp, #48
    ret
2:  mov x0, #-97                     // EAFNOSUPPORT
    add sp, sp, #48
    ret
3:  add sp, sp, #48
    b Lhos_error

hos_entry _vx_ext_osSetOption
    hos_uint x0
    cmp x4, #4
    b.ne Lhos_invalid
    cmn x3, x4
    b.cs Lhos_invalid
    cmp x1, #6                       // IPPROTO_TCP
    b.ne 3f
    cmp x2, #1                       // TCP_NODELAY
    b.ne Lhos_invalid
    hos_invoke 105
3:  cmp x1, #41                      // IPPROTO_IPV6
    b.ne 1f
    cmp x2, #26                      // IPV6_V6ONLY
    b.ne Lhos_invalid
    mov x2, #27
    hos_invoke 105
1:  cmp x1, #1
    b.ne Lhos_invalid
    cmp x2, #2
    b.ne Lhos_invalid
    mov x1, #0xffff                  // SOL_SOCKET
    mov x2, #4                       // SO_REUSEADDR
    hos_invoke 105

hos_entry _vx_ext_osError
    hos_uint x0
    hos_span x1, x2, 8
    str x1, [sp, #-16]!
    mov x3, x1
    add x4, x1, #4
    mov w9, #4
    str w9, [x4]
    mov x1, #0xffff
    mov x2, #0x1007                  // SO_ERROR
    hos_sys 118
    ldr x9, [sp], #16
    b.cs Lhos_error
    ldr w10, [x9]
    hos_errno x10
    str w12, [x9]
    ret

// Darwin's pollfd layout and POLLIN/POLLPRI/POLLOUT/ERR/HUP/NVAL
// bits agree with Linux. Round positive fractions up to one millisecond.
hos_entry _vx_ext_osPoll
    mov x4, x3
    mov x3, x2
    mov x2, #1
    b Lhos_poll
hos_entry _vx_ext_osPollMany
Lhos_poll:
    cmp x2, #4096
    b.hi Lhos_invalid
    cmn x0, x1
    b.cs Lhos_invalid
    cmp x1, x2, lsl #3
    b.lo Lhos_invalid
    hos_span x3, x4, 16
    ldp x5, x6, [x3]
    mov x9, #0xca00
    movk x9, #0x3b9a, lsl #16        // 1,000,000,000
    cmp x6, x9
    b.hs Lhos_invalid
    mov x9, #0x4240
    movk x9, #0xf, lsl #16           // 1,000,000
    add x6, x6, x9
    sub x6, x6, #1
    udiv x6, x6, x9
    hos_uint x5
    mov x9, #1000
    madd x6, x5, x9, x6
    hos_uint x6
    mov x1, x2
    mov x2, x6
    adrp x9, Lhos_watch@PAGE
    ldr w10, [x9, Lhos_watch@PAGEOFF]
    cbnz w10, Lhos_poll_watched
    hos_invoke 230

// Darwin has no PR_SET_PDEATHSIG. A worker opting in to SIGKILL checks
// its parent between waits, including during long accept loops. This is
// cooperative at poll boundaries and cannot interrupt a CPU-only callback.
Lhos_poll_watched:
    stp x0, x1, [sp, #-32]!
    stp x2, x10, [sp, #16]
1:  hos_sys 39
    b.cs 4f
    ldp x2, x10, [sp, #16]
    cmp w0, w10
    b.ne 5f
    mov x9, #100
    cmp x2, x9
    csel x9, x2, x9, lo
    sub x2, x2, x9
    str x2, [sp, #16]
    mov x2, x9
    ldp x0, x1, [sp]
    hos_sys 230
    b.cs 4f
    cbnz x0, 3f
    ldr x9, [sp, #16]
    cbnz x9, 1b
3:  add sp, sp, #32
    ret
4:  add sp, sp, #32
    b Lhos_error
5:  hos_sys 20
    mov x1, #9
    mov x2, #1
    hos_sys 37
    mov x0, #137
    b _vx_ext_osExit

// Read the architectural virtual counter. Splitting whole seconds before
// multiplying avoids overflow, even on a machine with a 1 GHz timebase.
hos_entry _vx_ext_osTime
    hos_span x0, x1, 16
    mrs x9, cntfrq_el0
    cbz x9, Lhos_invalid
    isb
    mrs x10, cntvct_el0
    udiv x11, x10, x9
    msub x10, x11, x9, x10
    mov x12, #0xca00
    movk x12, #0x3b9a, lsl #16
    mul x10, x10, x12
    udiv x10, x10, x9
    stp x11, x10, [x0]
    mov x0, #0
    ret

hos_entry _vx_ext_osRealtime
    hos_span x0, x1, 16
    str x0, [sp, #-16]!
    mov x1, #0
    mov x2, #0
    hos_sys 116                      // gettimeofday
    ldr x9, [sp], #16
    b.cs Lhos_error
    ldr w10, [x9, #8]
    mov x11, #1000
    mul x10, x10, x11
    str x10, [x9, #8]
    ret

// getentropy supplies at most 256 bytes per call. Return a short count on
// an interrupted multi-block fill, just as a Linux getrandom caller expects.
hos_entry _vx_ext_osRandom
    cmn x0, x1
    b.cs Lhos_invalid
    cmp x2, #1
    b.hi Lhos_invalid
    stp x0, x1, [sp, #-32]!
    mov x9, #0
1:  ldp x0, x1, [sp]
    subs x1, x1, x9
    b.eq 2f
    add x0, x0, x9
    mov x10, #256
    cmp x1, x10
    csel x1, x1, x10, lo
    stp x9, x1, [sp, #16]
    hos_sys 500
    ldp x9, x10, [sp, #16]
    b.cs 3f
    add x9, x9, x10
    b 1b
2:  mov x0, x9
    add sp, sp, #32
    ret
3:  cbnz x9, 2b
    add sp, sp, #32
    b Lhos_error

.zerofill __DATA,__bss,Lhos_watch,4,2
.text
// Use Darwin's process entry point so malloc, thread and process state
// are reset in the child before executing hosted Vela.
hos_entry _vx_ext_osFork
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    bl _fork
    tbnz w0, #31, 2f
    uxtw x0, w0
    cbnz w0, 1f
    adrp x9, Lhos_watch@PAGE
    str wzr, [x9, Lhos_watch@PAGEOFF]
1:  ldp x29, x30, [sp], #16
    ret
2:  bl ___error
    ldr w0, [x0]
    ldp x29, x30, [sp], #16
    b Lhos_error

hos_entry _vx_ext_osWait
    cmn x0, #1
    b.eq 1f
    cbz x0, Lhos_invalid
    hos_uint x0
1:  hos_span x1, x2, 4
    mov x2, #0
    mov x3, #0
    hos_invoke 7

hos_entry _vx_ext_osPid
    hos_invoke 20

hos_entry _vx_ext_osParent
    hos_invoke 39

hos_entry _vx_ext_osKill
    cbz x0, Lhos_invalid
    hos_uint x0
    cmp x1, #31
    b.hi Lhos_invalid
    cbz x1, 1f
    adrp x9, Lhos_signals@PAGE
    add x9, x9, Lhos_signals@PAGEOFF
    ldrb w1, [x9, x1]
    cbz x1, Lhos_invalid
1:  mov x2, #1                      // POSIX kill
    hos_invoke 37

hos_entry _vx_ext_osParentSignal
    cmp x0, #1
    b.ne Lhos_invalid
    orr x9, x2, x3
    orr x9, x9, x4
    cbnz x9, Lhos_invalid
    mov x0, #0
    cbz x1, 1f
    cmp x1, #9
    b.ne Lhos_invalid
    hos_sys 39
    b.cs Lhos_error
1:  adrp x9, Lhos_watch@PAGE
    str w0, [x9, Lhos_watch@PAGEOFF]
    mov x0, #0
    ret

// Vela strings have a byte length at -8 and a trailing zero. Validate the
// complete path before entering the kernel to avoid truncating at a NUL.
.macro hos_path value
    cbz \value, Lhos_invalid
    ldur x9, [\value, #-8]
    cbz x9, Lhos_invalid
    cmp x9, #1024
    b.hs Lhos_long_path
    mov x10, #0
1:  ldrb w11, [\value, x10]
    cbz w11, Lhos_invalid
    add x10, x10, #1
    cmp x10, x9
    b.lo 1b
    ldrb w11, [\value, x9]
    cbnz w11, Lhos_invalid
.endm
Lhos_long_path:
    mov x0, #-36
    ret

// Open without following the last symlink. Nonblocking mode avoids
// waiting for a FIFO. Refuse non-regular files before truncating a writer.
hos_entry _vx_ext_osOpen
    hos_path x0
    cmp x1, #4                       // input stream: follow links, any type
    b.ne 6f
    mov x1, #0x1000000               // CLOEXEC
    hos_invoke 5
6:  cmp x1, #5                       // input file: follow links, never wait
    b.ne 7f
    mov x9, #0
    mov x1, #4                       // NONBLOCK
    movk x1, #0x100, lsl #16         // CLOEXEC
    b 1f
7:  cmp x1, #3
    b.hi Lhos_invalid
    mov x9, x1
    mov x1, #0x104                   // NOFOLLOW | NONBLOCK
    movk x1, #0x100, lsl #16         // CLOEXEC
    cbz x9, 1f
    mov x10, #0x201                  // CREAT | WRONLY
    orr x1, x1, x10
    cmp x9, #2
    b.ne 2f
    orr x1, x1, #8                   // APPEND
    b 1f
2:  cmp x9, #3
    b.ne 1f
    orr x1, x1, #0x800               // EXCL
1:  mov x2, #384                     // 0600
    sub sp, sp, #160
    str x9, [sp, #152]
    hos_sys 5
    b.cs 5f
    str x0, [sp, #144]
    mov x1, sp
    hos_sys 339                      // fstat64
    b.cs 4f
    ldrh w9, [sp, #4]
    and w9, w9, #0xf000
    cmp w9, #0x8000
    mov x0, #22
    b.ne 4f
    ldr x9, [sp, #152]
    cmp x9, #1
    b.ne 3f
    ldr x0, [sp, #144]
    mov x1, #0
    hos_sys 201                      // ftruncate
    b.cs 4f
3:  ldr x0, [sp, #144]
    add sp, sp, #160
    ret
4:  str x0, [sp, #152]
    ldr x0, [sp, #144]
    hos_sys 6
    ldr x0, [sp, #152]
5:  add sp, sp, #160
    b Lhos_error

hos_entry _vx_ext_osFileRead
    hos_uint x0
    tbnz x1, #63, Lhos_invalid
    cmn x2, x3
    b.cs Lhos_invalid
    cmp x4, x3
    b.hi Lhos_invalid
    mov x3, x1
    mov x1, x2
    mov x2, x4
    hos_invoke 153                   // pread

hos_entry _vx_ext_osFileWrite
    hos_slice
    hos_invoke 4

// Darwin arm64 stat64 is 144 bytes. Expose a stable array of eight u64
// values: size, mtime, mode, device, inode, mtime ns, ctime, ctime ns.
hos_entry _vx_ext_osFileInfo
    hos_uint x0
    hos_span x1, x2, 64
    sub sp, sp, #160
    str x1, [sp, #144]
    mov x1, sp
    hos_sys 339
    ldr x9, [sp, #144]
    b.cs 1f
    ldr x10, [sp, #96]
    ldr x11, [sp, #48]
    stp x10, x11, [x9]
    ldrh w10, [sp, #4]
    ldr w11, [sp]
    stp x10, x11, [x9, #16]
    ldr x10, [sp, #8]
    ldr x11, [sp, #56]
    stp x10, x11, [x9, #32]
    ldp x10, x11, [sp, #64]
    stp x10, x11, [x9, #48]
    add sp, sp, #160
    ret
1:  add sp, sp, #160
    b Lhos_error

hos_entry _vx_ext_osRename
    hos_path x0
    hos_path x1
    hos_invoke 128

hos_entry _vx_ext_osUnlink
    hos_path x0
    hos_invoke 10

// The listener owns registration. Only an aligned flag is touched from
// signal context. The Darwin sigaction entry point installs the system
// return trampoline, which must match the running OS's signal ABI.
// Layout: pending, installed, previous SIGINT and SIGTERM actions.
.zerofill __DATA,__bss,Lhos_drain,40,3
.text
Lhos_stop:
    adrp x9, Lhos_drain@PAGE
    add x9, x9, Lhos_drain@PAGEOFF
    mov w10, #1
    stlr w10, [x9]
    ret

hos_entry _vx_ext_osDraining
    adrp x9, Lhos_drain@PAGE
    add x9, x9, Lhos_drain@PAGEOFF
    ldar w0, [x9]
    ret

hos_entry _vx_ext_osDrain
    cmp x0, #1
    b.hi Lhos_invalid
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    adrp x19, Lhos_drain@PAGE
    add x19, x19, Lhos_drain@PAGEOFF
    mov x20, #0
    ldr w9, [x19, #4]
    cbz x0, 2f
    cbnz w9, 5f
    stlr wzr, [x19]
    adrp x9, Lhos_stop@PAGE
    add x9, x9, Lhos_stop@PAGEOFF
    stp x9, xzr, [sp, #32]           // handler, empty mask, no SA_RESTART
    mov x0, #2
    add x1, sp, #32
    add x2, x19, #8
    bl _sigaction
    cbnz w0, 4f
    mov x0, #15
    add x1, sp, #32
    add x2, x19, #24
    bl _sigaction
    cbnz w0, 1f
    mov w9, #1
    str w9, [x19, #4]
    b 5f
1:  bl ___error
    ldr w20, [x0]
    b 3f
2:  cbz w9, 5f
    mov x0, #15
    add x1, x19, #24
    mov x2, #0
    bl _sigaction
    cbnz w0, 4f
3:  mov x0, #2
    add x1, x19, #8
    mov x2, #0
    bl _sigaction
    cbnz w0, 4f
    str wzr, [x19, #4]
    stlr wzr, [x19]
    b 5f
4:  bl ___error
    ldr w20, [x0]
5:  mov x0, x20
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    cbnz x0, Lhos_error
    ret
