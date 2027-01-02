// Validation of one array or object on Apple Silicon, for json.scan,
// json.get, json.at, json.index and everything else that steps over a value.
//
// x0 = string with its length at [x0, #-8], x1 = start, x2 = containers
// around the value. Return the offset after the value, or 0 if it is
// malformed or nested too deeply. Any bytes may follow the value.
//
// Two passes alternate. The first classifies 64 bytes at a time and writes
// the offset of every token that the second needs. The second has one piece
// of code for each position of the grammar. It knows where a token starts
// before looking at the one in front of it.
//
// How long the value is shows only at its end, and most are short. So the
// first window is one block, and each window is twice as long as the last,
// up to 2 KB. Most of the offsets beyond the value are never computed.
//
// Strings and numbers go straight to their own functions. An array or object
// whose brackets close within 64 bytes is walked directly, without an index.
// That needs 256 bytes of text behind its start. Closer to the end, flat
// values of at most 16 bytes go to the body, as do literals, texts below 64
// bytes and texts above 4 GB. All else is decided here. In particular a
// malformed value is rejected once, not again for each container around it.
// Every load stays inside the text.
//
// Registers of the walker:
//   x0  text                 x19 next token offset
//   x10 cursor or token      x20 no check needed before this offset
//   x11 byte at x10          x21, x22 container kinds, innermost in bit 0,
//   x12 to x17 scratch           1 for an object
//   v0 to v3 scratch         x23 open containers, x25 how many may be
//   v20 to v22 constants     x24 length of the text
// The refill uses x26 for the bytes classified so far, x27 for the blocks of
// the next window and x28 for the end of the offsets.
//
// Frame:
//   0   saved x10, x30       16  return address of the escape reader
//   24  start                32  carries x6, x7, x8
//   64  token masks of 32 blocks
//   320 offsets: 8 left over, 2048 of a full window and 8 past the end
//
// hook user_9600_json_portableScan .Njson_portableScan

// The places of the set bits of a byte, packed into a word.
.macro value_places byte
    .set .Njson_value_word, 0
    .set .Njson_value_count, 0
.irp bit, 0, 1, 2, 3, 4, 5, 6, 7
    .set .Njson_value_word, .Njson_value_word | ((((\byte) >> \bit) & 1) * (\bit << (8 * .Njson_value_count)))
    .set .Njson_value_count, .Njson_value_count + (((\byte) >> \bit) & 1)
.endr
    .quad .Njson_value_word
.endm

.section .rodata
.p2align 4
.Njson_value_classes:
    njson_block_table
.Njson_value_weights:
    .byte 1, 2, 4, 8, 16, 32, 64, 128, 1, 2, 4, 8, 16, 32, 64, 128
// Eight bytes for each byte of a token mask: the places of its set bits,
// lowest first. Expand one row by pushing zeros for the clear bits behind.
.Njson_value_places:
.irp high, 0, 16, 32, 48, 64, 80, 96, 112, 128, 144, 160, 176, 192, 208, 224, 240
.irp low, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    value_places (\high + \low)
.endr
.endr

.text
.p2align 4

// The next offset in x\pos and its byte in w\byte.
.macro value_take pos, byte
    ldr w\pos, [x19], #4
    ldrb w\byte, [x0, x\pos]
.endm

// Continue with at least one token left and eight readable offsets. No path
// takes more before its next check. Offsets past the last token repeat the
// start of the value. It holds an opening bracket, which never closes
// anything, so no text is accepted because of them.
.macro value_ready name
    cmp x19, x20
    b.hs .Njson_value_\name\()_refill
.Njson_value_\name\()_ready:
.endm

.macro value_ready_rest name
.Njson_value_\name\()_refill:
    bl .Njson_value_refill
    b .Njson_value_\name\()_ready
.endm

// The byte at x10, directly after a value or key, in w11.
.macro value_next
    cmp x10, x24
    b.hs .Njson_value_bad
    ldrb w11, [x0, x10]
