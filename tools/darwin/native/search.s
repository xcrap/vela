// NEON kernels for Apple Silicon. Each hook line names a Vela function in
// the hosted runtime and the label that serves it. assembly.vel branches to
// the label before the function's first instruction and links this file only
// if a served function survives pruning. Every other target runs the Vela
// body, which is also the reference for the differential tests.
//
// A kernel receives the function's arguments in x0 upwards, one word each.
// A u8[] or Blob is a payload address with its length at -8. With bit 63
// set it is a read-only view, [length at -8, address, owner]. Resolve both
// with vc_byte_data. Return in x0 and x1, or branch to LABEL_body with the
// arguments, sp and x30 intact to run the Vela code. Preserve x18 to x29
// and v8 to v15. Keep sp aligned to 16 bytes. The runtime can allocate and
// collect only inside calls such as vc_bytes, which scan the stack for
// owners, so save live references there first.
//
// hook user_9600_scan_find .Nfind
// hook vc_contains .Ncontains
// hook user_9600_scan_findByte .Nfind_byte
// hook user_9600_scan_findLast .Nfind_last
// hook user_9600_scan_count .Ncount
// hook user_9600_scan_equal .Nequal
// hook user_9600_scan_lineLengths .Nline_lengths

// Turn the four masks in v0 to v3 into one bit per lane in x11. v19 holds
// .Nbits.
.macro find_bits
    and v0.16b, v0.16b, v19.16b
    and v1.16b, v1.16b, v19.16b
    and v2.16b, v2.16b, v19.16b
    and v3.16b, v3.16b, v19.16b
    addp v0.16b, v0.16b, v1.16b
    addp v2.16b, v2.16b, v3.16b
    addp v0.16b, v0.16b, v2.16b
    addp v0.16b, v0.16b, v0.16b
    fmov x11, d0
.endm

