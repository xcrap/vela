// Linux service primitives for trusted runtime/services.vel and sockets.vel.
// The common descriptor, span and slice guards are provided by linux.sh.
.text
vc_home:
    adrp x9, .Kargs
    ldr x9, [x9, :lo12:.Kargs]
    ldr x10, [x9]
    add x9, x9, x10, lsl #3
    add x9, x9, #16                // envp starts after argv[argc]
.Shome:
    ldr x0, [x9], #8
    cbz x0, vc_empty
    ldrb w10, [x0]
    cmp w10, #72
    b.ne .Shome
    ldrb w10, [x0, #1]
    cmp w10, #79
    b.ne .Shome
    ldrb w10, [x0, #2]
    cmp w10, #77
    b.ne .Shome
    ldrb w10, [x0, #3]
    cmp w10, #69
    b.ne .Shome
    ldrb w10, [x0, #4]
    cmp w10, #61
    b.ne .Shome
    add x0, x0, #5
    mov x1, #0
.Shome_length:
    ldrb w10, [x0, x1]
    cbz w10, .Shome_value
    add x1, x1, #1
    b .Shome_length
.Shome_value:
    // Validate before exposing the environment as text. Both missing
    // and invalid HOME produce an empty string.
    stp x1, x0, [sp, #-32]!
    str x30, [sp, #16]
    add x0, sp, #8
    orr x0, x0, #0x8000000000000000
    bl vc_as_text
    ldr x0, [x0]
    ldr x30, [sp, #16]
    add sp, sp, #32
    ret

vc_monotonicClock: b vc_osTime
vc_directoryClose: b vc_osClose
vc_directoryError: b .Freport

// AT_FDCWD is the only allowed negative parent descriptor. String
// literals are length-prefixed and need a terminated copy for Linux.
.macro directory_path
    cmn x0, #100
    b.eq 1f
    nonnegative_int x0
1:  cbz x1, .Linvalid
    ldur x9, [x1, #-8]
    cbz x9, .Sempty_path
    stp x0, x30, [sp, #-32]!
    str x2, [sp, #16]
    mov x0, x1
    bl .Kpath
    mov x1, x0
    ldr x2, [sp, #16]
    ldp x0, x30, [sp], #32
    host_path x1
.endm
.Sempty_path:
    mov x0, #-2
    ret
vc_directoryOpen:
    cmp x2, #2
    b.hi .Linvalid
    directory_path
    cmp x2, #1
    mov x2, #0xc000                // O_DIRECTORY | O_NOFOLLOW
    movk x2, #8, lsl #16           // O_CLOEXEC
    b.lo .Sopen
    orr x2, x2, #0x200000          // O_PATH for search-only components
    b.eq .Sopen
    // Read a file in the directory. A pipe put in its place cannot block.
    mov x2, #0x8900                // O_NOFOLLOW | O_NONBLOCK | O_NOCTTY
    movk x2, #8, lsl #16           // O_CLOEXEC
.Sopen:
    mov x3, #0
    invoke 56
vc_directoryRead:
    nonnegative_int x0
    core_length x1, x2
    nonnegative_int x2
    span x1, x2, 1
    invoke 61
vc_directoryStat:
    nonnegative_int x0
    core_length x1, x2
    span x1, x2, 128
    invoke 80
vc_directoryEntry:
    directory_path
    core_length x2, x3
    span x2, x3, 128
    mov x3, #256                   // AT_SYMLINK_NOFOLLOW
    invoke 79

vc_socketSend:
    core_slice
    core_source x1, x2
    slice
    mov x3, #0x4000                // MSG_NOSIGNAL even for fd 1 or 2
    mov x4, #0
    mov x5, #0
    invoke 206
vc_socketReceive:
    mov x5, x4
    core_length x5, x6
    span x5, x6, 28
    core_slice
    core_length x1, x2
    slice
    sub sp, sp, #16
    mov w9, #28
    str w9, [sp]
    mov x3, #32                    // MSG_TRUNC returns original size
    mov x4, x5
    mov x5, sp
    mov x8, #207
    svc #0
    add sp, sp, #16
    ret
vc_socketThreshold:
    nonnegative_int x0
    cmp x1, #8                     // SO_RCVBUF
    b.eq .Sthreshold
    cmp x1, #18                    // SO_RCVLOWAT
    b.ne .Linvalid
.Sthreshold:
    nonnegative_int x2
    sub sp, sp, #16
    str w2, [sp]
    mov x2, x1
    mov x1, #1
    mov x3, sp
    mov x4, #4
    mov x8, #208
    svc #0
    add sp, sp, #16
    ret

// Each 64-byte slot contains a length, the 40-byte Socket loan, and two
// private list links. Slots are owned explicitly, outside the tracing heap.
// Reuse them by high-water mark, growing by one 4 KiB mapping at a time.
.bss
.p2align 3
.Sowners:
    .skip 8
.Sfree:
    .skip 8
.Sworker:
    .skip 8
// Entries are (reactor ID, provider address, registered Socket). These
// never reference the tracing heap. A zero ID marks an unused entry.
.Sidle:
    .skip 384
.text
vc_socket_new:
    adrp x9, .Sowners
    add x9, x9, :lo12:.Sowners
    ldr x0, [x9, #8]
    cbnz x0, .Stake
    mov x1, #4096
    mov x2, #3
    mov x3, #34                    // MAP_PRIVATE | MAP_ANONYMOUS
    mov x4, #-1
    mov x5, #0
    mov x8, #222
    svc #0
    tbnz x0, #63, vc_trap
    add x0, x0, #8
    mov x10, #63
    mov x11, x0
.Sslots:
    add x12, x11, #64
    str x12, [x11, #48]
    mov x11, x12
    subs x10, x10, #1
    b.ne .Sslots
.Stake:
    ldr x10, [x0, #48]
    str x10, [x9, #8]
    mov x10, #40
    stur x10, [x0, #-8]
    stp xzr, xzr, [x0]
    stp xzr, xzr, [x0, #16]
    str xzr, [x0, #32]
    ldr x10, [x9]
    stp x9, x10, [x0, #40]
    str x0, [x9]
    cbz x10, .Sdone
    add x11, x0, #48
    str x11, [x10, #40]
.Sdone:
    ret

vc_socket_drop:
    cbz x0, .Sdone
    ldr x9, [x0, #40]
    cbz x9, vc_trap
    ldr x9, [x9]
    cmp x9, x0
    b.ne vc_trap
    stp x0, x30, [sp, #-16]!
    ldrb w9, [x0, #4]
    cbz w9, .Sjob
    cmp w9, #5
    b.eq .Sjob
    ldr w0, [x0]
    bl vc_osClose
    ldr x0, [sp]
.Sjob:
    ldr w0, [x0, #36]
    cbz w0, .Sunlink
    bl vc_workerStop
.Sunlink:
    ldp x0, x30, [sp], #16
    ldp x9, x10, [x0, #40]
    str x10, [x9]
    cbz x10, .Srelease
    str x9, [x10, #40]
.Srelease:
    adrp x9, .Sfree
    ldr x10, [x9, :lo12:.Sfree]
    stp xzr, x10, [x0, #40]
    str x0, [x9, :lo12:.Sfree]
    ret

vc_worker_id:
    adrp x9, .Sworker
    ldr x0, [x9, :lo12:.Sworker]
    cbz x0, .Sdone
    b vc_osPid
vc_workerCount:
    adrp x9, .Sowners
    ldr x9, [x9, :lo12:.Sowners]
    mov x0, #0
.Scount:
    cbz x9, .Sadmit
    ldr w10, [x9, #36]
    cbz w10, .Snext
    add x0, x0, #1
.Snext:
    ldr x9, [x9, #48]
    b .Scount

// workerCount is the private admission query before creating a new
// process. Reclaim one idle worker only when all 16 slots are occupied.
.Sadmit:
    cmp x0, #16
    b.lo .Sdone
    adrp x9, .Sidle
    add x9, x9, :lo12:.Sidle
    mov x10, #16
.Sroom:
    ldr x11, [x9]
    cbnz x11, .Sevict
    add x9, x9, #24
    subs x10, x10, #1
    b.ne .Sroom
    ret
.Sevict:
    stp x0, x30, [sp, #-16]!
    mov x0, x9
    bl .Sdrop_idle
    ldp x0, x30, [sp], #16
    sub x0, x0, #1
    ret
.Sdrop_idle:
    ldr x9, [x0, #16]
    stp xzr, xzr, [x0]
    str xzr, [x0, #16]
    mov x0, x9
    b vc_socket_drop

// A child retains only its handler's Socket. Check membership before
// inspecting links outside the 40-byte loan.
vc_workerTake:
    core_length x0, x1
    cmp x1, #40
    b.ne .Linvalid
    adrp x11, .Sowners
    add x11, x11, :lo12:.Sowners
    ldr x12, [x11]
.Sfind:
    cbz x12, .Linvalid
    cmp x0, x12
    b.eq .Sfound
    ldr x12, [x12, #48]
    b .Sfind
.Sfound:
    mov x10, x0
    ldr x12, [x11]
    str x10, [x11]
.Sclose:
    cbz x12, .Sretain
    cmp x12, x10
    b.eq .Sskip
    ldrb w9, [x12, #4]
    cbz w9, .Sskip
    cmp w9, #5
    b.eq .Sskip
    ldr w0, [x12]
    mov x8, #57
    svc #0
.Sskip:
    ldr x12, [x12, #48]
    b .Sclose
.Sretain:
    stp x11, xzr, [x10, #40]
    adrp x9, .Sidle
    add x9, x9, :lo12:.Sidle
    mov x10, #16
.Sforget:
    str xzr, [x9], #24
    subs x10, x10, #1
    b.ne .Sforget
    mov x0, #1
    adrp x9, .Sworker
    str x0, [x9, :lo12:.Sworker]
    ret

vc_workerPoll:
    cbz x0, .Linvalid
    nonnegative_int x0
    core_length x1, x2
    span x1, x2, 4
    mov x2, #1                     // WNOHANG
    mov x3, #0
    invoke 260
vc_workerStop:
    cbz x0, .Linvalid
    nonnegative_int x0
    mov x9, x0
    mov x2, #1
.Swait:
    mov x0, x9
    mov x1, #0
    mov x3, #0
    mov x8, #260
    svc #0
    cmn x0, #4
    b.eq .Swait
    cbnz x0, .Sdone               // exited or not our child
    mov x0, x9
    mov x1, #9
    mov x8, #129
    svc #0
    mov x2, #0
    b .Swait

// Normal and fatal exits must both reap any unjoined children. No heap
// access or allocation here, and preserve the original exit status.
vc_socket_cleanup:
    stp x0, x30, [sp, #-32]!
    str x19, [sp, #16]
    adrp x19, .Sowners
    ldr x19, [x19, :lo12:.Sowners]
.Scleanup:
    cbz x19, .Sclean
    ldr w0, [x19, #36]
    cbz w0, .Scleanup_next
    bl vc_workerStop
.Scleanup_next:
    ldr x19, [x19, #48]
    b .Scleanup
.Sclean:
    ldr x19, [sp, #16]
    ldp x0, x30, [sp], #32
    ret
