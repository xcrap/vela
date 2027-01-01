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

// Turn four masks in v0 to v3 into 64 bits in x11. weights holds .Nbits.
.macro find_bits weights
    and v0.16b, v0.16b, \weights\().16b
    and v1.16b, v1.16b, \weights\().16b
    and v2.16b, v2.16b, \weights\().16b
    and v3.16b, v3.16b, \weights\().16b
    addp v0.16b, v0.16b, v1.16b
    addp v2.16b, v2.16b, v3.16b
    addp v0.16b, v0.16b, v2.16b
    addp v0.16b, v0.16b, v0.16b
    fmov x11, d0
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

// Check the candidates in x11, where bit i << x14 stands for the start
// x12 + i. Return the first match in x13, or x11 = 0. The needle begins
// with the word in register 7. Its last word, in register 8, is at x1.
.macro find_check name, load, size
\name:
    rbit x13, x11
    clz x13, x13
    lsr x13, x13, x14
    add x13, x12, x13
    \load \size\()0, [x13]
    \load \size\()6, [x13, x1]
    cmp \size\()0, \size\()7
    ccmp \size\()6, \size\()8, #0, eq
    b.eq \name\()_done
    sub x0, x11, #1
    ands x11, x11, x0
    b.ne \name
\name\()_done:
    ret
.endm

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
    cmp x3, #1
    b.ne .Nfind_pair
    mov x14, x30
    ld1r {v16.16b}, [x2]
    bl .Nbyte
    mov x30, x14
    sub x1, x0, x9
    cmp x0, #0
    csel x0, x10, x1, eq
    ret
