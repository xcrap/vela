// Private ownership transfers for runtime/jobs.vel. The global 16-entry
// idle table is shared with the worker admission check in services.s.
.text
vc_poolTrim:
    cbz x0, .Linvalid
    cmp x1, #16
    b.hi .Linvalid
    adrp x9, .Sidle
    add x9, x9, :lo12:.Sidle
    mov x10, #16
.Ptrim:
    ldr x11, [x9]
    cmp x11, x0
    b.ne .Pnext
    cbz x1, .Premove
    sub x1, x1, #1
    b .Pnext
.Premove:
    stp x9, x10, [sp, #-32]!
    stp x0, x30, [sp, #16]
    mov x0, x9
    bl .Sdrop_idle
    ldp x0, x30, [sp, #16]
    ldp x9, x10, [sp], #32
    mov x1, #0
.Pnext:
    add x9, x9, #24
    subs x10, x10, #1
    b.ne .Ptrim
    ret

.macro pool_slot
    reactor_slot
    ldr x10, [x9, #80]
    cmp x10, x2
    b.ne vc_trap
    cbz x2, vc_trap
    ldr x1, [x9, #120]            // provider's entry point
    cbz x1, vc_trap
    ldr x0, [x0]                  // reactor ID
    cbz x0, vc_trap
    adrp x9, .Sidle
    add x9, x9, :lo12:.Sidle
    mov x10, #16
.endm

vc_poolStore:
    pool_slot
    ldr w11, [x2, #36]
    cbz w11, vc_trap
.Pspace:
    ldr x11, [x9]
    cbz x11, .Pstore
    add x9, x9, #24
    subs x10, x10, #1
    b.ne .Pspace
    mov x0, #0
    ret
.Pstore:
    stp x2, x30, [sp, #-32]!
    str x9, [sp, #16]
    stp x0, x1, [x9]
    bl vc_socket_new
    ldr x9, [sp, #16]
    ldr x2, [sp]
    str x0, [x9, #16]
    bl .Rtransfer
    ldp x2, x30, [sp], #32
    mov x0, #1
    ret

vc_poolTake:
    pool_slot
    ldr x11, [x2]
    cbnz x11, vc_trap
    stp x19, x20, [sp, #-64]!
    stp x21, x22, [sp, #16]
    stp x23, x30, [sp, #32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x9
    mov x23, x10
.Pmatch:
    ldp x9, x10, [x22]
    cmp x9, x19
    b.ne .Pskip
    cmp x10, x20
    b.ne .Pskip
    // EOF or extra bytes indicate a stale or corrupt channel. Discard
    // it before assigning another request. A healthy idle peer blocks.
.Ppeek:
    ldr x9, [x22, #16]
    ldr w0, [x9]
    add x1, sp, #48
    mov x2, #1
    mov x3, #66                    // MSG_PEEK | MSG_DONTWAIT
    mov x4, #0
    mov x5, #0
    mov x8, #207
    svc #0
    cmn x0, #4
    b.eq .Ppeek
    cmn x0, #11
    b.eq .Ptake
    mov x0, x22
    bl .Sdrop_idle
.Pskip:
    add x22, x22, #24
    subs x23, x23, #1
    b.ne .Pmatch
    mov x0, #0
    b .Pdone
.Ptake:
    mov x0, x21
    ldr x2, [x22, #16]
    bl .Rtransfer
    mov x0, x22
    bl .Sdrop_idle
    mov x0, #1
.Pdone:
    ldp x23, x30, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #64
    ret
