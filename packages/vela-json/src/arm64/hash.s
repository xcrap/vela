// String hashing on Apple Silicon.
//
// One chain of h = (h ^ byte) * p takes four cycles per byte, whatever the
// decoder around it does. json.hashSpans returns only the sum over many
// strings, which needs far less work. Write l for the low byte of h. Then
//     h ^ byte = h + d    with    d = (l ^ byte) - l
// so a string of n bytes ends at h = seed * p^n + sum(d[i] * p^(n - i)).
// Line the strings up at their last byte. Every d in the same row then has
// the same weight, and one 64-bit multiplication serves the whole row:
//     total = (total + sum of the row) * p
// Only l differs between strings. It follows l = (l ^ byte) * p modulo 256,
// which NEON computes for 16 strings at once.
//
// Zero bytes in front of a shorter string leave d = 0, because l ^ 0 = l.
// Its lane starts from seed / p^(zeros), which reaches seed on the first
// real byte. That needs an odd p. Even factors use the Vela body.
//
// The lanes hold l ^ 128 instead of l. An odd factor maps (l ^ 128) * p to
// (l * p) ^ 128, so the recurrence is the same, and both halves of d become
// signed bytes that one pair of SDOT instructions can add and subtract.
//
// hook user_9600_json_hashDecode .Njson_hashDecode
// hook user_9600_json_hashSpans .Njson_hashSpans
.section .rodata
.p2align 4
// The 16 bytes at offset n move the first n bytes of a vector to its end
// and clear the rest. TBL reads 255 as zero.
.Njson_hash_slide:
    .byte 255, 255, 255, 255, 255, 255, 255, 255
    .byte 255, 255, 255, 255, 255, 255, 255, 255
    .byte 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15

// Offsets in the frame of .Njson_hashSpans. Strings of up to 16 bytes go
// to SHORT, already lined up. Longer ones wait in LONG as address and size.
// Strings with escapes are decoded into TEXT first.
.set .Njson_hash_SHORT, 0            // 64 blocks of 16 bytes
.set .Njson_hash_ROWS, 1024          // 16 rows of 64 bytes
.set .Njson_hash_SIZES, 2048         // size of each short string, one byte
.set .Njson_hash_STARTS, 2112        // low byte of seed / p^n, for n below 64
.set .Njson_hash_POWERS, 2176        // p^n for n up to 16
.set .Njson_hash_SUMS, 2336          // results of the Vela body, length before
.set .Njson_hash_REST, 2368          // 32 spans for the Vela body, length before
.set .Njson_hash_LANES, 2880         // end and block count of 32 strings
.set .Njson_hash_FIRST, 3392         // their first blocks, lined up
.set .Njson_hash_LOW, 3904           // their starting low bytes
.set .Njson_hash_ZERO, 3936          // 16 zero bytes
.set .Njson_hash_BLOCKS, 3968        // p^(16 * n) for n below 256
.set .Njson_hash_COUNTS, 6016        // strings per block count, 16 bits each
.set .Njson_hash_ORDER, 6528         // LONG by falling block count
.set .Njson_hash_LONG, 7552          // 512 addresses and sizes
.set .Njson_hash_TEXT, 15760         // decoded strings, length before
.set .Njson_hash_ROOM, 65536
.set .Njson_hash_FRAME, .Njson_hash_TEXT + .Njson_hash_ROOM

.text
.p2align 4

// Two rounds of a 16 by 16 byte transposition on four registers. Uses v16
// to v19.
.macro hash_mix a, b, c, d
    zip1 v16.16b, v\a\().16b, v\c\().16b
    zip2 v17.16b, v\a\().16b, v\c\().16b
    zip1 v18.16b, v\b\().16b, v\d\().16b
    zip2 v19.16b, v\b\().16b, v\d\().16b
    zip1 v\a\().16b, v16.16b, v18.16b
    zip2 v\b\().16b, v16.16b, v18.16b
    zip1 v\c\().16b, v17.16b, v19.16b
    zip2 v\d\().16b, v17.16b, v19.16b
