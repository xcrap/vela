// Comparison of a quoted JSON key with a name on Apple Silicon.
//
// x0 = text, x1 = offset of the opening quote, x2 = offset after the closing
// quote, x3 = name. Text and name have their length at -8. Return 1 if the
// decoded key equals the name. An escape shortens the key, so one with as
// many raw bytes as the name matches only without a backslash, and a longer
// one only with one. The Vela body decodes that last case. It also takes a
// short key in the last 16 bytes of the text. Loads stay inside the key, or
// inside the text where noted. Change only x0, x4 to x11, v0 to v4 and the
// flags.
//
// hook user_9600_json_keyMatches .Njson_keyMatches
.text
.p2align 4

.Njson_keyMatches:
    ldur x4, [x0, #-8]
    ldur x5, [x3, #-8]
    // Require start < end <= length and room for both quotes.
    cmp x2, x4
    ccmp x1, x2, #2, ls
    b.hs .Njson_key_differs
    sub x6, x2, x1
    subs x6, x6, #2
    b.lo .Njson_key_differs
    add x7, x0, x1
    add x7, x7, #1
    movi v4.16b, #92
    cmp x6, x5
    b.lo .Njson_key_differs
    b.eq .Njson_key_same_size

    // Look for a backslash in the x6 bytes at x7.
    cmp x6, #16
    b.lo .Njson_key_short
    add x9, x7, x6
    sub x9, x9, #16
.Njson_key_block:
    ldr q0, [x7], #16
    cmeq v0.16b, v0.16b, v4.16b
    umaxv b0, v0.16b
    fmov w8, s0
    cbnz w8, .Njson_key_other
    cmp x7, x9
    b.lo .Njson_key_block
    ldr q0, [x9]
    cmeq v0.16b, v0.16b, v4.16b
    umaxv b0, v0.16b
    fmov w8, s0
    cbnz w8, .Njson_key_other
.Njson_key_differs:
    mov x0, #0
    ret
.Njson_key_short:
    // Load a whole vector if the text has one, and drop what follows the
    // key. Each byte leaves four bits. The key has at least one byte.
    add x8, x1, #1
    sub x8, x4, x8
    cmp x8, #16
    b.lo .Njson_key_other
    ldr q0, [x7]
    cmeq v0.16b, v0.16b, v4.16b
    shrn v0.8b, v0.8h, #4
    fmov x8, d0
    neg x9, x6, lsl #2
    lsl x8, x8, x9
    cbz x8, .Njson_key_differs
.Njson_key_other:
    b .Njson_keyMatches_body

// Compare x6 bytes at x7 with the name. The last vector or word may overlap
// the one before.
.Njson_key_same_size:
    cmp x6, #16
    b.lo .Njson_key_words
    add x9, x7, x6
    sub x9, x9, #16
    add x11, x3, x6
    sub x11, x11, #16
.Njson_key_compare:
    ldr q0, [x7], #16
    ldr q1, [x3], #16
    cmeq v1.16b, v0.16b, v1.16b
    cmeq v0.16b, v0.16b, v4.16b
    bic v1.16b, v1.16b, v0.16b
    uminv b1, v1.16b
    fmov w8, s1
    cbz w8, .Njson_key_differs
    cmp x7, x9
    b.lo .Njson_key_compare
    ldr q0, [x9]
    ldr q1, [x11]
    cmeq v1.16b, v0.16b, v1.16b
    cmeq v0.16b, v0.16b, v4.16b
    bic v1.16b, v1.16b, v0.16b
    uminv b1, v1.16b
    fmov w8, s1
    cmp w8, #0
    cset x0, ne
    ret
.Njson_key_words:
    add x9, x7, x6
    add x11, x3, x6
    tbz x6, #3, .Njson_key_half
    ldr x8, [x7]
    ldur x9, [x9, #-8]
    ldr x10, [x3]
    ldur x11, [x11, #-8]
    b .Njson_key_equal
.Njson_key_half:
    tbz x6, #2, .Njson_key_bytes
    ldr w8, [x7]
    ldur w9, [x9, #-4]
    ldr w10, [x3]
    ldur w11, [x11, #-4]
    b .Njson_key_equal
.Njson_key_bytes:
    // Up to three bytes: the first, the middle and the last cover them.
    cbz x6, .Njson_key_matches
    lsr x5, x6, #1
    ldrb w8, [x7]
    ldrb w10, [x3]
    ldrb w7, [x7, x5]
    ldrb w3, [x3, x5]
    orr w8, w8, w7, lsl #8
    orr w10, w10, w3, lsl #8
    ldurb w9, [x9, #-1]
    ldurb w11, [x11, #-1]
.Njson_key_equal:
    cmp x8, x10
    ccmp x9, x11, #0, eq
    b.ne .Njson_key_differs
    fmov d0, x8
    fmov d1, x9
    cmeq v0.16b, v0.16b, v4.16b
    cmeq v1.16b, v1.16b, v4.16b
    orr v0.16b, v0.16b, v1.16b
    umaxv b0, v0.16b
    fmov w8, s0
    cbnz w8, .Njson_key_differs
.Njson_key_matches:
    mov x0, #1
    ret
