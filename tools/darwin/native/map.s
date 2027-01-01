// Mapped files for fs_map.vel. native/search.s explains the kernel ABI.
//
// hook user_9600_fs_map .Nmap_whole
// hook user_9600_fs_mapSparse .Nmap_sparse
//
// Both functions take one path and no address, size or descriptor, so a
// caller cannot name memory here. Unusual inputs run the Vela body.
//
// A mapped Blob is an interior pointer into one extent that the collector
// in arena.s owns through an ordinary .Amaps descriptor:
//
//   base           anonymous page: 16 bytes unused, the path for a fault
//                  message, and the Blob length in the last word
//   base + 16384   whole pages of the file, private and read only (payload)
//   then           anonymous page: a copy of the last partial page, zeroes
//
// The collector marks interior pointers and unmaps whole extents, so it
// needs no change. It only refills a dead extent whose size equals that of
// a new buffer. Buffers use multiples of 64 KiB and these extents never
// do, so a file mapping is never cleared or reused.
.bss
.p2align 3
.Nmap_guarded:
    .skip 8
.Nmap_previous:                         // struct sigaction
    .skip 16

.section .rodata
.p2align 3
    .quad .Nmap_not_file_end - .Nmap_not_file
.Nmap_not_file:
    .ascii ": Not a regular file"
.Nmap_not_file_end:
.p2align 3
    .quad .Nmap_full_end - .Nmap_full
.Nmap_full:
    .ascii ": Too much file data is mapped"
.Nmap_full_end:
.p2align 3
    .quad .Nmap_lost_end - .Nmap_lost_text
.Nmap_lost_text:
    .ascii ": Mapped file can no longer be read"
.Nmap_lost_end:

.text
.p2align 2
.Nmap_sparse:
    mov x1, #1
    b .Nmap_open
.Nmap_whole:
    mov x1, #0
