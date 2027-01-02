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
// hook user_9600_flate_packIndexLong .Ndeflate_long
// hook user_9600_flate_packDeep .Ndeflate_deep
// hook user_9600_flate_packEntropy .Ndeflate_entropy
// hook user_9600_flate_packGreedy .Ndeflate_greedy
// hook user_9600_flate_packWalk .Ndeflate_walk
// hook user_9600_flate_packLiterals .Ndeflate_literals
// hook user_9600_flate_packPrice .Ndeflate_price
// hook user_9600_flate_packChoose .Ndeflate_choose
// hook user_9600_flate_packLengths .Ndeflate_sizes
// hook user_9600_flate_packWrite .Ndeflate_write
// hook user_9600_flate_packZero .Ndeflate_zero
// hook user_9600_flate_packMerge .Ndeflate_merge
// hook user_9600_flate_packMeasure .Ndeflate_measure
// hook user_9600_flate_packTables .Ndeflate_tables
// hook user_9600_flate_packRuns .Ndeflate_runs
// hook user_9600_flate_packHeader .Ndeflate_header

.equ PACK_WORDS, 98328
.equ PACK_PLAIN, 97136 * 8
.equ PACK_CURSOR, 3 * 8
.equ PACK_SEQUENCES, 4 * 8
.equ PACK_TALLY, 16 * 8
.equ PACK_BLOCK, 336 * 8
.equ PACK_MODEL, 656 * 8
.equ PACK_PRICES, 976 * 8
.equ PACK_CODES, 1536 * 8
.equ PACK_SIZES, 2880 * 8
.equ PACK_TREE, 3220 * 8
.equ PACK_ROWS, 4608 * 8
.equ PACK_FOUND, 12800 * 8
.equ PACK_COSTS, 29200 * 8
.equ PACK_LIST, 45600 * 8
.equ PACK_LIST_SIZE, 32768
.equ PACK_SCRATCH, 78688 * 8
.equ PACK_DEEP, 80752 * 8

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
84: add sp, sp, #16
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

