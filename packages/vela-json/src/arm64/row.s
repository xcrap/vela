// Consecutive JSON records with one repeated layout, on Apple Silicon.
//
// portableRepeats(doc, data, start, count, plan, row, out, cursor) reads
// records that repeat the exact bytes between their values. The entry
// decodes the plan of portableLayout into a table on the stack. Each
// member then takes one vector comparison for the bytes before its value,
// and a scan for the end of the value. Only that end feeds the next
// member, so the scan uses general registers. Everything else about a
// member is checked beside that path.
//
// The kernel reads unsigned integers, other numbers, strings, true, false
// and null, and calls the Vela body of portableScan for an array or object.
// It gives a record with anything else, or one that differs, to the Vela
// body of portableRepeat. Arguments and plans that portableLayout
// and portableRecords never produce go to the body of portableRepeats.
//
// Memory: a member starts at most at the limit in x21, 128 bytes before
// the end of the document. The widest fixed access from there ends after
// 24 (prefix) + 1 (quote) + 24 (learned minimum) + 32 (two vectors) bytes.
// Scans of unknown length check the end of the document themselves. Every
// destination is checked against the length of row while decoding.
//
// x0  next byte              x19 document            x25 next output row
// x1  table entry            x20 its end             x26 end of out
// x9  start of the record    x21 last member start   x27 words in a row
// x10 end of the last one    x22 count               x28 cursor
// x11 to x17 constants       x23 plan                x29 frame
// v7  differing bytes        x24 row                 x2 to x8 scratch
//
// A table entry has 128 bytes. 0 prefix, 16 mask of its width, 32 and 48
// the same for bytes 16 to 31, 64 width, 72 marks: 1 for a required
// integer, 2 for a stored offset and 4 for a prefix over 16 bytes, 80 a
// length that its strings usually reach, 88 the size of the last value or
// 0 if that varies, 96 how often the usual length failed, 104 where the
// size last changed, 112 address for the value.
//
// hook user_9600_json_portableRepeat .Njson_portableRepeat
// hook user_9600_json_portableRepeats .Njson_portableRepeats
// hook user_9600_json_portableScan .Njson_portableScan
.section .rodata
.p2align 5
.Njson_row_keep:
    .quad -1, -1, -1, -1, 0, 0, 0, 0
// "true" and "false" follow at .Njson_row_keep + 64.
    .quad 0x65757274, 0x65736c6166
.text

