// Non-moving bootstrap arena for kernel.s. Large pointer-free byte
// buffers use separate anonymous mappings. A block inside the arena
// starts with a 32-bit physical size and flags, a
// 32-bit marking link, then the existing 64-bit length at payload - 8.
// Physical extents are multiples of 16, including at least one spare
// zero byte after the payload. Only the allocator writes the first word.
// A free block has flags 0 and uses its length slot as its next link.
// Flag 1 is allocated, flag 2 marks a reachable allocation during GC.
.bss
.p2align 3
// Slots 0..274 hold the free chains. At offsets 2200..2216 cache a
// minimum request, bin address and size class floor for repeated splits
// of the same large hole. Zero minimum disables this shortcut.
// At offset 2240, five words
// record nonempty slots, with bit (i % 64) in word (i / 64) for bin i.
// Collection clears both the heads and their bits before rebuilding.
.Abins:
    .skip 2304
.Alimit:
    .skip 8    // soft bump limit at .Abins + 2304
.Adirty_end:
    .skip 8    // highest pre-sweep end address at .Abins + 2312
// At collection time, each aligned 128-byte chunk records the offset
// of the block containing its first byte. At most four 32-byte blocks
// follow it within that chunk. 224 MiB / 128 * 4 = 7 MiB.
.Aindex:
    .skip 7340032
// For each 64 KiB of arena, remember the lowest marked payload
// whose header starts in that region. Zero means no survivor.
// 224 MiB / 64 KiB * 4 = 14 KiB.
.Afirst:
    .skip 14336

// Large byte buffers are pointer-free and may be sparsely touched, as
// in HTTP/2 and HTTP/3 stream windows. Only the small descriptor table
// is scanned. It holds up to 4096 sorted [payload, extent | mark] pairs.
// The three words before the table are active count, active virtual
// bytes and virtual bytes allocated since collection. A separate pair
// can hold one dead [payload, extent] across ordinary collections.
.p2align 3
.Amap_spare:
    .skip 16
.Amap_count:
    .skip 8
.Amap_total:
    .skip 8
.Amap_since:
    .skip 8
.Amaps:
    .skip 65536

.text
// A small request cannot require a separate mapping. Try the contiguous
// tail without spilling every collector root. Restore the four scratch
// registers before entering the ordinary allocator, even on a miss.
.Kwords_allocate:
    cmp x0, #4064
    b.lo .Afast
