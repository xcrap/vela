// Fixed process-local storage. Never expose a pointer to a Vela caller.
// An occupied byte cell owns exactly one reference to its immutable Blob.
.text
.p2align 2
_vx_host_osCellGet:
    cmp x0, #64, lsl #12
    b.hs Lcell_zero
    adrp x9, LhostWords@PAGE
    add x9, x9, LhostWords@PAGEOFF
    ldr x0, [x9, x0, lsl #3]
    ret
Lcell_zero:
    mov x0, #0
    ret
_vx_host_osCellSet:
    cmp x0, #64, lsl #12
    b.hs Lcell_zero
    adrp x9, LhostWords@PAGE
    add x9, x9, LhostWords@PAGEOFF
    str x1, [x9, x0, lsl #3]
    ret
_vx_host_osCellBlob:
    cmp x0, #16, lsl #12
    b.hs Lcell_empty
    adrp x9, LhostBlobs@PAGE
    add x9, x9, LhostBlobs@PAGEOFF
    ldr x0, [x9, x0, lsl #3]
    cbnz x0, _vx_retain
Lcell_empty:
    adrp x0, LhostEmpty@PAGE
    add x0, x0, LhostEmpty@PAGEOFF
    ret
_vx_host_osCellStore:
    cmp x0, #16, lsl #12
    b.hs Lcell_zero
    stp x19, x30, [sp, #-16]!
    adrp x19, LhostBlobs@PAGE
    add x19, x19, LhostBlobs@PAGEOFF
    add x19, x19, x0, lsl #3
    mov x0, x1
    bl _vx_retain
    ldr x1, [x19]
    str x0, [x19]
    ldp x19, x30, [sp], #16
    mov x0, x1
    cbnz x0, _vx_release
    ret
