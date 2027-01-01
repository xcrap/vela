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
// The portable body handles everything unusual: corrupt state, columns too
// small for one item, malformed input, a scalar document and the last bytes
// of the text. The state words have the same meaning on both sides, so the
// kernel stores them and branches to the body from any token boundary.
//
// Registers of the walker:
//   x0  document             x19 next token offset
//   x2  next key word        x20 first offset of the last eight, the end of
//   x3  next string word         a safe run
//   x4  next number          x21, x22 container kinds, innermost in bit 0
//   x5  last place for a key x23 depth
//   x6  same for strings     x24, x25 objects and arrays
//   x7  end of numbers       x26 bytes classified so far
//   x8  10^8, x9 tables      x27 end of bytes that can be classified
//   x10 cursor or token      x28 end of the offsets
//   x11 to x17, v0 to v7 scratch, v16 to v21 number constants
//
// Frame, from x29 after the saved registers:
//   0 arguments x0 to x4, 40 in-string mask, 48 escape carry, 56 bytes
//   ending a value, 64 spilled x2 to x10 and x30, 144 return address and
//   sign of slow paths, 160 token bitmaps, 416 offsets: 8 left over, 2048
//   of a full window, 16 spare
//
// hook user_9600_json_portableNumber .Njson_portableNumber
// hook user_9600_json_portableStream .Njson_portableStream

.section .rodata
.p2align 4
.Njson_stream_tables:
    njson_float_table
.Njson_stream_classes:
    njson_block_table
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

.text
.p2align 4

// The next offset in x\pos and its byte in w\byte.
.macro stream_take pos, byte
    ldr w\pos, [x19], #4
    ldrb w\byte, [x0, x\pos]
.endm

// Continue only with more than eight offsets left. No path takes more
// before its next check. Otherwise classify more text, and leave the last
// few tokens to the body.
.macro stream_ready phase, again
    cmp x19, x20
    b.lo 1f
    bl .Njson_stream_refill
    cmp x19, x20
    b.lo 1f
    mov w13, #\phase
    b .Njson_stream_leave