.Awords:
    stp x0, x1, [sp, #-256]!
    mov x1, #0
    b .Asave
vc_bytes:
.Kallocate:
    cmp x0, #4064
    b.lo .Afast
    stp x0, x1, [sp, #-256]!
    mov x1, #1
    b .Asave

// Only internal writers that initialize every logical byte before
// any other call may use this entry. Ordinary buffers keep vc_bytes.
// Small requests follow the normal allocator, including zero fill.
.Aoverwrite_bytes_v1:
    cmp x0, #256, lsl #12
    b.lo vc_bytes
    stp x0, x1, [sp, #-256]!
    mov x1, #2
    b .Asave

// The same for 4 KiB to 1 GiB. Below 1 MiB only the padding behind the
// last byte is cleared. From there on, return zero if no mapping is
// available even after a collection.
.Atry_bytes_v1:
    stp x0, x1, [sp, #-256]!
    mov x1, #3
    b .Asave

// Reserve a vector header and its small buffer together. x0 holds the
// logical capacity, x9 the checked byte count. Bit 63 tags this probe
// only until the two independent block headers have been installed.
// The probe never collects. A miss returns zero so the caller can use
// separate holes, collect or request a large byte mapping as usual.
// The v1 pair layout and entry ABI are shared with native/x86arena.vel.
.Avector_tail_v1:
.Kvector_pair:
    cmp x9, #4016
    b.hs .Apair_miss
    stp x1, x2, [sp, #-32]!
    stp x9, x10, [sp, #16]
    add x1, x9, #80
    orr x0, x0, #0x8000000000000000
    b .Aalign
// The v1 small-array layout is shared with native/x86arena.vel.
.Aword_tail_v1:
.Afast:
    stp x1, x2, [sp, #-32]!
    stp x9, x10, [sp, #16]
    add x1, x0, #32
.Aalign:
    and x1, x1, #-16
    // Keep exact-size holes ahead of the tail, as in .Aready.
    adrp x10, .Abins
    add x10, x10, :lo12:.Abins
    ldr x2, [x10, #2200]
    cbnz x2, .Acarve
.Aprobe:
    mov x2, #276
    sub x2, x2, x1, lsr #4
    ldr x9, [x10, x2, lsl #3]
    cbnz x9, .Aexact
    // Zero until the slow path has checked capacity. Both stored
    // limits are bounded by capacity, and the sum fits in 32 bits.
    ldr x10, [x10, #2304]
    adrp x9, .Kused
    ldr x2, [x9, :lo12:.Kused]
    add x2, x2, x1
    cmp x2, x10
    b.hi .Amiss
    str x2, [x9, :lo12:.Kused]
    sub x2, x2, x1
    adrp x10, .Karena
    add x10, x10, :lo12:.Karena
    add x10, x10, x2
.Aheader:
    tbnz x0, #63, .Apair_header
.Ainstall:
    orr x9, x1, #1
    stp x9, x0, [x10]
    add x0, x10, #16
    // Collection can rewind the tail into previously used storage.
    sub x1, x1, #16
    cmp x1, #128
    b.hs .Afast_bulk
.Aclear:
    stp xzr, xzr, [x10, #16]!
    sub x1, x1, #16
    cbnz x1, .Aclear
.Afast_done:
    ldp x9, x10, [sp, #16]
    ldp x1, x2, [sp], #32
    ret
.Afast_bulk:
    // Only a sweep can rewind the tail. Beyond every previous sweep
    // we still have the original zero-filled BSS, even after growth.
    adrp x2, .Adirty_end
    ldr x2, [x2, :lo12:.Adirty_end]
    cmp x0, x2
    b.hs .Afast_done
    stp x12, x30, [sp, #-16]!
    mov x12, x0
    mov x9, x1
    bl .Azero_bulk
    ldp x12, x30, [sp], #16
    b .Afast_done

// Keep two real allocations so swapRow, independent collection and
// in-place growth of the last buffer still work. Initialize count
// and padding here. The caller sets capacity and data before any call.
.Apair_header:
    mov x9, #49
    str x9, [x10]
    mov x9, #3
    str x9, [x10, #8]
    str xzr, [x10, #16]
    str xzr, [x10, #40]
    sub x1, x1, #48
    add x10, x10, #48
    and x0, x0, #0x7fffffffffffffff
    b .Ainstall

// Small bins contain one physical size each. Pop the head without
// a full register save or a split. The last pop clears the bin bit.
.Aexact:
    stp x12, x13, [sp, #-16]!
    ldr x12, [x9, #8]
    str x12, [x10, x2, lsl #3]
    cbnz x12, .Aexact_ready
    lsr x12, x2, #6
    add x10, x10, x12, lsl #3
    ldr x12, [x10, #2240]
    mov x13, #1
    lsl x13, x13, x2
    bic x12, x12, x13
    str x12, [x10, #2240]
.Aexact_ready:
    mov x10, x9
    ldp x12, x13, [sp], #16
    b .Aheader

// The previous search ruled out every smaller bin and the tail for
// this request or larger. The new head is at least 4096 bytes, so it
// fits any fast request. Slide it forward only within the same class,
// preserving its chain and bitmap bit. Other cases repeat the search.
.Acarve:
    // A smaller request may still fit the tail or an exact bin.
    // Neither can change this large bin or make a closer fit appear.
    cmp x1, x2
    b.lo .Aprobe
    ldr x9, [x10, #2208]
    ldr x10, [x10, #2216]
    ldr x2, [x9]
    stp x12, x13, [sp, #-16]!
    ldp x12, x13, [x2]
    sub x12, x12, x1
    cmp x12, x10
    b.lo .Anew_class
    add x10, x2, x1
    stp x12, x13, [x10]
    str x10, [x9]
    mov x10, x2
    ldp x12, x13, [sp], #16
    b .Aheader
.Anew_class:
    ldp x12, x13, [sp], #16
.Amiss:
    ldp x9, x10, [sp, #16]
    ldp x1, x2, [sp], #32
    tbz x0, #63, .Awords
.Apair_miss:
    mov x0, #0
    ret

// Preserve the caller's full register state before using scratch. Word
// arrays and records may contain pointers, so always keep them scannable.
.Asave:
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
    stp x30, x1, [sp, #240]  // word, byte or one of two overwrite requests

    adds x20, x0, #32
    b.cs .Abytes_limit
    and x20, x20, #-16
    adrp x21, .Kused
    add x21, x21, :lo12:.Kused
    adrp x22, .Kcapacity
    ldr x22, [x22, :lo12:.Kcapacity]
    mov x9, #234881024
    cmp x22, x9
    b.hi vc_trap
    adrp x23, .Karena
    add x23, x23, :lo12:.Karena
    adrp x27, .Abins
    add x27, x27, :lo12:.Abins
    mov x28, #0
    cbz x1, .Asmall
    cmp x0, #256, lsl #12
    b.hs .Alarge
.Asmall:
    // Any regular allocation can change the cached bin. Collection
    // clears the entire cache together with the heads in .Asweep.
    str xzr, [x27, #2200]
    cmp x20, x22
    b.hi .Aexhausted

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
    mov x9, x19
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
    // Start with a short allocation window on large arenas. Keep the
    // old fraction on small ones where 1/128 would be under 1 MiB.
    lsr x11, x22, #7
    cmp x11, #256, lsl #12
    b.hs .Afirst_limit
    lsr x11, x22, #3
.Afirst_limit:
    str x11, [x27, #2304]
.Acheck:
    cmp x10, x11
    b.hi .Aholes
    // Repeated medium requests can reuse resident pages by rewinding
    // a dead tail. Probe once if the previous arena is at most 64 KiB
    // larger, or shorter by at most 1/32 of the request (also <= 64 KiB).
    // Allow gradual growth without probing on geometric expansions.
    cmp x20, #64, lsl #12
    b.lo .Aextend
    cmp x20, #512, lsl #12
    b.hi .Aextend
    sub x12, x20, x20, lsr #5
    cmp x9, x12
    b.lo .Aextend
    add x12, x20, #16, lsl #12
    cmp x9, x12
    b.ls .Acollect
.Aextend:
    str x10, [x21]
    add x0, x23, x9
    b .Aallocate
.Afull:
    cbnz x28, .Aexhausted
.Aholes:
    mov x9, x19
.Aword:
    // The highest eligible bit is the closest fit. Shift its position
    // to bit 63 to exclude smaller blocks. LSL reads only six count bits.
    lsr x14, x9, #6
    add x14, x27, x14, lsl #3
    ldr x12, [x14, #2240]
    mvn x13, x9
    lsl x12, x12, x13
    cbnz x12, .Ahighest
.Aprevious_word:
    and x9, x9, #-64
    subs x9, x9, #1
    b.lo .Ano_holes
    sub x14, x14, #8
    ldr x12, [x14, #2240]
    cbz x12, .Aprevious_word
.Ahighest:
    clz x13, x12
    sub x9, x9, x13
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
    b.hs .Aword
.Ano_holes:
    cbnz x28, .Abump
    b .Acollect

.Aremove:
    ldr x12, [x0, #8]
    str x12, [x10]
    // Removing the final link only empties a bin if it was the head.
    cbnz x12, .Asplit
    add x13, x27, x9, lsl #3
    cmp x10, x13
    b.ne .Asplit
    lsr x13, x9, #6
    add x13, x27, x13, lsl #3
    ldr x14, [x13, #2240]
    mov x15, #1
    lsl x15, x15, x9
    bic x14, x14, x15
    str x14, [x13, #2240]
.Asplit:
    sub x12, x11, x20
    cmp x12, #32
    b.lo .Awhole
    add x13, x0, x20
    bl .Afree
    // Only an ordinary small search proves both that the tail was
    // too short and that no closer fit exists. Immediately after a
    // collection the search tries holes before the refreshed tail.
    cbnz x28, .Aallocate
    cmp x20, #4096
    b.hs .Aallocate
    cmp x12, #4096
    b.lo .Aallocate
    str x20, [x27, #2200]
    add x15, x27, x14, lsl #3
    str x15, [x27, #2208]
    mov x15, #0x80000000
    lsr x15, x15, x14
    str x15, [x27, #2216]
    b .Aallocate
.Awhole:
    mov x20, x11
.Aallocate:
    orr x9, x20, #1
    ldr x10, [sp]
    stp x9, x10, [x0]
    add x0, x0, #16
    // Clear recycled contents, including padding and old headers.
    sub x9, x20, #16
    mov x12, x0
    ldr x11, [sp, #248]
    cmp x11, #3
    b.ne .Aallocate_clear
    // The caller fills the logical bytes, so start at the last 16.
    and x10, x10, #-16
    add x12, x12, x10
    sub x9, x9, x10
.Aallocate_clear:
    bl .Azero_payload
    b .Arestore

// x0 = checked new capacity, x1 = arena payload, x2 = new byte size.
// Return x1 = 0 on a miss, preserving x0 and x3 for ordinary growth.
// Never cross an intervening block, even a free one linked in a bin.
// Physical sizes include the header, alignment and trailing zero byte.
.Kvector_extend:
    adrp x9, .Karena
    add x9, x9, :lo12:.Karena
    sub x4, x1, #16
    sub x4, x4, x9
    adrp x5, .Kused
    ldr x6, [x5, :lo12:.Kused]
    cmp x4, x6
    b.hs .Aextend_miss
    ldur w7, [x1, #-16]
    and x7, x7, #-16
    add x7, x4, x7
    cmp x7, x6
    b.ne .Aextend_miss
    add x7, x2, #32
    and x7, x7, #-16
    add x4, x4, x7
    // A small request can already fit in the old padding.
    cmp x4, x6
    b.ls .Aextend_length
    adrp x8, .Kcapacity
    ldr x8, [x8, :lo12:.Kcapacity]
    cmp x4, x8
    b.hi .Aextend_miss
    str x4, [x5, :lo12:.Kused]
    orr x7, x7, #1
    stur x7, [x1, #-16]
    // Clear only recycled bytes in the added extent.
    add x12, x9, x6
    sub x9, x4, x6
    stur x0, [x1, #-8]
    b .Azero_payload
.Aextend_length:
    stur x0, [x1, #-8]
    ret
.Aextend_miss:
    mov x1, #0
    ret

.Azero_payload:
    // A large allocation or extension can straddle the old end.
    // The dirty prefix, like the full extent, is a multiple of 16.
    adrp x4, .Adirty_end
    ldr x4, [x4, :lo12:.Adirty_end]
    subs x4, x4, x12
    b.ls .Azero_done
    cmp x9, x4
    csel x9, x9, x4, lo
    cmp x9, #128
    b.lo .Azero
.Azero_bulk:
    stp xzr, xzr, [x12]
    stp xzr, xzr, [x12, #16]
    stp xzr, xzr, [x12, #32]
    stp xzr, xzr, [x12, #48]
    stp xzr, xzr, [x12, #64]
    stp xzr, xzr, [x12, #80]
    stp xzr, xzr, [x12, #96]
    stp xzr, xzr, [x12, #112]
    add x12, x12, #128
    sub x9, x9, #128
    cmp x9, #128
    b.hs .Azero_bulk
    cbz x9, .Azero_done
.Azero:
    stp xzr, xzr, [x12], #16
    sub x9, x9, #16
    cbnz x9, .Azero
.Azero_done:
    ret

.Arestore:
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

// Insert a free extent of x12 bytes at x13. Return its bin index
// in x14, leaving x12 intact. x15..x17 are scratch.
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
    cbnz x15, .Afree_done
    lsr x16, x14, #6
    add x16, x27, x16, lsl #3
    ldr x17, [x16, #2240]
    mov x15, #1
    lsl x15, x15, x14
    orr x17, x17, x15
    str x17, [x16, #2240]
.Afree_done:
    ret

// Bound any single byte payload to 1 GiB and aggregate mapped space
// to 4 GiB. Round the header, payload and spare NUL up to a 64 KiB
// extent, valid on 4, 16 and 64 KiB Linux kernels. x19 = 0 identifies a
// mapping request when returning from the shared collector.
.Alarge:
    mov x19, #0
    mov x9, #1073741824
    cmp x0, x9
    b.hi .Abytes_limit
    add x20, x0, #16, lsl #12
    add x20, x20, #16
    and x20, x20, #-65536
.Amap_try:
    adrp x16, .Amaps
    add x16, x16, :lo12:.Amaps
    // The spare came out of the active budget. Before admitting any
    // new map either put it back or release it, so even the transient
    // address space stays within the 4 GiB cap.
    ldp x0, x1, [x16, #-40]
    cbz x0, .Amap_bounds
    cmp x1, x20
    b.eq .Amap_bounds
    stp xzr, xzr, [x16, #-40]
    sub x0, x0, #16
    mov x8, #215
    svc #0
    cbnz x0, vc_trap
.Amap_bounds:
    ldur x17, [x16, #-24]
    cmp x17, #4096
    b.hs .Amap_full
    ldur x9, [x16, #-16]
    add x9, x9, x20
    mov x10, #4294967296
    cmp x9, x10
    b.hi .Amap_full
    // Recover discarded mappings even when the small arena is idle.
    ldur x10, [x16, #-8]
    mov x11, #134217728
    cmp x10, x11
    b.hs .Acollect
    cbnz x0, .Amap_reuse
    // A repeated medium buffer can be much cheaper to clear than to
    // fault in again. Probe at most once per request. For a lone
    // medium mapping we can afford to check a larger arena.
    cbnz x28, .Amap_open
    cmp x17, #1
    b.ne .Amap_match
    cmp x20, #512, lsl #12
    b.hi .Amap_match
    ldr x11, [x16, #8]
    cmp x11, x20
    b.ne .Amap_open
    ldr x11, [x21]
    cmp x11, x20
    b.ls .Acollect
    // For a larger arena, prove the lone mapping unreachable without
    // collecting regular blocks. Cap the scan at four times the mapping.
    cmp x11, x20, lsl #2
    b.hi .Amap_open
    mov x24, x23             // empty ordinary range disables marking
    ldr x12, [x16]
    add x13, x12, x20
    sub x13, x13, #16
    b .Astack

// A live input may coexist with a sequence of temporary outputs.
// For a short table and a small regular arena, try one full collection
// if any active extent fits exactly. The normal root scan must prove
// it unreachable. Limit both the search and the cost of clearing.
.Amap_match:
    cbz x17, .Amap_open
    cmp x17, #8
    b.hi .Amap_open
    cmp x20, #2048, lsl #12
    b.hi .Amap_file
    ldr x11, [x21]
    cmp x11, #16, lsl #12
    b.hi .Amap_open
    mov x11, x16
    add x12, x16, x17, lsl #4
.Amap_match_next:
    ldr x13, [x11, #8]
    cmp x13, x20
    b.eq .Acollect
    add x11, x11, #16
    cmp x11, x12
    b.lo .Amap_match_next
    b .Amap_open

// A large file read costs more in page faults than in copying, so look
// for the buffer of an earlier read. Nothing is cleared in this case, and
// up to twice the size will do. Collecting an arena of at most 1/16 of
// the request is cheap next to faulting in the whole buffer.
.Amap_file:
    ldr x11, [sp, #248]
    cmp x11, #3
    b.ne .Amap_open
    ldr x11, [x21]
    cmp x20, x11, lsl #4
    b.lo .Amap_open
    mov x11, x16
    add x12, x16, x17, lsl #4
.Amap_file_next:
    ldr x13, [x11, #8]
    cmp x13, x20
    b.lo .Amap_file_other
    cmp x13, x20, lsl #1
    b.ls .Acollect
.Amap_file_other:
    add x11, x11, #16
    cmp x11, x12
    b.lo .Amap_file_next
    b .Amap_open

// A map-only probe starts with x28 zero. The normal root scan already
// covers saved registers, the stack and managed cells. Scan every word
// in the arena, including unreachable objects and holes. Even a stale
// reference can only cause a miss. Mapped payloads never contain roots.
.Amap_probe:
    ldr x9, [x16, #8]
    tbnz x9, #0, .Amap_held
    mov x0, x23
    ldr x1, [x21]
    add x1, x23, x1
    bl .Ascan
    ldr x9, [x16, #8]
    mov x26, x12
    tbz x9, #0, .Amap_clear
.Amap_held:
    // Remove the temporary mark and reconstruct the counters clobbered
    // by .Ascan before taking the original allocation path.
    str x20, [x16, #8]
    ldur x9, [x16, #-16]
    add x9, x9, x20
    ldur x10, [x16, #-8]
.Amap_open:
    mov x0, #0
    mov x1, x20
    mov x2, #3
    mov x3, #34
    mov x4, #-1
    mov x5, #0
    mov x8, #222
    svc #0
    cmn x0, #4
    b.eq .Amap_open
    tbnz x0, #63, .Amap_full
    add x10, x10, x20
    stur x10, [x16, #-8]
    b .Amap_install
.Amap_reuse:
    // Only the normal sweep can remove an unreachable descriptor.
    // Initialize the recycled payload before reinserting it in order.
    stp xzr, xzr, [x16, #-40]
    bl .Amap_zero
    sub x0, x0, #16
    ldur x9, [x16, #-16]
    add x9, x9, x20
.Amap_install:
    ldr x11, [sp]
    stp x20, x11, [x0]
    add x0, x0, #16
    stur x9, [x16, #-16]
    add x11, x16, x17, lsl #4
.Amap_insert:
    cmp x11, x16
    b.eq .Amap_store
    ldp x12, x13, [x11, #-16]
    cmp x12, x0
    b.lo .Amap_store
    stp x12, x13, [x11]
    sub x11, x11, #16
    b .Amap_insert
.Amap_store:
    stp x0, x20, [x11]
    add x17, x17, #1
    stur x17, [x16, #-24]
    b .Arestore
.Amap_full:
    cbz x28, .Acollect
    ldr x9, [sp, #248]
    cmp x9, #3
    b.ne .Amaps_exhausted
    mov x0, #0
    b .Arestore

// Build the lookup index from trusted block boundaries, never from a
// candidate pointer. A pointer may refer to a field or even to an
// unaligned byte within an allocation. View descriptors carry bit 63.
.Acollect:
    // The nonzero retry flag also counts one plus the live arena
    // bytes. Marking enqueues each survivor once, including cycles.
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
    adrp x16, .Amaps
    add x16, x16, :lo12:.Amaps
    ldur x17, [x16, #-24]
    cbz x17, .Astack
    // Min and max mapped addresses reject most integer values cheaply.
    ldr x12, [x16]
    add x9, x16, x17, lsl #4
    ldp x13, x14, [x9, #-16]
    add x13, x13, x14
    sub x13, x13, #16
.Astack:
    adrp x15, .Afirst
    add x15, x15, :lo12:.Afirst
    mov x26, #0
    mov x0, sp
    adrp x1, .Kargs
    ldr x1, [x1, :lo12:.Kargs]
    bl .Ascan
    adrp x0, .Kblobs
    add x0, x0, :lo12:.Kblobs
    adrp x1, .Kblobs_end
    add x1, x1, :lo12:.Kblobs_end
    // Bootstrap profiles define both labels at the same address and
    // have no bound word. Hosted profiles keep it just past the table.
    cmp x0, x1
    b.eq .Apending
    ldr x1, [x1]
    cbz x1, .Apending
    bl .Ascan
.Apending:
    cbz x28, .Amap_probe
    cbz x26, .Amap_sweep
    add x0, x23, x26
    ldur w26, [x0, #-12]
    ldur w9, [x0, #-16]
    and x9, x9, #-16
    add x28, x28, x9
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
    // Empty blob cells and zero-initialized array slots cannot own storage.
    cbz x2, .Ascan
    and x2, x2, #0x7fffffffffffffff
    cmp x2, x23
    b.lo .Aoutside
    cmp x2, x24
    b.hs .Aoutside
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
    lsr x8, x26, #16
    add x26, x26, #16
    ldr w7, [x15, x8, lsl #2]
    cbz x7, .Afirst_mark
    cmp x7, x26
    b.ls .Ascan
.Afirst_mark:
    str w26, [x15, x8, lsl #2]
    b .Ascan
.Ascanned:
    ret

// Binary search the sorted descriptors. Mark only metadata, never a
// pointer inferred from bytes. Interior addresses retain their mapping.
.Aoutside:
    cbz x17, .Ascan
    cmp x2, x12
    b.lo .Ascan
    cmp x2, x13
    b.hs .Ascan
    mov x9, #0
    mov x10, x17
.Asearch:
    cmp x9, x10
    b.hs .Ascan
    add x11, x9, x10
    lsr x11, x11, #1
    add x14, x16, x11, lsl #4
    ldp x3, x4, [x14]
    subs x5, x2, x3
    b.lo .Aleft
    and x6, x4, #-2
    sub x6, x6, #16
    cmp x5, x6
    b.hs .Aright
    orr x4, x4, #1
    str x4, [x14, #8]
    b .Ascan
.Aleft:
    mov x10, x11
    b .Asearch
.Aright:
    add x9, x11, #1
    b .Asearch

// Compact the descriptor table, preserving address order. Live buffers
// are never moved. Linux unmaps private storage independently after fork.
.Amap_sweep:
    mov x9, x16
    mov x10, x16
    mov x11, #0
    add x12, x16, x17, lsl #4
.Anext_map:
    cmp x9, x12
    b.eq .Amaps_done
    ldp x0, x1, [x9], #16
    tbnz x1, #0, .Alive_map
    cbnz x19, .Amap_park
    cmp x1, #2048, lsl #12
    b.hi .Amap_spent
    // The mark work list in x26 is now empty. Hold at most one dead
    // extent for a pending mapping of exactly the same physical size.
    cbnz x26, .Aunmap
    cmp x1, x20
    b.ne .Aunmap
    mov x26, x0
    b .Akeep_map
.Amap_spent:
    // Only a file read takes over a larger extent, as in .Amap_file.
    ldr x13, [sp, #248]
    cmp x13, #3
    b.ne .Aunmap
    cbnz x26, .Aunmap
    cmp x1, x20
    b.lo .Aunmap
    cmp x1, x20, lsl #1
    b.hi .Aunmap
    mov x26, x0
    b .Akeep_map
.Amap_park:
    // Keep the smaller limit for idle, possibly sparse mappings.
    cmp x1, #512, lsl #12
    b.hi .Aunmap
    // An ordinary allocation triggered collection. Retain one dead
    // extent outside the active table, even across subsequent sweeps.
    ldur x13, [x16, #-40]
    cbnz x13, .Aunmap
    stp x0, x1, [x16, #-40]
    b .Anext_map
.Alive_map:
    sub x1, x1, #1
.Akeep_map:
    stp x0, x1, [x10], #16
    add x11, x11, x1
    b .Anext_map
.Aunmap:
    sub x0, x0, #16
    mov x8, #215
    svc #0
    cbnz x0, vc_trap
    b .Anext_map
.Amaps_done:
    sub x17, x10, x16
    lsr x17, x17, #4
    stur x17, [x16, #-24]
    stur x11, [x16, #-16]
    stur xzr, [x16, #-8]

// Each gap between successive live blocks becomes one free extent.
// A trailing gap goes back to the contiguous tail instead of a bin.
.Asweep:
    mov x12, x27
    mov x9, #2304
    bl .Azero_bulk
    // Visit regions in address order, starting at their first live
    // header. No earlier block in that region needs its mark cleared.
    // Keep x4 across empty regions to coalesce the entire gap.
    adrp x0, .Afirst
    add x0, x0, :lo12:.Afirst
    mov x1, x23
    mov x4, x23
.Asweep_region:
    cmp x1, x24
    b.hs .Aswept
    add x1, x1, #16, lsl #12
    ldr w5, [x0], #4
    cbz x5, .Asweep_region
    stur wzr, [x0, #-4]
    add x5, x23, x5
    sub x5, x5, #16
    // A block can span the region boundary. Only its starting
    // region is responsible for it. Clamp the final partial region.
    cmp x1, x24
    csel x2, x1, x24, lo
.Asweep_block:
    cmp x5, x2
    b.hs .Asweep_region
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
    // Record the old end before rewinding. A later shorter sweep
    // must not forget dirty bytes from an earlier, longer one.
    ldr x9, [x27, #2312]
    cmp x24, x9
    csel x9, x24, x9, hi
    str x9, [x27, #2312]
    sub x4, x4, x23
    str x4, [x21]
    // A surviving object near the end can hide large free gaps.
    // Budget one more live set at the tail, counting physical bytes
    // and excluding gaps and separate mappings. The 1/128 floor
    // bounds collection frequency for short-lived allocations. The
    // 1/8 ceiling leaves pressure to reuse holes as live data grows.
    lsr x9, x22, #7
    cmp x9, #256, lsl #12
    b.lo .Asmall_limit
    sub x10, x28, #1
    cmp x10, x9
    csel x9, x9, x10, lo
    lsr x10, x22, #3
    cmp x9, x10
    csel x9, x9, x10, lo
    // When the pending allocation consumes the window, leave room for
    // one 64 KiB region beside it. Otherwise a single small request
    // can immediately rescan the entire new object. A separate mapping
    // (x19 == 0) consumes no arena bytes.
    cbz x19, .Abudget_ready
    add x10, x20, #16, lsl #12
    cmp x9, x10
    csel x9, x9, x10, hs
.Abudget_ready:
    add x9, x4, x9
    b .Aclamp_limit
.Asmall_limit:
    add x9, x4, x22, lsr #5
.Aclamp_limit:
    cmp x9, x22
    b.ls .Alimit_ready
    mov x9, x22
.Alimit_ready:
    str x9, [x27, #2304]
    cbnz x19, .Aholes
    cbz x26, .Amap_try
.Amap_clear:
    // Reused extents already count towards .Amap_total. No new virtual
    // bytes were mapped since collection. Replace the logical length
    // and initialize the recycled payload, including the spare NUL.
    mov x0, x26
    ldr x9, [sp]
    stur x9, [x0, #-8]
    bl .Amap_zero
    b .Arestore

// The physical extent includes a 16-byte header and at least one
// trailing byte. Always clear all padding, including the spare NUL.
// For complete overwrites skip only full 16-byte groups in the payload.
.Amap_zero:
    mov x12, x0
    sub x9, x20, #16
    ldr x11, [sp, #248]
    cmp x11, #2
    b.lo .Azero_bulk
    ldr x11, [sp]
    and x11, x11, #-16
    add x12, x12, x11
    sub x9, x9, x11
    cmp x9, #128
    b.lo .Azero
    b .Azero_bulk

// The cold ends of the checks above. Each prints one line and ends the
// program with status 70. When memory is full, the text is a constant,
// because there is no room left to build one. The remaining vc_trap
// targets guard against damaged blocks and failed unmapping.
.Abytes_limit:                    // x0 = requested bytes
    mov x1, x0
    mov x2, #1073741824
    adrp x0, .Abytes_msg
    add x0, x0, :lo12:.Abytes_msg
    b .Kwith_limit
.Aexhausted:
    adrp x1, .Aexhausted_msg
    add x1, x1, :lo12:.Aexhausted_msg
    b .Kdiagnostic
// x20 is the extent that found no place after a collection. Either the
// program holds too much or the system refused the mapping.
.Amaps_exhausted:
    adrp x9, .Amap_total
    ldr x9, [x9, :lo12:.Amap_total]
    add x9, x9, x20
    mov x10, #4294967296
    adrp x1, .Amaps_msg
    add x1, x1, :lo12:.Amaps_msg
    cmp x9, x10
    b.hi .Kdiagnostic
    adrp x1, .Arefused_msg
    add x1, x1, :lo12:.Arefused_msg
    b .Kdiagnostic
.section .rodata
.p2align 3
    .quad 12
.Abytes_msg:
    .ascii "byte length "
.p2align 3
    .quad 61
.Aexhausted_msg:
    .ascii "out of memory: arrays, vectors and small values share 224 MiB"
.p2align 3
    .quad 51
.Amaps_msg:
    .ascii "out of memory: buffers of 1 MiB or more share 4 GiB"
.p2align 3
    .quad 42
.Arefused_msg:
    .ascii "out of memory: the system refused a buffer"
.text
