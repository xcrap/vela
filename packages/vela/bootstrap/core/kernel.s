// Linux AArch64 bootstrap ABI. A value points past its 8-byte length.
// String lengths count bytes and array lengths count unsigned 64-bit words.
.bss
.p2align 3
.Kargs:
    .skip 8
.Kused:
    .skip 8
.Karena:
    .skip 67108864
.Ksource:
    .skip 1048577

.section .rodata
.Klf:
    .byte 10
.p2align 3
    .quad .Kio_end - .Kio
.Kio:
    .ascii "cannot read input file"
.Kio_end:
.p2align 3
    .quad .Klarge_end - .Klarge
.Klarge:
    .ascii "input exceeds 1 MiB"
.Klarge_end:
.p2align 3
    .quad .Ktext_end - .Ktext
.Ktext:
    .ascii "expected NUL-free UTF-8 input"
.Ktext_end:

.text
.globl _start
_start:
    mov x10, sp
    adrp x9, .Kargs
    str x10, [x9, :lo12:.Kargs]
    bl vc_main
    mov x0, #0
.Kexit:
    mov x8, #93
    svc #0
    brk #0

vc_trap:
    mov x0, #70
    b .Kexit

// Each aligned allocation owns a fresh zero-filled part of .bss. Check
// both additions before committing the extent. Leave room for a final NUL.
vc_bytes:
.Kallocate:
    adds x9, x0, #16
    b.cs vc_trap
    and x9, x9, #-8
    adrp x10, .Kused
    ldr x11, [x10, :lo12:.Kused]
    adds x9, x9, x11
    b.cs vc_trap
    mov x12, #67108864
    cmp x9, x12
    b.hi vc_trap
    str x9, [x10, :lo12:.Kused]
    adrp x12, .Karena
    add x12, x12, :lo12:.Karena
    add x12, x12, x11
    str x0, [x12]
    add x0, x12, #8
    ret

