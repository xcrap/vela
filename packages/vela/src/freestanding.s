// Linux AArch64 boundary for freestanding Vela programs. Only the typed
// adapters below have public external names. Errors use wrapping -errno.
// Each section can be discarded independently when its adapter is unused.
.bss
.p2align 3
.Linitial_stack:
    .skip 8

.macro entry name
    .section .text.\name,"ax",@progbits
    .p2align 2
    .globl \name
    .type \name, %function
\name:
.endm

.macro invoke number
    mov x8, #\number
    svc #0
    ret
.endm

// Linux descriptors, backlogs and positive PIDs must fit a signed int.
.macro nonnegative_int value
    lsr x9, \value, #31
    cbnz x9, .Linvalid
.endm

.macro span base, length, minimum
    cmp \length, #\minimum
    b.lo .Linvalid
    cmn \base, \length
    b.cs .Linvalid
.endm

.section .text.invalid,"ax",@progbits
.Linvalid:
    mov x0, #-22                    // EINVAL
    ret

entry _start
    adrp x9, .Linitial_stack
    mov x10, sp
    str x10, [x9, :lo12:.Linitial_stack]
    bl _main
    mov x0, #0
    b _exit

entry _vx_ext_osExit
    b _exit

entry _exit
    and x0, x0, #255
    mov x8, #93
    svc #0
    brk #0

