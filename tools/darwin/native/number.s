// Decimal spans on Apple Silicon.
// hook user_9600_scan_unsigned .Nnumber_unsigned
//
// Convert eight digits with three multiply-and-add steps: digits to pairs,
// pairs to fours, fours to one number. Leslie Lamport describes this kind of
// arithmetic on several bytes in one register in "Multiple Byte Processing
// with Full-Word Instructions" (CACM 18(8), 1975).
//
// x0 data, x1 start, x2 stop. Returns x0 value, x1 ok. The first group has
// one to eight digits and every later group has eight. Its load touches only
// the aligned 8-byte blocks that hold a byte of the range, so it never reaches
// another page. Every later load is inside the range.
.text
.p2align 4
.Nnumber_unsigned:
    cmp x1, x2
    b.hs .Nnumber_none
    and x9, x0, #0x7fffffffffffffff
    ldur x3, [x9, #-8]
    cmp x2, x3
    b.hi .Nnumber_none
    tbz x0, #63, .Nnumber_plain
    ldr x9, [x9]
.Nnumber_plain:
    add x5, x9, x2                  // end of the range
    add x6, x9, x1                  // first digit
    sub x7, x2, x1
    sub x7, x7, #1
    and x7, x7, #7                  // digits in the first group, less one
    add x10, x6, x7                 // last digit of the group
    and x11, x10, #0xfffffffffffffff8
    and x12, x6, #0xfffffffffffffff8
    ldr x11, [x11]
    ldr x12, [x12]
    lsl x13, x10, #3
    mov x14, #56
    sub x15, x14, x13
    lsl x11, x11, x15               // the last digit becomes the top byte
    lsr x12, x12, #8
    lsr x12, x12, x13
    orr x11, x11, x12
    eor x11, x11, #0x3030303030303030
    sub x15, x14, x7, lsl #3
    lsr x11, x11, x15               // bytes before the range become zeros
    lsl x11, x11, x15
    add x6, x10, #1
    mov x3, #0
    mov x8, #0x0606060606060606
    mov w13, #100
    mov w14, #10000
.Nnumber_group:
    add x12, x11, x8                // a byte above nine sets a high nibble
    orr x12, x12, x11
    tst x12, #0xf0f0f0f0f0f0f0f0
    b.ne .Nnumber_none
    lsr x12, x11, #8
    add x11, x11, x11, lsl #2
    add x11, x12, x11, lsl #1
    and x11, x11, #0x00ff00ff00ff00ff
    lsr x12, x11, #16
    madd x11, x11, x13, x12
    and x11, x11, #0x0000ffff0000ffff
    lsr x12, x11, #32
    umaddl x11, w11, w14, x12
    cbz x3, .Nnumber_first          // also skips any leading zeros
    mov w12, #0xe100
    movk w12, #0x05f5, lsl #16      // 100,000,000
    umulh x15, x3, x12
    cbnz x15, .Nnumber_none
    mul x3, x3, x12
    adds x11, x11, x3
    b.cs .Nnumber_none
.Nnumber_first:
    mov x3, x11
    cmp x6, x5
    b.eq .Nnumber_done
    ldr x11, [x6], #8
    eor x11, x11, #0x3030303030303030
    b .Nnumber_group
.Nnumber_done:
    mov x0, x3
    mov x1, #1
    ret
.Nnumber_none:
    mov x0, #0
    mov x1, #0
    ret
