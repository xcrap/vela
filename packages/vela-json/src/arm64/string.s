// String scans and escape decoding on Apple Silicon. Strings and byte
// buffers are pointers to their first byte, with the length in the word
// before it. Text is valid UTF-8 without NUL, so only quotes, backslashes
// and control bytes matter. Every load and store stays inside its value.
//
// hook user_9600_json_portableStringStop .Njson_portableStringStop
// hook user_9600_json_portableQuoted .Njson_portableQuoted
// hook user_9600_json_stringEnd .Njson_stringEnd
// hook user_9600_json_portableUnescape .Njson_portableUnescape

.section .rodata
.p2align 6
// Map the character after a backslash to its decoded byte. Zero marks
// "u" and every character that JSON does not allow there.
.Njson_string_letters:
    .zero 34
    .byte 34
    .zero 12
    .byte 47
    .zero 44
    .byte 92
    .zero 5
    .byte 8                         // b
    .zero 3
    .byte 12                        // f
    .zero 7
    .byte 10                        // n
    .zero 3
    .byte 13                        // r
    .zero 1
    .byte 9                         // t
    .zero 139
// Hexadecimal digits. 255 marks every other byte. The code finds this and
// the next two tables 256, 512 and 544 bytes after .Njson_string_letters.
.Njson_string_hex:
    .fill 48, 1, 255
    .byte 0, 1, 2, 3, 4, 5, 6, 7, 8, 9
    .fill 7, 1, 255
    .byte 10, 11, 12, 13, 14, 15
    .fill 26, 1, 255
    .byte 10, 11, 12, 13, 14, 15
    .fill 153, 1, 255
// The 16 bytes at offset n shift a vector down n lanes and clear the top.
.Njson_string_slide:
    .byte 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    .fill 16, 1, 255
.Njson_string_lanes:
    .byte 1, 2, 4, 8, 16, 32, 64, 128, 1, 2, 4, 8, 16, 32, 64, 128
// The eight characters of a two-byte escape, by low and then high nibble.
// A character is valid if its two entries share a bit: 1 for 0x2_, 2 for
// 0x5_, 4 for 0x6_ and 8 for 0x7_.
.Njson_string_simple:
    .byte 0, 0, 13, 0, 8, 0, 4, 0, 0, 0, 0, 0, 2, 0, 4, 1
    .byte 0, 0, 1, 0, 0, 2, 4, 8, 0, 0, 0, 0, 0, 0, 0, 0
// Constants for four \uXXXX at a time, 592 bytes after
// .Njson_string_letters. First the places of the digits, last one first, and
// of the letters.
.Njson_string_four:
    .byte 5, 4, 3, 2, 11, 10, 9, 8, 17, 16, 15, 14, 23, 22, 21, 20
    .byte 1, 1, 1, 1, 7, 7, 7, 7, 13, 13, 13, 13, 19, 19, 19, 19
    .fill 16, 1, 32
    .fill 16, 1, 48
    .fill 16, 1, 97
    .fill 16, 1, 10
    .fill 16, 1, 6
    .fill 16, 1, 117
    // Bits 6 to 11 and 0 to 5 of a code unit in three bytes of UTF-8, and
    // the marks of those bytes.
    .fill 4, 4, 0x3f00
    .fill 4, 4, 0x3f0000
    .fill 4, 4, 0x8080e0

.text
.p2align 4

// Gather four vectors of byte masks into 64 flags, lowest address first.
// Overwrite the last three masks. \lanes holds .Njson_string_lanes.
.macro string_flags out, a, b, c, d, lanes
    and v\a\().16b, v\a\().16b, v\lanes\().16b
    and v\b\().16b, v\b\().16b, v\lanes\().16b
    and v\c\().16b, v\c\().16b, v\lanes\().16b
    and v\d\().16b, v\d\().16b, v\lanes\().16b
    addp v\a\().16b, v\a\().16b, v\b\().16b
    addp v\c\().16b, v\c\().16b, v\d\().16b
    addp v\a\().16b, v\a\().16b, v\c\().16b
    addp v\a\().16b, v\a\().16b, v\a\().16b
    fmov \out, d\a
.endm

