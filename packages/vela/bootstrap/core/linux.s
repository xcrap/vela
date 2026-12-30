// The core compiler passes a single word even for arrays. Restore the
// lengths expected by the common Linux adapters, which check descriptors,
// spans and operation-specific bounds before issuing any system call.
.text
.macro core_length ptr, size
    cbz \ptr, .Linvalid
    tbnz \ptr, #63, .Linvalid
    ldur \size, [\ptr, #-8]
.endm

// Only a read borrow may carry a tagged view. Resolve it to the actual
// subrange, retaining the descriptor, flags and trailing arguments.
.macro core_source ptr, size
    cbz \ptr, .Linvalid
    stp x0, x1, [sp, #-32]!
    str x30, [sp, #16]
    mov x0, \ptr
    bl vc_byte_data
    mov \size, x1
    ldr x1, [sp, #8]
    mov \ptr, x0
    ldr x30, [sp, #16]
    ldr x0, [sp], #32
.endm

vc_osExit:         b .Ksys_osExit
vc_osClose:        b .Ksys_osClose
vc_osSocket:       b .Ksys_osSocket
vc_osShutdown:     b .Ksys_osShutdown
vc_osListen:       b .Ksys_osListen
vc_osAccept:       b .Ksys_osAccept
vc_osFork:         b .Ksys_osFork
vc_osPid:          b .Ksys_osPid
vc_osParent:       b .Ksys_osParent
vc_osParentSignal: b .Ksys_osParentSignal
vc_osKill:         b .Ksys_osKill
vc_osDrain:        b .Ksys_osDrain
vc_osDraining:     b .Ksys_osDraining

vc_osArg:
    core_length x1, x2
    b .Ksys_osArg
vc_osBind:
    core_source x1, x2
    b .Ksys_osBind
vc_osConnect:
    core_source x1, x2
    b .Ksys_osConnect
vc_osLocal:
    core_length x1, x2
    b .Ksys_osLocal
vc_osPeer:
    core_length x1, x2
    b .Ksys_osPeer
vc_osError:
    core_length x1, x2
    b .Ksys_osError
vc_osWait:
    core_length x1, x2
    b .Ksys_osWait
vc_osFileInfo:
    core_length x1, x2
    b .Ksys_osFileInfo
vc_osSetOption:
    core_source x3, x4
    b .Ksys_osSetOption
vc_osTime:
    core_length x0, x1
    b .Ksys_osTime
vc_osRealtime:
    core_length x0, x1
    b .Ksys_osRealtime
vc_osSocketPair:
    core_length x0, x1
    b .Ksys_osSocketPair
vc_osDatagramPair:
    core_length x0, x1
    b .Ksys_osDatagramPair
vc_osRandom:
    mov x2, x1
    core_length x0, x1
    b .Ksys_osRandom

.macro core_slice
    mov x4, x3
    mov x3, x2
.endm
vc_osRead:
    core_slice
    core_length x1, x2
    b .Ksys_osRead
vc_osWrite:
    core_slice
    core_source x1, x2
    b .Ksys_osWrite
vc_osFileWrite:
    core_slice
    core_source x1, x2
    b .Ksys_osFileWrite
vc_osFileRead:
    mov x4, x3
    core_length x2, x3
    b .Ksys_osFileRead
vc_osRecvFrom:
    mov x3, x2
    core_length x3, x4
    core_length x1, x2
    b .Ksys_osRecvFrom
vc_osSendTo:
    mov x4, x3
    core_source x4, x5
    mov x3, x2
    core_source x1, x2
    b .Ksys_osSendTo
vc_osPoll:
    mov x2, x1
    core_length x2, x3
    core_length x0, x1
    b .Ksys_osPoll
vc_osPollMany:
    mov x3, x2
    core_length x3, x4
    mov x2, x1
    core_length x0, x1
    b .Ksys_osPollMany

// Literal strings need not be NUL terminated. Copy bounded candidates
// into the arena. The shared host_path validator rejects empty, overlong
// or embedded-NUL paths in argument order before calling the kernel.
.Kpath:
    cbz x0, .Kskip_path
    ldur x2, [x0, #-8]
    cbz x2, .Kskip_path
    cmp x2, #4096
    b.hs .Kskip_path
    mov x1, x0
    b .Kstring
.Kskip_path:
    ret
vc_osOpen:
    stp x1, x30, [sp, #-16]!
    bl .Kpath
    ldp x1, x30, [sp], #16
    b .Ksys_osOpen
vc_osRename:
    stp x1, x30, [sp, #-16]!
    bl .Kpath
    ldr x1, [sp]
    str x0, [sp]
    mov x0, x1
    bl .Kpath
    mov x1, x0
    ldp x0, x30, [sp], #16
    b .Ksys_osRename
vc_osUnlink:
    stp x29, x30, [sp, #-16]!
    bl .Kpath
    ldp x29, x30, [sp], #16
    b .Ksys_osUnlink

// Match the hosted process-local cell limits. Store immutable copies in
// the bounded arena, so replacing a cell cannot invalidate an earlier read.
.bss
.p2align 3
.Kwords:
    .skip 2097152
.Kblobs:
    .skip 524288
.Kblobs_end:
    // Exclusive address of the highest initialized cell, or zero. The
    // allocator reads this word only for a nonempty hosted table.
    .skip 8
.text
vc_osCellGet:
    cmp x0, #64, lsl #12
    b.hs .Kcell_zero
    adrp x9, .Kwords
    add x9, x9, :lo12:.Kwords
    ldr x0, [x9, x0, lsl #3]
    ret
vc_osCellSet:
    cmp x0, #64, lsl #12
    b.hs .Kcell_zero
    adrp x9, .Kwords
    add x9, x9, :lo12:.Kwords
    str x1, [x9, x0, lsl #3]
.Kcell_zero:
    mov x0, #0
    ret
vc_osCellBlob:
    cmp x0, #16, lsl #12
    b.hs vc_empty
    adrp x9, .Kblobs
    add x9, x9, :lo12:.Kblobs
    ldr x0, [x9, x0, lsl #3]
    cbz x0, vc_empty
    ret
vc_osCellStore:
    cmp x0, #16, lsl #12
    b.hs .Kcell_zero
    adrp x9, .Kblobs
    add x9, x9, :lo12:.Kblobs
    add x9, x9, x0, lsl #3
    cbz x1, .Kclear_cell
    ldur x2, [x1, #-8]
    cbz x2, .Kclear_cell
    stp x9, x30, [sp, #-16]!
    bl .Kstring
    ldp x9, x30, [sp], #16
    str x0, [x9]
    // Publish only after copying, since .Kstring may itself collect.
    // Lower writes and clears leave this upper bound intact.
    add x9, x9, #8
    adrp x0, .Kblobs_end
    ldr x1, [x0, :lo12:.Kblobs_end]
    cmp x9, x1
    b.ls .Kcell_zero
    str x9, [x0, :lo12:.Kblobs_end]
    b .Kcell_zero
.Kclear_cell:
    str xzr, [x9]
    b .Kcell_zero
