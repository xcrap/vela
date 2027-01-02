// macros
// Definitions shared by the JSON kernels on Apple Silicon. Including this
// file emits nothing.
//
// Decimal numbers. Each kernel file emits the table once, in .rodata, 16-byte
// aligned and under a label of its own. It loads the table's address in
// ordinary code, then the constants, before the first number. In stream.s:
//
//     .section .rodata
//     .p2align 4
//     .Njson_stream_powers:
//         njson_float_table
//
//     with x9 = address of .Njson_stream_powers and x8 chosen for 10^8:
//         njson_float_constants x9, x8
//         njson_float x10, x9, x8, .Njson_stream_unusual

// The binary64 powers 10^0 to 10^22, which are all exact. sign is 0, or
// 1 << 63 for the negated powers.
.macro njson_float_powers sign
    .quad \sign + 0x3ff0000000000000, \sign + 0x4024000000000000, \sign + 0x4059000000000000
    .quad \sign + 0x408f400000000000, \sign + 0x40c3880000000000, \sign + 0x40f86a0000000000
    .quad \sign + 0x412e848000000000, \sign + 0x416312d000000000, \sign + 0x4197d78400000000
    .quad \sign + 0x41cdcd6500000000, \sign + 0x4202a05f20000000, \sign + 0x42374876e8000000
    .quad \sign + 0x426d1a94a2000000, \sign + 0x42a2309ce5400000, \sign + 0x42d6bcc41e900000
    .quad \sign + 0x430c6bf526340000, \sign + 0x4341c37937e08000, \sign + 0x4376345785d8a000
    .quad \sign + 0x43abc16d674ec800, \sign + 0x43e158e460913d00, \sign + 0x4415af1d78b58c40
    .quad \sign + 0x444b1ae4d6e2ef50, \sign + 0x4480f0cf064dd592
.endm

// Byte offsets: 0 bit weights, 16, 32 and 48 digit multipliers, 64 the
// powers of ten, 256 the signed bytes -32 to 19. number_test.py checks the
// contents.
.macro njson_float_table
    .byte 1, 2, 4, 8, 16, 32, 64, 128, 1, 2, 4, 8, 16, 32, 64, 128
    .hword 2561, 2561, 2561, 2561, 2561, 2561, 2561, 2561
    .word 6553601, 6553601, 6553601, 6553601
    .word 10000, 10000, 10000, 10000
    njson_float_powers 0
    .quad 0
    .byte -32, -31, -30, -29, -28, -27, -26, -25, -24, -23, -22, -21, -20, -19, -18, -17
    .byte -16, -15, -14, -13, -12, -11, -10, -9, -8, -7, -6, -5, -4, -3, -2, -1
    .byte 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    .byte 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31
.endm

