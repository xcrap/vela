// Mapped files for fs_map.vel. native/search.s explains the kernel ABI.
//
// hook user_9600_fs_map .Emap
// hook user_9600_fs_mapSparse .Esparse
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
.Eguarded:
    .skip 8
.Eprevious:                         // struct sigaction
    .skip 16

.section .rodata
.p2align 3
    .quad .Enot_file_end - .Enot_file
.Enot_file:
    .ascii ": Not a regular file"
.Enot_file_end:
.p2align 3
    .quad .Efull_end - .Efull
.Efull:
    .ascii ": Too much file data is mapped"
.Efull_end:
.p2align 3
    .quad .Elost_end - .Elost_text
.Elost_text:
    .ascii ": Mapped file can no longer be read"
.Elost_end:

.text
.p2align 2
.Esparse:
    mov x1, #1
    b .Eopen
.Emap:
    mov x1, #0
.Eopen:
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
    tbnz x0, #63, .Ebody
    ldur x9, [x0, #-8]
    sub x10, x9, #1
    cmp x10, #1023                  // 1 to 1023 bytes and a NUL
    b.hs .Ebody
    add x10, sp, #160
    strb wzr, [x10, x9]
.Ecopy_path:
    subs x9, x9, #1
    b.lo .Etry_open
    ldrb w11, [x19, x9]
    cbz w11, .Ebody
    strb w11, [x10, x9]
    b .Ecopy_path
.Etry_open:
    add x0, sp, #160
    mov w1, #4                      // NONBLOCK: never wait on a pipe
    movk w1, #0x102, lsl #16        // CLOEXEC | NOCTTY
    bl _open
    tbz w0, #31, .Eopened
    bl ___error
    ldr w9, [x0]
    cmp w9, #4
    b.eq .Etry_open
    b .Ebody                        // the Vela body names the error
.Eopened:
    mov w20, w0
    add x1, sp, #16
    bl _fstat
    cbnz w0, .Eclose_body
    ldrh w9, [sp, #20]
    and w9, w9, #0xf000
    cmp w9, #0x8000
    b.ne .Erefuse
    ldr x21, [sp, #112]
    sub x9, x21, #1
    mov x10, #0x40000000            // at most 1 GiB, like any other buffer
    cmp x9, x10
    b.hs .Eclose_body               // also an empty file
    // Below 1 MiB a copy into the arena is as fast as a mapping.
    cmp x21, #256, lsl #12
    b.lo .Eread
    and x25, x21, #-16384
    add x23, x25, #8, lsl #12       // one page before, one page after
    tst x23, #0xffff
    b.ne .Ebudget
    add x23, x23, #4, lsl #12       // never the extent of a buffer

// Collect when arena.s would. Live files may use at most 3 of its 4 GiB
// of address space, which leaves room for buffers.
.Ebudget:
    adrp x16, .Amaps
    add x16, x16, :lo12:.Amaps
    ldp x9, x10, [x16, #-24]
    ldur x11, [x16, #-8]
    cmp x9, #4096
    b.hs .Eover
    add x10, x10, x23
    mov x12, #0xc0000000
    cmp x10, x12
    b.hi .Eover
    cbnz x26, .Ereserve
    mov x12, #134217728
    cmp x11, x12
    b.hs .Eover

.Ereserve:
    mov x0, #0
    mov x1, x23
    mov w2, #3                      // PROT_READ | PROT_WRITE
    mov w3, #0x1002                 // MAP_ANON | MAP_PRIVATE
    mov w4, #-1
    mov x5, #0
    bl _mmap
    cmn x0, #1
    b.eq .Eread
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
    b.eq .Eunmap_read
    // The file may have shrunk before the mapping existed.
    mov w0, w20
    add x1, sp, #16
    bl _fstat
    cbnz w0, .Eunmap_read
    ldr x9, [sp, #112]
    cmp x9, x21
    b.lt .Eunmap_read
    mov x26, x25
.Etail:
    subs x2, x21, x26
    b.eq .Eadvise
    mov w0, w20
    add x1, x22, x26
    add x1, x1, #4, lsl #12
    mov x3, x26
    bl _pread
    cmp x0, #0
    b.gt .Etail_more
    b.eq .Eunmap_read
    bl ___error
    ldr w9, [x0]
    cmp w9, #4
    b.eq .Etail
    b .Eunmap_read
.Etail_more:
    add x26, x26, x0
    b .Etail

// Most programs read the whole file. F_RDADVISE starts reading all of it
// at once. MADV_WILLNEED then maps every page in one call, which costs a
// third of taking the faults one at a time. Both are only hints.
.Eadvise:
    cbnz x24, .Eadopt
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
.Eadopt:
    bl .Eguard
    mov w0, w20
    bl _close
    // Keep the path beside the data for the message of a failed page.
    ldur x9, [x19, #-8]
    str x9, [x22, #16]
    add x10, x22, #24
.Ekeep_path:
    sub x9, x9, #1
    ldrb w11, [x19, x9]
    strb w11, [x10, x9]
    cbnz x9, .Ekeep_path
    add x0, x22, #4, lsl #12
    stur x21, [x0, #-8]
    // Insert the descriptor in address order, as .Amap_install does.
    adrp x16, .Amaps
    add x16, x16, :lo12:.Amaps
    ldp x17, x10, [x16, #-24]
    ldur x11, [x16, #-8]
    add x10, x10, x23
    add x11, x11, x23
    add x12, x17, #1
    stp x12, x10, [x16, #-24]
    stur x11, [x16, #-8]
    add x9, x22, #16
    add x11, x16, x17, lsl #4
.Einsert:
    cmp x11, x16
    b.eq .Einsert_here
    ldp x12, x13, [x11, #-16]
    cmp x12, x9
    b.lo .Einsert_here
    stp x12, x13, [x11]
    sub x11, x11, #16
    b .Einsert
.Einsert_here:
    stp x9, x23, [x11]
.Eanswer:
    bl .Eleave
    b vc_success

.Eover:
    cbnz x26, .Efull_error
    mov x26, #1
    bl .Ecollect
    b .Ebudget
.Efull_error:
    mov w0, w20
    bl _close
    adrp x1, .Efull
    add x1, x1, :lo12:.Efull
    b .Efailure
.Erefuse:
    mov w0, w20
    bl _close
    adrp x1, .Enot_file
    add x1, x1, :lo12:.Enot_file
.Efailure:
    mov x0, x19
    bl vc_plus
    bl .Eleave
    b vc_failure

.Eunmap_read:
    mov x0, x22
    mov x1, x23
    bl _munmap
// Copy a small file, or one that cannot be mapped. The collector may run
// inside vc_bytes only. It sees x19 in the frame that it saves.
.Eread:
    mov x0, x21
    bl vc_bytes
    mov x22, x0
    mov x26, #0
.Eread_more:
    subs x2, x21, x26
    b.eq .Eread_done
    mov w0, w20
    add x1, x22, x26
    mov x3, x26
    bl _pread
    cmp x0, #0
    b.eq .Eread_done                // shorter than it was
    b.lt .Eread_error
    add x26, x26, x0
    b .Eread_more
.Eread_error:
    bl ___error
    ldr w9, [x0]
    cmp w9, #4
    b.eq .Eread_more
.Eclose_body:
    mov w0, w20
    bl _close
.Ebody:
    mov x0, x19
    cbnz x24, .Ebody_sparse
    bl .Eleave
    b .Emap_body
.Ebody_sparse:
    bl .Eleave
    b .Esparse_body
.Eread_done:
    stur x26, [x22, #-8]
    mov w0, w20
    bl _close
    mov x0, x22
    b .Eanswer

// Unwind the frame of .Eopen, keeping x0 and x1. The return address of
// this call moves to x9, since x30 belongs to the Vela caller again.
.Eleave:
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
.Ecollect:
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
.Eguard:
    adrp x9, .Eguarded
    add x9, x9, :lo12:.Eguarded
    ldr x10, [x9]
    cbnz x10, .Eguard_done
    mov x10, #1
    str x10, [x9]
    stp x29, x30, [sp, #-32]!
    adrp x10, .Efault
    add x10, x10, :lo12:.Efault
    mov x11, #0x4100000000          // no mask, SA_SIGINFO | SA_ONSTACK
    stp x10, x11, [sp, #16]
    mov w0, #10                     // SIGBUS
    add x1, sp, #16
    add x2, x9, #8
    bl _sigaction
    ldp x29, x30, [sp], #32
.Eguard_done:
    ret

// x1 = siginfo, x2 = ucontext. Claim only a fault in the payload of a
// mapped file. Resume the program in .Elost, outside the handler.
.Efault:
    ldr x9, [x1, #24]               // si_addr
    adrp x10, .Amaps
    add x10, x10, :lo12:.Amaps
    ldur x11, [x10, #-24]
.Efault_next:
    cbz x11, .Eunrelated
    ldp x12, x13, [x10], #16
    sub x11, x11, #1
    and x13, x13, #-2
    tst x13, #0xffff
    b.eq .Efault_next               // a buffer
    sub x12, x12, #16
    sub x14, x9, x12
    sub x14, x14, #4, lsl #12
    sub x13, x13, #4, lsl #12
    cmp x14, x13
    b.hs .Efault_next
    ldr x15, [x2, #48]              // uc_mcontext
    str x12, [x15, #16]             // x0
    adrp x14, .Elost
    add x14, x14, :lo12:.Elost
    str x14, [x15, #272]            // pc
    ret
// Put the previous action back. A real fault happens again under it when
// this returns. A signal sent by kill has no address and is sent again.
.Eunrelated:
    stp x29, x30, [sp, #-32]!
    str x9, [sp, #16]
    adrp x1, .Eguarded
    add x1, x1, :lo12:.Eguarded
    str xzr, [x1], #8
    mov x2, #0
    mov w0, #10
    bl _sigaction
    ldr x9, [sp, #16]
    cbnz x9, .Eunrelated_done
    bl _getpid
    mov w1, #10
    bl _kill
.Eunrelated_done:
    ldp x29, x30, [sp], #32
    ret

.Elost:
    ldr x2, [x0, #16]
    add x1, x0, #24
    mov x0, #2
    bl .Kwrite
    adrp x1, .Elost_text
    add x1, x1, :lo12:.Elost_text
    mov x0, #2
    bl .Kline
    b vc_trap
