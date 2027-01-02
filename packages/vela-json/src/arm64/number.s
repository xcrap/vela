// ---------------------------------------------------------------------
// Integers. The macros njson_* are in macros.s.
//
// x0 = string with its length at [x0, #-8], x1 = start. Return the offset
// after one JSON number, or 0 if there is none. Anything may follow it,
// so "01" ends after its zero. Change only x0 to x8 and the flags.
//
// hook user_9600_json_numberEnd .Njson_numberEnd
// hook user_9600_json_portableDigits .Njson_portableDigits
// hook user_9600_json_portableFixed .Njson_portableFixed
// hook user_9600_json_portableBinary .Njson_portableBinary
// hook user_9600_json_portableNumberRows .Njson_portableNumberRows
// hook user_9600_json_portableNumber .Njson_portableNumber
.p2align 4
.Njson_numberEnd:
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .Njson_number_bad
    add x3, x0, x1
    add x4, x0, x2
    njson_k76 7
    ldrb w5, [x3]
    cmp w5, #45
    b.ne .Njson_number_first
    add x3, x3, #1
    cmp x3, x4
    b.hs .Njson_number_bad
    ldrb w5, [x3]
.Njson_number_first:
    sub w5, w5, #48
    cmp w5, #9
    b.hi .Njson_number_bad
    add x3, x3, #1
    cbz w5, .Njson_number_point
    njson_digit_run 3, 4, 5, 6, 7
.Njson_number_point:
    cmp x3, x4
    b.hs .Njson_number_done
    ldrb w5, [x3]
    cmp w5, #46
    b.ne .Njson_number_exponent
    add x3, x3, #1
    mov x8, x3
    njson_digit_run 3, 4, 5, 6, 7
    cmp x3, x8
    b.eq .Njson_number_bad
    cmp x3, x4
    b.hs .Njson_number_done
    ldrb w5, [x3]
.Njson_number_exponent:
    orr w5, w5, #32
    cmp w5, #101
    b.ne .Njson_number_done
    add x3, x3, #1
    cmp x3, x4
    b.hs .Njson_number_bad
    ldrb w5, [x3]
    // '+' is 43 and '-' is 45.
    sub w5, w5, #43
    tst w5, #0xfffffffd
    cinc x3, x3, eq
    mov x8, x3
    njson_digit_run 3, 4, 5, 6, 7
    cmp x3, x8
    b.eq .Njson_number_bad
.Njson_number_done:
    sub x0, x3, x0
    ret
.Njson_number_bad:
    mov x0, #0
    ret

