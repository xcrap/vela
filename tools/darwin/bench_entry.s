// Enter a Vela function from C. The frame has two parts:
//   sp + 0     argc, argv, envp and one zero word. .Kargs points here.
//   sp + 32    the C caller's x29, x30, x19-x28 and d8-d15
// The collector scans from its own sp up to .Kargs. Setting .Kargs on
// every entry covers all frames of this call and none that belong to C.
// The record has no arguments and an empty environment, so arg() and the
// home directory read as empty text. Nothing here touches x18.
.macro vela_enter
    sub sp, sp, #192
    stp x29, x30, [sp, #32]
    add x29, sp, #32
    stp x19, x20, [sp, #48]
    stp x21, x22, [sp, #64]
    stp x23, x24, [sp, #80]
    stp x25, x26, [sp, #96]
    stp x27, x28, [sp, #112]
    stp d8, d9, [sp, #128]
    stp d10, d11, [sp, #144]
    stp d12, d13, [sp, #160]
    stp d14, d15, [sp, #176]
    add x9, sp, #24
    stp xzr, x9, [sp]
    stp x9, xzr, [sp, #16]
    adrp x10, .Kargs@PAGE
    mov x9, sp
    str x9, [x10, .Kargs@PAGEOFF]
.endm

// Vela keeps the length of an array in the word before its data. Trap
// when it disagrees with the length C passed. The direct branch reaches
// vc_trap from the end of a listing of any size.
.macro vela_length
    ldur x9, [x0, #-8]
    cmp x9, x1
    b.eq 1f
    b vc_trap
1:
.endm

.macro vela_leave
    ldp d14, d15, [sp, #176]
    ldp d12, d13, [sp, #160]
    ldp d10, d11, [sp, #144]
    ldp d8, d9, [sp, #128]
    ldp x27, x28, [sp, #112]
    ldp x25, x26, [sp, #96]
    ldp x23, x24, [sp, #80]
    ldp x21, x22, [sp, #64]
    ldp x19, x20, [sp, #48]
    ldp x29, x30, [sp, #32]
    add sp, sp, #192
    ret
.endm
