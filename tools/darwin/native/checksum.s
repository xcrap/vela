// CRC-32 and Adler-32 for the flate module. See search.s for the kernel ABI.
// Every Apple Silicon Mac has the CRC32, PMULL and dot product extensions.
//
// CRC-32 folds 192 bytes at a time by carry-less multiplication, following
// Gopal et al., "Fast CRC Computation for Generic Polynomials Using PCLMULQDQ
// Instruction" (Intel, 2009), and lets the crc32x instruction reduce the last
// 128 bits. The constants for folding over D bits are x^(D+63) and x^(D-1)
// modulo the polynomial, bit reflected.
//
// hook user_9600_flate_crc32 .Nsum_crc32
// hook user_9600_flate_adler32 .Nsum_adler32
.arch_extension crc
.arch_extension aes
.arch_extension dotprod
.section .rodata
.p2align 4
.Nsum_fold:
    .quad 0x67f7947600000000, 0xc56d949600000000    // 192 bytes
    .quad 0x653d982200000000, 0xcad38e8f00000000    // 64 bytes
    .quad 0x65673b4600000000, 0x9ba54c6f00000000    // 16 bytes
    .quad 0x9570d49500000000, 0x01b5fd1d00000000    // 32 bytes
// Weights 128 down to 1, sixteen ones, then a mask for a partial block.
.Nsum_weights:
    .byte 128, 127, 126, 125, 124, 123, 122, 121, 120, 119, 118, 117, 116, 115, 114, 113
    .byte 112, 111, 110, 109, 108, 107, 106, 105, 104, 103, 102, 101, 100, 99, 98, 97
    .byte 96, 95, 94, 93, 92, 91, 90, 89, 88, 87, 86, 85, 84, 83, 82, 81
    .byte 80, 79, 78, 77, 76, 75, 74, 73, 72, 71, 70, 69, 68, 67, 66, 65
    .byte 64, 63, 62, 61, 60, 59, 58, 57, 56, 55, 54, 53, 52, 51, 50, 49
    .byte 48, 47, 46, 45, 44, 43, 42, 41, 40, 39, 38, 37, 36, 35, 34, 33
    .byte 32, 31, 30, 29, 28, 27, 26, 25, 24, 23, 22, 21, 20, 19, 18, 17
    .byte 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1
    .byte 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1
.Nsum_mask:
    .quad 0, 0, -1, -1