// x0 = string, x1 = start, x2 = seed. Append every consecutive digit to
// the seed modulo 2^64. Return the value in x0 and the offset of the
// first other byte in x1. Change only x0 to x15 and the flags.
.p2align 4
.Njson_portableDigits:
    ldur x3, [x0, #-8]
    cmp x1, x3
    b.hs .Njson_number_digits_none
    add x4, x0, x1
    add x5, x0, x3
    sub x6, x5, x4
    cmp x6, #8
    b.lo .Njson_number_digits_bytes
    njson_k76 7
    njson_integer_setup 13, 14, 15
.Njson_number_digits_word:
    ldr x8, [x4]
    eor x8, x8, #0x3030303030303030
    add x9, x8, x7
    orr x9, x9, x8
    ands x9, x9, #0x8080808080808080
    b.eq .Njson_number_digits_eight
    rbit x9, x9
    clz x9, x9
    lsr x10, x9, #3
    cbz x10, .Njson_number_digits_done
    add x4, x4, x10
    neg x9, x10, lsl #3
    lsl x8, x8, x9
    njson_digits8 8, 9, 14, 15
    adrp x9, .Njson_number_powers
    add x9, x9, :lo12:.Njson_number_powers
    ldr x9, [x9, x10, lsl #3]
    madd x2, x2, x9, x8
.Njson_number_digits_done:
    sub x1, x4, x0
    mov x0, x2
    ret
.Njson_number_digits_eight:
    njson_digits8 8, 9, 14, 15
    mov w9, #0xe100
    movk w9, #0x5f5, lsl #16
    madd x2, x2, x9, x8
    add x4, x4, #8
    sub x6, x5, x4
    cmp x6, #8
    b.hs .Njson_number_digits_word
.Njson_number_digits_bytes:
    cmp x4, x5
    b.hs .Njson_number_digits_done
    ldrb w8, [x4]
    sub w8, w8, #48
    cmp w8, #9
    b.hi .Njson_number_digits_done
    add x2, x2, x2, lsl #2
    add x2, x8, x2, lsl #1
    add x4, x4, #1
    b .Njson_number_digits_bytes
.Njson_number_digits_none:
    mov x0, x2
    ret

// x0 = string, x1 = start. Read an unsigned number without an exponent
// and with at most 19 digits. Return its digits as an integer in x0. The
// low byte of x1 counts the decimal places, the rest the bytes read. A
// zero x1 (and x0) leaves the number to the exact reader. Change only x0
// to x15 and the flags.
.p2align 4
.Njson_portableFixed:
    ldur x3, [x0, #-8]
    cmp x1, x3
    b.hs .Njson_number_fixed_zero
    add x4, x0, x1
    add x5, x0, x3
    // The longest accepted form has 20 bytes and one after it. The words
    // below reach at most 7 + 1 + 16 bytes from the start.
    sub x6, x5, x4
    cmp x6, #24
    b.lo .Njson_number_fixed_bytes
    mov x6, x4
    njson_integer_setup 13, 14, 15
    ldrb w7, [x4]
    sub w7, w7, #48
    cmp w7, #9
    b.hi .Njson_number_fixed_zero
    njson_integer 4, 0, 1, 2, 13, 14, 15, .Njson_number_fixed_more, .Njson_number_fixed_again
    ldrb w7, [x4]
    cmp w7, #46
    b.ne .Njson_number_fixed_whole
    // x8 and x9 = 16 bytes after the point, x10 = digits among them.
    ldur x8, [x4, #1]
    ldur x9, [x4, #9]
    eor x8, x8, #0x3030303030303030
    eor x9, x9, #0x3030303030303030
    ands x2, x8, #0xf0f0f0f0f0f0f0f0
    b.eq .Njson_number_fixed_long
    rbit x2, x2
    clz x2, x2
    lsr x10, x2, #3
    cbz x10, .Njson_number_fixed_again
    neg x2, x10, lsl #3
    lsl x8, x8, x2
    add x11, x8, x13
    njson_digits8 8, 2, 14, 15
    adrp x2, .Njson_number_powers
    add x2, x2, :lo12:.Njson_number_powers
    ldr x2, [x2, x10, lsl #3]
    madd x0, x0, x2, x8
    b .Njson_number_fixed_places
.Njson_number_fixed_long:
    ands x2, x9, #0xf0f0f0f0f0f0f0f0
    b.eq .Njson_number_fixed_again
    add x11, x8, x13
    rbit x2, x2
    clz x2, x2
    lsr x10, x2, #3
    eor x2, x10, #7
    lsl x2, x2, #3
    lsl x9, x9, x2
    lsl x9, x9, #8
    add x2, x9, x13
    orr x11, x11, x2
    njson_digits8 8, 2, 14, 15
    njson_digits8 9, 2, 14, 15
    mov w2, #0xe100
    movk w2, #0x5f5, lsl #16
    madd x0, x0, x2, x8
    adrp x2, .Njson_number_powers
    add x2, x2, :lo12:.Njson_number_powers
    ldr x2, [x2, x10, lsl #3]
    madd x0, x0, x2, x9
    add x10, x10, #8
.Njson_number_fixed_places:
    tst x11, #0xf0f0f0f0f0f0f0f0
    b.ne .Njson_number_fixed_again
    // x1 still holds the number of digits before the point.
    add x2, x1, x10
    cmp x2, #19
    b.hi .Njson_number_fixed_zero
    add x4, x4, x10
    ldrb w7, [x4, #1]!
.Njson_number_fixed_end:
    orr w7, w7, #32
    cmp w7, #101
    b.eq .Njson_number_fixed_zero
    sub x4, x4, x6
    orr x1, x10, x4, lsl #8
    ret
.Njson_number_fixed_whole:
    mov x10, #0
    b .Njson_number_fixed_end
.Njson_number_fixed_more:
    njson_integer_more 4, 0, 1, 2, 8, 9, 13, 14, 15, .Njson_number_fixed_again
    ldrb w7, [x4]
    cmp w7, #46
    b.ne .Njson_number_fixed_whole

// Start over one byte at a time, for a number near the end, for long
// runs of digits, and for a number followed by ':' to '?'.
.Njson_number_fixed_again:
    mov x4, x6
.Njson_number_fixed_bytes:
    mov x6, x4
    mov x0, #0
    ldrb w7, [x4]
    sub w7, w7, #48
    cmp w7, #9
    b.hi .Njson_number_fixed_zero
    add x8, x4, #19
.Njson_number_fixed_digit:
    add x0, x0, x0, lsl #2
    add x0, x7, x0, lsl #1
    add x4, x4, #1
    cmp x4, x5
    b.hs .Njson_number_fixed_integer
    ldrb w7, [x4]
    sub w7, w7, #48
    cmp w7, #9
    b.hi .Njson_number_fixed_point
    cbz x0, .Njson_number_fixed_zero
    cmp x4, x8
    b.lo .Njson_number_fixed_digit
.Njson_number_fixed_zero:
    mov x0, #0
    mov x1, #0
    ret
.Njson_number_fixed_integer:
    sub x4, x4, x6
    lsl x1, x4, #8
    ret
.Njson_number_fixed_point:
    mov x10, #0
    add w7, w7, #48
    cmp w7, #46
    b.ne .Njson_number_fixed_end
    add x9, x4, #1
    add x8, x8, #1
.Njson_number_fixed_fraction:
    add x4, x4, #1
    cmp x4, x5
    b.hs .Njson_number_fixed_stop
    ldrb w7, [x4]
    sub w11, w7, #48
    cmp w11, #9
    b.hi .Njson_number_fixed_stop
    cmp x4, x8
    b.hs .Njson_number_fixed_zero
    add x0, x0, x0, lsl #2
    add x0, x11, x0, lsl #1
    b .Njson_number_fixed_fraction
.Njson_number_fixed_stop:
    subs x10, x4, x9
    b.eq .Njson_number_fixed_zero
    // At the end of the text w7 is the last digit or the point.
    b .Njson_number_fixed_end

.section .rodata
.p2align 3
.Njson_number_powers:
    .quad 1, 10, 100, 1000, 10000, 100000, 1000000, 10000000
.text

// Decimal numbers on Apple Silicon. macros.s explains the conversion.
//
// Both kernels accept exactly what the Vela functions in portable.vel do,
// so a caller sees the same numbers, offsets and row counts on any target.
.section .rodata
.p2align 4
.Njson_number_table:
    njson_float_table
.p2align 4
.Njson_number_pairs_table:
    njson_float_pair_table
.Njson_number_scales:
    njson_float_scale_table
// 2^53, the binary64 value 2^35 and 2^12.
.Njson_number_pairs_limits:
    .quad 0x20000000000000, 0x20000000000000
    .quad 0x4220000000000000, 0x4220000000000000
    .quad 4096, 4096
.text
.p2align 4

// One bit for each byte of four vectors of all ones or zeros.
.macro number_mask out, a, b, c, d
    and v\a\().16b, v\a\().16b, v18.16b
    and v\b\().16b, v\b\().16b, v18.16b
    and v\c\().16b, v\c\().16b, v18.16b
    and v\d\().16b, v\d\().16b, v18.16b
    addp v\a\().16b, v\a\().16b, v\b\().16b
    addp v\c\().16b, v\c\().16b, v\d\().16b
    addp v\a\().16b, v\a\().16b, v\c\().16b
    addp v\a\().16b, v\a\().16b, v\a\().16b
    fmov \out, d\a
.endm

// The Vela functions leave a few quotients above 2^53 to the exact reader:
// those whose significand is the first or second of its binade and those
// of at least 2^53 / 2^places. Go to label for them and for n >= 2^63.
// Read x11 = n, x13 = places and d3 = first quotient. Change x14, x15.
.macro number_limits label
    tbnz x11, #63, \label
    fmov x14, d3
    add x15, x13, x14, lsr #52
    lsl x14, x14, #12
    sub x15, x15, #1075
    cmp x14, #1, lsl #12
    ccmp x15, #0, #0, hi
    mov x14, #0x20000000000000
    ccmp x11, x14, #0, gt
    b.hi \label
.endm

// fn portableBinary(s: string, start: u64) -> Scanned
// x0 = text with its length at [x0, #-8], x1 = start. Return the bits in
// x0 and the end in x1, or zeros to leave the number to the exact reader.
.Njson_portableBinary:
    ldur x3, [x0, #-8]
    cmp x1, x3
    b.hs .Njson_number_binary_body
    add x10, x0, x1
    add x3, x0, x3
    adrp x9, .Njson_number_table
    add x9, x9, :lo12:.Njson_number_table
    njson_float_constants x9, x8
    mov x17, x30
    bl .Njson_number_read
    mov x30, x17
    fmov x0, d0
    add x1, x1, x12
    cbz x12, .Njson_number_refuse
    ret
.Njson_number_refuse:
    mov x0, xzr
    mov x1, xzr
    ret
.Njson_number_binary_body:
    b .Njson_portableBinary_body

// Read one unsigned number at x10. x3 = end of the text, x8 and x9 as set
// by njson_float_constants. x10 may be at or past the end. Return the value
// in d0 and the number of bytes in x12, or x12 = 0 for anything that the
// Vela function refuses. Change x11 to x16, v0 to v7 and the flags.
.Njson_number_read:
    cmp x10, x3
    b.hs .Njson_number_none
    sub x11, x3, x10
    cmp x11, #32
    b.lo .Njson_number_short
    njson_float x10, x9, x8, .Njson_number_whole
    number_limits .Njson_number_none
    ret

// At least 32 bytes, but no plain decimal. Accept an integer here.
.Njson_number_whole:
    njson_float_ends x10
    sub w12, w14, #1
    cmp w12, #19
    b.hs .Njson_number_none
    ldrb w15, [x10, x14]
    cmp w15, #46
    b.eq .Njson_number_none
    orr w15, w15, #32
    cmp w15, #101
    b.eq .Njson_number_none
    ldrb w15, [x10]
    cmp w15, #48
    ccmp w14, #1, #4, eq
    b.ne .Njson_number_none
    mov w12, w14
    njson_float_join x9, x8
    tbnz x11, #63, .Njson_number_none
    ucvtf d0, x11
    ret
.Njson_number_none:
    mov x12, xzr
    ret

// The same grammar one byte at a time, for the last 31 bytes of a text.
// x11 = coefficient, x12 = cursor, x13 = place of the point or zero.
.Njson_number_short:
    ldrb w11, [x10]
    sub w11, w11, #48
    cmp w11, #9
    b.hi .Njson_number_none
    add x12, x10, #1
    mov x16, #10
.Njson_number_short_whole:
    cmp x12, x3
    b.hs .Njson_number_short_integer
    ldrb w15, [x12]
    sub w14, w15, #48
    cmp w14, #9
    b.hi .Njson_number_short_point
    cbz x11, .Njson_number_none
    sub x13, x12, x10
    cmp x13, #19
    b.hs .Njson_number_none
    madd x11, x11, x16, x14
    add x12, x12, #1
    b .Njson_number_short_whole
.Njson_number_short_point:
    cmp w15, #46
    b.ne .Njson_number_short_integer
    add x12, x12, #1
    mov x13, x12
.Njson_number_short_fraction:
    cmp x12, x3
    b.hs .Njson_number_short_decimal
    ldrb w15, [x12]
    sub w14, w15, #48
    cmp w14, #9
    b.hi .Njson_number_short_decimal
    sub x15, x12, x10
    cmp x15, #20
    b.hs .Njson_number_none
    madd x11, x11, x16, x14
    add x12, x12, #1
    b .Njson_number_short_fraction
.Njson_number_short_decimal:
    subs x13, x12, x13
    b.eq .Njson_number_none
    njson_float_divide x11, x13, x9, x14
    number_limits .Njson_number_none
    b .Njson_number_short_end
.Njson_number_short_integer:
    tbnz x11, #63, .Njson_number_none
    ucvtf d0, x11
.Njson_number_short_end:
    cmp x12, x3
    b.hs .Njson_number_short_done
    ldrb w15, [x12]
    orr w15, w15, #32
    cmp w15, #101
    b.eq .Njson_number_none
.Njson_number_short_done:
    sub x12, x12, x10
    ret

// out = four bits for each byte group of the 64 bytes in v0 to v3 that equal
// those of byte. One more pairwise addition yields a 64-bit mask with the
// first byte in bit 0. Change v4 to v7.
.macro number_bits out, byte
    cmeq v4.16b, v0.16b, \byte\().16b
    cmeq v5.16b, v1.16b, \byte\().16b
    cmeq v6.16b, v2.16b, \byte\().16b
    cmeq v7.16b, v3.16b, \byte\().16b
    and v4.16b, v4.16b, v18.16b
    and v5.16b, v5.16b, v18.16b
    and v6.16b, v6.16b, v18.16b
    and v7.16b, v7.16b, v18.16b
    addp v4.16b, v4.16b, v5.16b
    addp v6.16b, v6.16b, v7.16b
    addp \out\().16b, v4.16b, v6.16b
.endm

// Store the offset of the first set bit of x12, counted from the top, and
// clear it. Without a set bit store something harmless past the list.
.macro number_list at
    clz x14, x12
    add w11, w14, w23
    strh w11, [x22, #\at]
    lsr x14, x15, x14
    bic x12, x12, x14
.endm

// Measure the number whose offset is at x22 + slot and collect its digits.
// The bits before its end give both counts: x14 = bytes since the last
// delimiter, at most 31, and x15 = bytes since the last point, which lies
// in an earlier number if x15 >= x14. Then
//   x12 = digits after the point, x14 = all digits,
//   hi and lo = bytes ending at the number's end, without the point,
//   keephi and keeplo = which of them are digits of this number,
//   power = address of 10^x12, negated after a minus.
// Count in x17 a first byte that is no digit, a leading zero, no digit
// before the point and more than 19 digits. Change x11 to x16, v0 to v3.
.macro number_gather slot, hi, lo, keephi, keeplo, power
    ldrh w11, [x22, #\slot]
    lsr x12, x11, #3
    bic w13, w27, w11
    ldr x14, [x21, x12]
    ldr x15, [x23, x12]
    lsl x14, x14, x13
    lsl x15, x15, x13
    orr x14, x14, #0x100000000
    clz x14, x14
    clz x15, x15
    add x11, x20, x11
    sub x12, x11, x14
    ldrb w13, [x12]
    cmp w13, #45
    cset w16, eq
    ldrb w13, [x12, x16]
    cmp x15, x14
    csel x12, x15, xzr, lo
    csel x15, x15, x14, lo
    sbc x14, x14, x16
    add \power, x24, x16, lsl #8
    add \power, \power, x12, lsl #3
    ldp q0, q1, [x11, #-32]
    add x15, x24, x15, lsl #5
    ldp q2, q3, [x15, #640]
    add x16, x24, x14
    ldp q\keephi, q\keeplo, [x16, #528]
    tbl v\hi\().16b, {v0.16b, v1.16b}, v2.16b
    tbl v\lo\().16b, {v0.16b, v1.16b}, v3.16b
    // Whole digits minus one must be 0 after a zero, and not negative.
    sub x12, x14, x12
    sub x12, x12, #1
    cmp w13, #48
    csel x13, xzr, x8, eq
    cmp x12, x13
    ccmp x14, #19, #2, ls
    cinc x17, x17, hi
.endm

// fn portableNumber(s: string, start: u64) -> Scanned
// An unsigned number of any length and exponent, or zeros. This reads up to
// 63 bytes of digits with 80 bytes of text from the start, and goes to the Vela
// function with everything else. That is also where malformed text is refused,
// so nothing here decides on an error.
//
// w = the first 19 digits from the first nonzero one, as if zeros followed.
// If a later digit is not zero, the value lies strictly between w and w + 1
// times the same power of ten. 128 bits of both products have to round to the
// same double, so the digits left out cannot matter.
.Njson_portableNumber:
    ldur x3, [x0, #-8]
    cmp x1, x3
    b.hs .Njson_number_full
    sub x3, x3, x1
    cmp x3, #80
    b.lo .Njson_number_full
    mov x2, x1
    add x10, x0, x1
    adrp x9, .Njson_number_table
    add x9, x9, :lo12:.Njson_number_table
    njson_float_constants x9, x8
    ldp q0, q1, [x10]
    ldp q2, q3, [x10, #32]
    sub v0.16b, v0.16b, v16.16b
    sub v1.16b, v1.16b, v16.16b
    sub v2.16b, v2.16b, v16.16b
    sub v3.16b, v3.16b, v16.16b
    cmhi v4.16b, v0.16b, v17.16b
    cmhi v5.16b, v1.16b, v17.16b
    cmhi v6.16b, v2.16b, v17.16b
    cmhi v7.16b, v3.16b, v17.16b
    number_mask x12, 4, 5, 6, 7
    cmtst v4.16b, v0.16b, v0.16b
    cmtst v5.16b, v1.16b, v1.16b
    cmtst v6.16b, v2.16b, v2.16b
    cmtst v7.16b, v3.16b, v3.16b
    number_mask x13, 4, 5, 6, 7
    // x14 = digits before the first other byte, x12 = end of the digits.
    rbit x14, x12
    clz x14, x14
    sub x15, x12, #1
    and x12, x12, x15
    rbit x12, x12
    clz x12, x12
    ldrb w16, [x10, x14]
    cmp w16, #46
    csel x12, x12, x14, eq
    cmp x12, #63
    b.hi .Njson_number_full
    // One digit before the point, one after it, and none after a first zero.
    cbz x14, .Njson_number_full
    sub x15, x12, x14
    cmp x15, #1
    b.eq .Njson_number_full
    ldrb w16, [x10]
    cmp w16, #48
    ccmp x14, #1, #4, eq
    b.ne .Njson_number_full
    // x13 = the nonzero digits, x4 = place of the first one.
    mov x15, #1
    lsl x16, x15, x12
    sub x16, x16, #1
    lsl x15, x15, x14
    bic x16, x16, x15
    ands x13, x13, x16
    b.eq .Njson_number_full
    rbit x4, x13
    clz x4, x4
    cmp x4, #40
    b.hi .Njson_number_full
    // From there, w5 = digits before the point, 127 if it stands in front, and
    // w16 = all bytes. x6 = power of ten that turns w into the value.
    sub x6, x14, x4
    mov w15, #127
    cmp x4, x14
    csel w5, w6, w15, lo
    cinc x6, x6, hi
    sub x6, x6, #19
    sub w16, w12, w4
    // x7 = 1 if a digit after those of w is not zero.
    add x15, x4, #19
    cmp w5, #19
    cinc x15, x15, lo
    lsr x13, x13, x15
    cmp x13, #0
    cset x7, ne
    // Move the first three digits to the end of v5 and the others to v6.
    add x17, x10, x4
    ldp q0, q1, [x17]
    sub v0.16b, v0.16b, v16.16b
    sub v1.16b, v1.16b, v16.16b
    dup v2.16b, w5
    dup v3.16b, w16
    add x15, x9, #256
    ldur q5, [x15, #19]
    ldur q6, [x15, #35]
    cmge v4.16b, v5.16b, v2.16b
    cmge v7.16b, v6.16b, v2.16b
    sub v5.16b, v5.16b, v4.16b
    sub v6.16b, v6.16b, v7.16b
    cmgt v4.16b, v3.16b, v5.16b
    cmgt v7.16b, v3.16b, v6.16b
    tbl v5.16b, {v0.16b, v1.16b}, v5.16b
    tbl v6.16b, {v0.16b, v1.16b}, v6.16b
    and v5.16b, v5.16b, v4.16b
    and v6.16b, v6.16b, v7.16b
    njson_float_group v5
    njson_float_group v6
    uzp1 v7.4s, v5.4s, v6.4s
    uzp2 v5.4s, v5.4s, v6.4s
    mla v5.4s, v7.4s, v21.4s
    umov w11, v5.s[1]
    umov x17, v5.d[1]
    mov w15, w17
    lsr x17, x17, #32
    madd x11, x11, x8, x15
    madd x11, x11, x8, x17
    njson_float_exponent x10, .Njson_number_full
    add x13, x14, x6
    add x15, x13, #352
    cmp x15, #672
    b.hs .Njson_number_full
    add x1, x1, x12
    // The product, with its top bit in place.
    clz x5, x11
    lsl x11, x11, x5
    adrp x9, .Njson_number_scales
    add x9, x9, :lo12:.Njson_number_scales
    mov x6, x13
    njson_float_product x9
    clz x17, x16
    lsl x16, x16, x17
    lsr x14, x15, #1
    eor x17, x17, #63
    lsr x14, x14, x17
    orr x16, x16, x14
    eor x17, x17, #63
    lsl x15, x15, x17
    // w13 = exponent field less one, as in njson_float_any_finish.
    sub x14, x11, #16
    cmp x16, x14
    mov w14, #0x9353
    movk w14, #0x1a, lsl #16
    add w13, w6, #848
    mul w13, w13, w14
    lsr w13, w13, #19
    cinc w13, w13, lo
    sub w13, w13, w5
    sub w13, w13, #1732
    cmp w13, #2045
    b.gt .Njson_number_infinite
    // A negative field stands for more binary places below the smallest normal
    // value.
    neg w14, w13
    bic w14, w14, w14, asr #31
    bic w13, w13, w13, asr #31
    add w14, w14, #10
    // The value is at least x16:x15, and more if digits were left out. So only
    // then x16:x15 itself may be a middle. The product for w is less than 16
    // units above it, and the one for w + 1 less than x16:x15 >> (63 - x5)
    // more. Two units make up for the bits that the shift drops.
    cmp x7, #0
    csel x3, x16, xzr, ne
    eor x17, x5, #63
    lsr x4, x3, x17
    lsl x3, x3, x5
    lsl x3, x3, #1
    adds x3, x3, x15
    adcs x4, x4, x16
    cset x17, hs
    adds x3, x3, #18
    adcs x4, x4, xzr
    cinc x17, x17, hs
    // Half of the smallest value has 63 in w14. Anything below it is zero.
    // From a bound past the next power of two, take all ones, which round to
    // that power as well.
    cmp w14, #63
    b.hi .Njson_number_tiny
    cmp x17, #0
    csinv x4, x4, xzr, eq
    eor x7, x7, #1
    subs x15, x15, x7
    sbc x16, x16, xzr
    lsr x16, x16, x14
    lsr x4, x4, x14
    add x16, x16, #1
    add x4, x4, #1
    lsr x16, x16, #1
    cmp x16, x4, lsr #1
    b.ne .Njson_number_middle
    add x0, x16, x13, lsl #52
    ret
.Njson_number_tiny:
    cbnz x17, .Njson_number_again
    mov x0, xzr
    ret
.Njson_number_infinite:
    mov x0, #0x7ff0000000000000
    ret
// A middle lies within the bounds. x16 = the double below it, x13 = its field,
// x7 = 0 if digits were left out. Without them the value is that middle, from
// 10^-23 to 10^23: the coefficient is below 10^19 and a middle has 54 bits, so
// with 5^23 on either side they are equal or more than 2^-117 apart, and the
// bounds are closer than 2^-122. Take the even neighbour. With more digits and
// 10^-p, w or w + 1 is the middle if 5^p divides it, and the value lies above
// or below. Any other middle around them would need more than 54 bits.
.Njson_number_middle:
    add x17, x6, #23
    cmp x17, #46
    b.hi .Njson_number_again
    cbnz x7, .Njson_number_exact
    tbnz x6, #63, .Njson_number_divide
    b .Njson_number_again
.Njson_number_exact:
    eor x7, x7, #1
    and x17, x16, #1
    orr x17, x17, x7
    add x16, x16, x17
    add x0, x16, x13, lsl #52
    ret
.Njson_number_divide:
    neg x6, x6
    cmp x6, #15
    b.hi .Njson_number_again
    add x17, x9, x6, lsl #3
    ldr x17, [x17, #672]
    rbit x15, x17
    clz x15, x15
    lsr x17, x17, x15
    lsr x11, x11, x5
    udiv x15, x11, x17
    msub x11, x15, x17, x11
    cbz x11, .Njson_number_exact
    // With a remainder of 5^p - 1 the middle is w + 1, and the value is below.
    add x11, x11, #1
    cmp x11, x17
    b.ne .Njson_number_again
    add x0, x16, x13, lsl #52
    ret
.Njson_number_again:
    mov x1, x2
.Njson_number_full:
    b .Njson_portableNumber_body

// fn portableNumberRows(s: string, start: u64, mut values: u64[]) -> Scanned
// x0 = text, x1 = start, x2 = values with their length at [x2, #-8].
// Return the numbers in complete rows in x0 and the end of the last such
// row in x1, or zeros. values[0] counts the rows.
//
// Most of the work happens in spans of up to eight 64-byte blocks. One pass
// finds the delimiters of a span and checks the order of brackets, commas
// and points. It leaves the offset of each number's last byte in a list.
// The second pass converts two numbers at a time from that list, so neither
// the length of a number nor its conversion holds up the next one. Anything
// else, including both ends of the text, takes one number at a time below
// .Njson_number_rows_single.
//
// x1 = delimiter before the next number, x3 = end of the text, x4 = next
// slot, x5 = end of the slots, x6 = end of the last complete row or zero,
// x7 = its slot, x19 = start of the text that may use spans again.
//
// The frame holds x19 to x28, x30 and then:
//   88 span size in blocks    96 first slot of the span   104 numbers in it
//   112 delimiter bits        184 point bits              256 ']' bits
//   320 misplaced bytes       384 ends of numbers         448 offsets
// The first two have one word for the text before the span in front.
.Njson_portableNumberRows:
    ldur x3, [x0, #-8]
    ldur x5, [x2, #-8]
    cmp x1, x3
    b.hs .Njson_number_rows_body
    cmp x5, #2
    b.lo .Njson_number_rows_body
    add x3, x0, x3
    add x5, x2, x5, lsl #3
    add x1, x0, x1
    add x4, x2, #8
    mov x6, xzr
    mov x7, x4
    str xzr, [x2]
    ldrb w11, [x1]
    cmp w11, #91
    b.ne .Njson_number_rows_none
    // Leave quickly when a row does not start with a number.
    add x11, x1, #1
    cmp x11, x3
    b.hs .Njson_number_rows_none
    ldrb w11, [x11]
    sub w12, w11, #48
    cmp w11, #45
    ccmp w12, #9, #0, ne
    b.hi .Njson_number_rows_none
    sub sp, sp, #976
    stp x19, x20, [sp]
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x28, [sp, #64]
    mov x11, #2
    stp x30, x11, [sp, #80]
    add x19, x0, #32
    adrp x9, .Njson_number_table
    add x9, x9, :lo12:.Njson_number_table
    njson_float_constants x9, x8

.Njson_number_rows_next:
    add x11, x1, #1
    cmp x11, x19
    b.lo .Njson_number_rows_single
    // The conversion looks back 32 bytes and up to 2 bytes ahead.
    subs x12, x3, x11
    b.ls .Njson_number_rows_single
    cmp x12, #72
    b.lo .Njson_number_rows_single
    sub x13, x5, x4
    cmp x13, #16
    b.lo .Njson_number_rows_single
    // Blocks: the span size, what the text holds, and enough for the slots.
    ldr x28, [sp, #88]
    sub x12, x12, #8
    lsr x12, x12, #6
    lsr x13, x13, #4
    add x13, x13, #1
    lsl x14, x28, #1
    cmp x14, #8
    mov x15, #8
    csel x14, x14, x15, lo
    str x14, [sp, #88]
    cmp x28, x12
    csel x28, x28, x12, lo
    cmp x28, x13
    csel x28, x28, x13, lo

    // First pass. x20 = block, x21 = its words, x22 = list, x23 = offset of
    // the byte before the block. x24, x25, x26 = ']', delimiters and points
    // in the previous block, x27 = any misplaced byte. The span starts
    // after a delimiter.
    mov x20, x11
    add x19, x11, x28, lsl #6
    add x21, sp, #120
    add x22, sp, #448
    mov x23, #-1
    mov x24, xzr
    mov x25, #0x8000000000000000
    mov x26, xzr
    mov x27, xzr
    str x25, [sp, #112]
    str xzr, [sp, #184]
    movi v22.16b, #93
    movi v23.16b, #91
    movi v24.16b, #44
    movi v25.16b, #46
.Njson_number_index:
    ldp q0, q1, [x20], #32
    ldp q2, q3, [x20], #32
    number_bits v29, v22
    number_bits v30, v23
    number_bits v31, v24
    number_bits v4, v25
    addp v29.16b, v29.16b, v30.16b
    addp v31.16b, v31.16b, v4.16b
    fmov x10, d29
    umov x11, v29.d[1]
    fmov x12, d31
    umov x13, v31.d[1]
    // x10 = ']', x11 = '[', x12 = ',', x13 = '.', x14 = any delimiter.
    orr x14, x10, x11
    orr x14, x14, x12
    extr x15, x10, x24, #63
    extr x16, x10, x24, #62
    extr x17, x14, x25, #63
    extr x30, x13, x26, #63
    mov x24, x10
    mov x25, x14
    mov x26, x13
    // Two after a ']', and only there, comes a '['. Right after it comes a
    // ','. Every other ',' and every ']' ends a number, so no delimiter and
    // no point may come before it.
    eor x11, x11, x16
    bic x16, x15, x12
    bic x12, x12, x15
    orr x12, x12, x10
    orr x11, x11, x16
    orr x16, x17, x30
    and x16, x16, x12
    orr x11, x11, x16
    bic x12, x12, x17
    orr x27, x27, x11
    str x13, [x21, #72]
    str x10, [x21, #136]
    str x11, [x21, #200]
    str x12, [x21, #264]
    str x14, [x21], #8
    // List the offsets minus one, four at a time without a branch.
    fmov d4, x12
    cnt v4.8b, v4.8b
    addv b4, v4.8b
    fmov w16, s4
    rbit x12, x12
    mov x15, #0x8000000000000000
    number_list 0
    number_list 2
    number_list 4
    number_list 6
    cbnz x12, .Njson_number_index_more
.Njson_number_index_next:
    add x22, x22, x16, lsl #1
    add x23, x23, #64
    subs x28, x28, #1
    b.ne .Njson_number_index

    // x13 = numbers in the span, limited by the first misplaced byte and
    // by the slots. x16 = all numbers found.
    add x10, sp, #448
    sub x13, x22, x10
    lsr x13, x13, #1
    mov x16, x13
    cbnz x27, .Njson_number_misplaced
.Njson_number_limit:
    sub x12, x5, x4
    lsr x12, x12, #3
    cmp x13, x12
    csel x13, x13, x12, lo
    cmp x13, #2
    b.lo .Njson_number_rows_single
    cmp x13, x16
    b.ne .Njson_number_cut
.Njson_number_whole_span:
    stp x4, x13, [sp, #96]

    // Second pass. x20 = end of a number at offset zero, x21 and x23 = words
    // of delimiters and points, x22 = list, x24 = tables, x27 = 7,
    // x28 = pairs left, x17 = errors, v29 = largest digit, v30 = refusals.
    add x20, x1, #2
    add x21, sp, #113
    add x22, sp, #448
    add x23, sp, #185
    adrp x24, .Njson_number_pairs_table
    add x24, x24, :lo12:.Njson_number_pairs_table
    adrp x10, .Njson_number_pairs_limits
    add x10, x10, :lo12:.Njson_number_pairs_limits
    ldp q26, q27, [x10]
    ldr q28, [x10, #32]
    movi v29.16b, #0
    movi v30.16b, #0
    mov x27, #7
    lsr x28, x13, #1
    mov x17, xzr
.Njson_number_pairs:
    number_gather 0, 6, 7, 4, 5, x10
    number_gather 2, 24, 25, 22, 23, x30
    add x22, x22, #4
    // v6 takes the up to three digits in front of the last 16 of both.
    zip2 v6.2d, v6.2d, v24.2d
    zip2 v4.2d, v4.2d, v22.2d
    sub v6.16b, v6.16b, v16.16b
    sub v7.16b, v7.16b, v16.16b
    sub v25.16b, v25.16b, v16.16b
    and v6.16b, v6.16b, v4.16b
    and v7.16b, v7.16b, v5.16b
    and v25.16b, v25.16b, v23.16b
    umax v29.16b, v29.16b, v6.16b
    umax v4.16b, v7.16b, v25.16b
    umax v29.16b, v29.16b, v4.16b
    njson_float_group v6
    njson_float_group v7
    njson_float_group v25
    uzp1 v0.4s, v7.4s, v25.4s
    uzp2 v1.4s, v7.4s, v25.4s
    mla v1.4s, v0.4s, v21.4s
    fmov x11, d1
    umov x12, v1.d[1]
    umov w13, v6.s[1]
    umov w14, v6.s[3]
    mov w15, w11
    mov w16, w12
    madd x13, x13, x8, x15
    madd x14, x14, x8, x16
    lsr x11, x11, #32
    lsr x12, x12, #32
    madd x11, x13, x8, x11
    madd x12, x14, x8, x12
    fmov d0, x11
    mov v0.d[1], x12
    ldr d4, [x10]
    ld1 {v4.d}[1], [x30]
    // njson_float_divide for two.
    ucvtf v1.2d, v0.2d
    fcvtzu v2.2d, v1.2d
    sub v2.2d, v0.2d, v2.2d
    scvtf v2.2d, v2.2d
    fdiv v3.2d, v1.2d, v4.2d
    fmls v1.2d, v3.2d, v4.2d
    fadd v1.2d, v1.2d, v2.2d
    fdiv v1.2d, v1.2d, v4.2d
    fadd v1.2d, v3.2d, v1.2d
    str q1, [x4], #16
    // A superset of number_limits, in the sign bits of v30.
    cmhi v5.2d, v0.2d, v26.2d
    facge v6.2d, v3.2d, v27.2d
    shl v7.2d, v3.2d, #12
    cmhs v7.2d, v28.2d, v7.2d
    orr v6.16b, v6.16b, v7.16b
    and v5.16b, v5.16b, v6.16b
    orr v5.16b, v5.16b, v0.16b
    orr v30.16b, v30.16b, v5.16b
    subs x28, x28, #1
    b.ne .Njson_number_pairs
    // After an odd count convert the last two once more.
    ldp x14, x13, [sp, #96]
    add x15, x14, x13, lsl #3
    cmp x4, x15
    b.ne .Njson_number_odd
    cmhi v29.16b, v29.16b, v17.16b
    cmlt v30.2d, v30.2d, #0
    orr v29.16b, v29.16b, v30.16b
    umaxv b29, v29.16b
    fmov w11, s29
    orr x11, x11, x17
    cbnz x11, .Njson_number_span_refused

    // Count the rows of the span. Clear the words of unused blocks.
    sub x12, x19, x1
    lsr x12, x12, #6
    add x10, sp, #256
    add x11, x10, x12, lsl #3
    add x14, sp, #320
    cmp x11, x14
    b.ne .Njson_number_rows_clear
.Njson_number_rows_count:
    ldp q0, q1, [x10]
    ldp q2, q3, [x10, #32]
    cnt v0.16b, v0.16b
    cnt v1.16b, v1.16b
    cnt v2.16b, v2.16b
    cnt v3.16b, v3.16b
    add v0.16b, v0.16b, v1.16b
    add v2.16b, v2.16b, v3.16b
    add v0.16b, v0.16b, v2.16b
    uaddlv h0, v0.16b
    fmov w14, s0
    ldr x15, [x2]
    add x15, x15, x14
    str x15, [x2]
    // Find the last ']' and take back the numbers after it. x16 counts
    // those in later blocks.
    mov x16, xzr
.Njson_number_rows_last:
    ldr x15, [x11, #-8]!
    ldr x14, [x11, #128]
    fmov d0, x14
    cbnz x15, .Njson_number_rows_close
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    fmov w14, s0
    add x16, x16, x14
    cmp x11, x10
    b.hi .Njson_number_rows_last
    b .Njson_number_span_end
.Njson_number_rows_close:
    clz x12, x15
    eor x12, x12, #63
    lsr x14, x14, x12
    lsr x14, x14, #1
    fmov d0, x14
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    fmov w14, s0
    add x16, x16, x14
    sub x7, x4, x16, lsl #3
    sub x11, x11, x10
    add x6, x1, x11, lsl #3
    add x6, x6, x12
    add x6, x6, #2
.Njson_number_span_end:
    // Continue at the delimiter after the last number.
    add x11, sp, #446
    ldrh w11, [x11, x13, lsl #1]
    add x1, x20, x11
    ldrb w11, [x1]
    cmp w11, #44
    b.eq .Njson_number_rows_next
    b .Njson_number_rows_between

.Njson_number_odd:
    sub x4, x15, #16
    add x22, sp, #444
    add x22, x22, x13, lsl #1
    mov x28, #1
    b .Njson_number_pairs
.Njson_number_rows_clear:
    str xzr, [x14, #-8]!
    cmp x14, x11
    b.ne .Njson_number_rows_clear
    b .Njson_number_rows_count
.Njson_number_index_more:
    add x17, x22, #8
.Njson_number_index_rest:
    clz x14, x12
    add w11, w14, w23
    strh w11, [x17], #2
    lsr x14, x15, x14
    bic x12, x12, x14
    cbnz x12, .Njson_number_index_rest
    b .Njson_number_index_next
.Njson_number_span_refused:
    ldr x4, [sp, #96]
    b .Njson_number_rows_single

// Keep only numbers that end before the first misplaced byte. That may be
// all of them, but a ']' can still follow, so always cut.
.Njson_number_misplaced:
    mov x16, #-1
    add x11, sp, #320
.Njson_number_misplaced_word:
    ldr x12, [x11], #8
    cbz x12, .Njson_number_misplaced_word
    rbit x12, x12
    clz x12, x12
    add x15, sp, #328
    sub x14, x11, x15
    add x12, x12, x14, lsl #3
.Njson_number_misplaced_drop:
    cbz x13, .Njson_number_limit
    add x14, x10, x13, lsl #1
    ldurh w14, [x14, #-2]
    add w14, w14, #1
    cmp x14, x12
    b.lo .Njson_number_limit
    sub x13, x13, #1
    b .Njson_number_misplaced_drop

// The span has more numbers than x13. Forget the bits after the last one.
.Njson_number_cut:
    add x14, x10, x13, lsl #1
    ldurh w14, [x14, #-2]
    add w14, w14, #1
    lsr x11, x14, #6
    mov x12, #2
    lsl x12, x12, x14
    sub x12, x12, #1
    add x10, sp, #256
    add x10, x10, x11, lsl #3
    add x14, sp, #320
.Njson_number_cut_word:
    ldr x11, [x10]
    ldr x15, [x10, #128]
    and x11, x11, x12
    and x15, x15, x12
    str x11, [x10]
    str x15, [x10, #128]
    mov x12, xzr
    add x10, x10, #8
    cmp x10, x14
    b.lo .Njson_number_cut_word
    b .Njson_number_whole_span

.Njson_number_rows_single:
    // x1 is at a '[' or ','. Stop if the slots or the text run out.
    add x1, x1, #1
    cmp x4, x5
    ccmp x1, x3, #2, lo
    b.hs .Njson_number_rows_done
    ldrb w11, [x1]
    cmp w11, #45
    cinc x10, x1, eq
    bl .Njson_number_read
    cbz x12, .Njson_number_rows_done
    // Keep the sign with the magnitude: x10 - x1 is one after a minus.
    sub x11, x10, x1
    fmov x14, d0
    orr x14, x14, x11, lsl #63
    add x1, x10, x12
    cmp x1, x3
    b.hs .Njson_number_rows_done
    str x14, [x4], #8
    ldrb w11, [x1]
    cmp w11, #44
    b.eq .Njson_number_rows_next
    cmp w11, #93
    b.ne .Njson_number_rows_done
    ldr x11, [x2]
    add x11, x11, #1
    str x11, [x2]
    mov x7, x4
    add x6, x1, #1
.Njson_number_rows_between:
    // x1 is at a ']'. Another row needs ",[".
    sub x11, x3, x1
    cmp x11, #3
    b.lo .Njson_number_rows_done
    ldurh w11, [x1, #1]
    mov w12, #0x5b2c
    add x1, x1, #2
    cmp w11, w12
    b.eq .Njson_number_rows_next
.Njson_number_rows_done:
    ldp x19, x20, [sp]
    ldp x21, x22, [sp, #16]
    ldp x23, x24, [sp, #32]
    ldp x25, x26, [sp, #48]
    ldp x27, x28, [sp, #64]
    ldr x30, [sp, #80]
    add sp, sp, #976
    cbz x6, .Njson_number_rows_none
    sub x1, x6, x0
    sub x0, x7, x2
    lsr x0, x0, #3
    sub x0, x0, #1
    ret
.Njson_number_rows_none:
    mov x0, xzr
    mov x1, xzr
    ret
.Njson_number_rows_body:
    b .Njson_portableNumberRows_body
