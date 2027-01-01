// JSON output on Apple Silicon. In a string, quotes and backslashes take a
// backslash, every control byte becomes \u00xx in lowercase and all other
// bytes are copied. Three entries share that loop. Two more copy JSON that
// is already encoded.
//
//   portableQuoteSize(s)              encoded size including both quotes
//   portableEncode(s, size, out)      into a private buffer, returned as text
//   appendString(out, s)              onto a byte vector, all or nothing
//   portableAppendRun(out, s, start)  without quotes, as much as fits
//   portableAppendRange(out, s, start, end)    bytes as they are
//   portableAppendCompact(out, s, start, end)  without outer whitespace
//
// Loads stay inside the string and its length word. Every store is checked
// against the end of the buffer or of the vector's capacity, never against
// a size supplied by the caller. Stores may write up to 16 bytes past the
// encoded text.
// Nothing here calls or allocates. Change only x0, x3 to x17, v0 to v7,
// v16 to v23 and the flags.
//
// hook user_9600_json_portableQuoteSize .Njson_portableQuoteSize
// hook user_9600_json_portableEncode .Njson_portableEncode
// hook user_9600_json_portableAppendRun .Njson_portableAppendRun
// hook user_9600_json_appendString .Njson_appendString
// hook user_9600_json_portableAppendRange .Njson_portableAppendRange
// hook user_9600_json_portableAppendCompact .Njson_portableAppendCompact
.section .rodata
.p2align 4
.Njson_quote_bits:
    .byte 1, 2, 4, 8, 1, 2, 4, 8, 1, 2, 4, 8, 1, 2, 4, 8
// Loading 16 bytes at offset n gives indices that drop the first n lanes.
.Njson_quote_shift:
    .byte 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    .byte 255, 255, 255, 255, 255, 255, 255, 255
    .byte 255, 255, 255, 255, 255, 255, 255, 255
// Four groups of four lanes, sixteen masks each. Index 16 selects a
// backslash and precedes each lane whose bit is set.
.Njson_quote_expand:
.macro quote_row base, mask
    .set quote_used, 0
    .irp lane, 0, 1, 2, 3
    .if (\mask >> \lane) & 1
    .byte 16
    .set quote_used, quote_used + 1
    .endif
    .byte \base + \lane
    .endr
    .if quote_used < 4
    .zero 4 - quote_used
    .endif
.endm
.irp base, 0, 4, 8, 12
.irp mask, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    quote_row \base, \mask
.endr
.endr
// The escape of each control byte, a spare zero and its length.
.Njson_quote_control:
.irp high, 0, 1
.irp low, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, a, b, c, d, e, f
    .ascii "\\u00\high\low"
    .byte 0, 6
.endr
.endr
// For each mask of eight lanes, the indices of the lanes in it.
.p2align 6
.Njson_quote_keep:
.set quote_mask_value, 0
.rept 256
    .set quote_used, 0
    .set quote_lane, 0
    .rept 8
    .if (quote_mask_value >> quote_lane) & 1
    .byte quote_lane
    .set quote_used, quote_used + 1
    .endif
    .set quote_lane, quote_lane + 1
    .endr
    .if quote_used < 8
    .zero 8 - quote_used
    .endif
    .set quote_mask_value, quote_mask_value + 1
.endr

.text
.p2align 4
// Set v\out to 255 in each lane of v\in that needs an escape. XOR with 2
// permutes the control bytes and maps the quote to 32.
.macro quote_flags out, in, scratch
    eor \out\().16b, \in\().16b, v17.16b
    cmeq \scratch\().16b, \in\().16b, v18.16b
    cmhs \out\().16b, v16.16b, \out\().16b
    orr \out\().16b, \out\().16b, \scratch\().16b
.endm
.macro quote_constants
    movi v16.16b, #32
    movi v17.16b, #2
    movi v18.16b, #92
.endm
// Four bits per lane, in order.
.macro quote_mask reg, flags
    shrn v7.8b, \flags\().8h, #4
    fmov \reg, d7