.endm

// Branch to bad unless w11 is JSON whitespace. Change x12.
.macro value_space
    cmp w11, #32
    b.hi .Njson_value_bad
    mov x12, #0x2600
    movk x12, #1, lsl #32
    lsr x12, x12, x11
    tbz x12, #0, .Njson_value_bad
.endm

// The closing quote of the string whose opening quote was taken. Leave x10
// after it.
.macro value_string name
    ldr w12, [x19], #4
    ldrb w14, [x0, x12]
    cmp w14, #34
    b.ne .Njson_value_\name\()_escaped
.Njson_value_\name\()_string:
    add x10, x12, #1
.endm

.macro value_string_rest name
.Njson_value_\name\()_escaped:
    bl .Njson_value_escapes
    b .Njson_value_\name\()_string
.endm

// A number at x10 whose first byte w11 is a digit or a sign. Leave x10 after
// it and the byte there in w11. Look at 32 bytes after any sign. What this
// does not accept goes to the exact reader.
.macro value_number name
    add x12, x10, #33
    cmp x12, x24
    b.hi .Njson_value_\name\()_exact
    cmp w11, #45
    cinc x13, x10, eq
    add x17, x0, x13
    ldp q0, q1, [x17]
    sub v0.16b, v0.16b, v20.16b
    sub v1.16b, v1.16b, v20.16b
    cmhi v2.16b, v0.16b, v21.16b
    cmhi v3.16b, v1.16b, v21.16b
    and v2.16b, v2.16b, v22.16b
    and v3.16b, v3.16b, v22.16b
    addp v2.16b, v2.16b, v3.16b
    addp v2.16b, v2.16b, v2.16b
    addp v2.16b, v2.16b, v2.16b
    fmov w12, s2
    rbit w12, w12
    clz w14, w12
    // One digit after a zero, otherwise 1 to 31.
    ldrb w15, [x17]
    mov w16, #30
    cmp w15, #48
    csel w16, wzr, w16, eq
    sub w15, w14, #1
    cmp w15, w16
    b.hi .Njson_value_\name\()_exact
    ldrb w11, [x17, x14]
    cmp w11, #46
    b.eq .Njson_value_\name\()_fraction
.Njson_value_\name\()_integer:
    add x10, x13, x14
.endm

.macro value_number_rest name
.Njson_value_\name\()_fraction:
    lsl w12, w12, w14
    lsl w12, w12, #1
    cbz w12, .Njson_value_\name\()_exact
    clz w15, w12
    cbz w15, .Njson_value_\name\()_exact
    add w14, w14, w15
    add w14, w14, #1
    ldrb w11, [x17, x14]
    b .Njson_value_\name\()_integer
