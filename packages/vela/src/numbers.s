// Conversion to a managed Vela string. Signed integers reuse the unsigned
// formatter, supplying a minus prefix when required. Modular negation gives
// the correct unsigned magnitude even for -9223372036854775808.
.text
.p2align 2
_vx_i64_text:
    tbnz x0, #63, 1f
    b _vx_text
1:  neg x1, x0
    adrp x0, Lvx_minus@PAGE
    add x0, x0, Lvx_minus@PAGEOFF
    b _vx_append_num

// Darwin arm64 variadic arguments start at [sp]. Space for 32 payload bytes
// covers the maximum %.17g output including exponent, sign and trailing NUL.
_vx_f64_text:
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    sub sp, sp, #48
    str x0, [sp]
    add x0, sp, #16
    mov x1, #32
    adrp x2, Lvx_fmt_f64@PAGE
    add x2, x2, Lvx_fmt_f64@PAGEOFF
    bl _snprintf
    cmp w0, #32
    b.hs Lvx_failure
    str x0, [sp, #8]
    bl Lvx_new
    add x1, sp, #16
    ldr x2, [sp, #8]
    bl _memcpy
    add sp, sp, #48
    ldp x29, x30, [sp], #16
    ret

.section __TEXT,__const
.p2align 3
    .quad 0, 1
Lvx_minus:
    .asciz "-"
Lvx_fmt_f64:
    .asciz "%.17g"
.text