// packIndexLong(data, work, from, count, size)
// The shift that drops all but five bytes moves into the multiplier.
.macro DLONG i
    ldr x10, [x0, #\i]
    mul x10, x10, x9
    lsr x10, x10, #51
    ldr x11, [x5, x10, lsl #3]
    add x12, x2, #\i
    str x11, [x4, #8 * \i]
    bfi x12, x11, #16, #48
    str x12, [x5, x10, lsl #3]
.endm

.Ndeflate_long_leave:
    b .Ndeflate_long_body
.p2align 4
.Ndeflate_long:
    DWORK x1, x9, x10, .Ndeflate_long_leave
    DBYTES x0, x6, x7
    cmp x3, #4, lsl #12
    b.hi .Ndeflate_long_leave
    cmp x2, x7
    b.hi .Ndeflate_long_leave
    sub x8, x7, x2
    add x9, x3, #7                  // 8 bytes from the last position
    cmp x8, x9
    b.lo .Ndeflate_long_leave
    movz x9, #0x7c15
    movk x9, #0x7f4a, lsl #16
    movk x9, #0x79b9, lsl #32
    movk x9, #0x9e37, lsl #48
    DAREA x5, x1, PACK_DEEP
    cmp x4, #8
    b.eq 1f
    lsl x9, x9, #24
    add x5, x5, #16, lsl #12        // behind 8192 rows
1:  DAREA x4, x1, PACK_COSTS
    add x0, x6, x2
    subs x3, x3, #4
    b.lo 3f
2:  DLONG 0
    DLONG 1
    DLONG 2
    DLONG 3
    add x0, x0, #4
    add x2, x2, #4
    add x4, x4, #32
    subs x3, x3, #4
    b.hs 2b
3:  adds x3, x3, #4
    b.eq 5f
4:  DLONG 0
    add x0, x0, #1
    add x2, x2, #1
    add x4, x4, #8
    subs x3, x3, #1
    b.ne 4b
5:  ret

// packDeep(data, work, from, count, enough)
// The distances are clamped as in packSearch, so that no load leaves the input
// whatever the rows contain, and matches already at packFound are compared but
// never followed. x0 points at the current byte, x1 at its match, x5 is the
// distance from there to its old row, x6 the end of the input, x7 the length
// of the best match here and x8 minus its distance, x30 is enough.
.macro DFULL bit, offset, careful
    tbz x16, #\bit, 79f
    add x14, x0, \offset
    mov x9, #16
.if \careful
75: add x15, x9, #16
    cmp x15, x17
    b.hi 77f
.else
75:
.endif
    ldr q4, [x0, x9]
    ldr q5, [x14, x9]
    cmeq v4.16b, v4.16b, v5.16b
    shrn v4.8b, v4.8h, #4
    fmov x15, d4
    mvn x15, x15
    cbnz x15, 76f
    add x9, x9, #16
.if \careful
    b 75b
.else
    cmp x9, #258
    b.lo 75b
    mov w9, #258
    b 78f
.endif
76: rbit x15, x15
    clz x15, x15
    add x9, x9, x15, lsr #2
.if \careful
    b 78f
77: cmp x9, x17
    b.hs 78f
    ldrb w15, [x0, x9]
    ldrb w4, [x14, x9]
    cmp w15, w4
    b.ne 78f
    add x9, x9, #1
    b 77b
.else
    cmp x9, #258
    mov w15, #258
    csel x9, x9, x15, lo
.endif
78: cmp x9, x7
    csel x7, x9, x7, hi
    csel x8, \offset, x8, hi
79:
.endm

.macro DDEEP near
.p2align 4
1:  ldr x15, [x1]                   // the match so far
    ubfx x9, x15, #16, #9
    cmp x9, x30
    b.hs 6f
    cmp x7, #64
    b.hi 5f
    ldr d0, [x1, x5]
    sub v0.4h, v0.4h, v1.4h
    smin v0.4h, v0.4h, v31.4h
.if \near
    smax v0.4h, v0.4h, v26.4h
.endif
    fmov x9, d0
    sxth x10, w9
    sbfx x11, x9, #16, #16
    sbfx x12, x9, #32, #16
    asr x13, x9, #48
    ldr q2, [x0]
    ldr q3, [x0, x10]
    ldr q4, [x0, x11]
    ldr q5, [x0, x12]
    ldr q6, [x0, x13]
    cmeq v3.16b, v3.16b, v2.16b
    cmeq v4.16b, v4.16b, v2.16b
    cmeq v5.16b, v5.16b, v2.16b
    cmeq v6.16b, v6.16b, v2.16b
    bit v3.16b, v4.16b, v28.16b
    bit v3.16b, v5.16b, v29.16b
    bit v3.16b, v6.16b, v30.16b
    shrn v3.8b, v3.8h, #4
    fmov x14, d3
    mvn x14, x14
    orr x14, x14, x14, lsl #4
    orr x14, x14, x14, lsl #8
    orr x14, x14, x14, lsl #16
    orr x14, x14, x14, lsl #32
    mvn x14, x14
    lsr x16, x14, #60               // candidates equal in all 16 bytes
    clz x14, x14
    cbnz x16, 3f
    ubfiz x12, x14, #4, #2
    lsr x12, x9, x12
    sxth x8, w12
    mov w9, #16
    sub x7, x9, x14, lsr #2
    // Compare lengths, then distances. Few candidates win.
2:  ldr x9, [x1]
    and x10, x9, #0x1ff0000
    sub x10, x10, w9, uxth
    add x11, x8, x7, lsl #16
    cmp x11, x10
    ccmp x7, #3, #0, gt
    b.ls 7f
    // Equal bytes before both ends, as in packSearch.
.if \near
    add x12, x2, x8
    cmp x12, #16
    csel x12, x8, xzr, hs
    csetm x14, hs
    sub x13, x0, #16
    csel x13, x13, x0, hs
    ldr q4, [x13]
    ldr q5, [x13, x12]
.else
    add x12, x0, x8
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
    and x12, x12, x14
.endif
    mov w14, #258
    sub x14, x14, x7
    cmp x12, x14
    csel x12, x12, x14, lo
    sub x13, x11, x8, lsl #1
    add x13, x13, x12, lsl #32
    str x13, [x1]
7:  add x1, x1, #8
    add x0, x0, #1
    add v1.4h, v1.4h, v27.4h
.if \near
    add x2, x2, #1
    sqsub v26.4h, v26.4h, v27.4h
.endif
    subs x3, x3, #1
    b.ne 1b
    b .Ndeflate_deep_done
// The match here is good enough. Its distance may be forged, so the next
// position must not take it over.
6:  mov x7, #0
    add x0, x0, #1
    add x1, x1, #8
    add v1.4h, v1.4h, v27.4h
.if \near
    add x2, x2, #1
    sqsub v26.4h, v26.4h, v27.4h
.endif
    subs x3, x3, #1
    b.ne 1b
    b .Ndeflate_deep_done
// Measure the candidates that match in all 16 bytes, the first one first.
3:  sub x17, x6, x0
    mov x7, #0
    cmp x17, #274
    b.lo 4f
    DFULL 3, x10, 0
    DFULL 2, x11, 0
    DFULL 1, x12, 0
    DFULL 0, x13, 0
    b 2b
4:  mov w9, #258
    cmp x17, x9
    csel x17, x17, x9, lo
    DFULL 3, x10, 1
    DFULL 2, x11, 1
    DFULL 1, x12, 1
    DFULL 0, x13, 1
    b 2b
// The rest of a long match, which may have been cut off at 258 bytes.
5:  sub x7, x7, #1
    sub x9, x6, x0
    cmp x7, #257
    b.ne 2b
    cmp x9, #258
    b.lo 2b
    add x10, x0, x8
    ldrb w9, [x0, #257]
    ldrb w10, [x10, #257]
    cmp w9, w10
    cinc x7, x7, eq
    b 2b
.endm

.Ndeflate_deep_leave:
    b .Ndeflate_deep_body
.p2align 4
.Ndeflate_deep:
    DWORK x1, x9, x10, .Ndeflate_deep_leave
    DBYTES x0, x6, x7
    cbz x3, .Ndeflate_deep_leave
    cmp x3, #4, lsl #12
    b.hi .Ndeflate_deep_leave
    cmp x2, x7
    b.hi .Ndeflate_deep_leave
    sub x8, x7, x2
    add x9, x3, #15                 // 16 bytes from the last position
    cmp x8, x9
    b.lo .Ndeflate_deep_leave
    str x30, [sp, #-16]!
    mov x30, x4
    add x0, x6, x2
    add x6, x6, x7
    DAREA x1, x1, PACK_FOUND
    movz x5, #((PACK_COSTS - PACK_FOUND) & 0xffff)
    movk x5, #((PACK_COSTS - PACK_FOUND) >> 16), lsl #16
    mov x7, #0
    mov x8, #0
    cbnz x2, .Ndeflate_deep_enter
    // Position zero has nothing before it.
    ldr x9, [x1]
    ubfx x9, x9, #16, #9
    cmp x9, x4
    b.hs .Ndeflate_deep_enter
    add x0, x0, #1
    add x1, x1, #8
    mov x2, #1
    subs x3, x3, #1
    b.eq .Ndeflate_deep_done
.Ndeflate_deep_enter:
    dup v1.4h, w2
    movi v31.2d, #0xffffffffffffffff
    movi v28.16b, #0x44
    movi v29.16b, #0x22
    movi v30.16b, #0x11
    movi v27.4h, #1
    mov w9, #(32768 + 16)           // 16 bytes before the farthest candidate
    cmp x2, x9
    b.lo .Ndeflate_deep_near
    DDEEP 0
.Ndeflate_deep_near:
    neg x9, x2
    mov x10, #-32768
    cmp x9, x10
    csel x9, x9, x10, gt
    dup v26.4h, w9
    DDEEP 1
.Ndeflate_deep_done:
    ldr x30, [sp], #16
    ret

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

// Count the literals from \from up to \to, in groups of four while they last.
// x10 points at the counts. Uses x9, x15, x16, x17 and x14.
.macro DLITERALS from, to
    sub \to, \to, \from
    subs \to, \to, #4
    b.lo 62f
61: ldr w9, [\from], #4
    and x15, x9, #255
    ubfx x16, x9, #8, #8
    ubfx x17, x9, #16, #8
    lsr x9, x9, #24
    DCOUNT x10, x15, x14
    DCOUNT x10, x16, x14
    DCOUNT x10, x17, x14
    DCOUNT x10, x9, x14
    subs \to, \to, #4
    b.hs 61b
62: adds \to, \to, #4
    b.eq 64f
63: ldrb w9, [\from], #1
    DCOUNT x10, x9, x14
    subs \to, \to, #1
    b.ne 63b
64:
.endm

// packWalk(data, work, base, from, end, stop, stride)
// Three searches run side by side without a branch, and only the best one
// is measured past 16 bytes. All matches are found here by comparing input
// at clamped positions, whatever the rows contain. A second copy of the loop
// takes more care, for the first 32 KiB and the last bytes before stop. At a
// full list the cursor and the end of the list are all that the Vela body
// needs to carry on.
//
// x0 input, x1 the score of no match, x2 first position of the three, x3 the
// last one allowed, x4 rows, x5 shift to index them, x6 cursor, x7 next
// sequence, x8 end of the list, x10 counts, x11 input length, x12 and x13
// slot tables, x14 stride, x28 is 16. The best match so far has its length
// << 16 minus its distance in x19, score x20, position x21 (as an address)
// and bytes before it x22.
//
// On the stack: the arguments from 0, the end of the collected literals at
// 56, callee-saved registers from 64, the last address that allows a search
// at 144 and the address of stop at 152.
.macro DTRY first, near, stride
    ldr d0, [x15], #8
    sub v0.4h, v0.4h, v1.4h
    add v1.4h, v1.4h, v27.4h
    smin v0.4h, v0.4h, v31.4h
.if \near
    smax v0.4h, v0.4h, v26.4h
    sqsub v26.4h, v26.4h, v27.4h
.endif
    fmov x23, d0
.if \near
    ldr x24, [sp, #144]             // last address that allows a search
    cmp x16, x24
    csel x16, x16, x24, ls
    csel x23, x23, xzr, ls
.endif
    sxth x24, w23
    sbfx x25, x23, #16, #16
    sbfx x26, x23, #32, #16
    asr x27, x23, #48
    ldr q2, [x16]
    ldr q3, [x16, x24]
    ldr q4, [x16, x25]
    ldr q5, [x16, x26]
    ldr q6, [x16, x27]
    cmeq v3.16b, v3.16b, v2.16b
    cmeq v4.16b, v4.16b, v2.16b
    cmeq v5.16b, v5.16b, v2.16b
    cmeq v6.16b, v6.16b, v2.16b
    bit v3.16b, v4.16b, v28.16b
    bit v3.16b, v5.16b, v29.16b
    bit v3.16b, v6.16b, v30.16b
    shrn v3.8b, v3.8h, #4
    fmov x24, d3
    mvn x24, x24
    orr x24, x24, x24, lsl #4
    orr x24, x24, x24, lsl #8
    orr x24, x24, x24, lsl #16
    orr x24, x24, x24, lsl #32
    mvn x24, x24
    clz x24, x24
    ubfiz x25, x24, #4, #2
    lsr x25, x23, x25
    sxth x25, w25                   // minus the distance
    sub x24, x28, x24, lsr #2       // equal bytes
.if \near
    cmp x25, #0                     // no candidates here
    csel x24, x24, xzr, ne
    ldr x26, [sp, #152]
    sub x26, x26, x16
    cmp x24, x26
    csel x24, x24, x26, lo          // not beyond stop
    sub x26, x16, x0
    add x26, x26, x25
    cmp x26, #16
    csel x26, x25, xzr, hs          // compare the input with itself
    csel x27, x28, xzr, hs
    sub x23, x16, #16
    csel x23, x23, x16, hs
    ldr q4, [x23]
    ldr q5, [x23, x26]
.else
    add x26, x16, x25
    ldur q4, [x16, #-16]
    ldur q5, [x26, #-16]
.endif
    cmeq v4.16b, v4.16b, v5.16b
    shrn v4.8b, v4.8h, #4
.if \near
    fmov x23, d4
    mvn x23, x23
    clz x23, x23
    lsr x23, x23, #2
    cmp x23, x27
    csel x27, x23, x27, lo
.else
    fmov x27, d4
    mvn x27, x27
    clz x27, x27
    lsr x27, x27, #2
.endif
    cmp x27, x17
    csel x27, x27, x17, lo          // not before the cursor
    add x26, x25, x24, lsl #16
    neg x25, x25
    clz x25, x25
    add x24, x24, x27, lsl #1
    sub x24, x24, x17
    add x24, x24, x24, lsl #1
    add x24, x24, x25
    cmp x26, #47, lsl #12           // 3 << 16 minus 4096
.if \first
    csel x20, x24, x1, ge
    mov x19, x26
    mov x21, x16
    mov x22, x27
.else
    csel x24, x24, x1, ge
    cmp x24, x20
    csel x20, x24, x20, gt
    csel x19, x26, x19, gt
    csel x21, x16, x21, gt
    csel x22, x27, x22, gt
.endif
    add x16, x16, \stride
    add x17, x17, \stride
.endm

.macro DWALK near
.p2align 4
1:  add x2, x6, x14                 // round the cursor up to a search
    sub x2, x2, #1
    neg x9, x14
    and x2, x2, x9
.if \near
.Ndeflate_walk_enter:
.else
.Ndeflate_walk_far:
.endif
2:  cmp x2, x3
.if \near
    b.hi .Ndeflate_walk_tail
.else
    b.gt .Ndeflate_walk_last
.endif
    lsl x15, x2, x5
    add x15, x4, x15
    add x16, x0, x2
    sub x17, x2, x6
    dup v1.4h, w2
.if \near
    neg x9, x2
    cmn x9, #8, lsl #12
    mov x23, #-32768
    csel x9, x9, x23, gt
    dup v26.4h, w9
.endif
    DTRY 1, \near, x14
    DTRY 0, \near, x14
    DTRY 0, \near, x14
    cmp x20, x1
    b.eq 8f
    cmp x7, x8
    b.hs .Ndeflate_walk_hand
    add x24, x19, #16, lsl #12
    lsr x24, x24, #16               // equal bytes
    sxth x25, w19                   // minus the distance
    sub x20, x21, x22               // address of the match
    add x22, x21, x24               // and of its end
    cmp x24, #16
    b.eq 5f
3:  sub x22, x22, x20               // length
    sub x20, x20, x0                // position
    sub x21, x20, x6                // literals
    neg x24, x25
    add x23, x24, x22, lsl #16
    add x23, x23, x21, lsl #32
    str x23, [x7], #8
    // Collect the literals. Searches end 16 bytes before the input does.
    add x6, x0, x6
    ldr q7, [x6]
    ldr x17, [sp, #56]
    str q7, [x17]
    cmp x21, #16
    add x21, x21, x17
    str x21, [sp, #56]
    b.hi 7f
4:  ldrb w17, [x12, x22]
    add x17, x17, #257
    DCOUNT x10, x17, x21
    sub x25, x24, #1
    DSLOT w23, x25, x13, x24
    add x23, x23, #288
    DCOUNT x10, x23, x21
    add x6, x20, x22
    b 1b
// Measure the rest of the match, up to 258 bytes or stop.
5:  ldr x9, [sp, #152]
    add x23, x20, #258
    cmp x23, x9
    csel x23, x23, x9, lo
    add x9, x0, x11
    sub x9, x9, #16
6:  cmp x22, x9
    b.hi 9f
    ldr q4, [x22]
    ldr q5, [x22, x25]
    cmeq v4.16b, v4.16b, v5.16b
    shrn v4.8b, v4.8h, #4
    fmov x24, d4
    mvn x24, x24
    rbit x26, x24
    clz x26, x26
    add x22, x22, x26, lsr #2
    cmp x22, x23
    b.hs 10f
    cbz x24, 6b
    b 3b
9:  cmp x22, x23
    b.hs 10f
    ldrb w24, [x22]
    ldrb w26, [x22, x25]
    cmp w24, w26
    b.ne 3b
    add x22, x22, #1
    b 9b
10: mov x22, x23
    b 3b
7:  ldr q7, [x6, #16]!
    str q7, [x17, #16]!
    add x23, x17, #16
    cmp x23, x21
    b.lo 7b
    b 4b
8:  add x2, x2, x14, lsl #1
    add x2, x2, x14
    b 2b
.endm

.Ndeflate_walk_leave:
    b .Ndeflate_walk_body
.p2align 4
.Ndeflate_walk:
    DWORK x1, x9, x10, .Ndeflate_walk_leave
    DBYTES x0, x12, x11
    sub x9, x6, #1
    cmp x9, #3
    b.hi .Ndeflate_walk_leave
    cmp x6, #3
    b.eq .Ndeflate_walk_leave
    cmp x11, #16
    b.lo .Ndeflate_walk_leave
    tst x2, #3
    b.ne .Ndeflate_walk_leave
    sub x10, x3, x2
    tst x10, x9                     // from lies on a search
    b.ne .Ndeflate_walk_leave
    // from < end <= stop <= length, and one segment at most. The walk starts
    // at the cursor if from lies before it, so from may even precede base.
    cmp x3, x4
    b.hs .Ndeflate_walk_leave
    cmp x4, x5
    b.hi .Ndeflate_walk_leave
    cmp x5, x11
    b.hi .Ndeflate_walk_leave
    sub x9, x4, x2
    cmp x9, #4, lsl #12
    b.hi .Ndeflate_walk_leave
    ldp x10, x7, [x1, #PACK_CURSOR]
    cmp x10, x2
    b.lo .Ndeflate_walk_leave
    cmp x10, x4
    b.hi .Ndeflate_walk_leave
    cmp x7, #8, lsl #12
    b.hs .Ndeflate_walk_leave
// The walk itself, for checked arguments: x12 and x11 are the address and
// length of the input, x10 the cursor and x7 the sequences so far. from may
// equal end. It reaches the Vela body only if the list is full.
.Ndeflate_walk_core:
    stp x0, x1, [sp, #-160]!
    stp x2, x3, [sp, #16]
    stp x4, x5, [sp, #32]
    DAREA x15, x1, PACK_SCRATCH
    stp x6, x15, [sp, #48]
    stp x19, x20, [sp, #64]
    stp x21, x22, [sp, #80]
    stp x23, x24, [sp, #96]
    stp x25, x26, [sp, #112]
    stp x27, x28, [sp, #128]
    mov x14, x6
    mov x6, x10
    mov x0, x12
    sub x9, x4, #1                  // last position of the walk
    sub x10, x11, #16
    cmp x9, x10
    csel x9, x9, x10, lo            // the last position with a search
    add x10, x0, x9
    add x15, x0, x5
    stp x10, x15, [sp, #144]
    mov x15, x3                     // where to start
    sub x10, x5, #16
    subs x10, x10, x14, lsl #1
    mov x3, x9
    mov w9, #3                      // 1, 2, 4 to a shift of 3, 2, 1
    sub x5, x9, x14, lsr #1
    DAREA x4, x1, PACK_FOUND
    lsl x9, x2, x5
    sub x4, x4, x9
    DAREA x9, x1, PACK_LIST
    add x7, x9, x7, lsl #3
    add x8, x9, #(PACK_LIST_SIZE * 8 >> 12), lsl #12
    mov x2, x15
    cmp x2, x6
    b.hs 1f
    add x2, x6, x14                 // round the cursor up to a search
    sub x2, x2, #1
    neg x9, x14
    and x2, x2, x9
1:  mov w9, #(32768 + 16)           // 16 bytes before the farthest candidate
    cmp x15, x9
    add x9, x1, #PACK_TALLY
    adrp x12, .Ndeflate_lengths
    add x12, x12, :lo12:.Ndeflate_lengths
    adrp x13, .Ndeflate_distances
    add x13, x13, :lo12:.Ndeflate_distances
    mov x1, #-65536
    mov x28, #16
    dup v27.4h, w14
    movi v31.2d, #0xffffffffffffffff
    movi v28.16b, #0x44
    movi v29.16b, #0x22
    movi v30.16b, #0x11
    mov x15, x10
    mov x10, x9
    b.lo .Ndeflate_walk_enter
    // Here all three searches must lie at least 16 bytes before stop, signed.
    sub x3, x3, x14, lsl #1
    cmp x3, x15
    csel x3, x3, x15, lt
    b .Ndeflate_walk_far
    DWALK 0
.Ndeflate_walk_last:
    ldr x3, [sp, #144]
    sub x3, x3, x0
    b .Ndeflate_walk_enter
    DWALK 1
// Literals up to the end of the segment.
.Ndeflate_walk_tail:
    ldr x3, [sp, #32]               // end
    mov x28, #0
    subs x21, x3, x6
    b.ls 2f
    cmp x7, x8
    b.hs .Ndeflate_walk_hand
    lsl x17, x21, #32
    str x17, [x7], #8
    add x6, x0, x6
1:  ldrb w17, [x6], #1
    DCOUNT x10, x17, x23
    subs x21, x21, #1
    b.ne 1b
    mov x6, x3
    b 2f
.Ndeflate_walk_hand:
    mov x28, #1
2:  ldr x1, [sp, #8]
    DAREA x5, x1, PACK_LIST
    sub x7, x7, x5
    lsr x7, x7, #3
    str x6, [x1, #PACK_CURSOR]
    str x7, [x1, #PACK_SEQUENCES]
    // Count the collected literals, in groups of four while they last.
    DAREA x5, x1, PACK_SCRATCH
    ldr x6, [sp, #56]
    DLITERALS x5, x6
    mov x7, x28
    ldp x19, x20, [sp, #64]
    ldp x21, x22, [sp, #80]
    ldp x23, x24, [sp, #96]
    ldp x25, x26, [sp, #112]
    ldp x27, x28, [sp, #128]
    ldp x2, x3, [sp, #16]
    ldp x4, x5, [sp, #32]
    ldr x6, [sp, #48]
    ldp x0, x1, [sp], #160
    cbnz x7, .Ndeflate_walk_leave
    ret

// packGreedy(data, work, from, count, stride)
// Both halves of a segment at once. Each step waits for the match before it,
// so two walks that know nothing of each other fill the time. Lane a is the
// first half with the registers of packWalk, lane b the second, with its
// position in x8, cursor in x11 and next sequence in x30. Its sequences go to
// packCosts until the first half is complete. The steps stop together when
// either lane comes near the end of its half, and packWalk's loop finishes one
// half and then the other. Anything but a full segment behind the first
// 32 KiB, with room in the list for every match, is left to the Vela body.
//
// On the stack: the arguments from 0, the ends of the collected literals at
// 40 and 48, the input length at 56, callee-saved registers from 64, x30 at
// 144, the address of each lane's stop at 152 and 160, and the last address
// with 16 bytes of input at 168.
.macro DLANE lane, at, wide, cursor, next, literals, stop
.Ndeflate_pair_\lane:
.ifc \lane, a
    cmp \at, x3
.else
    sub x9, \at, #2, lsl #12
    cmp x9, x3
.endif
    b.gt .Ndeflate_pair_done
    lsl x15, \at, x5
    add x15, x4, x15
    add x16, x0, \at
    sub x17, \at, \cursor
    dup v1.4h, \wide
    DTRY 1, 0, x14
    DTRY 0, 0, x14
    DTRY 0, 0, x14
    cmp x20, x1
    b.eq .Ndeflate_pair_none_\lane
    add x24, x19, #16, lsl #12
    lsr x24, x24, #16               // equal bytes
    sxth x25, w19                   // minus the distance
    sub x20, x21, x22               // address of the match
    add x22, x21, x24               // and of its end
    cmp x24, #16
    b.eq .Ndeflate_pair_full_\lane
.Ndeflate_pair_found_\lane:
    sub x22, x22, x20               // length
    sub x20, x20, x0                // position
    sub x21, x20, \cursor           // literals
    neg x24, x25
    add x23, x24, x22, lsl #16
    add x23, x23, x21, lsl #32
    str x23, [\next], #8
    add x19, x0, \cursor
    ldr q7, [x19]
    ldr x17, [sp, #\literals]
    str q7, [x17]
    cmp x21, #16
    add x21, x21, x17
    str x21, [sp, #\literals]
    b.hi .Ndeflate_pair_many_\lane
.Ndeflate_pair_count_\lane:
    ldrb w17, [x12, x22]
    add x17, x17, #257
    DCOUNT x10, x17, x21
    sub x25, x24, #1
    DSLOT w23, x25, x13, x24
    add x23, x23, #288
    DCOUNT x10, x23, x21
    add \cursor, x20, x22
    add \at, \cursor, x14
    sub \at, \at, #1
    neg x9, x14
    and \at, \at, x9
.Ndeflate_pair_next_\lane:
.endm

// The rare paths of a lane, out of the way.
.macro DLANE_REST lane, at, next, stop
.Ndeflate_pair_none_\lane:
    add \at, \at, x14, lsl #1
    add \at, \at, x14
    b .Ndeflate_pair_next_\lane
.Ndeflate_pair_many_\lane:
    ldr q7, [x19, #16]!
    str q7, [x17, #16]!
    add x23, x17, #16
    cmp x23, x21
    b.lo .Ndeflate_pair_many_\lane
    b .Ndeflate_pair_count_\lane
.Ndeflate_pair_full_\lane:
    ldp x9, x24, [sp, #\stop]
.ifc \lane, a
    ldr x24, [sp, #168]
.endif
    add x23, x20, #258
    cmp x23, x9
    csel x23, x23, x9, lo
6:  cmp x22, x24
    b.hi 9f
    ldr q4, [x22]
    ldr q5, [x22, x25]
    cmeq v4.16b, v4.16b, v5.16b
    shrn v4.8b, v4.8h, #4
    fmov x9, d4
    mvn x9, x9
    rbit x26, x9
    clz x26, x26
    add x22, x22, x26, lsr #2
    cmp x22, x23
    b.hs 10f
    cbz x9, 6b
    b .Ndeflate_pair_found_\lane
9:  cmp x22, x23
    b.hs 10f
    ldrb w9, [x22]
    ldrb w26, [x22, x25]
    cmp w9, w26
    b.ne .Ndeflate_pair_found_\lane
    add x22, x22, #1
    b 9b
10: mov x22, x23
    b .Ndeflate_pair_found_\lane
.endm

.Ndeflate_greedy_leave:
    b .Ndeflate_greedy_body
.p2align 4
.Ndeflate_greedy:
    DWORK x1, x9, x10, .Ndeflate_greedy_leave
    DBYTES x0, x12, x11
    cmp x3, #4, lsl #12
    b.ne .Ndeflate_greedy_leave
    sub x9, x4, #1
    cmp x9, #3
    b.hi .Ndeflate_greedy_leave
    cmp x4, #3
    b.eq .Ndeflate_greedy_leave
    tst x2, #3
    b.ne .Ndeflate_greedy_leave
    mov w9, #(32768 + 16)           // 16 bytes before the farthest candidate
    cmp x2, x9
    b.lo .Ndeflate_greedy_leave
    cmp x2, x11
    b.hi .Ndeflate_greedy_leave
    sub x9, x11, x2
    cmp x9, #4, lsl #12
    b.lo .Ndeflate_greedy_leave
    // from <= cursor <= from + 8192, and room for 2 * 2732 sequences.
    ldp x10, x7, [x1, #PACK_CURSOR]
    sub x9, x10, x2
    cmp x9, #2, lsl #12
    b.hi .Ndeflate_greedy_leave
    mov w9, #(PACK_LIST_SIZE - 2 * 2736)
    cmp x7, x9
    b.hi .Ndeflate_greedy_leave
    stp x0, x1, [sp, #-176]!
    stp x2, x3, [sp, #16]
    str x4, [sp, #32]
    DAREA x15, x1, PACK_SCRATCH
    add x16, x15, #2, lsl #12
    add x16, x16, #16               // stores reach 16 bytes past the first
    stp x15, x16, [sp, #40]
    str x11, [sp, #56]
    stp x19, x20, [sp, #64]
    stp x21, x22, [sp, #80]
    stp x23, x24, [sp, #96]
    stp x25, x26, [sp, #112]
    stp x27, x28, [sp, #128]
    str x30, [sp, #144]
    mov x0, x12
    mov x14, x4
    mov x6, x10
    add x8, x2, #2, lsl #12         // the second half starts at its cursor
    add x9, x0, x8
    str x9, [sp, #152]
    add x9, x0, x11
    sub x10, x9, #16
    stp x9, x10, [sp, #160]
    sub x3, x8, #16                 // the last position with three searches
    sub x3, x3, x14, lsl #1
    mov x11, x8
    mov w9, #3                      // 1, 2, 4 to a shift of 3, 2, 1
    sub x5, x9, x14, lsr #1
    DAREA x4, x1, PACK_FOUND
    lsl x9, x2, x5
    sub x4, x4, x9
    DAREA x9, x1, PACK_LIST
    add x7, x9, x7, lsl #3
    DAREA x30, x1, PACK_COSTS
    add x2, x6, x14                 // round the cursor up to a search
    sub x2, x2, #1
    neg x9, x14
    and x2, x2, x9
    add x10, x1, #PACK_TALLY
    adrp x12, .Ndeflate_lengths
    add x12, x12, :lo12:.Ndeflate_lengths
    adrp x13, .Ndeflate_distances
    add x13, x13, :lo12:.Ndeflate_distances
    mov x1, #-65536
    mov x28, #16
    dup v27.4h, w14
    movi v31.2d, #0xffffffffffffffff
    movi v28.16b, #0x44
    movi v29.16b, #0x22
    movi v30.16b, #0x11
.p2align 4
    DLANE a, x2, w2, x6, x7, 40, 152
    DLANE b, x8, w8, x11, x30, 48, 160
    b .Ndeflate_pair_a
    DLANE_REST a, x2, x7, 152
    DLANE_REST b, x8, x30, 160
.Ndeflate_pair_done:
    // Count the literals of both lanes. x10 still points at the counts.
    ldr x1, [sp, #8]
    DAREA x19, x1, PACK_LIST
    sub x7, x7, x19
    lsr x7, x7, #3
    stp x6, x7, [x1, #PACK_CURSOR]
    DAREA x19, x1, PACK_SCRATCH
    ldp x20, x21, [sp, #40]
    DLITERALS x19, x20
    DAREA x19, x1, (PACK_SCRATCH + 8192 + 16)
    DLITERALS x19, x21
    // The rest of the first half, whose matches end before the second.
    mov x19, x8
    mov x20, x11
    mov x21, x30
    mov x3, x2
    ldr x2, [sp, #16]
    add x4, x2, #2, lsl #12
    mov x5, x4
    ldr x6, [sp, #32]
    mov x12, x0
    ldr x11, [sp, #56]
    ldr x10, [x1, #PACK_CURSOR]
    bl .Ndeflate_walk_core
    // Put the sequences of the second half behind it.
    ldp x0, x1, [sp]
    ldr x7, [x1, #PACK_SEQUENCES]
    DAREA x9, x1, PACK_LIST
    add x9, x9, x7, lsl #3
    DAREA x10, x1, PACK_COSTS
    subs x12, x21, x10
    add x7, x7, x12, lsr #3
    b.eq 2f
    tbz x12, #3, 1f
    ldr x13, [x10], #8
    str x13, [x9], #8
    subs x12, x12, #8
    b.eq 2f
1:  ldr q0, [x10], #16
    str q0, [x9], #16
    subs x12, x12, #16
    b.ne 1b
2:  stp x20, x7, [x1, #PACK_CURSOR]
    ldr x2, [sp, #16]
    mov x3, x19
    add x4, x2, #4, lsl #12
    and x12, x0, #0x7fffffffffffffff
    ldr x11, [sp, #56]
    mov x5, x11
    ldr x6, [sp, #32]
    tbz x0, #63, 3f
    ldr x12, [x12]
3:  mov x10, x20
    bl .Ndeflate_walk_core
    ldp x19, x20, [sp, #64]
    ldp x21, x22, [sp, #80]
    ldp x23, x24, [sp, #96]
    ldp x25, x26, [sp, #112]
    ldp x27, x28, [sp, #128]
    ldr x30, [sp, #144]
    add sp, sp, #176
    ret

// packLiterals(data, work, from, to)
.Ndeflate_literals_leave:
    b .Ndeflate_literals_body
.p2align 4
.Ndeflate_literals:
    DWORK x1, x9, x10, .Ndeflate_literals_leave
    DBYTES x0, x6, x7
    cmp x3, x7
    b.hi .Ndeflate_literals_leave
    cmp x2, x3
    b.hi .Ndeflate_literals_leave
    add x10, x1, #PACK_TALLY
    add x5, x6, x2
    add x6, x6, x3
    DLITERALS x5, x6
    ret

// packPrice(work)
// Prices of four symbols at a time, in the fixed-point logarithms of
// packEntropy. Lengths get theirs through the slot they share. Counts below
// 2^22 keep the sums below 2^31.
.section .rodata
.p2align 4
.Ndeflate_extra:                    // extra bits of the slots, in units of 64
    .hword 0, 0, 0, 0, 0, 0, 0, 0, 64, 64, 64, 64, 128, 128, 128, 128
    .hword 192, 192, 192, 192, 256, 256, 256, 256, 320, 320, 320, 320, 0, 0, 0, 0
    .hword 0, 0, 0, 0, 64, 64, 128, 128, 192, 192, 256, 256, 320, 320, 384, 384
    .hword 448, 448, 512, 512, 576, 576, 640, 640, 704, 704, 768, 768, 832, 832, 896, 896
.text

// Prices of the counts in \count, given the logarithm of their sum in v24.
.macro DCHARGE count, result
    DLOG \count, v5
    cmeq v6.4s, \count\().4s, #0
    sub v5.4s, v24.4s, v5.4s
    bit v5.16b, v25.16b, v6.16b     // the most for an unseen symbol
    smax v5.4s, v5.4s, v26.4s
    smin \result\().4s, v5.4s, v27.4s
.endm

// The logarithm of one more than the sum of \n counts at \from, in v24.
.macro DTOTAL from, n
    movi v2.2d, #0
    mov w9, #(\n / 2)
1:  ldr q0, [\from], #16
    orr v22.16b, v22.16b, v0.16b
    add v2.2d, v2.2d, v0.2d
    subs w9, w9, #1
    b.ne 1b
    addp d2, v2.2d
    fmov x9, d2
    add x9, x9, #1
    dup v4.4s, w9
    DLOG v4, v24
    add v25.4s, v24.4s, v23.4s
.endm

.Ndeflate_price_leave:
    b .Ndeflate_price_body
.p2align 4
.Ndeflate_price:
    DWORK x0, x9, x10, .Ndeflate_price_leave
    movi v28.4s, #31
    movi v29.4s, #1
    movi v30.4s, #4, lsl #8
    movi v31.4s, #22
    movi v23.4s, #64
    movi v26.4s, #48
    movi v27.4s, #3, lsl #8
    orr v27.4s, #128                // 896
    movi v22.2d, #0
    DAREA x1, x0, PACK_MODEL
    DAREA x2, x0, PACK_PRICES
    DAREA x3, x0, PACK_SCRATCH
    add x4, x1, #288 * 8
    mov x5, x4
    DTOTAL x5, 30
    mov v17.16b, v24.16b
    mov v18.16b, v25.16b
    mov x5, x1
    DTOTAL x5, 286
    ushr v22.2d, v22.2d, #22
    umaxv s22, v22.4s
    fmov w9, s22
    cbnz w9, .Ndeflate_price_leave
    mov x5, x2
    mov w9, #64
1:  ldp q0, q1, [x1], #32
    uzp1 v4.4s, v0.4s, v1.4s
    DCHARGE v4, v5
    ushll v0.2d, v5.2s, #25
    ushll2 v1.2d, v5.4s, #25
    stp q0, q1, [x5], #32
    subs w9, w9, #1
    b.ne 1b
    mov x9, #0x2000000000000000
    stp x9, x9, [x5]
    stp x9, x9, [x5, #16]
    add x5, x5, #32
    // 29 slots of lengths, after the end of the block.
    adrp x10, .Ndeflate_extra
    add x10, x10, :lo12:.Ndeflate_extra
    add x1, x1, #8
    mov x6, x3
    mov w9, #7
1:  ldp q0, q1, [x1], #32
    uzp1 v4.4s, v0.4s, v1.4s
    DCHARGE v4, v5
    ldr d0, [x10], #8
    uaddw v5.4s, v5.4s, v0.4h
    str q5, [x6], #16
    subs w9, w9, #1
    b.ne 1b
    ldr d4, [x1]                    // slot 28 has no extra bits
    DCHARGE v4, v5
    str s5, [x6]
    adrp x6, .Ndeflate_lengths
    add x6, x6, :lo12:.Ndeflate_lengths
    add x6, x6, #3
    mov w9, #128
1:  ldrb w7, [x6], #1
    ldrb w8, [x6], #1
    ldr w7, [x3, x7, lsl #2]
    ldr w8, [x3, x8, lsl #2]
    lsl x7, x7, #25
    lsl x8, x8, #25
    stp x7, x8, [x5], #16
    subs w9, w9, #1
    b.ne 1b
    // Thirty distances.
    mov v24.16b, v17.16b
    mov v25.16b, v18.16b
    add x10, x10, #8
    mov w9, #7
1:  ldp q0, q1, [x4], #32
    uzp1 v4.4s, v0.4s, v1.4s
    DCHARGE v4, v5
    ldr d0, [x10], #8
    uaddw v5.4s, v5.4s, v0.4h
    ushll v0.2d, v5.2s, #25
    ushll2 v1.2d, v5.4s, #25
    stp q0, q1, [x5], #32
    subs w9, w9, #1
    b.ne 1b
    ldr q0, [x4]
    xtn v4.2s, v0.2d
    DCHARGE v4, v5
    ldr d0, [x10]
    uaddw v5.4s, v5.4s, v0.4h
    ushll v0.2d, v5.2s, #25
    str q0, [x5]
    ret

// packChoose(data, work, from, count, stride)
// The costs grow backwards from the end of the segment. At each position the
// best match is found away from the chain that links one position to the next,
// which is then only an addition, a comparison and a selection. The matches
// and prices are checked first, so sums cannot wrap. Then one step for each
// sequence walks forward over the choices.
//
// x0 input of the segment, x1 literal prices, x2 position, x3 costs, x4 the
// match after the next one, x5 length prices from minus one up with their
// length << 16 added, x6 distance prices plus one, x7 slots of distances, x8
// the count, x9 cost after this position, x10 to x13 start and end of the held
// match and its cost in full and trimmed, without the price of its length,
// x14 literals up to the next match.
.equ CHOOSE_DISTANCES, 264 * 8      // after the length prices in the scratch area

.macro DSTEP search, hold, clip
    ldrb w16, [x0, x2]
    sub x17, x11, x2
    ldr x16, [x1, x16, lsl #3]
    cmp x2, x10
    csel x17, x17, xzr, ge
    add x16, x16, x9                // a literal
    add x19, x5, x17, lsl #3
    ldp x20, x19, [x19]
    add x19, x19, x12               // the held match
    add x20, x20, x13               // and one byte less of it
.if \search
    ldr x21, [x4, #-8]!
    sub x22, x21, #1
    ubfx x23, x21, #16, #9          // length
    and x22, x22, #0x7fff           // distance - 1
.if \clip
    sub x24, x8, x2
    cmp x23, x24
    csel x23, x23, x24, lo
.endif
    DSLOT w24, x22, x7, x25
    add x25, x3, x2, lsl #3
    ldr x24, [x6, x24, lsl #3]
    add x25, x25, x23, lsl #3
    add x22, x22, x24               // price and number of the distance
    add x26, x5, x23, lsl #3
.if \hold
    ldp x25, x24, [x25, #-8]
    ldp x27, x26, [x26]
    and x24, x24, #0xfffffffffe000000
    and x25, x25, #0xfffffffffe000000
    add x24, x24, x22
    add x25, x25, x22
    add x26, x26, x24               // this match
    add x27, x27, x25               // and one byte less of it
    cmp x23, x17
    ccmp x23, #3, #0, hs
    add x22, x2, x23
    sub x28, x2, x21, lsr #32
    csel x20, x27, x20, hs
    csel x12, x24, x12, hs
    csel x13, x25, x13, hs
    csel x11, x22, x11, hs
    csel x10, x28, x10, hs
.else
    ldr x24, [x25]
    ldr x26, [x26, #8]
    and x24, x24, #0xfffffffffe000000
    add x24, x24, x22
    add x26, x26, x24
.endif
    cmp x26, x19
    csel x19, x26, x19, lo
.endif
    cmp x20, x19
    csel x19, x20, x19, lo
    and x21, x19, #0xfffffffffe000000
    cmp x19, x16
    csinc x14, xzr, x14, lo
    csel x19, x19, x16, lo
    csel x9, x21, x16, lo
    orr x19, x19, x14
    str x19, [x3, x2, lsl #3]
.endm

// Both positions of a pair, the second one first. Stop at position \stop.
.macro DPAIRS stride, clip, stop
1:  cmp x2, \stop
    b.ls 3f
    sub x2, x2, #1
    tbz x2, #0, 2f
.if \stride == 1
    DSTEP 1, 0, \clip
.else
    DSTEP 0, 0, \clip
.endif
    sub x2, x2, #1
2:  DSTEP 1, 1, \clip
    b 1b
3:
.endm

.Ndeflate_choose_leave:
    b .Ndeflate_choose_body
.p2align 4
.Ndeflate_choose:
    DWORK x1, x9, x10, .Ndeflate_choose_leave
    DBYTES x0, x6, x11
    sub x9, x4, #1
    cmp x9, #1
    b.hi .Ndeflate_choose_leave
    cbz x3, .Ndeflate_choose_leave
    cmp x3, #4, lsl #12
    b.hi .Ndeflate_choose_leave
    cmp x2, x11
    b.hi .Ndeflate_choose_leave
    sub x9, x11, x2
    cmp x3, x9
    b.hi .Ndeflate_choose_leave
    ldp x9, x7, [x1, #PACK_CURSOR]
    cmp x9, x2
    b.ne .Ndeflate_choose_leave
    mov w9, #(PACK_LIST_SIZE - 5470)    // room for matches of three bytes
    cmp x7, x9
    b.hi .Ndeflate_choose_leave
    // Prices lie in bits 25 to 40. Impossible lengths cost 2^61.
    DAREA x12, x1, PACK_PRICES
    add x13, x12, #260 * 8
    movi v4.2d, #0
    mov w9, #64
1:  ldp q0, q1, [x12], #32
    orr v4.16b, v4.16b, v0.16b
    orr v4.16b, v4.16b, v1.16b
    subs w9, w9, #1
    b.ne 1b
    mov w9, #143                    // 256 lengths and 30 distances
1:  ldr q0, [x13], #16
    orr v4.16b, v4.16b, v0.16b
    subs w9, w9, #1
    b.ne 1b
    ldp x13, x14, [x12]
    ldp x15, x16, [x12, #16]
    mov x9, #0x2000000000000000
    cmp x13, x9
    ccmp x14, x9, #0, eq
    ccmp x15, x9, #0, eq
    ccmp x16, x9, #0, eq
    b.ne .Ndeflate_choose_leave
    fmov x13, d4
    umov x14, v4.d[1]
    orr x13, x13, x14
    tst x13, #0xfffffe0001ffffff
    b.ne .Ndeflate_choose_leave
    // A match has a distance up to 32768 and, with the bytes before it, a
    // length up to 258. Its upper bits are zero.
    DAREA x12, x1, PACK_FOUND
    sub x14, x4, #1
    add x13, x3, x14
    lsr x13, x13, x14               // entries, for a stride of 1 or 2
    movi v4.2d, #0
    movi v5.2d, #0
    movi v6.4s, #1
    add x16, x12, x13, lsl #3       // their end
    subs x13, x13, #4
    b.lo 2f
1:  ldp q0, q1, [x12], #32
    uzp1 v2.4s, v0.4s, v1.4s
    uzp2 v3.4s, v0.4s, v1.4s
    ushr v0.4s, v2.4s, #16
    uqsub v2.4s, v2.4s, v6.4s
    uqadd v3.4s, v3.4s, v0.4s
    orr v4.16b, v4.16b, v2.16b
    umax v5.4s, v5.4s, v3.4s
    subs x13, x13, #4
    b.hs 1b
2:  adds x13, x13, #4
    b.eq 4f
3:  ldr d0, [x12], #8
    uzp1 v2.2s, v0.2s, v0.2s
    uzp2 v3.2s, v0.2s, v0.2s
    ushr v0.2s, v2.2s, #16
    uqsub v2.2s, v2.2s, v6.2s
    uqadd v3.2s, v3.2s, v0.2s
    orr v4.16b, v4.16b, v2.16b
    umax v5.4s, v5.4s, v3.4s
    subs x13, x13, #1
    b.ne 3b
4:  umaxv s5, v5.4s
    fmov w13, s5
    cmp w13, #258
    b.hi .Ndeflate_choose_leave
    ushr v4.4s, v4.4s, #15
    movi v6.4s, #1
    and v4.16b, v4.16b, v6.16b
    umaxv s4, v4.4s
    fmov w13, s4
    cbnz w13, .Ndeflate_choose_leave
    // From here on nothing can fail.
    stp x0, x1, [sp, #-144]!
    stp x2, x3, [sp, #16]
    stp x4, x30, [sp, #32]
    stp x19, x20, [sp, #48]
    stp x21, x22, [sp, #64]
    stp x23, x24, [sp, #80]
    stp x25, x26, [sp, #96]
    stp x27, x28, [sp, #112]
    str x11, [sp, #128]
    add x0, x6, x2
    mov x8, x3
    mov x2, x3
    mov x27, x4
    mov x4, x16
    DAREA x3, x1, PACK_COSTS
    DAREA x5, x1, PACK_SCRATCH
    DAREA x1, x1, PACK_PRICES
    add x12, x1, #256 * 8
    mov x13, x5
    mov w9, #130
    movi v2.2d, #0xffffffffffffffff
    movi v3.2d, #0
    mov x14, #0x10000
    fmov d3, x14
    sshll v2.2d, v2.2s, #16
    ext v3.16b, v3.16b, v3.16b, #8
    add v2.2d, v2.2d, v3.2d         // -1 << 16 and 0 << 16
    mov x14, #0x20000
    dup v3.2d, x14
1:  ldr q0, [x12], #16
    add v0.2d, v0.2d, v2.2d
    add v2.2d, v2.2d, v3.2d
    str q0, [x13], #16
    subs w9, w9, #1
    b.ne 1b
    DAREA x6, x5, CHOOSE_DISTANCES
    mov x13, x6
    mov w9, #15
    mov x14, #1
    dup v3.2d, x14
1:  ldr q0, [x12], #16
    add v0.2d, v0.2d, v3.2d
    str q0, [x13], #16
    subs w9, w9, #1
    b.ne 1b
    // A search without a match looks at the cost of its own position.
    mov x12, x3
    movi v0.2d, #0
    lsr x13, x8, #3
    cbz x13, 2f
1:  stp q0, q0, [x12], #32
    stp q0, q0, [x12], #32
    subs x13, x13, #1
    b.ne 1b
2:  and x13, x8, #7
1:  str xzr, [x12], #8              // the last one follows the segment
    subs x13, x13, #1
    b.hs 1b
    adrp x7, .Ndeflate_distances
    add x7, x7, :lo12:.Ndeflate_distances
    mov x9, #0
    add x10, x8, #1
    mov x11, #0
    mov x12, #0
    mov x13, #0
    mov x14, #0
    subs x30, x8, #258              // only the last matches can be too long
    csel x30, x30, xzr, hs
    and x30, x30, #-2
    cmp x27, #1
    b.eq 5f
    DPAIRS 2, 1, x30
    DPAIRS 2, 0, xzr
    b 6f
5:  DPAIRS 1, 1, x30
    DPAIRS 1, 0, xzr
6:  // Forward. x0 input of the segment, x2 position, x5 end of the collected
    // literals, x6 the last position with 16 bytes of input after it.
    ldp x19, x1, [sp]
    ldr x9, [sp, #16]
    ldr x11, [sp, #128]
    sub x6, x11, x9
    sub x6, x6, #16
    ldr x17, [x1, #PACK_SEQUENCES]
    DAREA x12, x1, PACK_LIST
    add x17, x12, x17, lsl #3
    add x10, x1, #PACK_TALLY
    adrp x12, .Ndeflate_lengths
    add x12, x12, :lo12:.Ndeflate_lengths
    mov x2, #0
7:  ldr x14, [x3, x2, lsl #3]
    and x15, x14, #0xffff
    tst x14, #0x1ff0000
    csel x15, x15, xzr, eq          // literals
    add x16, x2, x15
    cmp x16, x6
    b.gt 11f                        // signed
    add x19, x0, x2
    ldr q0, [x19]
    add x21, x5, x15
    str q0, [x5]
    cmp x15, #16
    b.hi 10f
8:  mov x5, x21
    cmp x16, x8
    b.hs 13f
    ldr x14, [x3, x16, lsl #3]
    and x14, x14, #0x1ffffff
    add x15, x14, x15, lsl #32
    str x15, [x17], #8
    ubfx x15, x14, #16, #9
    and x14, x14, #0xffff
    add x2, x16, x15
    ldrb w15, [x12, x15]
    sub x14, x14, #1
    add x15, x15, #257
    DSLOT w16, x14, x7, x19
    DCOUNT x10, x15, x19
    add x16, x16, #288
    DCOUNT x10, x16, x19
    b 7b
10: ldr q0, [x19, #16]!
    str q0, [x5, #16]!
    add x20, x5, #16
    cmp x20, x21
    b.lo 10b
    b 8b
11: add x19, x0, x2                 // near the end of the input
    add x21, x5, x15
    cbz x15, 8b
12: ldrb w20, [x19], #1
    strb w20, [x5], #1
    cmp x5, x21
    b.lo 12b
    b 8b
13: cbz x15, 14f
    lsl x15, x15, #32
    str x15, [x17], #8
14: DAREA x12, x1, PACK_LIST
    sub x17, x17, x12
    lsr x17, x17, #3
    ldp x2, x3, [sp, #16]
    add x2, x2, x3
    stp x2, x17, [x1, #PACK_CURSOR]
    DAREA x2, x1, PACK_SCRATCH
    DLITERALS x2, x5
    ldr x30, [sp, #40]
    ldp x19, x20, [sp, #48]
    ldp x21, x22, [sp, #64]
    ldp x23, x24, [sp, #80]
    ldp x25, x26, [sp, #96]
    ldp x27, x28, [sp, #112]
    add sp, sp, #144
    ret

// packLengths(work, from, n, limit, to)
// Sort by count with six bits a pass, which keeps equal counts in order of
// their symbols. Then merge leaves and inner nodes from two queues that end
// in sentinels, and count leaves by depth as the body does. Counts below
// 2^39 keep every sum under the sentinel of the leaves, 2^48 - 1.
//
// x5 sorted keys (count << 16 | symbol), x6 scratch, x7 output, x8 how many.
.equ SIZES_BUCKETS, 296 * 8
.equ SIZES_NODES, 400 * 8
.equ SIZES_PARENTS, 300 * 8         // from a node
.equ SIZES_LEAVES, 1000 * 8
.equ SIZES_COUNTS, 1400 * 8

.macro DPICK
    ldr x11, [x1]
    ldr x12, [x2]
    str x9, [x1, #SIZES_PARENTS]
    lsr x12, x12, #16
    str x9, [x2, x4]
    cmp x11, x12
    csel x11, x11, x12, lo
    cinc x15, xzr, lo               // one if the inner node is lighter
    add x1, x1, x15, lsl #3
    eor x15, x15, #1
    add x2, x2, x15, lsl #3
.endm

.Ndeflate_sizes_leave:
    b .Ndeflate_sizes_body
.p2align 4
.Ndeflate_sizes:
    DWORK x0, x9, x10, .Ndeflate_sizes_leave
    sub x9, x2, #2
    cmp x9, #(288 - 2)
    b.hi .Ndeflate_sizes_leave
    sub x9, x3, #1
    cmp x9, #14
    b.hi .Ndeflate_sizes_leave
    mov x9, #1
    lsl x9, x9, x3
    cmp x2, x9
    b.hi .Ndeflate_sizes_leave
    cmp x4, #340                    // the output stays in its own area
    b.hi .Ndeflate_sizes_leave
    add x9, x4, x2
    cmp x9, #340
    b.hi .Ndeflate_sizes_leave
    cmp x1, x10
    b.hi .Ndeflate_sizes_leave
    add x9, x1, x2
    cmp x9, #2880                   // and the input outside of it
    b.ls 1f
    cmp x9, x10
    b.hi .Ndeflate_sizes_leave
    mov x9, #4608
    cmp x1, x9
    b.lo .Ndeflate_sizes_leave
    movz x9, #(PACK_SCRATCH / 8 & 0xffff)
    movk x9, #(PACK_SCRATCH / 8 >> 16), lsl #16
    add x11, x1, x2
    cmp x11, x9
    b.hi .Ndeflate_sizes_leave
1:  DAREA x5, x0, PACK_TREE
    DAREA x6, x0, PACK_SCRATCH
    DAREA x7, x0, PACK_SIZES
    add x7, x7, x4, lsl #3
    add x14, x0, x1, lsl #3
    mov x8, x5
    mov x9, #0
    mov x10, #0
1:  ldr x11, [x14], #8
    str xzr, [x7, x9, lsl #3]
    orr x12, x9, x11, lsl #16
    str x12, [x8]
    add x13, x8, #8
    cmp x11, #0
    csel x8, x13, x8, ne
    orr x10, x10, x11
    add x9, x9, #1
    cmp x9, x2
    b.ne 1b
    lsr x11, x10, #39
    cbnz x11, .Ndeflate_sizes_leave
    sub x8, x8, x5
    lsr x8, x8, #3
    cmp x8, #2
    b.lo .Ndeflate_sizes_leave
    // From here on nothing can fail, and arguments make room.
    mov x11, #16
2:  add x14, x6, #SIZES_BUCKETS
    movi v0.2d, #0
.irp i, 0, 1, 2, 3, 4, 5, 6, 7
    stp q0, q0, [x14, #32 * \i]
.endr
    mov x9, #0
3:  ldr x12, [x5, x9, lsl #3]
    add x9, x9, #1
    lsr x12, x12, x11
    and x12, x12, #63
    ldr w13, [x14, x12, lsl #2]
    add w13, w13, #1
    str w13, [x14, x12, lsl #2]
    cmp x9, x8
    b.ne 3b
    mov x9, #0
    mov w12, #0
3:  ldr w13, [x14, x9, lsl #2]
    str w12, [x14, x9, lsl #2]
    add w12, w12, w13
    add x9, x9, #1
    cmp x9, #64
    b.ne 3b
    mov x9, #0
3:  ldr x12, [x5, x9, lsl #3]
    add x9, x9, #1
    lsr x13, x12, x11
    and x13, x13, #63
    ldr w15, [x14, x13, lsl #2]
    add w16, w15, #1
    str w16, [x14, x13, lsl #2]
    str x12, [x6, x15, lsl #3]
    cmp x9, x8
    b.ne 3b
    mov x9, x5
    mov x5, x6
    mov x6, x9
    add x11, x11, #6
    lsr x10, x10, #6
    cbnz x10, 2b
    DAREA x6, x0, PACK_SCRATCH
    mov x9, #-1
    str x9, [x5, x8, lsl #3]
    // Merge. x1 and x2 are the heads of both queues, x9 the new node.
    add x1, x6, #SIZES_NODES
    mov x2, x5
    DAREA x4, x6, SIZES_LEAVES
    sub x4, x4, x5                  // from a leaf to its parent
    mov x14, x1
    sub x10, x8, #1
    mov x9, #0
    mov x13, #-1
4:  str x13, [x14]
    DPICK
    mov x16, x11
    DPICK
    add x16, x16, x11
    str x16, [x14], #8
    add x9, x9, #1
    cmp x9, x10
    b.ne 4b
    // Depths from the root down, then how many leaves have each.
    add x1, x6, #SIZES_NODES
    str xzr, [x14, #-8]!
    b 6f
5:  ldr x11, [x14, #SIZES_PARENTS - 8]
    ldr x12, [x1, x11, lsl #3]
    add x12, x12, #1
    str x12, [x14, #-8]!
6:  cmp x14, x1
    b.ne 5b
    DAREA x4, x6, SIZES_COUNTS
    movi v0.2d, #0
    stp q0, q0, [x4]
    stp q0, q0, [x4, #32]
    stp q0, q0, [x4, #64]
    stp q0, q0, [x4, #96]
    DAREA x2, x6, SIZES_LEAVES
    mov x9, #0
    mov x10, #0                     // used code space
    mov x16, #1
5:  ldr x11, [x2, x9, lsl #3]
    add x9, x9, #1
    ldr x12, [x1, x11, lsl #3]
    add x12, x12, #1
    cmp x12, x3
    csel x12, x12, x3, lo
    ldr x13, [x4, x12, lsl #3]
    sub x15, x3, x12
    add x13, x13, #1
    lsl x15, x16, x15
    str x13, [x4, x12, lsl #3]
    add x10, x10, x15
    cmp x9, x8
    b.ne 5b
    // Hang codes that are too long beside shorter ones.
    lsl x16, x16, x3
    subs x10, x10, x16
    b.ls 8f
    add x9, x4, x3, lsl #3
6:  mov x12, x9
7:  ldr x13, [x12, #-8]!
    cbz x13, 7b
    sub x13, x13, #1
    str x13, [x12]
    ldr x13, [x12, #8]
    add x13, x13, #2
    str x13, [x12, #8]
    ldr x13, [x9]
    sub x13, x13, #1
    str x13, [x9]
    subs x10, x10, #1
    b.ne 6b
8:  ldr x13, [x4, x3, lsl #3]
    cbz x13, 10f
9:  ldrh w11, [x5], #8
    str x3, [x7, x11, lsl #3]
    subs x13, x13, #1
    b.ne 9b
10: subs x3, x3, #1
    b.ne 8b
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

// packZero(work, from, to)
.Ndeflate_zero_leave:
    b .Ndeflate_zero_body
.p2align 4
.Ndeflate_zero:
    tbnz x0, #63, .Ndeflate_zero_leave
    ldur x9, [x0, #-8]
    cmp x2, x9
    b.hi .Ndeflate_zero_leave
    cmp x1, x2
    b.hi .Ndeflate_zero_leave
    sub x2, x2, x1
    add x0, x0, x1, lsl #3
    movi v0.2d, #0
    subs x2, x2, #16
    b.lo 2f
1:  stp q0, q0, [x0]
    stp q0, q0, [x0, #32]
    stp q0, q0, [x0, #64]
    stp q0, q0, [x0, #96]
    add x0, x0, #128
    subs x2, x2, #16
    b.hs 1b
2:  adds x2, x2, #16
    b.eq 4f
3:  str xzr, [x0], #8
    subs x2, x2, #1
    b.ne 3b
4:  ret

// Leave for \body unless the 320 words at \at lie in the array \work. The
// address goes to \to. Changes x9.
.macro DCOUNTS to, work, at, body
    ldur x9, [\work, #-8]
    subs x9, x9, #320
    b.lo \body
    cmp \at, x9
    b.hi \body
    add \to, \work, \at, lsl #3
.endm

// packMerge(work, to, from, shift)
.Ndeflate_merge_leave:
    b .Ndeflate_merge_body
.p2align 4
.Ndeflate_merge:
    tbnz x0, #63, .Ndeflate_merge_leave
    cmp x3, #63
    b.hi .Ndeflate_merge_leave
    DCOUNTS x4, x0, x1, .Ndeflate_merge_leave
    DCOUNTS x5, x0, x2, .Ndeflate_merge_leave
    sub x9, x1, x2                  // groups of eight must not overlap
    add x9, x9, #7
    cmp x9, #15
    b.lo .Ndeflate_merge_leave
    neg x9, x3
    dup v16.2d, x9
    mov w9, #40
1:  ldp q0, q1, [x4]
    ldp q2, q3, [x4, #32]
    ldp q4, q5, [x5], #32
    ldp q6, q7, [x5], #32
    ushl v0.2d, v0.2d, v16.2d
    ushl v1.2d, v1.2d, v16.2d
    ushl v2.2d, v2.2d, v16.2d
    ushl v3.2d, v3.2d, v16.2d
    add v0.2d, v0.2d, v4.2d
    add v1.2d, v1.2d, v5.2d
    add v2.2d, v2.2d, v6.2d
    add v3.2d, v3.2d, v7.2d
    stp q0, q1, [x4], #32
    stp q2, q3, [x4], #32
    subs w9, w9, #1
    b.ne 1b
    ret

// packMeasure(work, from)
// Counts and lengths below 2^32, whose products fit 64 bits. Sums wrap.
.Ndeflate_measure_leave:
    b .Ndeflate_measure_body
.p2align 4
.Ndeflate_measure:
    DWORK x0, x9, x10, .Ndeflate_measure_leave
    DCOUNTS x4, x0, x1, .Ndeflate_measure_leave
    add x5, x0, #PACK_BLOCK
    movi v16.2d, #0
    movi v17.2d, #0
    movi v18.2d, #0
    mov w9, #40
1:  ldp q0, q1, [x4], #32
    ldp q2, q3, [x4], #32
    ldp q4, q5, [x5], #32
    ldp q6, q7, [x5], #32
    uzp1 v20.4s, v0.4s, v1.4s
    uzp1 v21.4s, v2.4s, v3.4s
    uzp1 v22.4s, v4.4s, v5.4s
    uzp1 v23.4s, v6.4s, v7.4s
    orr v0.16b, v0.16b, v1.16b
    orr v2.16b, v2.16b, v3.16b
    orr v4.16b, v4.16b, v5.16b
    orr v6.16b, v6.16b, v7.16b
    orr v0.16b, v0.16b, v2.16b
    orr v4.16b, v4.16b, v6.16b
    orr v0.16b, v0.16b, v4.16b
    orr v18.16b, v18.16b, v0.16b
    umlal v16.2d, v20.2s, v22.2s
    umlal2 v17.2d, v20.4s, v22.4s
    umlal v16.2d, v21.2s, v23.2s
    umlal2 v17.2d, v21.4s, v23.4s
    subs w9, w9, #1
    b.ne 1b
    uzp2 v18.4s, v18.4s, v18.4s     // the upper halves of all words
    fmov x9, d18
    cbnz x9, .Ndeflate_measure_leave
    add v16.2d, v16.2d, v17.2d
    addp d16, v16.2d
    fmov x0, d16
    ret

// packTables(work, from)
// Canonical codes for the lengths in packSizes or packPlain, in two passes:
// count the lengths, then hand out codes in order. x6 points at the next code
// for each length. Code zero is never handed out, so a symbol without a code
// uses the slot of length zero and then drops the result.
.macro DSYMBOL to
    ldr x9, [x3], #8
    ldr w10, [x6, x9, lsl #2]
    add w11, w10, #1
    str w11, [x6, x9, lsl #2]
    rbit w10, w10
    neg w11, w9
    lsr w10, w10, w11               // the first bits of the reversed code
    cmp w9, #0
    csel w10, w10, wzr, ne
    orr x10, x9, x10, lsl #8
    str x10, [\to], #8
.endm

// Count \n lengths at x3 and turn the counts into first codes.
.macro DFIRST n
    stp q0, q0, [x6]
    stp q0, q0, [x6, #32]
    mov x4, x3
    mov w5, #\n
1:  ldp x9, x10, [x4], #16
    ldr w11, [x6, x9, lsl #2]
    add w11, w11, #1
    str w11, [x6, x9, lsl #2]
    ldr w11, [x6, x10, lsl #2]
    add w11, w11, #1
    str w11, [x6, x10, lsl #2]
    subs w5, w5, #2
    b.ne 1b
    mov w9, #0
    str wzr, [x6]
    mov w10, #0                     // how many codes have the length before
    mov x4, x6
    mov w5, #15
1:  ldr w11, [x4, #4]!
    add w9, w9, w10
    lsl w9, w9, #1
    mov w10, w11
    str w9, [x4]
    subs w5, w5, #1
    b.ne 1b
.endm

.Ndeflate_tables_leave:
    b .Ndeflate_tables_body
.p2align 4
.Ndeflate_tables:
    DWORK x0, x9, x10, .Ndeflate_tables_leave
    mov w9, #(PACK_SIZES / 8)
    movz w10, #((PACK_PLAIN / 8) & 0xffff)
    movk w10, #((PACK_PLAIN / 8) >> 16), lsl #16
    cmp x1, x9
    ccmp x1, x10, #4, ne
    b.ne .Ndeflate_tables_leave
    add x3, x0, x1, lsl #3
    mov x4, x3
    movi v1.2d, #0
    mov w5, #80
1:  ldp q2, q3, [x4], #32
    orr v1.16b, v1.16b, v2.16b
    orr v1.16b, v1.16b, v3.16b
    subs w5, w5, #1
    b.ne 1b
    fmov x9, d1
    umov x10, v1.d[1]
    orr x9, x9, x10
    cmp x9, #15
    b.hi .Ndeflate_tables_leave
    movi v0.2d, #0
    sub sp, sp, #320                // 16 next codes, then 32 codes
    mov x6, sp
    add x1, x0, #PACK_CODES
    DFIRST 288
    mov w5, #128
2:  DSYMBOL x1
    DSYMBOL x1
    subs w5, w5, #1
    b.ne 2b
    add x7, sp, #64
    mov w5, #16
3:  DSYMBOL x7
    DSYMBOL x7
    subs w5, w5, #1
    b.ne 3b
    // The end of the block, then 29 slots of lengths. Each length after the
    // first of its slot adds one to the extra bits, which follow the code.
    add x7, sp, #64
    ldr x9, [x7], #8
    str x9, [x1], #24               // now at length 3
    adrp x8, .Ndeflate_extra
    add x8, x8, :lo12:.Ndeflate_extra
    mov w5, #28
4:  ldr x9, [x7], #8
    ldrh w10, [x8], #2
    lsr w10, w10, #6
    and x11, x9, #255
    add x9, x9, x10
    add x11, x11, #8
    mov x12, #1
    lsl x11, x12, x11
    lsl x12, x12, x10
5:  str x9, [x1], #8
    add x9, x9, x11
    subs x12, x12, #1
    b.ne 5b
    subs w5, w5, #1
    b.ne 4b
    ldr x9, [x7]                    // length 258 has a slot of its own
    str x9, [x1, #-8]
    // Distances.
    DFIRST 30
    add x8, x8, #8                  // behind the unused slots of lengths
    mov w5, #30
6:  add x7, sp, #64
    DSYMBOL x7
    ldrh w9, [x8], #2
    lsr w9, w9, #6
    and x11, x10, #255
    lsr x10, x10, #8
    orr x11, x11, x9, lsl #8
    orr x11, x11, x10, lsl #16
    str x11, [x1], #8
    subs w5, w5, #1
    b.ne 6b
    add sp, sp, #320
    ret

// packRuns(work, literals, distances)
// All lengths become bytes on the stack, those of distances behind the last
// literal, with a byte after the end that matches nothing. Equal bytes are
// then counted 16 at a time. x7 points at the next run.
.Ndeflate_runs_leave:
    b .Ndeflate_runs_body
.p2align 4
.Ndeflate_runs:
    DWORK x0, x9, x10, .Ndeflate_runs_leave
    cmp x1, #288
    b.hi .Ndeflate_runs_leave
    cmp x2, #32
    b.hi .Ndeflate_runs_leave
    adds x3, x1, x2
    b.eq .Ndeflate_runs_leave
    DAREA x5, x0, PACK_SIZES
    DAREA x4, x0, PACK_COSTS
    sub sp, sp, #352
    mov x6, sp
    movi v22.2d, #0
    mov w7, #20
1:  ldp q0, q1, [x5], #32
    ldp q2, q3, [x5], #32
    ldp q4, q5, [x5], #32
    ldp q6, q7, [x5], #32
    uqxtn v16.2s, v0.2d
    uqxtn2 v16.4s, v1.2d
    uqxtn v17.2s, v2.2d
    uqxtn2 v17.4s, v3.2d
    uqxtn v18.2s, v4.2d
    uqxtn2 v18.4s, v5.2d
    uqxtn v19.2s, v6.2d
    uqxtn2 v19.4s, v7.2d
    uqxtn v16.4h, v16.4s
    uqxtn2 v16.8h, v17.4s
    uqxtn v18.4h, v18.4s
    uqxtn2 v18.8h, v19.4s
    uqxtn v16.8b, v16.8h
    uqxtn2 v16.16b, v18.8h
    str q16, [x6], #16
    umax v22.16b, v22.16b, v16.16b
    subs w7, w7, #1
    b.ne 1b
    umaxv b22, v22.16b
    fmov w9, s22
    cmp w9, #15
    b.hi 9f
    ldp q0, q1, [sp, #288]
    mov x5, sp
    add x6, x5, x1
    stp q0, q1, [x6]
    add x6, x5, x3
    mov w9, #255
    strb w9, [x6]
    movi v0.2d, #0
    stp q0, q0, [x4]
    stp q0, q0, [x4, #32]
    stp q0, q0, [x4, #64]
    stp q0, q0, [x4, #96]
    stp xzr, xzr, [x4, #128]
    str xzr, [x4, #144]
    add x7, x4, #32 * 8
2:  ldrb w9, [x5]
    dup v0.16b, w9
    mov x11, #0
3:  ldr q1, [x5]
    cmeq v1.16b, v1.16b, v0.16b
    shrn v1.8b, v1.8h, #4
    fmov x10, d1
    mvn x10, x10
    rbit x10, x10
    clz x10, x10
    lsr x10, x10, #2
    add x5, x5, x10
    add x11, x11, x10
    cmp x10, #16
    b.eq 3b
    mov x12, #0                     // times the value itself is written
    cbz w9, 5f
    str x9, [x7], #8
    sub x11, x11, #1
    mov x12, #1
4:  cmp x11, #3
    b.lo 7f
    mov x10, #6
    cmp x11, x10
    csel x10, x11, x10, lo
    sub x11, x11, x10
    sub x10, x10, #3
    lsl x10, x10, #8
    orr x10, x10, #16
    str x10, [x7], #8
    ldr x10, [x4, #128]
    add x10, x10, #1
    str x10, [x4, #128]
    b 4b
5:  cmp x11, #11
    b.lo 6f
    mov x10, #138
    cmp x11, x10
    csel x10, x11, x10, lo
    sub x11, x11, x10
    sub x10, x10, #11
    lsl x10, x10, #8
    mov x13, #18
    orr x10, x10, x13
    str x10, [x7], #8
    ldr x10, [x4, #144]
    add x10, x10, #1
    str x10, [x4, #144]
    b 5b
6:  cmp x11, #3
    b.lo 7f
    sub x10, x11, #3
    lsl x10, x10, #8
    mov x13, #17
    orr x10, x10, x13
    str x10, [x7], #8
    ldr x10, [x4, #136]
    add x10, x10, #1
    str x10, [x4, #136]
    mov x11, #0
7:  add x12, x12, x11
    cbz x11, 8f
    str x9, [x7], #8
    subs x11, x11, #1
    b.eq 8f
    str x9, [x7], #8
8:  ldr x10, [x4, x9, lsl #3]
    add x10, x10, x12
    str x10, [x4, x9, lsl #3]
    cmp x5, x6
    b.lo 2b
    add sp, sp, #352
    sub x0, x7, x4
    lsr x0, x0, #3
    sub x0, x0, #32
    ret
9:  add sp, sp, #352
    b .Ndeflate_runs_body

// packHeader(out, work, start, runs)
// x8 points at the next output byte, x12 holds x13 pending bits.
// A run that packRuns cannot produce leaves for the body before the
// state of the stream has changed.
.section .rodata
.Ndeflate_order:
    .byte 16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15
.p2align 4
.text

.macro DBITS value, count
    lsl x15, \value, x13
    orr x12, x12, x15
    add x13, x13, \count
    str x12, [x8]
    lsr x15, x13, #3
    add x8, x8, x15
    lsl x15, x15, #3
    lsr x12, x12, x15
    and x13, x13, #7
.endm

.Ndeflate_header_leave:
    b .Ndeflate_header_body
.p2align 4
.Ndeflate_header:
    DWORK x1, x9, x10, .Ndeflate_header_leave
    tbnz x0, #63, .Ndeflate_header_leave
    ldur x9, [x0, #-8]
    ldp x8, x12, [x1]
    ldr x13, [x1, #16]
    subs x9, x9, x8
    b.lo .Ndeflate_header_leave
    cmp x13, #7
    b.hi .Ndeflate_header_leave
    lsr x10, x12, x13
    cbnz x10, .Ndeflate_header_leave
    lsr x5, x2, #13
    cmp x5, #15
    b.hi .Ndeflate_header_leave
    cmp x3, #320
    b.hi .Ndeflate_header_leave
    // At most 7 pending bits, 17 header bits, 19 three-bit lengths and
    // 14 bits per run. Reserve a whole DBITS store past the last full
    // byte. A short message need not have room for all 320 runs.
    mov x10, #14
    mov x11, #81
    madd x10, x3, x10, x11
    lsr x10, x10, #3
    add x10, x10, #8
    cmp x9, x10
    b.lo .Ndeflate_header_leave
    add x5, x5, #4                  // lengths of codes for lengths
    mov x6, x3
    add x8, x0, x8
    DAREA x14, x1, (PACK_SIZES + 320 * 8)
    // Codes for 19 lengths, in 32 bits each: size, then size with extra bits,
    // then the code.
    sub sp, sp, #128                // 8 next codes, 19 codes
    stp xzr, xzr, [sp]
    stp xzr, xzr, [sp, #16]
    mov x4, sp
    mov x7, x14
    mov w9, #19
1:  ldr x10, [x7], #8
    cmp x10, #7
    b.hi 8f
    ldr w11, [x4, x10, lsl #2]
    add w11, w11, #1
    str w11, [x4, x10, lsl #2]
    subs w9, w9, #1
    b.ne 1b
    str wzr, [sp]
    mov w10, #0
    mov w11, #0
    mov x7, sp
    mov w9, #7
2:  ldr w15, [x7, #4]!
    add w10, w10, w11
    lsl w10, w10, #1
    mov w11, w15
    str w10, [x7]
    subs w9, w9, #1
    b.ne 2b
    add x7, sp, #32
    mov x10, x14
    mov w9, #0
3:  ldr x11, [x10], #8
    ldr w15, [x4, x11, lsl #2]
    add w16, w15, #1
    str w16, [x4, x11, lsl #2]
    rbit w15, w15
    neg w16, w11
    lsr w15, w15, w16
    cmp w11, #0
    csel w15, w15, wzr, ne
    orr w16, w11, w11, lsl #8
    orr w16, w16, w15, lsl #16
    str w16, [x7], #4
    add w9, w9, #1
    cmp w9, #19
    b.ne 3b
    ldp w9, w10, [sp, #32 + 16 * 4]
    ldr w11, [sp, #32 + 18 * 4]
    add w9, w9, #2 << 8
    add w10, w10, #3 << 8
    add w11, w11, #7 << 8
    stp w9, w10, [sp, #32 + 16 * 4]
    str w11, [sp, #32 + 18 * 4]
    add x4, sp, #32
    mov x9, #17
    DBITS x2, x9
    // The lengths themselves, in two parts of at most ten.
    adrp x7, .Ndeflate_order
    add x7, x7, :lo12:.Ndeflate_order
4:  mov x10, #0
    mov x11, #0
5:  ldrb w9, [x7], #1
    ldr x9, [x14, x9, lsl #3]
    lsl x9, x9, x11
    orr x10, x10, x9
    add x11, x11, #3
    subs x5, x5, #1
    b.eq 6f
    cmp x11, #30
    b.ne 5b
6:  DBITS x10, x11
    cbnz x5, 4b
    DAREA x7, x1, (PACK_COSTS + 32 * 8)
    cbz x6, 9f
7:  ldr x9, [x7], #8
    and x10, x9, #255
    cmp x10, #18
    b.hi 8f
    ldr w11, [x4, x10, lsl #2]
    lsr x9, x9, #8
    and w10, w11, #255              // size
    ubfx w14, w11, #8, #8           // and with extra bits
    sub w16, w14, w10
    lsr x17, x9, x16
    cbnz x17, 8f
    lsl x9, x9, x10
    orr x9, x9, x11, lsr #16
    DBITS x9, x14
    subs x6, x6, #1
    b.ne 7b
9:  add sp, sp, #128
    sub x8, x8, x0
    stp x8, x12, [x1]
    str x13, [x1, #16]
    ret
8:  add sp, sp, #128
    b .Ndeflate_header_body