.text
.p2align 4
.Nsum_crc32:
    and x2, x0, #0x7fffffffffffffff
    ldur x3, [x2, #-8]
    tbz x0, #63, 1f
    ldr x2, [x2]
1:  mvn w0, w1
    subs x3, x3, #64
    b.lo .Nsum_crc32_short
    fmov s20, w0
    adrp x4, .Nsum_fold
    add x4, x4, :lo12:.Nsum_fold
    ldp q0, q1, [x2]
    ldp q2, q3, [x2, #32]
    add x2, x2, #64
    eor v0.16b, v0.16b, v20.16b
    subs x3, x3, #320
    b.lo .Nsum_crc32_four
    ldp q4, q5, [x2]
    ldp q6, q7, [x2, #32]
    ldp q16, q17, [x2, #64]
    ldp q18, q19, [x2, #96]
    add x2, x2, #128
    ldr q31, [x4]
    // x3 counts the bytes beyond the next 192.
.p2align 5
.Nsum_crc32_wide:
    ldp q28, q29, [x2, #0]
    pmull v26.1q, v0.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v0.1q, v0.2d, v31.2d
    eor v0.16b, v0.16b, v26.16b
    pmull v27.1q, v1.1d, v31.1d
    eor v27.16b, v27.16b, v29.16b
    pmull2 v1.1q, v1.2d, v31.2d
    eor v1.16b, v1.16b, v27.16b
    ldp q28, q29, [x2, #32]
    pmull v26.1q, v2.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v2.1q, v2.2d, v31.2d
    eor v2.16b, v2.16b, v26.16b
    pmull v27.1q, v3.1d, v31.1d
    eor v27.16b, v27.16b, v29.16b
    pmull2 v3.1q, v3.2d, v31.2d
    eor v3.16b, v3.16b, v27.16b
    ldp q28, q29, [x2, #64]
    pmull v26.1q, v4.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v4.1q, v4.2d, v31.2d
    eor v4.16b, v4.16b, v26.16b
    pmull v27.1q, v5.1d, v31.1d
    eor v27.16b, v27.16b, v29.16b
    pmull2 v5.1q, v5.2d, v31.2d
    eor v5.16b, v5.16b, v27.16b
    ldp q28, q29, [x2, #96]
    pmull v26.1q, v6.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v6.1q, v6.2d, v31.2d
    eor v6.16b, v6.16b, v26.16b
    pmull v27.1q, v7.1d, v31.1d
    eor v27.16b, v27.16b, v29.16b
    pmull2 v7.1q, v7.2d, v31.2d
    eor v7.16b, v7.16b, v27.16b
    ldp q28, q29, [x2, #128]
    pmull v26.1q, v16.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v16.1q, v16.2d, v31.2d
    eor v16.16b, v16.16b, v26.16b
    pmull v27.1q, v17.1d, v31.1d
    eor v27.16b, v27.16b, v29.16b
    pmull2 v17.1q, v17.2d, v31.2d
    eor v17.16b, v17.16b, v27.16b
    ldp q28, q29, [x2, #160]
    pmull v26.1q, v18.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v18.1q, v18.2d, v31.2d
    eor v18.16b, v18.16b, v26.16b
    pmull v27.1q, v19.1d, v31.1d
    eor v27.16b, v27.16b, v29.16b
    pmull2 v19.1q, v19.2d, v31.2d
    eor v19.16b, v19.16b, v27.16b
    add x2, x2, #192
    subs x3, x3, #192
    b.hs .Nsum_crc32_wide
    // Fold twelve blocks into four.
    ldr q31, [x4, #16]
    pmull v26.1q, v0.1d, v31.1d
    eor v26.16b, v26.16b, v4.16b
    pmull2 v0.1q, v0.2d, v31.2d
    eor v0.16b, v0.16b, v26.16b
    pmull v26.1q, v1.1d, v31.1d
    eor v26.16b, v26.16b, v5.16b
    pmull2 v1.1q, v1.2d, v31.2d
    eor v1.16b, v1.16b, v26.16b
    pmull v26.1q, v2.1d, v31.1d
    eor v26.16b, v26.16b, v6.16b
    pmull2 v2.1q, v2.2d, v31.2d
    eor v2.16b, v2.16b, v26.16b
    pmull v26.1q, v3.1d, v31.1d
    eor v26.16b, v26.16b, v7.16b
    pmull2 v3.1q, v3.2d, v31.2d
    eor v3.16b, v3.16b, v26.16b
    pmull v26.1q, v0.1d, v31.1d
    eor v26.16b, v26.16b, v16.16b
    pmull2 v0.1q, v0.2d, v31.2d
    eor v0.16b, v0.16b, v26.16b
    pmull v26.1q, v1.1d, v31.1d
    eor v26.16b, v26.16b, v17.16b
    pmull2 v1.1q, v1.2d, v31.2d
    eor v1.16b, v1.16b, v26.16b
    pmull v26.1q, v2.1d, v31.1d
    eor v26.16b, v26.16b, v18.16b
    pmull2 v2.1q, v2.2d, v31.2d
    eor v2.16b, v2.16b, v26.16b
    pmull v26.1q, v3.1d, v31.1d
    eor v26.16b, v26.16b, v19.16b
    pmull2 v3.1q, v3.2d, v31.2d
    eor v3.16b, v3.16b, v26.16b
    b .Nsum_crc32_rest
.Nsum_crc32_four:
    ldr q31, [x4, #16]
    // x3 is the remaining length minus 320, or minus 192 after the wide loop.
    add x3, x3, #128
.Nsum_crc32_rest:
    adds x3, x3, #128
    b.mi .Nsum_crc32_one
.Nsum_crc32_fours:
    ldp q28, q29, [x2, #0]
    pmull v26.1q, v0.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v0.1q, v0.2d, v31.2d
    eor v0.16b, v0.16b, v26.16b
    pmull v26.1q, v1.1d, v31.1d
    eor v26.16b, v26.16b, v29.16b
    pmull2 v1.1q, v1.2d, v31.2d
    eor v1.16b, v1.16b, v26.16b
    ldp q28, q29, [x2, #32]
    pmull v26.1q, v2.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v2.1q, v2.2d, v31.2d
    eor v2.16b, v2.16b, v26.16b
    pmull v26.1q, v3.1d, v31.1d
    eor v26.16b, v26.16b, v29.16b
    pmull2 v3.1q, v3.2d, v31.2d
    eor v3.16b, v3.16b, v26.16b
    add x2, x2, #64
    subs x3, x3, #64
    b.pl .Nsum_crc32_fours
.Nsum_crc32_one:
    // Join neighbours first, so that only two folds depend on each other.
    ldp q31, q30, [x4, #32]
    pmull v26.1q, v0.1d, v31.1d
    pmull2 v0.1q, v0.2d, v31.2d
    pmull v27.1q, v2.1d, v31.1d
    pmull2 v2.1q, v2.2d, v31.2d
    eor v26.16b, v26.16b, v1.16b
    eor v0.16b, v0.16b, v26.16b
    eor v27.16b, v27.16b, v3.16b
    eor v2.16b, v2.16b, v27.16b
    pmull v26.1q, v0.1d, v30.1d
    pmull2 v0.1q, v0.2d, v30.2d
    eor v26.16b, v26.16b, v2.16b
    eor v0.16b, v0.16b, v26.16b
    // x3 is the remaining length minus 64.
    adds x3, x3, #48
    b.mi .Nsum_crc32_reduce
.Nsum_crc32_ones:
    ldr q28, [x2], #16
    pmull v26.1q, v0.1d, v31.1d
    eor v26.16b, v26.16b, v28.16b
    pmull2 v0.1q, v0.2d, v31.2d
    eor v0.16b, v0.16b, v26.16b
    subs x3, x3, #16
    b.pl .Nsum_crc32_ones
.Nsum_crc32_reduce:
    fmov x5, d0
    umov x6, v0.d[1]
    crc32x w0, wzr, x5
    crc32x w0, w0, x6
    b .Nsum_crc32_tail
.Nsum_crc32_short:
    // x3 is the remaining length minus 64. Only its low bits matter below 16.
    tbz x3, #5, 1f
    ldp x5, x6, [x2], #16
    crc32x w0, w0, x5
    crc32x w0, w0, x6
    ldp x5, x6, [x2], #16
    crc32x w0, w0, x5
    crc32x w0, w0, x6
1:  tbz x3, #4, .Nsum_crc32_tail
    ldp x5, x6, [x2], #16
    crc32x w0, w0, x5
    crc32x w0, w0, x6
.Nsum_crc32_tail:
    tbz x3, #3, 1f
    ldr x5, [x2], #8
    crc32x w0, w0, x5
1:  tst x3, #7
    b.eq 2f
    tbz x3, #2, 1f
    ldr w5, [x2], #4
    crc32w w0, w0, w5
1:  tbz x3, #1, 1f
    ldrh w5, [x2], #2
    crc32h w0, w0, w5
1:  tbz x3, #0, 1f
    ldrb w5, [x2]
    crc32b w0, w0, w5
1:
2:  mvn w0, w0
    ret

// Over a block of n bytes the low sum a grows by the sum of the bytes, and
// the high sum b by n * a plus every byte weighted by its distance from the
// end. Dot products form both for 128 bytes at a time. Each earlier group
// counts 128 times more for every group after it, which v5 adds up.
.p2align 4
.Nsum_adler32:
    and x2, x0, #0x7fffffffffffffff
    ldur x3, [x2, #-8]
    tbz x0, #63, 1f
    ldr x2, [x2]
1:  mov w17, #65521
    and w4, w1, #0xffff
    ubfx w5, w1, #16, #16
    subs w6, w4, w17
    csel w4, w6, w4, hs
    subs w6, w5, w17
    csel w5, w6, w5, hs
    cmp x3, #16
    b.lo .Nsum_adler32_bytes
    adrp x8, .Nsum_weights
    add x8, x8, :lo12:.Nsum_weights
    ldr q24, [x8, #128]
    ldr q23, [x8, #112]
    cmp x3, #128
    b.lo .Nsum_adler32_small
    ldp q16, q17, [x8]
    ldp q18, q19, [x8, #32]
    ldp q20, q21, [x8, #64]
    ldr q22, [x8, #96]
.Nsum_adler32_chunk:
    // After 1024 turns a lane of v5 is at most 4274012160, below 2^32.
    lsr x6, x3, #7
    mov w7, #1024
    cmp x6, x7
    csel x6, x6, x7, lo
    sub x3, x3, x6, lsl #7
    // b += bytes * a
    lsl x7, x6, #7
    madd x5, x7, x4, x5
    movi v4.2d, #0                  // byte sums so far
    movi v5.2d, #0                  // sum of the earlier values of v4
    movi v6.2d, #0                  // weighted bytes
.p2align 5
.Nsum_adler32_wide:
    movi v0.2d, #0
    movi v1.2d, #0
    movi v2.2d, #0
    movi v3.2d, #0
    add v5.4s, v5.4s, v4.4s
    ldp q29, q30, [x2, #0]
    udot v0.4s, v29.16b, v24.16b
    udot v2.4s, v29.16b, v16.16b
    udot v0.4s, v30.16b, v24.16b
    udot v2.4s, v30.16b, v17.16b
    ldp q29, q30, [x2, #32]
    udot v0.4s, v29.16b, v24.16b
    udot v2.4s, v29.16b, v18.16b
    udot v0.4s, v30.16b, v24.16b
    udot v2.4s, v30.16b, v19.16b
    ldp q29, q30, [x2, #64]
    udot v1.4s, v29.16b, v24.16b
    udot v3.4s, v29.16b, v20.16b
    udot v1.4s, v30.16b, v24.16b
    udot v3.4s, v30.16b, v21.16b
    ldp q29, q30, [x2, #96]
    udot v1.4s, v29.16b, v24.16b
    udot v3.4s, v29.16b, v22.16b
    udot v1.4s, v30.16b, v24.16b
    udot v3.4s, v30.16b, v23.16b
    add v0.4s, v0.4s, v1.4s
    add v2.4s, v2.4s, v3.4s
    add v4.4s, v4.4s, v0.4s
    add v6.4s, v6.4s, v2.4s
    add x2, x2, #128
    subs x6, x6, #1
    b.ne .Nsum_adler32_wide
    uaddlv d4, v4.4s
    fmov x7, d4
    uaddlv d5, v5.4s
    fmov x9, d5
    uaddlv d6, v6.4s
    fmov x10, d6
    add x4, x4, x7
    add x5, x5, x9, lsl #7
    add x5, x5, x10
    udiv x7, x4, x17
    msub x4, x7, x17, x4
    udiv x7, x5, x17
    msub x5, x7, x17, x5
    cmp x3, #128
    b.hs .Nsum_adler32_chunk
.Nsum_adler32_small:
    // Fewer than 128 bytes remain. 64-bit sums need one final reduction.
    // Weigh all whole blocks at once, by their distance from the last one.
    ands x6, x3, #0x70
    b.eq .Nsum_adler32_last
    sub x3, x3, x6
    madd x5, x6, x4, x5
    movi v0.2d, #0
    movi v1.2d, #0
    cmp x6, #16
    b.ne 2f
    ldr q28, [x2], #16
    udot v0.4s, v28.16b, v24.16b
    udot v1.4s, v28.16b, v23.16b
    b 3f
2:  add x10, x8, #128
    sub x10, x10, x6
    // Steps of 64, 32 and 16 bytes add to sums of their own.
.irp r, 2, 3, 4, 5, 6, 7
    movi v\r\().2d, #0
.endr
    tbz x6, #6, 1f
    ldp q28, q29, [x2], #32
    ldp q30, q31, [x2], #32
    ldp q16, q17, [x10], #32
    ldp q18, q19, [x10], #32
    udot v0.4s, v28.16b, v24.16b
    udot v2.4s, v29.16b, v24.16b
    udot v4.4s, v30.16b, v24.16b
    udot v6.4s, v31.16b, v24.16b
    udot v1.4s, v28.16b, v16.16b
    udot v3.4s, v29.16b, v17.16b
    udot v5.4s, v30.16b, v18.16b
    udot v7.4s, v31.16b, v19.16b
1:  tbz x6, #5, 1f
    ldp q28, q29, [x2], #32
    ldp q16, q17, [x10], #32
    udot v0.4s, v28.16b, v24.16b
    udot v2.4s, v29.16b, v24.16b
    udot v1.4s, v28.16b, v16.16b
    udot v3.4s, v29.16b, v17.16b
1:  tbz x6, #4, 1f
    ldr q28, [x2], #16
    ldr q16, [x10]
    udot v4.4s, v28.16b, v24.16b
    udot v5.4s, v28.16b, v16.16b
1:  add v0.4s, v0.4s, v2.4s
    add v4.4s, v4.4s, v6.4s
    add v1.4s, v1.4s, v3.4s
    add v5.4s, v5.4s, v7.4s
    add v0.4s, v0.4s, v4.4s
    add v1.4s, v1.4s, v5.4s
3:  addv s0, v0.4s
    addv s1, v1.4s
    fmov w7, s0
    fmov w9, s1
    add x4, x4, x7
    add x5, x5, x9
.Nsum_adler32_last:
    // Reread the block that ends the data, keeping only its new bytes. At
    // least 16 bytes precede the end here.
    cbz x3, .Nsum_adler32_done
    add x8, x8, #144
    ldr q30, [x8, x3]
    add x2, x2, x3
    ldur q29, [x2, #-16]
    and v29.16b, v29.16b, v30.16b
.Nsum_adler32_block:
    madd x5, x3, x4, x5
    movi v0.2d, #0
    movi v1.2d, #0
    udot v0.4s, v29.16b, v24.16b
    udot v1.4s, v29.16b, v23.16b
    addv s0, v0.4s
    addv s1, v1.4s
    fmov w7, s0
    fmov w9, s1
    add x4, x4, x7
    add x5, x5, x9
.Nsum_adler32_done:
    udiv x7, x4, x17
    msub x4, x7, x17, x4
    udiv x7, x5, x17
    msub x5, x7, x17, x5
    orr x0, x4, x5, lsl #16
    ret
.Nsum_adler32_bytes:
    // Fewer than 16 bytes. Two loads that may overlap cover them. Shift the
    // first one so that the bytes end a block with zeros before them.
    cbz x3, .Nsum_adler32_done
    adrp x8, .Nsum_weights
    add x8, x8, :lo12:.Nsum_weights
    ldp q23, q24, [x8, #112]
    add x10, x2, x3
    neg w7, w3, lsl #3              // unused bits of a word
    tbz x3, #3, 1f
    ldr x6, [x2]
    ldur x9, [x10, #-8]
    lsl x6, x6, x7
    cmp x3, #8                      // then both loads are the same
    csel x6, xzr, x6, eq
    b 4f
1:  tbz x3, #2, 2f
    ldr w6, [x2]
    ldur w9, [x10, #-4]
    lsl w6, w6, w7
    cmp x3, #4
    csel x6, xzr, x6, eq
    lsl x9, x9, #32
    b 3f
2:  ldrb w6, [x2]
    lsr x9, x3, #1
    ldrb w9, [x2, x9]
    ldurb w10, [x10, #-1]
    lsl x6, x6, x7
    lsl x9, x9, #48
    lsl x10, x10, #56
    cmp x3, #3
    csel x9, x9, xzr, eq
    orr x9, x9, x10
3:  orr x9, x9, x6
    mov x6, #0
4:  fmov d29, x6
    mov v29.d[1], x9
    b .Nsum_adler32_block
