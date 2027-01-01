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
// Tables for number_gather. First the powers of ten, then at byte 256 the
// negated ones.
.p2align 4
.Njson_number_pairs_table:
    njson_float_powers 0
    .zero 72
    njson_float_powers 0x8000000000000000
    .zero 72
// For each count of bytes after the point, 0 to 31, the indexes that close
// its gap in a 32-byte window. Bytes up to the point move one to the right.
.irp after, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
.irp at, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    .byte (\at - (((\at + \after - 32) >> 63) & 1)) & 255
.endr
.endr
// The 32 bytes at 16 + n keep the last n bytes of a window.
    .quad 0, 0, 0, 0, 0, 0
    .quad -1, -1, -1, -1, -1, -1, -1, -1
// 2^53, the binary64 value 2^35 and 2^12.
.Njson_number_pairs_limits:
    .quad 0x20000000000000, 0x20000000000000
    .quad 0x4220000000000000, 0x4220000000000000
    .quad 4096, 4096
.text
.p2align 4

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
    add x15, x25, x15, lsl #5
    ldp q2, q3, [x15]
    add x16, x26, x14
    ldp q\keephi, q\keeplo, [x16]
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
    // of delimiters and points, x22 = list, x24 to x26 = tables, x27 = 7,
    // x28 = pairs left, x17 = errors, v29 = largest digit, v30 = refusals.
    add x20, x1, #2
    add x21, sp, #113
    add x22, sp, #448
    add x23, sp, #185
    adrp x24, .Njson_number_pairs_table
    add x24, x24, :lo12:.Njson_number_pairs_table
    add x25, x24, #512
    add x26, x25, #1040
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
