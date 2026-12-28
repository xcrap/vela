// Vela string ABI, Darwin arm64. Values point at the first UTF-8 byte.
// [ptr - 16] holds the reference count (zero for immutable literals).
// [ptr - 8] holds the byte length. Text never contains embedded NUL.
// All dynamic data is private to the calling thread. No tracing collector.
.text
.p2align 2
.globl _vx_retain
.globl _vx_release
_vx_retain:
    ldur x9, [x0, #-16]
    cbz x9, 1f
    adds x9, x9, #1
    b.cs Lvx_failure
    stur x9, [x0, #-16]
1:  ret

_vx_release:
    ldur x9, [x0, #-16]
    cbz x9, 1f
    subs x9, x9, #1
    b.eq 2f
    stur x9, [x0, #-16]
1:  ret
2:  sub x0, x0, #16
    b _free

_vx_equal:
    cmp x0, x1
    b.eq 2f
    ldur x2, [x0, #-8]
    ldur x3, [x1, #-8]
    cmp x2, x3
    b.ne 1f
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    bl _memcmp
    ldp x29, x30, [sp], #16
    cmp w0, #0
    cset x0, eq
    ret
1:  mov x0, #0
    ret
2:  mov x0, #1
    ret

_vx_contains:
    ldur x2, [x1, #-8]
    cbz x2, 4f
    ldur x3, [x0, #-8]
    subs x3, x3, x2
    b.lo 3f
    cmp x2, #2
    b.ne 2f
    // A two-byte needle fits in a single unaligned halfword.
    ldrh w4, [x1]
    // A block tests 16 possible starts from 17 valid bytes. Compare
    // both even and odd candidate starts without crossing the end.
    cmp x3, #15
    b.lo 1f
    dup v2.8h, w4
5:  ldr q0, [x0]
    ldur q1, [x0, #1]
    cmeq v0.8h, v0.8h, v2.8h
    cmeq v1.8h, v1.8h, v2.8h
    orr v0.16b, v0.16b, v1.16b
    umaxv h0, v0.8h
    fmov w5, s0
    cbnz w5, 4f
    subs x3, x3, #16
    b.lo 3f
    add x0, x0, #16
    cmp x3, #15
    b.hs 5b
1:  ldrh w5, [x0], #1
    cmp w5, w4
    b.eq 4f
    subs x3, x3, #1
    b.hs 1b
    b 3f
2:  stp x29, x30, [sp, #-16]!
    mov x29, sp
    bl _strstr
    ldp x29, x30, [sp], #16
    cmp x0, #0
    cset x0, ne
    ret
3:  mov x0, #0
    ret
4:  mov x0, #1
    ret

// Allocate an immutable string of exactly x0 payload bytes. NUL terminate it.
Lvx_new:
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    str x0, [sp, #16]
    adds x0, x0, #17
    b.cs Lvx_failure
    bl _malloc
    cbz x0, Lvx_failure
    ldr x10, [sp, #16]
    mov x9, #1
    stp x9, x10, [x0], #16
    strb wzr, [x0, x10]
    ldp x29, x30, [sp], #32
    ret

_vx_concat:
    stp x29, x30, [sp, #-64]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    ldur x2, [x0, #-8]
    ldur x3, [x1, #-8]
    stp x2, x3, [sp, #32]
    adds x0, x2, x3
    b.cs Lvx_failure
    bl Lvx_new
    str x0, [sp, #48]
    ldr x1, [sp, #16]
    ldr x2, [sp, #32]
    bl _memcpy
    ldr x9, [sp, #32]
    add x0, x0, x9
    ldr x1, [sp, #24]
    ldr x2, [sp, #40]
    bl _memcpy
    ldr x0, [sp, #48]
    ldp x29, x30, [sp], #64
    ret

Lvx_failure:
    mov x0, #2
    adrp x1, Lvx_message@PAGE
    add x1, x1, Lvx_message@PAGEOFF
    mov x2, #33
    bl _write
    mov x0, #70
    bl _exit
    brk #0
.section __TEXT,__const
Lvx_message:
    .ascii "runtime error: allocation failed\n"
.text

// Wrapping u64 addition is associative. Partition the aligned-length
// prefix into four disjoint streams of floor(n/16) * 4 words each.
// Loading from independent streams overlaps outstanding memory requests.
// x1 is a word count and x2 is the initial sum.
.p2align 6
_vx_sum_words:
    lsr x3, x1, #4
    cbz x3, 2f
    and x1, x1, #15
    add x4, x0, x3, lsl #5
    add x5, x4, x3, lsl #5
    add x6, x5, x3, lsl #5
    movi v0.2d, #0
    movi v1.2d, #0
    movi v2.2d, #0
    movi v3.2d, #0
.p2align 6
1:
    ldp q16, q17, [x0]
    add v0.2d, v0.2d, v16.2d
    add v1.2d, v1.2d, v17.2d
    ldp q18, q19, [x4]
    add v2.2d, v2.2d, v18.2d
    add v3.2d, v3.2d, v19.2d
    ldp q20, q21, [x5]
    add v0.2d, v0.2d, v20.2d
    add v1.2d, v1.2d, v21.2d
    ldp q22, q23, [x6]
    add v2.2d, v2.2d, v22.2d
    add v3.2d, v3.2d, v23.2d
    add x0, x0, #32
    add x4, x4, #32
    add x5, x5, #32
    add x6, x6, #32
    subs x3, x3, #1
    b.ne 1b
    // The fourth cursor now points to the 0..15 remaining words.
    mov x0, x6
    add v0.2d, v0.2d, v1.2d
    add v2.2d, v2.2d, v3.2d
    add v0.2d, v0.2d, v2.2d
    addp d0, v0.2d
    fmov x3, d0
    add x2, x2, x3
2:  cbz x1, 4f
3:  ldr x3, [x0], #8
    add x2, x2, x3
    subs x1, x1, #1
    b.ne 3b
4:  mov x0, x2
    ret

// Wrapping sum of popcounts for an immutable slice of x1 words, seed x2.
// Each 64-byte block contributes at most 4 * 16 bits per paired lane.
// Widen after at most 1023 blocks, before any 16-bit lane can wrap.
.p2align 4
_vx_sum_bits:
    lsr x3, x1, #3
    and x1, x1, #7
    cbz x3, 3f
    mov x4, #1023
1:  cmp x3, x4
    csel x5, x3, x4, lo
    sub x3, x3, x5
    movi v0.8h, #0
    movi v1.8h, #0
    movi v2.8h, #0
    movi v3.8h, #0
2:  ldp q4, q5, [x0], #32
    ldp q6, q7, [x0], #32
    cnt v4.16b, v4.16b
    cnt v5.16b, v5.16b
    cnt v6.16b, v6.16b
    cnt v7.16b, v7.16b
    uadalp v0.8h, v4.16b
    uadalp v1.8h, v5.16b
    uadalp v2.8h, v6.16b
    uadalp v3.8h, v7.16b
    subs x5, x5, #1
    b.ne 2b
    add v0.8h, v0.8h, v1.8h
    add v2.8h, v2.8h, v3.8h
    add v0.8h, v0.8h, v2.8h
    uaddlv s0, v0.8h
    fmov w5, s0
    add x2, x2, x5
    cbnz x3, 1b
3:  cbz x1, 5f
4:  ldr d0, [x0], #8
    cnt v0.8b, v0.8b
    addv b0, v0.8b
    umov w5, v0.b[0]
    add x2, x2, x5
    subs x1, x1, #1
    b.ne 4b
5:  mov x0, x2
    ret
