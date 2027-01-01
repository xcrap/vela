// Whitespace scan for json.skip on Apple Silicon.
// x0 = string with its length at [x0, #-8], x1 = start. Return the first
// offset at or after x1 that holds no JSON whitespace, or the larger of
// x1 and the length. Every load stays inside the string. Change only x0
// to x5, v0 to v7 and the flags.
//
// hook user_9600_json_skip .Njson_skip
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
    movi v1.16b, #32
    movi v2.16b, #9
    movi v3.16b, #10
    movi v4.16b, #13
.Njson_scan_skip_block:
    ldr q0, [x0, x1]
    cmeq v5.16b, v0.16b, v1.16b
    cmeq v6.16b, v0.16b, v2.16b
    cmeq v7.16b, v0.16b, v3.16b
    cmeq v0.16b, v0.16b, v4.16b
    orr v5.16b, v5.16b, v6.16b
    orr v7.16b, v7.16b, v0.16b
    orr v5.16b, v5.16b, v7.16b
    shrn v5.8b, v5.8h, #4
    fmov x3, d5
    mvn x3, x3
    cbnz x3, .Njson_scan_skip_found
    mov x1, x4
    add x4, x4, #16
    cmp x4, x2
    b.ls .Njson_scan_skip_block
.Njson_scan_skip_tail:
    cmp x1, x2
    b.hs .Njson_scan_skip_done
    ldrb w3, [x0, x1]
    cmp w3, #32
    b.hi .Njson_scan_skip_done
    // Bits 9, 10, 13 and 32.
    mov x5, #0x2600
    movk x5, #1, lsl #32
    lsr x5, x5, x3
    tbz x5, #0, .Njson_scan_skip_done
    add x1, x1, #1
    b .Njson_scan_skip_tail
.Njson_scan_skip_found:
    rbit x3, x3
    clz x3, x3
    add x1, x1, x3, lsr #2
.Njson_scan_skip_done:
    mov x0, x1
    ret