.endm

// Turn 16 strings in v0 to v15 into 16 rows, first byte first.
.macro hash_transpose
    hash_mix 0, 4, 8, 12
    hash_mix 1, 5, 9, 13
    hash_mix 2, 6, 10, 14
    hash_mix 3, 7, 11, 15
    hash_mix 0, 1, 2, 3
    hash_mix 4, 5, 6, 7
    hash_mix 8, 9, 10, 11
    hash_mix 12, 13, 14, 15
.endm

// Advance the 16 lanes in \low by the bytes in \row and add their
// differences to v19. v24 = p, v25 = 1 and v26 = -1 in every byte.
// Overwrites \row.
.macro hash_lanes row, low
    eor v\row\().16b, v\row\().16b, v\low\().16b
    sdot v19.4s, v\low\().16b, v26.16b
    sdot v19.4s, v\row\().16b, v25.16b
    mul v\low\().16b, v\row\().16b, v24.16b
.endm

// Fold the sum of a row from v19 into x5, which lacks one last factor.
.macro hash_row
    addv s19, v19.4s
    smov x8, v19.s[0]
    madd x5, x5, x24, x8
.endm

// Load one block of a lane, the one that ends x6 - 16 bytes before the end
// of its string. x7 = x6 / 16. The first block comes from FIRST, since the
// string may start inside it. A lane that has not started reads zeros.
// x12 = LANES, x13 = FIRST, x14 = ZERO. Uses x8 to x10.
.macro hash_load register, lane
    ldp x8, x9, [x12, #16 * \lane]
    add x10, x13, #16 * \lane
    sub x8, x8, x6
    cmp x9, x7
    csel x8, x8, x10, hi
    csel x8, x8, x14, hs
    ldr q\register, [x8]
.endm

.macro hash_constants
    dup v24.16b, w24
    movi v25.16b, #1
    movi v26.16b, #255
.endm

.macro hash_restore
    mov sp, x29
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp d8, d9, [sp, #96]
    ldp d10, d11, [sp, #112]
    ldp d12, d13, [sp, #128]
    ldp d14, d15, [sp, #144]
    ldp x29, x30, [sp], #224
.endm

// The Vela function that decodes escapes. This entry adds nothing. It makes
// the label of the body available to the code below in every program.
.Njson_hashDecode:
    b .Njson_hashDecode_body

// x0 = text, x1 = spans, x2 = words used in spans, x3 = seed, x4 = factor,
// x5 = totals. Arrays and text have their length at -8. Trust none of it.
// Each span is read once and checked before use. A call that the Vela body
// would reject goes there as a whole, with the totals still unchanged.
.Njson_hashSpans:
    ldur x8, [x1, #-8]
    ldur x9, [x5, #-8]
    ldur x10, [x0, #-8]
    // A handful of strings cannot repay the tables below.
    cmp x2, #16
    ccmp x2, x8, #2, hs
    b.hi .Njson_hash_spans_other
    cmp x9, #2
    ccmp x10, #16, #0, hs
    b.lo .Njson_hash_spans_other
    tbnz x2, #0, .Njson_hash_spans_other
    tbnz x4, #0, .Njson_hash_spans_native
.Njson_hash_spans_other:
    b .Njson_hashSpans_body

// x19 = text, x20 = its length, x21 and x22 = spans left, x23 = seed,
// x24 = p, x25 = used bytes of TEXT, x26 = sum of p^size, x27 = sum of
// everything else in the hashes, x28 = bytes. x15, x16 and x17 count short
// strings, long strings and words of spans that wait for the Vela body.
.Njson_hash_spans_native:
    stp x29, x30, [sp, #-224]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    stp d8, d9, [sp, #96]
    stp d10, d11, [sp, #112]
    stp d12, d13, [sp, #128]
    stp d14, d15, [sp, #144]
    stp x1, x2, [sp, #160]
    str x5, [sp, #176]
    sub sp, sp, #(.Njson_hash_FRAME & 0xfff000)
    sub sp, sp, #(.Njson_hash_FRAME & 0xfff)
    mov x19, x0
    mov x20, x10
    mov x21, x1
    add x22, x1, x2, lsl #3
    mov x23, x3
    mov x24, x4
    mov x25, #0
    mov x26, #0
    mov x27, #0
    mov x28, #0
    mov x15, #0
    mov x16, #0
    mov x17, #0
    adrp x11, .Njson_hash_slide
    add x11, x11, :lo12:.Njson_hash_slide

    add x12, sp, #.Njson_hash_POWERS
    mov x8, #1
    mov x9, #17
.Njson_hash_spans_powers:
    str x8, [x12], #8
    mul x8, x8, x24
    subs x9, x9, #1
    b.ne .Njson_hash_spans_powers
    // 1 / p modulo 256. The first guess has five correct bits and a Newton
    // step doubles them.
    add w8, w24, w24, lsl #1
    eor w8, w8, #2
    mov w9, #2
    msub w9, w24, w8, w9
    mul w8, w8, w9
    // Starting low bytes, 16 one by one and the rest by vectors.
    add x12, sp, #.Njson_hash_STARTS
    eor w9, w23, #128
    mov x10, #16
.Njson_hash_spans_starts:
    strb w9, [x12], #1
    mul w9, w9, w8
    subs x10, x10, #1
    b.ne .Njson_hash_spans_starts
    mul w8, w8, w8
    mul w8, w8, w8
    mul w8, w8, w8
    mul w8, w8, w8
    dup v1.16b, w8
    ldur q0, [x12, #-16]
    mul v2.16b, v0.16b, v1.16b
    mul v3.16b, v2.16b, v1.16b
    mul v4.16b, v3.16b, v1.16b
    str q2, [x12]
    stp q3, q4, [x12, #16]
    movi v0.16b, #0
    str q0, [sp, #.Njson_hash_ZERO]
    add x12, sp, #(.Njson_hash_TEXT & 0xfff000)
    add x12, x12, #(.Njson_hash_TEXT & 0xfff)
    mov x8, #.Njson_hash_ROOM
    stur x8, [x12, #-8]

// Empty a full queue, then find how many spans fit before either queue could
// fill up. x0 = the end of that run. Within it x3 = last offset that leaves
// room for a vector, x4 = largest size for LONG, x5 = 16 and x6, x7, x11 and
// x14 = POWERS, SIZES, .Njson_hash_slide and LONG.
.Njson_hash_spans_resume:
    cmp x15, #64
    b.ne .Njson_hash_spans_short_room
    bl .Njson_hash_short
.Njson_hash_spans_short_room:
    cmp x16, #512
    b.ne .Njson_hash_spans_long_room
    bl .Njson_hash_long
.Njson_hash_spans_long_room:
    cmp x21, x22
    b.eq .Njson_hash_spans_last
    mov x8, #64
    mov x9, #512
    sub x8, x8, x15
    sub x9, x9, x16
    cmp x8, x9
    csel x8, x8, x9, lo
    add x0, x21, x8, lsl #4
    cmp x0, x22
    csel x0, x0, x22, lo
    sub x3, x20, #16
    mov x4, #255 * 16
    mov x5, #16
    add x6, sp, #.Njson_hash_POWERS
    add x7, sp, #.Njson_hash_SIZES
    adrp x11, .Njson_hash_slide
    add x11, x11, :lo12:.Njson_hash_slide
    add x14, sp, #(.Njson_hash_LONG & 0xfff000)
    add x14, x14, #(.Njson_hash_LONG & 0xfff)

// x8 = start, x9 = shape, x10 = size. An escaped string gets a huge size
// here. The size is compared with what remains after the start, once the
// start is known to lie in the text, so nothing can wrap around. Put every
// string in both queues and advance only the one it belongs to. Short and
// long strings alternate too irregularly to predict a branch.
.Njson_hash_spans_next:
    ldp x8, x9, [x21], #16
    ror x10, x9, #1
    sub x12, x20, x8
    cmp x8, x3
    ccmp x10, x12, #2, ls
    ccmp x10, x4, #2, ls
    b.hi .Njson_hash_spans_unusual
    ldr q0, [x19, x8]
    add x8, x19, x8
    add x12, x14, x16, lsl #4
    stp x8, x10, [x12]
    add x28, x28, x10
    cmp x10, #16
    csel x13, x10, x5, ls
    ldr q1, [x11, x13]
    ldr x12, [x6, x13, lsl #3]
    strb w13, [x7, x15]
    tbl v0.16b, {v0.16b}, v1.16b
    str q0, [sp, x15, lsl #4]
    csel x12, x12, xzr, ls
    add x26, x26, x12
    cinc x15, x15, ls
    cinc x16, x16, hi
    cmp x21, x0
    b.ne .Njson_hash_spans_next
    b .Njson_hash_spans_resume

// An escaped, very long or invalid span, or one near the end of the text.
// x12 = bytes from the start to the end of the text.
.Njson_hash_spans_unusual:
    lsr x10, x9, #1
    subs x12, x20, x8
    ccmp x12, x10, #0, hs
    b.lo .Njson_hash_spans_bad
    tbnz x9, #0, .Njson_hash_spans_escaped
    cmp x10, #16
    b.hi .Njson_hash_spans_plain
    // A short string is loaded as a whole vector, which must fit too.
    cmp x12, #16
    b.lo .Njson_hash_spans_body
.Njson_hash_spans_plain:
    add x8, x19, x8

// x8 = address of x10 plain bytes, in the text or in TEXT.
.Njson_hash_spans_string:
    add x28, x28, x10
    cmp x10, #16
    b.hi .Njson_hash_spans_long
    ldr q0, [x8]
    ldr q1, [x11, x10]
    add x12, sp, #.Njson_hash_POWERS
    add x13, sp, #.Njson_hash_SIZES
    ldr x12, [x12, x10, lsl #3]
    strb w10, [x13, x15]
    tbl v0.16b, {v0.16b}, v1.16b
    add x26, x26, x12
    str q0, [sp, x15, lsl #4]
    add x15, x15, #1
    b .Njson_hash_spans_resume

.Njson_hash_spans_long:
    cmp x10, #255 * 16
    b.hi .Njson_hash_spans_huge
    add x12, sp, #(.Njson_hash_LONG & 0xfff000)
    add x12, x12, #(.Njson_hash_LONG & 0xfff)
    add x12, x12, x16, lsl #4
    stp x8, x10, [x12]
    add x16, x16, #1
    b .Njson_hash_spans_resume

// Decoding never makes a valid string longer. The Vela body has no more room
// than that, so let it report one that grows. If TEXT has no room left for
// the raw length, hash the strings that wait in it and read the span again.
.Njson_hash_spans_escaped:
    mov x12, #.Njson_hash_ROOM
    cmp x10, x12
    b.hi .Njson_hash_spans_body
    sub x12, x12, x25
    cmp x10, x12
    b.ls .Njson_hash_spans_decode
    sub x21, x21, #16
    mov x25, #0
    cbz x16, .Njson_hash_spans_resume
    bl .Njson_hash_long
    b .Njson_hash_spans_resume
.Njson_hash_spans_decode:
    stp x15, x16, [x29, #192]
    str x17, [x29, #208]
    mov x0, x19
    mov x1, x8
    add x2, x8, x10
    add x3, sp, #(.Njson_hash_TEXT & 0xfff000)
    add x3, x3, #(.Njson_hash_TEXT & 0xfff)
    mov x4, x25
    str x10, [x29, #216]
    bl .Njson_hashDecode_body
    add x8, sp, #(.Njson_hash_TEXT & 0xfff000)
    add x8, x8, #(.Njson_hash_TEXT & 0xfff)
    add x8, x8, x25
    sub x10, x0, x25
    ldr x12, [x29, #216]
    cmp x10, x12
    b.hi .Njson_hash_spans_bad
    mov x25, x0
    ldp x15, x16, [x29, #192]
    ldr x17, [x29, #208]
    adrp x11, .Njson_hash_slide
    add x11, x11, :lo12:.Njson_hash_slide
    b .Njson_hash_spans_string

// Too long for the block counts of a group. Follow the chain itself.
.Njson_hash_spans_huge:
    mov x9, x23
.Njson_hash_spans_byte:
    ldrb w12, [x8], #1
    eor x9, x9, x12
    mul x9, x9, x24
    subs x10, x10, #1
    b.ne .Njson_hash_spans_byte
    add x27, x27, x9
    b .Njson_hash_spans_resume

// Leave the rare short string in the last 16 bytes of the text, and one with
// escapes that could overflow TEXT, to the Vela body. Pass these spans in a
// private array.
.Njson_hash_spans_body:
    add x12, sp, #.Njson_hash_REST
    add x12, x12, x17, lsl #3
    stp x8, x9, [x12]
    add x17, x17, #2
    cmp x17, #64
    b.ne .Njson_hash_spans_resume
    bl .Njson_hash_delegate
    b .Njson_hash_spans_resume

.Njson_hash_spans_last:
    cbz x15, .Njson_hash_spans_no_short
    bl .Njson_hash_short
.Njson_hash_spans_no_short:
    cbz x16, .Njson_hash_spans_no_long
    bl .Njson_hash_long
.Njson_hash_spans_no_long:
    cbz x17, .Njson_hash_spans_total
    bl .Njson_hash_delegate
.Njson_hash_spans_total:
    // The only writes to the caller's totals.
    ldr x12, [x29, #176]
    ldp x8, x9, [x12]
    madd x8, x26, x23, x8
    add x8, x8, x27
    add x9, x9, x28
    stp x8, x9, [x12]
    hash_restore
    ret

// Start over in Vela with the original arguments.
.Njson_hash_spans_bad:
    mov x0, x19
    ldp x1, x2, [x29, #160]
    mov x3, x23
    mov x4, x24
    ldr x5, [x29, #176]
    hash_restore
    b .Njson_hashSpans_body

// Run the Vela body on the waiting spans with private totals. It may
// change any register that a call may change.
.Njson_hash_delegate:
    stp x15, x16, [x29, #192]
    str x30, [x29, #208]
    add x1, sp, #.Njson_hash_REST
    stur x17, [x1, #-8]
    add x5, sp, #.Njson_hash_SUMS
    mov x8, #2
    stur x8, [x5, #-8]
    stp xzr, xzr, [x5]
    mov x0, x19
    mov x2, x17
    mov x3, x23
    mov x4, x24
    bl .Njson_hashSpans_body
    add x12, sp, #.Njson_hash_SUMS
    ldp x8, x9, [x12]
    add x27, x27, x8
    add x28, x28, x9
    ldp x15, x16, [x29, #192]
    ldr x30, [x29, #208]
    mov x17, #0
    adrp x11, .Njson_hash_slide
    add x11, x11, :lo12:.Njson_hash_slide
    ret

// Hash the x15 blocks in SHORT. Empty places hold zeros, whose differences
// are zero whatever their lanes start from.
.Njson_hash_short:
    hash_constants
    movi v0.16b, #0
.Njson_hash_short_clear:
    cmp x15, #64
    b.hs .Njson_hash_short_full
    str q0, [sp, x15, lsl #4]
    add x15, x15, #1
    b .Njson_hash_short_clear
.Njson_hash_short_full:
    add x12, sp, #.Njson_hash_SIZES
    add x13, sp, #.Njson_hash_STARTS
    ld1 {v0.16b, v1.16b, v2.16b, v3.16b}, [x12]
    ldp q16, q17, [x13]
    movi v4.16b, #16
    .irp n, 0, 1, 2, 3
    sub v\n\().16b, v4.16b, v\n\().16b
    tbl v2\n\().16b, {v16.16b, v17.16b}, v\n\().16b
    .endr
    mov x12, sp
    add x13, sp, #.Njson_hash_ROWS
    mov x15, #4
.Njson_hash_short_rows:
    ldp q0, q1, [x12]
    ldp q2, q3, [x12, #32]
    ldp q4, q5, [x12, #64]
    ldp q6, q7, [x12, #96]
    ldp q8, q9, [x12, #128]
    ldp q10, q11, [x12, #160]
    ldp q12, q13, [x12, #192]
    ldp q14, q15, [x12, #224]
    add x12, x12, #256
    hash_transpose
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    str q\n, [x13, #64 * \n]
    .endr
    add x13, x13, #16
    subs x15, x15, #1
    b.ne .Njson_hash_short_rows
    add x13, sp, #.Njson_hash_ROWS
    mov x5, #0
    .rept 16
    ldp q0, q1, [x13], #32
    ldp q2, q3, [x13], #32
    movi v19.16b, #0
    hash_lanes 0, 20
    hash_lanes 1, 21
    hash_lanes 2, 22
    hash_lanes 3, 23
    hash_row
    .endr
    madd x27, x5, x24, x27
    ret

// Hash the x16 strings in LONG, 32 at a time by falling block count. All
// lanes of a group end together and join when their first block comes up.
// Until the 17th string starts, one vector of lanes is enough.
.Njson_hash_long:
    hash_constants
    add x12, sp, #(.Njson_hash_COUNTS & 0xfff000)
    add x12, x12, #(.Njson_hash_COUNTS & 0xfff)
    movi v0.16b, #0
    .irp n, 0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448, 480
    stp q0, q0, [x12, #\n]
    .endr
    // Count the strings with each number of blocks. x14 = largest number.
    add x13, sp, #(.Njson_hash_LONG & 0xfff000)
    add x13, x13, #(.Njson_hash_LONG & 0xfff)
    mov x14, #0
    mov x9, #0
.Njson_hash_long_count:
    add x8, x13, x9, lsl #4
    ldr x8, [x8, #8]
    add x8, x8, #15
    lsr x8, x8, #4
    ldrh w10, [x12, x8, lsl #1]
    add w10, w10, #1
    strh w10, [x12, x8, lsl #1]
    cmp x8, x14
    csel x14, x8, x14, hi
    add x9, x9, #1
    cmp x9, x16
    b.ne .Njson_hash_long_count
    // Turn the counts into first positions and raise p^16 to each number.
    mov x8, x14
    mov x9, #0
.Njson_hash_long_place:
    ldrh w10, [x12, x8, lsl #1]
    strh w9, [x12, x8, lsl #1]
    add x9, x9, x10
    subs x8, x8, #1
    b.ne .Njson_hash_long_place
    add x10, sp, #.Njson_hash_BLOCKS
    ldr x9, [sp, #.Njson_hash_POWERS + 128]
    mov x8, #1
.Njson_hash_long_power:
    str x8, [x10], #8
    mul x8, x8, x9
    subs x14, x14, #1
    b.pl .Njson_hash_long_power
    add x2, sp, #(.Njson_hash_ORDER & 0xfff000)
    add x2, x2, #(.Njson_hash_ORDER & 0xfff)
    mov x9, #0
.Njson_hash_long_order:
    add x8, x13, x9, lsl #4
    ldr x8, [x8, #8]
    add x8, x8, #15
    lsr x8, x8, #4
    ldrh w10, [x12, x8, lsl #1]
    strh w9, [x2, x10, lsl #1]
    add w10, w10, #1
    strh w10, [x12, x8, lsl #1]
    add x9, x9, #1
    cmp x9, x16
    b.ne .Njson_hash_long_order

// x2 = next place in ORDER, x16 = strings left, x3 = blocks of the 17th
// string, x7 = blocks of the first. Each half of the group counts its zero
// bytes from its own first string.
.Njson_hash_long_group:
    add x12, sp, #.Njson_hash_LANES
    add x13, sp, #.Njson_hash_FIRST
    add x14, sp, #.Njson_hash_LOW
    mov x7, #0
    mov x0, #32
.Njson_hash_long_half:
    mov x3, #0
    cbz x16, .Njson_hash_long_lane
    ldrh w8, [x2]
    add x9, sp, #(.Njson_hash_LONG & 0xfff000)
    add x9, x9, #(.Njson_hash_LONG & 0xfff)
    add x8, x9, x8, lsl #4
    ldr x8, [x8, #8]
    add x8, x8, #15
    lsr x3, x8, #4
    cmp x0, #32
    csel x7, x3, x7, eq
.Njson_hash_long_lane:
    cbz x16, .Njson_hash_long_empty
    sub x16, x16, #1
    ldrh w8, [x2], #2
    add x9, sp, #(.Njson_hash_LONG & 0xfff000)
    add x9, x9, #(.Njson_hash_LONG & 0xfff)
    add x8, x9, x8, lsl #4
    ldp x8, x9, [x8]
    add x10, x9, #15
    lsr x10, x10, #4
    // The first block holds the first 1 to 16 bytes at its end.
    sub x4, x9, x10, lsl #4
    add x4, x4, #16
    ldr q0, [x8]
    ldr q1, [x11, x4]
    tbl v0.16b, {v0.16b}, v1.16b
    str q0, [x13], #16
    add x8, x8, x9
    stp x8, x10, [x12], #16
    // Start from seed / p^(zeros). Those powers repeat after 64 steps.
    lsl x4, x3, #4
    sub x4, x4, x9
    and x4, x4, #63
    add x5, sp, #.Njson_hash_STARTS
    ldrb w4, [x5, x4]
    strb w4, [x14], #1
    lsr x4, x9, #4
    and x9, x9, #15
    add x5, sp, #.Njson_hash_BLOCKS
    add x6, sp, #.Njson_hash_POWERS
    ldr x4, [x5, x4, lsl #3]
    ldr x9, [x6, x9, lsl #3]
    madd x26, x4, x9, x26
    b .Njson_hash_long_filled
.Njson_hash_long_empty:
    stp xzr, xzr, [x12], #16
    add x13, x13, #16
    strb wzr, [x14], #1
.Njson_hash_long_filled:
    sub x0, x0, #1
    cmp x0, #16
    b.eq .Njson_hash_long_half
    cbnz x0, .Njson_hash_long_lane

    add x12, sp, #.Njson_hash_LOW
    ldp q20, q21, [x12]
    add x12, sp, #.Njson_hash_LANES
    add x13, sp, #.Njson_hash_FIRST
    add x14, sp, #.Njson_hash_ZERO
    lsl x6, x7, #4
    mov x5, #0
    cmp x7, x3
    b.eq .Njson_hash_long_double
.Njson_hash_long_single:
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    hash_load \n, \n
    .endr
    hash_transpose
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    movi v19.16b, #0
    hash_lanes \n, 20
    hash_row
    .endr
    sub x6, x6, #16
    sub x7, x7, #1
    cmp x7, x3
    b.ne .Njson_hash_long_single
    cbz x7, .Njson_hash_long_done
.Njson_hash_long_double:
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    hash_load \n, \n
    .endr
    hash_transpose
    add x4, sp, #.Njson_hash_ROWS
    stp q0, q1, [x4]
    stp q2, q3, [x4, #32]
    stp q4, q5, [x4, #64]
    stp q6, q7, [x4, #96]
    stp q8, q9, [x4, #128]
    stp q10, q11, [x4, #160]
    stp q12, q13, [x4, #192]
    stp q14, q15, [x4, #224]
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    hash_load \n, (16 + \n)
    .endr
    hash_transpose
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    ldr q27, [x4, #16 * \n]
    movi v19.16b, #0
    hash_lanes 27, 20
    hash_lanes \n, 21
    hash_row
    .endr
    sub x6, x6, #16
    subs x7, x7, #1
    b.ne .Njson_hash_long_double
.Njson_hash_long_done:
    madd x27, x5, x24, x27
    cbnz x16, .Njson_hash_long_group
    ret