vc_array:
    lsr x9, x0, #23
    cbnz x9, vc_trap
    stp x0, x30, [sp, #-16]!
    lsl x0, x0, #3
    bl .Kallocate
    ldp x9, x30, [sp], #16
    stur x9, [x0, #-8]
    ret

// Copy x2 bytes, advancing the destination in x0.
.Kcopy:
    cbz x2, .Kcopied
.Kcopy_byte:
    ldrb w9, [x1], #1
    strb w9, [x0], #1
    subs x2, x2, #1
    b.ne .Kcopy_byte
.Kcopied:
    ret

// Return an immutable copy of the range at x1 with byte length x2.
.Kstring:
    stp x1, x2, [sp, #-32]!
    str x30, [sp, #16]
    mov x0, x2
    bl .Kallocate
    str x0, [sp, #24]
    ldp x1, x2, [sp]
    bl .Kcopy
    ldp x30, x0, [sp, #16]
    add sp, sp, #32
    ret

vc_slice:
    cmp x1, x2
    b.hi vc_trap
    ldur x9, [x0, #-8]
    cmp x2, x9
    b.hi vc_trap
    b.eq .Kslice_start
    ldrb w10, [x0, x2]
    lsr w10, w10, #6
    cmp w10, #2
    b.eq vc_trap
.Kslice_start:
    cmp x1, x9
    b.eq .Kslice_copy
    ldrb w10, [x0, x1]
    lsr w10, w10, #6
    cmp w10, #2
    b.eq vc_trap
.Kslice_copy:
    sub x2, x2, x1
    add x1, x0, x1
    b .Kstring

vc_plus:
    stp x0, x1, [sp, #-32]!
    str x30, [sp, #16]
    ldur x9, [x0, #-8]
    ldur x10, [x1, #-8]
    adds x0, x9, x10
    b.cs vc_trap
    bl .Kallocate
    str x0, [sp, #24]
    ldr x1, [sp]
    ldur x2, [x1, #-8]
    bl .Kcopy
    ldr x1, [sp, #8]
    ldur x2, [x1, #-8]
    bl .Kcopy
    ldp x30, x0, [sp, #16]
    add sp, sp, #32
    ret

vc_equal:
    ldur x9, [x0, #-8]
    ldur x10, [x1, #-8]
    cmp x9, x10
    b.ne .Kunequal
    cbz x9, .Kequal
.Kcompare:
    ldrb w10, [x0], #1
    ldrb w11, [x1], #1
    cmp w10, w11
    b.ne .Kunequal
    subs x9, x9, #1
    b.ne .Kcompare
.Kequal:
    mov x0, #1
    ret
.Kunequal:
    mov x0, #0
    ret

vc_number:
    sub sp, sp, #32
    str x30, [sp]
    add x1, sp, #32
    mov x2, #0
    mov x9, #10
.Kdigit:
    udiv x10, x0, x9
    msub x11, x10, x9, x0
    add w11, w11, #48
    sub x1, x1, #1
    strb w11, [x1]
    add x2, x2, #1
    mov x0, x10
    cbnz x0, .Kdigit
    bl .Kstring
    ldr x30, [sp]
    add sp, sp, #32
    ret

vc_print:
    mov x1, x0
    mov x0, #1
    b .Kline
vc_fail:
    mov x1, x0
    mov x0, #2
    bl .Kline
    mov x0, #1
    b .Kexit
.Kline:
    stp x0, x30, [sp, #-16]!
    ldur x2, [x1, #-8]
    bl .Kwrite
    ldp x0, x30, [sp], #16
    adrp x1, .Klf
    add x1, x1, :lo12:.Klf
    mov x2, #1
.Kwrite:
    cbz x2, .Kwritten
    mov x9, x0
.Kwrite_more:
    mov x0, x9
    mov x8, #64
    svc #0
    cmn x0, #4
    b.eq .Kwrite_more
    cmp x0, #0
    b.le .Kwrite_failed
    add x1, x1, x0
    subs x2, x2, x0
    b.ne .Kwrite_more
.Kwritten:
    ret
.Kwrite_failed:
    cmp x9, #2
    b.eq .Kwritten
    b vc_trap

// Keep the kernel argv block read-only. Copy each argument to the
// arena with the same UTF-8 validation used by readFile.
vc_arg:
    adrp x9, .Kargs
    ldr x9, [x9, :lo12:.Kargs]
    ldr x11, [x9]
    cmp x0, x11
    b.hs .Kno_arg
    add x9, x9, x0, lsl #3
    ldr x10, [x9, #8]
    mov x1, x10
    mov x11, #0
.Karg_length:
    ldrb w9, [x10, x11]
    cbz w9, .Karg_end
    add x11, x11, #1
    b .Karg_length
.Karg_end:
    mov x2, x11
    b .Kvalidate
.Kno_arg:
    mov x2, #0
    b .Kstring

// Paths can be literals without trailing zeroes. Make an owned copy
// with room for a NUL before handing the name to the kernel.
vc_input:
    stp x29, x30, [sp, #-16]!
    mov x1, x0
    ldur x2, [x1, #-8]
    bl .Kstring
    mov x1, x0
    ldp x29, x30, [sp], #16
// Reserve an extra probe byte so a file exactly at the limit succeeds
// and a longer file fails even on short reads and non-seekable inputs.
.Kopen:
    mov x0, #-100
    mov x2, #524288
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Kopen
    tbnz x0, #63, .Kinput_error
    mov x9, x0
    adrp x10, .Ksource
    add x10, x10, :lo12:.Ksource
    mov x11, #0
    mov x12, #1048576
.Kread:
    mov x0, x9
    add x1, x10, x11
    sub x2, x12, x11
    add x2, x2, #1
    mov x8, #63
    svc #0
    cmn x0, #4
    b.eq .Kread
    cmp x0, #0
    b.le .Kclose
    add x11, x11, x0
    cmp x11, x12
    b.ls .Kread
.Kclose:
    mov x13, x0
    mov x0, x9
    mov x8, #57
    svc #0
    tbnz x13, #63, .Kinput_error
    cmp x11, x12
    b.hi .Kinput_large
    mov x1, x10
    mov x2, x11

// Reject NUL, stray or missing continuations, overlong escapes, UTF-16
// surrogate code points and scalars above U+10FFFF.
.Kvalidate:
    cbz x11, .Kstring
    ldrb w12, [x10], #1
    sub x11, x11, #1
    cbz w12, .Kinput_text
    cmp w12, #128
    b.lo .Kvalidate
    cmp w12, #194
    b.lo .Kinput_text
    cmp w12, #244
    b.hi .Kinput_text
    mov x13, #1
    cmp w12, #224
    b.lo .Kcheck_count
    cbz x11, .Kinput_text
    ldrb w14, [x10]
    mov x13, #2
    cmp w12, #224
    b.ne .Kcheck_ed
    cmp w14, #160
    b.lo .Kinput_text
.Kcheck_ed:
    cmp w12, #237
    b.ne .Kcheck_f0
    cmp w14, #160
    b.hs .Kinput_text
.Kcheck_f0:
    cmp w12, #240
    b.lo .Kcheck_count
    mov x13, #3
    b.ne .Kcheck_f4
    cmp w14, #144
    b.lo .Kinput_text
.Kcheck_f4:
    cmp w12, #244
    b.ne .Kcheck_count
    cmp w14, #144
    b.hs .Kinput_text
.Kcheck_count:
    subs x11, x11, x13
    b.lo .Kinput_text
.Kcontinuation:
    ldrb w14, [x10], #1
    sub w14, w14, #128
    cmp w14, #64
    b.hs .Kinput_text
    subs x13, x13, #1
    b.ne .Kcontinuation
    b .Kvalidate
.Kinput_error:
    adrp x0, .Kio
    add x0, x0, :lo12:.Kio
    b vc_fail
.Kinput_large:
    adrp x0, .Klarge
    add x0, x0, :lo12:.Klarge
    b vc_fail
.Kinput_text:
    adrp x0, .Ktext
    add x0, x0, :lo12:.Ktext
    b vc_fail
