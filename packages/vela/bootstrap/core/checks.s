// Shared bounds checks keep conditional branches close to their targets
// even when the program is larger than AArch64's conditional branch range.
.text
vc_word_at:
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs vc_trap
    add x0, x0, x1, lsl #3
    ret

vc_byte_at:
    and x2, x0, #0x7fffffffffffffff
    ldur x3, [x2, #-8]
    cmp x1, x3
    b.hs vc_trap
    tbz x0, #63, .Kbyte_index
    ldr x0, [x2]
.Kbyte_index:
    add x0, x0, x1
    ret

vc_check_byte:
    cmp x0, #255
    b.hi vc_trap
    ret

vc_nonzero1:
    cbz x1, vc_trap
    ret
vc_nonzero2:
    cbz x2, vc_trap
    ret
