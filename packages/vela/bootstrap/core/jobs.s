// Only named Vela functions with checked callback signatures reach
// these bridges. Job state[7] is private to the scheduler. No code or
// data pointer crosses the process channel.
.text
vc_jobInstall:
vc_jobInstallWord:
    reactor_slot
    ldr x10, [x9, #80]
    cbnz x10, vc_trap
    cbz x3, vc_trap
    cbz x4, vc_trap
    cbz x5, vc_trap
    ldur x10, [x2, #-8]
    cmp x10, #16, lsl #12
    b.hi vc_trap
    stp x19, x30, [sp, #-32]!
    str x4, [sp, #16]
    mov x19, x9
    stp x2, x3, [x19, #112]        // retained input, provider
    str x5, [x19, #88]             // Vela channel dispatcher
    mov x0, #8
    movk x0, #1, lsl #16           // 65536 + frame prefix
    bl .Rallocate
    ldr x10, [x19, #104]
    ldr x11, [sp, #16]
    str x11, [x10, #56]            // completion
    ldp x19, x30, [sp], #32
    ret

vc_jobInput:
    reactor_slot
    ldr x0, [x9, #112]
    cbz x0, vc_trap
    ret

vc_jobRun:
vc_jobRunWord:
    reactor_slot
    ldr x16, [x9, #120]
    cbz x16, vc_trap
    mov x0, x2
    br x16

// Both completion types receive (reactor, key, Result). For a failure
// the Vela caller supplies the corresponding empty text or zero value.
vc_jobFinish:
vc_jobFinishWord:
    reactor_slot
    stp x0, x30, [sp, #-32]!
    str x9, [sp, #16]
    ldur x10, [x3, #-8]
    cbnz x10, .Jerror
    mov x0, x2
    bl vc_success
    b .Jdone
.Jerror:
    mov x0, x3
    mov x1, x2
    bl vc_failure_value
.Jdone:
    mov x2, x0
    ldr x9, [sp, #16]
    ldr x1, [x9, #16]
    ldr x10, [x9, #104]
    ldr x16, [x10, #56]
    cbz x16, vc_trap
    ldp x0, x30, [sp], #32
    // Keep a single GC-visible reference per reactor. A text completion
    // must never be readable as a word. Slot word 7 is the job kind.
    ldr x11, [x9, #56]
    cmp x11, #2
    b.ne .Jdeliver
    add x10, x0, #8, lsl #12
    str x2, [x10, #64]
.Jdeliver:
    br x16

// Only jobLastWord may read this cell after checking it is populated.
vc_jobReply:
    ldur x9, [x0, #-8]
    mov x10, #4105
    cmp x9, x10
    b.ne vc_trap
    add x10, x0, #8, lsl #12
    ldr x0, [x10, #64]
    cbz x0, vc_trap
    ret