.endm
// Set \reg to nonzero if any lane of v0 to v3 needs an escape. XOR with 2
// leaves only the quote and the control bytes at 32 or below.
.macro quote_any reg
    eor v4.16b, v0.16b, v17.16b
    eor v5.16b, v1.16b, v17.16b
    eor v6.16b, v2.16b, v17.16b
    eor v7.16b, v3.16b, v17.16b
    umin v4.16b, v4.16b, v5.16b
    umin v6.16b, v6.16b, v7.16b
    cmeq v0.16b, v0.16b, v18.16b
    cmeq v1.16b, v1.16b, v18.16b
    cmeq v2.16b, v2.16b, v18.16b
    cmeq v3.16b, v3.16b, v18.16b
    umin v4.16b, v4.16b, v6.16b
    orr v0.16b, v0.16b, v1.16b
    orr v2.16b, v2.16b, v3.16b
    cmhs v4.16b, v16.16b, v4.16b
    orr v0.16b, v0.16b, v2.16b
    orr v0.16b, v0.16b, v4.16b
    umaxp v0.4s, v0.4s, v0.4s
    fmov \reg, d0
.endm
// Load the last x12 = 1 to 15 bytes of a string from x9 into q0. Lanes
// past its end hold anything. Random short lengths defeat the branch
// predictor, so select instead. The eight bytes before the end of the text
// start no earlier than the string's own length word.
.macro quote_short
    add x14, x9, x12
    sub x14, x14, #8
    neg x15, x12, lsl #3
    ldr x4, [x14]
    cmp x12, #8
    csel x14, x9, x14, hs
    lsr x4, x4, x15
    ldr x5, [x14]
    csel x5, x5, x4, hs
    fmov d0, x5
    mov v0.d[1], x4
.endm

