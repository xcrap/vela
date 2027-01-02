// x0 = path, x1 = argv, x2 = envp. Return child PID and exec status.
// The write end closes atomically on exec. A child that returns 127 is
// distinguishable from a failed launch, even with inherited standard I/O.
.text
.Slaunch:
    stp x0, x1, [sp, #-64]!
    stp x2, x30, [sp, #16]
    add x0, sp, #32
    mov x1, #0x80000              // O_CLOEXEC
    mov x8, #59                   // pipe2
    svc #0
    cbnz x0, .Slaunch_return
    bl vc_osFork
    cbz x0, .Slaunch_child
    str x0, [sp, #40]
    ldr w0, [sp, #36]
    mov x8, #57
    svc #0
    str xzr, [sp, #48]
    ldr x0, [sp, #40]
    tbnz x0, #63, .Slaunch_close
.Slaunch_read:
    ldr w0, [sp, #32]
    add x1, sp, #48
    mov x2, #8
    mov x8, #63
    svc #0
    cmn x0, #4
    b.eq .Slaunch_read
    cbz x0, .Slaunch_close
    cmp x0, #8
    b.eq .Slaunch_close
    mov x0, #-5                   // pipe failure
    str x0, [sp, #48]
.Slaunch_close:
    ldr w0, [sp, #32]
    mov x8, #57
    svc #0
    ldp x0, x1, [sp, #40]
.Slaunch_return:
    ldr x30, [sp, #24]
    add sp, sp, #64
    ret

// Use only async-signal-safe kernel calls after fork.
.Slaunch_child:
    ldp x0, x1, [sp]
    ldr x2, [sp, #16]
    mov x8, #221                  // execve
    svc #0
    str x0, [sp, #48]
.Slaunch_write:
    ldr w0, [sp, #36]
    add x1, sp, #48
    mov x2, #8
    mov x8, #64
    svc #0
    cmn x0, #4
    b.eq .Slaunch_write
    mov x0, #127
    mov x8, #93
    svc #0
    brk #0
