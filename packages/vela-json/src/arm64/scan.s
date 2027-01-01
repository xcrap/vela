// Whitespace scan for json.skip on Apple Silicon.
// x0 = string with its length at [x0, #-8], x1 = start. Return the first
// offset at or after x1 that holds no JSON whitespace, or the larger of
// x1 and the length. Every load stays inside the string. Change only x0
// to x6, v0 to v7, v16, v17 and the flags.
//
// The next token cannot start before this offset is known, so the path to
// the result has to be short. Runs of no byte and one byte end in scalar
// code that branches predict. Longer runs look for the first byte above
// 32, which takes one comparison. A table marks control bytes that are not
// whitespace, and a branch beside that path sends them to the exact loop.
//
// hook user_9600_json_skip .Njson_skip
.section .rodata
.p2align 4
.Njson_scan_skip_control:
    .byte 255, 255, 255, 255, 255, 255, 255, 255, 255, 0, 0, 255, 255, 0, 255, 255
    .byte 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255
.text
.p2align 4

.Njson_skip:
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .Njson_scan_skip_done
    ldrb w3, [x0, x1]
    cmp w3, #32
    b.hi .Njson_scan_skip_done
    add x4, x1, #16
    cmp x4, x2
    b.hi .Njson_scan_skip_tail
    add x5, x0, x1
    ldrb w5, [x5, #1]
    cmp w5, #32
    b.hi .Njson_scan_skip_one
    adrp x6, .Njson_scan_skip_control
    add x6, x6, :lo12:.Njson_scan_skip_control
    ldp q16, q17, [x6]
    movi v1.16b, #32
.Njson_scan_skip_block:
    ldr q0, [x0, x1]
    cmhi v2.16b, v0.16b, v1.16b
    tbl v3.16b, {v16.16b, v17.16b}, v0.16b
    shrn v2.8b, v2.8h, #4
    umaxv b3, v3.16b
    fmov x3, d2
    fmov w5, s3
    cbnz w5, .Njson_scan_skip_tail
    cbnz x3, .Njson_scan_skip_found
    mov x1, x4
    add x4, x4, #16
    cmp x4, x2
    b.hi .Njson_scan_skip_tail
    ldr q0, [x0, x1]
    cmhi v2.16b, v0.16b, v1.16b
    tbl v3.16b, {v16.16b, v17.16b}, v0.16b
    shrn v2.8b, v2.8h, #4
    umaxv b3, v3.16b
    fmov x3, d2
    fmov w5, s3
    cbnz w5, .Njson_scan_skip_tail
    cbnz x3, .Njson_scan_skip_found
    mov x1, x4
    // Indentation rarely gets this far. Take 64 bytes at a time.
.Njson_scan_skip_wide:
    add x4, x1, #64
    cmp x4, x2
    b.hi .Njson_scan_skip_narrow
    add x5, x0, x1
    ldp q0, q2, [x5]
    ldp q3, q4, [x5, #32]
    umax v5.16b, v0.16b, v2.16b
    umax v6.16b, v3.16b, v4.16b
    umax v5.16b, v5.16b, v6.16b
    cmhi v5.16b, v5.16b, v1.16b
    tbl v0.16b, {v16.16b, v17.16b}, v0.16b
    tbl v2.16b, {v16.16b, v17.16b}, v2.16b
    tbl v3.16b, {v16.16b, v17.16b}, v3.16b
    tbl v4.16b, {v16.16b, v17.16b}, v4.16b
    orr v0.16b, v0.16b, v2.16b
    orr v3.16b, v3.16b, v4.16b
    orr v5.16b, v5.16b, v0.16b
    orr v5.16b, v5.16b, v3.16b
    umaxv b5, v5.16b
    fmov w3, s5
    cbnz w3, .Njson_scan_skip_narrow
    mov x1, x4
    b .Njson_scan_skip_wide
.Njson_scan_skip_narrow:
    add x4, x1, #16
    cmp x4, x2
    b.ls .Njson_scan_skip_block
    // Fewer than 16 bytes remain, or a control byte needs the exact test.
.Njson_scan_skip_tail:
    // Bits 9, 10, 13 and 32.
    mov x5, #0x2600
    movk x5, #1, lsl #32
.Njson_scan_skip_byte:
    cmp x1, x2
    b.hs .Njson_scan_skip_done
    ldrb w3, [x0, x1]
    cmp w3, #32
    b.hi .Njson_scan_skip_done
    lsr x4, x5, x3
    tbz x4, #0, .Njson_scan_skip_done
    add x1, x1, #1
    b .Njson_scan_skip_byte
.Njson_scan_skip_one:
    mov x5, #0x2600
    movk x5, #1, lsl #32
    lsr x5, x5, x3
    tbz x5, #0, .Njson_scan_skip_done
    add x0, x1, #1
    ret
.Njson_scan_skip_found:
    rbit x3, x3
    clz x3, x3
    add x1, x1, x3, lsr #2
.Njson_scan_skip_done:
    mov x0, x1
    ret
