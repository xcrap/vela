// Vector UTF-8 validation for hosted Apple Silicon programs, using the
// lookup method of Keiser and Lemire, "Validating UTF-8 In Less Than One
// Instruction Per Byte". Three nibble tables classify each adjacent pair
// of bytes. A bit survives only if all three nibbles agree on the error.
// kernel.s and values.s keep their scalar loops for short ranges. scan.utf8
// has a short path of its own.
.section .rodata
.p2align 4
// Bits: 1 stray continuation, 2 missing continuation, 4 C0 and C1, 8 E0,
// 16 F0, 32 ED, 64 F4, 128 two continuations in a row. F5 to FF set both
// F0 and F4, which together exclude every continuation.
.Utables:
    // High nibble of the previous byte. The first row accepts NUL. The
    // second gives NUL the E0 bit. After E0 that bit already excludes
    // everything but A0 to BF, and those are stray after a NUL.
    .byte 1, 1, 1, 1, 1, 1, 1, 1, 128, 128, 128, 128, 6, 2, 42, 82
    .byte 9, 1, 1, 1, 1, 1, 1, 1, 128, 128, 128, 128, 6, 2, 42, 82
    // Low nibble of the previous byte.
    .byte 159, 135, 131, 131, 195, 211, 211, 211
    .byte 211, 211, 211, 211, 211, 243, 211, 211
    // High nibble of the current byte.
    .byte 10, 10, 10, 10, 10, 10, 10, 10, 157, 205, 229, 229, 10, 10, 10, 10
    // Largest last three bytes that need nothing after the range.
    .byte 255, 255, 255, 255, 255, 255, 255, 255
    .byte 255, 255, 255, 255, 255, 239, 223, 191

.text
// v0 holds 16 bytes. v1, v2 and v3 hold the bytes 1, 2 and 3 places
// earlier. Collect errors in v24. Two continuations in a row are right
// exactly when the byte two back is E0 or more, or the one three back is
// F0 or more. Saturation leaves bit 7 set only in those cases.
.macro utf8_classify
    ushr v4.16b, v1.16b, #4
    and v1.16b, v1.16b, v20.16b
    ushr v5.16b, v0.16b, #4
    tbl v4.16b, {v16.16b}, v4.16b
    tbl v1.16b, {v17.16b}, v1.16b
    tbl v5.16b, {v18.16b}, v5.16b
    uqsub v2.16b, v2.16b, v21.16b
    uqsub v3.16b, v3.16b, v22.16b
    and v4.16b, v4.16b, v1.16b
    orr v2.16b, v2.16b, v3.16b
    and v4.16b, v4.16b, v5.16b
    bcax v4.16b, v4.16b, v2.16b, v23.16b
    orr v24.16b, v24.16b, v4.16b
.endm

