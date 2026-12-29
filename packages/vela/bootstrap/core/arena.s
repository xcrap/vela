// Non-moving bootstrap arena. Replace the vc_bytes / .Kallocate block
// in kernel.s. A block starts with a 32-bit physical size and flags, a
// 32-bit marking link, then the existing 64-bit length at payload - 8.
// Physical extents are multiples of 16, including at least one spare
// zero byte after the payload. Only the allocator writes the first word.
// A free block has flags 0 and uses its length slot as its next link.
// Flag 1 is allocated, flag 2 marks a reachable allocation during GC.
.bss
.p2align 3
.Abins:
    .skip 2304
.Alimit:
    .skip 8    // soft bump limit at .Abins + 2304
// At collection time, each aligned 128-byte chunk records the offset
// of the block containing its first byte. At most four 32-byte blocks
// follow it within that chunk. 224 MiB / 128 * 4 = 7 MiB.
.Aindex:
    .skip 7340032

.text
vc_bytes:
.Kwords_allocate:
.Kallocate:
    // The entire caller register state and active stack are roots. Do
    // this before using any registers, including caller-saved scratch.
    stp x0, x1, [sp, #-256]!
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    stp x6, x7, [sp, #48]
    stp x8, x9, [sp, #64]
    stp x10, x11, [sp, #80]
    stp x12, x13, [sp, #96]
    stp x14, x15, [sp, #112]
    stp x16, x17, [sp, #128]
    stp x18, x19, [sp, #144]
    stp x20, x21, [sp, #160]
    stp x22, x23, [sp, #176]
    stp x24, x25, [sp, #192]
    stp x26, x27, [sp, #208]
    stp x28, x29, [sp, #224]
    stp x30, xzr, [sp, #240]

    adds x20, x0, #32
    b.cs vc_trap
    and x20, x20, #-16
    adrp x21, .Kused
    add x21, x21, :lo12:.Kused
    adrp x22, .Kcapacity
    ldr x22, [x22, :lo12:.Kcapacity]
    mov x9, #234881024
    cmp x22, x9
    b.hi vc_trap
    cmp x20, x22
    b.hi vc_trap
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    adrp x27, .Abins
    add x27, x27, :lo12:.Abins
    mov x28, #0

// Try matching holes before consuming the contiguous tail. Bins are
// exact for sizes below 4 KiB to avoid repeatedly searching through
// smaller strings. Larger sizes use the leading zero count. In both
// cases a lower bin index holds larger blocks.
// Collect before the arena fills to leave room for growing arrays even
// when alternating long-lived small objects and temporary buffers.
    mov x19, #276
    sub x19, x19, x20, lsr #4
    cmp x20, #4096
    b.lo .Aready
    clz w19, w20
.Aready:
    add x10, x27, x19, lsl #3
    ldr x0, [x10]
    cbz x0, .Abump
    ldr w11, [x0]
    cmp x11, x20
    b.hs .Aremove
.Abump:
    ldr x9, [x21]
    add x10, x9, x20
    cmp x10, x22
    b.hi .Afull
    cbnz x28, .Aextend
    cbz x9, .Aextend
    ldr x11, [x27, #2304]
    cbnz x11, .Acheck
    // Use one eighth of the arena before the first collection.
    lsr x11, x22, #3
.Acheck:
    cmp x10, x11
    b.hi .Aholes
.Aextend:
    str x10, [x21]
    add x0, x23, x9
    b .Aallocate
.Afull:
    cbnz x28, vc_trap
.Aholes:
    mov x9, x19
.Abin:
    add x10, x27, x9, lsl #3
.Afind:
    ldr x0, [x10]
    cbz x0, .Anext_bin
    ldr w11, [x0]
    cmp x11, x20
    b.hs .Aremove
    add x10, x0, #8
    b .Afind
.Anext_bin:
    subs x9, x9, #1
    b.hs .Abin
    cbnz x28, .Abump
    b .Acollect

.Aremove:
    ldr x12, [x0, #8]
    str x12, [x10]
    sub x12, x11, x20
    cmp x12, #32
    b.lo .Awhole
    add x13, x0, x20
    bl .Afree
    b .Aallocate
.Awhole:
    mov x20, x11
.Aallocate:
    orr x9, x20, #1
    ldr x10, [sp]
    stp x9, x10, [x0]
    add x0, x0, #16
    // Recycled storage includes the previous contents, alignment
    // padding and possibly old interior headers. Clear all of it.
    sub x9, x20, #16
    mov x10, x0
.Azero:
    stp xzr, xzr, [x10], #16
    subs x9, x9, #16
    b.ne .Azero

    ldr x1, [sp, #8]
    ldp x2, x3, [sp, #16]
    ldp x4, x5, [sp, #32]
    ldp x6, x7, [sp, #48]
    ldp x8, x9, [sp, #64]
    ldp x10, x11, [sp, #80]
    ldp x12, x13, [sp, #96]
    ldp x14, x15, [sp, #112]
    ldp x16, x17, [sp, #128]
    ldp x18, x19, [sp, #144]
    ldp x20, x21, [sp, #160]
    ldp x22, x23, [sp, #176]
    ldp x24, x25, [sp, #192]
    ldp x26, x27, [sp, #208]
    ldp x28, x29, [sp, #224]
    ldr x30, [sp, #240]
    add sp, sp, #256
    ret

// Insert a free extent of x12 bytes at x13. x14 and x15 are scratch.
.Afree:
    mov x14, #276
    sub x14, x14, x12, lsr #4
    cmp x12, #4096
    b.lo .Ainsert
    clz w14, w12
.Ainsert:
    ldr x15, [x27, x14, lsl #3]
    stp x12, x15, [x13]
    str x13, [x27, x14, lsl #3]
    ret

// Build the lookup index from trusted block boundaries, never from a
// candidate pointer. A pointer may refer to a field or even to an
// unaligned byte within an allocation. View descriptors carry bit 63.
.Acollect:
    mov x28, #1
    adrp x25, .Aindex
    add x25, x25, :lo12:.Aindex
    ldr x4, [x21]
    add x24, x23, x4
    mov x5, #0
    mov x6, #0
.Ablock:
    cmp x5, x4
    b.eq .Aroots
    ldr w9, [x23, x5]
    and x9, x9, #-16
    cmp x9, #32
    b.lo vc_trap
    add x10, x5, x9
    cmp x10, x4
    b.hi vc_trap
.Achunk:
    cmp x6, x10
    b.hs .Anext_block
    lsr x11, x6, #7
    str w5, [x25, x11, lsl #2]
    add x6, x6, #128
    b .Achunk
.Anext_block:
    mov x5, x10
    b .Ablock

// The work list contains payload offsets, with zero meaning empty. Its
// links occupy the reserved upper half of the physical size word. Cycles
// cannot enqueue a block twice, and depth does not consume stack.
.Aroots:
    mov x26, #0
    mov x0, sp
    adrp x1, .Kargs
    ldr x1, [x1, :lo12:.Kargs]
    bl .Ascan
    adrp x0, .Kblobs
    add x0, x0, :lo12:.Kblobs
    adrp x1, .Kblobs_end
    add x1, x1, :lo12:.Kblobs_end
    bl .Ascan
.Apending:
    cbz x26, .Asweep
    add x0, x23, x26
    ldur w26, [x0, #-12]
    ldur w9, [x0, #-16]
    and x9, x9, #-16
    sub x9, x9, #16
    add x1, x0, x9
    bl .Ascan
    b .Apending

// Scan aligned machine words in [x0, x1). Reject non-pointers, pointers
// into free blocks, and header addresses. False positives can retain
// objects but can never cause a write to arbitrary candidate bytes.
.Ascan:
    cmp x0, x1
    b.hs .Ascanned
    ldr x2, [x0], #8
    and x2, x2, #0x7fffffffffffffff
    cmp x2, x23
    b.lo .Ascan
    cmp x2, x24
    b.hs .Ascan
    sub x3, x2, x23
    lsr x4, x3, #7
    ldr w5, [x25, x4, lsl #2]
    add x5, x23, x5
.Alocate:
    ldr w6, [x5]
    and x7, x6, #-16
    add x8, x5, x7
    cmp x2, x8
    b.lo .Acandidate
    mov x5, x8
    b .Alocate
.Acandidate:
    tbz x6, #0, .Ascan
    tbnz x6, #1, .Ascan
    sub x7, x2, x5
    cmp x7, #16
    b.lo .Ascan
    orr w6, w6, #2
    str w6, [x5]
    str w26, [x5, #4]
    sub x26, x5, x23
    add x26, x26, #16
    b .Ascan
.Ascanned:
    ret

// Each gap between successive live blocks becomes one free extent.
// A trailing gap goes back to the contiguous tail instead of a bin.
.Asweep:
    mov x9, x27
    mov x10, #144
.Aclear_bins:
    stp xzr, xzr, [x9], #16
    subs x10, x10, #1
    b.ne .Aclear_bins
    mov x4, x23
    mov x5, x23
.Asweep_block:
    cmp x5, x24
    b.eq .Aswept
    ldr w6, [x5]
    and x7, x6, #-16
    add x8, x5, x7
    tbz x6, #1, .Asweep_next
    orr x7, x7, #1
    str x7, [x5]
    subs x12, x5, x4
    b.eq .Alive
    mov x13, x4
    bl .Afree
.Alive:
    mov x4, x8
.Asweep_next:
    mov x5, x8
    b .Asweep_block
.Aswept:
    sub x4, x4, x23
    str x4, [x21]
    // Allow another 1/32 of the arena at the tail before trying all
    // bins again. The hard physical bound is checked independently.
    add x9, x4, x22, lsr #5
    str x9, [x27, #2304]
    b .Aholes