1:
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
// without one need no data-dependent branch beyond that distinction. The
// classified text leaves at least 48 readable bytes after any token.
.macro stream_number name
    cmp x4, x7
    b.hs .Njson_stream_full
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
    b.hi .Njson_stream_\name\()_exact
    cbz w13, .Njson_stream_\name\()_exact
    cbz w14, .Njson_stream_\name\()_exact
    ldrb w15, [x17]
    cmp w15, #48
    ccmp w14, #1, #4, eq
    b.ne .Njson_stream_\name\()_exact
    add x15, x17, x12
    ldrb w15, [x15, #1]
    orr w15, w15, #32
    cmp w15, #101
    b.eq .Njson_stream_\name\()_exact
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
    orr w12, w15, #32
    cmp w12, #101
    b.eq .Njson_stream_\name\()_exact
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
.endm

// A portable function in its own right. The stream kernel calls its body.
.Njson_portableNumber:
    b .Njson_portableNumber_body

.Njson_portableStream:
    // Accept only a state that the body accepts as well. Offsets take 32
    // bits. Short remainders are not worth a window.
    ldur x9, [x0, #-8]
    ldur x10, [x1, #-8]
    cmp x10, #16
    b.lo .Njson_stream_body
    ldur x11, [x2, #-8]
    ldur x12, [x3, #-8]
    ldur x13, [x4, #-8]
    cmp x11, #2
    ccmp x12, #2, #0, hs
    ccmp x13, #1, #0, hs
    b.lo .Njson_stream_body
    lsr x14, x9, #32
    cbnz x14, .Njson_stream_body
    // No single steps. A window with more text to follow must be longer
    // than the rest that the body saw last.
    ldp x14, x16, [x1, #104]
    ldr x17, [x1, #120]
    cmp x16, #1
    ccmp x14, #0, #0, ls
    b.ne .Njson_stream_body
    ldp x5, x6, [x1]
    sub x14, x9, x5
    cmp x17, x14
    b.hi .Njson_stream_body
    ldp x7, x8, [x1, #16]
    ldr x15, [x1, #32]
    cmp x5, x9
    b.hi .Njson_stream_body
    sub x14, x9, x5
    cmp x14, #176
    b.lo .Njson_stream_body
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
2:  // Outside a container only the start of a document is handled here.
    cbnz x7, 3f
    cbnz x6, .Njson_stream_body
3:  // Position 1 needs an array, 2 and 3 need an object.
    sub x14, x6, #1
    cmp x14, #2
    b.hi 4f
    cmp x6, #1
    cset w14, ne
    and w16, w8, #1
    cmp w14, w16
    b.ne .Njson_stream_body
4:  ldp x14, x16, [x1, #80]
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
    sub sp, sp, #512
    mov x29, sp
    stp x0, x1, [x29]
    stp x2, x3, [x29, #16]
    str x4, [x29, #32]
    mov x21, x8
    mov x22, x15
    mov x23, x7
    ldp x24, x25, [x1, #40]
    mov x26, x5
    sub x27, x9, #112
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
    add x4, x4, x17, lsl #3
    // Directly after a value a separator has no offset of its own.
    cmp x15, #4
    cset x14, eq
    lsl x14, x14, #63
    stp xzr, xzr, [x29, #40]
    str x14, [x29, #56]
    mov x14, #-1
    str x14, [x29, #120]
    add x19, x29, #416
    mov x28, x19
    sub x20, x28, #32
    stream_constants
    cbz x15, .Njson_stream_start_value
    cmp x15, #2
    b.lo .Njson_stream_first
    b.eq .Njson_stream_member
    cmp x15, #3
    b.eq .Njson_stream_key
    b .Njson_stream_closed

.Njson_stream_start_value:
    tbnz x21, #0, .Njson_stream_value
    cbnz x23, .Njson_stream_item
    // The document itself. Leave a scalar to the body.
    stream_ready 0
    stream_take 10, 11
    cmp w11, #91
    b.eq .Njson_stream_open_array
    cmp w11, #123
    b.eq .Njson_stream_open_object
    mov w13, #0
    b .Njson_stream_leave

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
    stream_ready 0
    stream_take 10, 11
    mov w13, #0
.Njson_stream_item_value:
    sub w12, w11, #45
    cmp w12, #12
    b.ls .Njson_stream_item_number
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
1:  stream_space .Njson_stream_bad_end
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
    stream_ready 3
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
    stream_ready 0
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

// Anything but a string or number, in either container.
.Njson_stream_nested:
    cmp w11, #91
    b.eq .Njson_stream_open_array
    cmp w11, #123
    b.eq .Njson_stream_open_object
    ldr w12, [x0, x10]
    ldr w14, .Njson_stream_null
    cmp w12, w14
    b.ne 1f
    ldr x12, [x1, #72]
    add x12, x12, #1
    str x12, [x1, #72]
    b 3f
1:  ldr w14, .Njson_stream_true
    cmp w12, w14
    b.ne 2f
    ldr x12, [x1, #56]
    add x12, x12, #1
    str x12, [x1, #56]
    b 3f
2:  cmp w11, #102
    b.ne .Njson_stream_leave
    add x10, x10, #1
    ldr w12, [x0, x10]
    sub x10, x10, #1
    ldr w14, .Njson_stream_alse
    cmp w12, w14
    b.ne .Njson_stream_leave
    ldr x12, [x1, #64]
    add x12, x12, #1
    str x12, [x1, #64]
    add x10, x10, #1
3:  add x10, x10, #4
    tbz x21, #0, .Njson_stream_after_item
    b .Njson_stream_after_value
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
    b .Njson_stream_close
1:  stream_space .Njson_stream_bad_end
.Njson_stream_value_closed:
    stream_take 12, 11
    cmp w11, #125
    b.ne 2f
    add x10, x12, #1
    b .Njson_stream_close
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
    stream_ready 1
    stream_take 10, 11
    mov w13, #1
    str x10, [x29, #120]
    cmp w11, #93
    b.ne .Njson_stream_item_value
    add x10, x10, #1
    b .Njson_stream_close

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
    stream_ready 2
    stream_take 10, 11
    mov w13, #2
    str x10, [x29, #120]
    cmp w11, #34
    b.eq .Njson_stream_key_string
    cmp w11, #125
    b.ne .Njson_stream_leave
    add x10, x10, #1
.Njson_stream_close:
    sub x23, x23, #1
    extr x21, x22, x21, #1
    lsr x22, x22, #1
    cbz x23, .Njson_stream_bad_end
    // The next offset after a closing bracket is the next token's.
    stream_ready 4
    tbz x21, #0, .Njson_stream_item_closed
    b .Njson_stream_value_closed

// Entry directly after a value of any kind.
.Njson_stream_closed:
    stream_ready 4
    tbz x21, #0, .Njson_stream_after_item
    b .Njson_stream_after_value

// ---- Strings with escapes ----
// x10 = opening quote, x12 = first special byte, w14 = that byte. Return
// with the closing quote in x12 and 34 in w14, or any other w14 if the
// body has to look at the string. Change x11 to x17, v0 to v3.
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
    b.ne 2b
    // A high surrogate. Its low half is the next escape.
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

// ---- Numbers ----
    stream_number_rest item
    stream_number_rest value

// x10 = token, x16 = 1 after a sign. Return the magnitude in d0 and its
// length in x12, or leave for the body.
.Njson_stream_exact:
    stp x30, x16, [x29, #144]
    stp x2, x3, [x29, #64]
    stp x4, x5, [x29, #80]
    stp x6, x7, [x29, #96]
    str x10, [x29, #112]
    add x1, x10, x16
    bl .Njson_portableNumber_body
    fmov d0, x0
    mov x12, x1
    mov x11, x0
    ldp x0, x1, [x29]
    ldp x2, x3, [x29, #64]
    ldp x4, x5, [x29, #80]
    ldp x6, x7, [x29, #96]
    ldr x10, [x29, #112]
    ldp x30, x16, [x29, #144]
    stream_constants
    // Malformed, infinite or at the very end of the text.
    ldur x13, [x0, #-8]
    cbz x12, .Njson_stream_bad_value
    cmp x12, x13
    b.hs .Njson_stream_bad_value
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
    b.ne .Njson_stream_leave
    and w13, w21, #1
    add w13, w13, #1
    b .Njson_stream_leave
.Njson_stream_bad_end:
    mov w13, #4

// Store position w13 with the cursor x10 and continue in the body.
.Njson_stream_leave:
    mov w12, #0
    b .Njson_stream_store
// A column has no room for the item at x10.
.Njson_stream_full:
    mov w12, #2
.Njson_stream_store:
    str xzr, [x1, #120]
    stp x10, x13, [x1]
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
    mov x2, x14
    mov x3, x15
    mov x4, x16
    add sp, sp, #512
    add sp, sp, #8192
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp x29, x30, [sp], #96
    cbz w12, .Njson_stream_body
    mov x0, #2
    ret
.Njson_stream_body:
    b .Njson_portableStream_body

// ---- Classification ----
// Keep the offsets from x19 on, at most eight, and append those of the
// next windows until there are more than eight or the text runs out. Set
// x19, x20, x26 and x28. Change x1, x8, x9, x11 to x17 and v0 to v30
// except for v8 to v15, and restore x1, x8, x9 and the number constants.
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
.p2align 4
.Njson_stream_classify:
    njson_block_classify x2, x9, x10, x11, x12, x13
    eor x13, x13, x6            // from an opening quote to its closing one
    and x14, x11, x13
    orr x14, x14, x7
    cbnz x14, .Njson_stream_special
.Njson_stream_tokens:
    asr x6, x13, #63
    bic x12, x12, x13           // bytes of numbers and literals
    bic x14, x9, x13            // closing quotes
    orr x14, x14, x12
    extr x15, x14, x8, #63      // directly after a value
    mov x8, x14
    orr x10, x10, x13
    orr x10, x10, x15
    orn x10, x9, x10
    add x2, x2, #64
    str x10, [x3], #8
    cmp x3, x4
    b.ne .Njson_stream_classify
    stp x6, x7, [x29, #40]
    str x8, [x29, #56]

    // Write the offsets of the set bits, always eight, and step by the
    // real count.
    add x3, x29, #160
    mov x6, #0x8000000000000000
.p2align 4
.Njson_stream_list:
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
    cmp w7, #8
    b.hi .Njson_stream_list_more
.Njson_stream_listed:
    add x28, x28, x7, lsl #2
    add x26, x26, #64
    cmp x3, x4
    b.ne .Njson_stream_list
    add x19, x29, #416
    sub x20, x28, #32
    cmp x19, x20
    b.hs .Njson_stream_window
.Njson_stream_refilled:
    add x19, x29, #416
    sub x20, x28, #32
    ldp x2, x3, [x29, #64]
    ldp x4, x5, [x29, #80]
    ldp x6, x7, [x29, #96]
    ldp x10, x30, [x29, #128]
    ldr x1, [x29, #8]
    stream_constants
    ret
.Njson_stream_list_more:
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
    b .Njson_stream_listed

// The block holds a backslash or a control byte in a string, or its first
// byte is escaped (x7). A subtraction carries through each run of
// backslashes. Every other byte of a run starts an escape, and so the byte
// after an odd run is escaped. Take escaped quotes out of x9 and add the
// starts of escapes and the control bytes inside strings.
.Njson_stream_special:
    cmeq v0.16b, v0.16b, v30.16b
    cmeq v1.16b, v1.16b, v30.16b
    cmeq v2.16b, v2.16b, v30.16b
    cmeq v3.16b, v3.16b, v30.16b
    sri v1.16b, v0.16b, #1
    sri v3.16b, v2.16b, #1
    sri v3.16b, v1.16b, #2
    sri v3.16b, v3.16b, #4
    shrn v3.8b, v3.8h, #4
    fmov x14, d3                // backslashes
    bic x11, x11, x14           // control bytes
    bic x13, x14, x7
    mov x15, #0xaaaaaaaaaaaaaaaa
    orr x16, x15, x13, lsl #1
    sub x16, x16, x13
    eor x16, x16, x15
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
    b .Njson_stream_tokens