// x11 = .Njson_row_keep + 32, so x11 - n starts a mask of n bytes.
.macro row_constants
    adrp x11, .Njson_row_keep
    add x11, x11, :lo12:.Njson_row_keep
    add x11, x11, #32
    mov x12, #0x0101010101010101
    njson_integer_setup 13, 14, 15
    njson_k76 17
    ldr x16, [x29, #112]
    movi v16.16b, #2
    movi v17.16b, #33
    movi v18.16b, #92
.endm

// Mark every quote, backslash and control byte of v\s in v\d. Changes v\s.
.macro row_special d, s
    eor v\d\().16b, v\s\().16b, v16.16b
    cmeq v\s\().16b, v\s\().16b, v18.16b
    cmhi v\d\().16b, v17.16b, v\d\().16b
    orr v\d\().16b, v\d\().16b, v\s\().16b
.endm

.macro row_next
    add x1, x1, #128
    cmp x1, x16
    b.ne .Njson_row_member
    b .Njson_row_close
.endm

// x0 = first byte after the value at x4, x2 = size of the last one. If it
// repeats, go on from a sum that does not depend on this scan. The
// processor then reads the following members without waiting for it.
.macro row_ahead
    add x3, x4, x2
    cmp x0, x3
    b.ne .Njson_row_varies
    mov x0, x3
    row_next
.endm

// Move x0 over whitespace. Changes w2.
.macro row_space
8:
    cmp x0, x20
    b.hs 9f
    ldrb w2, [x0]
    cmp w2, #32
    b.hi 9f
    b.eq 7f
    cmp w2, #13
    ccmp w2, #10, #4, ne
    ccmp w2, #9, #4, ne
    b.ne 9f
7:
    add x0, x0, #1
    b 8b
9:
.endm

// These entries only give the kernel names for the Vela bodies.
.Njson_portableRepeat:
    b .Njson_portableRepeat_body
.Njson_portableScan:
    b .Njson_portableScan_body

.p2align 4
.Njson_portableRepeats:
    ldur x8, [x0, #-8]
    cmp x1, x0
    b.ne .Njson_row_body
    cmp x8, #192
    b.lo .Njson_row_body
    cmp x2, x8
    b.hs .Njson_row_body
    ldur x9, [x7, #-8]
    cbz x9, .Njson_row_body
    ldr x9, [x7]
    ldur x10, [x6, #-8]
    cmp x9, x10
    b.hi .Njson_row_body
    ldur x10, [x5, #-8]
    cbz x10, .Njson_row_body
    ldr x9, [x4]
    cbz x9, .Njson_row_body
    stp x29, x30, [sp, #-144]!
    mov x29, sp
    sub sp, sp, #4096

    // Decode the plan. x8 = next word, x9 = words left, x10 = entry, x11 =
    // entries left, x17 = .Njson_row_keep + 32. x0 to x7 keep the arguments.
    // Collect the prefix at entry + 96.
    ldr x8, [x4, #16]
    mov x10, sp
    mov x11, #32
    adrp x17, .Njson_row_keep
    add x17, x17, :lo12:.Njson_row_keep
    add x17, x17, #32
.Njson_row_decode:
    cbz x11, .Njson_row_refuse
    sub x11, x11, #1
    ldr x12, [x8], #8
    sub x9, x9, #1
    and x13, x12, #255
    sub x14, x13, #1
    cmp x14, #23
    b.hi .Njson_row_refuse
    stp xzr, xzr, [x10, #96]
    stp xzr, xzr, [x10, #112]
    cmp x13, #6
    b.hi .Njson_row_decode_word
    // Up to six bytes sit at the top of the descriptor. No record matches
    // a plan with other bits below them.
    and x15, x12, #0xffffffffffff0000
    neg x14, x13, lsl #3
    lsr x16, x15, x14
    str x16, [x10, #96]
    lsl x16, x16, x14
    cmp x16, x15
    b.ne .Njson_row_refuse
    b .Njson_row_decode_column
.Njson_row_decode_word:
    cbz x9, .Njson_row_refuse
    ldr x15, [x8], #8
    sub x9, x9, #1
    cmp x13, #7
    b.ne .Njson_row_decode_wide
    lsr x16, x15, #8
    str x16, [x10, #96]
    tst x15, #255
    b.ne .Njson_row_refuse
    b .Njson_row_decode_column
.Njson_row_decode_wide:
    str x15, [x10, #96]
    cmp x13, #8
    b.eq .Njson_row_decode_column
    // The last word, then the middle one. They may overlap the first. No
    // record matches a plan where the words disagree.
    cbz x9, .Njson_row_refuse
    ldr x12, [x8], #8
    sub x9, x9, #1
    add x14, x10, x13
    cmp x13, #16
    b.ls .Njson_row_decode_last
    cbz x9, .Njson_row_refuse
    ldr x16, [x8], #8
    sub x9, x9, #1
    str x16, [x10, #104]
    str x12, [x14, #88]
    ldr x12, [x10, #104]
    cmp x12, x16
    b.ne .Njson_row_refuse
    b .Njson_row_decode_reload
.Njson_row_decode_last:
    str x12, [x14, #88]
    ldr x12, [x10, #96]
    cmp x12, x15
    b.ne .Njson_row_refuse
.Njson_row_decode_reload:
    // The descriptor again. It lies two or three words back.
    sub x14, x8, #24
    cmp x13, #16
    b.ls .Njson_row_decode_near
    sub x14, x14, #8
.Njson_row_decode_near:
    ldr x12, [x14]
.Njson_row_decode_column:
    ldp q0, q2, [x10, #96]
    sub x14, x17, x13
    ldp q1, q3, [x14]
    stp q0, q1, [x10]
    stp q2, q3, [x10, #32]
    // Column 0 is ignored and wraps above every index. The Vela body
    // stops the program if a required column lies outside the row.
    ubfx x12, x12, #8, #8
    sub x12, x12, #1
    cmp x12, x3
    cset x14, lo
    ldur x15, [x5, #-8]
    cmp x12, x15
    b.hs .Njson_row_decode_outside
    eor x15, x14, #1
    orr x14, x14, x15, lsl #1
    b .Njson_row_decode_store
.Njson_row_decode_outside:
    cbnz x14, .Njson_row_refuse
.Njson_row_decode_store:
    add x16, x5, x12, lsl #3
    cmp x13, #16
    cset x15, hi
    orr x14, x14, x15, lsl #2
    stp x13, x14, [x10, #64]
    mov x15, #1
    stp xzr, x15, [x10, #80]
    stp xzr, xzr, [x10, #96]
    str x16, [x10, #112]
    add x10, x10, #128
    cbnz x9, .Njson_row_decode

    stp x19, x20, [x29, #16]
    stp x21, x22, [x29, #32]
    stp x23, x24, [x29, #48]
    stp x25, x26, [x29, #64]
    stp x27, x28, [x29, #80]
    str x6, [x29, #96]
    str x10, [x29, #112]
    mov x19, x0
    ldur x20, [x0, #-8]
    add x20, x0, x20
    sub x21, x20, #128
    mov x22, x3
    mov x23, x4
    mov x24, x5
    ldr x25, [x7]
    add x25, x6, x25, lsl #3
    ldur x26, [x6, #-8]
    add x26, x6, x26, lsl #3
    ldur x27, [x5, #-8]
    mov x28, x7
    mov x10, #0
    add x0, x0, x2
    row_constants

.p2align 4
.Njson_row_record:
    sub x2, x26, x25
    cmp x27, x2, lsr #3
    b.hi .Njson_row_finish
    mov x9, x0
    mov x1, sp
    movi v7.16b, #0
.Njson_row_member:
    cmp x0, x21
    b.hi .Njson_row_slow
    ldr q0, [x0]
    ldp q1, q2, [x1]
    ldp x2, x8, [x1, #64]
    and v0.16b, v0.16b, v2.16b
    eor v0.16b, v0.16b, v1.16b
    orr v7.16b, v7.16b, v0.16b
    add x4, x0, x2
    ldrb w5, [x4]
    cbnz x8, .Njson_row_marked
.Njson_row_plain:
    ldp x6, x2, [x1, #80]
    cmp w5, #34
    b.ne .Njson_row_scalar
    // Look for the closing quote only from the usual length on. Then
    // check the bytes before it beside the path to the next member.
    cmp x6, #8
    b.hi .Njson_row_far
    add x3, x4, x6
    ldur x5, [x3, #1]
    eor x5, x5, #0x2222222222222222
    sub x7, x5, x12
    bic x7, x7, x5
    ands x7, x7, #0x8080808080808080
    b.eq .Njson_row_rescan
    rbit x7, x7
    clz x7, x7
    add x0, x3, x7, lsr #3
    ldur q0, [x4, #1]
    row_special 1, 0
    sub x7, x0, x4
    add x0, x0, #2
    sub x7, x11, x7
    ldr q2, [x7]
    and v1.16b, v1.16b, v2.16b
    shrn v1.8b, v1.8h, #4
    fmov x7, d1
    cbnz x7, .Njson_row_rescan
    row_ahead

.p2align 4
.Njson_row_marked:
    tbz x8, #2, .Njson_row_narrow
    ldr q0, [x0, #16]
    ldp q1, q2, [x1, #32]
    and v0.16b, v0.16b, v2.16b
    eor v0.16b, v0.16b, v1.16b
    orr v7.16b, v7.16b, v0.16b
.Njson_row_narrow:
    ldr x3, [x1, #112]
    tbnz x8, #0, .Njson_row_required
    tbz x8, #1, .Njson_row_plain
    sub x6, x4, x19
    str x6, [x3]
    b .Njson_row_plain
.Njson_row_required:
    // The next prefix rejects a fraction.
    sub w6, w5, #48
    cmp w6, #9
    b.hi .Njson_row_slow
    mov x0, x4
    njson_integer 0, 5, 6, 7, 13, 14, 15, .Njson_row_more, .Njson_row_slow
.Njson_row_store:
    ldr x2, [x1, #88]
    str x5, [x3]
    row_ahead

.p2align 4
.Njson_row_scalar:
    sub w3, w5, #48
    cmp w3, #9
    b.hi .Njson_row_literal
    // A number whose value is not needed.
    ldr x5, [x4]
    eor x5, x5, #0x3030303030303030
    ands x7, x5, #0xf0f0f0f0f0f0f0f0
    b.eq .Njson_row_number
    rbit x7, x7
    clz x7, x7
    lsr x6, x7, #3
    add x0, x4, x6
    and x7, x5, #0xff
    cmp x6, #1
    ccmp x7, #0, #0, ne
    neg x7, x6, lsl #3
    lsl x5, x5, x7
    add x5, x5, x13
    and x5, x5, #0xf0f0f0f0f0f0f0f0
    ccmp x5, #0, #0, ne
    b.ne .Njson_row_slow
    ldrb w5, [x0]
    njson_integer_stop 5, 6, .Njson_row_number
    row_ahead

.Njson_row_literal:
    // Select between true and false without a branch.
    ldp x6, x7, [x11, #32]
    ldr x8, [x4]
    cmp w5, #102
    csel x6, x7, x6, eq
    cset x7, eq
    add x0, x4, x7
    add x0, x0, #4
    eor x6, x6, x8
    mov w8, #32
    sub w8, w8, w7, lsl #3
    lsl x6, x6, x8
    cbnz x6, .Njson_row_rare
    row_ahead

.Njson_row_close:
    cmp x0, x20
    b.hs .Njson_row_slow
    ldrb w2, [x0]
    cmp w2, #125
    b.ne .Njson_row_spaces
.Njson_row_closed:
    umaxv b0, v7.16b
    fmov w2, s0
    cbnz w2, .Njson_row_slow
    add x0, x0, #1
.Njson_row_commit:
    mov x10, x0
    mov x2, x24
    subs x3, x27, #2
    b.lo .Njson_row_odd
.Njson_row_copy:
    ldp x4, x5, [x2], #16
    stp x4, x5, [x25], #16
    subs x3, x3, #2
    b.hs .Njson_row_copy
.Njson_row_odd:
    tbz x3, #0, .Njson_row_copied
    ldr x4, [x2]
    str x4, [x25], #8
.Njson_row_copied:
    sub x2, x20, x0
    cmp x2, #2
    b.lo .Njson_row_finish
    ldrh w3, [x0]
    mov w4, #0x7b2c
    cmp w3, w4
    b.ne .Njson_row_separator
    add x0, x0, #1
    b .Njson_row_record

// The rest is out of line, in order of expected use.
.Njson_row_varies:
    // Ignore sizes that change twice within 2 KB.
    cbz x2, .Njson_row_varied
    ldr x3, [x1, #104]
    str x0, [x1, #104]
    sub x3, x0, x3
    sub x5, x0, x4
    cmp x3, #2048
    csel x5, xzr, x5, lo
    str x5, [x1, #88]
.Njson_row_varied:
    row_next

.Njson_row_more:
    njson_integer_more 0, 5, 6, 7, 8, 2, 13, 14, 15, .Njson_row_slow
    b .Njson_row_store

.p2align 4
.Njson_row_far:
    // Usually 9 to 31 bytes.
    cmp x6, #24
    b.hi .Njson_row_rescan
    add x3, x4, x6
    ldur x5, [x3, #1]
    eor x5, x5, #0x2222222222222222
    sub x7, x5, x12
    bic x7, x7, x5
    ands x7, x7, #0x8080808080808080
    b.eq .Njson_row_rescan
    rbit x7, x7
    clz x7, x7
    add x0, x3, x7, lsr #3
    ldur q0, [x4, #1]
    ldur q2, [x4, #17]
    row_special 1, 0
    row_special 3, 2
    sub x7, x0, x4
    add x0, x0, #2
    sub x7, x11, x7
    ldp q4, q5, [x7]
    and v1.16b, v1.16b, v4.16b
    and v3.16b, v3.16b, v5.16b
    orr v1.16b, v1.16b, v3.16b
    shrn v1.8b, v1.8h, #4
    fmov x7, d1
    cbnz x7, .Njson_row_rescan
    row_ahead

// Scan a string from its opening quote at x4. x6 = the length tried before,
// more than 24 if this member no longer learns one.
.p2align 4
.Njson_row_rescan:
    add x0, x4, #1
.Njson_row_scan:
    sub x5, x20, x0
    cmp x5, #16
    b.lo .Njson_row_slow
    ldr q0, [x0]
    row_special 1, 0
    shrn v1.8b, v1.8h, #4
    fmov x5, d1
    cbnz x5, .Njson_row_special
    add x0, x0, #16
    b .Njson_row_scan
.Njson_row_special:
    rbit x5, x5
    clz x5, x5
    add x0, x0, x5, lsr #2
    ldrb w5, [x0]
    cmp w5, #34
    b.ne .Njson_row_escape
    sub x5, x0, x4
    sub x5, x5, #1
    add x0, x0, #1
    cmp x6, #24
    b.hi .Njson_row_scanned
    // Aim the eight-byte window at this length. Give up after 32 misses,
    // for lengths that vary more than the window.
    ldr x7, [x1, #96]
    add x7, x7, #1
    str x7, [x1, #96]
    subs x8, x5, #7
    csel x8, xzr, x8, lo
    cmp x5, x6
    csel x8, x5, x8, lo
    mov x6, #24
    cmp x8, x6
    csel x8, x6, x8, hi
    cmp x7, #32
    mov x6, #255
    csel x8, x6, x8, hs
    str x8, [x1, #80]
.Njson_row_scanned:
    row_next

.Njson_row_escape:
    // Checked escapes other than surrogates, which the Vela body reads.
    cmp w5, #92
    b.ne .Njson_row_slow
    sub x5, x20, x0
    cmp x5, #6
    b.lo .Njson_row_slow
    mov x6, #255
    ldrb w5, [x0, #1]
    cmp w5, #117
    b.eq .Njson_row_unicode
    // Bits for " and / below 64, then for \ b f n r and t from there.
    cmp w5, #127
    b.hi .Njson_row_slow
    mov x7, #0x400000000
    movk x7, #0x8004, lsl #32
    mov x8, #0x10000000
    movk x8, #0x4044, lsl #32
    movk x8, #0x14, lsl #48
    cmp w5, #64
    csel x7, x7, x8, lo
    lsr x7, x7, x5
    tbz x7, #0, .Njson_row_slow
    add x0, x0, #2
    b .Njson_row_scan
.Njson_row_unicode:
    add x0, x0, #2
    mov w7, #0
    mov w8, #4
.Njson_row_hex:
    ldrb w5, [x0], #1
    sub w2, w5, #48
    cmp w2, #9
    b.ls .Njson_row_nibble
    orr w5, w5, #32
    sub w2, w5, #97
    cmp w2, #5
    b.hi .Njson_row_slow
    add w2, w2, #10
.Njson_row_nibble:
    orr w7, w2, w7, lsl #4
    subs w8, w8, #1
    b.ne .Njson_row_hex
    cbz w7, .Njson_row_slow
    lsr w7, w7, #11
    cmp w7, #27
    b.eq .Njson_row_slow
    b .Njson_row_scan

.Njson_row_rare:
    ldr w6, [x4]
    mov w7, #0x756e
    movk w7, #0x6c6c, lsl #16
    add x0, x4, #4
    cmp w6, w7
    b.ne .Njson_row_negative
    row_next
.Njson_row_negative:
    cmp w5, #45
    b.ne .Njson_row_nested
    add x4, x4, #1

// A whole JSON number from its first digit at x4, of any length.
.Njson_row_number:
    ldrb w5, [x4]
    sub w5, w5, #48
    cmp w5, #9
    b.hi .Njson_row_slow
    add x0, x4, #1
    cbz w5, .Njson_row_point
    njson_digit_run 0, 20, 5, 6, 17
.Njson_row_point:
    cmp x0, x20
    b.hs .Njson_row_slow
    ldrb w5, [x0]
    cmp w5, #46
    b.ne .Njson_row_exponent
    add x0, x0, #1
    mov x8, x0
    njson_digit_run 0, 20, 5, 6, 17
    cmp x0, x8
    b.eq .Njson_row_slow
    cmp x0, x20
    b.hs .Njson_row_slow
    ldrb w5, [x0]
.Njson_row_exponent:
    orr w5, w5, #32
    cmp w5, #101
    b.ne .Njson_row_numbered
    add x0, x0, #1
    cmp x0, x20
    b.hs .Njson_row_slow
    ldrb w5, [x0]
    sub w5, w5, #43
    tst w5, #0xfffffffd
    cinc x0, x0, eq
    mov x8, x0
    njson_digit_run 0, 20, 5, 6, 17
    cmp x0, x8
    b.eq .Njson_row_slow
.Njson_row_numbered:
    row_next

// An array or object. Check the prefixes up to here first. Otherwise a
// record that differs could lead to a long value that is not its own, and
// every attempt would read that again.
.Njson_row_nested:
    orr w6, w5, #32
    cmp w6, #123
    b.ne .Njson_row_slow
    umaxv b0, v7.16b
    fmov w2, s0
    cbnz w2, .Njson_row_slow
    str x10, [x29, #104]
    stp x1, x9, [x29, #120]
    mov x0, x19
    sub x1, x4, x19
    mov x2, #3
    bl .Njson_portableScan_body
    ldr x10, [x29, #104]
    ldp x1, x9, [x29, #120]
    row_constants
    movi v7.16b, #0
    cbz x0, .Njson_row_slow
    add x0, x19, x0
    row_next

.Njson_row_spaces:
    row_space
    cmp x0, x20
    b.hs .Njson_row_slow
    ldrb w2, [x0]
    cmp w2, #125
    b.eq .Njson_row_closed

// Let the Vela body read or reject this record.
.Njson_row_slow:
    str x10, [x29, #104]
    mov x0, x19
    mov x1, x19
    sub x2, x9, x19
    mov x3, x22
    mov x4, x23
    mov x5, x24
    bl .Njson_portableRepeat_body
    ldr x10, [x29, #104]
    row_constants
    cbz x0, .Njson_row_differs
    add x0, x19, x0
    b .Njson_row_commit
.Njson_row_differs:
    mov x2, x24
    mov x3, x27
.Njson_row_clear:
    str xzr, [x2], #8
    subs x3, x3, #1
    b.ne .Njson_row_clear
    b .Njson_row_finish

.Njson_row_separator:
    row_space
    cmp x0, x20
    b.hs .Njson_row_finish
    ldrb w2, [x0]
    cmp w2, #44
    b.ne .Njson_row_finish
    add x0, x0, #1
    row_space
    cmp x0, x20
    b.hs .Njson_row_finish
    ldrb w2, [x0]
    cmp w2, #123
    b.eq .Njson_row_record

// Publish the complete rows. x10 is zero if there are none.
.Njson_row_finish:
    ldr x6, [x29, #96]
    sub x2, x25, x6
    lsr x2, x2, #3
    str x2, [x28]
    cmp x10, #0
    sub x0, x10, x19
    csel x0, x0, xzr, ne
    ldp x19, x20, [x29, #16]
    ldp x21, x22, [x29, #32]
    ldp x23, x24, [x29, #48]
    ldp x25, x26, [x29, #64]
    ldp x27, x28, [x29, #80]
    mov sp, x29
    ldp x29, x30, [sp], #144
    ret

.Njson_row_refuse:
    mov sp, x29
    ldp x29, x30, [sp], #144
.Njson_row_body:
    b .Njson_portableRepeats_body