.Nmap_open:
    // x19 path, x20 descriptor, x21 size, x22 base or buffer, x23 extent,
    // x24 sparse, x25 bytes in whole file pages, x26 collected already.
    // sp + 0 holds variadic arguments, 16 a struct stat, 160 the path.
    stp x29, x30, [sp, #-80]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    sub sp, sp, #1184
    mov x19, x0
    mov x24, x1
    mov x26, #0
    tbnz x0, #63, .Nmap_ordinary
    ldur x9, [x0, #-8]
    sub x10, x9, #1
    cmp x10, #1023                  // 1 to 1023 bytes and a NUL
    b.hs .Nmap_ordinary
    add x10, sp, #160
    strb wzr, [x10, x9]
.Nmap_copy_path:
    subs x9, x9, #1
    b.lo .Nmap_try_open
    ldrb w11, [x19, x9]
    cbz w11, .Nmap_ordinary
    strb w11, [x10, x9]
    b .Nmap_copy_path
.Nmap_try_open:
    add x0, sp, #160
    mov w1, #4                      // NONBLOCK: never wait on a pipe
    movk w1, #0x102, lsl #16        // CLOEXEC | NOCTTY
    bl _open
    tbz w0, #31, .Nmap_opened
    bl ___error
    ldr w9, [x0]
    cmp w9, #4
    b.eq .Nmap_try_open
    b .Nmap_ordinary                        // the Vela body names the error
.Nmap_opened:
    mov w20, w0
    add x1, sp, #16
    bl _fstat
    cbnz w0, .Nmap_close_ordinary
    ldrh w9, [sp, #20]
    and w9, w9, #0xf000
    cmp w9, #0x8000
    b.ne .Nmap_refuse
    ldr x21, [sp, #112]
    sub x9, x21, #1
    mov x10, #0x40000000            // at most 1 GiB, like any other buffer
    cmp x9, x10
    b.hs .Nmap_close_ordinary               // also an empty file
    // Below 1 MiB a copy into the arena is as fast as a mapping.
    cmp x21, #256, lsl #12
    b.lo .Nmap_read
    and x25, x21, #-16384
    add x23, x25, #8, lsl #12       // one page before, one page after
    tst x23, #0xffff
    b.ne .Nmap_budget
    add x23, x23, #4, lsl #12       // never the extent of a buffer

// Collect on the limits of arena.s. Live files may use at most 3 of its 4 GiB
// of address space, which leaves room for buffers.
.Nmap_budget:
    adrp x16, .Amaps
    add x16, x16, :lo12:.Amaps
    ldp x9, x10, [x16, #-24]
    ldur x11, [x16, #-8]
    cmp x9, #4096
    b.hs .Nmap_over
    add x10, x10, x23
    mov x12, #0xc0000000
    cmp x10, x12
    b.hi .Nmap_over
    cbnz x26, .Nmap_reserve
    mov x12, #134217728
    cmp x11, x12
    b.hs .Nmap_over

.Nmap_reserve:
    mov x0, #0
    mov x1, x23
    mov w2, #3                      // PROT_READ | PROT_WRITE
    mov w3, #0x1002                 // MAP_ANON | MAP_PRIVATE
    mov w4, #-1
    mov x5, #0
    bl _mmap
    cmn x0, #1
    b.eq .Nmap_read
    mov x22, x0
    // A private mapping is the point of no return for other writers. On
    // macOS later writes and truncations leave its pages as they were.
    add x0, x22, #4, lsl #12
    mov x1, x25
    mov w2, #1                      // PROT_READ
    mov w3, #0x12                   // MAP_PRIVATE | MAP_FIXED
    mov w4, w20
    mov x5, #0
    bl _mmap
    cmn x0, #1
    b.eq .Nmap_unmap_read
    // The file may have shrunk before the mapping existed.
    mov w0, w20
    add x1, sp, #16
    bl _fstat
    cbnz w0, .Nmap_unmap_read
    ldr x9, [sp, #112]
    cmp x9, x21
    b.lt .Nmap_unmap_read
    mov x26, x25
.Nmap_tail:
    subs x2, x21, x26
    b.eq .Nmap_advise
    mov w0, w20
    add x1, x22, x26
    add x1, x1, #4, lsl #12
    mov x3, x26
    bl _pread
    cmp x0, #0
    b.gt .Nmap_tail_more
    b.eq .Nmap_unmap_read
    bl ___error
    ldr w9, [x0]
    cmp w9, #4
    b.eq .Nmap_tail
    b .Nmap_unmap_read
.Nmap_tail_more:
    add x26, x26, x0
    b .Nmap_tail

// Most programs read the whole file. F_RDADVISE starts reading all of it
// at once. MADV_WILLNEED then maps every page in one call, which costs a
// third of taking the faults one at a time. Both are only hints.
.Nmap_advise:
    cbnz x24, .Nmap_adopt
    add x9, sp, #16
    str xzr, [x9]                   // struct radvisory: offset, then int count
    str x25, [x9, #8]
    str x9, [sp]
    mov w0, w20
    mov w1, #44                     // F_RDADVISE
    bl _fcntl
    add x0, x22, #4, lsl #12
    mov x1, x25
    mov w2, #3                      // MADV_WILLNEED
    bl _madvise
.Nmap_adopt:
    bl .Nmap_guard
    mov w0, w20
    bl _close
    // Keep the path beside the data for the message of a failed page.
    ldur x9, [x19, #-8]
    str x9, [x22, #16]
    add x10, x22, #24
.Nmap_keep_path:
    sub x9, x9, #1
    ldrb w11, [x19, x9]
    strb w11, [x10, x9]
    cbnz x9, .Nmap_keep_path
    add x0, x22, #4, lsl #12
    stur x21, [x0, #-8]
    // Insert the descriptor in address order, as .Amap_install does.
    adrp x16, .Amaps
    add x16, x16, :lo12:.Amaps
    ldp x17, x10, [x16, #-24]
    ldur x11, [x16, #-8]
    add x10, x10, x23
    // A collection scans the arena, while a dead file mapping only keeps
    // clean pages. Collect after 128 MiB of files plus 8 times the arena
    // in use, by counting fewer bytes towards the limit that buffers share.
    adrp x12, .Kused
    ldr x12, [x12, :lo12:.Kused]
    mov x13, #134217728
    add x12, x13, x12, lsl #3
    lsl x13, x23, #27
    udiv x12, x13, x12
    add x11, x11, x12
    add x12, x17, #1
    stp x12, x10, [x16, #-24]
    stur x11, [x16, #-8]
    add x9, x22, #16
    add x11, x16, x17, lsl #4
.Nmap_insert:
    cmp x11, x16
    b.eq .Nmap_insert_here
    ldp x12, x13, [x11, #-16]
    cmp x12, x9
    b.lo .Nmap_insert_here
    stp x12, x13, [x11]
    sub x11, x11, #16
    b .Nmap_insert
.Nmap_insert_here:
    stp x9, x23, [x11]
.Nmap_answer:
    bl .Nmap_leave
    b vc_success

.Nmap_over:
    cbnz x26, .Nmap_full_error
    mov x26, #1
    bl .Nmap_collect
    b .Nmap_budget
.Nmap_full_error:
    mov w0, w20
    bl _close
    adrp x1, .Nmap_full
    add x1, x1, :lo12:.Nmap_full
    b .Nmap_failure
.Nmap_refuse:
    mov w0, w20
    bl _close
    adrp x1, .Nmap_not_file
    add x1, x1, :lo12:.Nmap_not_file
.Nmap_failure:
    mov x0, x19
    bl vc_plus
    bl .Nmap_leave
    b vc_failure

.Nmap_unmap_read:
    mov x0, x22
    mov x1, x23
    bl _munmap
// Copy a small file, or one that cannot be mapped. The collector may run
// inside vc_bytes only. It sees x19 in the frame that it saves.
.Nmap_read:
    mov x0, x21
    bl vc_bytes
    mov x22, x0
    mov x26, #0
.Nmap_read_more:
    subs x2, x21, x26
    b.eq .Nmap_read_done
    mov w0, w20
    add x1, x22, x26
    mov x3, x26
    bl _pread
    cmp x0, #0
    b.eq .Nmap_read_done                // shorter than it was
    b.lt .Nmap_read_error
    add x26, x26, x0
    b .Nmap_read_more
.Nmap_read_error:
    bl ___error
    ldr w9, [x0]
    cmp w9, #4
    b.eq .Nmap_read_more
.Nmap_close_ordinary:
    mov w0, w20
    bl _close
.Nmap_ordinary:
    mov x0, x19
    cbnz x24, .Nmap_ordinary_sparse
    bl .Nmap_leave
    b .Nmap_whole_body
.Nmap_ordinary_sparse:
    bl .Nmap_leave
    b .Nmap_sparse_body
.Nmap_read_done:
    stur x26, [x22, #-8]
    mov w0, w20
    bl _close
    mov x0, x22
    b .Nmap_answer

// Unwind the frame of .Nmap_open, keeping x0 and x1. The return address of
// this call moves to x9, since x30 belongs to the Vela caller again.
.Nmap_leave:
    mov x9, x30
    mov sp, x29
    ldp x25, x26, [sp, #64]
    ldp x23, x24, [sp, #48]
    ldp x21, x22, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #80
    br x9

// Run one ordinary collection. Enter arena.s with the frame and registers
// of .Asave for an 8-byte request, just past its decision to collect. The
// block it returns is garbage.
.Nmap_collect:
    mov x0, #8
    stp x0, x1, [sp, #-256]!
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    stp x6, x7, [sp, #48]
    stp x8, x9, [sp, #64]
    stp x10, x11, [sp, #80]
    stp x12, x13, [sp, #96]
    stp x14, x15, [sp, #112]
    stp x16, x17, [sp, #128]
    stp xzr, x19, [sp, #144]
    stp x20, x21, [sp, #160]
    stp x22, x23, [sp, #176]
    stp x24, x25, [sp, #192]
    stp x26, x27, [sp, #208]
    stp x28, x29, [sp, #224]
    stp x30, xzr, [sp, #240]
    mov x19, #274                   // the exact bin of a 32-byte block
    mov x20, #32
    adrp x21, .Kused
    add x21, x21, :lo12:.Kused
    adrp x22, .Kcapacity
    ldr x22, [x22, :lo12:.Kcapacity]
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    adrp x27, .Abins
    add x27, x27, :lo12:.Abins
    b .Acollect

// A page of a mapped file can still fail to load: a disk error, a volume
// that went away, or a file on a server that got shorter. macOS reports
// that as SIGBUS. Install one handler with the first mapping.
.Nmap_guard:
    adrp x9, .Nmap_guarded
    add x9, x9, :lo12:.Nmap_guarded
    ldr x10, [x9]
    cbnz x10, .Nmap_guard_done
    mov x10, #1
    str x10, [x9]
    stp x29, x30, [sp, #-32]!
    adrp x10, .Nmap_fault
    add x10, x10, :lo12:.Nmap_fault
    mov x11, #0x4100000000          // no mask, SA_SIGINFO | SA_ONSTACK
    stp x10, x11, [sp, #16]
    mov w0, #10                     // SIGBUS
    add x1, sp, #16
    add x2, x9, #8
    bl _sigaction
    ldp x29, x30, [sp], #32
.Nmap_guard_done:
    ret

// x1 = siginfo, x2 = ucontext. Claim only a fault in the payload of a
// mapped file. Resume the program in .Nmap_lost, outside the handler.
.Nmap_fault:
    ldr x9, [x1, #24]               // si_addr
    adrp x10, .Amaps
    add x10, x10, :lo12:.Amaps
    ldur x11, [x10, #-24]
.Nmap_fault_next:
    cbz x11, .Nmap_unrelated
    ldp x12, x13, [x10], #16
    sub x11, x11, #1
    and x13, x13, #-2
    tst x13, #0xffff
    b.eq .Nmap_fault_next               // a buffer
    sub x12, x12, #16
    sub x14, x9, x12
    sub x14, x14, #4, lsl #12
    sub x13, x13, #4, lsl #12
    cmp x14, x13
    b.hs .Nmap_fault_next
    ldr x15, [x2, #48]              // uc_mcontext
    str x12, [x15, #16]             // x0
    adrp x14, .Nmap_lost
    add x14, x14, :lo12:.Nmap_lost
    str x14, [x15, #272]            // pc
    ret
// Put the previous action back. A real fault happens again under it when
// this returns. A signal sent by kill has no address and is sent again.
.Nmap_unrelated:
    stp x29, x30, [sp, #-32]!
    str x9, [sp, #16]
    adrp x1, .Nmap_guarded
    add x1, x1, :lo12:.Nmap_guarded
    str xzr, [x1], #8
    mov x2, #0
    mov w0, #10
    bl _sigaction
    ldr x9, [sp, #16]
    cbnz x9, .Nmap_unrelated_done
    bl _getpid
    mov w1, #10
    bl _kill
.Nmap_unrelated_done:
    ldp x29, x30, [sp], #32
    ret

.Nmap_lost:
    ldr x2, [x0, #16]
    add x1, x0, #24
    mov x0, #2
    mov x8, #64                     // write the path
    svc #0
    adrp x1, .Nmap_lost_text
    add x1, x1, :lo12:.Nmap_lost_text
    mov x0, #2
    bl .Kline
    b vc_trap
