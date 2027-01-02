// The json.stream kernel on Apple Silicon.
//
// Two alternating passes share a 2 KB window of the document. The first
// classifies 64 bytes at a time and writes the offset of every token that
// the second needs. The second walks those offsets with one piece of code
// per grammar position, checks the syntax and fills the columns. Knowing
// where tokens start before looking at them removes the chain from the end
// of one token to the start of the next.
//
// Offsets are written for both quotes of a string, the backslash of each
// escape, control bytes inside strings and the first byte of every other
// token. A byte directly after a string, number or literal has none: the
// walker always reads that byte itself, so it is still checked, and compact
// text needs far fewer offsets.
//
// Most blocks inside long strings have no token at all. After a window full of
// them, the next one is first searched for quotes, backslashes and control
// bytes, and only the blocks that hold one are classified.
//
// After a window with many \uXXXX, masks check most of those in the next one.
// An escape that is proven valid has no offset unless it is the first of its
// string, where the walker needs one to see that the string has escapes.
//
// The portable body handles everything unusual: corrupt state, columns too
// small for one item, malformed input, a scalar document above 512 bytes and
// the last bytes of a window that more text follows. The last bytes of the
// whole text are read from a copy with space behind it, and so is a scalar
// document of up to 512 bytes. The state words have the same
// meaning on both sides, so the kernel stores them and branches to the body
// from any token boundary.
//
// Registers of the walker:
//   x0  document             x19 next token offset
//   x1  distance from the last comma after a number to the next number
//   x2  next key word        x20 first offset of the last eight, the end of
//   x3  next string word         a safe run
//   x4  next number          x21, x22 container kinds, innermost in bit 0
//   x5  last place for a key x23 depth
//   x6  same for strings     x24, x25 objects and arrays
//   x7  same for numbers     x26, x27, x30 more scratch
//   x8  10^8, x9 tables      x28 table for pairs of numbers
//   x10 cursor or token
//   x11 to x17, v0 to v7 scratch, v16 to v21 number constants
// The refill uses x26 to x28 for the bytes classified so far, the end of
// those that can be classified and the end of the offsets.
//
// Frame, from x29 after the saved registers:
//   0     arguments x0 to x4
//   40    in-string mask, 48 escape carry, 56 bytes ending a value
//   64    spilled x2 to x7, 112 token on a slow path
//   120   first token of the newest container
//   128   spilled x10 and x30, 144 return address and sign of slow paths
//   160   token bitmaps of 32 blocks
//   416   offsets: 8 left over, 2048 of a full window, 16 spare. The copy
//         of the last bytes lies among them from 4096 on
//   8704  nonzero while windows hold escapes
//   8712  bytes classified so far, 8720 end of those that can be classified
//   8728  copy of x1
//   8736  nonzero while the numbers of an array have exponents, 8744 place of
//         the number after the last one that had one
//   8752  the first argument as it came, 8760 whose call it is: 0 for
//         portableStream, 1 for portableStreamBytes, 2 for streamBytes and
//         6 if the encoding is still to be checked
//   8768  nonzero while windows hold long stretches of plain text
//   8776  length of the text
//   8784  offsets of the blocks behind the bitmaps of a filtered window
//   8912  \uXXXX in the last windows, without surrogates
//   8920  what x0 is, the document or the copy of its end less the offset
//   8928  the length of the text once x0 is the copy, or zero
//
// hook user_9600_json_portableStream .Njson_portableStream
// hook user_9600_json_portableStreamBytes .Njson_portableStreamBytes
// hook user_9600_json_streamBytes .Njson_streamBytes

.section .rodata
.p2align 4
.Njson_stream_tables:
    njson_float_table
.Njson_stream_pairs:
    njson_float_pair_table
.Njson_stream_scales:
    njson_float_scale_table
.Njson_stream_classes:
    njson_block_table
// For byte >> 3 and byte & 15, as in njson_block_table. The sum has these
// fields:
//   bit 8  u, p, 0 and 5: rows 6 and 14, columns 0 and 5
//   bit 6  hex digits: row 6 adds 2, rows 7, 8 and 12 and columns 1 to 6, 8
//          and 9 add 1
//   bit 4  d, D and control bytes: rows 0 to 3 add 2, rows 8 and 12 and
//          column 4 add 1
//   bit 2  hex digits from 8 on and q to v: rows 7, 8, 12 and 14, columns 1
//          to 6, 8 and 9
.Njson_stream_unicode_classes:
    .byte 16, 16, 16, 16, 0, 0, 192, 34, 42, 0, 0, 0, 42, 0, 130, 0
    .byte 128, 34, 34, 34, 42, 162, 34, 0, 34, 34, 0, 0, 0, 0, 0, 0
// One bit for each of four blocks.
.Njson_stream_filter_bits:
    .byte 1, 2, 4, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
// 1 for the byte after a backslash in a two-byte escape, 2 for 'u'.
.Njson_stream_escape_kinds:
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0
    .byte 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0
    .byte 0, 0, 1, 0, 1, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .zero 128

// Bytes of space behind the copy of the last bytes. Do not make this less
// than 64. The last block is classified whole, up to 63 bytes behind the
// text, and a number is read up to 40 bytes behind it. The first space also
// ends the loop over the escapes of a string that the text cuts off. With a
// backslash and a letter there instead, that loop would never end. The four
// stores of the copy write 64 to 128 bytes.
.set .Njson_stream_SPACES, 128

// A rest of fewer bytes is read from the copy at once. .Njson_stream_bytes and
// the code behind it have to agree on that: the one leaves the encoding of such
// a rest to the other.
.set .Njson_stream_SHORT, 176

.text
.p2align 4

// The next offset in x\pos and its byte in w\byte.
.macro stream_take pos, byte
    ldr w\pos, [x19], #4
    ldrb w\byte, [x0, x\pos]
.endm

// A number begins at x10, which was just loaded from the offsets. They are
// known only after their block is classified, and the conversion would wait
// for that: in a text of a few bytes it is about a fifth of the time. If the
// number is the given bytes behind the start of the copy, 4096 bytes above
// x29, go on from there, since a branch does not wait. Any guess is safe: only
// the same offset in all 64 bits replaces x10. Change x14.
.macro stream_number_near skip
    sub x14, x29, x0
    add x14, x14, #1, lsl #12
    .if \skip
    add x14, x14, #\skip
    .endif
    cmp x10, x14
    b.ne 9f
    mov x10, x14
9:  ldrb w11, [x0, x10]
.endm

// Continue only with more than eight offsets left. No path takes more
// before its next check.
.macro stream_ready name
    cmp x19, x20
    b.hs .Njson_stream_\name\()_refill
.Njson_stream_\name\()_ready:
.endm

// The out-of-line part: classify more text, or read the last few tokens from
// a copy, starting at the given position.
.macro stream_ready_rest name, phase
.Njson_stream_\name\()_refill:
    bl .Njson_stream_refill
    cmp x19, x20
    b.lo .Njson_stream_\name\()_ready
    mov w13, #\phase
    b .Njson_stream_rest
.endm

// Append the string whose quotes are at x10 and x12. flag is 1 after an
// escape. Leave x10 after the closing quote.
.macro stream_span out, flag
    add x10, x10, #1
    sub x14, x12, x10
    lsl x14, x14, #1
    .if \flag
    orr x14, x14, #1
    .endif
    stp x10, x14, [\out], #16
    add x10, x12, #1
.endm

// Branch to bad unless w11 is JSON whitespace. Change x12.
.macro stream_space bad
    cmp w11, #32
    b.hi \bad
    mov x12, #0x2600
    movk x12, #1, lsl #32
    lsr x12, x12, x11
    tbz x12, #0, \bad
.endm

.macro stream_constants
    adrp x9, .Njson_stream_tables
    add x9, x9, :lo12:.Njson_stream_tables
    njson_float_constants x9, x8
    adrp x28, .Njson_stream_pairs
    add x28, x28, :lo12:.Njson_stream_pairs
.endm

// Leave the innermost container. That of the document has an end of its own.
.macro stream_pop
    sub x23, x23, #1
    extr x21, x22, x21, #1
    lsr x22, x22, #1
    cbz x23, .Njson_stream_end
.endm

