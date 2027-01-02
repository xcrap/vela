// JSON records of any layout, on Apple Silicon.
//
// portableMixedRows(text, start, count, fields, layout, row, out, cursor) reads
// consecutive records whose members may be missing, in any order or spaced
// in any way. row.s is faster for records that repeat one layout.
//
// Two passes share a window of the text. The first classifies 64 bytes at
// a time and lists the offset of every byte outside strings that is not
// whitespace and not part of a number or literal. In correct JSON those
// are the brackets, colons and commas. A member then takes two of them,
// whatever its value is, so the second pass knows where the next member
// starts before it has looked at this one. It checks a key and a value
// without a branch on either, because nothing predicts their order.
//
// The list also gets what the second pass would otherwise miss:
//   - a string, number or literal that does not follow a bracket, colon or
//     comma, as in "a" "b" or 1 2
//   - the backslash of each escape, and control bytes inside strings
// It finds such a byte in place of the expected one. portableScan reads
// values that are not a string, literal or number of up to seven digits.
// The Vela body of portableMixedRow reads or rejects any other record. That
// includes the last ones, because no load may pass the end of the text.
// The first pass stops 64 bytes before it, and no load of the second
// reaches further than that from a listed offset.
//
// A requested name has up to 32 bytes. A table of 64 entries holds them at
// places chosen by all of their bytes, or by their length and ends. Every
// lookup compares the length and the first and last eight bytes. A name
// over 16 bytes has others, which the end of the record compares.
//
// x19 text                       x25 offset of the last separator
// x20 next listed offset         x26 kinds of the open containers
// x21 last place with four more  x27 next output row
// x22 table of names             x28 offsets of the values, after one
// x23 its multiplier                 for members that nobody asked for
// x24 classes of a first byte    x16 bytes that continue a number
// x17 0x76 in every byte         x30 '"' and ':'
//
// An entry has 64 bytes: 0 first eight bytes of the name, 8 their mask, 16
// the last eight, 24 their mask, 32 the length, 40 where to put the offset.
//
// Frame, from x29 after the saved registers:
//   96   arguments              192  next block, 200 the last one
//   160  records left           208  in a string, 216 after a backslash,
//   168  requested names             224 in a number, 232 after a separator
//   176  last output row        240  blocks to classify at a time
//   184  result                 256  offset of this record, 264 x23
//   248  a saved offset              272  a saved place for a value
//                                   288  names over 16 bytes, one bit each
// Below it from sp: 0 table and an empty entry, 4160 offsets, 12544 values.
//
// hook user_9600_json_portableMixedRow .Njson_portableMixedRow
// hook user_9600_json_portableMixedRows .Njson_portableMixedRows

// The text that must follow the first byte of a value, with its length in
// the top byte, and a mask for it. A string or number starts with a length
// of zero. Zero has one digit. Anything else never matches.
.macro record_classes from, to
.set .Njson_record_byte, \from
.rept \to - \from
    .quad .Njson_record_byte ^ 255, 255
.set .Njson_record_byte, .Njson_record_byte + 1
.endr
.endm

// The places of the set bits of a byte, lowest first, packed into a word.
.macro record_places byte
    .set .Njson_record_word, 0
    .set .Njson_record_count, 0
.irp bit, 0, 1, 2, 3, 4, 5, 6, 7
    .set .Njson_record_word, .Njson_record_word | ((((\byte) >> \bit) & 1) * (\bit << (8 * .Njson_record_count)))
    .set .Njson_record_count, .Njson_record_count + (((\byte) >> \bit) & 1)
.endr
    .quad .Njson_record_word
.endm

.section .rodata
.p2align 6
.Njson_record_first:
    record_classes 0, 34
    .quad 0, 0
    record_classes 35, 48
    .quad 1 << 56, 0
    .rept 9
    .quad 0, 0
    .endr
    record_classes 58, 102
    .quad 0x05000065736c6166, 0xffffffffff
    record_classes 103, 110
    .quad 0x040000006c6c756e, 0xffffffff
    record_classes 111, 116
    .quad 0x0400000065757274, 0xffffffff
    record_classes 117, 256

// How far before the end of the text the last block starts at the latest. Do
// not make this less than 128. A block has 64 bytes, so every listed offset
// then lies more than 64 bytes before the end, and the second pass may load up
// to 64 bytes from it. record_blank relies on that: it passes control bytes
// and only stops behind the next listed offset, so its last load of eight
// bytes may start right there.
.set .Njson_record_TAIL, 128

// Zero for whitespace , ] } and the quote that a string starts with.
.Njson_record_inside:
    .byte 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 1, 1, 0, 1, 1
    .byte 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1
    .byte 0, 1, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1
    .fill 45, 1, 1
    .byte 0
    .fill 31, 1, 1
    .byte 0
    .fill 130, 1, 1
.p2align 5
.Njson_record_blocks:
    njson_block_table
.Njson_record_places:
.irp high, 0, 16, 32, 48, 64, 80, 96, 112, 128, 144, 160, 176, 192, 208, 224, 240
.irp low, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    record_places (\high + \low)
.endr
.endr

.text
.p2align 4