// x0 = s. Control bytes add five bytes, quotes and backslashes one.
.Njson_portableQuoteSize:
    ldur x12, [x0, #-8]
    mov x9, x0
    add x0, x12, #2
    cbz x12, .Njson_quote_sized
    quote_constants
    movi v19.16b, #5
    movi v20.16b, #1
    cmp x12, #16
    b.lo .Njson_quote_size_short
    movi v21.2d, #0
    subs x13, x12, #64
    b.lo .Njson_quote_size_rest
// Each lane adds at most 5 per vector, so four vectors fit in a byte.
.Njson_quote_size_wide:
    movi v22.16b, #0
    .irp at, 0, 32
    ldp q0, q1, [x9, #\at]
    cmhi v2.16b, v16.16b, v0.16b
    cmhi v3.16b, v16.16b, v1.16b
    and v2.16b, v2.16b, v19.16b
    and v3.16b, v3.16b, v19.16b
    add v22.16b, v22.16b, v2.16b
    add v22.16b, v22.16b, v3.16b
    eor v4.16b, v0.16b, v17.16b
    eor v5.16b, v1.16b, v17.16b
    cmeq v4.16b, v4.16b, v16.16b
    cmeq v5.16b, v5.16b, v16.16b
    cmeq v0.16b, v0.16b, v18.16b
    cmeq v1.16b, v1.16b, v18.16b
    orr v0.16b, v0.16b, v4.16b
    orr v1.16b, v1.16b, v5.16b
    sub v22.16b, v22.16b, v0.16b
    sub v22.16b, v22.16b, v1.16b
    .endr
    add x9, x9, #64
    uaddlp v22.8h, v22.16b
    uaddlp v22.4s, v22.8h
    uadalp v21.2d, v22.4s
    subs x13, x13, #64
    b.hs .Njson_quote_size_wide
.Njson_quote_size_rest:
    // x13 + 64 bytes remain. Count whole vectors, then the last lanes.
    add x13, x13, #64
    subs x13, x13, #16
    b.lo .Njson_quote_size_tail
.Njson_quote_size_block:
    ldr q0, [x9], #16
    cmhi v2.16b, v16.16b, v0.16b
    eor v4.16b, v0.16b, v17.16b
    and v2.16b, v2.16b, v19.16b
    cmeq v4.16b, v4.16b, v16.16b
    cmeq v0.16b, v0.16b, v18.16b
    sub v2.16b, v2.16b, v4.16b
    sub v2.16b, v2.16b, v0.16b
    uaddlp v2.8h, v2.16b
    uaddlp v2.4s, v2.8h
    uadalp v21.2d, v2.4s
    subs x13, x13, #16
    b.hs .Njson_quote_size_block
.Njson_quote_size_tail:
    // Shift the final 16 bytes so that only the uncounted lanes stay.
    add x13, x13, #16
    cbz x13, .Njson_quote_size_total
    add x9, x9, x13
    ldur q0, [x9, #-16]
    mov w14, #16
    sub x14, x14, x13
    adrp x15, .Njson_quote_shift
    add x15, x15, :lo12:.Njson_quote_shift
    ldr q1, [x15, x14]
    tbl v0.16b, {v0.16b}, v1.16b
    b .Njson_quote_size_last
.Njson_quote_size_short:
    movi v21.2d, #0
    mov x13, x12
    quote_short
// Count the first x13 lanes of v0, 1 to 15.
.Njson_quote_size_last:
    adrp x15, .Njson_quote_shift
    add x15, x15, :lo12:.Njson_quote_shift
    ldr q1, [x15]
    dup v3.16b, w13
    cmhi v3.16b, v3.16b, v1.16b
    cmhi v2.16b, v16.16b, v0.16b
    eor v4.16b, v0.16b, v17.16b
    and v2.16b, v2.16b, v19.16b
    cmeq v4.16b, v4.16b, v16.16b
    cmeq v0.16b, v0.16b, v18.16b
    sub v2.16b, v2.16b, v4.16b
    sub v2.16b, v2.16b, v0.16b
    and v2.16b, v2.16b, v3.16b
    uaddlv h2, v2.16b
    fmov w14, s2
    add x0, x0, x14
.Njson_quote_size_total:
    addp d21, v21.2d
    fmov x14, d21
    add x0, x0, x14
.Njson_quote_sized:
    ret

// x0 = s, x1 = its exact encoded size, x2 = a private buffer with at
// least 16 bytes more than that. On Darwin no caller frees a buffer, so
// shorten it to the text and hand over the same allocation. Collection
// depends on the physical size, which the block keeps elsewhere. A size
// that is wrong in any way goes to the ordinary body, which rejects it.
.Njson_portableEncode:
    ldur x10, [x2, #-8]
    subs x11, x10, #16
    b.lo .Njson_quote_encode_far
    cmp x1, x11
    b.hi .Njson_quote_encode_far
    ldur x12, [x0, #-8]
    mov x9, x0
    mov x11, x2
    add x13, x2, x10
    mov x16, #0
    b .Njson_quote_open

// x0 = byte vector header (count, capacity, data), x1 = s, x2 = start.
// Return the offset of the first byte not appended, or the length.
.Njson_portableAppendRun:
    ldur x12, [x1, #-8]
    cmp x2, x12
    b.hs .Njson_quote_run_empty
    ldp x10, x14, [x0]
    ldr x11, [x0, #16]
    add x13, x11, x14
    add x11, x11, x10
    add x9, x1, x2
    sub x12, x12, x2
    mov x16, #2
    quote_constants
    // A short remainder may follow longer text, but reading it on its
    // own keeps one set of bounds.
    cmp x12, #16
    b.lo .Njson_quote_small
    b .Njson_quote_long
.Njson_quote_run_empty:
    mov x0, x12
    ret

// x0 = byte vector header, x1 = s. If a store does not fit, leave the
// count alone and let the ordinary body grow the vector.
.Njson_appendString:
    ldp x10, x14, [x0]
    ldr x11, [x0, #16]
    ldur x12, [x1, #-8]
    add x13, x11, x14
    add x11, x11, x10
    mov x9, x1
    mov x16, #1

// x9 = source, x12 = bytes left, x11 = destination, x13 = end of the
// writable storage, never below x11, x16 = 0 encode, 1 append, 2 run.
.Njson_quote_open:
    cmp x11, x13
    b.hs .Njson_quote_full
    mov w14, #34
    strb w14, [x11], #1
    cbz x12, .Njson_quote_close
    quote_constants
    cmp x12, #16
    b.hs .Njson_quote_long
.Njson_quote_small:
    mov x10, x12
    quote_short
    mov x8, #0
    mov x6, x9
// The first x10 lanes of v0 are the last of the text, 1 to 15.
.Njson_quote_last:
    sub x14, x13, x11
    cmp x14, #16
    b.lo .Njson_quote_last_full
    quote_flags v1, v0, v2
    str q0, [x11]
    quote_mask x15, v1
    neg x14, x10, lsl #2
    lsl x15, x15, x14
    cbnz x15, .Njson_quote_last_escape
    add x11, x11, x10
.Njson_quote_close:
    cmp x16, #1
    b.hi .Njson_quote_run
    cmp x11, x13
    b.hs .Njson_quote_full
    mov w14, #34
    strb w14, [x11], #1
    cbz x16, .Njson_quote_text
    ldr x14, [x0, #16]
    sub x11, x11, x14
    str x11, [x0]
    ret
.Njson_quote_text:
    // The entry checked that x1 + 16 bytes fit. A string keeps a zero
    // byte after its text.
    sub x14, x11, x2
    cmp x14, x1
    b.ne .Njson_quote_encode_far
    strb wzr, [x11]
    stur x1, [x2, #-8]
    mov x0, x2
    ret
.Njson_quote_run:
    ldr x14, [x0, #16]
    sub x11, x11, x14
    str x11, [x0]
    ldur x0, [x1, #-8]
    ret
.Njson_quote_last_escape:
    // Return the mask to its original place without the unused lanes.
    lsr x15, x15, x14
    b .Njson_quote_scalar

// At least 16 bytes remain. Text without an escape does not grow, so if it
// fits, one check covers every store. All of it is copied in overlapping
// vectors, with few branches on its length. At the first flag, x9, x11 and
// x12 still describe the last whole step.
.p2align 4
.Njson_quote_long:
    sub x14, x13, x11
    cmp x14, x12
    b.lo .Njson_quote_careful
    add x4, x9, x12
    add x5, x11, x12
    cmp x12, #64
    b.ls .Njson_quote_middle
.Njson_quote_wide:
    ldp q0, q1, [x9]
    ldp q2, q3, [x9, #32]
    stp q0, q1, [x11]
    stp q2, q3, [x11, #32]
    quote_any x14
    cbnz x14, .Njson_quote_careful
    add x9, x9, #64
    add x11, x11, #64
    sub x12, x12, #64
    cmp x12, #64
    b.hi .Njson_quote_wide
    // 1 to 64 bytes remain. Earlier bytes get the same value again.
    ldp q0, q1, [x4, #-64]
    ldp q2, q3, [x4, #-32]
    stp q0, q1, [x5, #-64]
    stp q2, q3, [x5, #-32]
    quote_any x14
    cbnz x14, .Njson_quote_careful
    mov x11, x5
    b .Njson_quote_close
.Njson_quote_middle:
    // 16 to 64 bytes. Two vectors from each end, closer together below 32.
    sub x14, x12, #16
    mov w15, #16
    cmp x14, #16
    csel x14, x14, x15, lo
    sub x6, x4, x14
    sub x7, x5, x14
    ldr q0, [x9]
    ldr q1, [x9, x14]
    ldur q2, [x6, #-16]
    ldur q3, [x4, #-16]
    str q0, [x11]
    str q1, [x11, x14]
    stur q2, [x7, #-16]
    stur q3, [x5, #-16]
    quote_any x14
    cbnz x14, .Njson_quote_careful
    mov x11, x5
    b .Njson_quote_close

// At least 16 bytes of the text end at x9 + x12, and x12 is not zero. Take
// up to four blocks of 16, then try the wide steps again.
.Njson_quote_careful:
    lsr x8, x12, #4
    mov w14, #4
    cmp x8, x14
    csel x8, x8, x14, lo
    cbz x8, .Njson_quote_tail
.Njson_quote_block:
    sub x14, x13, x11
    cmp x14, #16
    b.lo .Njson_quote_full
    ldr q0, [x9], #16
    sub x12, x12, #16
    quote_flags v1, v0, v2
    str q0, [x11]
    quote_mask x15, v1
    cbnz x15, .Njson_quote_escape
    add x11, x11, #16
.Njson_quote_next:
    subs x8, x8, #1
    b.ne .Njson_quote_block
    cmp x12, #16
    b.hs .Njson_quote_long
.Njson_quote_tail:
    cbz x12, .Njson_quote_close
    // At least 16 bytes precede the end, so reload them and drop the
    // lanes already encoded.
    add x9, x9, x12
    ldur q0, [x9, #-16]
    mov w14, #16
    sub x14, x14, x12
    adrp x15, .Njson_quote_shift
    add x15, x15, :lo12:.Njson_quote_shift
    ldr q1, [x15, x14]
    tbl v0.16b, {v0.16b}, v1.16b
    mov x10, x12
    sub x6, x9, x12
    b .Njson_quote_last

// v0 = 16 bytes, v1 = flags, x15 = mask, at least one escape. Expand
// quotes and backslashes four lanes at a time, whatever their number.
// Control bytes need six bytes each and go one by one.
.Njson_quote_escape:
    cmhi v2.16b, v16.16b, v0.16b
    umaxv b2, v2.16b
    fmov w14, s2
    mov w10, #16
    sub x6, x9, #16
    cbnz w14, .Njson_quote_scalar
    adrp x17, .Njson_quote_bits
    add x17, x17, :lo12:.Njson_quote_bits
    ldr q3, [x17], #48
    and v3.16b, v1.16b, v3.16b
    abs v4.16b, v1.16b
    addp v3.16b, v3.16b, v4.16b
    addp v3.16b, v3.16b, v3.16b
    fmov x14, d3
    mov v1.16b, v18.16b
    // Low word: four masks. High word: four counts. Multiplication
    // gives the running totals, to which every group adds four.
    lsr x15, x14, #32
    mov w10, #0x01010101
    mul w15, w15, w10
    mov w10, #0x0804
    movk w10, #0x100c, lsl #16
    add w15, w15, w10
    // The last of the four stores ends at most four bytes past the total.
    sub x10, x13, x11
    sub x10, x10, #4
    cmp x10, x15, lsr #24
    b.lt .Njson_quote_escape_full
    ubfiz x10, x14, #3, #4
    ldr d4, [x17, x10]
    add x17, x17, #128
    ubfx x10, x14, #8, #4
    ldr d5, [x17, x10, lsl #3]
    add x17, x17, #128
    ubfx x10, x14, #16, #4
    ldr d6, [x17, x10, lsl #3]
    add x17, x17, #128
    ubfx x10, x14, #24, #4
    ldr d7, [x17, x10, lsl #3]
    tbl v4.8b, {v0.16b, v1.16b}, v4.8b
    tbl v5.8b, {v0.16b, v1.16b}, v5.8b
    tbl v6.8b, {v0.16b, v1.16b}, v6.8b
    tbl v7.8b, {v0.16b, v1.16b}, v7.8b
    str d4, [x11]
    and x10, x15, #255
    str d5, [x11, x10]
    ubfx x10, x15, #8, #8
    str d6, [x11, x10]
    ubfx x10, x15, #16, #8
    str d7, [x11, x10]
    add x11, x11, x15, lsr #24
    b .Njson_quote_next

// Write the first x10 lanes of v0, with x15 holding their mask and x6
// the source of the first one. The whole vector is already at x11. After
// each escape store the lanes that follow it again at their new address.
// x8 is zero only for the end of the text.
.Njson_quote_scalar:
    adrp x17, .Njson_quote_shift
    add x17, x17, :lo12:.Njson_quote_shift
    adrp x7, .Njson_quote_control
    add x7, x7, :lo12:.Njson_quote_control
    and x15, x15, #0x8888888888888888
    mov x3, #0
.Njson_quote_each:
    // x3 = first lane not yet written, which belongs at x11.
    rbit x4, x15
    clz x4, x4
    lsr x4, x4, #2
    sub x5, x15, #1
    and x15, x15, x5
    ldrb w5, [x6, x4]
    add x11, x11, x4
    sub x11, x11, x3
    // The escape in the low bytes of x14, its length in the top one.
    and w14, w5, #31
    ldr x14, [x7, x14, lsl #3]
    cmp w5, #32
    lsl x5, x5, #8
    add x5, x5, #92
    movk x5, #0x0200, lsl #48
    csel x14, x14, x5, lo
    add x5, x11, x14, lsr #56
    // Sixteen lanes follow the escape.
    sub x3, x13, x5
    cmp x3, #16
    b.lt .Njson_quote_lane_full
    str x14, [x11]
    mov x11, x5
    add x3, x4, #1
    ldr q1, [x17, x3]
    tbl v1.16b, {v0.16b}, v1.16b
    str q1, [x11]
    cbnz x15, .Njson_quote_each
    add x11, x11, x10
    sub x11, x11, x3
    cbnz x8, .Njson_quote_next
    b .Njson_quote_close

// The next store does not fit. Give up, except that a run keeps what it
// has written. Point x9 at the first byte without a place at x11.
.Njson_quote_lane_full:
    add x9, x6, x4
    b .Njson_quote_full
.Njson_quote_last_full:
.Njson_quote_escape_full:
    mov x9, x6
.Njson_quote_full:
    cmp x16, #1
    b.eq .Njson_quote_append_far
    b.lo .Njson_quote_encode_far
    ldr x14, [x0, #16]
    sub x11, x11, x14
    str x11, [x0]
    sub x0, x9, x1
    ret

// A conditional branch may not reach the body of a large program.
.Njson_quote_append_far:
    b .Njson_appendString_body
.Njson_quote_encode_far:
    b .Njson_portableEncode_body
.Njson_quote_range_far:
    b .Njson_portableAppendRange_body
.Njson_quote_compact_far:
    b .Njson_portableAppendCompact_body

// x0 = byte vector header, x1 = s, x2 = start, x3 = end. Copy as much as
// the vector has room for and return the next offset. Write only the
// bytes that are copied.
.p2align 4
.Njson_portableAppendRange:
    ldur x4, [x1, #-8]
    cmp x3, x4
    b.hi .Njson_quote_range_far
    subs x12, x3, x2
    b.lo .Njson_quote_range_far
    ldp x10, x14, [x0]
    ldr x11, [x0, #16]
    sub x14, x14, x10
    cmp x12, x14
    csel x12, x12, x14, lo
    add x9, x1, x2
    add x11, x11, x10
    add x10, x10, x12
    str x10, [x0]
    add x0, x2, x12
    // x9 = source, x11 = destination, x12 = bytes.
    add x13, x9, x12
    add x14, x11, x12
    cmp x12, #16
    b.lo .Njson_quote_range_short
    ldr q1, [x13, #-16]
    subs x12, x12, #32
    b.ls .Njson_quote_range_last
.Njson_quote_range_wide:
    ldp q2, q3, [x9], #32
    stp q2, q3, [x11], #32
    subs x12, x12, #32
    b.hi .Njson_quote_range_wide
.Njson_quote_range_last:
    // 1 to 32 bytes remain, or 16 to 32 in all. The last 16 overlap.
    adds x12, x12, #16
    b.le .Njson_quote_range_end
    ldr q0, [x9]
    str q0, [x11]
.Njson_quote_range_end:
    str q1, [x14, #-16]
    ret
.Njson_quote_range_short:
    tbz x12, #3, 1f
    ldr x4, [x9]
    ldr x5, [x13, #-8]
    str x4, [x11]
    str x5, [x14, #-8]
    ret
1:  tbz x12, #2, 2f
    ldr w4, [x9]
    ldr w5, [x13, #-4]
    str w4, [x11]
    str w5, [x14, #-4]
    ret
2:  cbz x12, 3f
    lsr x6, x12, #1
    ldrb w4, [x9]
    ldrb w5, [x9, x6]
    ldrb w7, [x13, #-1]
    strb w4, [x11]
    strb w5, [x11, x6]
    strb w7, [x14, #-1]
3:  ret

// Load 64 bytes. Set one bit per lane in x4 for quotes, x5 for backslashes
// and x15 for bytes up to the space.
.macro quote_classes from
    ldp q0, q1, [\from]
    ldp q2, q3, [\from, #32]
    quote_bits_of cmeq, x4, v17
    quote_bits_of cmeq, x5, v18
    quote_bits_of cmhs, x15, v16
.endm
.macro quote_bits_of test, reg, byte
    .ifc \test, cmhs
    cmhs v4.16b, \byte\().16b, v0.16b
    cmhs v5.16b, \byte\().16b, v1.16b
    cmhs v6.16b, \byte\().16b, v2.16b
    cmhs v7.16b, \byte\().16b, v3.16b
    .else
    cmeq v4.16b, v0.16b, \byte\().16b
    cmeq v5.16b, v1.16b, \byte\().16b
    cmeq v6.16b, v2.16b, \byte\().16b
    cmeq v7.16b, v3.16b, \byte\().16b
    .endif
    and v4.16b, v4.16b, v19.16b
    and v5.16b, v5.16b, v19.16b
    and v6.16b, v6.16b, v19.16b
    and v7.16b, v7.16b, v19.16b
    addp v4.16b, v4.16b, v5.16b
    addp v6.16b, v6.16b, v7.16b
    addp v4.16b, v4.16b, v6.16b
    addp v4.16b, v4.16b, v4.16b
    fmov \reg, d4
.endm
// Remove from the quotes in x4 those after an odd run of the backslashes
// in x5. x7 = 1 if the run continues from the previous block.
.macro quote_unescape
    bic x10, x5, x7
    lsl x14, x10, #1
    orr x14, x14, #0xaaaaaaaaaaaaaaaa
    sub x14, x14, x10
    eor x14, x14, #0xaaaaaaaaaaaaaaaa
    orr x10, x5, x7
    eor x10, x14, x10
    bic x4, x4, x10
    and x14, x14, x5
    lsr x7, x14, #63
.endm
// Turn the quotes in x4 into the lanes inside strings, where x6 is all
// ones if the block starts in one. Leave the lanes to keep in x10.
.macro quote_inside
    fmov d4, x4
    pmull v4.1q, v4.1d, v21.1d
    fmov x4, d4
    eor x4, x4, x6
    orn x10, x4, x15
.endm
// Move the lanes in x10 to the front and advance x11 past them. Each of
// the eight stores ends at most 64 bytes past x11.
.macro quote_store_half vec, shift
    ubfx x15, x10, #\shift, #8
    ldr d5, [x8, x15, lsl #3]
    .if \shift & 8
    orr v5.8b, v5.8b, v20.8b
    .endif
    tbl v5.8b, {\vec\().16b}, v5.8b
    .if \shift
    ubfx x15, x14, #\shift - 8, #8
    str d5, [x11, x15]
    .else
    str d5, [x11]
    .endif
.endm
.macro quote_store
    fmov d4, x10
    cnt v4.8b, v4.8b
    fmov x14, d4
    mul x14, x14, x17
    quote_store_half v0, 0
    quote_store_half v0, 8
    quote_store_half v1, 16
    quote_store_half v1, 24
    quote_store_half v2, 32
    quote_store_half v2, 40
    quote_store_half v3, 48
    quote_store_half v3, 56
    add x11, x11, x14, lsr #56
.endm

// x0 = byte vector header, x1 = s, x2 = start, x3 = end. Drop bytes up to
// the space outside strings. The top bit of an offset is set inside a
// string. Return the first offset without a place in the vector, never
// between a backslash and the byte after it, or exactly x3 at the end.
.p2align 4
.Njson_portableAppendCompact:
    ldur x4, [x1, #-8]
    and x5, x2, #0x7fffffffffffffff
    cmp x3, x4
    b.hi .Njson_quote_compact_far
    subs x12, x3, x5
    b.lo .Njson_quote_compact_far
    // The last block needs 64 readable bytes.
    cmp x4, #64
    b.lo .Njson_quote_compact_far
    ldp x10, x14, [x0]
    ldr x11, [x0, #16]
    asr x6, x2, #63
    add x9, x1, x5
    add x13, x11, x14
    add x11, x11, x10
    mov x7, #0
    // A different bit for each of eight lanes.
    mov x8, #0x0201
    movk x8, #0x0804, lsl #16
    movk x8, #0x2010, lsl #32
    movk x8, #0x8040, lsl #48
    dup v19.2d, x8
    // Cover every bit of a product with ones.
    movi v21.2d, #0xffffffffffffffff
    movi v16.16b, #32
    movi v17.16b, #34
    movi v18.16b, #92
    movi v20.16b, #8
    mov x17, #0x0101010101010101
    adrp x8, .Njson_quote_keep
    add x8, x8, :lo12:.Njson_quote_keep
    subs x12, x12, #64
    b.lo .Njson_quote_compact_tail
.Njson_quote_compact_block:
    sub x14, x13, x11
    cmp x14, #64
    b.lo .Njson_quote_compact_full
    quote_classes x9
    orr x10, x5, x7
    cbnz x10, .Njson_quote_compact_escape
.Njson_quote_compact_quotes:
    quote_inside
    asr x6, x4, #63
    add x9, x9, #64
    cmn x10, #1
    b.eq .Njson_quote_compact_all
    quote_store
    subs x12, x12, #64
    b.hs .Njson_quote_compact_block
    b .Njson_quote_compact_tail
.Njson_quote_compact_all:
    stp q0, q1, [x11]
    stp q2, q3, [x11, #32]
    add x11, x11, #64
    subs x12, x12, #64
    b.hs .Njson_quote_compact_block
.Njson_quote_compact_tail:
    // x12 + 64 bytes remain, 0 to 63. Load the 64 bytes that end there, or
    // the first 64 of the string, and look only at the remaining lanes.
    adds x12, x12, #64
    b.eq .Njson_quote_compact_end
    sub x14, x13, x11
    cmp x14, #64
    b.lo .Njson_quote_compact_full
    add x14, x9, x12
    sub x14, x14, #64
    cmp x14, x1
    csel x14, x14, x1, hs
    sub x16, x9, x14
    quote_classes x14
    lsr x4, x4, x16
    lsr x5, x5, x16
    lsr x15, x15, x16
    neg x14, x12
    mov x10, #-1
    lsr x12, x10, x14
    and x4, x4, x12
    and x5, x5, x12
    quote_unescape
    quote_inside
    and x10, x10, x12
    lsl x10, x10, x16
    quote_store
.Njson_quote_compact_end:
    ldr x14, [x0, #16]
    sub x11, x11, x14
    str x11, [x0]
    mov x0, x3
    ret
.Njson_quote_compact_escape:
    quote_unescape
    b .Njson_quote_compact_quotes
.Njson_quote_compact_full:
    // Leave a last backslash for the next call, so that it starts an escape.
    sub x9, x9, x7
    sub x11, x11, x7
    ldr x14, [x0, #16]
    sub x11, x11, x14
    str x11, [x0]
    sub x0, x9, x1
    bfi x0, x6, #63, #1
    ret
