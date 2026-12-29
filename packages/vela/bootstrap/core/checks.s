// Shared bounds checks keep conditional branches close to their targets
// even when the program is larger than AArch64's conditional branch range.
.text
vc_word_at:
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .Kbad_index
    add x0, x0, x1, lsl #3
    ret

vc_byte_at:
    and x2, x0, #0x7fffffffffffffff
    ldur x3, [x2, #-8]
    cmp x1, x3
    b.lo .Kbyte_valid
    mov x2, x3
    b .Kbad_index
.Kbyte_valid:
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

.Kbad_index:
    stp x1, x2, [sp, #-16]!
    mov x0, x1
    bl vc_number
    mov x1, x0
    adrp x0, .Kindex_msg
    add x0, x0, :lo12:.Kindex_msg
    bl vc_plus
    adrp x1, .Klength_msg
    add x1, x1, :lo12:.Klength_msg
    bl vc_plus
    str x0, [sp]
    ldr x0, [sp, #8]
    bl vc_number
    mov x1, x0
    ldr x0, [sp]
    bl vc_plus
    mov x1, x0
    b .Kdiagnostic

vc_push_text:
    stp x19, x20, [sp, #-32]!
    stp x21, x30, [sp, #16]
    mov x19, x0
    mov x20, x1
    ldur x21, [x1, #-8]
.Kpush_text:
    cbz x21, .Kpush_done
    mov x0, x19
    ldrb w1, [x20], #1
    bl vc_push_byte
    sub x21, x21, #1
    b .Kpush_text
.Kpush_done:
    ldp x21, x30, [sp, #16]
    ldp x19, x20, [sp], #32
    ret

.section .rodata
.p2align 3
    .quad 6
.Kindex_msg:
    .ascii "index "
.p2align 3
    .quad 9
.Klength_msg:
    .ascii ", length "
.text
