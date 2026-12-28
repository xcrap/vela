.text
.p2align 2
// Convert an unsigned word to decimal. A caller concatenating a prefix
// can pass it directly, avoiding a temporary string allocation.
_vx_text:
    mov x1, x0
    mov x0, #0
    b _vx_append_num
_vx_append_num:
    mov x2, #0
    b _vx_format_into
_vx_format_into:
    cbnz x0, Lvx_general
    cbz x2, Lvx_general
    adrp x8, Lvx_blocks@PAGE
    add x8, x8, Lvx_blocks@PAGEOFF
    ldr x7, [x8, #32]
    cmp x1, x7
    b.lo Lvx_general

    // A standalone decimal with 17..20 digits consists of a 1..4 digit
    // head and four zero-padded groups. Divide by 10^k independently.
    ldp x3, x4, [x8]
    ldp x5, x6, [x8, #16]
    umulh x3, x1, x3
    umulh x4, x1, x4
    umulh x5, x1, x5
    umulh x6, x1, x6
    lsr x3, x3, #51
    lsr x4, x4, #37
    lsr x5, x5, #26
    lsr x6, x6, #11

    // Adjacent quotients give four remainders in 0..9999.
    // Low 32-bit arithmetic is sufficient since the differences fit.
    mov w7, #10000
    msub w1, w6, w7, w1
    msub w6, w5, w7, w6
    msub w5, w4, w7, w5
    msub w4, w3, w7, w4
    orr x4, x4, x5, lsl #16
    orr x6, x6, x1, lsl #16
    orr x4, x4, x6, lsl #32
    fmov d0, x4
    // floor(x/100) = (x*5243)>>19 for x <= 9999. The excess
    // 12*x is below 2^19, so it cannot change the quotient.
    mov w7, #5243
    dup v4.4h, w7
    umull v1.4s, v0.4h, v4.4h
    ushr v1.4s, v1.4s, #19
    xtn v1.4h, v1.4s
    movi v4.4h, #100
    mls v0.4h, v1.4h, v4.4h
    zip1 v0.8h, v1.8h, v0.8h
    // Each pair x gives 256*tens + ones = x + 246*tens.
    // floor(x/10) = (x*205)>>11 for x <= 99, as 2*x < 2^11.
    movi v4.8h, #205
    mul v1.8h, v0.8h, v4.8h
    ushr v1.8h, v1.8h, #11
    movi v4.8h, #246
    mla v0.8h, v1.8h, v4.8h
    rev16 v0.16b, v0.16b
    movi v4.16b, #48
    add v0.16b, v0.16b, v4.16b

    // Trim leading zeros only in the head. The suffix overwrites any
    // unused bytes of the 4-byte head store.
    mul w6, w3, w7
    lsr w6, w6, #19
    mov w7, #100
    msub w7, w6, w7, w3
    adrp x8, Lvx_pairs@PAGE
    add x8, x8, Lvx_pairs@PAGEOFF
    ldrh w6, [x8, x6, lsl #1]
    ldrh w7, [x8, x7, lsl #1]
    orr w6, w6, w7, lsl #16
    cmp w3, #10
    cset w4, lo
    cmp w3, #100
    cinc w4, w4, lo
    cmp w3, #1000
    cinc w4, w4, lo
    mov w5, #20
    sub w5, w5, w4
    lsl w4, w4, #3
    lsr w6, w6, w4
    stp xzr, x5, [x2]
    add x0, x2, #16
    str w6, [x0]
    add x7, x0, x5
    stur q0, [x7, #-16]
    strb wzr, [x7]
    ret

.section __TEXT,__const
.p2align 3
// For d = 10^(16,12,8,4), s = (51,37,26,11), respectively,
// m = ceil(2^(64+s)/d) satisfies 0 <= m*d - 2^(64+s) < 2^s.
// Thus the rounding excess for any u64 input is < 1/d, so
// (umulh(input, m) >> s) equals floor(input / d).
Lvx_blocks:
    .quad 4153837486827862103, 2535301200456458803
    .quad 12379400392853802749, 3777893186295716171
    .quad 10000000000000000
.text
Lvx_general:
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    str x2, [sp, #48]
    mov x2, #0
    cbz x0, 1f
    ldur x2, [x0, #-8]
    // Bit length times 1233/4096 gives the digit count or one less.
    // A zero first threshold ensures 0 itself always prints one digit.
1:  clz x3, x1
    mov w4, #64
    sub w3, w4, w3
    mov w4, #1233
    mul w3, w3, w4
    lsr w3, w3, #12
    adrp x4, Lvx_threshold@PAGE
    add x4, x4, Lvx_threshold@PAGEOFF
    ldr x5, [x4, x3, lsl #3]
    cmp x1, x5
    adc x3, x3, xzr
    adds x0, x2, x3
    b.cs Lvx_failure
    stp x2, x0, [sp, #32]
    ldr x8, [sp, #48]
    cbz x8, 8f
    // A non-escaping formatted string uses its own caller stack slot.
    stp xzr, x0, [x8], #16
    strb wzr, [x8, x0]
    mov x0, x8
    b 9f
8:  bl Lvx_new
9:  ldp x1, x4, [sp, #16]
    ldp x2, x5, [sp, #32]
    cbz x2, 3f
    cmp x2, #8
    b.lo 2f
    cmp x2, #16
    b.hi 2f
    ldr x6, [x1]
    add x1, x1, x2
    ldur x7, [x1, #-8]
    str x6, [x0]
    add x1, x0, x2
    stur x7, [x1, #-8]
    b 3f
2:  bl _memcpy
    ldr x4, [sp, #24]
    ldr x5, [sp, #40]
3:  add x3, x0, x5
    // Store pairs backwards into the final allocation. Decimal 0..9
    // is the only one-byte case. Every other store writes two bytes.
    mov x1, #100
    adrp x8, Lvx_pairs@PAGE
    add x8, x8, Lvx_pairs@PAGEOFF
    cmp x4, #100
    b.lo 5f
    // Exact unsigned division by 100. Shift away both factors of two
    // and multiply by ceil(2^66 / 25) after the first shift.
    movz x10, #0xf5c3
    movk x10, #0x5c28, lsl #16
    movk x10, #0xc28f, lsl #32
    movk x10, #0x28f5, lsl #48
4:  lsr x6, x4, #2
    umulh x6, x6, x10
    lsr x6, x6, #2
    msub x7, x6, x1, x4
    ldrh w7, [x8, x7, lsl #1]
    strh w7, [x3, #-2]!
    mov x4, x6
    cmp x4, #100
    b.hs 4b
5:  cmp x4, #10
    b.lo 6f
    ldrh w7, [x8, x4, lsl #1]
    strh w7, [x3, #-2]
    b 7f
6:  add w7, w4, #48
    strb w7, [x3, #-1]
7:  ldp x29, x30, [sp], #64
    ret

.section __TEXT,__const
.p2align 3
Lvx_threshold:
    .quad 0, 10, 100, 1000, 10000, 100000, 1000000, 10000000, 100000000, 1000000000, 10000000000, 100000000000, 1000000000000, 10000000000000, 100000000000000, 1000000000000000, 10000000000000000, 100000000000000000, 1000000000000000000, 10000000000000000000
Lvx_pairs:
    .ascii "00010203040506070809101112131415161718192021222324252627282930313233343536373839404142434445464748495051525354555657585960616263646566676869707172737475767778798081828384858687888990919293949596979899"
.text