.macro record_constants
    adrp x24, .Njson_record_first
    add x24, x24, :lo12:.Njson_record_first
    add x16, x24, #4096
    njson_k76 17
    mov w30, #0x3a22
.endm

// The place for the value of the key whose quotes are at x4 and x7 - 1, to
// x15. Change x0, x1, x6 and x8 to x14.
.macro record_key
    ldur x6, [x4, #1]
    ldur x9, [x7, #-9]
    sub x10, x7, x4
    sub x10, x10, #2
    // A shift by the negated length keeps only bytes of the name, for any
    // length. Eight bytes would be all of a shorter one.
    neg x11, x10, lsl #3
    lsl x12, x6, x11
    lsr x13, x9, x11
    eor x12, x12, x13, ror #29
    mul x12, x12, x23
    lsr x12, x12, #58
    add x12, x22, x12, lsl #6
    ldp x13, x14, [x12]
    ldp x0, x1, [x12, #16]
    ldp x11, x15, [x12, #32]
    eor x6, x6, x13
    eor x9, x9, x0
    eor x10, x10, x11
    and x6, x6, x14
    and x9, x9, x1
    orr x10, x10, x6
    orr x10, x10, x9
    cmp x10, #0
    csel x15, x15, x28, eq
.endm

// Take a colon and separator from the list. Find the quotes of the key in
// front of the colon, after one space at most.
.macro record_member gap
    ldp w2, w3, [x20], #8
    add x4, x19, x25
    ldrb w5, [x4, #1]!
    cmp w5, #32
    cinc x4, x4, eq
    add x7, x19, x2
    ldrb w5, [x4]
    ldurh w8, [x7, #-1]
    sub w5, w5, #34
    eor w8, w8, w30
    orr w5, w5, w8
    cbnz w5, \gap
.endm

.macro record_after_colon
    ldrb w5, [x7, #1]!
    cmp w5, #32
    cinc x7, x7, eq
.endm

// Check the value at x7 and load the separator at x3 into w5.
.macro record_value other
    ldr x8, [x7]
    and x1, x8, #255
    add x1, x24, x1, lsl #4
    ldp x10, x11, [x1]
    // The number of digits, or eight for more.
    eor x12, x8, #0x3030303030303030
    add x13, x12, x17
    orr x13, x13, x12
    and x13, x13, #0x8080808080808080
    rbit x13, x13
    clz x13, x13
    and x13, x13, #0x78
    lsr x14, x10, #56
    eor x10, x10, x8
    cmp x14, #0
    lsl x14, x14, #3
    csel x13, x13, x14, eq
    and x10, x10, x11
    // The byte after that must end the value.
    lsr x8, x8, x13
    and x8, x8, #255
    ldrb w8, [x16, x8]
    orr x10, x10, x8
    ldrb w5, [x19, x3]
    cbnz x10, \other
.endm

// Move x\at over digits that end before the separator at x3.
.macro record_digits at
7:  ldr x12, [x\at]
    eor x12, x12, #0x3030303030303030
    add x13, x12, x17
    orr x12, x12, x13
    ands x12, x12, #0x8080808080808080
    add x13, x\at, #8
    csel x\at, x13, x\at, eq
    b.eq 7b
    rbit x12, x12
    clz x12, x12
    add x\at, x\at, x12, lsr #3
.endm

// Move x\at over whitespace. A separator always ends it. Change w5 and w6.
.macro record_space at, step
7:  ldrb w5, [x\at]
    cmp w5, #32
    b.hi 9f
    b.eq 8f
    cmp w5, #13
    ccmp w5, #10, #4, ne
    ccmp w5, #9, #4, ne
    b.ne 9f
8:  add x\at, x\at, #\step
    b 7b
9:
.endm

// The same with eight bytes at a time, for a place between two separators.
// It passes any byte up to a space. The list has those that are no
// whitespace, so the caller has to check that it passed no listed offset.
// Nothing else ends a run of such bytes, which may reach the end of the text,
// so leave the record to the body behind end, the address of a listed offset.
// Load the byte there into w5 and change x6 and x8.
.macro record_blank at, end
    mov w8, #0x5f5f
    movk w8, #0x5f5f, lsl #16
    orr x8, x8, x8, lsl #32
7:  ldr x5, [x\at]
    and x6, x5, #0x7f7f7f7f7f7f7f7f
    add x6, x6, x8
    orr x6, x6, x5
    ands x6, x6, #0x8080808080808080
    add x\at, x\at, #8
    b.ne 8f
    cmp x\at, x\end
    b.ls 7b
    b .Njson_record_odd
8:  rbit x6, x6
    clz x6, x6
    sub x\at, x\at, #8
    bic x6, x6, #7
    lsr x5, x5, x6
    add x\at, x\at, x6, lsr #3
    ubfx x5, x5, #0, #8
.endm

// This entry only gives the kernel a name for the Vela body.
.Njson_portableMixedRow:
    b .Njson_portableMixedRow_body

.p2align 4
.Njson_portableMixedRows:
    ldur x8, [x0, #-8]
    lsr x9, x8, #32
    cbnz x9, .Njson_record_body
    cmp x1, #16
    b.lo .Njson_record_body
    cmp x1, x8
    b.hs .Njson_record_body
    sub x9, x8, x1
    cmp x9, #192
    b.lo .Njson_record_body
    ldur x9, [x4, #-8]
    cmp x9, #201
    b.lo .Njson_record_body
    ldr x10, [x4, #1280]
    sub x9, x10, #1
    cmp x9, #7
    b.hi .Njson_record_body
    cmp x2, x10
    b.hi .Njson_record_body
    ldur x9, [x5, #-8]
    cmp x9, x10
    b.ne .Njson_record_body
    ldur x9, [x7, #-8]
    cmp x9, #3
    b.lo .Njson_record_body
    ldur x11, [x6, #-8]
    ldr x12, [x7]
    cmp x12, x11
    b.hi .Njson_record_body
    subs x11, x11, x10
    b.lo .Njson_record_body
    // A row starts out as zeros.
    mov x9, x10
    mov x13, #0
1:  sub x9, x9, #1
    ldr x14, [x5, x9, lsl #3]
    orr x13, x13, x14
    cbnz x9, 1b
    cbnz x13, .Njson_record_body

    stp x29, x30, [sp, #-304]!
    mov x29, sp
    stp x19, x20, [x29, #16]
    stp x21, x22, [x29, #32]
    stp x23, x24, [x29, #48]
    stp x25, x26, [x29, #64]
    stp x27, x28, [x29, #80]
    stp x0, x1, [x29, #96]
    stp x2, x3, [x29, #112]
    stp x4, x5, [x29, #128]
    stp x6, x7, [x29, #144]
    sub sp, sp, #3, lsl #12
    sub sp, sp, #336
    mov x19, x0
    mov x22, sp
    add x28, x22, #3, lsl #12
    add x28, x28, #256
    add x27, x6, x12, lsl #3
    add x11, x6, x11, lsl #3
    ldr x9, [x7, #16]
    stp x9, x10, [x29, #160]
    stp x11, xzr, [x29, #176]
    str xzr, [x29, #296]
    sub x9, x8, #.Njson_record_TAIL
    stp x1, x9, [x29, #192]

    // Mix the bytes of each name as a lookup does, into the value slots.
    add x1, x4, #1288
    add x2, x28, #8
    mov x3, x10
    mov x13, #0
1:  ldp x4, x5, [x1]
    sub x6, x4, #1
    cmp x6, #31
    b.hi .Njson_record_refuse
    // A bit for each name over 16 bytes, the first one lowest.
    cmp x6, #16
    cset x6, hs
    sub x7, x10, x3
    lsl x6, x6, x7
    orr x13, x13, x6
    neg x7, x4, lsl #3
    mov x8, #-1
    lsr x8, x8, x7
    cmp x4, #8
    csinv x8, x8, xzr, lo
    and x5, x5, x8
    add x9, x1, x4
    ldr x9, [x9]
    lsr x11, x9, x7
    csel x11, x5, x11, lo
    lsl x12, x5, x7
    eor x12, x12, x11, ror #29
    str x12, [x2], #8
    add x1, x1, #40
    subs x3, x3, #1
    b.ne 1b
    str x13, [x29, #288]

    // Find a multiplier that gives each name a place of its own. Names that
    // agree in everything that is mixed have none.
    mov x23, #0x7c15
    movk x23, #0x7f4a, lsl #16
    movk x23, #0x79b9, lsl #32
    movk x23, #0x9e37, lsl #48
    mov x13, x23
    mov x14, #64
    mov x15, #1
2:  mov x3, #0
    mov x4, #0
3:  add x5, x28, x3, lsl #3
    ldr x5, [x5, #8]
    mul x5, x5, x23
    lsr x5, x5, #58
    lsl x5, x15, x5
    tst x4, x5
    b.ne 4f
    orr x4, x4, x5
    add x3, x3, #1
    cmp x3, x10
    b.ne 3b
    b 5f
4:  mul x23, x23, x13
    subs x14, x14, #1
    b.ne 2b
    b .Njson_record_refuse

    // An empty entry has a length that no name has.
5:  movi v0.16b, #0
    mov x3, #-1
    fmov d1, x3
    mov v1.d[1], x28
    mov x3, x22
    mov x4, #64
6:  stp q0, q0, [x3]
    stp q1, q0, [x3, #32]
    add x3, x3, #64
    subs x4, x4, #1
    b.ne 6b
    stp q0, q0, [x3]
    stp q1, q0, [x3, #32]
    str x23, [x29, #264]
    ldr x1, [x29, #128]
    add x1, x1, #1288
    add x2, x28, #8
    mov x3, x10
7:  ldp x4, x5, [x1]
    neg x7, x4, lsl #3
    mov x8, #-1
    lsr x8, x8, x7
    add x9, x1, x4
    ldr x9, [x9]
    cmp x4, #8
    csinv x8, x8, xzr, lo
    csel x9, xzr, x9, lo
    csetm x11, hs
    and x5, x5, x8
    ldr x12, [x2]
    mul x12, x12, x23
    lsr x12, x12, #58
    add x12, x22, x12, lsl #6
    stp x5, x8, [x12]
    stp x9, x11, [x12, #16]
    stp x4, x2, [x12, #32]
    add x2, x2, #8
    add x1, x1, #40
    subs x3, x3, #1
    b.ne 7b
    bl .Njson_record_clear
    ldr x1, [x29, #104]
    bl .Njson_record_restart
    record_constants
    ldr x25, [x29, #104]
    ldrb w5, [x19, x25]
    cmp w5, #123
    b.ne .Njson_record_finish
    // With a shorter list the first member goes to the Vela body.
    cmp x20, x21
    add x5, x20, #4
    csel x20, x5, x20, ls

// x25 = offset of an opening brace.
.Njson_record_open:
    ldr x5, [x29, #176]
    str x25, [x29, #256]
    cmp x27, x5
    ldr x5, [x29, #160]
    b.hi .Njson_record_finish
    subs x5, x5, #1
    b.lo .Njson_record_finish
    str x5, [x29, #160]
    mov x26, #1

.p2align 4
.Njson_record_member:
    cmp x20, x21
    b.hi .Njson_record_member_refill
.Njson_record_member_ready:
    record_member .Njson_record_gap
    record_key
    record_after_colon
.Njson_record_value:
    sub x9, x7, x19
    str x9, [x15]
    record_value .Njson_record_other
.Njson_record_separator:
    mov x25, x3
    cmp w5, #44
    b.eq .Njson_record_member
    cmp w5, #125
    b.ne .Njson_record_escape

// The record ends at x3. Decode its required integers, whose syntax is
// known to be that of a number.
.Njson_record_close:
    cmp x26, #1
    b.ne .Njson_record_pop_object
    ldr x1, [x29, #288]
    cbnz x1, .Njson_record_long
.Njson_record_checked:
    add x1, x3, #1
    ldr x5, [x29, #112]
    add x6, x28, #8
    mov x7, x27
    cbz x5, .Njson_record_offsets
    njson_integer_setup 13, 14, 15
.Njson_record_integer:
    ldr x8, [x6], #8
    cbz x8, .Njson_record_odd
    add x8, x19, x8
    njson_integer 8, 9, 10, 11, 13, 14, 15, .Njson_record_more, .Njson_record_odd
.Njson_record_decoded:
    ldrb w11, [x8]
    ldrb w11, [x16, x11]
    cbnz w11, .Njson_record_odd
    str x9, [x7], #8
    subs x5, x5, #1
    b.ne .Njson_record_integer
.Njson_record_offsets:
    ldr x5, [x29, #168]
    add x5, x27, x5, lsl #3
.Njson_record_copy:
    cmp x7, x5
    b.eq .Njson_record_commit
    ldr x8, [x6], #8
    str x8, [x7], #8
    b .Njson_record_copy
.Njson_record_commit:
    mov x27, x7
    str x1, [x29, #184]
    stp xzr, xzr, [x28, #8]
    stp xzr, xzr, [x28, #24]
    stp xzr, xzr, [x28, #40]
    stp xzr, xzr, [x28, #56]

// The next record follows a comma after x1. Usually both are adjacent.
.Njson_record_next:
    ldp w2, w25, [x20], #8
    ldrb w5, [x19, x2]
    ldrb w6, [x19, x25]
    add x7, x2, #1
    sub w6, w6, #123
    cmp w5, #44
    ccmp w6, #0, #0, eq
    ccmp x1, x2, #0, eq
    ccmp x7, x25, #0, eq
    b.eq .Njson_record_open
    // The first pass lists no number, string or literal after a comma or
    // closing bracket. Only whitespace may separate the two records.
    cmp w5, #44
    ccmp w6, #0, #0, eq
    b.ne .Njson_record_finish
    add x7, x19, x1
    record_space 7, 1
    sub x7, x7, x19
    cmp x7, x2
    b.ne .Njson_record_finish
    add x7, x19, x2
    add x7, x7, #1
    record_space 7, 1
    sub x7, x7, x19
    cmp x7, x25
    b.eq .Njson_record_open

.Njson_record_finish:
    ldp x6, x7, [x29, #144]
    sub x6, x27, x6
    lsr x6, x6, #3
    str x6, [x7]
    ldr x0, [x29, #184]
    ldp x19, x20, [x29, #16]
    ldp x21, x22, [x29, #32]
    ldp x23, x24, [x29, #48]
    ldp x25, x26, [x29, #64]
    ldp x27, x28, [x29, #80]
    mov sp, x29
    ldp x29, x30, [sp], #304
    ret

// A lookup leaves out the middle of a name over 16 bytes. Compare it now,
// in front of the value that was found last.
.Njson_record_long:
    ldr x4, [x29, #128]
    add x4, x4, #1288
    add x2, x28, #8
1:  ldr x7, [x2], #8
    tbz x1, #0, 2f
    cbz x7, 2f
    add x7, x19, x7
    sub x7, x7, #1
    record_space 7, -1
    sub x7, x7, #1
    record_space 7, -1
    ldr x8, [x4]
    sub x7, x7, x8
    ldp x9, x10, [x7, #8]
    ldp x11, x12, [x4, #16]
    cmp x9, x11
    b.ne .Njson_record_odd
    // Up to 24 bytes the first and last eight cover the rest.
    cmp x8, #24
    ccmp x10, x12, #4, hi
    b.ne .Njson_record_odd
2:  add x4, x4, #40
    lsr x1, x1, #1
    cbnz x1, 1b
    b .Njson_record_checked

.Njson_record_more:
    njson_integer_more 8, 9, 10, 11, 12, 4, 13, 14, 15, .Njson_record_odd
    b .Njson_record_decoded

// Members of an object inside a record, and elements of an array. x26 holds
// the kinds of the open containers below a leading one, the innermost in
// bit 0, 1 = object. It is 1 for the record itself.
.p2align 4
.Njson_record_inner:
    cmp x20, x21
    b.hi .Njson_record_inner_refill
.Njson_record_inner_ready:
    record_member .Njson_record_gap
    record_after_colon
    record_value .Njson_record_other
    mov x25, x3
    cmp w5, #44
    b.eq .Njson_record_inner
    cmp w5, #125
    b.eq .Njson_record_pop_object
    b .Njson_record_escape

.p2align 4
.Njson_record_element:
    cmp x20, x21
    b.hi .Njson_record_element_refill
.Njson_record_element_ready:
    ldr w3, [x20], #4
    add x7, x19, x25
    record_after_colon
    record_value .Njson_record_other
.Njson_record_element_end:
    mov x25, x3
    cmp w5, #44
    b.eq .Njson_record_element
    cmp w5, #93
    b.ne .Njson_record_escape

// The container that ends at x3 is a value of the next one out.
.Njson_record_pop:
    lsr x26, x26, #1
    cmp x26, #1
    b.ne 1f
    ldr x23, [x29, #264]
    mov x22, sp
1:  cmp x20, x21
    b.hi .Njson_record_pop_refill
.Njson_record_pop_ready:
    add x1, x3, #1
    ldr w3, [x20], #4
    cmp x1, x3
    ldrb w5, [x19, x3]
    b.ne .Njson_record_apart
// Go on behind a value, at the separator x3 in w5.
.Njson_record_resume:
    cmp w5, #92
    b.eq .Njson_record_odd
    mov x25, x3
    tbz x26, #0, .Njson_record_element_end
    cmp w5, #44
    b.ne 2f
    cmp x26, #1
    b.eq .Njson_record_member
    b .Njson_record_inner
2:  cmp w5, #125
    b.eq .Njson_record_close
    b .Njson_record_escape

.Njson_record_pop_object:
    tbnz x26, #0, .Njson_record_pop
    b .Njson_record_odd

// Only whitespace may lie between x1 and the separator. The list leaves out
// the rest of a number, and a scalar after a closing bracket.
.Njson_record_apart:
    add x7, x19, x1
    record_space 7, 1
    sub x7, x7, x19
    cmp x7, x3
    ldrb w5, [x19, x3]
    b.eq .Njson_record_resume
    b .Njson_record_odd

// The same with x7 at the start of the value, if that may be a string.
.Njson_record_valued:
    cmp w5, #92
    b.eq .Njson_record_escape
    b .Njson_record_resume

// More whitespace around a key than one space before it, or no key.
.Njson_record_gap:
    add x4, x19, x25
    // Only whitespace can lie between the separator and a first quote. The
    // list has a quote that follows other bytes.
    ldr x5, [x4, #1]!
    eor x5, x5, #0x2222222222222222
    mov x6, #0x0101010101010101
    sub x6, x5, x6
    bic x6, x6, x5
    ands x6, x6, #0x8080808080808080
    b.eq .Njson_record_wide
    rbit x6, x6
    clz x6, x6
    add x4, x4, x6, lsr #3
.Njson_record_gap_key:
    add x7, x19, x2
    ldrb w5, [x7], #-1
    cmp w5, #58
    b.ne .Njson_record_keyless
    record_space 7, -1
    cmp w5, #34
    b.ne .Njson_record_odd
    add x7, x7, #1
    // No name matches in an inner object.
    record_key
    add x7, x19, x2
    record_after_colon
    sub x9, x7, x19
    str x9, [x15]
    record_value .Njson_record_other
    b .Njson_record_valued

.Njson_record_wide:
    add x7, x19, x2
    record_blank 4, 7
    cmp w5, #34
    b.eq .Njson_record_gap_key

// An object may be empty.
.Njson_record_keyless:
    add x4, x19, x25
    add x4, x4, #1
    record_space 4, 1
    add x7, x19, x2
    ldrb w6, [x19, x25]
    cmp w5, #125
    ccmp x4, x7, #0, eq
    b.ne .Njson_record_odd
    sub w6, w6, #123
    cbnz w6, .Njson_record_odd
    sub x20, x20, #4
    mov x3, x2
    mov x25, x3
    b .Njson_record_close

// The value at x7 is not a string, literal or number of at most seven
// digits, or follows more whitespace.
.Njson_record_other:
    ldrb w1, [x7]
    cmp w1, #32
    b.hi 1f
    mov x1, x7
    add x9, x19, x3
    record_blank 7, 9
    cmp x1, x7
    b.eq .Njson_record_odd
    // A listed byte in between is not whitespace, whatever its value.
    add x6, x19, x3
    cmp x7, x6
    b.hi .Njson_record_odd
    // Only the slot of a member of the record itself is in x15.
    cmp x26, #1
    csel x15, x15, x28, eq
    sub x9, x7, x19
    str x9, [x15]
    record_value .Njson_record_other
    b .Njson_record_valued
1:  orr w2, w1, #32
    cmp w2, #123
    b.eq .Njson_record_push
    cmp w1, #93
    b.eq .Njson_record_empty
// A number of any length. Every load starts before the separator.
    cmp w1, #45
    cinc x7, x7, eq
    add x1, x7, #1
    ldrb w2, [x7]
    sub w2, w2, #48
    cmp w2, #9
    b.hi .Njson_record_odd
    cbz w2, 2f
    record_digits 1
2:  ldrb w2, [x1]
    cmp w2, #46
    b.ne 3f
    add x8, x1, #1
    mov x1, x8
    record_digits 1
    cmp x1, x8
    b.eq .Njson_record_odd
    ldrb w2, [x1]
3:  orr w2, w2, #32
    cmp w2, #101
    b.ne 4f
    ldrb w2, [x1, #1]!
    sub w2, w2, #43
    tst w2, #0xfffffffd
    cinc x1, x1, eq
    mov x8, x1
    record_digits 1
    cmp x1, x8
    b.eq .Njson_record_odd
4:  ldrb w2, [x1]
    ldrb w2, [x16, x2]
    cbz w2, .Njson_record_resume
    b .Njson_record_odd

// An array with ] in place of its first element, at x3.
.Njson_record_empty:
    sub x1, x7, x19
    ldrb w6, [x19, x25]
    cmp x1, x3
    b.ne .Njson_record_odd
    cmp w6, #91
    b.ne .Njson_record_odd
    tbnz x26, #0, .Njson_record_odd
    b .Njson_record_pop

// The bracket is the listed offset x3 itself.
.Njson_record_push:
    tbnz x26, #62, .Njson_record_odd
    ubfx w1, w1, #5, #1
    orr x26, x1, x26, lsl #1
    mov x25, x3
    cbz w1, .Njson_record_element
    // Look up the keys of inner objects in the empty entry.
    add x22, sp, #1, lsl #12
    mov x23, #0
    b .Njson_record_inner

// The next listed offset x3 after the start of the value at x7 is not a
// separator. A string may have a backslash there.
.Njson_record_escape:
    cmp w5, #92
    b.ne .Njson_record_odd
    ldrb w1, [x7]
    mov x14, x7
    cmp w1, #34
    b.ne .Njson_record_odd
// The string has no other quote before the backslash, unless at x14. A
// backslash after the string would be listed as well.
.Njson_record_escape_next:
    add x9, x19, x3
    ldrb w1, [x9, #1]
    sub x9, x9, #1
    record_space 9, -1
    cmp w5, #34
    ccmp x9, x14, #4, eq
    b.ne .Njson_record_odd
    // Bits for " and / below 64, then for \ b f n r and t from there.
    mov x8, #0x800400000000
    mov x9, #0x10000000
    movk x9, #0x4044, lsl #32
    movk x9, #0x14, lsl #48
    cmp w1, #64
    csel x8, x8, x9, lo
    lsr x8, x8, x1
    sub w9, w1, #117
    cmp w1, #127
    ccmp w9, #0, #4, ls
    b.eq .Njson_record_unicode
    tbz x8, #0, .Njson_record_odd
    cmp x20, x21
    b.hi .Njson_record_escape_refill
.Njson_record_escape_ready:
    add x14, x19, x3
    add x14, x14, #1
    ldr w3, [x20], #4
    ldrb w5, [x19, x3]
    cmp w5, #92
    b.eq .Njson_record_escape_next
    b .Njson_record_resume

// Read the whole string. Then go on with the first listed offset after it.
.Njson_record_unicode:
    mov x0, x19
    sub x1, x7, x19
    mov x2, #3
    bl .Njson_portableScan
    cbz x0, .Njson_record_odd
    str x0, [x29, #248]
    record_constants
.Njson_record_skip:
    cmp x20, x21
    b.hi .Njson_record_skip_refill
.Njson_record_skip_ready:
    ldr w3, [x20], #4
    cmp x3, x0
    b.lo .Njson_record_skip
    mov x1, x0
    b .Njson_record_apart

// Get more offsets, or give up on the record if the text has no more.
.macro record_refilled ready
    bl .Njson_record_refill
    record_constants
    cmp x20, x21
    b.ls \ready
    b .Njson_record_odd
.endm
.Njson_record_member_refill:
    record_refilled .Njson_record_member_ready
.Njson_record_inner_refill:
    record_refilled .Njson_record_inner_ready
.Njson_record_element_refill:
    record_refilled .Njson_record_element_ready
.Njson_record_pop_refill:
    str x3, [x29, #248]
    bl .Njson_record_refill
    record_constants
    ldr x3, [x29, #248]
    cmp x20, x21
    b.ls .Njson_record_pop_ready
    b .Njson_record_odd
.Njson_record_escape_refill:
    stp x7, x3, [x29, #272]
    bl .Njson_record_refill
    record_constants
    ldp x7, x3, [x29, #272]
    cmp x20, x21
    b.ls .Njson_record_escape_ready
    b .Njson_record_odd
.Njson_record_skip_refill:
    bl .Njson_record_refill
    record_constants
    ldr x0, [x29, #248]
    cmp x20, x21
    b.ls .Njson_record_skip_ready
    b .Njson_record_odd

// Let the Vela body read or reject the whole record.
.Njson_record_odd:
    bl .Njson_record_clear
    ldr x23, [x29, #264]
    mov x22, sp
    ldp x6, x7, [x29, #144]
    sub x5, x27, x6
    lsr x5, x5, #3
    str x5, [x7]
    mov x0, x19
    ldr x1, [x29, #256]
    ldp x2, x3, [x29, #112]
    ldp x4, x5, [x29, #128]
    bl .Njson_portableMixedRow_body
    cbz x0, .Njson_record_finish
    str x0, [x29, #184]
    ldr x5, [x29, #168]
    add x27, x27, x5, lsl #3
    mov x1, x0
    bl .Njson_record_restart
    record_constants
    ldr x1, [x29, #184]
    cmp x20, x21
    b.ls .Njson_record_next

// Near the end of the text. Find the next record without a list.
.Njson_record_last:
    ldur x2, [x19, #-8]
    mov w3, #44
3:  cmp x1, x2
    b.hs .Njson_record_finish
    ldrb w5, [x19, x1]
    add x1, x1, #1
    cmp w5, w3
    b.eq 4f
    cmp w5, #32
    ccmp w5, #13, #4, ne
    ccmp w5, #10, #4, ne
    ccmp w5, #9, #4, ne
    b.eq 3b
    b .Njson_record_finish
4:  cmp w3, #123
    mov w3, #123
    b.ne 3b
    sub x25, x1, #1
    str x25, [x29, #256]
    ldr x5, [x29, #176]
    cmp x27, x5
    b.hi .Njson_record_finish
    ldr x5, [x29, #160]
    subs x5, x5, #1
    b.lo .Njson_record_finish
    str x5, [x29, #160]
    b .Njson_record_odd

.Njson_record_refuse:
    ldp x0, x1, [x29, #96]
    ldp x2, x3, [x29, #112]
    ldp x4, x5, [x29, #128]
    ldp x6, x7, [x29, #144]
    ldp x19, x20, [x29, #16]
    ldp x21, x22, [x29, #32]
    ldp x23, x24, [x29, #48]
    ldp x25, x26, [x29, #64]
    ldp x27, x28, [x29, #80]
    mov sp, x29
    ldp x29, x30, [sp], #304
.Njson_record_body:
    b .Njson_portableMixedRows_body

.Njson_record_clear:
    stp xzr, xzr, [x28]
    stp xzr, xzr, [x28, #16]
    stp xzr, xzr, [x28, #32]
    stp xzr, xzr, [x28, #48]
    str xzr, [x28, #64]
    ret

// Start the list again at offset x1, which lies outside any value. Few
// blocks may be needed from there.
.Njson_record_restart:
    str x1, [x29, #192]
    stp xzr, xzr, [x29, #208]
    stp xzr, xzr, [x29, #224]
    mov x2, #4
    str x2, [x29, #240]
    add x20, sp, #1, lsl #12
    add x20, x20, #64
    sub x21, x20, #16

// Classify more blocks, until the list holds four offsets or no block is
// left. Move the offsets that are left, at most three, to the front of the
// list and append to them. Change x0 to x17 and v0 to v30 except v8 to v15.
.Njson_record_refill:
    ldr q0, [x20]
    sub x3, x21, x20
    add x20, sp, #1, lsl #12
    add x20, x20, #64
    str q0, [x20]
    add x3, x3, #16
    add x3, x3, x20
    ldp x1, x2, [x29, #192]
    subs x2, x2, x1
    b.lt .Njson_record_refilled
    lsr x2, x2, #6
    add x2, x2, #1
    ldr x4, [x29, #240]
    cmp x2, x4
    csel x2, x2, x4, lo
    lsl x4, x4, #1
    mov x5, #32
    cmp x4, x5
    csel x4, x4, x5, lo
    str x4, [x29, #240]
    adrp x0, .Njson_record_blocks
    add x0, x0, :lo12:.Njson_record_blocks
    njson_block_setup x0
    add x0, x19, x1
    ldp x5, x6, [x29, #208]
    ldp x7, x8, [x29, #224]
    // The last window decides how to list this one. Bit 63 of x4 tells them
    // apart inside the loop.
    ldr x9, [x29, #296]
    adrp x10, .Njson_record_places
    add x10, x10, :lo12:.Njson_record_places
    mov x4, #0x8000000000000000
    cmp x9, #0
    csel x4, x10, x4, ne
    // It was dense if its list ends after nine offsets a block.
    add x9, x2, x2, lsl #3
    add x9, x3, x9, lsl #2
    str x9, [x29, #296]
.p2align 4
.Njson_record_block:
    njson_block_classify x0, x9, x10, x11, x12, x13
    mov x17, #0
    eor x13, x13, x5            // from an opening quote to its closing one
    and x14, x11, x13
    orr x14, x14, x6
    cbnz x14, .Njson_record_escapes
.Njson_record_escaped:
    asr x5, x13, #63
    bic x14, x10, x13           // whitespace
    orr x10, x10, x13
    orr x16, x9, x12
    bic x12, x12, x13           // bytes of numbers and literals
    orn x10, xzr, x10
    bic x10, x10, x16           // brackets, colons and commas
    extr x11, x12, x7, #63
    mov x7, x12
    bic x11, x12, x11
    and x15, x9, x13
    orr x11, x11, x15           // where a string or other scalar starts
    orr x15, x8, x10, lsl #1    // directly after a separator
    and x16, x15, x14
    adds x16, x16, x14          // or after the whitespace there
    cset x8, cs
    orr x8, x8, x10, lsr #63
    bic x16, x16, x14
    orr x16, x16, x15
    bic x11, x11, x16
    orr x10, x10, x11
    orr x10, x10, x17
    fmov d0, x10
    cnt v0.8b, v0.8b
    tbz x4, #63, .Njson_record_dense
    addv b0, v0.8b
    fmov w11, s0
    rbit x10, x10
    njson_block_pair x3, 10, 1, 9, 12, 4, 0
    njson_block_pair x3, 10, 1, 9, 12, 4, 8
    njson_block_pair x3, 10, 1, 9, 12, 4, 16
    njson_block_pair x3, 10, 1, 9, 12, 4, 24
    njson_block_pair x3, 10, 1, 9, 12, 4, 32
    njson_block_pair x3, 10, 1, 9, 12, 4, 40
    cmp w11, #12
    b.hi .Njson_record_many
.Njson_record_listed:
    add x3, x3, x11, lsl #2
    add x0, x0, #64
    add x1, x1, #64
    subs x2, x2, #1
    b.ne .Njson_record_block
.Njson_record_window:
    ldr x9, [x29, #296]
    cmp x3, x9
    cset x9, hi
    str x9, [x29, #296]
    str x1, [x29, #192]
    stp x5, x6, [x29, #208]
    stp x7, x8, [x29, #224]
    sub x21, x3, #16
    cmp x20, x21
    b.hi .Njson_record_refill
    ret
.Njson_record_refilled:
    sub x21, x3, #16
    ret

// Each byte of the mask takes the places of its bits from a table. That is
// the same work for any number of them, so nothing has to guess it.
.p2align 4
.Njson_record_dense:
    fmov x11, d0
    dup v4.4s, w1
    movi v5.4s, #8
.irp at, 0, 8, 16, 24, 32, 40, 48, 56
    ubfx x9, x10, #\at, #8
    ldr d1, [x4, x9, lsl #3]
    ubfx x12, x11, #\at, #8
    uxtl v1.8h, v1.8b
    uaddw v2.4s, v4.4s, v1.4h
    uaddw2 v3.4s, v4.4s, v1.8h
    stp q2, q3, [x3]
    add x3, x3, x12, lsl #2
    add v4.4s, v4.4s, v5.4s
.endr
    add x0, x0, #64
    add x1, x1, #64
    subs x2, x2, #1
    b.ne .Njson_record_block
    b .Njson_record_window

.Njson_record_many:
    njson_block_pair x3, 10, 1, 9, 12, 4, 48
    njson_block_pair x3, 10, 1, 9, 12, 4, 56
    njson_block_pair x3, 10, 1, 9, 12, 4, 64
    njson_block_pair x3, 10, 1, 9, 12, 4, 72
    njson_block_pair x3, 10, 1, 9, 12, 4, 80
    njson_block_pair x3, 10, 1, 9, 12, 4, 88
    cbz x10, .Njson_record_listed
    add x13, x3, #96
1:  clz x9, x10
    lsr x12, x4, x9
    add w9, w1, w9
    str w9, [x13], #4
    bics x10, x10, x12
    b.ne 1b
    b .Njson_record_listed

// The block holds a backslash or control byte in a string, or its first
// byte is escaped. A subtraction carries through each run of backslashes.
// Every other byte of a run starts an escape, and so the byte after an odd
// run is escaped. Take escaped quotes out of the strings.
.Njson_record_escapes:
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
    bic x13, x14, x6
    mov x15, #0xaaaaaaaaaaaaaaaa
    orr x16, x15, x13, lsl #1
    sub x16, x16, x13
    eor x16, x16, x15
    orr x15, x14, x6
    eor x15, x15, x16           // escaped bytes
    and x14, x14, x16           // starts of escapes
    lsr x6, x14, #63
    bic x9, x9, x15
    fmov d17, x9
    pmull v17.1q, v17.1d, v29.1d
    fmov x13, d17
    eor x13, x13, x5
    orr x17, x14, x11
    and x17, x17, x13
    b .Njson_record_escaped
