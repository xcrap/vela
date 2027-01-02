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
// hook user_9600_json_hashSpansBytes .Njson_hashSpansBytes
// hook user_9600_json_portableHashRun .Njson_portableHashRun
// hook user_9600_json_portableHashSimple .Njson_portableHashSimple
.section .rodata
.p2align 4
// The 16 bytes at offset n move the first n bytes of a vector to its end
// and clear the rest. TBL reads 255 as zero.
.Njson_hash_slide:
    .byte 255, 255, 255, 255, 255, 255, 255, 255
    .byte 255, 255, 255, 255, 255, 255, 255, 255
    .byte 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
// The places from 0 to 15 that have bit 0, 1, 2 and 3, from offset 32 on.
    .quad 0xff00ff00ff00ff00, 0xff00ff00ff00ff00
    .quad 0xffff0000ffff0000, 0xffff0000ffff0000
    .quad 0xffffffff00000000, 0xffffffff00000000
    .quad 0, 0xffffffffffffffff

// Cut a single string from this many bytes on. Measured. 78 is the least
// that leaves every segment a byte and room for a vector.
.set .Njson_hash_CUT, 142

// Up to this many words of spans, so up to 7 strings, go to a loop over the
// bytes. It costs less than the tables of the lanes. Measured with strings of
// random length: one batch again and again would favour the loop, since the
// end of each string is then predicted.
.set .Njson_hash_FEW, 14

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
// A copy of one string with escapes from a byte buffer, length before.
.set .Njson_hash_COPY, .Njson_hash_TEXT + .Njson_hash_ROOM + 16
.set .Njson_hash_COPIED, 4096
.set .Njson_hash_FRAME, .Njson_hash_COPY + .Njson_hash_COPIED

