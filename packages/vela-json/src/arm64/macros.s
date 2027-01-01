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
    .byte 16, 17, 18, 19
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
// inside is the running parity of quote, before any carry. Leave the bytes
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
    pmull v17.1q, v16.1d, v29.1d
    fmov \quote, d16
    mov \space, v16.d[1]
    fmov \special, d6
    mov \scalar, v6.d[1]
    fmov \inside, d17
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
