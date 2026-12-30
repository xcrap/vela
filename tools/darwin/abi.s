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
    mov x6, x8
    bl _vela_darwin_call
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
