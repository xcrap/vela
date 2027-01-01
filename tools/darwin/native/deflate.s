// Kernels for the compressor in flate.vel, which defines every result. Each
// one repeats its Vela body exactly, and hands over to it whenever an
// argument, a length or a table does not fit the limits checked at entry.
// User programs can call these helpers with any values, so table contents
// are never trusted as addresses. The body may lie out of reach of a
// conditional branch, so each kernel leaves through one of its own. The workspace layout is the one in
// flate.vel, in 8-byte words.
//
// hook user_9600_flate_packIndex .Ndeflate_index
// hook user_9600_flate_packSearch .Ndeflate_search
// hook user_9600_flate_packEntropy .Ndeflate_entropy
// hook user_9600_flate_packGreedy .Ndeflate_greedy
// hook user_9600_flate_packWrite .Ndeflate_write

.equ PACK_WORDS, 78688
.equ PACK_CURSOR, 3 * 8
.equ PACK_SEQUENCES, 4 * 8
.equ PACK_TALLY, 16 * 8
.equ PACK_PRICES, 976 * 8
.equ PACK_CODES, 1536 * 8
.equ PACK_ROWS, 4608 * 8
.equ PACK_FOUND, 12800 * 8
.equ PACK_COSTS, 29200 * 8
.equ PACK_LIST, 45600 * 8
.equ PACK_LIST_SIZE, 32768