// Compare 64 bytes with the lanes of v16.
.macro find_byte at
    ldp q0, q1, [\at]
    ldp q2, q3, [\at, #32]
    cmeq v0.16b, v0.16b, v16.16b
    cmeq v1.16b, v1.16b, v16.16b
    cmeq v2.16b, v2.16b, v16.16b
    cmeq v3.16b, v3.16b, v16.16b
.endm

// Load 64 bytes at two addresses and compare each with one needle byte.
.macro find_pairs first, second
    ldp q0, q1, [\first]
    ldp q2, q3, [\first, #32]
    ldp q4, q5, [\second]
    ldp q6, q7, [\second, #32]
    find_both
.endm
.macro find_both
    cmeq v0.16b, v0.16b, v16.16b
    cmeq v1.16b, v1.16b, v16.16b
    cmeq v2.16b, v2.16b, v16.16b
    cmeq v3.16b, v3.16b, v16.16b
    cmeq v4.16b, v4.16b, v17.16b
    cmeq v5.16b, v5.16b, v17.16b
    cmeq v6.16b, v6.16b, v17.16b
    cmeq v7.16b, v7.16b, v17.16b
    and v0.16b, v0.16b, v4.16b
    and v1.16b, v1.16b, v5.16b
    and v2.16b, v2.16b, v6.16b
    and v3.16b, v3.16b, v7.16b
.endm
// x11 = 0 if no lane of v0 to v3 is set.
.macro find_any
    orr v4.16b, v0.16b, v1.16b
    orr v5.16b, v2.16b, v3.16b
    orr v4.16b, v4.16b, v5.16b
    umaxp v4.16b, v4.16b, v4.16b
    fmov x11, d4
.endm

// Load x0 + 1 bytes at x12, at most sixteen, from the one or two aligned
// blocks that hold them. v6 holds .Nlanes. high must follow low.
.macro find_window low, high, lanes
    add x13, x12, x0
    and x14, x12, #15
    and x12, x12, #-16
    and x13, x13, #-16
    ldr q\low, [x12]
    ldr q\high, [x13]
    dup v\lanes\().16b, w14
    add v\lanes\().16b, v\lanes\().16b, v6.16b
    tbl v\low\().16b, {v\low\().16b, v\high\().16b}, v\lanes\().16b
.endm

// The same for two masks, in v0 and v1.
.macro find_few_bits
    and v0.16b, v0.16b, v19.16b
    and v1.16b, v1.16b, v19.16b
    addp v0.16b, v0.16b, v1.16b
    addp v0.16b, v0.16b, v0.16b
    addp v0.16b, v0.16b, v0.16b
    fmov w11, s0
.endm

// What only candidates in a short range need. See .Npair_start for x8.
.macro find_short
    lsl x8, x5, #2
    sub x8, x8, #1024
    adrp x1, .Nbits
    ldr q19, [x1, :lo12:.Nbits]
.endm

// The low half of x11 holds candidates from x5, the high half from x7.
.macro find_halves width, low
    mov x6, x11
    ands x11, x11, #\low
    b.eq .Npair_high\width
    mov x12, x5
    bl .Ncheck
    cbnz x11, .Npair_hit
.Npair_high\width:
    lsr x11, x6, #\width
    cbz x11, .Npair_wrong
    mov x12, x7
    bl .Ncheck
    cbnz x11, .Npair_hit
    b .Npair_wrong
.endm

// Compare the first and last \size bytes of each candidate. See .Ncheck.
.macro find_check name, load, r, size
\name:
    sub x1, x3, #\size
\name\()_next:
    rbit x13, x11
    clz x13, x13
    add x13, x12, x13
    \load \r\()0, [x13]
    \load \r\()14, [x2]
    \load \r\()8, [x13, x1]
    eor x0, x0, x14
    \load \r\()14, [x2, x1]
    eor x8, x8, x14
    orr x0, x0, x8
    cbz x0, \name\()_done
    sub x0, x11, #1
    ands x11, x11, x0
    b.ne \name\()_next
\name\()_done:
    ret
.endm

// Find the largest suffix of the x3 bytes at x2 in the order that order
// selects. Return its start in x0 and its period in x7. x1 + x4 is the byte
// to compare next, with the byte x4 - 1 places into the suffix.
.macro find_suffix name, order
    mov x0, #0
    mov x1, #0
    mov x4, #1
    mov x7, #1
\name:
    add x13, x1, x4
    cmp x13, x3
    b.hs \name\()_done
    ldrb w11, [x2, x13]
    add x14, x0, x4
    add x14, x14, x2
    ldurb w14, [x14, #-1]
    cmp w11, w14
    b.eq \name\()_same
    b.\order \name\()_smaller
    add x0, x1, #1
    mov x1, x0
    mov x4, #1
    mov x7, #1
    b \name
\name\()_smaller:
    mov x1, x13
    mov x4, #1
    sub x7, x13, x0
    add x7, x7, #1
    b \name
\name\()_same:
    cmp x4, x7
    add x4, x4, #1
    b.ne \name
    mov x1, x13
    mov x4, #1
    b \name
\name\()_done:
.endm

.bss
.p2align 3
.Nchosen:
    .skip 64
.section .rodata
.p2align 4
.Nlanes:
    .byte 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
.Nbits:
    .byte 1, 2, 4, 8, 16, 32, 64, 128, 1, 2, 4, 8, 16, 32, 64, 128
// The place of each byte value from rarest to commonest, averaged over
// source code, documentation, JSON, web pages and executables on a Mac.
// It only decides which bytes of a needle to look for, never the answer.
.Nranks:
    .byte 254, 180, 170, 178, 149, 145, 142, 140, 158, 174, 243, 136, 121, 129, 94, 147
    .byte 148, 126, 98, 135, 144, 130, 112, 124, 123, 99, 104, 83, 81, 85, 88, 138
    .byte 255, 168, 238, 182, 146, 141, 175, 169, 229, 228, 195, 163, 237, 218, 235, 224
    .byte 230, 226, 220, 213, 216, 209, 215, 198, 203, 199, 236, 193, 202, 219, 214, 161
    .byte 183, 210, 187, 211, 190, 207, 185, 172, 186, 208, 122, 167, 196, 184, 192, 201
    .byte 197, 139, 200, 221, 205, 181, 179, 159, 162, 151, 117, 188, 191, 189, 80, 239
    .byte 194, 251, 231, 244, 242, 253, 234, 227, 232, 248, 166, 212, 245, 233, 249, 246
    .byte 240, 176, 247, 250, 252, 241, 225, 222, 217, 223, 173, 206, 171, 204, 65, 89
    .byte 157, 105, 90, 132, 84, 131, 95, 44, 115, 160, 59, 154, 51, 133, 41, 22
    .byte 114, 156, 40, 29, 155, 37, 9, 100, 36, 39, 63, 19, 26, 4, 14, 55
    .byte 103, 53, 43, 48, 45, 15, 3, 49, 109, 152, 165, 8, 18, 62, 2, 13
    .byte 111, 31, 23, 17, 97, 73, 46, 33, 91, 137, 42, 7, 24, 66, 58, 57
    .byte 143, 108, 71, 110, 61, 21, 50, 93, 106, 54, 30, 38, 16, 1, 10, 5
    .byte 125, 82, 96, 52, 87, 67, 78, 92, 56, 25, 68, 11, 6, 0, 20, 74
    .byte 153, 116, 127, 70, 72, 69, 34, 35, 150, 101, 27, 107, 47, 32, 12, 28
    .byte 119, 75, 77, 86, 120, 64, 118, 102, 128, 164, 76, 60, 79, 134, 113, 177
.text
.p2align 2
// scan.find(data, start, needle). Compare the start and the needle with the
// length of the data before reading either. The Vela body answers if they
// do not fit, and for an empty needle.
.Nfind:
    and x9, x0, #0x7fffffffffffffff
    ldur x10, [x9, #-8]
    tbz x0, #63, .Nfind_plain
    ldr x9, [x9]
.Nfind_plain:
    ldur x3, [x2, #-8]
    subs x4, x10, x1
    b.lo .Nfind_body
    subs x4, x4, x3
    b.lo .Nfind_body
    cbz x3, .Nfind_body
    add x5, x9, x1
    add x6, x5, x4
.Nsearch:
    ld1r {v16.16b}, [x2]
    cmp x3, #1
    b.eq .Nbyte
    mov x17, x30
    b .Npair

// contains(text, needle). Strings are never views.
.Ncontains:
    ldur x3, [x1, #-8]
    ldur x10, [x0, #-8]
    cbz x3, .Ncontains_body
    subs x4, x10, x3
    b.lo .Ncontains_body
    str x30, [sp, #-16]!
    mov x2, x1
    mov x9, x0
    mov x5, x0
    add x6, x0, x4
    bl .Nsearch
    ldr x30, [sp], #16
    cmp x0, x10                 // the length if there is none
    cset x0, ne
    ret

// Find the first byte equal to the lanes of v16, from x5 to x6, both
// included. Return its offset from x9, or x10 if there is none. Every load
// is inside the range or an aligned block that overlaps it. Use x0, x5,
// x11 to x13, v0 to v5 and v19.
.Nbyte:
    sub x0, x6, x5
    cmp x0, #63
    b.lo .Nbyte_short
    adrp x11, .Nbits
    ldr q19, [x11, :lo12:.Nbits]
    sub x13, x6, #63            // the last place with 64 bytes left
    add x12, x5, #192
    cmp x12, x13
    csel x12, x12, x13, lo
    // A common byte turns up within a few steps. Waiting for its lane there
    // is cheaper than testing for a match first.
.Nbyte_near:
    find_byte x5
    find_bits
    cbnz x11, .Nbyte_found
    add x5, x5, #64
    cmp x5, x12
    b.ls .Nbyte_near
    cmp x5, x13
    b.hi .Nbyte_last
    and x5, x5, #-64
.Nbyte_loop:
    find_byte x5
    find_any
    cbnz x11, .Nbyte_some
    add x5, x5, #64
    cmp x5, x13
    b.ls .Nbyte_loop
.Nbyte_last:
    // Look again at some bytes to finish with a whole step.
    cmp x5, x6
    b.hi .Nbyte_none
    mov x5, x13
    b .Nbyte_loop
.Nbyte_some:
    find_bits
.Nbyte_found:
    rbit x11, x11
    clz x11, x11
    sub x0, x5, x9
    add x0, x0, x11
    ret
.Nbyte_none:
    mov x0, x10
    ret
.Nbyte_short:
    and x12, x5, #-16
    ldr q0, [x12], #16
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    lsl x13, x5, #2             // the shift uses the low six bits
    lsr x11, x11, x13
    cbnz x11, .Nbyte_lane
.Nbyte_next:
    cmp x12, x6
    b.hi .Nbyte_none
    ldr q0, [x12], #16
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    cbz x11, .Nbyte_next
    sub x5, x12, #16
.Nbyte_lane:
    rbit x11, x11
    clz x11, x11
    add x5, x5, x11, lsr #2
    sub x0, x5, x9
    cmp x5, x6
    csel x0, x0, x10, ls
    ret

// Find the needle of x3 >= 2 bytes at x2. Starts run from x5 to x6, both
// included, and the needle fits at x6. v16 holds its first byte. Return the
// offset from x9 to x17, or x10 if there is none. Use x0, x1, x4 to x8,
// x11 to x14, x16 and v0 to v7 and v16 to v19.
//
// Compare two needle bytes, at offsets x16 and x4, with 64 starts at a time
// and check the whole needle only where both agree. This is the filter of
// Mula, "SIMD-friendly algorithms for substring searching". The first and
// last byte serve until they let through a wrong candidate. Only then is it
// worth looking for two rarer bytes. .Nchosen remembers them for the next
// call with the same needle, one word for each needle: the low half of its
// address, the two offsets and the two bytes there. Any offsets inside the
// needle give the right answer. Another needle at the same address has to
// hold the same two bytes, so they are as rare as they were. x7 is the
// address of the word, or zero once the rarer bytes are in use.
.Npair:
    adrp x7, .Nchosen
    add x7, x7, :lo12:.Nchosen
    ubfx x0, x2, #4, #3
    add x7, x7, x0, lsl #3
    ldr x0, [x7]
    sub x1, x3, #1
    cmp w0, w2
    b.ne .Npair_ends
    ubfx x16, x0, #32, #8
    ubfx x4, x0, #40, #8
    cmp x16, x1
    ccmp x4, x1, #2, ls
    b.hi .Npair_ends
    ldrb w11, [x2, x16]
    ldrb w12, [x2, x4]
    orr w13, w11, w12, lsl #8
    cmp x13, x0, lsr #48
    b.ne .Npair_ends
    dup v16.16b, w11
    dup v17.16b, w12
    mov x7, #0
    b .Npair_start
.Npair_ends:
    mov x16, #0
    mov x4, x1
    add x0, x2, x4
    ld1r {v17.16b}, [x0]
.Npair_start:
    sub x0, x6, x5
    cmp x0, #63
    b.lo .Npair_short
    adrp x1, .Nbits
    ldr q19, [x1, :lo12:.Nbits]
    // Long needles may compare 1024 bytes in vain, and then four more for
    // each start passed. x8 holds the bytes compared plus four times the
    // first address less the allowance, so that it never exceeds 4 * start.
    lsl x8, x5, #2
    sub x8, x8, #1024
    sub x6, x6, #63             // the last place with 64 starts left
.Npair_near:
    // A common word turns up within a few steps. Waiting for its lane there
    // is cheaper than testing for a match first.
    add x1, x5, #192
    cmp x1, x6
    csel x1, x1, x6, lo
    add x13, x5, x16
    add x0, x5, x4
.Npair_step:
    find_pairs x13, x0
    find_bits
    cbnz x11, .Npair_candidates
    add x5, x5, #64
    add x13, x13, #64
    add x0, x0, #64
    cmp x5, x1
    b.ls .Npair_step
    cmp x5, x6
    b.hi .Npair_last
.Npair_loop:
    find_pairs x13, x0
    find_any
    cbnz x11, .Npair_some
    add x5, x5, #64
    add x13, x13, #64
    add x0, x0, #64
    cmp x5, x6
    b.ls .Npair_loop
.Npair_last:
    // Look again at some starts to finish with a whole step.
    add x0, x6, #64
    cmp x5, x0
    b.hs .Npair_none
    mov x5, x6
    b .Npair_near
.Npair_some:
    find_bits
.Npair_candidates:
    mov x12, x5
    bl .Ncheck
    cbnz x11, .Npair_hit
    add x5, x5, #64
    cbnz x7, .Npair_choose
.Npair_again:
    cmp x5, x6
    b.ls .Npair_near
    b .Npair_last
.Npair_hit:
    sub x0, x13, x9
    ret x17
.Npair_none:
    mov x0, x10
    ret x17

// Take the two rarest of the first 64 needle bytes instead.
.Npair_choose:
    adrp x0, .Nranks
    add x0, x0, :lo12:.Nranks
    mov x11, #64
    cmp x3, x11
    csel x11, x3, x11, lo
    mov x12, #256               // rank of the byte at x16
    mov x13, #256               // rank of the byte at x4
    mov x14, #0
.Npair_rank:
    ldrb w1, [x2, x14]
    ldrb w1, [x0, x1]
    cmp x1, x12
    b.hs .Npair_second
    mov x13, x12
    mov x4, x16
    mov x12, x1
    mov x16, x14
    b .Npair_ranked
.Npair_second:
    cmp x1, x13
    b.hs .Npair_ranked
    mov x13, x1
    mov x4, x14
.Npair_ranked:
    add x14, x14, #1
    cmp x14, x11
    b.lo .Npair_rank
    ldrb w11, [x2, x16]
    ldrb w12, [x2, x4]
    dup v16.16b, w11
    dup v17.16b, w12
    mov w0, w2
    orr x0, x0, x16, lsl #32
    orr x0, x0, x4, lsl #40
    orr x0, x0, x11, lsl #48
    orr x0, x0, x12, lsl #56
    str x0, [x7]
    mov x7, #0
    b .Npair_again

// x0 + 1 starts, fewer than 64. Cover 32 or more with two ranges of 32, and
// 16 or more with two ranges of 16. The second may overlap the first.
.Npair_short:
    cmp x0, #31
    b.lo .Npair_fewer
    sub x1, x6, #31
    add x11, x5, x16
    add x12, x1, x16
    add x13, x5, x4
    add x14, x1, x4
    ldp q0, q1, [x11]
    ldp q2, q3, [x12]
    ldp q4, q5, [x13]
    ldp q6, q7, [x14]
    fmov d18, x7
    sub x7, x6, #31
    find_both
    find_any
    cbz x11, .Npair_none
    find_short
    find_bits
    find_halves 32, 0xffffffff
.Npair_fewer:
    fmov d18, x7
    find_short
    cmp x0, #15
    b.lo .Npair_few
    sub x7, x6, #15
    ldr q0, [x5, x16]
    ldr q1, [x7, x16]
    ldr q2, [x5, x4]
    ldr q3, [x7, x4]
    cmeq v0.16b, v0.16b, v16.16b
    cmeq v1.16b, v1.16b, v16.16b
    cmeq v2.16b, v2.16b, v17.16b
    cmeq v3.16b, v3.16b, v17.16b
    and v0.16b, v0.16b, v2.16b
    and v1.16b, v1.16b, v3.16b
    find_few_bits
    cbz x11, .Npair_none
    find_halves 16, 0xffff
// Fewer than sixteen. Read only the aligned blocks that hold the starts and
// the bytes to compare, and move the first to lane zero.
.Npair_few:
    adrp x11, .Nlanes
    ldr q6, [x11, :lo12:.Nlanes]
    add x12, x5, x16
    find_window 0, 1, 2
    add x12, x5, x4
    find_window 2, 3, 4
    cmeq v0.16b, v0.16b, v16.16b
    cmeq v2.16b, v2.16b, v17.16b
    and v0.16b, v0.16b, v2.16b
    movi v1.16b, #0
    find_few_bits
    // Keep x0 + 1 lanes.
    mov x12, #2
    lsl x12, x12, x0
    sub x12, x12, #1
    ands x11, x11, x12
    b.eq .Npair_none
    mov x12, x5
    bl .Ncheck
    cbnz x11, .Npair_hit
// Choose rarer bytes for the next call, then return without a match.
.Npair_wrong:
    fmov x7, d18
    cbz x7, .Npair_none
    mov x6, #0
    b .Npair_choose

// Check the candidates in x11, where bit i stands for the start x12 + i.
// Return the first match in x13, or x11 = 0. Two overlapping words cover up
// to 16 bytes. Use x0, x1, x14 and, up to 16 bytes, x8.
.Ncheck:
    cmp x3, #16
    b.hi .Ncheck_long
    cmp x3, #8
    b.hs .Ncheck_words
    cmp x3, #4
    b.hs .Ncheck_halves
    find_check .Ncheck_pairs, ldrh, w, 2
    find_check .Ncheck_halves, ldr, w, 4
    find_check .Ncheck_words, ldr, x, 8

.Ncheck_long:
    sub x1, x3, #16
.Ncheck_start:
    rbit x13, x11
    clz x13, x13
    add x13, x12, x13
    mov x0, #0
.Ncheck_block:
    ldr q0, [x13, x0]
    ldr q1, [x2, x0]
    cmeq v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x14, d0
    cmn x14, #1
    b.ne .Ncheck_wrong
    add x0, x0, #16
    cmp x0, x1
    b.lo .Ncheck_block
    ldr q0, [x13, x1]
    ldr q1, [x2, x1]
    cmeq v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x14, d0
    cmn x14, #1
    b.ne .Ncheck_wrong
    ret
.Ncheck_wrong:
    add x8, x8, x0
    add x8, x8, #16
    cmp x8, x13, lsl #2
    b.hi .Ncheck_stop
    sub x0, x11, #1
    ands x11, x11, x0
    b.ne .Ncheck_start
    ret
.Ncheck_stop:
    mov x5, x13
    b .Nslow

// A long needle keeps almost matching at x5. Go on with the Two-Way
// algorithm of Crochemore and Perrin, "Two-way string-matching", which
// compares each byte of the text at most twice and needs no table. Return
// to .Npair after 4096 starts or sixteen times the needle, whichever is
// more, so that one bad stretch does not slow down everything after it.
//
// Split the needle where its largest suffix begins, in the usual or in the
// reversed order of the bytes, whichever begins later. x8 is the split and
// x16 the period of that suffix.
.Nslow:
    find_suffix .Nsuffix, lo
    mov x8, x0
    mov x16, x7
    find_suffix .Nreversed, hi
    cmp x0, x8
    csel x8, x0, x8, hi
    csel x16, x7, x16, hi
    // If the first x8 bytes repeat after x16, the whole needle has that
    // period. After a shift by it, x12 bytes are known to match.
    add x13, x2, x16
    add x0, x8, x16
    cmp x0, x3
    b.hi .Nslow_aperiodic
    mov x1, #0
.Nslow_period:
    cmp x1, x8
    b.hs .Nslow_periodic
    ldrb w11, [x2, x1]
    ldrb w14, [x13, x1]
    add x1, x1, #1
    cmp w11, w14
    b.eq .Nslow_period
.Nslow_aperiodic:
    // Otherwise no match can follow within the longer part.
    sub x0, x3, x8
    cmp x0, x8
    csel x16, x0, x8, hi
    add x16, x16, #1
    mov x12, #0
    b .Nslow_ready
.Nslow_periodic:
    sub x12, x3, x16
.Nslow_ready:
    sub x7, x10, x3
    add x7, x9, x7              // the last start
    lsl x0, x3, #4
    mov x6, #4096
    cmp x0, x6
    csel x0, x0, x6, hi
    sub x6, x7, x5
    cmp x0, x6
    csel x6, x0, x6, lo
    add x6, x5, x6              // the last start to try here
    mov x4, #0                  // bytes known to match at x5
    add x0, x2, x8
    ld1r {v3.16b}, [x0]
.Nslow_start:
    cmp x5, x6
    b.hi .Nslow_leave
    cbnz x4, .Nslow_compare
    // Skip to the next byte that equals the one at the split.
    sub x0, x6, x5
    cmp x0, #15
    b.lo .Nslow_compare
    ldr q0, [x5, x8]
    cmeq v0.16b, v0.16b, v3.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    add x5, x5, #16
    cbz x11, .Nslow_start
    rbit x11, x11
    clz x11, x11
    sub x5, x5, #16
    add x5, x5, x11, lsr #2
.Nslow_compare:
    // Compare from the split to the end.
    cmp x8, x4
    csel x0, x8, x4, hi
    sub x1, x3, #16
.Nslow_right:
    cmp x0, x1
    b.gt .Nslow_bytes
    ldr q0, [x2, x0]
    ldr q1, [x5, x0]
    cmeq v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    add x0, x0, #16
    mvn x11, x11
    cbz x11, .Nslow_right
    rbit x11, x11
    clz x11, x11
    sub x0, x0, #16
    add x0, x0, x11, lsr #2
    b .Nslow_shift
.Nslow_bytes:
    cmp x0, x3
    b.hs .Nslow_left
    ldrb w11, [x2, x0]
    ldrb w14, [x5, x0]
    cmp w11, w14
    b.ne .Nslow_shift
    add x0, x0, #1
    b .Nslow_bytes
.Nslow_shift:
    // The byte at x0 differs. Move the split past it.
    sub x0, x0, x8
    add x5, x5, x0
    add x5, x5, #1
    mov x4, #0
    b .Nslow_start
.Nslow_left:
    // Then from the split back to the bytes already known.
    mov x0, x8
.Nslow_back:
    cmp x0, x4
    b.ls .Nslow_hit
    sub x0, x0, #1
    ldrb w11, [x2, x0]
    ldrb w14, [x5, x0]
    cmp w11, w14
    b.eq .Nslow_back
    add x5, x5, x16
    mov x4, x12
    b .Nslow_start
.Nslow_hit:
    sub x0, x5, x9
    ret x17
.Nslow_leave:
    cmp x5, x7
    b.hi .Npair_none
    mov x6, x7
    ld1r {v16.16b}, [x2]
    b .Npair

// scan.findByte(data, start, byte).
.Nfind_byte:
    and x9, x0, #0x7fffffffffffffff
    ldur x10, [x9, #-8]
    tbz x0, #63, .Nfind_byte_plain
    ldr x9, [x9]
.Nfind_byte_plain:
    cmp x1, x10
    b.hs .Nfind_byte_body
    cmp x2, #255
    b.hi .Nfind_byte_body
    dup v16.16b, w2
    add x5, x9, x1
    add x6, x9, x10
    sub x6, x6, #1
    b .Nbyte

// scan.findLast(data, stop, byte). Steps of 64 end where the last one
// began. The rest uses aligned blocks that overlap the range.
.Nfind_last:
    and x9, x0, #0x7fffffffffffffff
    ldur x10, [x9, #-8]
    tbz x0, #63, .Nfind_last_plain
    ldr x9, [x9]
.Nfind_last_plain:
    cmp x1, x10
    b.hi .Nfind_last_body
    cmp x2, #255
    b.hi .Nfind_last_body
    cbz x1, .Nfind_last_body
    dup v16.16b, w2
    add x5, x9, x1              // everything from x5 on is excluded
    subs x0, x1, #64
    b.lo .Nlast_short
    adrp x11, .Nbits
    ldr q19, [x11, :lo12:.Nbits]
    sub x5, x5, #64
    find_byte x5
    find_bits
    add x5, x5, #64
    cbnz x11, .Nlast_found
    b .Nlast_step
.Nlast_loop:
    sub x12, x5, #64
    find_byte x12
    find_any
    cbnz x11, .Nlast_some
.Nlast_step:
    sub x5, x5, #64
    subs x0, x0, #64
    b.hs .Nlast_loop
    adds x1, x0, #64
    b.eq .Nbyte_none
.Nlast_short:
    // x1 bytes are left, from 1 to 63. Lane fifteen of the first block may
    // lie past the range, so shift those lanes out.
    sub x5, x5, #1
    and x12, x5, #-16
    ldr q0, [x12]
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    mvn x13, x5
    lsl x13, x13, #2            // four times the lanes past x5, modulo 64
    lsl x11, x11, x13
    cbnz x11, .Nlast_lane
.Nlast_next:
    cmp x12, x9
    b.ls .Nbyte_none
    sub x5, x12, #1
    ldr q0, [x12, #-16]!
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    cbz x11, .Nlast_next
.Nlast_lane:
    clz x11, x11
    sub x5, x5, x11, lsr #2
    subs x0, x5, x9
    csel x0, x0, x10, hs
    ret
.Nlast_some:
    find_bits
.Nlast_found:
    clz x11, x11
    sub x0, x5, x9
    sub x0, x0, x11
    sub x0, x0, #1
    ret

// scan.count(data, start, stop, byte).
.Ncount:
    and x9, x0, #0x7fffffffffffffff
    ldur x10, [x9, #-8]
    tbz x0, #63, .Ncount_plain
    ldr x9, [x9]
.Ncount_plain:
    cmp x2, x10
    b.hi .Ncount_body
    cmp x1, x2
    b.hs .Ncount_body
    cmp x3, #255
    b.hi .Ncount_body
    dup v16.16b, w3
    add x5, x9, x1
    sub x6, x2, x1
// Count the bytes equal to the lanes of v16 in the x6 >= 1 bytes at x5.
// Return the count in x0. Use x5, x6, x10 to x14, v0 to v7 and v17 to v19.
.Ntally:
    mov x0, #0
    cmp x6, #16
    b.lo .Ntally_few
    // Each match subtracts a mask of -1. A lane holds up to 255 of them.
.Ntally_wide:
    movi v4.16b, #0
    movi v5.16b, #0
    movi v6.16b, #0
    movi v7.16b, #0
    lsr x11, x6, #6
    mov x12, #251
    cmp x11, x12
    csel x11, x11, x12, lo
    sub x6, x6, x11, lsl #6
    cbz x11, .Ntally_rest
.Ntally_loop:
    ldp q0, q1, [x5]
    ldp q2, q3, [x5, #32]
    add x5, x5, #64
    cmeq v0.16b, v0.16b, v16.16b
    cmeq v1.16b, v1.16b, v16.16b
    cmeq v2.16b, v2.16b, v16.16b
    cmeq v3.16b, v3.16b, v16.16b
    sub v4.16b, v4.16b, v0.16b
    sub v5.16b, v5.16b, v1.16b
    sub v6.16b, v6.16b, v2.16b
    sub v7.16b, v7.16b, v3.16b
    subs x11, x11, #1
    b.ne .Ntally_loop
.Ntally_rest:
    // Three more steps of sixteen still fit in v4. The last one counts
    // only lanes that no earlier step has seen.
    cmp x6, #64
    b.hs .Ntally_add
.Ntally_step:
    subs x6, x6, #16
    b.lo .Ntally_last
    ldr q0, [x5], #16
    cmeq v0.16b, v0.16b, v16.16b
    sub v4.16b, v4.16b, v0.16b
    b .Ntally_step
.Ntally_last:
    adds x6, x6, #16            // zero to fifteen bytes left
    b.eq .Ntally_add
    add x11, x5, x6
    ldur q0, [x11, #-16]
    adrp x11, .Nlanes
    ldr q1, [x11, :lo12:.Nlanes]
    mov w12, #16
    sub w12, w12, w6
    dup v2.16b, w12
    cmhs v1.16b, v1.16b, v2.16b
    cmeq v0.16b, v0.16b, v16.16b
    and v0.16b, v0.16b, v1.16b
    sub v4.16b, v4.16b, v0.16b
    mov x6, #0
.Ntally_add:
    uaddlp v4.8h, v4.16b
    uaddlp v5.8h, v5.16b
    uadalp v4.8h, v6.16b
    uadalp v5.8h, v7.16b
    add v4.8h, v4.8h, v5.8h
    uaddlv s4, v4.8h
    fmov w11, s4
    add x0, x0, x11
    cbnz x6, .Ntally_wide
    ret
.Ntally_few:
    mov x12, x5
    sub x0, x6, #1
    adrp x11, .Nlanes
    ldr q6, [x11, :lo12:.Nlanes]
    find_window 0, 1, 2
    dup v2.16b, w6
    cmhi v2.16b, v2.16b, v6.16b
    cmeq v0.16b, v0.16b, v16.16b
    and v0.16b, v0.16b, v2.16b
    addv b0, v0.16b
    smov w0, v0.b[0]
    neg w0, w0
    ret

// scan.equal(a, b).
.Nequal:
    and x9, x0, #0x7fffffffffffffff
    ldur x3, [x9, #-8]
    tbz x0, #63, .Nequal_first
    ldr x9, [x9]
.Nequal_first:
    and x10, x1, #0x7fffffffffffffff
    ldur x4, [x10, #-8]
    tbz x1, #63, .Nequal_second
    ldr x10, [x10]
.Nequal_second:
    cmp x3, x4
    b.ne .Nequal_body
// Return in x0 whether the x3 bytes at x9 and x10 are the same. Use x3, x5
// to x8, x11 and v0 to v7.
.Nsame:
    cmp x3, #16
    b.lo .Nsame_short
    add x5, x9, x3
    add x6, x10, x3
    subs x3, x3, #64
    b.lo .Nsame_rest
.Nsame_loop:
    ldp q0, q1, [x9], #32
    ldp q2, q3, [x9], #32
    ldp q4, q5, [x10], #32
    ldp q6, q7, [x10], #32
    eor v0.16b, v0.16b, v4.16b
    eor v1.16b, v1.16b, v5.16b
    eor v2.16b, v2.16b, v6.16b
    eor v3.16b, v3.16b, v7.16b
    find_any
    cbnz x11, .Nsame_no
    subs x3, x3, #64
    b.hs .Nsame_loop
.Nsame_rest:
    // x3 + 64 bytes are left. Take sixteen at a time from the front and
    // finish with the last sixteen of all.
    adds x3, x3, #48
    b.mi .Nsame_last
.Nsame_step:
    ldr q0, [x9], #16
    ldr q4, [x10], #16
    eor v0.16b, v0.16b, v4.16b
    umaxp v0.16b, v0.16b, v0.16b
    fmov x11, d0
    cbnz x11, .Nsame_no
    subs x3, x3, #16
    b.hs .Nsame_step
.Nsame_last:
    ldur q0, [x5, #-16]
    ldur q4, [x6, #-16]
    eor v0.16b, v0.16b, v4.16b
    umaxp v0.16b, v0.16b, v0.16b
    fmov x11, d0
    cmp x11, #0
    cset x0, eq
    ret
.Nsame_no:
    mov x0, #0
    ret
.Nsame_short:
    tbz x3, #3, .Nsame_halves
    sub x3, x3, #8
    ldr x5, [x9]
    ldr x6, [x10]
    ldr x7, [x9, x3]
    ldr x8, [x10, x3]
    b .Nsame_words
.Nsame_halves:
    tbz x3, #2, .Nsame_bytes
    sub x3, x3, #4
    ldr w5, [x9]
    ldr w6, [x10]
    ldr w7, [x9, x3]
    ldr w8, [x10, x3]
.Nsame_words:
    cmp x5, x6
    ccmp x7, x8, #0, eq
    cset x0, eq
    ret
.Nsame_bytes:
    cbz x3, .Nsame_yes
    // One to three bytes: the first, the middle and the last.
    sub x3, x3, #1
    lsr x11, x3, #1
    ldrb w5, [x9]
    ldrb w6, [x10]
    ldrb w7, [x9, x11]
    ldrb w8, [x10, x11]
    cmp w5, w6
    ccmp w7, w8, #0, eq
    ldrb w5, [x9, x3]
    ldrb w6, [x10, x3]
    ccmp w5, w6, #0, eq
    cset x0, eq
    ret
.Nsame_yes:
    mov x0, #1
    ret

// scan.lineLengths(data). Count the line feeds, allocate that many words
// and fill them from the same bytes. The array has room for each line feed
// and for a last line without one.
.Nline_lengths:
    and x9, x0, #0x7fffffffffffffff
    ldur x10, [x9, #-8]
    tbz x0, #63, .Nline_plain
    ldr x9, [x9]
.Nline_plain:
    cbz x10, .Nline_lengths_body
    stp x0, x30, [sp, #-32]!    // the collector finds the data through x0
    stp x9, x10, [sp, #16]
    movi v16.16b, #10
    mov x5, x9
    mov x6, x10
    bl .Ntally
    ldp x9, x10, [sp, #16]
    add x11, x9, x10
    ldurb w11, [x11, #-1]
    cmp w11, #10
    cinc x0, x0, ne
    bl vc_array
    ldp x5, x6, [sp, #16]
    add x6, x5, x6              // end of the data
    mov x1, x0                  // next length
    // A mapped file can change after the count. Never store past the array.
    ldur x4, [x0, #-8]
    add x4, x0, x4, lsl #3
    mov x2, x5                  // start of the line
    movi v16.16b, #10
    adrp x11, .Nbits
    ldr q19, [x11, :lo12:.Nbits]
    sub x3, x6, #64
    cmp x5, x3
    b.hi .Nline_rest
.Nline_loop:
    find_byte x5
    find_bits
    cbz x11, .Nline_step
.Nline_store:
    cmp x1, x4
    b.hs .Nline_changed
    rbit x12, x11
    clz x12, x12
    add x12, x5, x12            // address of the line feed
    sub x13, x12, x2
    str x13, [x1], #8
    add x2, x12, #1
    sub x12, x11, #1
    ands x11, x11, x12
    b.ne .Nline_store
.Nline_step:
    add x5, x5, #64
    cmp x5, x3
    b.ls .Nline_loop
.Nline_rest:
    cmp x5, x6
    b.hs .Nline_last
.Nline_byte:
    ldrb w11, [x5], #1
    cmp w11, #10
    b.ne .Nline_same
    cmp x1, x4
    b.hs .Nline_changed
    sub x13, x5, x2
    sub x13, x13, #1
    str x13, [x1], #8
    mov x2, x5
.Nline_same:
    cmp x5, x6
    b.lo .Nline_byte
.Nline_last:
    cmp x2, x6
    b.hs .Nline_done
    cmp x1, x4
    b.hs .Nline_changed
    sub x13, x6, x2
    str x13, [x1]
.Nline_done:
    ldr x30, [sp, #8]
    add sp, sp, #32
    ret
.Nline_changed:
    ldp x0, x30, [sp], #32
    b .Nline_lengths_body