// table = address of an njson_float_table, scale8 = register for 10^8. Set
// v16 to v21, which njson_float reads and never changes.
.macro njson_float_constants table, scale8
    movi v16.16b, #48
    movi v17.16b, #9
    ldp q18, q19, [\table]
    ldp q20, q21, [\table, #32]
    mov \scale8, #0xe100
    movk \scale8, #0x5f5, lsl #16
.endm

// Divide the integer n < 10^19 by 10^places, rounding to nearest even.
// n and places are 64-bit registers, places at most 21, temp a scratch
// one. The result is d0. d3 is the quotient before correction. Change
// temp, d0 to d3.
//
// x = round(n) and y = n - x are exact in binary64, as is the power p.
// q = round(x / p) leaves an exact remainder r = x - q * p, and r + y is
// exact as well because it is a short multiple of the last bit of q * p.
// So n / p = q + (r + y) / p with an error far below the distance of any
// n / p from a midpoint it does not hit, which is at least 1 / 5^places
// quarters of a unit. A true midpoint has an exact correction. The final
// addition then rounds once, also where the spacing changes.
.macro njson_float_divide n, places, table, temp
    ucvtf d0, \n
    add \temp, \table, \places, lsl #3
    ldr d2, [\temp, #64]
    fcvtzu \temp, d0
    sub \temp, \n, \temp
    scvtf d1, \temp
    fdiv d3, d0, d2
    fmsub d0, d3, d2, d0
    fadd d0, d0, d1
    fdiv d0, d0, d2
    fadd d0, d3, d0
.endm

// Find the first two bytes at or after at that are no digits, looking at 32
// bytes. x14 = digits before the first, x13 = digits between them. Without
// a second byte the two add up to more than 19. Leave the digit values in
// v1:v0. Change x11, x13, x14, v0 to v3.
.macro njson_float_ends at
    ldp q0, q1, [\at]
    sub v0.16b, v0.16b, v16.16b
    sub v1.16b, v1.16b, v16.16b
    cmhi v2.16b, v0.16b, v17.16b
    cmhi v3.16b, v1.16b, v17.16b
    and v2.16b, v2.16b, v18.16b
    and v3.16b, v3.16b, v18.16b
    addp v2.16b, v2.16b, v3.16b
    addp v2.16b, v2.16b, v2.16b
    addp v2.16b, v2.16b, v2.16b
    fmov w11, s2
    rbit w11, w11
    clz w14, w11
    lsl w11, w11, w14
    lsl w11, w11, #1
    clz w13, w11
.endm

// Join the x12 digits that njson_float_ends found into x11, skipping the
// byte after the first x14. x12 is at most 19, and x14 = x12 for an integer.
// Change x11, x14, x15, v3 to v7.
.macro njson_float_join table, scale8
    // Right-align the digits in v6:v5 and close the gap of the point.
    // Negative indexes select zero.
    dup v4.16b, w14
    add x15, \table, x12
    ldr q5, [x15, #272]
    ldr d6, [x15, #264]
    cmge v7.16b, v5.16b, v4.16b
    cmge v3.8b, v6.8b, v4.8b
    sub v5.16b, v5.16b, v7.16b
    sub v6.8b, v6.8b, v3.8b
    tbl v5.16b, {v0.16b, v1.16b}, v5.16b
    tbl v6.8b, {v0.16b, v1.16b}, v6.8b
    njson_float_group v5
    njson_float_group v6
    uzp1 v7.4s, v5.4s, v5.4s
    uzp2 v5.4s, v5.4s, v5.4s
    mla v5.2s, v7.2s, v21.2s
    umov w11, v6.s[1]
    fmov x15, d5
    mov w14, w15
    lsr x15, x15, #32
    madd x11, x11, \scale8, x14
    madd x11, x11, \scale8, x15
.endm

// Turn 16 digit values into four numbers below 10^4, first digit first.
.macro njson_float_group v
    mul \v\().8h, \v\().8h, v19.8h
    ushr \v\().8h, \v\().8h, #8
    mul \v\().4s, \v\().4s, v20.4s
    ushr \v\().4s, \v\().4s, #16
.endm

// Read an unsigned decimal with a fraction and no exponent, such as
// 65.613616999999977, without a data-dependent branch.
//
// at      = address of the first digit, after any sign. The caller must
//           have checked that 32 bytes are readable there.
// table   = address of an njson_float_table. scale8 = 10^8. Both are kept.
// other   = label for anything else: no '.', an exponent, more than 19
//           digits, a leading zero or a malformed number. Registers at,
//           table, scale8 and v16 to v21 are intact there.
//
// Results: d0 = correctly rounded magnitude, x12 = bytes consumed,
// x11 = coefficient, x13 = fractional digits, d3 = uncorrected quotient.
// The byte after the number is not checked beyond excluding 'e' and 'E'.
// Apply the sign and check the delimiter in the caller. x12 depends only
// on finding the two ends, not on the conversion.
// Change x11 to x15, v0 to v7 and the flags. None of them may be at,
// table or scale8.
.macro njson_float at, table, scale8, other
    njson_float_ends \at
    // At most 19 digits keeps the byte loads below inside the 32 bytes.
    add w12, w14, w13
    cmp w12, #19
    b.hi \other
    cbz w14, \other
    cbz w13, \other
    ldrb w15, [\at, x14]
    cmp w15, #46
    b.ne \other
    ldrb w15, [\at]
    cmp w15, #48
    ccmp w14, #1, #4, eq
    b.ne \other
    add x15, \at, x12
    ldrb w15, [x15, #1]
    orr w15, w15, #32
    cmp w15, #101
    b.eq \other
    njson_float_join \table, \scale8
    add x12, x12, #1
    njson_float_divide x11, x13, \table, x14
.endm

// Any other number of up to 19 significant digits: with an exponent, with
// many zeros behind the point or with more than 16 digits and no point. This
// needs a third table of 800 bytes, in .rodata, 8-byte aligned and under a
// label of the kernel's own.
//
// 10^q = 10^(16k) * 10^b with 0 <= b < 16. The first 42 rows hold 5^(16k) for
// 16k = -352 to 304, truncated to 128 bits with the top bit set, high word
// first. At 672 follow 5^0 to 5^15, shifted to the top of 64 bits. Powers of
// two only change the exponent. number_test.py compares every word with
// Python integers.
.macro njson_float_scale_table
    .quad 0xcd42a11346f34f7d, 0x0092757bf2623727 // -352
    .quad 0xe3e27a444d8d98b7, 0xfd1b1b2308169b25 // -336
    .quad 0xfd00b897478238d0, 0x8920b098955522b4 // -320
    .quad 0x8c71dcd9ba0b4925, 0x9ff0c08b7f1d0b14 // -304
    .quad 0x9becce62836ac577, 0x4ee367f9430aec32 // -288
    .quad 0xad1c8eab5ee43b66, 0xda3243650005eecf // -272
    .quad 0xc0314325637a1939, 0xfa911155fefb5308 // -256
    .quad 0xd5605fcdcf32e1d6, 0xfb1e4a9a90880a64 // -240
    .quad 0xece53cec4a314ebd, 0xa4f8bf5635246428 // -224
    .quad 0x8380dea93da4bc60, 0x4247cb9e59f71e6d // -208
    .quad 0x91ff83775423cc06, 0x7b6306a34627ddcf // -192
    .quad 0xa21727db38cb002f, 0xb8ada00e5a506a7c // -176
    .quad 0xb3f4e093db73a093, 0x59ed216765690f56 // -160
    .quad 0xc7caba6e7c5382c8, 0xfe64a52ee96b8fc0 // -144
    .quad 0xddd0467c64bce4a0, 0xac7cb3f6d05ddbde // -128
    .quad 0xf64335bcf065d37d, 0x4d4617b5ff4a16d5 // -112
    .quad 0x88b402f7fd75539b, 0x11dbcb0218ebb414 // -96
    .quad 0x97c560ba6b0919a5, 0xdccd879fc967d41a // -80
    .quad 0xa87fea27a539e9a5, 0x3f2398d747b36224 // -64
    .quad 0xbb127c53b17ec159, 0x5560c018580d5d52 // -48
    .quad 0xcfb11ead453994ba, 0x67de18eda5814af2 // -32
    .quad 0xe69594bec44de15b, 0x4c2ebe687989a9b3 // -16
    .quad 0x8000000000000000, 0x0000000000000000 // 0
    .quad 0x8e1bc9bf04000000, 0x0000000000000000 // 16
    .quad 0x9dc5ada82b70b59d, 0xf020000000000000 // 32
    .quad 0xaf298d050e4395d6, 0x9670b12b7f410000 // 48
    .quad 0xc2781f49ffcfa6d5, 0x3cbf6b71c76b25fb // 64
    .quad 0xd7e77a8f87daf7fb, 0xdc33745ec97be906 // 80
    .quad 0xefb3ab16c59b14a2, 0xc5cfe94ef3ea101e // 96
    .quad 0x850fadc09923329e, 0x03e2cf6bc604ddb0 // 112
    .quad 0x93ba47c980e98cdf, 0xc66f336c36b10137 // 128
    .quad 0xa402b9c5a8d3a6e7, 0x5f16206c9c6209a6 // 144
    .quad 0xb616a12b7fe617aa, 0x577b986b314d6009 // 160
    .quad 0xca28a291859bbf93, 0x7d7b8f7503cfdcfe // 176
    .quad 0xe070f78d3927556a, 0x85bbe253f47b1417 // 192
    .quad 0xf92e0c3537826145, 0xa7709a56ccdf8a82 // 208
    .quad 0x8a5296ffe33cc92f, 0x82bd6b70d99aaa6f // 224
    .quad 0x9991a6f3d6bf1765, 0xacca6da1e0a8ef29 // 240
    .quad 0xaa7eebfb9df9de8d, 0xddbb901b98feeab7 // 256
    .quad 0xbd49d14aa79dbc82, 0x4b2d8644d8a74e18 // 272
    .quad 0xd226fc195c6a2f8c, 0x73832eec6fff3111 // 288
    .quad 0xe950df20247c83fd, 0x47c6b82ef32a2069 // 304
    .quad 0x8000000000000000, 0xa000000000000000, 0xc800000000000000, 0xfa00000000000000
    .quad 0x9c40000000000000, 0xc350000000000000, 0xf424000000000000, 0x9896800000000000
    .quad 0xbebc200000000000, 0xee6b280000000000, 0x9502f90000000000, 0xba43b74000000000
    .quad 0xe8d4a51000000000, 0x9184e72a00000000, 0xb5e620f480000000, 0xe35fa931a0000000
.endm

// Read an optional exponent at the offset x12 from `at`, of up to four
// digits. 11 bytes have to be readable there. Return it in x14 and move x12
// past it. Change x15 to x17.
.macro njson_float_exponent at, other
    // Read an exponent of 0 where none is written. x14 = eight bytes after
    // the 'e', x16 = 8 for a sign, x17 = bytes of 'e' and sign.
    add x16, \at, x12
    ldrb w15, [x16]
    ldur x14, [x16, #1]
    orr w15, w15, #32
    mov w17, #48
    cmp w15, #101
    csel x14, x14, x17, eq
    cset x17, eq
    and w15, w14, #0xff
    sub w15, w15, #43
    cmp w15, #0
    ccmp w15, #2, #4, ne
    cset x16, eq
    add x12, x12, x17
    add x12, x12, x16
    lsl x16, x16, #3
    lsr x14, x14, x16
    // x16 = 8 * digits. One to four are accepted.
    eor x14, x14, #0x3030303030303030
    mov x16, #0x0606060606060606
    add x16, x14, x16
    orr x16, x16, x14
    and x16, x16, #0xf0f0f0f0f0f0f0f0
    rbit x16, x16
    clz x16, x16
    and x16, x16, #0x38
    neg x15, x16
    lsl x14, x14, x15
    sub x15, x16, #8
    cmp x15, #24
    b.hi \other
    // Without an 'e' the digit read was not in the text.
    cmp x17, #0
    lsr x16, x16, #3
    csel x16, x16, xzr, ne
    lsr x14, x14, #32
    mov w15, #2561
    mul w14, w14, w15
    // Bytes 1 and 3 hold the first and the last two digits.
    ubfx w15, w14, #8, #8
    mov w17, #100
    lsr w14, w14, #24
    madd w14, w15, w17, w14
    // The sign is the byte in front of the digits.
    add x15, \at, x12
    ldurb w15, [x15, #-1]
    add x12, x12, x16
    cmp w15, #45
    cneg x14, x14, eq
.endm

// Read an unsigned JSON number at a cursor.
//
// at      = address of the first digit, after any sign. 40 bytes have to be
//           readable there.
// table   = address of an njson_float_table, scale8 = 10^8 and scales =
//           address of an njson_float_scale_table. v16 to v21 come from
//           njson_float_constants.
// careful = label for a result close to the middle of two values.
// other   = label for what this cannot decide: malformed numbers, more than
//           19 significant or 30 written digits, more than four digits in
//           the exponent, zero by underflow and infinity.
//
// The caller supplies the labels and this frame:
//     njson_float_any at, table, scale8, scales, careful, other
// finish:
//     njson_float_any_finish edge
// done:
//     ...
// careful:
//     njson_float_any_careful scales, other
//     b finish
// edge:
//     njson_float_any_edge other
//     b done
//
// Result after the finish: d0 = correctly rounded magnitude, x12 = bytes
// consumed. The byte after the number is not checked. Change x11 to x17, v0
// to v7 and the flags, so none of the arguments may be among them. They and
// v16 to v21 are intact at every label.
//
// With the coefficient w and both powers scaled to fill 64 bits, two high
// products give H with H <= w * 10^q < H + 3, up to a power of two. H has at
// most two leading zeros. So a 53-bit result is certain unless its remaining
// 11 bits lie in the 12 steps up to the middle.
.macro njson_float_any at, table, scale8, scales, careful, other
    njson_float_ends \at
    ldrb w15, [\at, x14]
    ldrb w17, [\at]
    // x13 = digits after the point, x16 = 1 for a point. It needs digits.
    cmp w15, #46
    csel w13, w13, wzr, eq
    cset x16, eq
    ccmp w13, #0, #0, eq
    b.eq \other
    // One digit before the point at least, and only one after a zero.
    cbz w14, \other
    cmp w17, #48
    ccmp w14, #1, #4, eq
    b.ne \other
    add w12, w14, w13
    cmp w12, #30
    b.hi \other
    // Right-align all digits in v6:v5 and close the gap of the point, as
    // njson_float_join does.
    dup v4.16b, w14
    add x15, \table, x12
    ldr q5, [x15, #272]
    ldr q6, [x15, #256]
    add x12, x12, x16
    cmge v7.16b, v5.16b, v4.16b
    cmge v3.16b, v6.16b, v4.16b
    sub v5.16b, v5.16b, v7.16b
    sub v6.16b, v6.16b, v3.16b
    tbl v5.16b, {v0.16b, v1.16b}, v5.16b
    tbl v6.16b, {v0.16b, v1.16b}, v6.16b
    njson_float_group v5
    njson_float_group v6
    uzp1 v7.4s, v5.4s, v6.4s
    uzp2 v5.4s, v5.4s, v6.4s
    mla v5.4s, v7.4s, v21.4s
    // v5 = numbers below 10^8: digits 1 to 8 and 9 to 16 of the last 16, then
    // the 16 in front of them. All but three of those have to be zero.
    umov x11, v5.d[1]
    ror x11, x11, #32
    cmp x11, #1000
    b.hs \other
    fmov x15, d5
    mov w14, w15
    lsr x15, x15, #32
    madd x11, x11, \scale8, x14
    madd x11, x11, \scale8, x15
    njson_float_exponent \at, \other
    sub x13, x14, x13
    // The coefficient is x11, the power of ten x13. Without a power d3 is
    // the result. Otherwise scale.
    ucvtf d3, x11
    add x15, x13, #352
    cmp x15, #672
    b.hs \other
    clz x14, x11
    lsl x11, x11, x14
    ubfiz x16, x15, #3, #4
    and x15, x15, #0x3f0
    add x16, \scales, x16
    ldr x16, [x16, #672]
    ldr x15, [\scales, x15]
    umulh x16, x11, x16
    umulh x15, x16, x15
    clz x16, x15
    lsl x15, x15, x16
    and x16, x15, #0x7ff
    sub x16, x16, #0x3f5
    cmp x16, #12
    ccmp x13, #0, #4, lo
    b.ne \careful
.endm

// Round x15 and add the exponent. 1741651 / 2^19 is close enough to the
// binary logarithm of ten for every power in the table. The result has one
// more binary digit than both factors if it starts lower than the coefficient.
// edge = label for results below the smallest normal double and for the last
// binade below infinity, as rounding could leave it.
.macro njson_float_any_finish edge
    mov x17, x13
    sub x16, x11, #16
    cmp x15, x16
    mov w16, #0x9353
    movk w16, #0x1a, lsl #16
    add w13, w13, #848
    mul w13, w13, w16
    lsr w13, w13, #19
    cinc w13, w13, lo
    sub w13, w13, w14
    sub w13, w13, #1732
    lsr x14, x15, #10
    add x14, x14, #1
    lsr x14, x14, #1
    cmp w13, #2045
    b.hs \edge
    add x14, x14, x13, lsl #52
    cmp x11, #0
    csel x14, x14, xzr, ne
    fmov d0, x14
    cmp x17, #0
    fcsel d0, d3, d0, eq
.endm

// Continue from the edge label with x11 and x13 to x15 intact. w13 = exponent
// field less one. In the last binade x14 is rounded already, and only infinity
// is left out. Below zero w13 tells how many more places to drop, up to half of
// the smallest double, and the field stays empty. A carry out of the largest
// subnormal number gives the smallest normal one. The value lies less than 12
// units above x15, so both ends have to round alike. It is no exact middle,
// as that would take a power of five beyond 19 digits. Change x13 to x16, v0
// and the flags.
.macro njson_float_any_edge other
    cbz x11, \other
    cmp w13, #2045
    b.gt \other
    b.ne .Njson_any_below\@
    add x15, x14, x13, lsl #52
    lsr x16, x15, #52
    cmp x16, #2047
    b.eq \other
    fmov d0, x15
    b .Njson_any_rounded\@
.Njson_any_below\@:
    neg w14, w13
    cmp w14, #53
    b.hi \other
    add w14, w14, #10
    add x16, x15, #12
    lsr x15, x15, x14
    lsr x16, x16, x14
    add x15, x15, #1
    add x16, x16, #1
    lsr x15, x15, #1
    cmp x15, x16, lsr #1
    b.ne \other
    fmov d0, x15
.Njson_any_rounded\@:
.endm

// x11 * 5^x13 in x16 and x15, up to a power of two, with all 64 bits of x11 in
// use. The exact value is less than four units above it, and the top bit is
// among the first three. x17 holds bits below it. Change x12 to x14.
.macro njson_float_product scales
    add x15, x13, #352
    ubfiz x16, x15, #3, #4
    and x15, x15, #0x3f0
    add x16, \scales, x16
    add x15, \scales, x15
    ldr x16, [x16, #672]
    ldp x12, x13, [x15]
    mul x14, x11, x16
    umulh x16, x11, x16
    mul x17, x14, x12
    umulh x14, x14, x12
    umulh x13, x16, x13
    mul x15, x16, x12
    umulh x16, x16, x12
    adds x15, x15, x14
    cinc x16, x16, hs
    adds x15, x15, x13
    cinc x16, x16, hs
.endm

// Repeat the product with 128-bit factors. The exact value is less than four
// units above the sum, 16 once it is normalized. Any dropped bit sets the
// lowest one, so a sum right on the middle is exact as long as the power is,
// from 10^0 to 10^31. That tie goes to the even neighbour. If the middle lies
// in the range otherwise, give up except for small negative powers. Change x11
// to x17, v0 to v2.
.macro njson_float_any_careful scales, other
    fmov d0, x12
    fmov d1, x13
    fmov d2, x14
    njson_float_product \scales
    cmp x17, #0
    cset x12, ne
    orr x15, x15, x12
    clz x17, x16
    lsl x16, x16, x17
    lsr x14, x15, #1
    eor x13, x17, #63
    lsr x14, x14, x13
    orr x16, x16, x14
    lsl x15, x15, x17
    // x17 = 1 for a tie. Step below the middle if the last bit is even.
    fmov x13, d1
    and x14, x16, #0x7ff
    sub x14, x14, #0x400
    orr x14, x14, x15
    cmp x13, #31
    ccmp x14, #0, #0, ls
    cset x17, eq
    orr x15, x15, x17
    lsr x14, x16, #11
    bic x14, x17, x14
    sub x16, x16, x14
    adds x15, x15, #15
    cinc x14, x16, hs
    and x14, x14, #0x7ff
    lsr x15, x15, #4
    cmp x14, #0x400
    ccmp x15, #0, #0, eq
    b.ne .Njson_any_sure\@
    // From 10^-27 to 10^-1 the product is cut off, but the value is that
    // middle all the same. In whole numbers it compares the coefficient, below
    // 2^64, or a power of two times it, with up to 54 bits times 5^27. Unless
    // equal they differ by one, which is more than 2^-117 of the value. Less
    // than 2^-122 is open here. Take the even neighbour.
    add x14, x13, #27
    cmp x14, #27
    b.hs \other
    orr x16, x16, #0x7ff
    sub x16, x16, #0x400
    ubfx x14, x16, #11, #1
    add x16, x16, x14
.Njson_any_sure\@:
    mov x15, x16
    fmov x12, d0
    fmov x14, d2
.endm

// Two decimals at once, for a reader that knows where both end. This needs
// a second table, again in .rodata, 16-byte aligned and under a label of the
// kernel's own. Byte offsets: 0 the powers of ten, 256 the negated powers,
// 512 masks and 640 indexes. The 32 bytes at 528 + n keep the last n bytes of
// a 32-byte window. The 32 indexes at 640 + 32 * n close the gap of a point
// that has n bytes after it. Bytes up to the point move one to the right. A
// point with nothing after it stays and fails as a digit.
.macro njson_float_pair_table
    njson_float_powers 0
    .zero 72
    njson_float_powers 0x8000000000000000
    .zero 72
    .quad 0, 0, 0, 0, 0, 0
    .quad -1, -1, -1, -1, -1, -1, -1, -1, -1, -1
.irp after, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
.irp at, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    .byte (\at - (((\at + \after - 32) >> 63) & 1) + (((\after - 1) >> 63) & 1)) & 255
.endr
.endr
.endm

// Convert two numbers such as -65.613616999999977 or 42, each a sign, up to
// 19 digits and an optional point inside them. Up to three more zeros may
// come first, as in 0.00065613616999999977. With 22 digits in all there are
// at most 21 behind the point, as many as the division allows.
//
// start0, end0, start1, end1 = addresses of the first byte and of the byte
//           after the last one. A start after its end is refused, like any range
//           over 24 bytes, before anything is read. Otherwise both ends must lie
//           at least 32 bytes after the start of the text, because the macro
//           reads the 32 bytes before each end. It reads nothing at or
//           after an end unless the number is empty or a lone sign. Then it
//           reads the one byte at the end.
// pairs   = address of an njson_float_pair_table. scale8 = 10^8.
// other   = label for anything else in either number: any byte that cannot
//           be part of it, an exponent, a zero before another whole digit,
//           a missing digit, more digits, or no byte at all.
//
// Result: both correctly rounded values with their signs in v0.2d, the first
// number in lane 0. The caller checks what stands at the ends. All arguments
// and v16 to v21, set by njson_float_constants, are intact in both cases.
// Change x11 to x17, v0 to v7 and the flags. None of them may be an argument.
.macro njson_float_pair start0, end0, start1, end1, pairs, scale8, other
    sub x12, \end0, \start0
    sub x13, \end1, \start1
    cmp x12, #24
    ccmp x13, #24, #2, ls
    b.hi \other
    // One bit per point, the last byte of a window on top.
    ldp q0, q1, [\end0, #-32]
    ldp q2, q3, [\end1, #-32]
    movi v4.16b, #46
    cmeq v5.16b, v0.16b, v4.16b
    cmeq v6.16b, v1.16b, v4.16b
    cmeq v7.16b, v2.16b, v4.16b
    cmeq v4.16b, v3.16b, v4.16b
    and v5.16b, v5.16b, v18.16b
    and v6.16b, v6.16b, v18.16b
    and v7.16b, v7.16b, v18.16b
    and v4.16b, v4.16b, v18.16b
    addp v5.16b, v5.16b, v6.16b
    addp v7.16b, v7.16b, v4.16b
    addp v5.16b, v5.16b, v7.16b
    addp v5.16b, v5.16b, v5.16b
    fmov x11, d5
    clz w14, w11
    njson_float_pair_side \start0, x12, x17, 0, 1, 4, 5, 6, 7, \pairs, \scale8, \other
    clz x14, x11
    njson_float_pair_side \start1, x13, x11, 2, 3, 0, 1, 2, 3, \pairs, \scale8, \other
    // v4 takes the up to three digits in front of the last 16 of both.
    zip2 v4.2d, v4.2d, v0.2d
    zip2 v6.2d, v6.2d, v2.2d
    sub v4.16b, v4.16b, v16.16b
    sub v5.16b, v5.16b, v16.16b
    sub v1.16b, v1.16b, v16.16b
    and v4.16b, v4.16b, v6.16b
    and v5.16b, v5.16b, v7.16b
    and v1.16b, v1.16b, v3.16b
    // No byte may exceed 9, and only zeros may stand in front of the last 19.
    movi v0.2d, #0x000000ffffffffff
    cmtst v0.16b, v4.16b, v0.16b
    umax v0.16b, v0.16b, v4.16b
    umax v2.16b, v5.16b, v1.16b
    umax v0.16b, v0.16b, v2.16b
    umaxv b0, v0.16b
    fmov w14, s0
    cmp w14, #9
    b.hi \other
    njson_float_group v4
    njson_float_group v5
    njson_float_group v1
    uzp1 v0.4s, v5.4s, v1.4s
    uzp2 v2.4s, v5.4s, v1.4s
    mla v2.4s, v0.4s, v21.4s
    fmov x12, d2
    umov x13, v2.d[1]
    umov w14, v4.s[1]
    umov w15, v4.s[3]
    mov w16, w12
    madd x14, x14, \scale8, x16
    mov w16, w13
    madd x15, x15, \scale8, x16
    lsr x12, x12, #32
    lsr x13, x13, #32
    madd x12, x14, \scale8, x12
    madd x13, x15, \scale8, x13
    // njson_float_divide for two. A negated power gives the sign, also of
    // zero.
    fmov d0, x12
    mov v0.d[1], x13
    ldr d1, [x17]
    ld1 {v1.d}[1], [x11]
    ucvtf v2.2d, v0.2d
    fcvtzu v3.2d, v2.2d
    sub v3.2d, v0.2d, v3.2d
    scvtf v3.2d, v3.2d
    fdiv v4.2d, v2.2d, v1.2d
    fmls v2.2d, v4.2d, v1.2d
    fadd v2.2d, v2.2d, v3.2d
    fdiv v2.2d, v2.2d, v1.2d
    fadd v0.2d, v4.2d, v2.2d
.endm

// One side of njson_float_pair. length = bytes in the number, x14 = bytes
// after the last point of the window vhi:vlo, which lies outside the number
// if x14 >= length. Leave the bytes without the point in outhi and outlo, the
// mask of the digits in keephi and keeplo, which may be the window, and the
// address of the signed power of ten in power. Change length, x14 to x16.
.macro njson_float_pair_side start, length, power, hi, lo, outhi, outlo, keephi, keeplo, pairs, scale8, other
    ldrb w15, [\start]
    cmp w15, #45
    cset w16, eq
    ldrb w15, [\start, x16]
    // power = digits after the point, x14 = where to close the gap, if any,
    // and length = all digits.
    cmp x14, \length
    csel \power, x14, xzr, lo
    csel x14, x14, \length, lo
    sbc \length, \length, x16
    add x14, \pairs, x14, lsl #5
    ldp q\outhi, q\outlo, [x14, #640]
    // Digits before the point minus one: 0 after a zero, never negative.
    sub x14, \length, \power
    sub x14, x14, #1
    add x16, \pairs, x16, lsl #8
    add \power, x16, \power, lsl #3
    cmp w15, #48
    csel x15, xzr, \scale8, eq
    cmp x14, x15
    ccmp \length, #22, #2, ls
    b.hi \other
    add x14, \pairs, \length
    tbl v\outhi\().16b, {v\hi\().16b, v\lo\().16b}, v\outhi\().16b
    tbl v\outlo\().16b, {v\hi\().16b, v\lo\().16b}, v\outlo\().16b
    ldp q\keephi, q\keeplo, [x14, #528]
.endm


// ==== Integers ====
//
// A digit XOR '0' is 0 to 9. Every byte that may follow a number (space,
// tab, LF, CR, comma, brackets, '.', 'e' and 'E') leaves a bit in the
// high nibble, so one AND finds the end of a run. Only ':' to '?' look
// like digits of 10 to 15. Their check stays off the cursor's path.
//
// All macro arguments are register NUMBERS, for example
//   njson_integer 1, 2, 3, 4, 13, 14, 15, .Njson_my_more, .Njson_my_other
//
// njson_integer cur, val, n, t, k6, m1, m2, more, other
//   In:  cur = address of a digit with at least 8 readable bytes.
//        k6, m1, m2 = constants from njson_integer_setup, never changed.
//   Out: val = value, n = number of digits, 1 to 7, cur = address of the
//        first byte after them.
//   Branches to more with cur unchanged if all 8 bytes look like digits,
//   and to other for a leading zero or a byte from ':' to '?'.
//   Changes cur, val, n, t and the flags, no vector registers. On an M4
//   the new cursor is ready about 11 cycles after the old one.
//
// njson_integer_more cur, val, n, t, u, v, k6, m1, m2, other
//   The continuation at more, usually placed out of line. Needs 20
//   readable bytes at cur. Accepts 8 to 19 digits, which always fit in 64
//   bits, with the same outputs. Goes to other for 20 or more digits.
//   Changes cur, val, n, t, u, v and the flags.
//
// njson_integer_bytes cur, end, val, n, t, other
//   One byte at a time for the last bytes of a document. Needs no
//   readable bytes and never loads at or past the address end. Same
//   outputs for 1 to 19 digits. Goes to other if there is no digit.
//
// At other, x(cur) - x(n) is the address where the number starts. Continue
// with the exact reader, which also rejects malformed numbers.
//
// njson_integer_stop c, t, other
//   The byte at the new cursor is no digit but may be anything else. Load
//   it into c and dispatch on it. '.', 'e', 'E' or any other byte that
//   cannot follow an integer must go to the exact reader with the start.
//   This macro does only that test. It lets ',', ']', '}' and whitespace
//   through, and also some bytes that no JSON text may have there.
//
// All macros use the local labels 6 to 9. Pass named labels.
//
// Any result converts to binary64 with one correctly rounded UCVTF. For a
// minus sign before the digits set bit 63 afterwards, so -0 stays -0.
.macro njson_integer_setup k6, m1, m2
    mov x\k6, #0x0606060606060606
    mov x\m1, #100
    movk x\m1, #0x4240, lsl #32
    movk x\m1, #0xf, lsl #48
    mov x\m2, #1
    movk x\m2, #10000, lsl #32
.endm

// Eight digits, one per byte in memory order, to their value. A shorter
// run has zero bytes before it. Join pairs, then weight the four pairs
// with m1 = 100 + 2^32 * 10^6 and m2 = 1 + 2^32 * 10^4. The sum lands in
// the high word.
.macro njson_digits8 val, t, m1, m2
    add x\t, x\val, x\val, lsl #2
    lsr x\val, x\val, #8
    add x\val, x\val, x\t, lsl #1
    and x\t, x\val, #0x000000ff000000ff
    lsr x\val, x\val, #16
    mul x\t, x\t, x\m1
    and x\val, x\val, #0x000000ff000000ff
    madd x\val, x\val, x\m2, x\t
    lsr x\val, x\val, #32
.endm

// Sixteen digits in two words, the first eight in val, to their value.
.macro njson_pair val, u, t, m1, m2
    njson_digits8 \val, \t, \m1, \m2
    njson_digits8 \u, \t, \m1, \m2
    mov w\t, #0xe100
    movk w\t, #0x5f5, lsl #16
    madd x\val, x\val, x\t, x\u
.endm

.macro njson_integer cur, val, n, t, k6, m1, m2, more, other
    ldr x\val, [x\cur]
    eor x\val, x\val, #0x3030303030303030
    ands x\t, x\val, #0xf0f0f0f0f0f0f0f0
    b.eq \more
    rbit x\t, x\t
    clz x\t, x\t
    lsr x\n, x\t, #3
    add x\cur, x\cur, x\n
    // Reject a leading zero, unless it is the only digit.
    and x\t, x\val, #0xff
    cmp x\n, #1
    ccmp x\t, #0, #0, ne
    // Drop the bytes after the run, then check its low nibbles. A failed
    // comparison above makes this one fail as well.
    neg x\t, x\n, lsl #3
    lsl x\val, x\val, x\t
    add x\t, x\val, x\k6
    and x\t, x\t, #0xf0f0f0f0f0f0f0f0
    ccmp x\t, #0, #0, ne
    b.ne \other
    njson_digits8 \val, \t, \m1, \m2
.endm

.macro njson_integer_more cur, val, n, t, u, v, k6, m1, m2, other
    ldp x\val, x\u, [x\cur]
    eor x\val, x\val, #0x3030303030303030
    eor x\u, x\u, #0x3030303030303030
    mov x\n, #0
    tst x\val, #0xff
    b.eq \other
    add x\v, x\val, x\k6
    ands x\t, x\u, #0xf0f0f0f0f0f0f0f0
    b.eq 7f
    // 8 to 15 digits. Shift by 0 to 7 bytes in two steps, because one
    // shift by 64 would change nothing.
    rbit x\t, x\t
    clz x\t, x\t
    lsr x\n, x\t, #3
    eor x\t, x\n, #7
    lsl x\t, x\t, #3
    lsl x\u, x\u, x\t
    lsl x\u, x\u, #8
    add x\t, x\u, x\k6
    orr x\v, x\v, x\t
    // Move the run to the end of the two words, with zeros before it.
    lsl x\t, x\n, #3
    lsr x\t, x\val, x\t
    orr x\u, x\u, x\t
    eor x\t, x\n, #7
    lsl x\t, x\t, #3
    lsl x\val, x\val, x\t
    lsl x\val, x\val, #8
    add x\n, x\n, #8
    add x\cur, x\cur, x\n
    njson_pair \val, \u, \t, \m1, \m2
    b 9f
7:
    // 16 digits and up to three more.
    add x\t, x\u, x\k6
    orr x\v, x\v, x\t
    njson_pair \val, \u, \t, \m1, \m2
    add x\cur, x\cur, #16
    mov x\n, #16
8:
    ldrb w\t, [x\cur]
    sub w\t, w\t, #48
    cmp w\t, #9
    b.hi 9f
    add x\cur, x\cur, #1
    add x\n, x\n, #1
    cmp x\n, #20
    b.eq \other
    add x\val, x\val, x\val, lsl #2
    add x\val, x\t, x\val, lsl #1
    b 8b
9:
    tst x\v, #0xf0f0f0f0f0f0f0f0
    b.ne \other
.endm

.macro njson_integer_bytes cur, end, val, n, t, other
    mov x\val, #0
    mov x\n, #0
8:
    cmp x\cur, x\end
    b.hs 9f
    ldrb w\t, [x\cur]
    sub w\t, w\t, #48
    cmp w\t, #9
    b.hi 9f
    // A second digit after zero, or a twentieth digit.
    cmp x\n, #0
    ccmp x\val, #0, #0, ne
    ccmp x\n, #19, #4, ne
    b.eq \other
    add x\val, x\val, x\val, lsl #2
    add x\val, x\t, x\val, lsl #1
    add x\cur, x\cur, #1
    add x\n, x\n, #1
    b 8b
9:
    cbz x\n, \other
.endm

.macro njson_integer_stop c, t, other
    orr w\t, w\c, #32
    sub w\t, w\t, #46
    cmp w\t, #78
    b.ls \other
.endm

// njson_digit_run cur, end, t, u, k76
//   Advance cur over digits to ANY other byte, ':' to '?' included, or to
//   the address end. Needs cur <= end and no readable bytes. Changes cur,
//   t, u and the flags. k76 comes from njson_k76 and holds 0x76 in each
//   byte. Adding that sets the high bit for 10 and above. A carry leaves
//   only from such a byte, so the first mark is always exact.
.macro njson_digit_run cur, end, t, u, k76
    sub x\t, x\end, x\cur
    cmp x\t, #8
    b.lo 8f
7:
    ldr x\t, [x\cur]
    eor x\t, x\t, #0x3030303030303030
    add x\u, x\t, x\k76
    orr x\t, x\t, x\u
    ands x\t, x\t, #0x8080808080808080
    b.ne 6f
    add x\cur, x\cur, #8
    sub x\t, x\end, x\cur
    cmp x\t, #8
    b.hs 7b
8:
    cmp x\cur, x\end
    b.hs 9f
    ldrb w\t, [x\cur]
    sub w\t, w\t, #48
    cmp w\t, #9
    b.hi 9f
    add x\cur, x\cur, #1
    b 8b
6:
    rbit x\t, x\t
    clz x\t, x\t
    add x\cur, x\cur, x\t, lsr #3
9:
.endm

.macro njson_k76 k
    mov w\k, #0x7676
    movk w\k, #0x7676, lsl #16
    orr x\k, x\k, x\k, lsl #32
.endm
// ==== End of integers ====


// ==== Tokens ====
//
// Finding tokens for the stream kernel.
//
// A direct scan waits for a vector-to-register trip, about 17 cycles, before
// it knows where the next token starts. njson_window removes that chain. It
// classifies 64 bytes at a time and writes the offset of each token to a small
// array that the state machine reads. Use it for objects, whitespace and
// strings of any length. For dense numbers the two designs are close once
// conversion is included, so choose with the real number kernel.
//
// Offsets are written for each of { } [ ] : , outside strings, both quotes of
// a string, the backslash of each escape in a string, and the first byte of a
// run of scalar bytes. A scalar byte is one that a number, true, false or null
// can contain. Any other byte outside a string that is not whitespace also
// gets an offset, so nothing between two offsets goes unseen except whitespace
// and the rest of a scalar run. The reader has to check that:
//   - each offset holds the byte its grammar expects there
//   - a number or literal ends at the next offset or at a whitespace byte
//   - each backslash starts a valid escape
//   - bad is zero, or a string held a control byte

// The 32 bytes njson_block_setup reads. Expand it in read-only data.
// The two lookups use byte >> 3 and byte & 15. Their sum has these fields:
//   bit 8  quote: row 4, column 2
//   bit 6  whitespace: rows 1 and 4, columns 0, 9, a and d
//   bit 4  control byte or backslash: rows 0 to 3 add 2, row 11 and column c 1
//   bit 2  scalar byte: a sum of at least 4 in the low bits
.macro njson_block_table
    .byte 16, 48, 16, 16, 160, 2, 3, 2, 3, 0, 0, 8, 3, 3, 3, 0
    .byte 34, 2, 130, 2, 2, 2, 2, 2, 2, 34, 33, 2, 9, 34, 2, 2
.endm

// Constants in v24 to v30. table holds the address of njson_block_table.
.macro njson_block_setup table
    ldp q24, q25, [\table]
    movi v26.16b, #15
    movi v27.16b, #0xaa
    movi v28.16b, #0xcc
    movi v29.2d, #0xffffffffffffffff
    movi v30.16b, #92
.endm

// Classify the 64 bytes at addr. Bit i of each result describes byte i.
// inside is the running parity of quote, before any carry. It can be left
// out if the quotes need a correction first. Leave the bytes
// deinterleaved in v0 to v3. Change v0 to v7 and v16 to v19.
.macro njson_block_classify addr, quote, space, special, scalar, inside
    ld4 {v0.16b, v1.16b, v2.16b, v3.16b}, [\addr]
    ushr v4.16b, v0.16b, #3
    ushr v5.16b, v1.16b, #3
    ushr v6.16b, v2.16b, #3
    ushr v7.16b, v3.16b, #3
    and v16.16b, v0.16b, v26.16b
    and v17.16b, v1.16b, v26.16b
    and v18.16b, v2.16b, v26.16b
    and v19.16b, v3.16b, v26.16b
    tbl v4.16b, {v24.16b}, v4.16b
    tbl v5.16b, {v24.16b}, v5.16b
    tbl v6.16b, {v24.16b}, v6.16b
    tbl v7.16b, {v24.16b}, v7.16b
    tbl v16.16b, {v25.16b}, v16.16b
    tbl v17.16b, {v25.16b}, v17.16b
    tbl v18.16b, {v25.16b}, v18.16b
    tbl v19.16b, {v25.16b}, v19.16b
    // Halving moves the fields to bits 7, 5, 3 and 1 and keeps the carry.
    uhadd v4.16b, v4.16b, v16.16b
    uhadd v5.16b, v5.16b, v17.16b
    uhadd v6.16b, v6.16b, v18.16b
    uhadd v7.16b, v7.16b, v19.16b
    // Transpose four bytes of four classes into four nibbles.
    ushr v4.16b, v4.16b, #1
    ushr v6.16b, v6.16b, #1
    bit v4.16b, v5.16b, v27.16b
    bit v6.16b, v7.16b, v27.16b
    ushr v5.16b, v4.16b, #2
    shl v7.16b, v6.16b, #2
    bit v5.16b, v6.16b, v28.16b
    bit v4.16b, v7.16b, v28.16b
    // Join the nibbles of neighbouring bytes, two masks to a register.
    uzp1 v6.16b, v5.16b, v4.16b
    uzp2 v7.16b, v5.16b, v4.16b
    mov v16.16b, v7.16b
    sri v16.16b, v6.16b, #4
    sli v6.16b, v7.16b, #4
    .ifnb \inside
    pmull v17.1q, v16.1d, v29.1d
    .endif
    fmov \quote, d16
    mov \space, v16.d[1]
    fmov \special, d6
    mov \scalar, v6.d[1]
    .ifnb \inside
    fmov \inside, d17
    .endif
.endm

// Take the two lowest positions from bits, which is bit reversed, and store
// them as offsets from base. top holds 1 << 63. All names are register numbers.
.macro njson_block_pair out, bits, base, t0, t1, top, slot
    clz x\t0, x\bits
    lsr x\t1, x\top, x\t0
    bic x\bits, x\bits, x\t1
    add w\t0, w\base, w\t0
    clz x\t1, x\bits
    lsr x15, x\top, x\t1
    bic x\bits, x\bits, x15
    add w\t1, w\base, w\t1
    stp w\t0, w\t1, [\out, #\slot]
.endm

// Classify whole blocks from offset pos until pos reaches stop or length, and
// append token offsets at out. Use it once in a kernel, out of line, because
// it is large. Requirements and effects:
//   text     address of the document, unchanged
//   pos      x register number. Start at any token boundary outside a string
//            with the three carries zero, or continue with them unchanged.
//            On return pos is at least stop, or equals length.
//   stop     x register, at most length
//   length   x register, from 64 to 2^32 - 1. Send other sizes to the portable
//            body. Every load stays inside the document.
//   out      x register, room for (stop - pos) + 128 words
//   string, escape, scalar   x registers that carry state between calls.
//            string is nonzero when the next byte is inside a string, so a
//            nonzero value at length means an unterminated string. escape is
//            not meaningful once pos equals length.
//   bad      x register, set nonzero by a control byte in a string
// Needs njson_block_setup. Changes x9 to x17, v0 to v7, v16 to v19 and flags.
.macro njson_window text, pos, stop, length, out, string, escape, scalar, bad
    cmp x\pos, \stop
    b.hs .Njson_window_done\@
    sub x15, \length, x\pos
    cmp x15, #64
    b.lo .Njson_window_tail\@
// The common path takes one branch, back to here. More would shorten the
// history that predicts the token count of each block.
.Njson_window_block\@:
    add x15, \text, x\pos
    njson_block_classify x15, x9, x10, x11, x12, x13
    mov x17, #0
.Njson_window_masks\@:
    eor x13, x13, \string
    and x14, x11, x13
    orr x14, x14, \escape
    cbnz x14, .Njson_window_special\@
.Njson_window_tokens\@:
    asr \string, x13, #63
    extr x14, x12, \scalar, #63
    orr x10, x10, x12
    bic x14, x12, x14
    mov \scalar, x12
    orn x14, x14, x10
    bic x14, x14, x13
    orr x14, x14, x9
    cbz x14, .Njson_window_advance\@
    // Store six offsets and keep only as many as there are tokens.
    fmov d4, x14
    cnt v4.8b, v4.8b
    addv b4, v4.8b
    rbit x14, x14
    mov x11, #0x8000000000000000
    fmov w12, s4
    njson_block_pair \out, 14, \pos, 9, 10, 11, 0
    njson_block_pair \out, 14, \pos, 9, 10, 11, 8
    njson_block_pair \out, 14, \pos, 9, 10, 11, 16
    cmp w12, #6
    b.hi .Njson_window_more\@
.Njson_window_stored\@:
    add \out, \out, x12, lsl #2
.Njson_window_advance\@:
    add x\pos, x\pos, #64
    sub x\pos, x\pos, x17
    cmp x\pos, \stop
    b.hs .Njson_window_done\@
    sub x15, \length, x\pos
    cmp x15, #64
    b.hs .Njson_window_block\@

// Fewer than 64 bytes remain. Classify the last 64 of the document and shift
// out those already seen. Treat the space past the end as whitespace.
.Njson_window_tail\@:
    mov x17, #64
    sub x17, x17, x15
    add x15, \text, \length
    sub x15, x15, #64
    njson_block_classify x15, x9, x10, x11, x12, x13
    lsr x9, x9, x17
    lsr x10, x10, x17
    lsr x11, x11, x17
    lsr x12, x12, x17
    mov x14, #-1
    lsr x14, x14, x17
    orn x10, x10, x14
    fmov d17, x9
    pmull v17.1q, v17.1d, v29.1d
    fmov x13, d17
    b .Njson_window_masks\@

.Njson_window_more\@:
    njson_block_pair \out, 14, \pos, 9, 10, 11, 24
    njson_block_pair \out, 14, \pos, 9, 10, 11, 32
    njson_block_pair \out, 14, \pos, 9, 10, 11, 40
    cmp w12, #12
    b.ls .Njson_window_stored\@
    add x16, \out, #48
.Njson_window_rest\@:
    clz x9, x14
    lsr x10, x11, x9
    add w9, w\pos, w9
    str w9, [x16], #4
    bics x14, x14, x10
    b.ne .Njson_window_rest\@
    b .Njson_window_stored\@

// The block holds a backslash or a control byte in a string, or its first
// byte is escaped. Find escaped bytes by letting a subtraction carry through
// each run of backslashes, then take escaped quotes out of the parity.
.Njson_window_special\@:
    cmeq v0.16b, v0.16b, v30.16b
    cmeq v1.16b, v1.16b, v30.16b
    cmeq v2.16b, v2.16b, v30.16b
    cmeq v3.16b, v3.16b, v30.16b
    sri v1.16b, v0.16b, #1
    sri v3.16b, v2.16b, #1
    sri v3.16b, v1.16b, #2
    sri v3.16b, v3.16b, #4
    shrn v3.8b, v3.8h, #4
    fmov x14, d3
    lsr x14, x14, x17
    bic x11, x11, x14
    bic x13, x14, \escape
    mov x15, #0xaaaaaaaaaaaaaaaa
    orr x16, x15, x13, lsl #1
    sub x16, x16, x13
    eor x16, x16, x15
    orr x15, x14, \escape
    eor x15, x15, x16
    and x14, x14, x16
    lsr \escape, x14, #63
    bic x9, x9, x15
    fmov d17, x9
    pmull v17.1q, v17.1d, v29.1d
    fmov x13, d17
    eor x13, x13, \string
    and x11, x11, x13
    orr \bad, \bad, x11
    and x14, x14, x13
    orr x9, x9, x14
    b .Njson_window_tokens\@
.Njson_window_done\@:
.endm
// ==== End of tokens ====


// ==== Sparse tokens ====
//
// The masks of stream.s and value.s, which read the byte after a string,
// number or literal themselves. Such a byte gets no offset, so compact text needs far fewer
// of them. Each macro continues from njson_block_classify with its results
// in x9 quotes, x10 spaces, x11 special bytes, x12 scalar bytes and
// x13 string bytes, the last already corrected by the carry in x6.
// njson_sparse_escapes sets x13 itself.
// x6, x7 and x8 carry state from block to block: all ones inside a string,
// 1 if the first byte is escaped, and the bytes that end a value.

// The bytes that need an offset, in x10. Change x12, x14 and x15.
.macro njson_sparse_tokens
    asr x6, x13, #63
    bic x12, x12, x13           // bytes of numbers and literals
    bic x14, x9, x13            // closing quotes
    orr x14, x14, x12
    extr x15, x14, x8, #63      // directly after a value
    mov x8, x14
    orr x10, x10, x13
    orr x10, x10, x15
    orn x10, x9, x10
.endm

// Correct x9 and set x13 for a block that may hold backslashes or whose first
// byte is escaped (x7). Harmless for any other block. A subtraction carries
// through each run of backslashes. Every other byte of a run starts an escape,
// and so the byte after an odd run is escaped. Take escaped quotes out of x9
// and add the starts of escapes and the control bytes inside strings. x5 holds
// 0xaaaa... Collect in any, if given, whether there was a backslash or control
// byte. Change x11, x14 to x16 and v17.
//
// The class table has one bit for backslashes and control bytes. Those that
// are space are known, and the others count as backslashes here. No text with
// one of them is valid, and it is the first thing that a walker finds wrong:
// either it has an offset, or the walker reads it after the backslash or the
// value in front of it. What it hides comes later. So a walker has to check
// each byte that it takes for a backslash and the byte behind it.
.macro njson_sparse_escapes any
    bic x14, x11, x10           // backslashes, and control bytes but space
    and x11, x11, x10           // control bytes that are space
    .ifnb \any
    orr \any, \any, x14
    .endif
    bic x13, x14, x7
    orr x16, x5, x13, lsl #1
    sub x16, x16, x13
    eor x16, x16, x5
    orr x15, x14, x7
    eor x15, x15, x16           // escaped bytes
    and x14, x14, x16           // starts of escapes
    lsr x7, x14, #63
    bic x9, x9, x15
    fmov d17, x9
    pmull v17.1q, v17.1d, v29.1d
    fmov x13, d17
    eor x13, x13, x6
    orr x14, x14, x11
    and x14, x14, x13
    // These bits lie inside strings, where x9 has no closing quote.
    orr x9, x9, x14
.endm
// ==== End of sparse tokens ====