.Nfind_pair:
    stp x0, x30, [sp, #-32]!
    stp x9, x10, [sp, #16]
    bl .Npair
    ldp x9, x10, [sp, #16]
    ldp x1, x30, [sp], #32
    cmp x0, #1
    b.ls .Nfind_other
    sub x0, x0, x9
    ret
.Nfind_other:
    b.lo .Nfind_miss
    // Finish in linear time with the Vela body, from the first open start.
    mov x0, x1
    sub x1, x5, x9
    b .Nfind_body
.Nfind_miss:
    mov x0, x10
    ret

// Find the first byte equal to the lanes of v16, from x5 to x6, both
// included. Return its address in x0, or zero. Every load is an aligned
// block that overlaps the range. Use x11 to x13 and v0 to v4.
.Nbyte:
    and x12, x5, #-16
    ldr q0, [x12], #16
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    lsl x13, x5, #2             // the shift uses the low six bits
    lsr x11, x11, x13
    cbnz x11, .Nbyte_first
    sub x13, x6, #48
    cmp x12, x13
    b.hi .Nbyte_rest
.Nbyte_loop:
    ldp q0, q1, [x12]
    ldp q2, q3, [x12, #32]
    cmeq v0.16b, v0.16b, v16.16b
    cmeq v1.16b, v1.16b, v16.16b
    cmeq v2.16b, v2.16b, v16.16b
    cmeq v3.16b, v3.16b, v16.16b
    orr v4.16b, v0.16b, v1.16b
    orr v5.16b, v2.16b, v3.16b
    orr v4.16b, v4.16b, v5.16b
    umaxp v4.16b, v4.16b, v4.16b
    fmov x11, d4
    cbnz x11, .Nbyte_some
    add x12, x12, #64
    cmp x12, x13
    b.ls .Nbyte_loop
.Nbyte_rest:
    cmp x12, x6
    b.hi .Nbyte_none
    ldr q0, [x12], #16
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    cbz x11, .Nbyte_rest
    sub x5, x12, #16
.Nbyte_first:
    rbit x11, x11
    clz x11, x11
    add x0, x5, x11, lsr #2
    b .Nbyte_last
.Nbyte_some:
    adrp x11, .Nbits
    ldr q4, [x11, :lo12:.Nbits]
    find_bits v4
    rbit x11, x11
    clz x11, x11
    add x0, x12, x11
.Nbyte_last:
    cmp x0, x6
    csel x0, x0, xzr, ls
    ret
.Nbyte_none:
    mov x0, #0
    ret

// Find the needle of x3 >= 2 bytes at x2. Starts run from x5 to x6, both
// included, and the needle fits at x6. Return its address in x0, or zero.
// Return one if a long needle keeps almost matching. No occurrence starts
// before x5 in that case. Preserve x2, x3 and x19 to x29, and use v0 to v7
// and v16 to v19.
//
// Compare two needle bytes, at offsets x16 and x4, with 16 or 64 starts at
// a time, and check the whole needle only where both agree. This is the
// filter of Mula, "SIMD-friendly algorithms for substring searching". The
// first and last byte serve until they have let through several wrong
// candidates. Only then is it worth looking for two rarer bytes.
.Npair:
    mov x17, x30
    sub x4, x3, #1
    mov x16, #0
    add x0, x2, x4
    ld1r {v16.16b}, [x2]
    ld1r {v17.16b}, [x0]
    mov x9, #0
    sub x10, x6, #15
    // x15 checks candidates. Two overlapping words cover up to 16 bytes.
    cmp x3, #16
    b.hi .Npair_long
    cmp x3, #8
    b.hs .Npair_words
    cmp x3, #4
    b.hs .Npair_halves
    sub x1, x3, #2
    ldrh w7, [x2]
    ldrh w8, [x2, x1]
    adr x15, .Ncheck2
    b .Npair_start
.Npair_halves:
    sub x1, x3, #4
    ldr w7, [x2]
    ldr w8, [x2, x1]
    adr x15, .Ncheck4
    b .Npair_start
.Npair_words:
    sub x1, x3, #8
    ldr x7, [x2]
    ldr x8, [x2, x1]
    adr x15, .Ncheck8
    b .Npair_start
.Npair_long:
    sub x1, x3, #16
    mov x7, #1024
    mov x8, x5
    adr x15, .Ncheck16
.Npair_start:
    sub x0, x6, x5
    cmp x0, #15
    b.lo .Npair_few
    cmp x0, #63
    b.hs .Npair_wide

// Sixteen starts at x5. x10 is the last place with sixteen starts left.
.Npair_narrow:
    ldr q0, [x5, x16]
    ldr q1, [x5, x4]
    cmeq v0.16b, v0.16b, v16.16b
    cmeq v1.16b, v1.16b, v17.16b
    and v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    cbnz x11, .Npair_lanes
.Npair_step:
    add x5, x5, #16
    cmp x5, x10
    b.ls .Npair_narrow
.Npair_last:
    // Finish with the last sixteen starts, some of them for a second time.
    add x0, x10, #16
    cmp x5, x0
    b.hs .Npair_none
    mov x5, x10
    b .Npair_narrow
.Npair_lanes:
    and x11, x11, #0x1111111111111111
    mov x12, x5
    mov x14, #2
    blr x15
    cbz x11, .Npair_step
.Npair_hit:
    mov x0, x13
    ret x17
.Npair_none:
    mov x0, #0
    ret x17

.Npair_wide:
    add x13, x5, x16
    add x0, x5, x4
    sub x12, x10, #48
.Npair_loop:
    ldp q0, q1, [x13]
    ldp q2, q3, [x13, #32]
    ldp q4, q5, [x0]
    ldp q6, q7, [x0, #32]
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
    orr v4.16b, v0.16b, v1.16b
    orr v5.16b, v2.16b, v3.16b
    orr v4.16b, v4.16b, v5.16b
    umaxp v4.16b, v4.16b, v4.16b
    fmov x11, d4
    cbnz x11, .Npair_some
    add x5, x5, #64
    add x13, x13, #64
    add x0, x0, #64
    cmp x5, x12
    b.ls .Npair_loop
.Npair_rest:
    cmp x5, x10
    b.ls .Npair_narrow
    b .Npair_last
.Npair_some:
    adrp x11, .Nbits
    ldr q19, [x11, :lo12:.Nbits]
    find_bits v19
    mov x12, x5
    mov x14, #0
    blr x15
    cbnz x11, .Npair_hit
    add x5, x5, #64
    add x9, x9, #1
    cmp x9, #4
    b.eq .Npair_choose
.Npair_again:
    sub x12, x10, #48
    cmp x5, x12
    b.ls .Npair_wide
    b .Npair_rest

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
    ldrb w6, [x2, x14]
    ldrb w6, [x0, x6]
    cmp x6, x12
    b.hs .Npair_second
    mov x13, x12
    mov x4, x16
    mov x12, x6
    mov x16, x14
    b .Npair_ranked
.Npair_second:
    cmp x6, x13
    b.hs .Npair_ranked
    mov x13, x6
    mov x4, x14
.Npair_ranked:
    add x14, x14, #1
    cmp x14, x11
    b.lo .Npair_rank
    add x0, x2, x16
    ld1r {v16.16b}, [x0]
    add x0, x2, x4
    ld1r {v17.16b}, [x0]
    b .Npair_again

// x0 + 1 starts, fewer than sixteen. Read only the aligned blocks that
// hold them and the bytes to compare, and move the first to lane zero.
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
    shrn v0.8b, v0.8h, #4
    fmov x11, d0
    // Keep x0 + 1 lanes of four bits.
    mov x12, #60
    sub x12, x12, x0, lsl #2
    lsl x11, x11, x12
    lsr x11, x11, x12
    and x11, x11, #0x1111111111111111
    cbz x11, .Npair_none
    mov x12, x5
    mov x14, #2
    blr x15
    cbnz x11, .Npair_hit
    b .Npair_none

    find_check .Ncheck2, ldrh, w
    find_check .Ncheck4, ldr, w
    find_check .Ncheck8, ldr, x

// Needles above 16 bytes, by vectors. x7 holds the bytes that may still be
// compared in vain. Each start passed since x8 earns four more.
.Ncheck16:
    rbit x13, x11
    clz x13, x13
    lsr x13, x13, x14
    add x13, x12, x13
    mov x0, #0
.Ncheck16_next:
    ldr q0, [x13, x0]
    ldr q1, [x2, x0]
    cmeq v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x6, d0
    cmn x6, #1
    b.ne .Ncheck16_wrong
    add x0, x0, #16
    cmp x0, x1
    b.lo .Ncheck16_next
    ldr q0, [x13, x1]
    ldr q1, [x2, x1]
    cmeq v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x6, d0
    cmn x6, #1
    b.ne .Ncheck16_wrong
    ret
.Ncheck16_wrong:
    sub x7, x7, x0
    subs x7, x7, #16
    b.lt .Ncheck16_credit
.Ncheck16_more:
    sub x0, x11, #1
    ands x11, x11, x0
    b.ne .Ncheck16
    ret
.Ncheck16_credit:
    sub x0, x13, x8
    mov x8, x13
    adds x7, x7, x0, lsl #2
    b.ge .Ncheck16_more
    mov x5, x13
    mov x0, #1
    ret x17