// An 'e' at x10 directly after a value. The last offset taken is where the
// value starts, or ends if it is a string. Take a number back.
.Njson_value_\name\()_exponent:
    ldur w10, [x19, #-4]
    ldrb w11, [x0, x10]
    sub w12, w11, #45
    cmp w12, #12
    b.hi .Njson_value_bad
.Njson_value_\name\()_exact:
    bl .Njson_value_exact
    value_next
    orr w12, w11, #32
    cmp w12, #101
    b.eq .Njson_value_bad
    b .Njson_value_after_\name
.endm

// true, false or null at x10. A bracket still has to follow, so a valid text
// has five bytes here. Do not branch on which word it is.
.macro value_literal name
    add x13, x10, #5
    cmp x13, x24
    b.hi .Njson_value_bad
    add x13, x0, x10
    ldr w12, [x13]
    ldrb w13, [x13, #4]
    ldr w14, .Njson_value_null
    ldr w15, .Njson_value_true
    ldr w16, .Njson_value_fals
    sub w13, w13, #101
    cmp w12, w16
    ccmp w13, #0, #0, eq
    cset x17, eq
    ccmp w12, w14, #4, ne
    ccmp w12, w15, #4, ne
    b.ne .Njson_value_bad
    add x10, x10, #4
    add x10, x10, x17
    b .Njson_value_\name\()_end
.endm

// Any value whose first byte w11 is at x10, then the separator after it.
.macro value_any name, close, next
    cmp w11, #34
    b.ne 1f
    value_string \name
.Njson_value_\name\()_end:
    value_next
.Njson_value_after_\name:
    cmp w11, #44
    b.ne .Njson_value_\name\()_gap
    add x10, x10, #1
    b \next
1:  sub w12, w11, #45
    cmp w12, #12
    b.hi .Njson_value_\name\()_other
    value_number \name
    cmp w11, #44
    b.ne .Njson_value_\name\()_gap
    add x10, x10, #1
    b \next
.Njson_value_\name\()_other:
    orr w12, w11, #32
    cmp w12, #123
    b.ne .Njson_value_\name\()_literal
    tbz w11, #5, .Njson_value_open_array
    b .Njson_value_open_object
.Njson_value_\name\()_gap:
    cmp w11, #\close
    b.ne 2f
    add x10, x10, #1
    b .Njson_value_close
2:  orr w12, w11, #32
    cmp w12, #101
    b.eq .Njson_value_\name\()_exponent
    value_space
// The next token separates or closes.
.Njson_value_\name\()_closed:
    value_take 10, 11
    add x10, x10, #1
    cmp w11, #44
    b.eq \next
    cmp w11, #\close
    b.eq .Njson_value_close
    b .Njson_value_bad
.Njson_value_\name\()_literal:
    value_literal \name
    value_number_rest \name
    value_string_rest \name
.endm

// Move x4 past its byte and one space after that. Load the byte there.
.macro near_step
    ldrb w11, [x4, #1]!
    cmp w11, #32
    b.ne 1f
    ldrb w11, [x4, #1]!
1:
.endm

// The depth after each of 16 bytes, as far as these bytes tell. Brackets in
// strings count as well.
.macro near_depth sums, t
    orr \sums\().16b, \sums\().16b, v6.16b
    cmeq \t\().16b, \sums\().16b, v5.16b
    cmeq \sums\().16b, \sums\().16b, v4.16b
    sub \sums\().16b, \t\().16b, \sums\().16b
.irp from, 15, 14, 12, 8
    ext \t\().16b, v7.16b, \sums\().16b, #\from
    add \sums\().16b, \sums\().16b, \t\().16b
.endr
.endm

// Open a container whose bracket is at x4.
.macro near_open kind
    cmp x8, x6
    b.hs .Njson_value_index
    add x8, x8, #1
    lsl x7, x7, #1
    .if \kind
    orr x7, x7, #1
    .endif
    ldrb w11, [x4, #1]!
    cmp x4, x5
    b.hs .Njson_value_index
.endm

// Step over a comma.
.macro near_comma position
    near_step
    cmp x4, x5
    b.lo .Njson_value_near_\position
    b .Njson_value_index
.endm

// Move x4 from an opening quote to after the closing one. 16 bytes at a time,
// as long as they start before x5. Change x9, x12 and v0 to v2.
.macro near_string
8:  ldur q0, [x4, #1]
    eor v1.16b, v0.16b, v4.16b
    cmeq v2.16b, v0.16b, v6.16b
    cmhi v1.16b, v5.16b, v1.16b
    orr v1.16b, v1.16b, v2.16b
    shrn v1.8b, v1.8h, #4
    fmov x9, d1
    rbit x9, x9
    clz x9, x9
    add x4, x4, x9, lsr #2
    ldrb w12, [x4, #1]
    cmp w12, #34
    b.eq 9f
    cmp x9, #64
    ccmp x4, x5, #2, eq
    b.lo 8b
    b .Njson_value_index
9:  add x4, x4, #2
.endm

// Move x4 over its digits, at most eight, and load the byte after them.
// x10 = their number. With zero, one digit only if w12 is 0. Change x9.
.macro near_digits zero=0
    ldr x9, [x4]
    eor x9, x9, #0x3030303030303030
    add x10, x9, x17
    orr x9, x9, x10
    and x9, x9, #0x8080808080808080
    rbit x9, x9
    clz x10, x9
    lsr x10, x10, #3
    .if \zero
    cmp w12, #0
    csinc x10, x10, xzr, ne
    .endif
    add x4, x4, x10
    ldrb w11, [x4]
.endm

// Any value at x4. Fall through with a comma at x4 and go elsewhere with
// anything else. A number with more digits than this reads, or an exponent,
// leaves a byte that separates nothing.
.macro near_any name, close
    cmp w11, #34
    b.ne 2f
    near_string
    ldrb w11, [x4]
    b .Njson_value_near_after_\name
2:  cmp w11, #45
    b.ne 3f
    ldrb w11, [x4, #1]!
3:  sub w12, w11, #48
    cmp w12, #9
    b.hi 5f
    near_digits 1
    tbnz x10, #3, 7f
4:  cmp w11, #46
    b.ne .Njson_value_near_after_\name
    add x4, x4, #1
    near_digits
    cbz x10, .Njson_value_index
    tbz x10, #3, .Njson_value_near_after_\name
    near_digits
    b .Njson_value_near_after_\name
7:  near_digits
    b 4b
5:  ldurb w9, [x4, #-1]
    cmp w9, #45                 // a sign without a digit
    b.eq .Njson_value_index
    cmp w11, #91
    b.eq .Njson_value_near_array
    cmp w11, #123
    b.eq .Njson_value_near_object
    ldr w12, [x4]
    ldrb w13, [x4, #4]
    ldr w14, .Njson_value_null
    ldr w15, .Njson_value_true
    ldr w16, .Njson_value_fals
    sub w13, w13, #101
    cmp w12, w16
    ccmp w13, #0, #0, eq
    cset x9, eq
    ccmp w12, w14, #4, ne
    ccmp w12, w15, #4, ne
    b.ne .Njson_value_index
    add x4, x4, x9
    ldrb w11, [x4, #4]!
.Njson_value_near_after_\name:
    cmp w11, #44
    b.eq 6f
    cmp w11, #\close
    b.eq .Njson_value_near_close
    b .Njson_value_index
6:
.endm

.Njson_portableScan:
    ldur x3, [x0, #-8]
    cmp x1, x3
    b.hs .Njson_value_far
    cmp x2, #128
    b.hi .Njson_value_far
    // The body would only pass on strings and numbers, with the same text and
    // start. Go there without a frame.
    ldrb w11, [x0, x1]
    cmp w11, #34
    b.eq .Njson_value_text
    sub w4, w11, #45
    cmp w4, #12
    b.ls .Njson_value_digits
    orr w4, w11, #32            // '{' for both opening brackets
    cmp w4, #123
    b.ne .Njson_value_far
    cmp x2, #128
    b.eq .Njson_value_far
    cmp x3, #64
    b.lo .Njson_value_far
    lsr x5, x3, #32
    cbnz x5, .Njson_value_far
    add x6, x1, #256
    cmp x6, x3
    b.ls .Njson_value_near
.Njson_value_index:
    // A value that closes within 16 bytes and has nothing nested before that
    // is over before the first block is classified. This is only a guess, as
    // brackets in strings count as well.
    add x6, x1, #16
    cmp x6, x3
    b.hi .Njson_value_far
    // Both closing brackets follow two places after their opening ones.
    add x6, x0, x1
    ldr q0, [x6]
    ldrb w11, [x6]
    ldrb w6, [x6, #1]
    sub w6, w6, w11
    cmp w6, #2
    b.eq .Njson_value_empty
    movi v1.16b, #32
    movi v2.16b, #125           // '}' for both closing brackets
    movi v3.16b, #123
    orr v0.16b, v0.16b, v1.16b
    cmeq v2.16b, v0.16b, v2.16b
    cmeq v3.16b, v0.16b, v3.16b
    shrn v2.8b, v2.8h, #4
    shrn v3.8b, v3.8h, #4
    fmov x6, d2
    fmov x7, d3
    and x7, x7, #0xfffffffffffffff0
    rbit x6, x6
    rbit x7, x7
    cmp x6, x7
    b.hi .Njson_value_far
.Njson_value_indexed:
    stp x29, x30, [sp, #-96]!
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    sub sp, sp, #8192
    sub sp, sp, #384
    mov x24, x3
    mov x25, #128
    sub x25, x25, x2
    str x1, [sp, #24]
    stp xzr, xzr, [sp, #32]
    str xzr, [sp, #48]
    add x26, x1, #1
    mov x27, #1
    mov x21, #0
    mov x22, #0
    mov x23, #0
    add x19, sp, #320
    sub x20, x19, #32
    adrp x9, .Njson_value_classes
    add x9, x9, :lo12:.Njson_value_classes
    njson_block_setup x9
    ldr q22, [x9, #32]
    movi v20.16b, #48
    movi v21.16b, #9
    tbz w11, #5, .Njson_value_open_array
    b .Njson_value_open_object
.Njson_value_empty:
    add x0, x1, #2
    ret
.Njson_value_far:
    b .Njson_portableScan_body
.Njson_value_text:
    b user_9600_json_stringEnd
.Njson_value_digits:
    b user_9600_json_numberEnd

.p2align 2
.Njson_value_null:
    .word 0x6c6c756e
.Njson_value_true:
    .word 0x65757274
.Njson_value_fals:
    .word 0x736c6166

// ---- Values that end early ----
// An index pays off only after a few dozen bytes, and most values end before
// that. So look at the brackets of the first 64 bytes. If they close the
// value, walk it directly, in scratch registers and without a frame. Brackets
// in strings can make this guess wrong, but not the result: only plain text
// is accepted here. Everything else, valid or not, and everything that goes
// on after 64 bytes starts over in the index. Nothing is rejected.
//
// x4 = address of the cursor, x5 = where to give up, x6 = how many containers
// may be open, x7 = their kinds, innermost in bit 0, x8 = their number,
// w11 = byte at x4, x17 = 0x76 in each byte, v4 to v6 = constants for
// strings. The 256 bytes of text cover these 64, one member, 64 closing
// brackets and the widest load.
.p2align 4
.Njson_value_near:
    add x4, x0, x1
    ldrb w6, [x4, #1]
    sub w6, w6, w11
    cmp w6, #2                  // both closing brackets, two after the opening
    b.eq .Njson_value_empty
    ldp q0, q1, [x4]
    ldp q2, q3, [x4, #32]
    movi v4.16b, #123           // '{' for both opening brackets
    movi v5.16b, #125           // '}' for both closing ones
    movi v6.16b, #32
    movi v7.16b, #0
    near_depth v0, v16
    near_depth v1, v17
    near_depth v2, v18
    near_depth v3, v19
    dup v16.16b, v0.b[15]
    add v1.16b, v1.16b, v16.16b
    dup v17.16b, v1.b[15]
    add v2.16b, v2.16b, v17.16b
    dup v18.16b, v2.b[15]
    add v3.16b, v3.16b, v18.16b
    smin v0.16b, v0.16b, v1.16b
    smin v2.16b, v2.16b, v3.16b
    smin v0.16b, v0.16b, v2.16b
    sminv b0, v0.16b
    smov w6, v0.b[0]
    cmp w6, #0
    b.gt .Njson_value_indexed
    add x5, x4, #64
    mov x6, #128
    sub x6, x6, x2
    mov x7, #0
    mov x8, #0
    njson_k76 17
    movi v4.16b, #2
    movi v5.16b, #33
    movi v6.16b, #92
    tbnz w11, #5, .Njson_value_near_object
.Njson_value_near_array:
    near_open 0
    cmp w11, #93
    b.eq .Njson_value_near_close
.Njson_value_near_item:
    near_any item, 93
    near_comma item

.Njson_value_near_object:
    near_open 1
    cmp w11, #125
    b.eq .Njson_value_near_close
.Njson_value_near_key:
    cmp w11, #34
    b.ne .Njson_value_index
    near_string
    ldrb w11, [x4]
    cmp w11, #58
    b.ne .Njson_value_index
    near_step
    near_any field, 125
    near_comma key

.Njson_value_near_close:
    ldrb w11, [x4, #1]!
    subs x8, x8, #1
    b.eq .Njson_value_near_done
    lsr x7, x7, #1
    tbz x7, #0, .Njson_value_near_after_item
    b .Njson_value_near_after_field
.Njson_value_near_done:
    sub x0, x4, x0
    ret

// ---- Arrays ----
.Njson_value_open_array:
    cmp x23, x25
    b.hs .Njson_value_bad
    add x23, x23, #1
    extr x22, x22, x21, #63
    lsl x21, x21, #1
    value_ready first
    value_take 10, 11
    cmp w11, #93
    b.ne .Njson_value_item_any
    add x10, x10, #1
    b .Njson_value_close
.p2align 4
.Njson_value_item:
    value_ready item
    value_take 10, 11
.Njson_value_item_any:
    value_any item, 93, .Njson_value_item

// ---- Objects ----
.Njson_value_open_object:
    cmp x23, x25
    b.hs .Njson_value_bad
    add x23, x23, #1
    extr x22, x22, x21, #63
    lsl x21, x21, #1
    orr x21, x21, #1
    value_ready member
    value_take 10, 11
    cmp w11, #34
    b.eq .Njson_value_key_any
    add x10, x10, #1
    cmp w11, #125
    b.eq .Njson_value_close
    b .Njson_value_bad
.p2align 4
.Njson_value_key:
    // Enough for the key, the colon, a scalar and the separator.
    value_ready key
    value_take 10, 11
    cmp w11, #34
    b.ne .Njson_value_bad
.Njson_value_key_any:
    value_string key
    value_next
    cmp w11, #58
    b.ne .Njson_value_key_gap
.Njson_value_colon:
    value_take 10, 11
    value_any field, 125, .Njson_value_key
.Njson_value_key_gap:
    value_space
    value_take 10, 11
    cmp w11, #58
    b.eq .Njson_value_colon
    b .Njson_value_bad
    value_string_rest key

// x10 = offset after a closing bracket. Whatever follows it has an offset.
.Njson_value_close:
    subs x23, x23, #1
    b.eq .Njson_value_done
    extr x21, x22, x21, #1
    lsr x22, x22, #1
    value_ready close
    tbz x21, #0, .Njson_value_item_closed
    b .Njson_value_field_closed

    value_ready_rest first
    value_ready_rest item
    value_ready_rest member
    value_ready_rest key
    value_ready_rest close

.Njson_value_bad:
    mov x10, #0
.Njson_value_done:
    mov x0, x10
    add sp, sp, #8192
    add sp, sp, #384
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp x29, x30, [sp], #96
    ret

// A number at x10 of any length and form. Leave x10 after it. Change x3 to
// x8 and x11 to x13.
.Njson_value_exact:
    add x3, x0, x10
    add x4, x0, x24
    njson_k76 7
    ldrb w11, [x3]
    cmp w11, #45
    cinc x3, x3, eq
    cmp x3, x4
    b.hs .Njson_value_bad
    ldrb w5, [x3]
    sub w5, w5, #48
    cmp w5, #9
    b.hi .Njson_value_bad
    add x3, x3, #1
    cbz w5, 1f
    njson_digit_run 3, 4, 5, 6, 7
1:  cmp x3, x4
    b.hs .Njson_value_bad
    ldrb w5, [x3]
    cmp w5, #46
    b.ne 2f
    add x3, x3, #1
    mov x8, x3
    njson_digit_run 3, 4, 5, 6, 7
    cmp x3, x8
    b.eq .Njson_value_bad
    cmp x3, x4
    b.hs .Njson_value_bad
    ldrb w5, [x3]
2:  orr w5, w5, #32
    cmp w5, #101
    b.ne 3f
    add x3, x3, #1
    cmp x3, x4
    b.hs .Njson_value_bad
    ldrb w5, [x3]
    // '+' is 43 and '-' is 45.
    sub w5, w5, #43
    tst w5, #0xfffffffd
    cinc x3, x3, eq
    mov x8, x3
    njson_digit_run 3, 4, 5, 6, 7
    cmp x3, x8
    b.eq .Njson_value_bad
3:  sub x10, x3, x0
    ret

// ---- Strings with escapes ----
// x12 = first special byte of a string, w14 = that byte. Return with the
// closing quote in x12. Change x11 to x17 and v0 to v3.
.Njson_value_escapes:
    str x30, [sp, #16]
1:  cmp w14, #92
    b.ne .Njson_value_bad
    add x13, x12, #1
    cmp x13, x24
    b.hs .Njson_value_bad
    ldrb w14, [x0, x13]
    // One bit for each of "/ and \bfnrt, by the low six bits.
    mov x15, #0x800400000000
    mov x16, #0x10000000
    movk x16, #0x4044, lsl #32
    movk x16, #0x14, lsl #48
    tst w14, #64
    csel x15, x15, x16, eq
    lsr x15, x15, x14
    bic w15, w15, w14, lsr #7
    tbz w15, #0, 4f
2:  cmp x19, x20
    b.hs 6f
3:  value_take 12, 14
    cmp w14, #34
    b.ne 1b
    ldr x30, [sp, #16]
    ret
4:  cmp w14, #117
    b.ne .Njson_value_bad
    add x13, x12, #6
    cmp x13, x24
    b.hs .Njson_value_bad
    bl .Njson_value_hex
    cbz w14, .Njson_value_bad
    lsr w15, w14, #10
    cmp w15, #55
    b.eq .Njson_value_bad
    cmp w15, #54
    b.ne 2b
    // A high surrogate. Its low half is the next escape.
    add x15, x0, x13
    add x13, x13, #6
    cmp x13, x24
    b.hs .Njson_value_bad
    ldrh w14, [x15]
    mov w15, #0x755c
    cmp w14, w15
    b.ne .Njson_value_bad
    bl .Njson_value_hex
    lsr w15, w14, #10
    cmp w15, #55
    b.ne .Njson_value_bad
    cmp x19, x20
    b.hs 7f
5:  add x19, x19, #4
    b 2b
6:  bl .Njson_value_refill
    b 3b
7:  bl .Njson_value_refill
    b 5b

// The four hex digits before offset x13, in w14. Change v0 to v3.
.Njson_value_hex:
    add x14, x0, x13
    ldur s0, [x14, #-4]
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
    fmov w14, s2
    cmn w14, #1
    b.ne .Njson_value_bad
    movi v2.8b, #10
    add v0.8b, v0.8b, v2.8b
    bsl v3.8b, v1.8b, v0.8b
    fmov w14, s3
    rev w14, w14
    orr w14, w14, w14, lsr #4
    and w14, w14, #0x00ff00ff
    orr w14, w14, w14, lsr #8
    and w14, w14, #0xffff
    ret

// ---- Classification ----
// Keep the offsets from x19 on, at most eight, and append those of the next
// window until there are more than eight or the text ends. Leave for good if
// no token is left. Set x19 and x20. Change x1 to x9, x11 to x17, v0 to v7
// and v16 to v19.
.p2align 4
.Njson_value_refill:
    cmp x26, x24
    b.hs .Njson_value_bad
    stp x10, x30, [sp]
    ldp q0, q1, [x19]
    add x28, x20, #32
    sub x28, x28, x19
    add x19, sp, #320
    stp q0, q1, [x19]
    add x28, x28, x19
    ldp x6, x7, [sp, #32]
    ldr x8, [sp, #48]
.Njson_value_window:
    add x3, sp, #64
    sub x5, x24, x26
    lsr x4, x5, #6
    cbz x4, .Njson_value_tail
    cmp x4, x27
    csel x4, x4, x27, lo
    add x4, x3, x4, lsl #3
    lsl x27, x27, #1
    cmp x27, #32
    mov x1, #32
    csel x27, x27, x1, lo
    add x2, x0, x26
.p2align 4
.Njson_value_classify:
    njson_block_classify x2, x9, x10, x11, x12, x13
    eor x13, x13, x6            // from an opening quote to its closing one
    and x14, x11, x13
    orr x14, x14, x7
    cbnz x14, .Njson_value_classify_escapes
    njson_sparse_tokens
    add x2, x2, #64
    str x10, [x3], #8
    cmp x3, x4
    b.ne .Njson_value_classify
    b .Njson_value_classified
// The same without a branch on the content, for the rest of this window.
.p2align 4
.Njson_value_classify_escapes:
    mov x5, #0xaaaaaaaaaaaaaaaa
1:  njson_block_classify x2, x9, x10, x11, x12
    njson_sparse_escapes
    njson_sparse_tokens
    add x2, x2, #64
    str x10, [x3], #8
    cmp x3, x4
    b.ne 1b
.Njson_value_classified:

// Write the offsets of the set bits. Each byte of a mask takes its places
// from a table. That is the same work for any number of tokens, and no
// branch has to guess how many there are.
    add x3, sp, #64
    adrp x5, .Njson_value_places
    add x5, x5, :lo12:.Njson_value_places
    movi v5.4s, #8
.p2align 4
.Njson_value_list:
    ldr x2, [x3], #8
    fmov d0, x2
    cnt v0.8b, v0.8b
    fmov x1, d0
    dup v4.4s, w26
.irp at, 0, 8, 16, 24, 32, 40, 48, 56
    ubfx x9, x2, #\at, #8
    ldr d1, [x5, x9, lsl #3]
    ubfx x10, x1, #\at, #8
    uxtl v1.8h, v1.8b
    uaddw v2.4s, v4.4s, v1.4h
    uaddw2 v3.4s, v4.4s, v1.8h
    stp q2, q3, [x28]
    add x28, x28, x10, lsl #2
    add v4.4s, v4.4s, v5.4s
.endr
    add x26, x26, #64
    cmp x3, x4
    b.ne .Njson_value_list
    cmp x26, x24
    b.hs .Njson_value_end
    sub x20, x28, #32
    cmp x19, x20
    b.hs .Njson_value_window
    stp x6, x7, [sp, #32]
    str x8, [sp, #48]
    ldp x10, x30, [sp]
    ret
// The text ends after x5 = 1 to 63 more bytes. Classify its last 64 bytes and
// drop those already seen. Treat the space past the end as whitespace.
.Njson_value_tail:
    mov x17, #64
    sub x17, x17, x5
    add x2, x0, x24
    sub x2, x2, #64
    njson_block_classify x2, x9, x10, x11, x12
    lsr x9, x9, x17
    lsr x10, x10, x17
    lsr x11, x11, x17
    lsr x12, x12, x17
    mov x14, #-1
    lsr x14, x14, x17
    orn x10, x10, x14
    mov x5, #0xaaaaaaaaaaaaaaaa
    njson_sparse_escapes
    njson_sparse_tokens
    str x10, [x3]
    add x4, x3, #8
    b .Njson_value_classified

// No text is left. Repeat the start of the value past the last offset, and
// see to it that the next refill gives up.
.Njson_value_end:
    add x26, x24, #1
    ldr w1, [sp, #24]
    dup v0.4s, w1
    stp q0, q0, [x28]
    mov x20, x28
    cmp x19, x20
    b.hs .Njson_value_bad
    ldp x10, x30, [sp]
    ret