// Leave for the Vela body unless \work is an ordinary array of full size.
.macro DWORK work, temp, limit, body
    tbnz \work, #63, \body
    ldur \temp, [\work, #-8]
    movz \limit, #(PACK_WORDS & 0xffff)
    movk \limit, #(PACK_WORDS >> 16), lsl #16
    cmp \temp, \limit
    b.lo \body
.endm

// Address and length of a byte buffer or a read-only view of one.
.macro DBYTES data, address, length
    and \address, \data, #0x7fffffffffffffff
    ldur \length, [\address, #-8]
    tbz \data, #63, 71f
    ldr \address, [\address]
71:
.endm

// Point \to at a work area whose offset needs two immediates.
.macro DAREA to, work, offset
    add \to, \work, #((\offset) >> 12), lsl #12
    add \to, \to, #((\offset) & 4095)
.endm

// packIndex(data, work, from, count, stride, shift)
// Hash 16 positions at a time. A multiplier shifted left by 8 drops the
// fourth byte, as shifting the value does. Four loads one byte apart hold
// the 16 four-byte values, and pairing their upper halves restores order.
.macro DENTER j, stride
    ldrh w10, [sp, #2 * \j]
    ldr x11, [x1, x10, lsl #3]
    orr x12, x2, x11, lsl #16
    add x2, x2, #1
    str x12, [x1, x10, lsl #3]
.if (\j) % (\stride) == 0
    str x11, [x4], #8
.endif
.endm

.macro DINDEX stride
72: cmp x3, #16
    b.lo 73f
    cmp x8, #19
    b.lo 73f
    ldr q2, [x0]
    ldur q3, [x0, #1]
    ldur q4, [x0, #2]
    ldur q5, [x0, #3]
    add x0, x0, #16
    sub x3, x3, #16
    sub x8, x8, #16
    mul v2.4s, v2.4s, v0.4s
    mul v3.4s, v3.4s, v0.4s
    mul v4.4s, v4.4s, v0.4s
    mul v5.4s, v5.4s, v0.4s
    sri v3.4s, v2.4s, #16
    sri v5.4s, v4.4s, #16
    ushr v3.8h, v3.8h, #3
    ushr v5.8h, v5.8h, #3
    zip1 v6.4s, v3.4s, v5.4s
    zip2 v7.4s, v3.4s, v5.4s
    stp q6, q7, [sp]
    and x2, x2, #0xffff
.irp j, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    DENTER \j, \stride
.endr
    b 72b
// The last positions one by one. x13 counts up to the next kept row.
73: mov x13, #0
74: cbz x3, 75f
    ldr w10, [x0], #1
    mul w10, w10, w9
    lsr w10, w10, #19
    ldr x11, [x1, x10, lsl #3]
    and x2, x2, #0xffff
    orr x12, x2, x11, lsl #16
    str x12, [x1, x10, lsl #3]
    add x2, x2, #1
    sub x3, x3, #1
.if \stride > 1
    tst x13, #(\stride - 1)
    add x13, x13, #1
    b.ne 74b
.endif
    str x11, [x4], #8
    b 74b
75: add sp, sp, #32
    ret
.endm

.text
.p2align 4
.Ndeflate_index_leave:
    b .Ndeflate_index_body
.p2align 4
.Ndeflate_index:
    DWORK x1, x9, x10, .Ndeflate_index_leave
    DBYTES x0, x6, x7
    cmp x3, #4, lsl #12
    b.hi .Ndeflate_index_leave
    tst x2, #15                     // positions in a group must not wrap
    b.ne .Ndeflate_index_leave
    cmp x2, x7
    b.hi .Ndeflate_index_leave
    sub x8, x7, x2
    add x9, x3, #8
    cmp x8, x9
    b.lo .Ndeflate_index_leave
    cmp x5, #0
    ccmp x5, #8, #4, ne
    b.ne .Ndeflate_index_leave
    sub x9, x4, #1
    cmp x9, #3
    b.hi .Ndeflate_index_leave
    cmp x4, #3
    b.eq .Ndeflate_index_leave
    movz w9, #0x79b1
    movk w9, #0x9e37, lsl #16
    lsl w9, w9, w5
    dup v0.4s, w9
    add x0, x6, x2
    mov x5, x4
    DAREA x4, x1, PACK_FOUND
    DAREA x1, x1, PACK_ROWS
    and x2, x2, #0xffff
    sub sp, sp, #32
    cmp x5, #2
    b.lo .Ndeflate_index1
    b.eq .Ndeflate_index2
    DINDEX 4
.p2align 4
.Ndeflate_index2:
    DINDEX 2
.p2align 4
.Ndeflate_index1:
    DINDEX 1

// packSearch(data, work, from, count, stride)
// x0 points at the current input byte and x4 at its entry in packFound. The
// four differences entry - position are clamped to at most -1, which covers
// stale entries, and to at least minus the position. Every load therefore
// stays inside the input whatever the rows contain.
//
// Equal bytes of the four candidates go to four bits for each input byte,
// the nearest candidate in the highest bit. Spreading every mismatch to all
// later bytes leaves the candidates that match up to each byte, so the
// leading zeros give the longest match and its nearest owner at once.
.macro DSEARCH near
    ldr d0, [x4]
    sub v0.4h, v0.4h, v1.4h
    smin v0.4h, v0.4h, v31.4h
.if \near
    neg x9, x2
    cmn x9, #8, lsl #12
    csel x9, x9, x8, gt             // x8 holds -32768
    dup v2.4h, w9
    smax v0.4h, v0.4h, v2.4h
.endif
    str d0, [sp]
    ldrsh x9, [sp]
    ldrsh x10, [sp, #2]
    ldrsh x11, [sp, #4]
    ldrsh x12, [sp, #6]
    ldr q2, [x0]
    ldr q3, [x0, x9]
    ldr q4, [x0, x10]
    ldr q5, [x0, x11]
    ldr q6, [x0, x12]
    cmeq v3.16b, v3.16b, v2.16b
    cmeq v4.16b, v4.16b, v2.16b
    cmeq v5.16b, v5.16b, v2.16b
    cmeq v6.16b, v6.16b, v2.16b
    bit v3.16b, v4.16b, v28.16b
    bit v3.16b, v5.16b, v29.16b
    bit v3.16b, v6.16b, v30.16b
    shrn v3.8b, v3.8h, #4
    fmov x9, d3
    mvn x9, x9
    orr x9, x9, x9, lsl #4
    orr x9, x9, x9, lsl #8
    orr x9, x9, x9, lsl #16
    orr x9, x9, x9, lsl #32
    mvn x9, x9
    clz x9, x9
    and x10, x9, #3
    lsr x11, x9, #2
    ldrsh x10, [sp, x10, lsl #1]    // minus the distance
    sub x11, x15, x11               // the length, up to 16
    // Equal bytes before both ends.
.if \near
    add x12, x2, x10
    cmp x12, #16
    csel x12, x10, xzr, hs          // compare the input with itself
    csel x14, x15, xzr, hs
    sub x13, x0, #16
    csel x13, x13, x0, hs
    ldr q4, [x13]
    ldr q5, [x13, x12]
.else
    add x12, x0, x10
    ldur q4, [x0, #-16]
    ldur q5, [x12, #-16]
.endif
    cmeq v4.16b, v4.16b, v5.16b
    shrn v4.8b, v4.8h, #4
    fmov x12, d4
    mvn x12, x12
    clz x12, x12
    lsr x12, x12, #2
.if \near
    cmp x12, x14
    csel x12, x12, x14, lo
.endif
    cmp x11, #16
    b.eq 78f
77: add x13, x10, x11, lsl #16      // length << 16 minus the distance
    sub x14, x13, x10, lsl #1       // length << 16 plus the distance
    add x14, x14, x12, lsl #32
    cmp x13, #47, lsl #12           // 3 << 16 minus 4096
    csel x14, x14, xzr, ge
    str x14, [x4], #8
.endm

// The newest candidate alone, up to 8 bytes.
.macro DSINGLE near
    ldrsh x9, [x4]
    sub w9, w9, w2
    sxth x9, w9
    cmp x9, #0
    csinv x9, x9, xzr, lt
.if \near
    neg x10, x2
    cmp x9, x10
    csel x9, x9, x10, gt
.endif
    ldr x10, [x0]
    ldr x11, [x0, x9]
    eor x10, x10, x11
    rbit x10, x10
    clz x10, x10
    lsr x10, x10, #3
    add x11, x9, x10, lsl #16
    sub x12, x11, x9, lsl #1
    cmp x11, #47, lsl #12
    csel x12, x12, xzr, ge
    str x12, [x4], #8
.endm

// Extend a match of 16 bytes up to 258 or the end of the input at x6, and
// trim the bytes before it so that the sum stays within 258.
.macro DEXTEND
78: sub x13, x6, x0
    mov w14, #258
    cmp x13, x14
    csel x13, x13, x14, lo
    add x16, x0, x10
79: add x14, x11, #16
    cmp x14, x13
    b.hi 80f
    ldr q4, [x0, x11]
    ldr q5, [x16, x11]
    cmeq v4.16b, v4.16b, v5.16b
    shrn v4.8b, v4.8h, #4
    fmov x9, d4
    mvn x9, x9
    cbnz x9, 81f
    mov x11, x14
    b 79b
81: rbit x9, x9
    clz x9, x9
    add x11, x11, x9, lsr #2
    b 82f
80: cmp x11, x13
    b.hs 82f
    ldrb w9, [x0, x11]
    ldrb w14, [x16, x11]
    cmp w9, w14
    b.ne 82f
    add x11, x11, #1
    b 80b
82: mov w14, #258
    sub x14, x14, x11
    cmp x12, x14
    csel x12, x12, x14, lo
    b 77b
.endm

.macro DSTEPS near, stride
.if \stride == 1
83: DSEARCH \near
    add x0, x0, #1
    add x2, x2, #1
    subs x3, x3, #1
    b.eq 84f
    DSINGLE \near
    add x0, x0, #1
    add x2, x2, #1
    add v1.4h, v1.4h, v27.4h
    subs x3, x3, #1
    b.ne 83b
.else
83: DSEARCH \near
    add x0, x0, #\stride
    add x2, x2, #\stride
    add v1.4h, v1.4h, v27.4h
    subs x3, x3, #\stride
    b.hi 83b
.endif
84: stp xzr, xzr, [x4]
    add sp, sp, #16
    ret
    DEXTEND
.endm

.p2align 4
.Ndeflate_search_leave:
    b .Ndeflate_search_body
.p2align 4
.Ndeflate_search:
    DWORK x1, x9, x10, .Ndeflate_search_leave
    DBYTES x0, x6, x7
    cbz x3, .Ndeflate_search_leave
    cmp x3, #4, lsl #12
    b.hi .Ndeflate_search_leave
    cmp x2, x7
    b.hi .Ndeflate_search_leave
    sub x8, x7, x2
    add x9, x3, #15                 // 16 bytes from the last position
    cmp x8, x9
    b.lo .Ndeflate_search_leave
    sub x9, x4, #1
    cmp x9, #3
    b.hi .Ndeflate_search_leave
    cmp x4, #3
    b.eq .Ndeflate_search_leave
    mov x5, x4
    DAREA x4, x1, PACK_FOUND
    add x0, x6, x2
    add x6, x6, x7
    sub sp, sp, #16
    dup v1.4h, w2
    movi v31.2d, #0xffffffffffffffff
    movi v28.16b, #0x44
    movi v29.16b, #0x22
    movi v30.16b, #0x11
    mov x15, #16
    mov x8, #-32768
    movi v27.4h, #2
    mov w9, #(32768 + 16)           // 16 bytes before the farthest candidate
    cmp x5, #2
    b.eq 1f
    b.lo 2f
    movi v27.4h, #4
    cbz x2, .Ndeflate_first4
    cmp x2, x9
    b.lo .Ndeflate_near4
    DSTEPS 0, 4
.p2align 4
1:  cbz x2, .Ndeflate_first2
    cmp x2, x9
    b.lo .Ndeflate_near2
    DSTEPS 0, 2
.p2align 4
2:  cbz x2, .Ndeflate_first1
    cmp x2, x9
    b.lo .Ndeflate_near1
    DSTEPS 0, 1

// Position zero has nothing before it. Enter the loops behind it.
.Ndeflate_first4:
    str xzr, [x4], #8
    add x0, x0, #4
    mov x2, #4
    dup v1.4h, w2
    subs x3, x3, #4
    b.ls 84f
.Ndeflate_near4:
    DSTEPS 1, 4
.Ndeflate_first2:
    str xzr, [x4], #8
    add x0, x0, #2
    mov x2, #2
    dup v1.4h, w2
    subs x3, x3, #2
    b.ls 84f
.Ndeflate_near2:
    DSTEPS 1, 2
// Here position one comes next, which starts in the middle of the loop.
.Ndeflate_first1:
    str xzr, [x4], #8
    add x0, x0, #1
    mov x2, #1
    subs x3, x3, #1
    b.eq 84f
    DSINGLE 1
    add x0, x0, #1
    add x2, x2, #1
    dup v1.4h, w2
    subs x3, x3, #1
    b.eq 84f
.Ndeflate_near1:
    DSTEPS 1, 1

// packEntropy(work, a, b)
// Four counts at a time, each below 2^32. v * log2(v) uses the fixed-point
// logarithm of packLogScaled. Any larger count or sum goes to the body.
.macro DLOG value, result
    clz v6.4s, \value\().4s
    sub v7.4s, v28.4s, v6.4s        // 31 - leading zeros
    add v6.4s, v6.4s, v29.4s
    ushl v6.4s, \value\().4s, v6.4s
    ushr v6.4s, v6.4s, #22          // ten bits below the leading one
    sub v16.4s, v30.4s, v6.4s
    mul v16.4s, v16.4s, v6.4s
    mul v16.4s, v16.4s, v31.4s
    shl v6.4s, v6.4s, #6
    usra v6.4s, v16.4s, #10
    shl \result\().4s, v7.4s, #6
    usra \result\().4s, v6.4s, #10
.endm

.macro DSUM
    movi v20.2d, #0
    movi v21.2d, #0
1:  ldp q0, q1, [x3], #32
    ldp q2, q3, [x4], #32
    add v0.2d, v0.2d, v2.2d
    add v1.2d, v1.2d, v3.2d
    uzp1 v4.4s, v0.4s, v1.4s
    uzp2 v5.4s, v0.4s, v1.4s
    orr v22.16b, v22.16b, v5.16b
    DLOG v4, v5
    umlal v20.2d, v4.2s, v5.2s
    umlal2 v20.2d, v4.4s, v5.4s
    uadalp v21.2d, v4.4s
    subs x5, x5, #4
    b.ne 1b
    addp d20, v20.2d
    addp d4, v21.2d
    ushr d5, d4, #32
    orr v22.16b, v22.16b, v5.16b
    DLOG v4, v5
    umull v5.2d, v4.2s, v5.2s
    sub d5, d5, d20
.endm

.p2align 4
.Ndeflate_entropy_leave:
    b .Ndeflate_entropy_body
.p2align 4
.Ndeflate_entropy:
    tbnz x0, #63, .Ndeflate_entropy_leave
    ldur x3, [x0, #-8]
    subs x3, x3, #320
    b.lo .Ndeflate_entropy_leave
    cmp x1, x3
    b.hi .Ndeflate_entropy_leave
    cmp x2, x3
    b.hi .Ndeflate_entropy_leave
    add x3, x0, x1, lsl #3
    add x4, x0, x2, lsl #3
    movi v28.4s, #31
    movi v29.4s, #1
    movi v30.4s, #4, lsl #8
    movi v31.4s, #22
    movi v22.2d, #0
    mov x5, #288
    DSUM
    fmov x6, d5
    mov x5, #32
    DSUM
    fmov x7, d5
    umaxv s22, v22.4s
    fmov w8, s22
    cbnz w8, .Ndeflate_entropy_leave
    add x0, x6, x7
    ret

// Slots of match lengths 0 to 258, and of distances minus one: below 256
// directly, above by their upper bits (RFC 1951 section 3.2.5).
.section .rodata
.p2align 4
.Ndeflate_lengths:
    .byte 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 8, 9, 9, 10, 10, 11, 11
    .space 4, 12
    .space 4, 13
    .space 4, 14
    .space 4, 15
    .space 8, 16
    .space 8, 17
    .space 8, 18
    .space 8, 19
    .space 16, 20
    .space 16, 21
    .space 16, 22
    .space 16, 23
    .space 32, 24
    .space 32, 25
    .space 32, 26
    .space 31, 27
    .byte 28
.p2align 4
.Ndeflate_distances:
    .byte 0, 1, 2, 3, 4, 4, 5, 5, 6, 6, 6, 6, 7, 7, 7, 7
    .space 8, 8
    .space 8, 9
    .space 16, 10
    .space 16, 11
    .space 32, 12
    .space 32, 13
    .space 64, 14
    .space 64, 15
    .byte 0, 14, 16, 17, 18, 18, 19, 19, 20, 20, 20, 20, 21, 21, 21, 21
    .space 8, 22
    .space 8, 23
    .space 16, 24
    .space 16, 25
    .space 32, 26
    .space 32, 27
    .space 64, 28
    .space 64, 29
.text

// Slot of the distance minus one in \x, below 32768.
.macro DSLOT slot, x, table, temp
    lsr \temp, \x, #7
    add \temp, \temp, #256
    cmp \x, #256
    csel \temp, \x, \temp, lo
    ldrb \slot, [\table, \temp]
.endm

// Count one more at index \i of the table \base.
.macro DCOUNT base, i, temp
    ldr \temp, [\base, \i, lsl #3]
    add \temp, \temp, #1
    str \temp, [\base, \i, lsl #3]
.endm

// packGreedy(data, work, from, count, stride)
// Everything it keeps between sequences is the cursor, the end of the list
// and the counts, so at any sequence it can store the first two and let the
// Vela body carry on. It does so for any entry packSearch cannot produce.
//
// x0 data, x1 work, x2 position of entry x5, x3 end of the segment, x4 shift,
// x6 cursor, x7 next sequence, x8 end of the list, x9 end of the entries,
// x10 counts, x11 input length, x12 and x13 slot tables, x14 stride, x15
// first entry, x16 its position. The best match is x19, from x20 on for x22
// bytes, with score x23.
.macro DSCORE at, entry, first, size, value
    sub \first, \at, \entry, lsr #32
    cmp \first, x6
    csel \first, \first, x6, hs
    ubfx \size, \entry, #16, #9
    add \size, \size, \at
    sub \size, \size, \first
    and \value, \entry, #0xffff
    orr \value, \value, #1
    clz \value, \value
    add \value, \value, \size, lsl #2
    sub \value, \value, \first, lsl #1
.endm

.macro DBETTER first, size, value, entry
    cmp \entry, #0
    ccmp \value, x23, #4, ne
    csel x20, \first, x20, gt
    csel x22, \size, x22, gt
    csel x19, \entry, x19, gt
    csel x23, \value, x23, gt
.endm

.p2align 4
.Ndeflate_greedy_leave:
    b .Ndeflate_greedy_body
.p2align 4
.Ndeflate_greedy:
    DWORK x1, x9, x10, .Ndeflate_greedy_leave
    DBYTES x0, x6, x11
    sub x9, x4, #1
    cmp x9, #3
    b.hi .Ndeflate_greedy_leave
    cmp x4, #3
    b.eq .Ndeflate_greedy_leave
    cmp x3, #4, lsl #12
    b.hi .Ndeflate_greedy_leave
    cmp x2, x11
    b.hi .Ndeflate_greedy_leave
    sub x9, x11, x2
    cmp x3, x9
    b.hi .Ndeflate_greedy_leave
    ldr x10, [x1, #PACK_CURSOR]
    cmp x10, x2
    b.lo .Ndeflate_greedy_leave
    add x9, x2, x3
    cmp x10, x9
    b.hi .Ndeflate_greedy_leave
    ldr x7, [x1, #PACK_SEQUENCES]
    cmp x7, #8, lsl #12
    b.hs .Ndeflate_greedy_leave
    // Original arguments for a hand-over, then callee-saved registers and
    // the four counts that no block uses, which collect absent literals.
    stp x0, x1, [sp, #-144]!
    stp x2, x3, [sp, #16]
    str x4, [sp, #32]
    stp x19, x20, [sp, #48]
    stp x21, x22, [sp, #64]
    stp x23, x24, [sp, #80]
    stp x25, x26, [sp, #96]
    ldr q0, [x1, #PACK_TALLY + 286 * 8]
    ldr q1, [x1, #PACK_TALLY + 318 * 8]
    stp q0, q1, [sp, #112]
    mov x0, x6
    mov x6, x10
    mov x14, x4
    lsr x4, x4, #1                  // 1, 2, 4 to a shift of 0, 1, 2
    add x9, x3, x14
    sub x9, x9, #1
    lsr x9, x9, x4
    DAREA x15, x1, PACK_FOUND
    add x9, x15, x9, lsl #3
    add x3, x2, x3
    DAREA x10, x1, PACK_LIST
    add x7, x10, x7, lsl #3
    add x8, x10, #(PACK_LIST_SIZE * 8 >> 12), lsl #12
    add x10, x1, #PACK_TALLY
    adrp x12, .Ndeflate_lengths
    add x12, x12, :lo12:.Ndeflate_lengths
    adrp x13, .Ndeflate_distances
    add x13, x13, :lo12:.Ndeflate_distances
    mov x16, x2
.p2align 4
.Ndeflate_greedy_next:
    sub x17, x6, x16
    add x17, x17, x14
    sub x17, x17, #1
    lsr x17, x17, x4
    add x5, x15, x17, lsl #3
    lsl x17, x17, x4
    add x2, x16, x17
.Ndeflate_greedy_scan:
    cmp x5, x9
    b.hs .Ndeflate_greedy_tail
    ldp x19, x25, [x5], #8
    cbnz x19, .Ndeflate_greedy_found
    add x2, x2, x14
    b .Ndeflate_greedy_scan
.Ndeflate_greedy_found:
    ldr x26, [x5, #8]
    cmp x7, x8
    b.hs .Ndeflate_greedy_hand
    DSCORE x2, x19, x20, x22, x23
    sub x21, x22, #3                // the first may not be empty
    cmp x21, #255
    b.hi .Ndeflate_greedy_hand
    add x2, x2, x14
    DSCORE x2, x25, x21, x24, x17
    DBETTER x21, x24, x17, x25
    add x2, x2, x14
    DSCORE x2, x26, x21, x24, x17
    DBETTER x21, x24, x17, x26
    and x24, x19, #0xffff
    sub x25, x24, #1                // distance - 1
    sub x21, x22, #3
    cmp x21, #255
    b.hi .Ndeflate_greedy_hand
    cmp x25, #8, lsl #12
    b.hs .Ndeflate_greedy_hand
    subs x21, x11, x22              // the match may exceed the input
    ccmp x20, x21, #2, hs
    b.hi .Ndeflate_greedy_hand
    sub x21, x20, x6                // literals
    add x23, x24, x22, lsl #16
    add x23, x23, x21, lsl #32
    sub x17, x11, x6
    cmp x21, #4
    ccmp x17, #4, #0, ls
    str x23, [x7], #8
    add x6, x0, x6
    b.lo .Ndeflate_greedy_many
    ldrb w17, [x6]
    ldrb w23, [x6, #1]
    ldrb w24, [x6, #2]
    ldrb w26, [x6, #3]
    mov w19, #286
    cmp x21, #1
    csel x17, x17, x19, hs
    csinc x23, x23, x19, hi
    mov w19, #318
    cmp x21, #3
    csel x24, x24, x19, hs
    csinc x26, x26, x19, hi
    DCOUNT x10, x17, x21
    DCOUNT x10, x23, x21
    DCOUNT x10, x24, x21
    DCOUNT x10, x26, x21
.Ndeflate_greedy_match:
    ldrb w17, [x12, x22]
    add x17, x17, #257
    DCOUNT x10, x17, x21
    DSLOT w23, x25, x13, x24
    add x23, x23, #288
    DCOUNT x10, x23, x21
    add x6, x20, x22
    b .Ndeflate_greedy_next
.Ndeflate_greedy_many:
    cbz x21, .Ndeflate_greedy_match
1:  ldrb w17, [x6], #1
    DCOUNT x10, x17, x23
    subs x21, x21, #1
    b.ne 1b
    b .Ndeflate_greedy_match
// Literals up to the end of the segment.
.Ndeflate_greedy_tail:
    subs x21, x3, x6
    b.ls .Ndeflate_greedy_done
    cmp x7, x8
    b.hs .Ndeflate_greedy_hand
    lsl x17, x21, #32
    str x17, [x7], #8
    add x6, x0, x6
1:  ldrb w17, [x6], #1
    DCOUNT x10, x17, x23
    subs x21, x21, #1
    b.ne 1b
    mov x6, x3
.Ndeflate_greedy_done:
    mov x5, #0
    b 1f
.Ndeflate_greedy_hand:
    mov x5, #1
1:  ldr x1, [sp, #8]
    DAREA x10, x1, PACK_LIST
    sub x7, x7, x10
    lsr x7, x7, #3
    str x6, [x1, #PACK_CURSOR]
    str x7, [x1, #PACK_SEQUENCES]
    ldp q0, q1, [sp, #112]
    str q0, [x1, #PACK_TALLY + 286 * 8]
    str q1, [x1, #PACK_TALLY + 318 * 8]
    ldp x19, x20, [sp, #48]
    ldp x21, x22, [sp, #64]
    ldp x23, x24, [sp, #80]
    ldp x25, x26, [sp, #96]
    ldp x2, x3, [sp, #16]
    ldr x4, [sp, #32]
    ldp x0, x1, [sp], #144
    cbnz x5, .Ndeflate_greedy_leave
    ret

// packWrite(data, out, work, from, first, last)
// A sequence is at most four literals, or groups of four after the first one
// to four, and then a match. With codes of at most 14 bits either part fits
// in 64 bits on top of the seven that a flush can leave. All code words are
// checked at entry. Each sequence is checked as it comes, and the Vela body
// continues from there if it does not fit the input or the output.
//
// x0 input position, x1 output position, x2 code words, x3 end of the input,
// x4 next sequence, x5 end of the list, x6 pending bits, x7 their count,
// x8 end of the output, x9 and x10 slot table and distance codes.
.macro DADD word, temp
    lsr \temp, \word, #8
    lsl \temp, \temp, x7
    orr x6, x6, \temp
    add x7, x7, \word              // a shift uses only the low six bits
.endm

.macro DFLUSH temp
    str x6, [x1]
    and x7, x7, #63
    add x1, x1, x7, lsr #3
    and \temp, x7, #56
    lsr x6, x6, \temp
    and x7, x7, #7
.endm

// Collect in v20 the largest size, in v21 any code bits above its size.
.macro DCODES base, groups, shift
    mov w12, #\groups
    movi v16.2d, #0xff
    movi v20.2d, #0
1:  ldp q0, q1, [\base], #32
    and v2.16b, v0.16b, v16.16b
    and v3.16b, v1.16b, v16.16b
    umax v20.4s, v20.4s, v2.4s
    umax v20.4s, v20.4s, v3.4s
    neg v2.2d, v2.2d
    neg v3.2d, v3.2d
    ushr v0.2d, v0.2d, #\shift
    ushr v1.2d, v1.2d, #\shift
    ushl v0.2d, v0.2d, v2.2d
    ushl v1.2d, v1.2d, v3.2d
    orr v21.16b, v21.16b, v0.16b
    orr v21.16b, v21.16b, v1.16b
    subs w12, w12, #1
    b.ne 1b
    umaxv s20, v20.4s
    fmov w12, s20
.endm

.p2align 4
.Ndeflate_write_leave:
    b .Ndeflate_write_body
.p2align 4
.Ndeflate_write:
    DWORK x2, x9, x10, .Ndeflate_write_leave
    tbnz x1, #63, .Ndeflate_write_leave
    DBYTES x0, x6, x7
    ldur x8, [x1, #-8]
    cmp x3, x7
    b.hi .Ndeflate_write_leave
    cmp x5, #8, lsl #12
    b.hi .Ndeflate_write_leave
    cmp x4, x5
    b.hi .Ndeflate_write_leave
    // Input and output must not share bytes.
    add x9, x6, x7
    add x10, x1, x8
    cmp x9, x1
    ccmp x10, x6, #0, hi
    b.hi .Ndeflate_write_leave
    ldp x11, x13, [x2]              // output position, pending bits
    cmp x11, x8
    b.hi .Ndeflate_write_leave
    ldr x14, [x2, #16]              // their count
    cmp x14, #7
    b.hi .Ndeflate_write_leave
    lsr x12, x13, x14
    cbnz x12, .Ndeflate_write_leave
    movi v21.2d, #0
    DAREA x15, x2, PACK_CODES
    mov x16, x15
    DCODES x16, 64, 8
    cmp w12, #14
    b.hi .Ndeflate_write_leave
    DCODES x16, 64, 8               // lengths 0 to 255
    cmp w12, #19
    b.hi .Ndeflate_write_leave
.irp i, 0, 1, 2
    ldr x12, [x16, #8 * \i]
    and x17, x12, #255
    cmp x17, #19
    b.hi .Ndeflate_write_leave
    lsr x12, x12, #8
    lsr x12, x12, x17
    cbnz x12, .Ndeflate_write_leave
.endr
    add x16, x16, #24
    mov x17, x16
    DCODES x17, 8, 16
    cmp w12, #14
    b.hi .Ndeflate_write_leave
    movi v20.2d, #0
    mov w12, #8
    mov x17, x16
1:  ldp q0, q1, [x17], #32
    uzp1 v0.4s, v0.4s, v1.4s
    ushr v0.4s, v0.4s, #8
    bic v0.4s, #0xff, lsl #8        // extra bits
    bic v0.4s, #0xff, lsl #16
    umax v20.4s, v20.4s, v0.4s
    subs w12, w12, #1
    b.ne 1b
    umaxv s20, v20.4s
    fmov w12, s20
    cmp w12, #13
    b.hi .Ndeflate_write_leave
    umaxv s21, v21.4s
    fmov w12, s21
    cbnz w12, .Ndeflate_write_leave

    stp x0, x1, [sp, #-96]!
    stp x2, x5, [sp, #16]
    stp x19, x20, [sp, #32]
    stp x21, x22, [sp, #48]
    stp x23, x24, [sp, #64]
    str x6, [sp, #80]
    DAREA x12, x2, PACK_LIST
    add x4, x12, x4, lsl #3
    add x5, x12, x5, lsl #3
    add x0, x6, x3
    add x3, x6, x7
    add x8, x1, x8
    add x1, x1, x11
    mov x2, x15
    mov x6, x13
    mov x7, x14
    mov x10, x16
    adrp x9, .Ndeflate_distances
    add x9, x9, :lo12:.Ndeflate_distances
    add x11, x2, #256 * 8           // length codes
    mov w23, #32768
    mov w24, #4
.p2align 4
.Ndeflate_write_next:
    cmp x4, x5
    b.hs .Ndeflate_write_done
    ldr x12, [x4]
    lsr x13, x12, #32               // literals
    ubfx x14, x12, #16, #9          // length
    and x15, x12, #0xffff           // distance
    cmp x13, x24
    csel x16, x13, x24, hi
    sub x17, x3, x0
    cmp x17, x16                    // signed: a match may pass the end
    b.lt .Ndeflate_write_hand
    sub x17, x8, x1
    sub x17, x17, #16
    cmp x17, x13, lsl #1
    b.lt .Ndeflate_write_hand
    cmp x14, #258
    b.hi .Ndeflate_write_hand
    sub x15, x15, #1
    cmp x14, #0
    ccmp x15, x23, #0, ne
    b.hs .Ndeflate_write_hand
    add x4, x4, #8
    // One to four literals, or none.
    sub x16, x13, #1
    and x16, x16, #3
    add x16, x16, #1
    cmp x13, #0
    csel x16, x16, xzr, ne
    ldr w17, [x0]
    and x19, x17, #255
    ubfx x20, x17, #8, #8
    ubfx x21, x17, #16, #8
    lsr x22, x17, #24
    ldr x19, [x2, x19, lsl #3]
    ldr x20, [x2, x20, lsl #3]
    ldr x21, [x2, x21, lsl #3]
    ldr x22, [x2, x22, lsl #3]
    csel x19, x19, xzr, ne
    cmp x16, #2
    csel x20, x20, xzr, hs
    csel x21, x21, xzr, hi
    cmp x16, #4
    csel x22, x22, xzr, hs
    add x0, x0, x16
    DADD x19, x17
    DADD x20, x17
    DADD x21, x17
    DADD x22, x17
    DFLUSH x17
    subs x13, x13, x16
    b.ne .Ndeflate_write_many
.Ndeflate_write_match:
    cbz x14, .Ndeflate_write_next
    add x0, x0, x14
    ldr x19, [x11, x14, lsl #3]
    DSLOT w20, x15, x9, x17
    ldr x20, [x10, x20, lsl #3]
    DADD x19, x17
    lsr x21, x20, #8                // extra bits, for a shift
    mov x22, #-1
    lsl x22, x22, x21
    bic x22, x15, x22
    lsl x22, x22, x20
    orr x22, x22, x20, lsr #16
    lsl x22, x22, x7
    orr x6, x6, x22
    add x7, x7, x20
    add x7, x7, x21
    DFLUSH x17
    b .Ndeflate_write_next
.Ndeflate_write_many:
    ldr w17, [x0], #4
    and x19, x17, #255
    ubfx x20, x17, #8, #8
    ubfx x21, x17, #16, #8
    lsr x22, x17, #24
    ldr x19, [x2, x19, lsl #3]
    ldr x20, [x2, x20, lsl #3]
    ldr x21, [x2, x21, lsl #3]
    ldr x22, [x2, x22, lsl #3]
    DADD x19, x17
    DADD x20, x17
    DADD x21, x17
    DADD x22, x17
    DFLUSH x17
    subs x13, x13, #4
    b.ne .Ndeflate_write_many
    b .Ndeflate_write_match
.Ndeflate_write_done:
    mov x16, #0
    b 1f
.Ndeflate_write_hand:
    mov x16, #1
1:  ldr x2, [sp, #16]
    ldr x17, [sp, #80]
    sub x3, x0, x17                 // input position
    ldr x17, [sp, #8]
    sub x17, x1, x17
    stp x17, x6, [x2]
    str x7, [x2, #16]
    DAREA x17, x2, PACK_LIST
    sub x4, x4, x17
    lsr x4, x4, #3
    ldp x19, x20, [sp, #32]
    ldp x21, x22, [sp, #48]
    ldp x23, x24, [sp, #64]
    ldp x2, x5, [sp, #16]
    ldp x0, x1, [sp], #96
    cbnz x16, .Ndeflate_write_leave
    ret