// Two numbers from the offsets after x19. Number \first is followed by token
// \after and number \second by \beyond. Each has to end \gap bytes before
// that token, at the given byte. Anything but space between the two would
// have an offset of its own. Leave the values in v0, and change x10.
.macro stream_pair first, after, gap0, byte0, second, beyond, gap1, byte1, other
    ldr w26, [x19, #4 * \first]
    ldr w30, [x19, #4 * \after]
    ldr w27, [x19, #4 * \second]
    ldr w10, [x19, #4 * \beyond]
    add x26, x0, x26
    add x30, x0, x30
    add x27, x0, x27
    add x10, x0, x10
    sub x30, x30, \gap0
    sub x10, x10, \gap1
    ldrb w16, [x30]
    ldrb w17, [x10]
    cmp w16, #\byte0
    b.ne \other
    cmp w17, #\byte1
    b.ne \other
    njson_float_pair x26, x30, x27, x10, x28, x8, \other
.endm

// Four hex digits at x\at to w\out. Change v0 to v3.
.macro stream_hex at, out, bad
    ldr s0, [x\at]
    movi v1.8b, #48
    sub v1.8b, v0.8b, v1.8b
    movi v2.8b, #32
    orr v0.8b, v0.8b, v2.8b
    movi v2.8b, #97
    sub v0.8b, v0.8b, v2.8b
    movi v2.8b, #10
    cmhi v3.8b, v2.8b, v1.8b
    movi v2.8b, #6
    cmhi v2.8b, v2.8b, v0.8b
    orr v2.8b, v2.8b, v3.8b
    fmov w\out, s2
    cmn w\out, #1
    b.ne \bad
    movi v2.8b, #10
    add v0.8b, v0.8b, v2.8b
    bsl v3.8b, v1.8b, v0.8b
    fmov w\out, s3
    rev w\out, w\out
    orr w\out, w\out, w\out, lsr #4
    and w\out, w\out, #0x00ff00ff
    orr w\out, w\out, w\out, lsr #8
    and w\out, w\out, #0xffff
.endm

// A number at x10 whose first byte w11 is a digit or a sign. Append its
// bits and leave x10 after it. Up to 19 digits with a fraction or 16
// without one need no data-dependent branch beyond that distinction. An
// exponent is left to the code that reads the next byte anyway. The
// classified text leaves at least 48 readable bytes after any token.
.macro stream_number name
    cmp x4, x7
    b.hi .Njson_stream_full
    cmp w11, #45
    cset x16, eq
    add x17, x0, x10
    add x17, x17, x16
    ldp q0, q1, [x17]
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
    ldrb w15, [x17, x14]
    cmp w15, #46
    b.ne .Njson_stream_\name\()_integer
    lsl w11, w11, w14
    lsl w11, w11, #1
    clz w13, w11
    add w12, w14, w13
    cmp w12, #19
    ccmp w13, #0, #4, ls
    b.eq .Njson_stream_\name\()_exact
    // One whole digit after a zero or, from the point itself, after nothing.
    ldrb w15, [x17]
    cmp w15, #48
    ccmp w14, #1, #4, ls
    b.ne .Njson_stream_\name\()_exact
    // The conversion of njson_float: right-align the digits without the
    // point in v6:v5, join them in pairs and divide by a power of ten.
    dup v4.16b, w14
    add x15, x9, x12
    ldr q5, [x15, #272]
    ldr d6, [x15, #264]
    cmge v7.16b, v5.16b, v4.16b
    cmge v3.8b, v6.8b, v4.8b
    sub v5.16b, v5.16b, v7.16b
    sub v6.8b, v6.8b, v3.8b
    tbl v5.16b, {v0.16b, v1.16b}, v5.16b
    tbl v6.8b, {v0.16b, v1.16b}, v6.8b
    mul v5.8h, v5.8h, v19.8h
    mul v6.4h, v6.4h, v19.4h
    ushr v5.8h, v5.8h, #8
    ushr v6.4h, v6.4h, #8
    mul v5.4s, v5.4s, v20.4s
    mul v6.2s, v6.2s, v20.2s
    ushr v5.4s, v5.4s, #16
    ushr v6.2s, v6.2s, #16
    uzp1 v7.4s, v5.4s, v5.4s
    uzp2 v5.4s, v5.4s, v5.4s
    mla v5.2s, v7.2s, v21.2s
    umov w11, v6.s[1]
    fmov x15, d5
    mov w14, w15
    lsr x15, x15, #32
    madd x11, x11, x8, x14
    madd x11, x11, x8, x15
    add x12, x12, #1
    njson_float_divide x11, x13, x9, x14
.Njson_stream_\name\()_store:
    fmov x11, d0
    orr x11, x11, x16, lsl #63
    add x10, x10, x16
    add x10, x10, x12
    str x11, [x4], #8
.endm

// The out-of-line part: an integer with w14 leading digits before the
// byte w15, or a number for the exact reader.
.macro stream_number_rest name
.Njson_stream_\name\()_integer:
    sub w12, w14, #1
    cmp w12, #15
    b.hi .Njson_stream_\name\()_exact
    ldrb w12, [x17]
    cmp w12, #48
    ccmp w14, #1, #4, eq
    b.ne .Njson_stream_\name\()_exact
    add x15, x9, x14
    ldr q5, [x15, #272]
    tbl v5.16b, {v0.16b}, v5.16b
    mul v5.8h, v5.8h, v19.8h
    ushr v5.8h, v5.8h, #8
    mul v5.4s, v5.4s, v20.4s
    ushr v5.4s, v5.4s, #16
    uzp1 v7.4s, v5.4s, v5.4s
    uzp2 v5.4s, v5.4s, v5.4s
    mla v5.2s, v7.2s, v21.2s
    fmov x15, d5
    mov w12, w15
    lsr x15, x15, #32
    madd x11, x12, x8, x15
    ucvtf d0, x11
    mov w12, w14
    b .Njson_stream_\name\()_store
.Njson_stream_\name\()_exact:
    bl .Njson_stream_exact
    b .Njson_stream_\name\()_store
// An 'e' at x10 directly after a value. The last offset taken is where the
// value starts, or ends if it is a string. Take a number back. This needs
// [x19, #-4], and a refill moves the list. So every path takes the offset of
// a value after its check for more text, never before.
.Njson_stream_\name\()_exponent:
    ldur w12, [x19, #-4]
    ldrb w14, [x0, x12]
    sub w16, w14, #45
    cmp w16, #12
    b.hi .Njson_stream_bad_end
    mov x10, x12
    cmp w16, #0
    cset x16, eq
    sub x4, x4, #8
    .ifc \name, item
    // Two in a row. One alone says little about the next.
    ldr x14, [x29, #8744]
    cmp x14, x4
    cset x14, eq
    str x14, [x29, #8736]
    add x14, x4, #8
    str x14, [x29, #8744]
    .endif
    b .Njson_stream_\name\()_exact
.endm

// Write the offsets of the set bits of the next bitmap, always eight, and
// count them in x7. x26 is the offset of its block and x6 holds 1 << 63.
// stream_list_rest writes the others if there are more.
.macro stream_list_bits
    ldr x2, [x3], #8
    fmov d0, x2
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    fmov w7, s0
    rbit x2, x2
.irpc pair, 0123
    clz x9, x2
    lsr x10, x6, x9
    add w9, w9, w26
    bic x2, x2, x10
    clz x11, x2
    lsr x12, x6, x11
    add w11, w11, w26
    bic x2, x2, x12
    stp w9, w11, [x28, #8 * \pair]
.endr
.endm

.macro stream_list_rest
    add x13, x28, #32
1:  clz x9, x2
    lsr x10, x6, x9
    add w9, w9, w26
    bic x2, x2, x10
    clz x11, x2
    lsr x12, x6, x11
    add w11, w11, w26
    bic x2, x2, x12
    stp w9, w11, [x13], #8
    cbnz x2, 1b
.endm

// Like njson_block_classify, from the bytes that it left in v0 to v3, with
// the table .Njson_stream_unicode_classes in v20 and v21. The fields from
// bit 8 down go to x15, x16, x17 and x19. Change v0 to v7 and v16 to v19.
.macro stream_unicode_classify
    ushr v4.16b, v0.16b, #3
    ushr v5.16b, v1.16b, #3
    ushr v6.16b, v2.16b, #3
    ushr v7.16b, v3.16b, #3
    and v16.16b, v0.16b, v26.16b
    and v17.16b, v1.16b, v26.16b
    and v18.16b, v2.16b, v26.16b
    and v19.16b, v3.16b, v26.16b
    tbl v4.16b, {v20.16b}, v4.16b
    tbl v5.16b, {v20.16b}, v5.16b
    tbl v6.16b, {v20.16b}, v6.16b
    tbl v7.16b, {v20.16b}, v7.16b
    tbl v16.16b, {v21.16b}, v16.16b
    tbl v17.16b, {v21.16b}, v17.16b
    tbl v18.16b, {v21.16b}, v18.16b
    tbl v19.16b, {v21.16b}, v19.16b
    uhadd v4.16b, v4.16b, v16.16b
    uhadd v5.16b, v5.16b, v17.16b
    uhadd v6.16b, v6.16b, v18.16b
    uhadd v7.16b, v7.16b, v19.16b
    ushr v4.16b, v4.16b, #1
    ushr v6.16b, v6.16b, #1
    bit v4.16b, v5.16b, v27.16b
    bit v6.16b, v7.16b, v27.16b
    ushr v5.16b, v4.16b, #2
    shl v7.16b, v6.16b, #2
    bit v5.16b, v6.16b, v28.16b
    bit v4.16b, v7.16b, v28.16b
    uzp1 v6.16b, v5.16b, v4.16b
    uzp2 v7.16b, v5.16b, v4.16b
    mov v16.16b, v7.16b
    sri v16.16b, v6.16b, #4
    sli v6.16b, v7.16b, #4
    fmov x15, d16
    mov x16, v16.d[1]
    fmov x17, d6
    mov x19, v6.d[1]
.endm

// Like njson_sparse_escapes, but leave out every \uXXXX that is known to be
// valid: it lies in this block, has four digits and is neither a surrogate
// nor zero. The first escape of a string stays, and all of them if any digit
// is wrong. Count in v22 how many are left out. Change x11, x14 to x17, x19,
// x20, x30, v0 to v7 and v16 to v19.
.macro stream_unicode_escapes
    bic x14, x11, x10           // backslashes, and control bytes but space
    and x11, x11, x10           // control bytes that are space
    orr x1, x1, x14
    bic x13, x14, x7
    orr x16, x5, x13, lsl #1
    sub x16, x16, x13
    eor x16, x16, x5
    orr x15, x14, x7
    eor x15, x15, x16           // escaped bytes
    and x14, x14, x16
    lsr x7, x14, #63
    bic x9, x9, x15
    fmov d17, x9
    pmull v17.1q, v17.1d, v29.1d
    fmov x13, d17
    eor x13, x13, x6
    and x14, x14, x13           // starts of escapes in strings
    stream_unicode_classify
    and x20, x15, x19
    and x20, x20, x14, lsl #1   // the u of each code
    lsl x30, x20, #5
    sub x30, x30, x20, lsl #1   // the places of its digits
    bics xzr, x30, x16
    lsr x30, x20, #1
    csel x30, x30, xzr, eq      // its backslash, if all digits are right
    // Control bytes that were taken for backslashes.
    and x16, x14, x17
    // Surrogates: a d and then a digit from 8 on.
    and x17, x17, x20, lsl #1
    and x17, x19, x17, lsl #1
    orr x16, x16, x17, lsr #3
    // Zero, and the few codes with only 0 and 5.
    and x15, x15, x15, lsr #1
    and x15, x15, x15, lsr #2
    and x15, x20, x15, lsr #1
    orr x16, x16, x15, lsr #1
    // Those with a digit in the next block.
    orr x16, x16, #0xf800000000000000
    // The first escape or closing quote behind each opening quote, and the
    // first of the block if that starts inside a string: taking away the
    // opening quotes clears just these bits.
    bic x15, x9, x13
    orr x15, x15, x14
    and x17, x9, x13
    orr x17, x17, x6, lsr #63
    sub x17, x15, x17
    bic x17, x15, x17
    orr x16, x16, x17
    bic x30, x30, x16
    fmov d0, x30
    cnt v0.8b, v0.8b
    add v22.8b, v22.8b, v0.8b
    bic x14, x14, x30
    and x11, x11, x13
    orr x14, x14, x11
    // These bits lie inside strings, where x9 has no closing quote.
    orr x9, x9, x14
.endm

// Set some byte of out to 255 if the 64 bytes at x2 hold a quote, a backslash
// or a control byte, and all of them to 0 otherwise. Flipping bit 1 puts the
// quote directly behind the control bytes and a space out of the way. Step
// x2. Change v0 to v7.
.macro stream_filter_block out
    ldp q0, q1, [x2], #32
    ldp q2, q3, [x2], #32
    eor v4.16b, v0.16b, v20.16b
    eor v5.16b, v1.16b, v20.16b
    eor v6.16b, v2.16b, v20.16b
    eor v7.16b, v3.16b, v20.16b
    cmeq v0.16b, v0.16b, v22.16b
    cmeq v1.16b, v1.16b, v22.16b
    cmeq v2.16b, v2.16b, v22.16b
    cmeq v3.16b, v3.16b, v22.16b
    umin v4.16b, v4.16b, v5.16b
    umin v6.16b, v6.16b, v7.16b
    orr v0.16b, v0.16b, v1.16b
    orr v2.16b, v2.16b, v3.16b
    umin v4.16b, v4.16b, v6.16b
    orr v0.16b, v0.16b, v2.16b
    cmhs v4.16b, v21.16b, v4.16b
    orr \out\().16b, v0.16b, v4.16b
.endm

// The same reader for bytes, which the caller has checked to be UTF-8. A zero
// byte is a control byte like any other. An array has its length in front of
// it. A view has bit 63 set and is the address of a word with the address of
// the data, behind the length. Nothing in front of the data or behind it
// belongs to the view.
//
// json.streamBytes enters here as well, and then .Njson_stream_bytes makes the
// two checks that only its body has: the count of bytes that were checked
// before, and the encoding of the others. Anything unusual goes to that body,
// which makes all of its own checks again.
.Njson_streamBytes:
    mov x14, #2
    b 1f
.Njson_portableStreamBytes:
    mov x14, #1
1:  fmov d0, x0
    mov v0.d[1], x14
    ldur x10, [x1, #-8]
    cmp x10, #17
    b.lo .Njson_stream_body
    tbnz x0, #63, 2f
    ldur x9, [x0, #-8]
    b .Njson_stream_enter
2:  and x14, x0, #0x7fffffffffffffff
    ldur x9, [x14, #-8]
    ldr x0, [x14]
    b .Njson_stream_enter

// From here on x0 is the address of the text and x9 its length. v0 keeps the
// first argument, and in its upper half which body belongs to the call.
.p2align 4
.Njson_portableStream:
    fmov d0, x0
    ldur x9, [x0, #-8]
    ldur x10, [x1, #-8]
    cmp x10, #16
    b.lo .Njson_stream_body
.Njson_stream_enter:
    // Accept only a state that the body accepts as well. Offsets take 32
    // bits. Short remainders are not worth a window.
    ldur x11, [x2, #-8]
    ldur x12, [x3, #-8]
    ldur x13, [x4, #-8]
    cmp x11, #2
    ccmp x12, #2, #0, hs
    ccmp x13, #1, #0, hs
    b.lo .Njson_stream_body
    lsr x14, x9, #32
    cbnz x14, .Njson_stream_body
    // No single steps. Only a window with more text to follow must be longer
    // than the rest that the body saw last. The end of the text may come
    // without another byte.
    ldp x14, x16, [x1, #104]
    ldr x17, [x1, #120]
    cmp x16, #1
    ccmp x14, #0, #0, ls
    b.ne .Njson_stream_body
    ldp x5, x6, [x1]
    sub x14, x9, x5
    cmp x16, #1
    ccmp x17, x14, #0, eq
    b.hi .Njson_stream_body
    ldp x7, x8, [x1, #16]
    ldr x15, [x1, #32]
    cmp x5, x9
    b.hi .Njson_stream_body
    // The last bytes are read from a copy, unless more text follows.
    sub x14, x9, x5
    cmp x14, #.Njson_stream_SHORT
    ccmp x16, #0, #4, lo
    b.ne .Njson_stream_body
    cbz x14, .Njson_stream_body
    cmp x6, #4
    b.hi .Njson_stream_body
    cmp x7, #128
    b.hi .Njson_stream_body
    // No container kinds above the depth.
    cmp x7, #64
    b.hs 1f
    lsr x14, x8, x7
    orr x14, x14, x15
    cbnz x14, .Njson_stream_body
    b 2f
1:  cmp x7, #128
    b.eq 2f
    lsr x14, x15, x7
    cbnz x14, .Njson_stream_body
2:  // Outside a container only the start of a document is handled here. Unless
    // the copy of the last bytes has room for all of it, it may not begin with
    // a scalar. Leading space hides one from this test, which costs only time.
    cbnz x7, 3f
    cbnz x6, .Njson_stream_body
    sub x14, x9, x5
    cmp x14, #512
    ccmp x16, #0, #0, ls
    b.eq 3f
    ldrb w14, [x0, x5]
    cmp w14, #32
    b.ls 3f
    orr w14, w14, #32           // both opening brackets become 123
    cmp w14, #123
    b.ne .Njson_stream_body
3:  // Position 1 needs an array, 2 and 3 need an object.
    sub x14, x6, #1
    cmp x14, #2
    b.hi 4f
    cmp x6, #1
    cset w14, ne
    and w16, w8, #1
    cmp w14, w16
    b.ne .Njson_stream_body
4:  mov x14, v0.d[1]
    tbnz x14, #1, .Njson_stream_bytes
.Njson_stream_columns:
    ldp x14, x16, [x1, #80]
    ldr x17, [x1, #96]
    cmp x14, x11
    ccmp x16, x12, #2, ls
    ccmp x17, x13, #2, ls
    b.hi .Njson_stream_body

    stp x29, x30, [sp, #-96]!
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    sub sp, sp, #8192
    sub sp, sp, #768
    mov x29, sp
    str q0, [x29, #8752]
    stp x0, x1, [x29]
    stp x2, x3, [x29, #16]
    str x4, [x29, #32]
    mov x21, x8
    mov x22, x15
    mov x23, x7
    ldp x24, x25, [x1, #40]
    mov x10, x5
    // Column ends first, then the places of the next items.
    add x5, x2, x11, lsl #3
    sub x5, x5, #16
    add x2, x2, x14, lsl #3
    mov x15, x6
    add x6, x3, x12, lsl #3
    sub x6, x6, #16
    add x3, x3, x16, lsl #3
    add x7, x4, x13, lsl #3
    sub x7, x7, #8
    add x4, x4, x17, lsl #3
    mov w13, w15
    mov x14, #-1
    str x14, [x29, #120]
    mov x1, #1
    str x1, [x29, #8728]
    str xzr, [x29, #8736]
    str xzr, [x29, #8744]
    str x9, [x29, #8776]
    str x0, [x29, #8920]
    str xzr, [x29, #8928]
    sub x14, x9, x10
    cmp x14, #.Njson_stream_SHORT
    b.lo .Njson_stream_short
    sub x15, x9, #112
// Classify from x10 on, up to the block at x15, and start at position w13.
// The list is empty, so the first stream_ready does that and sets the
// constants. Directly after a value a separator has no offset of its own,
// except at the end of the document.
//
// That exception is a second safeguard. Only .Njson_stream_end comes here
// with position 4 and no container, and then at least six tokens follow the
// document: stream_ready promised more than eight, and no path takes more
// than three up to a closing bracket. Without the exception the first of them
// could have no offset, and .Njson_stream_end would refuse the next one.
.Njson_stream_begin:
    str x10, [x29, #8712]
    str x15, [x29, #8720]
    cmp w13, #4
    ccmp x23, #0, #4, eq
    cset x14, ne
    lsl x14, x14, #63
    stp xzr, xzr, [x29, #40]
    str x14, [x29, #56]
    str xzr, [x29, #8704]
    str xzr, [x29, #8768]
    str xzr, [x29, #8912]
    add x19, x29, #416
    sub x20, x19, #32
    cbz w13, .Njson_stream_start_value
    cmp w13, #2
    b.lo .Njson_stream_first
    b.eq .Njson_stream_member
    cmp w13, #3
    b.eq .Njson_stream_key
    b .Njson_stream_closed

.Njson_stream_start_value:
    tbnz x21, #0, .Njson_stream_value
    cbnz x23, .Njson_stream_item
    // The document itself.
    stream_ready start
    stream_take 10, 11
    cmp w11, #91
    b.eq .Njson_stream_open_array
    cmp w11, #123
    b.eq .Njson_stream_open_object
    // A scalar. Take it only from the copy of the last bytes: no more text
    // follows there, all of it is classified, and the space behind it ends a
    // token that the text cuts off. Without the copy, make one or leave. A
    // column without room is left to the body as well.
    mov w13, #0
    ldr x14, [x29, #8928]
    cbz x14, .Njson_stream_rest
    cmp w11, #34
    b.eq .Njson_stream_start_string
    sub w12, w11, #45
    cmp w12, #12
    b.hi .Njson_stream_nested
    cmp x4, x7
    b.hi .Njson_stream_leave
    stream_number_near 0
    stream_number start
// Only space may follow a scalar document. The byte directly behind a value
// has no offset, so look at it here. .Njson_stream_end finds any other. An 'e'
// belongs to a number, or the code for exponents refuses it.
.Njson_stream_after_document:
    ldrb w11, [x0, x10]
    orr w12, w11, #32
    cmp w12, #101
    b.eq .Njson_stream_start_exponent
    stream_space .Njson_stream_bad_end
    b .Njson_stream_end

.Njson_stream_start_string:
    cmp x3, x6
    b.hi .Njson_stream_leave
    ldr w12, [x19], #4
    ldrb w14, [x0, x12]
    cmp w14, #34
    b.ne .Njson_stream_start_escaped
    stream_span x3, 0
    b .Njson_stream_after_document

.Njson_stream_start_escaped:
    bl .Njson_stream_escapes
    cmp w14, #34
    b.ne .Njson_stream_bad_value
    stream_span x3, 1
    b .Njson_stream_after_document

// ---- Arrays ----
.p2align 4
.Njson_stream_item_number:
    stream_number item
.Njson_stream_after_item:
    ldrb w11, [x0, x10]
    cmp w11, #44
    b.ne .Njson_stream_item_gap
    add x10, x10, #1
.Njson_stream_item:
    stream_ready item
    mov x15, x10
    stream_take 10, 11
    mov w13, #0
    sub w12, w11, #45
    cmp w12, #12
    b.hi .Njson_stream_item_value
    // Most arrays separate all their numbers in the same way. Remember the
    // distance from the comma and take two numbers at a time with it. The
    // conversion reads 32 bytes before the end of a number.
    sub x1, x10, x15
    add x1, x1, #1
    str x1, [x29, #8728]
    cmp x10, #32
    b.lo .Njson_stream_item_number
    ldr x14, [x29, #8736]
    cbnz x14, .Njson_stream_item_general
.Njson_stream_flat:
    ldp w27, w12, [x19]
    add x26, x0, x10
    add x27, x0, x27
    add x10, x0, x12
    sub x30, x27, x1
    sub x10, x10, x1
    ldrb w16, [x30]
    ldrb w17, [x10]
    cmp w16, #44
    ccmp w17, w16, #0, eq
    b.ne .Njson_stream_flat_other
    cmp x4, x7
    b.hs .Njson_stream_flat_other
    njson_float_pair x26, x30, x27, x10, x28, x8, .Njson_stream_flat_other
    str q0, [x4], #16
    add x19, x19, #4
    stream_ready flat
    ldr w10, [x19], #4
    b .Njson_stream_flat
.Njson_stream_flat_other:
    sub x10, x26, x0
    ldrb w11, [x0, x10]
    mov w13, #0
.Njson_stream_item_value:
    sub w12, w11, #45
    cmp w12, #12
    b.ls .Njson_stream_item_number
.Njson_stream_item_other:
    cmp w11, #34
    b.ne .Njson_stream_nested
    cmp x3, x6
    b.hi .Njson_stream_full
    ldr w12, [x19], #4
    ldrb w14, [x0, x12]
    cmp w14, #34
    b.ne .Njson_stream_item_escaped
    stream_span x3, 0
    b .Njson_stream_after_item

.Njson_stream_item_escaped:
    bl .Njson_stream_escapes
    cmp w14, #34
    b.ne .Njson_stream_bad_value
    stream_span x3, 1
    b .Njson_stream_after_item

.Njson_stream_item_gap:
    cmp w11, #93
    b.ne 1f
    add x10, x10, #1
    b .Njson_stream_close
1:  orr w12, w11, #32
    cmp w12, #101
    b.eq .Njson_stream_item_exponent
    stream_space .Njson_stream_bad_end
.Njson_stream_item_closed:
    stream_take 12, 11
    cmp w11, #93
    b.ne 2f
    add x10, x12, #1
    b .Njson_stream_close
2:  cmp w11, #44
    b.ne .Njson_stream_bad_end
    add x10, x12, #1
    b .Njson_stream_item

// The last two numbers of an array had exponents. Only the general reader
// takes those, and the others would read most of a number before they give
// up. So start with it until a number comes without an exponent. An 'e' among the
// last eight bytes may belong to the number before, which costs only time.
.Njson_stream_item_general:
    cmp x4, x7
    b.hi .Njson_stream_full
    cmp w11, #45
    cset x16, eq
    bl .Njson_stream_exact
    add x14, x0, x10
    add x14, x14, x16
    add x14, x14, x12
    ldur d1, [x14, #-8]
    movi v2.8b, #101
    orr v1.4h, #32
    orr v1.4h, #32, lsl #8
    cmeq v1.8b, v1.8b, v2.8b
    fmov x14, d1
    str x14, [x29, #8736]
    b .Njson_stream_item_store

// ---- Objects ----
.p2align 4
.Njson_stream_value_number:
    stream_number value
.Njson_stream_after_value:
    ldrb w11, [x0, x10]
    cmp w11, #44
    b.ne .Njson_stream_value_gap
    add x10, x10, #1
.Njson_stream_key:
    stream_ready key
    stream_take 10, 11
    mov w13, #3
    cmp w11, #34
    b.ne .Njson_stream_leave
.Njson_stream_key_string:
    cmp x2, x5
    b.hi .Njson_stream_full
    ldr w12, [x19], #4
    ldrb w14, [x0, x12]
    cmp w14, #34
    b.ne .Njson_stream_key_escaped
    stream_span x2, 0
.Njson_stream_after_key:
    ldrb w11, [x0, x10]
    cmp w11, #58
    b.ne .Njson_stream_key_gap
    add x10, x10, #1
.Njson_stream_value:
    stream_ready value
    stream_take 10, 11
    mov w13, #0
    cmp w11, #34
    b.ne 1f
    cmp x3, x6
    b.hi .Njson_stream_full
    ldr w12, [x19], #4
    ldrb w14, [x0, x12]
    cmp w14, #34
    b.ne .Njson_stream_value_escaped
    stream_span x3, 0
    b .Njson_stream_after_value
1:  sub w12, w11, #45
    cmp w12, #12
    b.ls .Njson_stream_value_number

// Anything but a string or number, in either container or outside of them.
.Njson_stream_nested:
    cmp w11, #91
    b.eq .Njson_stream_open_array
    cmp w11, #123
    b.eq .Njson_stream_open_object
    ldr w12, [x0, x10]
    ldr w14, .Njson_stream_null
    cmp w12, w14
    b.ne 1f
    ldr x14, [x29, #8]
    ldr x12, [x14, #72]
    add x12, x12, #1
    str x12, [x14, #72]
    b 3f
1:  ldr w14, .Njson_stream_true
    cmp w12, w14
    b.ne 2f
    ldr x14, [x29, #8]
    ldr x12, [x14, #56]
    add x12, x12, #1
    str x12, [x14, #56]
    b 3f
2:  cmp w11, #102
    b.ne .Njson_stream_leave
    add x10, x10, #1
    ldr w12, [x0, x10]
    sub x10, x10, #1
    ldr w14, .Njson_stream_alse
    cmp w12, w14
    b.ne .Njson_stream_leave
    ldr x14, [x29, #8]
    ldr x12, [x14, #64]
    add x12, x12, #1
    str x12, [x14, #64]
    add x10, x10, #1
3:  add x10, x10, #4
    tbnz x21, #0, .Njson_stream_after_value
    cbnz x23, .Njson_stream_after_item
    b .Njson_stream_after_document
.p2align 2
.Njson_stream_null:
    .word 0x6c6c756e
.Njson_stream_true:
    .word 0x65757274
.Njson_stream_alse:
    .word 0x65736c61

.Njson_stream_value_escaped:
    bl .Njson_stream_escapes
    cmp w14, #34
    b.ne .Njson_stream_bad_value
    stream_span x3, 1
    b .Njson_stream_after_value

.Njson_stream_key_escaped:
    bl .Njson_stream_escapes
    cmp w14, #34
    b.ne .Njson_stream_bad_string_key
    stream_span x2, 1
    b .Njson_stream_after_key

.Njson_stream_key_gap:
    stream_space .Njson_stream_bad_key
    stream_take 12, 11
    cmp w11, #58
    b.ne .Njson_stream_bad_key
    add x10, x12, #1
    b .Njson_stream_value

.Njson_stream_value_gap:
    cmp w11, #125
    b.ne 1f
    add x10, x10, #1
    b .Njson_stream_close_object
1:  orr w12, w11, #32
    cmp w12, #101
    b.eq .Njson_stream_value_exponent
    stream_space .Njson_stream_bad_end
.Njson_stream_value_closed:
    stream_take 12, 11
    cmp w11, #125
    b.ne 2f
    add x10, x12, #1
    b .Njson_stream_close_object
2:  cmp w11, #44
    b.ne .Njson_stream_bad_end
    add x10, x12, #1
    b .Njson_stream_key

// ---- Nesting ----
.Njson_stream_open_array:
    cmp x23, #128
    b.hs .Njson_stream_leave
    add x23, x23, #1
    add x25, x25, #1
    extr x22, x22, x21, #63
    lsl x21, x21, #1
    add x10, x10, #1
.Njson_stream_first:
    stream_ready first
    stream_take 10, 11
    mov w13, #1
    str x10, [x29, #120]
    cmp w11, #93
    b.ne .Njson_stream_first_item
    add x10, x10, #1
    b .Njson_stream_close
.Njson_stream_first_item:
    sub w12, w11, #45
    cmp w12, #12
    b.hi .Njson_stream_item_other
    cmp x23, #1
    b.ne .Njson_stream_item_number
    // The document is an array, and may be short enough for the copy.
    stream_number_near 1
    b .Njson_stream_item_number

.Njson_stream_open_object:
    cmp x23, #128
    b.hs .Njson_stream_leave
    add x23, x23, #1
    add x24, x24, #1
    extr x22, x22, x21, #63
    lsl x21, x21, #1
    orr x21, x21, #1
    add x10, x10, #1
.Njson_stream_member:
    stream_ready member
    stream_take 10, 11
    mov w13, #2
    str x10, [x29, #120]
    cmp w11, #34
    b.eq .Njson_stream_key_string
    cmp w11, #125
    b.ne .Njson_stream_leave
    add x10, x10, #1
// The next offset after a closing bracket is the next token's. Objects and
// arrays close apart, since only an array can be followed by a row.
.Njson_stream_close_object:
    stream_pop
    stream_ready close_object
    tbz x21, #0, .Njson_stream_item_closed
    b .Njson_stream_value_closed
.Njson_stream_close:
    stream_pop
    stream_ready close
    tbnz x21, #0, .Njson_stream_value_closed
    // The conversion of rows reads 32 bytes before the end of a number.
    cmp x10, #32
    b.lo .Njson_stream_item_closed

// Rows of two numbers, as in "],[1.5,2.5],[3.5,4.5]". The offsets are
// those of ',', '[', both numbers and whatever follows the next ']'. Nothing
// but space can hide between two offsets, and a byte directly after a number
// has none. So a comma at the usual distance before the second number ends
// the first, and a ']' right before the next offset ends the second.
// Anything else takes the ordinary way, starting over at the comma.
.Njson_stream_rows:
    ldp w11, w12, [x19]
    ldp w26, w27, [x19, #8]
    ldr w10, [x19, #16]
    add x26, x0, x26
    add x27, x0, x27
    add x10, x0, x10
    ldrb w11, [x0, x11]
    ldrb w12, [x0, x12]
    sub x30, x27, x1
    ldrb w16, [x30]
    ldrb w17, [x10, #-1]!
    add w11, w11, w12, lsl #8
    add w16, w16, w17, lsl #8
    mov w12, #0x5b2c            // ",[" and then ",]"
    cmp w11, w12
    add w12, w12, #0x200
    ccmp w16, w12, #0, eq
    b.ne .Njson_stream_rows_three
    cmp x4, x7
    b.hs .Njson_stream_rows_other
    njson_float_pair x26, x30, x27, x10, x28, x8, .Njson_stream_rows_other
    str q0, [x4], #16
    add x25, x25, #1
    ldr w10, [x19, #16]!
    stream_ready rows
    b .Njson_stream_rows

// Two rows of three numbers make three pairs. They take ten offsets and the
// one after, more than stream_ready promises.
.Njson_stream_rows_three:
    add x11, x19, #8
    cmp x11, x20
    b.hs .Njson_stream_rows_other
    add x11, x4, #40
    cmp x11, x7
    b.hi .Njson_stream_rows_other
    ldp w11, w12, [x19]
    ldp w13, w14, [x19, #20]
    ldrb w11, [x0, x11]
    ldrb w12, [x0, x12]
    ldrb w13, [x0, x13]
    ldrb w14, [x0, x14]
    add w11, w11, w12, lsl #8
    add w13, w13, w14, lsl #8
    mov w12, #0x5b2c
    cmp w11, w12
    ccmp w13, w12, #0, eq
    b.ne .Njson_stream_rows_other
    stream_pair 2, 3, x1, 44, 3, 4, x1, 44, .Njson_stream_rows_other
    mov v22.16b, v0.16b
    stream_pair 4, 5, #1, 93, 7, 8, x1, 44, .Njson_stream_rows_other
    mov v23.16b, v0.16b
    stream_pair 8, 9, x1, 44, 9, 10, #1, 93, .Njson_stream_rows_other
    stp q22, q23, [x4]
    str q0, [x4, #32]
    add x4, x4, #48
    add x25, x25, #2
    ldr w10, [x19, #40]!
    stream_ready rows_three
    b .Njson_stream_rows_three
.Njson_stream_rows_other:
    // Only space lies between the last row and the next offset.
    ldr w10, [x19]
    b .Njson_stream_item_closed

// Entry directly after a value of any kind.
.Njson_stream_closed:
    stream_ready closed
    cbz x23, .Njson_stream_end
    // Here no offset of a number precedes an 'e'.
    ldrb w11, [x0, x10]
    orr w11, w11, #32
    cmp w11, #101
    b.eq .Njson_stream_bad_end
    tbz x21, #0, .Njson_stream_after_item
    b .Njson_stream_after_value

// ---- Strings with escapes ----
// x10 = opening quote, x12 = first special byte, w14 = that byte. Return
// with the closing quote in x12 and 34 in w14, or any other w14 if the
// body has to look at the string. Change x11 to x17, v0 to v3.
//
// A string that the end of the text cuts off has no closing quote. Then the
// loop takes the first of the equal offsets behind the copy, and the space
// there ends it, being neither a quote nor a backslash. Nothing else would:
// a refill only appends the same offset again. See .Njson_stream_SPACES.
.Njson_stream_escapes:
    str x30, [x29, #144]
1:  cmp w14, #92
    b.ne 5f
    add x13, x0, x12
    ldrb w14, [x13, #1]
    adrp x15, .Njson_stream_escape_kinds
    add x15, x15, :lo12:.Njson_stream_escape_kinds
    ldrb w14, [x15, x14]
    cmp w14, #1
    b.ne 3f
2:  cmp x19, x20
    b.hs 6f
    stream_take 12, 14
    cmp w14, #34
    b.ne 1b
    ldr x30, [x29, #144]
    ret
3:  cmp w14, #2
    b.ne 5f
    add x15, x13, #2
    stream_hex 15, 14, 5f
    cbz w14, 5f
    lsr w15, w14, #10
    cmp w15, #55
    b.eq 5f
    cmp w15, #54
    b.eq 8f
    // Many of these in a window start the loop that checks them with masks.
    ldr x11, [x29, #8912]
    add x11, x11, #1
    str x11, [x29, #8912]
    b 2b
8:  // A high surrogate. Its low half is the next escape.
    ldrh w14, [x13, #6]
    mov w15, #0x755c
    cmp w14, w15
    b.ne 5f
    add x15, x13, #8
    stream_hex 15, 14, 5f
    lsr w15, w14, #10
    cmp w15, #55
    b.ne 5f
    cmp x19, x20
    b.hs 7f
4:  add x19, x19, #4
    b 2b
5:  mov w14, #0
    ldr x30, [x29, #144]
    ret
6:  bl .Njson_stream_refill
    cmp x19, x20
    b.lo 2b
    b 5b
7:  bl .Njson_stream_refill
    cmp x19, x20
    b.lo 4b
    b 5b

// ---- More text ----
    stream_ready_rest start, 0
    stream_ready_rest item, 0
.Njson_stream_flat_refill:
    // x10 is the address of the comma before the next number.
    sub x10, x10, x0
    add x10, x10, #1
    bl .Njson_stream_refill
    cmp x19, x20
    b.lo .Njson_stream_flat_ready
    mov w13, #0
    b .Njson_stream_rest
    stream_ready_rest key, 3
    stream_ready_rest value, 0
    stream_ready_rest first, 1
    stream_ready_rest member, 2
    stream_ready_rest close, 4
    stream_ready_rest close_object, 4
    stream_ready_rest rows, 4
    stream_ready_rest rows_three, 4
    stream_ready_rest closed, 4

// ---- Numbers ----
    stream_number_rest item
    stream_number_rest value
    stream_number_rest start

// x10 = token, x16 = 1 after a sign. Return the magnitude in d0 and its
// length in x12, or leave for the body.
.Njson_stream_exact:
    stp x30, x16, [x29, #144]
    add x26, x0, x10
    add x26, x26, x16
    adrp x27, .Njson_stream_scales
    add x27, x27, :lo12:.Njson_stream_scales
    njson_float_any x26, x9, x8, x27, .Njson_stream_careful, .Njson_stream_decimal
.Njson_stream_any:
    njson_float_any_finish .Njson_stream_edge
.Njson_stream_decided:
    ldp x30, x16, [x29, #144]
    // A second exponent would come back here forever.
    ldrb w13, [x26, x12]
    orr w13, w13, #32
    cmp w13, #101
    b.eq .Njson_stream_bad_value
    ret
.Njson_stream_careful:
    njson_float_any_careful x27, .Njson_stream_decimal
    b .Njson_stream_any
.Njson_stream_edge:
    njson_float_any_edge .Njson_stream_decimal
    b .Njson_stream_decided

// Everything else goes to the exact reader in the body. It wants a string,
// so bytes leave for their own body in front of this number. So does a number
// outside of containers: it may end with the text, which is refused below.
.Njson_stream_decimal:
    cbz x23, .Njson_stream_bad_value
    ldr x16, [x29, #8760]
    cbnz x16, .Njson_stream_bad_value
    ldr x16, [x29, #152]
    stp x2, x3, [x29, #64]
    stp x4, x5, [x29, #80]
    stp x6, x7, [x29, #96]
    str x10, [x29, #112]
    ldr x0, [x29]
    add x1, x10, x16
    bl .Njson_portableNumber
    fmov d0, x0
    mov x12, x1
    mov x11, x0
    ldp x0, x1, [x29]
    ldp x2, x3, [x29, #64]
    ldp x4, x5, [x29, #80]
    ldp x6, x7, [x29, #96]
    ldr x10, [x29, #112]
    ldp x30, x16, [x29, #144]
    ldr x1, [x29, #8728]
    stream_constants
    // Malformed, infinite or at the very end of the text.
    ldur x13, [x0, #-8]
    ldr x0, [x29, #8920]
    cbz x12, .Njson_stream_bad_value
    cmp x12, x13
    b.hs .Njson_stream_bad_value
    // A second exponent would come back here forever.
    ldrb w13, [x0, x12]
    orr w13, w13, #32
    cmp w13, #101
    b.eq .Njson_stream_bad_value
    lsr x11, x11, #52
    cmp x11, #2047
    b.hs .Njson_stream_bad_value
    sub x12, x12, x10
    sub x12, x12, x16
    ret

// ---- Leaving ----
.Njson_stream_bad_key:
    // The key only counts with its colon. Take it back.
    ldr x10, [x2, #-16]!
    sub x10, x10, #1
.Njson_stream_bad_string_key:
    mov w13, #3
    b 1f
.Njson_stream_bad_value:
    mov w13, #0
    // The first token of a container has a position of its own.
1:  ldr x14, [x29, #120]
    cmp x14, x10
    b.ne .Njson_stream_rest
    and w13, w21, #1
    add w13, w13, #1
    b .Njson_stream_rest
.Njson_stream_bad_end:
    mov w13, #4
    b .Njson_stream_leave

// The document is closed at x10. Return 1 if nothing but space follows.
.Njson_stream_end:
    mov w13, #4
    ldr x17, [x29, #8928]
    cbz x17, .Njson_stream_rest
    // Behind a closed document every byte but space has an offset.
    ldr w12, [x19]
    cmp x12, x17
    b.lo .Njson_stream_leave
    mov x10, x17
    mov w13, #5
    mov w12, #1
    b .Njson_stream_store

// The classified text ran out at x10, and position w13 comes next. Go on in
// the copy, unless this is the copy, more text follows or too much is left.
.Njson_stream_rest:
    ldr x14, [x29, #8928]
    cbnz x14, .Njson_stream_leave
    ldr x14, [x29, #8]
    ldr x14, [x14, #112]
    cbnz x14, .Njson_stream_leave
    ldr x9, [x29, #8776]
    sub x14, x9, x10
    sub x15, x14, #1
    cmp x15, #512
    b.hs .Njson_stream_leave

// Read the last x14 bytes from a copy in the upper part of the offsets, with
// space behind it. Only bytes of the text are read. x0 moves with the copy,
// so each offset stays what it is in the document of x9 bytes. 1 to 512 bytes
// are classified in one window and need at most 2112 bytes of offsets, those
// of the space included. Keep w13.
.macro stream_copy checked
    add x11, x0, x10
    add x12, x11, x14           // ends of the text and of the copy
    add x15, x29, #1, lsl #12
    sub x0, x15, x10
    add x16, x15, x14
    str x0, [x29, #8920]
    str x9, [x29, #8928]
    // The distance from a comma was measured in front of the copy.
    mov x17, #1
    str x17, [x29, #8728]
    movi v4.16b, #32
    subs x17, x14, #64
    b.lo 2f
    .if \checked
    movi v5.16b, #0
    .endif
1:  ldp q0, q1, [x11], #32
    ldp q2, q3, [x11], #32
    stp q0, q1, [x15], #32
    stp q2, q3, [x15], #32
    .if \checked
    orr v0.16b, v0.16b, v1.16b
    orr v2.16b, v2.16b, v3.16b
    orr v5.16b, v5.16b, v0.16b
    orr v5.16b, v5.16b, v2.16b
    .endif
    subs x17, x17, #64
    b.hs 1b
    ldp q0, q1, [x12, #-64]
    ldp q2, q3, [x12, #-32]
    stp q0, q1, [x16, #-64]
    stp q2, q3, [x16, #-32]
    .if \checked
    orr v0.16b, v0.16b, v1.16b
    orr v2.16b, v2.16b, v3.16b
    orr v5.16b, v5.16b, v0.16b
    orr v5.16b, v5.16b, v2.16b
    .endif
    b 7f
2:  tbz x14, #5, 3f
    ldp q0, q1, [x11]
    ldp q2, q3, [x12, #-32]
    stp q0, q1, [x15]
    stp q2, q3, [x16, #-32]
    .if \checked
    orr v0.16b, v0.16b, v1.16b
    orr v2.16b, v2.16b, v3.16b
    orr v5.16b, v0.16b, v2.16b
    .endif
    b 7f
3:  tbz x14, #4, 4f
    ldr q0, [x11]
    ldr q1, [x12, #-16]
    str q0, [x15]
    str q1, [x16, #-16]
    .if \checked
    orr v5.16b, v0.16b, v1.16b
    .endif
    b 7f
4:  tbz x14, #3, 5f
    ldr x11, [x11]
    ldur x12, [x12, #-8]
    str x11, [x15]
    stur x12, [x16, #-8]
    .if \checked
    orr x11, x11, x12
    fmov d5, x11
    .endif
    b 7f
5:  tbz x14, #2, 6f
    ldr w11, [x11]
    ldur w12, [x12, #-4]
    str w11, [x15]
    stur w12, [x16, #-4]
    .if \checked
    orr w11, w11, w12
    fmov s5, w11
    .endif
    b 7f
6:  lsr x17, x14, #1
    ldrb w1, [x11, x17]
    ldrb w11, [x11]
    ldurb w12, [x12, #-1]
    strb w11, [x15]
    strb w1, [x15, x17]
    sturb w12, [x16, #-1]
    .if \checked
    orr w11, w11, w12
    orr w11, w11, w1
    fmov s5, w11
    .endif
7:  stp q4, q4, [x16]
    stp q4, q4, [x16, #32]
    stp q4, q4, [x16, #.Njson_stream_SPACES - 64]
    stp q4, q4, [x16, #.Njson_stream_SPACES - 32]
    sub x15, x14, #1
    and x15, x15, #-64
    add x15, x15, x10
.endm

.Njson_stream_short:
    ldr x17, [x29, #8760]
    tbnz x17, #2, .Njson_stream_copy_checked
.Njson_stream_copy:
    stream_copy 0
    b .Njson_stream_begin

// The same copy, which also collects the bits of all bytes in v5. If one is
// not ASCII, check the copy and 32 bytes of the space behind it, which do not
// change the answer. .Uvalidate changes x0, x10, x11, x13 and vectors. For
// invalid text leave the state as it was: the body finds the place.
.Njson_stream_copy_checked:
    stream_copy 1
    umaxv b5, v5.16b
    fmov w11, s5
    tbz w11, #7, .Njson_stream_begin
    mov x26, x2
    mov x27, x10
    mov w28, w13
    add x1, x29, #1, lsl #12
    add x2, x14, #32
    mov x12, #0
    bl .Uvalidate
    mov x11, x0
    mov x2, x26
    mov x10, x27
    mov w13, w28
    ldr x0, [x29, #8920]
    cbnz x11, .Njson_stream_begin
    mov w12, #0
    ldr x1, [x29, #8]
    ldp x14, x15, [x29, #16]
    ldr x16, [x29, #32]
    b .Njson_stream_unwind

// Store position w13 with the cursor x10 and continue in the body.
.Njson_stream_leave:
    mov w12, #0
    b .Njson_stream_store
// A column has no room for the item at x10.
.Njson_stream_full:
    mov w12, #2
.Njson_stream_store:
    ldr x1, [x29, #8]
    str xzr, [x1, #120]
    // json.streamBytes has checked the whole text. Count what is left of it.
    ldr x14, [x29, #8760]
    tbz x14, #1, 1f
    ldr x14, [x29, #8776]
    subs x14, x14, x10
    csel x14, x14, xzr, hs
    str x14, [x1, #128]
1:  stp x10, x13, [x1]
    stp x23, x21, [x1, #16]
    stp x22, x24, [x1, #32]
    str x25, [x1, #48]
    ldp x14, x15, [x29, #16]
    ldr x16, [x29, #32]
    sub x2, x2, x14
    sub x3, x3, x15
    sub x4, x4, x16
    lsr x2, x2, #3
    lsr x3, x3, #3
    lsr x4, x4, #3
    stp x2, x3, [x1, #80]
    str x4, [x1, #96]
.Njson_stream_unwind:
    mov x2, x14
    mov x3, x15
    mov x4, x16
    ldr q0, [x29, #8752]
    add sp, sp, #768
    add sp, sp, #8192
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp x29, x30, [sp], #96
    cbz w12, .Njson_stream_body
    mov w0, w12
    ret
.Njson_stream_body:
    fmov x0, d0
    mov x14, v0.d[1]
    cbnz x14, 1f
    b .Njson_portableStream_body
1:  tbnz x14, #1, 2f
    b .Njson_portableStreamBytes_body
2:  b .Njson_streamBytes_body

// What json.streamBytes checks besides, for a text of x9 bytes at x0 that is
// read from x5 on, with x5 <= x9. state[16] counts the bytes from there on
// that an earlier call has checked. Leave a window that more text follows to
// the body: it may end inside a character, and would then be read twice. For a
// long text, leave a first byte that is zero or not ASCII there too. The body
// stops in front of a zero byte and does not count it as checked. It looks at
// any other character alone before it reads on, so that a bad one costs little
// however often it is met.
//
// .Uscan_plain returns the answer in x0. It changes x0 to x2, x9 to x14 and
// vectors, but not x3 to x8 and x15 to x17.
.Njson_stream_bytes:
    ldr x16, [x1, #112]
    cbnz x16, .Njson_stream_body
    ldr x16, [x1, #128]
    sub x17, x9, x5
    subs x14, x17, x16
    b.lo .Njson_stream_body
    b.eq .Njson_stream_columns
    add x16, x16, x5
    ldrb w10, [x0, x16]
    // The copy of a short rest shows whether it is ASCII. That checks again
    // what an earlier call has checked, which is little. But the body stops
    // in front of a zero byte here, and of 0x80 to 0xbf: then the count is
    // wrong and ends inside a character, or the text is invalid.
    cmp x17, #.Njson_stream_SHORT
    b.hs 1f
    cbz w10, .Njson_stream_body
    lsr w14, w10, #6
    cmp w14, #2
    b.eq .Njson_stream_body
    mov x14, #6
    mov v0.d[1], x14
    b .Njson_stream_columns
1:  sub w10, w10, #1
    cmp w10, #126
    b.hi .Njson_stream_body
    mov x17, x14
    fmov x14, d0
    stp x0, x1, [sp, #-48]!
    stp x2, x9, [sp, #16]
    stp x14, x30, [sp, #32]
    mov x9, x0
    mov x1, x16
    mov x11, x17
    bl .Uscan_plain
    mov x16, x0
    ldp x14, x30, [sp, #32]
    ldp x2, x9, [sp, #16]
    ldp x0, x1, [sp], #48
    fmov d0, x14
    mov x14, #2
    mov v0.d[1], x14
    cbz x16, .Njson_stream_body
    ldur x11, [x2, #-8]
    ldur x12, [x3, #-8]
    ldur x13, [x4, #-8]
    b .Njson_stream_columns

// ---- Classification ----
// Keep the offsets from x19 on, at most eight, and append those of the
// next windows until there are more than eight or the text runs out. Set
// x19 and x20. Change x11 to x17, x26, x27 and v0 to v31 except for v8 to
// v15, and restore the number constants.
//
// One loop finds the tokens of each block and another writes the offsets.
// Together they would wait for each other: the loops overlap better with
// themselves than one long body does.
.p2align 4
.Njson_stream_refill:
    stp x2, x3, [x29, #64]
    stp x4, x5, [x29, #80]
    stp x6, x7, [x29, #96]
    stp x10, x30, [x29, #128]
    ldp q0, q1, [x19]
    ldr x26, [x29, #8712]
    ldr x27, [x29, #8720]
    add x28, x20, #32
    sub x28, x28, x19
    add x19, x29, #416
    stp q0, q1, [x19]
    add x28, x28, x19
    adrp x1, .Njson_stream_classes
    add x1, x1, :lo12:.Njson_stream_classes
    njson_block_setup x1
.Njson_stream_window:
    subs x4, x27, x26
    b.lo .Njson_stream_refilled
    lsr x4, x4, #6
    add x4, x4, #1
    mov x6, #32
    cmp x4, x6
    csel x4, x4, x6, lo
    add x2, x0, x26
    add x3, x29, #160
    add x4, x3, x4, lsl #3
    ldp x6, x7, [x29, #40]
    ldr x8, [x29, #56]
    // So does long plain text. Another loop passes over it faster.
    ldr x1, [x29, #8768]
    cbnz x1, .Njson_stream_filter
.Njson_stream_ordinary:
    // And so does text in which most characters are \uXXXX. With fewer than
    // four to a block the masks cost about as much as they save.
    ldr x1, [x29, #8912]
    str xzr, [x29, #8912]
    cmp x1, #128
    b.hs .Njson_stream_classify_unicode
    // Text with escapes tends to come in stretches. Start with the loop that
    // the last window ended in.
    ldr x1, [x29, #8704]
    cbnz x1, .Njson_stream_classify_escapes
.p2align 4
.Njson_stream_classify:
    njson_block_classify x2, x9, x10, x11, x12, x13
    eor x13, x13, x6            // from an opening quote to its closing one
    and x14, x11, x13
    orr x14, x14, x7
    cbnz x14, .Njson_stream_classify_escapes
    njson_sparse_tokens
    add x2, x2, #64
    str x10, [x3], #8
    cmp x3, x4
    b.ne .Njson_stream_classify
    b .Njson_stream_classified
// The same without a branch on the content. Classify the block again if the
// first loop stopped at it. x1 stays zero if no block needs this loop.
.p2align 4
.Njson_stream_classify_escapes:
    mov x1, #0
    mov x5, #0xaaaaaaaaaaaaaaaa
1:  njson_block_classify x2, x9, x10, x11, x12
    njson_sparse_escapes x1
    njson_sparse_tokens
    add x2, x2, #64
    str x10, [x3], #8
    cmp x3, x4
    b.ne 1b
    b .Njson_stream_classified
// The same for text with many \uXXXX. All of it is local to a block: an
// escape that may end in the next one keeps its offset.
.p2align 4
.Njson_stream_classify_unicode:
    mov x1, #0
    mov x5, #0xaaaaaaaaaaaaaaaa
    adrp x15, .Njson_stream_unicode_classes
    add x15, x15, :lo12:.Njson_stream_unicode_classes
    ldp q20, q21, [x15]
    movi v22.2d, #0
1:  njson_block_classify x2, x9, x10, x11, x12
    stream_unicode_escapes
    njson_sparse_tokens
    add x2, x2, #64
    str x10, [x3], #8
    cmp x3, x4
    b.ne 1b
    uaddlv h0, v22.8b
    fmov w14, s0
    str x14, [x29, #8912]
.Njson_stream_classified:
    str x1, [x29, #8704]
    stp x6, x7, [x29, #40]
    str x8, [x29, #56]

    // Write the offsets of the set bits, always eight, and step by the
    // real count.
    add x3, x29, #160
    mov x6, #0x8000000000000000
.p2align 4
.Njson_stream_list:
    stream_list_bits
    cmp w7, #8
    b.hi .Njson_stream_list_more
.Njson_stream_listed:
    add x28, x28, x7, lsl #2
    add x26, x26, #64
    cmp x3, x4
    b.ne .Njson_stream_list
    // Long strings are likely to go on behind the window.
    ldr x14, [x29, #40]
    cbnz x14, .Njson_stream_count
.Njson_stream_window_end:
    add x19, x29, #416
    sub x20, x28, #32
    cmp x19, x20
    b.hs .Njson_stream_window
.Njson_stream_refilled:
    str x26, [x29, #8712]
    add x19, x29, #416
    // Behind the tokens of the copy follow sixteen times the offset of the
    // first space. No position takes a space, so whoever runs out of tokens
    // leaves with the cursor at the end of the text or before. stream_ready
    // then always holds, and the copy is never classified again. A number
    // between two of these offsets would end before it starts, which the
    // conversion of pairs refuses. Larger offsets could pass 32 bits.
    ldr x14, [x29, #8928]
    cbz x14, 1f
    dup v0.4s, w14
    stp q0, q0, [x28]
    stp q0, q0, [x28, #32]
    add x28, x28, #64
1:  sub x20, x28, #32
    ldp x2, x3, [x29, #64]
    ldp x4, x5, [x29, #80]
    ldp x6, x7, [x29, #96]
    ldp x10, x30, [x29, #128]
    ldr x1, [x29, #8728]
    stream_constants
    ret
.Njson_stream_list_more:
    stream_list_rest
    b .Njson_stream_listed

// Filter the next window if ten blocks or more of this one have no offset,
// which is about where it starts to pay. Only the last window is shorter.
.Njson_stream_count:
    movi v0.2d, #0
.irp at, 160, 192, 224, 256, 288, 320, 352, 384
    ldp q1, q2, [x29, #\at]
    cmeq v1.2d, v1.2d, #0
    cmeq v2.2d, v2.2d, #0
    add v0.2d, v0.2d, v1.2d
    add v0.2d, v0.2d, v2.2d
.endr
    addp d0, v0.2d
    fmov x14, d0
    cmn x14, #10
    cset x14, le
    str x14, [x29, #8768]
    b .Njson_stream_window_end

// The same for a window with long strings. A block without quotes, backslashes
// and control bytes that starts inside a string has no tokens, and no state
// changes in it: x6 stays all ones and bit 63 of x8 zero. Only x7 ends there.
// One loop flags the other blocks without a branch on the content, and the
// next one classifies only those. So nothing has to predict where such a
// stretch begins or ends, as a branch for each block would.
//
// x17 = one bit for each flagged block that is left, x30 = the first block,
// x2 = the next block in the text, x20 = place for its offset.
.p2align 4
.Njson_stream_filter:
    // The last window is a short one.
    sub x14, x4, x3
    cmp x14, #256
    b.ne .Njson_stream_ordinary
    movi v20.16b, #2
    movi v21.16b, #32
    movi v22.16b, #92
    adrp x14, .Njson_stream_filter_bits
    ldr q23, [x14, :lo12:.Njson_stream_filter_bits]
    mov x30, x2
    add x13, x2, #2048
    mov w17, #0
.Njson_stream_filter_group:
    stream_filter_block v16
    stream_filter_block v17
    stream_filter_block v18
    stream_filter_block v19
    umaxp v16.16b, v16.16b, v17.16b
    umaxp v18.16b, v18.16b, v19.16b
    umaxp v16.16b, v16.16b, v18.16b
    umaxp v16.16b, v16.16b, v16.16b
    umaxp v16.8b, v16.8b, v16.8b    // a byte for each block
    and v16.8b, v16.8b, v23.8b
    addv b16, v16.8b
    fmov w14, s16
    extr w17, w14, w17, #4
    cmp x2, x13
    b.ne .Njson_stream_filter_group
    mov x2, x30
    add x20, x29, #8192
    add x20, x20, #592
    mov x1, #0
    mov x5, #0xaaaaaaaaaaaaaaaa
    cbz w17, .Njson_stream_filter_end
.p2align 4
.Njson_stream_filter_next:
    rbit w13, w17
    clz w13, w13
    sub w14, w17, #1
    and w15, w17, w14
    add x13, x30, x13, lsl #6
    // Blocks in between are skipped inside a string. Anywhere else, as in a
    // long row of numbers, take the first of them instead.
    cmp x13, x2
    csinv x14, xzr, x6, eq
    cbnz x14, .Njson_stream_filter_classify
    csel x7, x7, xzr, eq
    mov w17, w15
    mov x2, x13
.Njson_stream_filter_classify:
    sub x14, x2, x0
    str w14, [x20], #4
    njson_block_classify x2, x9, x10, x11, x12
    njson_sparse_escapes x1
    njson_sparse_tokens
    add x2, x2, #64
    str x10, [x3], #8
    cbnz w17, .Njson_stream_filter_next
.Njson_stream_filter_end:
    add x13, x30, #2048
    cmp x13, x2
    csinv x14, xzr, x6, eq
    cbnz x14, .Njson_stream_filter_classify
    csel x7, x7, xzr, eq
    str x1, [x29, #8704]
    stp x6, x7, [x29, #40]
    str x8, [x29, #56]
    sub x30, x13, x0
    add x17, x29, #8192
    add x17, x17, #592
    mov x4, x3
    add x3, x29, #160
    sub x14, x4, x3
    cmp x14, #176               // 22 bitmaps, 10 blocks without one
    cset x14, ls
    str x14, [x29, #8768]
    mov x6, #0x8000000000000000
    cmp x3, x4
    b.eq .Njson_stream_filter_done
.p2align 4
.Njson_stream_filter_list:
    ldr w26, [x17], #4
    stream_list_bits
    cmp w7, #8
    b.hi .Njson_stream_filter_more
.Njson_stream_filter_listed:
    add x28, x28, x7, lsl #2
    cmp x3, x4
    b.ne .Njson_stream_filter_list
.Njson_stream_filter_done:
    mov x26, x30
    b .Njson_stream_window_end
.Njson_stream_filter_more:
    stream_list_rest
    b .Njson_stream_filter_listed