// argv includes the executable at index zero. Return zero for missing or
// oversized arguments, without leaving a partial prefix in the destination.
entry _vx_ext_osArg
    adrp x9, .Linitial_stack
    ldr x9, [x9, :lo12:.Linitial_stack]
    ldr x10, [x9], #8
    cmp x0, x10
    b.hs 4f
    ldr x9, [x9, x0, lsl #3]
    cmn x1, x2
    b.cs 4f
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
    ret
4:  mov x0, #0
    ret

// Range-check offset and count by subtraction before forming a pointer.
.macro slice
    nonnegative_int x0
    cmn x1, x2
    b.cs .Linvalid
    subs x2, x2, x3
    b.lo .Linvalid
    cmp x4, x2
    b.hi .Linvalid
    add x1, x1, x3
    mov x2, x4
.endm

entry _vx_ext_osRead
    slice
    invoke 63

entry _vx_ext_osWrite
    slice
    cmp x0, #1
    b.eq _write
    cmp x0, #2
    b.eq _write
    mov x3, #0x4000                 // sendto with MSG_NOSIGNAL
    mov x4, #0
    mov x5, #0
    invoke 206

entry _write
    invoke 64

entry _vx_ext_osClose
    nonnegative_int x0
    invoke 57

// IPv4 or IPv6 with TCP or UDP. Exclude all other families, socket types
// and flags, including values that would truncate to valid kernel inputs.
entry _vx_ext_osSocket
    cmp x0, #2
    b.eq 1f
    cmp x0, #10
    b.ne .Linvalid
1:  mov x9, #2048                   // SOCK_NONBLOCK
    orr x9, x9, #524288             // SOCK_CLOEXEC
    bic x9, x1, x9
    cmp x9, #1
    b.ne 2f
    cbz x2, 3f
    cmp x2, #6
    b.ne .Linvalid
    b 3f
2:  cmp x9, #2
    b.ne .Linvalid
    cbz x2, 3f
    cmp x2, #17
    b.ne .Linvalid
3:  invoke 198

entry _vx_ext_osSocketPair
    span x0, x1, 8
    mov x3, x0
    mov x0, #1                      // AF_UNIX
    mov x1, #2049                   // SOCK_STREAM | SOCK_NONBLOCK
    orr x1, x1, #524288             // SOCK_CLOEXEC
    mov x2, #0
    invoke 199

entry _vx_ext_osShutdown
    nonnegative_int x0
    cmp x1, #2                      // SHUT_RD, SHUT_WR, SHUT_RDWR
    b.hi .Linvalid
    invoke 210

// Keep the kernel's in/out socklen_t separate from the caller's bytes.
// Commit a peer only after receiving a complete AF_INET address. In
// particular, an empty datagram is a success and still has a sender.
entry _vx_ext_osRecvFrom
    nonnegative_int x0
    cmn x1, x2
    b.cs .Linvalid
    span x3, x4, 16
    cmp x4, #16
    b.eq 1f
    cmp x4, #28
    b.ne .Linvalid
1:  sub sp, sp, #48
    stp x3, x4, [sp, #32]
    str w4, [sp, #44]              // preserve the expected address length
    mov x3, #0
    mov x4, sp
    add x5, sp, #40
    mov x8, #207
    svc #0
    tbnz x0, #63, 5f
    ldr x9, [sp, #32]
    ldp w10, w11, [sp, #40]
    cmp w10, w11
    b.ne 4f
    ldrh w11, [sp]
    cmp w10, #16
    b.ne 2f
    cmp w11, #2
    b.ne 4f
    b 3f
2:  cmp w11, #10
    b.ne 4f
    ldr x10, [sp, #16]
    ldr w11, [sp, #24]
    str x10, [x9, #16]
    str w11, [x9, #24]
3:  ldp x10, x11, [sp]
    stp x10, x11, [x9]
    b 5f
4:  mov x0, #-97                    // EAFNOSUPPORT
5:  add sp, sp, #48
    ret

entry _vx_ext_osSendTo
    nonnegative_int x0
    cmn x1, x2
    b.cs .Linvalid
    cmp x3, x2
    b.hi .Linvalid
    span x4, x5, 16
    ldrh w9, [x4]
    cmp x5, #16
    b.ne 1f
    cmp w9, #2                      // AF_INET
    b.ne .Linvalid
    b 2f
1:  cmp x5, #28
    b.ne .Linvalid
    cmp w9, #10                     // AF_INET6
    b.ne .Linvalid
2:  mov x2, x3
    mov x3, #0x4000                 // MSG_NOSIGNAL
    invoke 206

.macro address
    nonnegative_int x0
    span x1, x2, 16
    ldrh w9, [x1]
    cmp w9, #2
    b.ne 1f
    cmp x2, #16                     // sockaddr_in
    b.ne .Linvalid
    b 2f
1:  cmp w9, #10
    b.ne .Linvalid
    cmp x2, #28                     // sockaddr_in6
    b.ne .Linvalid
2:
.endm

entry _vx_ext_osBind
    address
    invoke 200

entry _vx_ext_osConnect
    address
    invoke 203

entry _vx_ext_osListen
    nonnegative_int x0
    nonnegative_int x1
    invoke 201

entry _vx_ext_osAccept
    nonnegative_int x0
    mov x9, #2048
    orr x9, x9, #524288
    bics xzr, x1, x9
    b.ne .Linvalid
    mov x3, x1
    mov x1, #0
    mov x2, #0
    invoke 242

// Only SOL_SOCKET/SO_REUSEADDR with an int value. In particular no option
// can interpret caller-supplied bytes as a pointer to another user buffer.
entry _vx_ext_osSetOption
    nonnegative_int x0
    cmp x1, #1
    b.ne .Linvalid
    cmp x2, #2
    b.ne .Linvalid
    cmp x4, #4
    b.ne .Linvalid
    cmn x3, x4
    b.cs .Linvalid
    invoke 208

entry _vx_ext_osError
    nonnegative_int x0
    span x1, x2, 8
    mov x3, x1
    add x4, x1, #4
    mov w9, #4
    str w9, [x4]
    mov x1, #1
    mov x2, #4                      // SOL_SOCKET/SO_ERROR
    invoke 209

entry _vx_ext_osPoll
    span x0, x1, 8                  // one pollfd
    span x2, x3, 16                 // one timespec
    mov x1, #1
    mov x3, #0
    mov x4, #0
    invoke 73

entry _vx_ext_osTime
    span x0, x1, 16
    mov x1, x0
    mov x0, #1                      // CLOCK_MONOTONIC
    invoke 113

entry _vx_ext_osRealtime
    span x0, x1, 16
    mov x1, x0
    mov x0, #0                      // CLOCK_REALTIME
    invoke 113

entry _vx_ext_osRandom
    cmn x0, x1
    b.cs .Linvalid
    cmp x2, #1                      // default or GRND_NONBLOCK
    b.hi .Linvalid
    invoke 278

// clone(SIGCHLD, 0, 0, 0, 0) creates a process with a private address space.
entry _vx_ext_osFork
    mov x0, #17
    mov x1, #0
    mov x2, #0
    mov x3, #0
    mov x4, #0
    invoke 220

entry _vx_ext_osWait
    cmn x0, #1                      // ~0 means any child
    b.eq 1f
    cbz x0, .Linvalid
    nonnegative_int x0
1:  span x1, x2, 4
    mov x2, #0
    mov x3, #0
    invoke 260

entry _vx_ext_osParent
    invoke 173

entry _vx_ext_osPid
    invoke 172

entry _vx_ext_osKill
    cbz x0, .Linvalid               // never signal a process group
    nonnegative_int x0
    cmp x1, #64
    b.hi .Linvalid
    invoke 129

entry _vx_ext_osParentSignal
    cmp x0, #1                      // only PR_SET_PDEATHSIG
    b.ne .Linvalid
    cmp x1, #64
    b.hi .Linvalid
    orr x9, x2, x3
    orr x9, x9, x4
    cbnz x9, .Linvalid
    invoke 167

// Anonymous private mappings provide zero-filled heap() and array() storage.
// Store the original extent before a 16-byte aligned allocation, including
// for a zero-length buffer. Return null on overflow or a failed mapping.
entry _calloc
    umulh x9, x0, x1
    cbnz x9, 1f
    mul x1, x0, x1
    adds x1, x1, #16
    b.cs 1f
    tbnz x1, #63, 1f
    mov x0, #0
    mov x2, #3
    mov x3, #34
    mov x4, #-1
    mov x5, #0
    mov x8, #222
    svc #0
    cmn x0, #4095
    b.cs 1f
    str x1, [x0], #16
    ret
1:  mov x0, #0
    ret

entry _free
    cbz x0, 1f
    ldr x1, [x0, #-16]!
    mov x8, #215
    svc #0
    cbnz x0, .Laborted
1:  ret

// Failure of a checked Result is an application error (exit 1).
// Arithmetic, memory and bounds traps continue to use status 70.
entry _vx_fail
    mov x1, x0
    ldur x2, [x0, #-8]
    mov x0, #2
    bl .Lfile_write_all
    mov x0, #2
    adrp x1, .Lfile_lf
    add x1, x1, :lo12:.Lfile_lf
    mov x2, #1
    bl .Lfile_write_all
    mov x0, #1
    b _exit

.section .text.aborted,"ax",@progbits
.Laborted:
    mov x0, #70
    b _exit

.section .note.GNU-stack,"",@progbits