// Read four hexadecimal digits at [\from, #\at]. Bit 31 of w\out is set if
// one of them is malformed. x\table holds .Njson_string_hex.
.macro string_hex out, from, at, table, t, u
    ldrb w\out, [\from, #\at]
    ldrb w\t, [\from, #\at + 1]
    ldrsb w\out, [x\table, x\out]
    ldrsb w\t, [x\table, x\t]
    ldrb w\u, [\from, #\at + 2]
    orr w\out, w\t, w\out, lsl #4
    ldrb w\t, [\from, #\at + 3]
    ldrsb w\u, [x\table, x\u]
    ldrsb w\t, [x\table, x\t]
    orr w\out, w\u, w\out, lsl #4
    orr w\out, w\t, w\out, lsl #4
.endm

// Decode the \uXXXX escape or surrogate pair at x5. Leave its UTF-8 bytes
// in w14, lowest first, and their count in x15. Advance x5 and shift the
// escape out of the flags in x13. Change x12 and x16. The range ends at x6
// and x17 holds .Njson_string_letters. Anything unusual goes to \other.
.macro string_unicode other
    add x15, x5, #6
    cmp x15, x6
    b.hi \other
    ldrb w14, [x5, #1]
    cmp w14, #117
    b.ne \other
    add x12, x17, #256
    string_hex 14, x5, 2, 12, 15, 16
    tbnz w14, #31, \other
    cmp w14, #0x800
    b.hs 1f
    add x5, x5, #6
    lsr x13, x13, #6
    mov x15, #1
    cmp w14, #0x80
    b.lo 3f
    // Two bytes.
    mov w12, #0x80c0
    and w16, w14, #63
    orr w12, w12, w14, lsr #6
    orr w14, w12, w16, lsl #8
    mov x15, #2
    b 3f
1:  lsr w15, w14, #10
    cmp w15, #0x36
    b.eq 2f
    // Three bytes.
    add x5, x5, #6
    lsr x13, x13, #6
    mov w12, #0x80e0
    movk w12, #0x80, lsl #16
    orr w12, w12, w14, lsr #12
    ubfx w16, w14, #6, #6
    and w14, w14, #63
    orr w12, w12, w16, lsl #8
    orr w14, w12, w14, lsl #16
    mov x15, #3
    b 3f
    // A pair takes four bytes. Borrow x17 for its first ten bits, plus
    // the 64 that stands for U+10000. Malformed digits fail the range test.
2:  add x15, x5, #12
    cmp x15, x6
    b.hi \other
    and w17, w14, #1023
    add w17, w17, #64
    string_hex 14, x5, 8, 12, 15, 16
    lsr w15, w14, #10
    cmp w15, #0x37
    b.ne \other
    and w14, w14, #1023
    orr w14, w14, w17, lsl #10
    sub x17, x12, #256
    add x5, x5, #12
    lsr x13, x13, #12
    mov w12, #0x80f0
    movk w12, #0x8080, lsl #16
    orr w12, w12, w14, lsr #18
    ubfx w15, w14, #12, #6
    ubfx w16, w14, #6, #6
    and w14, w14, #63
    orr w12, w12, w15, lsl #8
    orr w12, w12, w16, lsl #16
    orr w14, w12, w14, lsl #24
    mov x15, #4
3:
.endm

// Decode the next escape and copy the 64 raw bytes after it. x7 = next raw
// byte and x8 = the distance from a raw byte to its decoded place. x9 flags
// the backslashes from x7 on, first byte highest. Without a flag this changes
// nothing that counts, so two calls in a row take one or two escapes without
// a branch. A zero letter goes to \unicode, with the backslash at x12 and x9
// flagging the bytes after the letter. x17 holds .Njson_string_letters.
.macro string_decode unicode
    clz x12, x9
    cmp x9, #0
    lsl x9, x9, x12
    add x12, x7, x12
    lsl x9, x9, #2
    ldrb w14, [x12, #1]
    ldrb w14, [x17, x14]
    csinc w14, w14, wzr, ne
    cbz w14, \unicode
    csel x12, x12, x7, ne
    cset x13, ne
    strb w14, [x12, x8]
    add x7, x12, x13, lsl #1
    sub x8, x8, x13
    string_copy
.endm

// Load the window \at bytes after x5 and flag its backslashes in x10.
// Change v0 to v3.
.macro string_window at
    ldp q20, q21, [x5, #\at]
    ldp q22, q23, [x5, #\at + 32]
    cmeq v0.16b, v20.16b, v16.16b
    cmeq v1.16b, v21.16b, v16.16b
    cmeq v2.16b, v22.16b, v16.16b
    cmeq v3.16b, v23.16b, v16.16b
    string_flags x10, 0, 1, 2, 3, 19
.endm

// Copy the 64 raw bytes at x7. Change x14 and v4 to v7.
.macro string_copy
    add x14, x7, x8
    ldp q4, q5, [x7]
    ldp q6, q7, [x7, #32]
    stp q4, q5, [x14]
    stp q6, q7, [x14, #32]
.endm

// Flag quotes, backslashes and control bytes in v\out. XOR with 2 permutes
// the controls and maps the quote to 32. v16 to v18 hold 2, 32 and 92.
.macro string_special out, in, t
    eor v\out\().16b, v\in\().16b, v16.16b
    cmeq v\t\().16b, v\in\().16b, v18.16b
    cmhs v\out\().16b, v17.16b, v\out\().16b
    orr v\out\().16b, v\out\().16b, v\t\().16b
.endm

// Narrow a byte mask to four flags per lane. Change v\in.
.macro string_nibbles out, in
    shrn v\in\().8b, v\in\().8h, #4
    fmov \out, d\in
.endm

// Flag the special bytes of four vectors in v4 to v7. Branch to \none
// unless there are any. Change v23 and x5.
.macro string_any none
    string_special 4, 0, 23
    string_special 5, 1, 23
    string_special 6, 2, 23
    string_special 7, 3, 23
    orr v23.16b, v4.16b, v5.16b
    orr v24.16b, v6.16b, v7.16b
    orr v23.16b, v23.16b, v24.16b
    string_nibbles x5, 23
    cbz x5, \none
.endm

// x0 = bytes, x1 = start. Return the offset of the first quote, backslash
// or control byte, or the length. Change only x0 to x7, v0 to v7, v16 to
// v19, v23, v24 and the flags.
.p2align 5
.Njson_portableStringStop:
    ldur x2, [x0, #-8]
    movi v16.16b, #2
    subs x3, x2, x1
    movi v17.16b, #32
    b.ls .Njson_string_stop_end
    movi v18.16b, #92
    add x4, x0, x1
    cmp x3, #16
    b.lo .Njson_string_stop_near
    // Most strings end in the first vector.
    ldr q0, [x4]
    string_special 4, 0, 5
    string_nibbles x5, 4
    cbz x5, .Njson_string_stop_long
    rbit x5, x5
    clz x5, x5
    add x0, x1, x5, lsr #2
    ret
.Njson_string_stop_long:
    add x7, x0, x2
    add x4, x4, #16
    sub x6, x7, #64
    cmp x4, x6
    b.hi .Njson_string_stop_steps
.Njson_string_stop_window:
    ldp q0, q1, [x4]
    ldp q2, q3, [x4, #32]
    string_any .Njson_string_stop_plain
    adrp x5, .Njson_string_lanes
    ldr q19, [x5, :lo12:.Njson_string_lanes]
    string_flags x5, 4, 5, 6, 7, 19
    rbit x5, x5
    clz x5, x5
    sub x4, x4, x0
    add x0, x4, x5
    ret
.Njson_string_stop_plain:
    add x4, x4, #64
    cmp x4, x6
    b.ls .Njson_string_stop_window
// Fewer than 64 bytes remain of a text with at least 16.
.Njson_string_stop_steps:
    sub x3, x7, x4
    cmp x3, #16
    b.lo .Njson_string_stop_last
    ldr q0, [x4], #16
    string_special 4, 0, 5
    string_nibbles x5, 4
    cbz x5, .Njson_string_stop_steps
    sub x4, x4, #16
    b .Njson_string_stop_found
.Njson_string_stop_near:
    add x7, x0, x2
    cmp x2, #16
    b.lo .Njson_string_stop_bytes
.Njson_string_stop_last:
    // Load the last 16 bytes and drop the 16 - x3 flags before the cursor.
    cbz x3, .Njson_string_stop_end
    ldur q0, [x7, #-16]
    string_special 4, 0, 5
    string_nibbles x5, 4
    neg x6, x3, lsl #2
    lsr x5, x5, x6
    cbz x5, .Njson_string_stop_end
.Njson_string_stop_found:
    rbit x5, x5
    clz x5, x5
    sub x4, x4, x0
    add x0, x4, x5, lsr #2
    ret
.Njson_string_stop_bytes:
    ldrb w5, [x4]
    eor w6, w5, #2
    cmp w6, #32
    b.ls .Njson_string_stop_byte
    cmp w5, #92
    b.eq .Njson_string_stop_byte
    add x4, x4, #1
    cmp x4, x7
    b.lo .Njson_string_stop_bytes
.Njson_string_stop_end:
    mov x0, x2
    ret
.Njson_string_stop_byte:
    sub x0, x4, x0
    ret

// Flag the quotes of v0 in x5 and its backslashes and controls in x6. The
// first byte has the highest flag. v16 to v18 hold a quote, 32 and 92.
.macro string_step
    cmeq v1.16b, v0.16b, v16.16b
    cmhi v2.16b, v17.16b, v0.16b
    cmeq v3.16b, v0.16b, v18.16b
    string_nibbles x5, 1
    orr v2.16b, v2.16b, v3.16b
    string_nibbles x6, 2
    rbit x5, x5
    rbit x6, x6
.endm

// x0 = text, x1 = start. Validate the string token there. Return the offset
// after its closing quote and its decoded size, or zero twice. json.stringEnd
// has the same arguments and ignores the size. Texts under 64 bytes go to
// the Vela body unless the first 16 settle the matter. Change only x0 to
// x17, v0 to v7, v16 to v24 and the flags.
.macro string_quoted body
    ldur x2, [x0, #-8]
    movi v16.16b, #34
    movi v17.16b, #32
    subs x3, x2, x1
    movi v18.16b, #92
    ccmp x3, #17, #0, hi
    add x4, x0, x1
    b.lo 2f
    // Most strings end within 16 bytes. Find the first quote by itself and
    // let a predicted branch rule out anything special before it.
    ldrb w7, [x4]
    ldur q0, [x4, #1]
    cmp w7, #34
    b.ne .Njson_string_quoted_fail
    string_step
    cmp x5, x6
    b.ls 3f
1:  clz x5, x5
    add x0, x1, #2
    add x0, x0, x5, lsr #2
    lsr x1, x5, #2
    ret
2:  // At most 15 bytes follow the offset, or none at all.
    cmp x1, x2
    b.hs .Njson_string_quoted_fail
    ldrb w7, [x4]
    cmp w7, #34
    b.ne .Njson_string_quoted_fail
    subs x3, x3, #1
    b.eq .Njson_string_quoted_fail
    cmp x2, #16
    b.lo 5f
    add x7, x0, x2
    ldur q0, [x7, #-16]
    string_step
    // Drop the 16 - x3 flags before the cursor.
    neg x8, x3, lsl #2
    lsl x5, x5, x8
    lsl x6, x6, x8
    cmp x5, x6
    b.hi 1b
    b 4f
3:  orr x7, x5, x6
    cbnz x7, 4f
    cmp x3, #33
    b.lo 4f
    ldur q0, [x4, #17]
    string_step
    cmp x5, x6
    b.ls 4f
    clz x5, x5
    add x0, x1, #18
    add x0, x0, x5, lsr #2
    mov x1, #16
    add x1, x1, x5, lsr #2
    ret
4:  cmp x2, #64
    b.hs .Njson_string_quoted_long
5:  b \body
.endm

.p2align 5
.Njson_portableQuoted:
    string_quoted .Njson_portableQuoted_body
.p2align 5
.Njson_stringEnd:
    string_quoted .Njson_stringEnd_body

// Start over after the quote at x4, this time with all 64-byte windows.
.Njson_string_quoted_long:
    add x7, x0, x2                  // end of the text
    adrp x17, .Njson_string_letters
    add x17, x17, :lo12:.Njson_string_letters
    add x4, x4, #1
    sub x6, x7, #64
    movi v16.16b, #2
    ldr q19, [x17, #544]
    mov x3, #0                      // bytes that decoding removes
// Look at 64 bytes. At the end of the text load its last 64 and drop the
// x9 flags before the cursor.
.Njson_string_quoted_window:
    cmp x4, x6
    csel x8, x4, x6, lo
    ldp q0, q1, [x8]
    ldp q2, q3, [x8, #32]
    string_any .Njson_string_quoted_plain
    sub x9, x4, x8
    string_flags x10, 4, 5, 6, 7, 19
    lsr x10, x10, x9
    cbz x10, .Njson_string_quoted_fail
    rbit x5, x10
    clz x5, x5
    add x8, x4, x5
    ldrb w5, [x8]
    cmp w5, #34
    b.ne .Njson_string_quoted_special
.Njson_string_quoted_done:
    // x8 = closing quote.
    sub x8, x8, x0
    sub x1, x8, x1
    add x0, x8, #1
    sub x1, x1, x3
    sub x1, x1, #1
    ret
.Njson_string_quoted_plain:
    cmp x4, x6
    add x4, x4, #64
    b.lo .Njson_string_quoted_window
.Njson_string_quoted_fail:
    mov x0, #0
    mov x1, #0
    ret

// A window with a backslash. Work on all its escapes at once. x10 flags
// the special bytes.
.Njson_string_quoted_special:
    cmp w5, #92
    b.ne .Njson_string_quoted_fail
    cmeq v4.16b, v0.16b, v18.16b
    cmeq v5.16b, v1.16b, v18.16b
    cmeq v6.16b, v2.16b, v18.16b
    cmeq v7.16b, v3.16b, v18.16b
    string_flags x11, 4, 5, 6, 7, 19
    lsr x11, x11, x9
    // Subtraction separates the odd and even places of every backslash
    // run. x12 flags those that begin an escape, x13 the byte after them.
    lsl x12, x11, #1
    orr x12, x12, #0xaaaaaaaaaaaaaaaa
    sub x12, x12, x11
    eor x12, x12, #0xaaaaaaaaaaaaaaaa
    eor x13, x12, x11
    and x12, x12, x11
    // x14 flags unescaped quotes and controls, x15 all before the first.
    bic x14, x10, x11
    bic x14, x14, x13
    sub x15, x14, #1
    bic x15, x15, x14
    and x12, x12, x15
    and x13, x13, x15
    // Drop the eight simple escapes from x13.
    ldp q20, q21, [x17, #560]
    movi v22.16b, #15
    .irp n, 0, 1, 2, 3
    ushr v4.16b, v\n\().16b, #4
    and v\n\().16b, v\n\().16b, v22.16b
    tbl v4.16b, {v21.16b}, v4.16b
    tbl v\n\().16b, {v20.16b}, v\n\().16b
    cmtst v\n\().16b, v\n\().16b, v4.16b
    .endr
    string_flags x16, 0, 1, 2, 3, 19
    lsr x16, x16, x9
    bics x13, x13, x16
    b.ne .Njson_string_quoted_unicode
.Njson_string_quoted_count:
    // Every escape in x12 loses a byte, except one cut off by the window.
    cbz x14, .Njson_string_quoted_next
    fmov d0, x12
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    fmov w5, s0
    rbit x14, x14
    clz x14, x14
    add x3, x3, x5
    add x8, x4, x14
    ldrb w5, [x8]
    cmp w5, #34
    b.eq .Njson_string_quoted_done
    b .Njson_string_quoted_fail
.Njson_string_quoted_next:
    cmp x4, x6
    b.hs .Njson_string_quoted_fail
    lsr x8, x12, #63
    and x12, x12, #0x7fffffffffffffff
    fmov d0, x12
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    fmov w5, s0
    add x4, x4, #64
    add x3, x3, x5
    sub x4, x4, x8
    b .Njson_string_quoted_window

// x13 flags the bytes after a backslash that are not simple. Each must be
// the "u" of a Unicode escape. Its backslash is counted in x12 already, so
// add the other bytes it loses.
.Njson_string_quoted_unicode:
    rbit x5, x13
    clz x5, x5
    add x8, x4, x5                  // the "u"
    add x9, x8, #5
    cmp x9, x7
    b.hi .Njson_string_quoted_fail
    ldrb w10, [x8]
    cmp w10, #117
    b.ne .Njson_string_quoted_fail
    add x16, x17, #256
    string_hex 10, x8, 1, 16, 11, 15
    cmp w10, #0
    b.le .Njson_string_quoted_fail
    lsr w11, w10, #11
    cmp w11, #0x1b
    b.eq .Njson_string_quoted_pair
    // Lose 5 of 6 bytes, or 4 from U+0080, or 3 from U+0800.
    cmp w10, #0x80
    cset x11, lo
    cmp w10, #0x800
    cinc x11, x11, lo
    add x11, x11, #2
    sub x15, x13, #1
    and x15, x13, x15
.Njson_string_quoted_escape:
    // x9 = end of the escape, x11 = bytes lost besides the backslash.
    sub x10, x9, x4
    add x3, x3, x11
    cmp x10, #64
    b.hi .Njson_string_quoted_split
    mov x13, x15
    cbnz x13, .Njson_string_quoted_unicode
    b .Njson_string_quoted_count
.Njson_string_quoted_split:
    // It ends after the window. Count the backslashes up to its own, and
    // the second one of a pair, and continue behind it.
    sub x10, x9, x8
    cmp x10, #11
    cinc x3, x3, eq
    mov x10, #-1
    lsl x10, x10, x5
    bic x12, x12, x10
    fmov d0, x12
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    fmov w5, s0
    add x3, x3, x5
    mov x4, x9
    cmp x4, x7
    b.lo .Njson_string_quoted_window
    b .Njson_string_quoted_fail
.Njson_string_quoted_pair:
    // A high surrogate, then an escaped low one. Lose 8 of 12 bytes, two
    // of which are backslashes.
    add x9, x8, #11
    cmp x9, x7
    b.hi .Njson_string_quoted_fail
    ldurh w11, [x8, #5]
    mov w15, #0x755c
    cmp w11, w15
    b.ne .Njson_string_quoted_fail
    lsr w10, w10, #10
    cmp w10, #0x36
    b.ne .Njson_string_quoted_fail
    string_hex 10, x8, 7, 16, 11, 15
    lsr w10, w10, #10
    cmp w10, #0x37
    b.ne .Njson_string_quoted_fail
    sub x15, x13, #1
    and x15, x13, x15
    sub x10, x15, #1
    and x15, x15, x10
    mov x11, #6
    b .Njson_string_quoted_escape

// x0 = text, x1 = start, x2 = end, x3 = buffer, x4 = position in it. Both
// have their length at -8. Decode the escapes in the range and return the
// position after the last decoded byte. Everything from there to the end
// of the buffer is scratch. Ranges that are not valid and buffers that are
// too small go to the Vela body, which starts over and reports the error.
// Keep x0 to x4 for it. Change only x0, x5 to x17, v0 to v7, v16 to v31
// and the flags.
.Njson_portableUnescape:
    cmp x1, x2
    b.hs .Njson_string_unescape_empty
    ldur x7, [x0, #-8]
    ldur x9, [x3, #-8]
    cmp x2, x7
    ccmp x4, x9, #2, ls
    b.hi .Njson_string_unescape_other
    cmp x7, #16
    b.lo .Njson_string_unescape_other
    add x5, x0, x1                  // next raw byte
    add x6, x0, x2                  // end of the range
    add x7, x0, x7                  // end of the text
    add x8, x3, x4                  // next decoded byte
    add x9, x3, x9                  // end of the buffer
    adrp x17, .Njson_string_letters
    add x17, x17, :lo12:.Njson_string_letters
    ldr q19, [x17, #544]
    movi v16.16b, #92

// Decode windows of 64 raw bytes at fixed places. The flags of a window then
// do not wait for the escapes before it. x6 is the first raw byte that is
// left to the loops below: nothing here reads 128 bytes or more past it, or
// writes as far past its decoded place, which is never later than its raw
// distance from the start.
.Njson_string_unescape_start:
    sub x10, x9, x8
    sub x10, x10, #128
    add x10, x5, x10                // the buffer has room up to here
    sub x11, x7, #128
    cmp x10, x11
    csel x10, x10, x11, lo
    cmp x10, x6
    b.hs 1f
    add x11, x5, #64
    cmp x10, x11
    b.lo .Njson_string_unescape_slow
    mov x6, x10
1:  sub x8, x8, x5
    ldp q24, q25, [x17, #592]
    ldp q26, q27, [x17, #624]
    ldp q28, q29, [x17, #656]
    ldp q30, q31, [x17, #688]
    string_window 0
    sub x16, x6, #64
    cmp x5, x16
    b.hi .Njson_string_unescape_cut
// v20 to v23 hold the window at x5 and x10 flags its backslashes. Load the
// next one before the branch on the flags, so that a wrong guess does not
// wait for them too. x16 = the last place of a whole window.
.Njson_string_unescape_block:
    add x14, x5, x8
    mov x7, x5
    stp q20, q21, [x14]
    stp q22, q23, [x14, #32]
.Njson_string_unescape_copied:
    mov x9, x10
    string_window 64
    cbnz x9, .Njson_string_unescape_found
    add x5, x5, #64
    cmp x5, x16
    b.ls .Njson_string_unescape_block
.Njson_string_unescape_last:
    cmp x5, x6
    b.hs .Njson_string_unescape_finish
.Njson_string_unescape_cut:
    // Drop flags past the end. There is no window after this one.
    sub x14, x6, x5
    mov x13, #-1
    lsl x13, x13, x14
    bic x9, x10, x13
    mov x7, x5
    add x14, x5, x8
    stp q20, q21, [x14]
    stp q22, q23, [x14, #32]
    cbz x9, .Njson_string_unescape_finish
.Njson_string_unescape_found:
    rbit x9, x9
.Njson_string_unescape_pair:
    string_decode .Njson_string_unescape_wide
    string_decode .Njson_string_unescape_wide
.Njson_string_unescape_more:
    cbnz x9, .Njson_string_unescape_pair
    add x5, x5, #64
    cmp x7, x5
    b.hi .Njson_string_unescape_crossed
    cmp x5, x16
    b.ls .Njson_string_unescape_block
    b .Njson_string_unescape_last
.Njson_string_unescape_crossed:
    // The last escape ends x13 bytes into this window.
    cmp x7, x6
    b.hs .Njson_string_unescape_finish
    sub x14, x6, x5
    mov x13, #-1
    lsl x13, x13, x14
    cmp x5, x16
    csel x13, x13, xzr, hi
    bic x10, x10, x13
    sub x13, x7, x5
    lsr x10, x10, x13
    string_copy
    b .Njson_string_unescape_copied
.Njson_string_unescape_finish:
    add x12, x0, x2
    cmp x7, x6
    csel x5, x7, x6, hi
    add x8, x5, x8
    cmp x5, x12
    b.hi .Njson_string_unescape_other
    b.ne .Njson_string_unescape_again
    sub x0, x8, x3
    ret
.Njson_string_unescape_again:
    mov x6, x12
    ldur x7, [x0, #-8]
    ldur x9, [x3, #-8]
    add x7, x0, x7
    add x9, x3, x9
    b .Njson_string_unescape_start
.Njson_string_unescape_wide:
    // Surrogates are not for the vector code.
    ldrh w14, [x12, #2]
    and w14, w14, #0xdfdfdfdf
    rev16 w14, w14
    sub w14, w14, #4, lsl #12
    sub w14, w14, #0x418            // "D8" without the bits of 0x20
    cmp w14, #0x2a                  // to "DB"
    b.ls .Njson_string_unescape_single
    // Take n = 1 to 4 escapes that follow each other from x12 on. x9 starts
    // behind the first letter. In it, 6n - 2 is the first place for another
    // backslash that has none. The fifth place always counts as empty.
    mov x13, #0x0820000000000000
    movk x13, #0x8000, lsl #32
    ldp q0, q1, [x12]
    bic x13, x13, x9
    orr x13, x13, #0x20000000000
    clz x13, x13
    // The digits of each, last one first, and its second character.
    tbl v2.16b, {v0.16b, v1.16b}, v24.16b
    tbl v3.16b, {v0.16b, v1.16b}, v25.16b
    orr v5.16b, v2.16b, v26.16b
    sub v4.16b, v2.16b, v27.16b
    sub v5.16b, v5.16b, v28.16b
    cmhi v6.16b, v29.16b, v4.16b    // 0 to 9
    cmhi v7.16b, v30.16b, v5.16b    // a to f
    add v5.16b, v5.16b, v29.16b
    cmeq v3.16b, v3.16b, v31.16b
    orr v7.16b, v7.16b, v6.16b
    bsl v6.16b, v4.16b, v5.16b
    and v3.16b, v3.16b, v7.16b
    usra v6.8h, v6.8h, #4
    xtn v6.8b, v6.8h
    movi v0.4s, #27
    uxtl v6.4s, v6.4h               // the code units
    ushr v7.4s, v6.4s, #11
    cmeq v7.4s, v7.4s, v0.4s
    orn v3.16b, v7.16b, v3.16b      // surrogates and errors
    shrn v3.8b, v3.8h, #4
    fmov x14, d3
    add x15, x13, #2                // 6n
    mov w16, #43
    mul w16, w15, w16
    lsr w16, w16, #5                // 8n
    neg w11, w16, lsl #1
    lsl x14, x14, x11
    cbnz x14, .Njson_string_unescape_fewer
.Njson_string_unescape_encode:
    lsl x9, x9, x13
    // Three bytes, or two from them, or one.
    ushr v0.4s, v6.4s, #12
    shl v1.4s, v6.4s, #2
    shl v2.4s, v6.4s, #16
    ldr q3, [x17, #720]
    ldr q4, [x17, #736]
    bit v0.16b, v1.16b, v3.16b
    bit v0.16b, v2.16b, v4.16b
    ldr q7, [x17, #752]
    orr v0.16b, v0.16b, v7.16b
    movi v4.4s, #8, lsl #8
    movi v5.4s, #128
    ushr v1.4s, v0.4s, #8
    cmhs v4.4s, v6.4s, v4.4s
    orr v1.4s, #0x40
    cmhs v5.4s, v6.4s, v5.4s
    movi v3.4s, #1
    bit v1.16b, v0.16b, v4.16b
    add v4.4s, v4.4s, v5.4s
    bsl v5.16b, v1.16b, v6.16b
    sub v3.4s, v3.4s, v4.4s
    xtn v3.4h, v3.4s
    xtn v3.8b, v3.8h
    // Sum the lengths up to each.
    fmov w14, s3
    mov w13, #0x01010101
    umull x14, w14, w13
    add x13, x12, x8
    str s5, [x13]
    add x11, x13, w14, uxtb
    st1 {v5.s}[1], [x11]
    ubfx w11, w14, #8, #8
    add x11, x13, x11
    st1 {v5.s}[2], [x11]
    ubfx w11, w14, #16, #8
    add x11, x13, x11
    st1 {v5.s}[3], [x11]
    lsl x14, x14, #8
    lsr x14, x14, x16
    and x14, x14, #255
    add x7, x12, x15
    add x8, x13, x14
    sub x8, x8, x7
    b .Njson_string_unescape_after
.Njson_string_unescape_fewer:
    // Take those before the first that is unfit.
    lsr x14, x14, x11
    rbit x14, x14
    clz x14, x14
    lsr w14, w14, #4
    cbz w14, .Njson_string_unescape_single
    lsl w16, w14, #3
    add w15, w14, w14, lsl #1
    lsl w15, w15, #1
    sub x13, x15, #2
    b .Njson_string_unescape_encode
.Njson_string_unescape_single:
    // One \uXXXX or a surrogate pair at x12.
    ldrb w14, [x12, #1]
    cmp w14, #117
    b.ne .Njson_string_unescape_other
    add x16, x17, #256
    string_hex 14, x12, 2, 16, 13, 15
    tbnz w14, #31, .Njson_string_unescape_other
    add x15, x12, x8
    lsr w13, w14, #10
    cmp w13, #0x36
    b.eq 3f
    add x7, x12, #6
    lsl x9, x9, #4
    cmp w14, #0x800
    b.hs 2f
    cmp w14, #0x80
    b.lo 1f
    lsr w13, w14, #6
    bfi w13, w14, #8, #6
    mov w16, #0x80c0
    orr w14, w13, w16
    strh w14, [x15]
    sub x8, x8, #4
    b .Njson_string_unescape_after
1:  strb w14, [x15]
    sub x8, x8, #5
    b .Njson_string_unescape_after
2:  lsr w13, w14, #12
    lsr w16, w14, #6
    bfi w13, w16, #8, #6
    bfi w13, w14, #16, #6
    mov w16, #0x80e0
    movk w16, #0x80, lsl #16
    orr w14, w13, w16
    str w14, [x15]
    sub x8, x8, #3
    b .Njson_string_unescape_after
    // A pair takes four bytes. Malformed digits fail the range test.
3:  and w7, w14, #1023
    add w7, w7, #64
    string_hex 14, x12, 8, 16, 13, 15
    lsr w13, w14, #10
    cmp w13, #0x37
    b.ne .Njson_string_unescape_other
    and w14, w14, #1023
    orr w14, w14, w7, lsl #10
    lsr w13, w14, #18
    lsr w16, w14, #12
    bfi w13, w16, #8, #6
    lsr w16, w14, #6
    bfi w13, w16, #16, #6
    bfi w13, w14, #24, #6
    mov w16, #0x80f0
    movk w16, #0x8080, lsl #16
    orr w14, w13, w16
    str w14, [x12, x8]
    lsl x9, x9, #10
    add x7, x12, #12
    sub x8, x8, #8
.Njson_string_unescape_after:
    sub x16, x6, #64
    clz x13, x9
    cmp x13, #16
    b.hi 1f
    ldr q0, [x7]
    str q0, [x7, x8]
    b .Njson_string_unescape_pair
1:  string_copy
    b .Njson_string_unescape_more
.Njson_string_unescape_slow:
    sub x10, x7, #80
    sub x11, x9, #80
// Copy 64 bytes at a time while 80 remain on both sides. What lies past the
// range or behind an escape is overwritten or left as scratch.
.Njson_string_unescape_window:
    cmp x5, x10
    ccmp x8, x11, #2, ls
    b.hi .Njson_string_unescape_tail
    ldp q0, q1, [x5]
    ldp q2, q3, [x5, #32]
    sub x12, x6, x5
    cmeq v4.16b, v0.16b, v16.16b
    cmeq v5.16b, v1.16b, v16.16b
    cmeq v6.16b, v2.16b, v16.16b
    cmeq v7.16b, v3.16b, v16.16b
    stp q0, q1, [x8]
    stp q2, q3, [x8, #32]
    orr v17.16b, v4.16b, v5.16b
    orr v18.16b, v6.16b, v7.16b
    orr v17.16b, v17.16b, v18.16b
    shrn v17.8b, v17.8h, #4
    fmov x13, d17
    cbnz x13, .Njson_string_unescape_flags
    cmp x12, #64
    b.ls .Njson_string_unescape_rest
    add x5, x5, #64
    add x8, x8, #64
    b .Njson_string_unescape_window
.Njson_string_unescape_flags:
    string_flags x13, 4, 5, 6, 7, 19
    // Drop flags past the range.
    mov x14, #-1
    lsl x14, x14, x12
    cmp x12, #64
    csel x14, xzr, x14, hs
    bic x13, x13, x14
    cbz x13, .Njson_string_unescape_rest
    rbit x14, x13
    clz x14, x14
// x14 plain bytes are in place already and a backslash follows them.
.Njson_string_unescape_escape:
    add x5, x5, x14
    add x8, x8, x14
    lsr x13, x13, x14
    add x15, x5, #2
    cmp x15, x6
    b.hi .Njson_string_unescape_other
    ldrb w14, [x5, #1]
    ldrb w14, [x17, x14]
    cbz w14, .Njson_string_unescape_unicode
    strb w14, [x8], #1
    mov x5, x15
    lsr x13, x13, #2
.Njson_string_unescape_run:
    cbz x13, .Njson_string_unescape_resume
    // The next backslash is in the same window, at most 61 bytes away.
    ldr q0, [x5]
    rbit x14, x13
    clz x14, x14
    str q0, [x8]
    cmp x14, #16
    b.ls .Njson_string_unescape_escape
    mov x15, #16
.Njson_string_unescape_copy:
    ldr q0, [x5, x15]
    str q0, [x8, x15]
    add x15, x15, #16
    cmp x15, x14
    b.lo .Njson_string_unescape_copy
    b .Njson_string_unescape_escape
.Njson_string_unescape_unicode:
    string_unicode .Njson_string_unescape_other
    str w14, [x8]
    add x8, x8, x15
    b .Njson_string_unescape_run
.Njson_string_unescape_resume:
    cmp x5, x6
    b.lo .Njson_string_unescape_window
    sub x0, x8, x3
    ret
.Njson_string_unescape_rest:
    add x8, x8, x12
    sub x0, x8, x3
    ret
.Njson_string_unescape_empty:
    mov x0, x4
    ret
.Njson_string_unescape_other:
    b .Njson_portableUnescape_body

// Near the end of the text or the buffer. Write nothing past the decoded
// text unless 16 bytes of the buffer remain.
.Njson_string_unescape_tail:
    subs x12, x6, x5
    b.ls .Njson_string_unescape_done
    sub x15, x7, x5
    cmp x15, #16
    b.lo .Njson_string_unescape_near
    ldr q0, [x5]
.Njson_string_unescape_loaded:
    cmeq v1.16b, v0.16b, v16.16b
    sub x16, x9, x8
    shrn v1.8b, v1.8h, #4
    fmov x13, d1
    cbnz x13, .Njson_string_unescape_part
    cmp x12, #16
    ccmp x16, #16, #0, hs
    b.lo .Njson_string_unescape_part
    str q0, [x8], #16
    add x5, x5, #16
    b .Njson_string_unescape_tail
.Njson_string_unescape_near:
    // The text has at least 16 bytes. Load its last ones and shift.
    sub x14, x17, x15
    ldr q0, [x7, #-16]
    ldr q1, [x14, #512 + 16]
    tbl v0.16b, {v0.16b}, v1.16b
    b .Njson_string_unescape_loaded
.Njson_string_unescape_part:
    // Store x14 = 0 to 16 plain bytes.
    rbit x14, x13
    clz x14, x14
    lsr x14, x14, #2
    cmp x14, x12
    csel x14, x14, x12, lo
    add x5, x5, x14
    cmp x16, #16
    b.lo .Njson_string_unescape_exact
    str q0, [x8]
    add x8, x8, x14
.Njson_string_unescape_stored:
    cmp x5, x6
    b.hs .Njson_string_unescape_done
    cbz x13, .Njson_string_unescape_tail
    add x15, x5, #2
    cmp x15, x6
    b.hi .Njson_string_unescape_other
    ldrb w14, [x5, #1]
    ldrb w14, [x17, x14]
    cbz w14, .Njson_string_unescape_tail_unicode
    cmp x8, x9
    b.hs .Njson_string_unescape_other
    strb w14, [x8], #1
    mov x5, x15
    b .Njson_string_unescape_tail
.Njson_string_unescape_exact:
    cmp x14, x16
    b.hi .Njson_string_unescape_other
    tbz x14, #3, 1f
    str d0, [x8], #8
    ext v0.16b, v0.16b, v0.16b, #8
1:  tbz x14, #2, 1f
    str s0, [x8], #4
    ext v0.16b, v0.16b, v0.16b, #4
1:  tbz x14, #1, 1f
    str h0, [x8], #2
    ext v0.16b, v0.16b, v0.16b, #2
1:  tbz x14, #0, .Njson_string_unescape_stored
    str b0, [x8], #1
    b .Njson_string_unescape_stored
.Njson_string_unescape_tail_unicode:
    string_unicode .Njson_string_unescape_other
    sub x16, x9, x8
    cmp x15, x16
    b.hi .Njson_string_unescape_other
1:  strb w14, [x8], #1
    lsr w14, w14, #8
    subs x15, x15, #1
    b.ne 1b
    b .Njson_string_unescape_tail
.Njson_string_unescape_done:
    sub x0, x8, x3
    ret