// Overlapping loads carry the history across vectors without shuffles.
.macro utf8_vector at
    ldr q0, [x10, #\at]
    ldur q1, [x10, #\at - 1]
    ldur q2, [x10, #\at - 2]
    ldur q3, [x10, #\at - 3]
    utf8_classify
.endm

// Leave the signed minimum of the 64 bytes at x10 in w0. If that is at
// least w12, they are all ASCII and hold no rejected NUL.
.macro utf8_minimum
    ldp q0, q1, [x10]
    ldp q2, q3, [x10, #32]
    smin v0.16b, v0.16b, v1.16b
    smin v2.16b, v2.16b, v3.16b
    smin v0.16b, v0.16b, v2.16b
    sminv b0, v0.16b
    smov w0, v0.b[0]
.endm

// x1 = start, x2 = byte count, at least 19. That is one vector and its
// three bytes of history. w12 = smallest accepted byte, 1 to reject NUL
// or 0 to allow it. Return x0 = 1 for valid UTF-8 and 0 otherwise.
// Every load stays inside the range. Change only x0, x10, x11, x13, the
// flags, v0 to v6 and v16 to v24, so x1 and x2 still describe the range.
.Uvalidate:
    add x11, x1, x2
    mov x10, x1
    cmp x2, #32
    b.hs .Uwide
    ldr q0, [x1]
    ldur q1, [x11, #-16]
    smin v0.16b, v0.16b, v1.16b
    b .Uascii_last
// Everything before x10 is ASCII. Most text is nothing else, so this loop
// is the widest. Past the first other byte only the later loops run.
.Uwide:
    subs x13, x2, #128
    b.lo .Uascii_half
.Uascii:
    ldp q0, q1, [x10]
    ldp q2, q3, [x10, #32]
    ldp q4, q5, [x10, #64]
    ldp q16, q17, [x10, #96]
    smin v0.16b, v0.16b, v1.16b
    smin v2.16b, v2.16b, v3.16b
    smin v4.16b, v4.16b, v5.16b
    smin v16.16b, v16.16b, v17.16b
    smin v0.16b, v0.16b, v2.16b
    smin v4.16b, v4.16b, v16.16b
    smin v0.16b, v0.16b, v4.16b
    sminv b0, v0.16b
    smov w0, v0.b[0]
    cmp w0, w12
    b.lt .Umixed
    add x10, x10, #128
    subs x13, x13, #128
    b.hs .Uascii
.Uascii_half:
    // Bit 6 is the same in the number of bytes left and in x13, which is
    // 128 less.
    tbz x13, #6, .Uascii_tail
    utf8_minimum
    cmp w0, w12
    b.lt .Umixed
    add x10, x10, #64
.Uascii_tail:
    // Look again at up to 64 bytes ending at the limit, without going
    // back past the start. Any bytes before x10 are known to be ASCII.
    sub x13, x11, #64
    cmp x13, x1
    csel x13, x13, x1, hi
    ldp q0, q1, [x13]
    ldp q2, q3, [x11, #-32]
    smin v0.16b, v0.16b, v1.16b
    smin v2.16b, v2.16b, v3.16b
    smin v0.16b, v0.16b, v2.16b
.Uascii_last:
    sminv b0, v0.16b
    smov w0, v0.b[0]
    cmp w0, w12
    b.lt .Umixed
    mov x0, #1
    ret

// From here to the end v16 to v23 hold constants and v24 collects errors.
// x13 = bytes from x10 to the limit.
.Umixed:
    adrp x13, .Utables
    add x13, x13, :lo12:.Utables
    ldr q16, [x13, x12, lsl #4]
    ldp q17, q18, [x13, #32]
    ldr q19, [x13, #64]
    movi v20.16b, #15
    movi v21.16b, #96
    movi v22.16b, #112
    movi v23.16b, #127
    movi v24.16b, #0
    sub x13, x11, x10
    cmp x10, x1
    b.ne .Uagain
    // Nothing precedes the first vector. Pretend that it follows spaces
    // instead of reading outside the range.
    ldr q0, [x10], #16
    movi v6.16b, #32
    ext v1.16b, v6.16b, v0.16b, #15
    ext v2.16b, v6.16b, v0.16b, #14
    ext v3.16b, v6.16b, v0.16b, #13
    utf8_classify
    sub x13, x13, #16
// Everything before x10 is classified, and v0 holds the last 16 of those
// bytes. They may end inside a character, but only if more of it follows.
.Uclassified:
    cmp x13, #64
    b.lo .Umixed_tail
    uqsub v6.16b, v0.16b, v19.16b
    utf8_minimum
    cmp w0, w12
    b.lt .Umixed_next
    // Classification sees a NUL as the byte before another. The ASCII
    // block is not classified, so look at the byte before it here.
    ldurb w0, [x10, #-1]
    orr v24.16b, v24.16b, v6.16b
    cmp w0, w12
    b.lo .Uinvalid
.Uskip:
    add x10, x10, #64
    sub x13, x13, #64
// Everything before x10 is ASCII or classified, up to a whole character.
.Uagain:
    cmp x13, #64
    b.lo .Umixed_tail
    utf8_minimum
    cmp w0, w12
    b.ge .Uskip
    // A lone accent often stands between long runs of ASCII. Classify
    // this block alone and go by the next one.
    .irp at, 0, 16, 32, 48
    utf8_vector \at
    .endr
    add x10, x10, #64
    sub x13, x13, #64
    b .Uclassified
// Two blocks in a row hold other text, so stop looking for ASCII between
// them. This loop spends every instruction on classification.
.Umixed_next:
    subs x13, x13, #128
    b.lo .Umixed_short
.Umixed_loop:
    .irp at, 0, 16, 32, 48
    utf8_vector \at
    .endr
    ldr q6, [x10, #64]
    .irp at, 64, 80, 96, 112
    utf8_vector \at
    smin v6.16b, v6.16b, v0.16b
    .endr
    sminv b6, v6.16b
    smov w0, v6.b[0]
    add x10, x10, #128
    cmp w0, w12
    b.ge .Uagain
    subs x13, x13, #128
    b.hs .Umixed_loop
.Umixed_short:
    add x13, x13, #128
.Umixed_tail:
    subs x13, x13, #16
    b.lo .Umixed_last
.Umixed_vector:
    utf8_vector 0
    add x10, x10, #16
    subs x13, x13, #16
    b.hs .Umixed_vector
.Umixed_last:
    // Classify the last vector again in place of a partial one. Then
    // reject a character cut off by the end, and a NUL in the last byte,
    // which no later vector has seen as its previous byte.
    sub x10, x11, #16
    utf8_vector 0
    ldr q0, [x10]
    uqsub v0.16b, v0.16b, v19.16b
    orr v24.16b, v24.16b, v0.16b
    ldrb w13, [x10, #15]
    umaxv b0, v24.16b
    umov w0, v0.b[0]
    cmp w13, w12
    ccmp w0, #0, #0, hs
    cset x0, eq
    ret
.Uinvalid:
    mov x0, #0
    ret

// .Kvalidate comes here for x11 >= 19 bytes at x10, also held in x2 and
// x1. Use only the registers of its scalar loop and leave the same way.
.Utext:
    mov x14, x30
    mov x12, #1
    bl .Uvalidate
    mov x30, x14
    cbnz x0, .Kstring
    b .Kbad_utf8

// vc_as_text comes here with x2 >= 19 bytes at x1. Its frame already
// holds x30. The scalar loop leaves x11 to x13 alone, so keep them.
.Uas_text:
    stp x11, x12, [sp, #-32]!
    str x13, [sp, #16]
    mov x12, #1
    bl .Uvalidate
    ldr x13, [sp, #16]
    ldp x11, x12, [sp], #32
    cbnz x0, .Vcopy_result
    b .Vtext_error

// scan.utf8(data, start, stop) calls this before its Vela body, with
// x11 = stop - start. Return x13 = 1 and the answer in x0, or x13 = 0 with
// x0 to x2 unchanged. The body then handles a start beyond the stop or a
// stop beyond the data. A tagged view carries its own length and address,
// as in vc_byte_data. NUL is valid here.
.Uscan:
    mov x13, #0
    cmp x1, x2
    b.hi .Uscan_return
    and x9, x0, #0x7fffffffffffffff
    ldur x10, [x9, #-8]
    cmp x2, x10
    b.hi .Uscan_return
    tbz x0, #63, .Uscan_plain
    ldr x9, [x9]
// The JSON stream kernel enters here, with x1 = start of x11 bytes at least 1,
// relative to x9. It relies on x3 to x8 and x15 to x17 staying as they are.
.Uscan_plain:
    add x1, x9, x1
    cmp x11, #19
    b.lo .Ushort
    stp x29, x30, [sp, #-16]!
    mov x2, x11
    mov x12, #0
    bl .Uvalidate
    ldp x29, x30, [sp], #16
    mov x13, #1
.Uscan_return:
    ret

// The rest of .Uscan for the x11 < 19 bytes at x1. Loads that overlap cover
// the range without a loop and never leave it. They are 8, 4 or 1 byte wide,
// and the one in the middle moves with the length.
.Ushort:
    mov x13, #1
    mov x0, #1
    add x10, x1, x11
    cmp x11, #8
    b.lo 1f
    sub x2, x11, #8
    mov x12, #8
    cmp x2, x12
    csel x2, x2, x12, lo
    ldr x9, [x1]
    ldr x12, [x1, x2]
    ldur x2, [x10, #-8]
    orr x9, x9, x12
    b 4f
1:  tbz x11, #2, 2f
    ldr w9, [x1]
    ldur w2, [x10, #-4]
    b 4f
2:  cbz x11, 3f
    lsr x2, x11, #1
    ldrb w9, [x1]
    ldrb w12, [x1, x2]
    ldurb w2, [x10, #-1]
    orr x9, x9, x12
    b 4f
3:  ret
4:  orr x9, x9, x2
    tst x9, #0x8080808080808080
    b.ne .Ushort_mixed
    ret
// Not all ASCII. Copy the range to the end of 32 bytes of space, which do
// not change the answer, and use the routine above for those.
.Ushort_mixed:
    stp x29, x30, [sp, #-48]!
    movi v0.16b, #32
    stp q0, q0, [sp, #16]
    add x9, sp, #48
    sub x9, x9, x11
    cmp x11, #8
    b.lo 1f
    sub x2, x11, #8
    mov x12, #8
    cmp x2, x12
    csel x2, x2, x12, lo
    ldr x0, [x1]
    ldr x12, [x1, x2]
    ldur x10, [x10, #-8]
    str x0, [x9]
    str x12, [x9, x2]
    str x10, [sp, #40]
    b 3f
1:  tbz x11, #2, 2f
    ldr w0, [x1]
    ldur w10, [x10, #-4]
    str w0, [x9]
    str w10, [sp, #44]
    b 3f
2:  lsr x2, x11, #1
    ldrb w0, [x1]
    ldrb w12, [x1, x2]
    ldurb w10, [x10, #-1]
    strb w0, [x9]
    strb w12, [x9, x2]
    strb w10, [sp, #47]
3:  add x1, sp, #16
    mov x2, #32
    mov x12, #0
    bl .Uvalidate
    ldp x29, x30, [sp], #48
    mov x13, #1
    ret
