// Trusted bridges for runtime/reactor.vel. The Vela scheduler owns the
// queue, deadlines and limits. Each slot has a stable address so a call
// back into the reactor may add or remove other registrations safely.
.bss
.p2align 3
.Ridentity:
    .skip 8
.text
vc_reactor_new:
    stp x29, x30, [sp, #-16]!
    mov x0, #4105                  // header + 256 slots + last word reply
    bl vc_array
    adrp x9, .Ridentity
    ldr x10, [x9, :lo12:.Ridentity]
    adds x10, x10, #1
    b.cs vc_trap
    str x10, [x9, :lo12:.Ridentity]
    str x10, [x0]
    mov x10, #4                    // default job concurrency
    str x10, [x0, #48]
    ldp x29, x30, [sp], #16
    ret

// Check the owner length, alignment and slot before touching private
// references. x0 and x1 are the queue and a word index, respectively.
.macro reactor_slot
    cbz x0, vc_trap
    ldur x9, [x0, #-8]
    mov x10, #4105
    cmp x9, x10
    b.ne vc_trap
    sub x9, x1, #8
    cmp x9, #4096
    b.hs vc_trap
    tst x9, #15
    b.ne vc_trap
    add x9, x0, x1, lsl #3
.endm

// The first eight bytes and worker PID are a snapshot for polling.
// The socket registry links never move with the public 40-byte loan.
.Rsnapshot:
    ldr x10, [x9, #80]
    ldr x11, [x10]
    ldr w12, [x10, #36]
    stp x11, x12, [x9, #64]
    ret

vc_reactorInstall:
    reactor_slot
    ldr x10, [x9, #80]
    cbnz x10, vc_trap
    cbz x3, vc_trap
    core_length x2, x10
    cmp x10, #40
    b.ne vc_trap
    stp x19, x30, [sp, #-32]!
    str x2, [sp, #16]
    mov x19, x9
    str x3, [x19, #88]
    ldr x0, [x19, #40]
    cmp x0, #256, lsl #12
    b.hi vc_trap
    bl .Rallocate
    ldr x2, [sp, #16]
    bl .Rtransfer
    mov x9, x19
    ldp x19, x30, [sp], #32
    b .Rsnapshot

// Move just the Socket value, keeping both private list links intact.
.Rtransfer:
    ldp x10, x11, [x2]
    ldp x12, x13, [x2, #16]
    ldr x14, [x2, #32]
    stp x10, x11, [x0]
    stp x12, x13, [x0, #16]
    str x14, [x0, #32]
    stp xzr, xzr, [x2]
    stp xzr, xzr, [x2, #16]
    str xzr, [x2, #32]
    ret

.Rallocate:
    stp x29, x30, [sp, #-16]!
    bl vc_bytes
    str x0, [x19, #96]
    mov x0, #8
    bl vc_array
    str x0, [x19, #104]
    bl vc_socket_new
    str x0, [x19, #80]
    ldp x29, x30, [sp], #16
    ret

vc_reactorInvoke:
    reactor_slot
    stp x19, x30, [sp, #-16]!
    mov x19, x9
    mov x4, x1                     // private job dispatch receives the slot
    mov x5, x2
    ldp x1, x16, [x19, #80]
    cbz x1, vc_trap
    cbz x16, vc_trap
    // The scheduler checked SO_ERROR before dispatch. Commit a pending
    // connection or reset it before handing the socket to the callback.
    ldrb w9, [x1, #4]
    cmp w9, #2
    b.ne .Rdispatch
    cmp x5, #2
    b.ne .Rcheck_failure
    mov w9, #3
    strb w9, [x1, #4]
    b .Rdispatch
.Rcheck_failure:
    cmp x5, #4
    b.ne .Rdispatch
    mov x10, x0
    ldr w0, [x1]
    mov x8, #57
    svc #0
    mov x0, x10
    stp xzr, xzr, [x1]
    stp xzr, xzr, [x1, #16]
    str xzr, [x1, #32]
.Rdispatch:
    ldp x2, x3, [x19, #96]
    ldr x9, [x19, #56]
    cbnz x9, .Rinvoke
    ldr x4, [x19, #16]
.Rinvoke:
    blr x16
    mov x9, x19
    ldp x19, x30, [sp], #16
    b .Rsnapshot

vc_reactorReply:
    reactor_slot
    ldp x0, x3, [x9, #96]
    cbz x0, vc_trap
    mov x1, x2
    ldur x2, [x1, #-8]
    ldur x10, [x0, #-8]
    cmp x2, x10
    b.hi vc_trap
    str x2, [x3, #56]              // state[7] records the reply length
    b .Kcopy

vc_reactorClear:
    reactor_slot
.Rclear:
    ldr x0, [x9, #80]
    stp xzr, xzr, [x9, #64]
    stp xzr, xzr, [x9, #80]
    stp xzr, xzr, [x9, #96]
    stp xzr, xzr, [x9, #112]
    b vc_socket_drop

vc_reactor_drop:
    stp x19, x20, [sp, #-32]!
    str x30, [sp, #16]
    add x19, x0, #64
    ldr x9, [x0, #56]
    cbz x9, .Rtasks
    ldr x0, [x0]
    mov x1, #0
    bl vc_poolTrim
.Rtasks:
    mov x20, #256
.Rdrop:
    ldr x10, [x19, #80]
    cbz x10, .Rnext
    mov x9, x19
    bl .Rclear
.Rnext:
    add x19, x19, #128
    subs x20, x20, #1
    b.ne .Rdrop
    ldr x30, [sp, #16]
    ldp x19, x20, [sp], #32
    ret

// waitid(P_PID, pid, ..., WEXITED | WNOHANG | WNOWAIT) reports exit
// without consuming the status. The handler may still call net.join.
vc_reactorWait:
    cbz x0, .Linvalid
    nonnegative_int x0
    sub sp, sp, #128
    str wzr, [sp, #16]
    mov x1, x0
    mov x0, #1
    mov x2, sp
    mov x3, #5
    movk x3, #256, lsl #16
    mov x4, #0
    mov x8, #95
    svc #0
    ldr w9, [sp, #16]
    add sp, sp, #128
    cmn x0, #4
    b.eq .Rpending
    cbnz x0, .Rfailed
    cbz x9, .Rpending
    mov x0, #5
    ret
.Rpending:
    mov x0, #0
    ret
.Rfailed:
    mov x0, #4
    ret