// The byte that a one-letter escape stands for, or zero.
.Njson_hash_escapes:
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 34, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 47
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 92, 0, 0, 0
    .byte 0, 0, 8, 0, 0, 0, 12, 0, 0, 0, 0, 0, 0, 0, 10, 0
    .byte 0, 0, 13, 0, 9, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0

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
    ldp x29, x30, [sp], #240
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
    mov x6, x0
    ldur x10, [x0, #-8]
    adr x7, .Njson_hashSpans_body
    mov x11, #0
    b .Njson_hash_spans_resolved

// The same for bytes. With bit 63 of x0 set they are a view, whose
// descriptor holds the address and has the length at -8.
//
// Behind both entries x0 is the address of the text, x6 the argument that
// the Vela body takes, x7 that body and x11 is 1 for bytes. A program can hold
// one of the two functions only, so the shared code names neither body.
.Njson_hashSpansBytes:
    mov x6, x0
    and x0, x0, #0x7fffffffffffffff
    ldur x10, [x0, #-8]
    adr x7, .Njson_hashSpansBytes_body
    mov x11, #1
    tbz x6, #63, .Njson_hash_spans_resolved
    ldr x0, [x0]
.Njson_hash_spans_resolved:
    cmp x2, #.Njson_hash_FEW
    b.ls .Njson_hash_few

// Continue only with arguments that the Vela body accepts, x10 bytes of text
// and enough strings to repay the tables below.
.Njson_hash_spans_check:
    ldur x8, [x1, #-8]
    ldur x9, [x5, #-8]
    cmp x2, #16
    ccmp x2, x8, #2, hs
    b.hi .Njson_hash_spans_other
    cmp x9, #2
    ccmp x10, #16, #0, hs
    b.lo .Njson_hash_spans_other
    tbnz x2, #0, .Njson_hash_spans_other
    tbnz x4, #0, .Njson_hash_spans_native
.Njson_hash_spans_other:
    mov x0, x6
    br x7

// Few strings, byte by byte. Different strings overlap, as their hashes do
// not wait for each other. Decode the escapes of one letter on the way.
// Anything else goes to the lanes or to the Vela body, with the arguments and
// the totals unchanged: a bad span, \u, an escape that is not valid, and for
// bytes a string with an escape and a byte that may not be text.
//
// x8 = next byte, x12 = sum of the hashes, x13 = decoded size, x14 and x15 =
// spans left, x16 = hash, x17 = raw bytes left.
.Njson_hash_few:
    ldur x8, [x1, #-8]
    ldur x9, [x5, #-8]
    cmp x2, x8
    ccmp x9, #2, #0, ls
    b.lo .Njson_hash_spans_check
    tbnz x2, #0, .Njson_hash_spans_check
    mov x12, #0
    mov x13, #0
    mov x14, x1
    add x15, x1, x2, lsl #3
    cbz x2, .Njson_hash_few_total
.Njson_hash_few_next:
    ldp x8, x9, [x14], #16
    subs x16, x10, x8
    lsr x17, x9, #1
    ccmp x16, x17, #0, hs
    b.lo .Njson_hash_spans_check
    add x13, x13, x17
    add x8, x0, x8
    mov x16, x3
    cbz x17, .Njson_hash_few_done
    tbnz x9, #0, .Njson_hash_few_escaped
.Njson_hash_few_byte:
    ldrb w9, [x8], #1
    eor x16, x16, x9
    subs x17, x17, #1
    mul x16, x16, x4
    b.ne .Njson_hash_few_byte
.Njson_hash_few_done:
    add x12, x12, x16
    cmp x14, x15
    b.ne .Njson_hash_few_next
.Njson_hash_few_total:
    ldp x8, x9, [x5]
    add x8, x8, x12
    add x9, x9, x13
    stp x8, x9, [x5]
    ret

// Bytes other than 1 to 127 stop here as well, unless the argument is text.
.Njson_hash_few_escaped:
    ldrb w9, [x8], #1
    cmp w9, #92
    b.eq .Njson_hash_few_escape
    cbz x11, .Njson_hash_few_letter
    sub w9, w9, #1
    cmp w9, #126
    b.hi .Njson_hash_spans_check
    add w9, w9, #1
.Njson_hash_few_letter:
    eor x16, x16, x9
    subs x17, x17, #1
    mul x16, x16, x4
    b.ne .Njson_hash_few_escaped
    b .Njson_hash_few_done
.Njson_hash_few_escape:
    subs x17, x17, #1
    b.eq .Njson_hash_spans_check
    ldrb w9, [x8], #1
    sub x13, x13, #1
    fmov d0, x10
    adrp x10, .Njson_hash_escapes
    add x10, x10, :lo12:.Njson_hash_escapes
    ldrb w9, [x10, x9]
    fmov x10, d0
    cbnz w9, .Njson_hash_few_letter
    b .Njson_hash_spans_check

// x19 = text, x20 = its length, x21 and x22 = spans left, x23 = seed,
// x24 = p, x25 = used bytes of TEXT, x26 = sum of p^size, x27 = sum of
// everything else in the hashes, x28 = bytes. x15, x16 and x17 count short
// strings, long strings and words of spans that wait for the Vela body.
.Njson_hash_spans_native:
    stp x29, x30, [sp, #-240]!
    mov x29, sp
    str x11, [sp, #184]
    stp x6, x7, [sp, #224]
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

    // The even and the odd powers, in two chains that do not wait for each other.
    add x12, sp, #.Njson_hash_POWERS
    mul x10, x24, x24
    mov x8, #1
    mov x9, x24
    .rept 8
    stp x8, x9, [x12], #16
    mul x8, x8, x10
    mul x9, x9, x10
    .endr
    str x8, [x12]
    // 1 / p modulo 256. The first guess has five correct bits and a Newton
    // step doubles them.
    add w8, w24, w24, lsl #1
    eor w8, w8, #2
    mov w9, #2
    msub w9, w24, w8, w9
    mul w8, w8, w9
    // Starting low bytes. Each bit of a place multiplies by one more square
    // of 1 / p. Four steps give 16 places, and v1 the factor to the next 16.
    eor w9, w23, #128
    dup v0.16b, w9
    dup v1.16b, w8
    ldp q4, q5, [x11, #32]
    ldp q6, q7, [x11, #64]
    .irp bit, 4, 5, 6, 7
    mul v2.16b, v0.16b, v1.16b
    mul v1.16b, v1.16b, v1.16b
    bit v0.16b, v2.16b, v\bit\().16b
    .endr
    add x12, sp, #.Njson_hash_STARTS
    mul v2.16b, v0.16b, v1.16b
    mul v3.16b, v2.16b, v1.16b
    mul v4.16b, v3.16b, v1.16b
    stp q0, q2, [x12]
    stp q3, q4, [x12, #32]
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
    ldr x13, [x29, #184]
    cbnz x13, .Njson_hash_spans_copy
    mov x0, x19
    mov x1, x8
    add x2, x8, x10
.Njson_hash_spans_copied:
    stp x15, x16, [x29, #192]
    str x17, [x29, #208]
    str x10, [x29, #216]
    add x3, sp, #(.Njson_hash_TEXT & 0xfff000)
    add x3, x3, #(.Njson_hash_TEXT & 0xfff)
    mov x4, x25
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

// The decoder takes text, and bytes are not text. Copy the string and put its
// length in front. Only ASCII without a zero byte is sure to be valid text.
// The Vela body checks every other string, as well as a very long one.
.Njson_hash_spans_copy:
    cmp x10, #.Njson_hash_COPIED
    b.hi .Njson_hash_spans_body
    add x0, sp, #(.Njson_hash_COPY & 0xfff000)
    add x0, x0, #(.Njson_hash_COPY & 0xfff)
    add x14, x19, x8
    subs x7, x10, #16
    b.lo .Njson_hash_spans_copy_short
    // v1 collects every bit and v2 the smallest bytes. The last vector
    // ends with the string and can overlap the one before.
    movi v1.16b, #0
    movi v2.16b, #255
    mov x6, #0
.Njson_hash_spans_copy_next:
    cmp x6, x7
    csel x6, x6, x7, lo
    ldr q0, [x14, x6]
    str q0, [x0, x6]
    orr v1.16b, v1.16b, v0.16b
    umin v2.16b, v2.16b, v0.16b
    add x6, x6, #16
    b.lo .Njson_hash_spans_copy_next
    uminv b2, v2.16b
    fmov w7, s2
    cbz w7, .Njson_hash_spans_body
    b .Njson_hash_spans_copy_ascii
.Njson_hash_spans_copy_short:
    sub x12, x20, x8
    cmp x12, #16
    b.lo .Njson_hash_spans_body
    ldr q0, [x14]
    str q0, [x0]
    // Keep the bytes of the string and count those that are not zero.
    ldr q1, [x11, x10]
    tbl v1.16b, {v0.16b}, v1.16b
    cmtst v2.16b, v1.16b, v1.16b
    addv b2, v2.16b
    fmov w7, s2
    add w7, w7, w10
    tst w7, #0xff
    b.ne .Njson_hash_spans_body
.Njson_hash_spans_copy_ascii:
    umaxv b1, v1.16b
    fmov w7, s1
    tbnz w7, #7, .Njson_hash_spans_body
    stur x10, [x0, #-8]
    mov x1, #0
    mov x2, x10
    b .Njson_hash_spans_copied

// Too long for the block counts of a group. Hash it alone.
.Njson_hash_spans_huge:
    stp x15, x16, [x29, #192]
    str x17, [x29, #208]
    mov x0, x8
    mov x1, x10
    mov x2, x23
    mov x3, x24
    bl .Njson_hash_chain
    add x27, x27, x2
    ldp x15, x16, [x29, #192]
    ldr x17, [x29, #208]
    adrp x11, .Njson_hash_slide
    add x11, x11, :lo12:.Njson_hash_slide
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
    ldp x6, x7, [x29, #224]
    ldp x1, x2, [x29, #160]
    mov x3, x23
    mov x4, x24
    ldr x5, [x29, #176]
    hash_restore
    mov x0, x6
    br x7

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
    mov x2, x17
    mov x3, x23
    mov x4, x24
    ldp x0, x7, [x29, #224]
    blr x7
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
// are zero whatever their lanes start from. Fill up the last group of 16.
.Njson_hash_short:
    hash_constants
    movi v0.16b, #0
.Njson_hash_short_clear:
    tst x15, #15
    b.eq .Njson_hash_short_filled
    str q0, [sp, x15, lsl #4]
    add x15, x15, #1
    b .Njson_hash_short_clear
.Njson_hash_short_filled:
    cmp x15, #64
    b.ne .Njson_hash_short_groups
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

// Up to three groups, one after the other. The 16 rows of a group stay in
// registers. Four groups take less together. x15 = places left.
.Njson_hash_short_groups:
    add x12, sp, #.Njson_hash_SIZES
    add x13, sp, #.Njson_hash_STARTS
    mov x14, sp
.Njson_hash_short_group:
    ldr q0, [x12], #16
    ldp q16, q17, [x13]
    movi v4.16b, #16
    sub v0.16b, v4.16b, v0.16b
    tbl v20.16b, {v16.16b, v17.16b}, v0.16b
    ldp q0, q1, [x14]
    ldp q2, q3, [x14, #32]
    ldp q4, q5, [x14, #64]
    ldp q6, q7, [x14, #96]
    ldp q8, q9, [x14, #128]
    ldp q10, q11, [x14, #160]
    ldp q12, q13, [x14, #192]
    ldp q14, q15, [x14, #224]
    add x14, x14, #256
    hash_transpose
    mov x5, #0
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    movi v19.16b, #0
    hash_lanes \n, 20
    hash_row
    .endr
    madd x27, x5, x24, x27
    subs x15, x15, #16
    b.ne .Njson_hash_short_group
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

// One string has a single chain, but it can still be cut. Take 64 segments.
// As h ^ byte = h + d depends on h only through its low byte, a segment that
// starts from that byte alone gives the rest by h = (h - l) * p^n + result.
// So the low byte at each cut is enough to hash the pieces side by side.
//
// Bit k of the low byte after a segment is bit k of the byte before it,
// flipped or not by the lower bits. Two runs over a segment, with bit k clear
// and set, show what it does to bits k and k + 1. An exclusive prefix XOR
// over the segments then gives both bits at every cut. Four passes find all
// eight, for any odd p.

// Replace 16 flags, one per byte, by the XOR of v28 and all flags before
// each. Leave the XOR of all in every byte of v28. v30 = 1 in every byte,
// v27 = 0. Uses v29 and v31.
.macro hash_prefix n
    pmull v29.1q, v\n\().1d, v30.1d
    pmull2 v31.1q, v\n\().2d, v30.2d
    zip1 v29.2d, v29.2d, v31.2d
    dup v31.16b, v29.b[7]
    zip1 v31.2d, v27.2d, v31.2d
    eor v29.16b, v29.16b, v28.16b
    eor v29.16b, v29.16b, v31.16b
    ext v\n\().16b, v28.16b, v29.16b, #15
    dup v28.16b, v29.b[15]
.endm

// Advance one chain by the byte at an address.
.macro hash_step lane, address:vararg
    ldrb w20, \address
    eor \lane, \lane, x20
    mul \lane, \lane, x3
.endm

.macro hash_eight
    hash_step x4, [x0]
    hash_step x5, [x0, x15]
    hash_step x6, [x0, x16]
    hash_step x7, [x0, x17]
    hash_step x8, [x14]
    hash_step x9, [x14, x15]
    hash_step x10, [x14, x16]
    hash_step x11, [x14, x17]
    mul x13, x13, x3
    add x0, x0, #1
    add x14, x14, #1
.endm

// x0 = bytes, x1 = their number, x2 = hash so far, x3 = factor. Return the
// hash in x2. Change x0, x1, x4 to x17, v0 to v7, v16 to v31 and the high
// halves of v8 to v15.
.Njson_hash_chain:
    tbz x3, #0, .Njson_hash_chain_bytes
    cmp x1, #.Njson_hash_CUT
    b.lo .Njson_hash_chain_bytes
    stp x19, x20, [sp, #-96]!
    stp x21, x22, [sp, #16]
    stp d8, d9, [sp, #32]
    stp d10, d11, [sp, #48]
    stp d12, d13, [sp, #64]
    stp d14, d15, [sp, #80]
    sub sp, sp, #1024
.Njson_hash_chain_cut:
    // x22 = bytes in a segment, at most 16. The last segment is loaded as a
    // whole vector. With 64 * x22 <= x1 - 14 it ends inside the string.
    sub x22, x1, #14
    lsr x22, x22, #6
    cmp x22, #16
    mov x8, #16
    csel x22, x22, x8, lo
    mov x8, x0
    mov x9, sp
    mov x10, #4
.Njson_hash_chain_rows:
    ldr q0, [x8]
    ldr q1, [x8, x22]
    add x8, x8, x22, lsl #1
    ldr q2, [x8]
    ldr q3, [x8, x22]
    add x8, x8, x22, lsl #1
    ldr q4, [x8]
    ldr q5, [x8, x22]
    add x8, x8, x22, lsl #1
    ldr q6, [x8]
    ldr q7, [x8, x22]
    add x8, x8, x22, lsl #1
    ldr q8, [x8]
    ldr q9, [x8, x22]
    add x8, x8, x22, lsl #1
    ldr q10, [x8]
    ldr q11, [x8, x22]
    add x8, x8, x22, lsl #1
    ldr q12, [x8]
    ldr q13, [x8, x22]
    add x8, x8, x22, lsl #1
    ldr q14, [x8]
    ldr q15, [x8, x22]
    add x8, x8, x22, lsl #1
    hash_transpose
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    str q\n, [x9, #64 * \n]
    .endr
    add x9, x9, #16
    subs x10, x10, #1
    b.ne .Njson_hash_chain_rows

    // v20 to v23 = the bits found so far at the start of each segment, v8 =
    // those after the last one, v25 = the next bit, v26 = low byte of h.
    dup v24.16b, w3
    dup v26.16b, w2
    movi v25.16b, #1
    movi v30.16b, #1
    movi v27.16b, #0
    movi v8.16b, #0
    movi v20.16b, #0
    movi v21.16b, #0
    movi v22.16b, #0
    movi v23.16b, #0
    mov x10, #4
.Njson_hash_chain_pass:
    mov v0.16b, v20.16b
    mov v1.16b, v21.16b
    mov v2.16b, v22.16b
    mov v3.16b, v23.16b
    eor v4.16b, v20.16b, v25.16b
    eor v5.16b, v21.16b, v25.16b
    eor v6.16b, v22.16b, v25.16b
    eor v7.16b, v23.16b, v25.16b
    mov x8, sp
    mov x9, x22
.Njson_hash_chain_row:
    ldp q16, q17, [x8]
    ldp q18, q19, [x8, #32]
    add x8, x8, #64
    eor v0.16b, v0.16b, v16.16b
    eor v1.16b, v1.16b, v17.16b
    eor v2.16b, v2.16b, v18.16b
    eor v3.16b, v3.16b, v19.16b
    eor v4.16b, v4.16b, v16.16b
    eor v5.16b, v5.16b, v17.16b
    eor v6.16b, v6.16b, v18.16b
    eor v7.16b, v7.16b, v19.16b
    mul v0.16b, v0.16b, v24.16b
    mul v1.16b, v1.16b, v24.16b
    mul v2.16b, v2.16b, v24.16b
    mul v3.16b, v3.16b, v24.16b
    mul v4.16b, v4.16b, v24.16b
    mul v5.16b, v5.16b, v24.16b
    mul v6.16b, v6.16b, v24.16b
    mul v7.16b, v7.16b, v24.16b
    subs x9, x9, #1
    b.ne .Njson_hash_chain_row
    and v10.16b, v0.16b, v25.16b
    and v11.16b, v1.16b, v25.16b
    and v12.16b, v2.16b, v25.16b
    and v13.16b, v3.16b, v25.16b
    and v28.16b, v26.16b, v25.16b
    hash_prefix 10
    hash_prefix 11
    hash_prefix 12
    hash_prefix 13
    orr v8.16b, v8.16b, v28.16b
    // Choose the run that started from the right bit, for the next one.
    shl v9.16b, v25.16b, #1
    cmtst v16.16b, v10.16b, v25.16b
    cmtst v17.16b, v11.16b, v25.16b
    cmtst v18.16b, v12.16b, v25.16b
    cmtst v19.16b, v13.16b, v25.16b
    bsl v16.16b, v4.16b, v0.16b
    bsl v17.16b, v5.16b, v1.16b
    bsl v18.16b, v6.16b, v2.16b
    bsl v19.16b, v7.16b, v3.16b
    and v16.16b, v16.16b, v9.16b
    and v17.16b, v17.16b, v9.16b
    and v18.16b, v18.16b, v9.16b
    and v19.16b, v19.16b, v9.16b
    orr v20.16b, v20.16b, v10.16b
    orr v21.16b, v21.16b, v11.16b
    orr v22.16b, v22.16b, v12.16b
    orr v23.16b, v23.16b, v13.16b
    and v28.16b, v26.16b, v9.16b
    hash_prefix 16
    hash_prefix 17
    hash_prefix 18
    hash_prefix 19
    orr v8.16b, v8.16b, v28.16b
    orr v20.16b, v20.16b, v16.16b
    orr v21.16b, v21.16b, v17.16b
    orr v22.16b, v22.16b, v18.16b
    orr v23.16b, v23.16b, v19.16b
    shl v25.16b, v25.16b, #2
    subs x10, x10, #1
    b.ne .Njson_hash_chain_pass

    // Follow eight chains through eight segments each, and a ninth through
    // the bytes after them. The first one starts from the whole hash. x13 =
    // p^(steps), x15 to x17 and x19 = one to four times the bytes of a chain.
    stp q20, q21, [sp]
    stp q22, q23, [sp, #32]
    mov x4, x2
    ldrb w5, [sp, #8]
    ldrb w6, [sp, #16]
    ldrb w7, [sp, #24]
    ldrb w8, [sp, #32]
    ldrb w9, [sp, #40]
    ldrb w10, [sp, #48]
    ldrb w11, [sp, #56]
    umov w12, v8.b[0]
    mov x13, #1
    lsl x15, x22, #3
    lsl x16, x22, #4
    add x17, x15, x16
    lsl x19, x22, #5
    add x14, x0, x19
    sub x1, x1, x22, lsl #6
    cmp x1, x15
    csel x2, x1, x15, lo
    sub x1, x1, x2
    add x21, x0, x15
    add x2, x0, x2
    str x2, [sp, #64]
.Njson_hash_chain_nine:
    hash_step x12, [x14, x19]
    hash_eight
    cmp x0, x2
    b.ne .Njson_hash_chain_nine
    mov x2, x13
    cmp x0, x21
    b.eq .Njson_hash_chain_join
.Njson_hash_chain_eight:
    hash_eight
    cmp x0, x21
    b.ne .Njson_hash_chain_eight
.Njson_hash_chain_join:
    ldrb w20, [sp, #8]
    sub x4, x4, x20
    madd x4, x4, x13, x5
    ldrb w20, [sp, #16]
    sub x4, x4, x20
    madd x4, x4, x13, x6
    ldrb w20, [sp, #24]
    sub x4, x4, x20
    madd x4, x4, x13, x7
    ldrb w20, [sp, #32]
    sub x4, x4, x20
    madd x4, x4, x13, x8
    ldrb w20, [sp, #40]
    sub x4, x4, x20
    madd x4, x4, x13, x9
    ldrb w20, [sp, #48]
    sub x4, x4, x20
    madd x4, x4, x13, x10
    ldrb w20, [sp, #56]
    sub x4, x4, x20
    madd x4, x4, x13, x11
    umov w20, v8.b[0]
    sub x4, x4, x20
    madd x2, x4, x2, x12
    // Go on where the ninth chain ended, 64 segments after its counterpart.
    ldr x8, [sp, #64]
    add x0, x8, x22, lsl #6
    cmp x1, #.Njson_hash_CUT
    b.hs .Njson_hash_chain_cut
    add sp, sp, #1024
    ldp x21, x22, [sp, #16]
    ldp d8, d9, [sp, #32]
    ldp d10, d11, [sp, #48]
    ldp d12, d13, [sp, #64]
    ldp d14, d15, [sp, #80]
    ldp x19, x20, [sp], #96
.Njson_hash_chain_bytes:
    cbz x1, .Njson_hash_chain_end
.Njson_hash_chain_byte:
    ldrb w4, [x0], #1
    eor x2, x2, x4
    mul x2, x2, x3
    subs x1, x1, #1
    b.ne .Njson_hash_chain_byte
.Njson_hash_chain_end:
    ret

// Leave four bits in x5 for each byte of v0 that ends a run: a quote, a
// control or a backslash. XOR with 2 maps the quote to 32 and permutes the
// controls. v4, v5 and v6 = 2, 32 and 92 in every byte.
.macro hash_special
    eor v1.16b, v0.16b, v4.16b
    cmeq v2.16b, v0.16b, v6.16b
    cmhs v1.16b, v5.16b, v1.16b
    orr v1.16b, v1.16b, v2.16b
    shrn v1.8b, v1.8h, #4
    fmov x5, d1
.endm

// x0 = text, x1 = start, x2 = hash so far, x3 = factor. Fold bytes up to the
// next quote, backslash or control and return the hash and the offset.
.Njson_portableHashRun:
    mov x4, #0
    b .Njson_hash_run

// The same with x4 = an array whose first word counts escapes. Go on after
// the eight escapes of one letter. An empty array fails in the Vela body.
.Njson_portableHashSimple:
    ldur x5, [x4, #-8]
    cbnz x5, .Njson_hash_run
    b .Njson_portableHashSimple_body

// x9 = cursor, x10 = end of the text, x11 = escapes, x12 = end of the run.
.Njson_hash_run:
    ldur x6, [x0, #-8]
    cmp x1, x6
    b.hs .Njson_hash_run_none
    add x9, x0, x1
    add x10, x0, x6
    mov x11, #0
    movi v4.16b, #2
    movi v5.16b, #32
    movi v6.16b, #92
.Njson_hash_run_next:
    sub x5, x10, x9
    cmp x5, #16
    b.lo .Njson_hash_run_tail
    ldr q0, [x9]
    hash_special
    cbz x5, .Njson_hash_run_long
    rbit x5, x5
    clz x5, x5
    add x12, x9, x5, lsr #2
    cmp x9, x12
    b.eq .Njson_hash_run_stop
.Njson_hash_run_byte:
    ldrb w5, [x9], #1
    eor x2, x2, x5
    mul x2, x2, x3
    cmp x9, x12
    b.ne .Njson_hash_run_byte
.Njson_hash_run_stop:
    cbz x4, .Njson_hash_run_end
    sub x5, x10, x9
    cmp x5, #2
    b.lo .Njson_hash_run_end
    ldrb w5, [x9]
    cmp w5, #92
    b.ne .Njson_hash_run_end
    ldrb w5, [x9, #1]
    adrp x6, .Njson_hash_escapes
    add x6, x6, :lo12:.Njson_hash_escapes
    ldrb w5, [x6, x5]
    cbz w5, .Njson_hash_run_end
    eor x2, x2, x5
    mul x2, x2, x3
    add x11, x11, #1
    add x9, x9, #2
    b .Njson_hash_run_next
.Njson_hash_run_end:
    sub x1, x9, x0
    cbz x11, .Njson_hash_run_none
    ldr x5, [x4]
    add x5, x5, x11
    str x5, [x4]
.Njson_hash_run_none:
    mov x0, x2
    ret

// The first 16 bytes at x9 go by without a stop.
.Njson_hash_run_long:
    add x12, x9, #16
.Njson_hash_run_block:
    sub x7, x10, x12
    cmp x7, #16
    b.lo .Njson_hash_run_last
    ldr q0, [x12], #16
    hash_special
    cbz x5, .Njson_hash_run_block
    sub x12, x12, #16
.Njson_hash_run_found:
    rbit x5, x5
    clz x5, x5
    add x12, x12, x5, lsr #2
.Njson_hash_run_fold:
    sub x1, x12, x9
    cmp x1, #.Njson_hash_CUT
    b.lo .Njson_hash_run_byte
    stp x0, x30, [sp, #-48]!
    stp x4, x10, [sp, #16]
    stp x11, x12, [sp, #32]
    mov x0, x9
    bl .Njson_hash_chain
    ldp x4, x10, [sp, #16]
    ldp x11, x9, [sp, #32]
    ldp x0, x30, [sp], #48
    movi v4.16b, #2
    movi v5.16b, #32
    movi v6.16b, #92
    b .Njson_hash_run_stop
.Njson_hash_run_last:
    // Load the last 16 bytes of the text and drop the 16 - x7 before x12.
    cbz x7, .Njson_hash_run_fold
    ldur q0, [x10, #-16]
    hash_special
    neg x7, x7, lsl #2
    lsr x5, x5, x7
    cbnz x5, .Njson_hash_run_found
    mov x12, x10
    b .Njson_hash_run_fold

// Fewer than 16 bytes are left in the text.
.Njson_hash_run_tail:
    cmp x9, x10
    b.eq .Njson_hash_run_stop
    ldrb w5, [x9]
    eor w6, w5, #2
    cmp w5, #92
    b.eq .Njson_hash_run_stop
    cmp w6, #32
    b.ls .Njson_hash_run_stop
    eor x2, x2, x5
    mul x2, x2, x3
    add x9, x9, #1
    b .Njson_hash_run_tail
