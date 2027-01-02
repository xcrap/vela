// Linux AArch64 bootstrap ABI. A value points past its 8-byte length.
// String lengths count bytes and array lengths count unsigned 64-bit words.
.bss
.p2align 3
.Kargs:
    .skip 8
.Kused:
    .skip 8

.section .rodata
.Klf:
    .byte 10
.p2align 3
    .quad .Kio_end - .Kio
.Kio:
    .ascii "cannot read input file"
.Kio_end:
.p2align 3
    .quad .Ktext_end - .Ktext
.Ktext:
    .ascii "expected NUL-free UTF-8 input"
.Ktext_end:

.text
.globl _start
_start:
// Linux process entry. Retain the hosted ABI symbol for ELF inspection.
vx_linux_entry:
    mov x10, sp
    adrp x9, .Kargs
    str x10, [x9, :lo12:.Kargs]
    bl vc_main
    mov x0, #0
    b .Kexit
.Kterminate:
    mov x8, #93
    svc #0
    brk #0

vc_trap:
    mov x0, #70
    b .Kexit

vc_array:
    lsr x9, x0, #23
    cbnz x9, .Karray_limit
    stp x0, x30, [sp, #-16]!
    lsl x0, x0, #3
    bl .Kwords_allocate
    ldp x9, x30, [sp], #16
    stur x9, [x0, #-8]
    ret

// Packed numeric arrays use byte storage but keep a lane count in the
// length word. Limit the payload to less than 64 MiB before scaling.
vc_array32:
    lsr x9, x0, #24
    cbnz x9, .Karray32_limit
    stp x0, x30, [sp, #-16]!
    lsl x0, x0, #2
    bl vc_bytes
    ldp x9, x30, [sp], #16
    stur x9, [x0, #-8]
    ret

// Copy x2 bytes forward, advancing both addresses. Unaligned loads are
// valid, but literals and views can end exactly at the last requested byte.
.Kcopy:
    cmp x2, #8
    b.lo .Kcopy_tail
.Kcopy_word:
    ldr x9, [x1], #8
    str x9, [x0], #8
    sub x2, x2, #8
    cmp x2, #8
    b.hs .Kcopy_word
.Kcopy_tail:
    tbz x2, #2, .Kcopy_two
    ldr w9, [x1], #4
    str w9, [x0], #4
.Kcopy_two:
    tbz x2, #1, .Kcopy_one
    ldrh w9, [x1], #2
    strh w9, [x0], #2
.Kcopy_one:
    tbz x2, #0, .Kcopied
    ldrb w9, [x1], #1
    strb w9, [x0], #1
.Kcopied:
    mov x2, #0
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
    b.hi .Kbad_slice
    ldur x9, [x0, #-8]
    cmp x2, x9
    b.hi .Kbad_slice
    b.eq .Kslice_start
    ldrb w10, [x0, x2]
    lsr w10, w10, #6
    cmp w10, #2
    b.eq .Kbad_slice
.Kslice_start:
    cmp x1, x9
    b.eq .Kslice_copy
    ldrb w10, [x0, x1]
    lsr w10, w10, #6
    cmp w10, #2
    b.eq .Kbad_slice
.Kslice_copy:
    sub x2, x2, x1
    add x1, x0, x1
    b .Kstring

.Kbad_slice:
    mov x0, #0
    ret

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

.section .rodata
.p2align 3
.Kpowers:
    .quad 0, 10, 100, 1000, 10000, 100000, 1000000, 10000000
    .quad 100000000, 1000000000, 10000000000, 100000000000
    .quad 1000000000000, 10000000000000, 100000000000000
    .quad 1000000000000000, 10000000000000000, 100000000000000000
    .quad 1000000000000000000, 10000000000000000000
.Kpairs:
    .ascii "0001020304050607080910111213141516171819"
    .ascii "2021222324252627282930313233343536373839"
    .ascii "4041424344454647484950515253545556575859"
    .ascii "6061626364656667686970717273747576777879"
    .ascii "8081828384858687888990919293949596979899"

.text
// x1 points eight bytes into a 32-byte slot owned by the caller.
// The resulting string has the same layout as an arena allocation.
vc_local_number:
    stp x12, x30, [sp, #-16]!
    mov x12, x1
    b .Kwidth

vc_number:
    stp x12, x30, [sp, #-16]!
    mov x12, #0
.Kwidth:
    // For bit counts 0..64, floor(bits * 1233 / 4096) equals
    // floor(bits * log10(2)). One comparison gives the exact width.
    // Threshold zero at index zero gives even zero a single digit.
    mov x1, x0
    clz x9, x0
    mov x2, #64
    sub x9, x2, x9
    mov x2, #1233
    mul x9, x9, x2
    lsr x9, x9, #12
    adrp x2, .Kpowers
    add x2, x2, :lo12:.Kpowers
    ldr x2, [x2, x9, lsl #3]
    cmp x0, x2
    cset x2, hs
    add x2, x9, x2
    cbnz x12, .Klocal_digits
    mov x0, x2
    bl .Kallocate
    // Both allocators preserve x1 (value) and x2 (digit count).
    b .Kwrite_digits
.Klocal_digits:
    mov x0, x12
    stur x2, [x0, #-8]
    strb wzr, [x0, x2]
.Kwrite_digits:
    // Write directly into the final string, two digits per division.
    add x2, x0, x2
    adrp x12, .Kpairs
    add x12, x12, :lo12:.Kpairs
    mov x9, #100
    cmp x1, x9
    b.lo .Knumber_leading
.Kdigit:
    udiv x10, x1, x9
    msub x11, x10, x9, x1
    ldrh w11, [x12, x11, lsl #1]
    strh w11, [x2, #-2]!
    mov x1, x10
    cmp x1, x9
    b.hs .Kdigit
.Knumber_leading:
    cmp x1, #10
    b.lo .Ksingle
    ldrh w11, [x12, x1, lsl #1]
    strh w11, [x0]
    b .Kformatted
.Ksingle:
    add w11, w1, #48
    strb w11, [x0]
.Kformatted:
    ldp x12, x30, [sp], #16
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
    b.le .Kwrite_full
    add x1, x1, x0
    subs x2, x2, x0
    b.ne .Kwrite_more
    ret
// A nonblocking pipe or terminal is full. Wait for room, as a blocking one
// does, and write again. The eight bytes at sp + 32 are one pollfd.
.Kwrite_full:
    cmn x0, #11
    b.ne .Kwrite_failed
    stp x1, x2, [sp, #-48]!
    stp x3, x4, [sp, #16]
    mov x3, #4
    add x3, x9, x3, lsl #32
    str x3, [sp, #32]
    add x0, sp, #32
    mov x1, #1
    mov x2, #0
    mov x3, #0
    mov x4, #8
    mov x8, #73
    svc #0
    ldp x3, x4, [sp, #16]
    ldp x1, x2, [sp], #48
    cmn x0, #4
    b.eq .Kwrite_more
    tbnz x0, #63, .Kwrite_full
    b .Kwrite_more
.Kwritten:
    ret
.Kwrite_failed:
    cmp x9, #2
    b.eq .Kwritten
    adrp x1, .Kwrite_msg
    add x1, x1, :lo12:.Kwrite_msg
    b .Kdiagnostic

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
    stp x29, x30, [sp, #-16]!
    bl .Kvalidate
    ldp x29, x30, [sp], #16
    cbz x0, .Kinput_text
    ret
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
    mov x2, #0x8000                 // AArch64 O_NOFOLLOW
    movk x2, #8, lsl #16            // O_CLOEXEC
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Kopen
    tbnz x0, #63, .Kinput_error
    stp x29, x30, [sp, #-16]!
    bl .Ksource_read
    ldp x29, x30, [sp], #16
    cmn x0, #27
    b.eq .Kinput_large
    tbnz x0, #63, .Kinput_error
    cbz x0, .Kinput_text
    ret

// Consume the descriptor. Return a string, zero for malformed text,
// or a negative errno. The pinned seed still calls vc_input above.
.Ksource_read:
    mov x9, x0
    adrp x10, .Ksource
    add x10, x10, :lo12:.Ksource
    mov x11, #0
    adrp x12, .Kinput_limit
    ldr x12, [x12, :lo12:.Kinput_limit]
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
    cbnz x0, .Kread_error
    mov x0, x13
    tbnz x0, #63, .Kread_error
    mov x0, #-27
    cmp x11, x12
    b.hi .Kread_error
    mov x1, x10
    mov x2, x11

// Reject NUL, stray or missing continuations, overlong escapes, UTF-16
// surrogate code points and scalars above U+10FFFF.
.Kvalidate:
    cbz x11, .Kstring
    ldrb w12, [x10], #1
    sub x11, x11, #1
    cbz w12, .Kbad_utf8
    cmp w12, #128
    b.lo .Kvalidate
    cmp w12, #194
    b.lo .Kbad_utf8
    cmp w12, #244
    b.hi .Kbad_utf8
    mov x13, #1
    cmp w12, #224
    b.lo .Kcheck_count
    cbz x11, .Kbad_utf8
    ldrb w14, [x10]
    mov x13, #2
    cmp w12, #224
    b.ne .Kcheck_ed
    cmp w14, #160
    b.lo .Kbad_utf8
.Kcheck_ed:
    cmp w12, #237
    b.ne .Kcheck_f0
    cmp w14, #160
    b.hs .Kbad_utf8
.Kcheck_f0:
    cmp w12, #240
    b.lo .Kcheck_count
    mov x13, #3
    b.ne .Kcheck_f4
    cmp w14, #144
    b.lo .Kbad_utf8
.Kcheck_f4:
    cmp w12, #244
    b.ne .Kcheck_count
    cmp w14, #144
    b.hs .Kbad_utf8
.Kcheck_count:
    subs x11, x11, x13
    b.lo .Kbad_utf8
.Kcontinuation:
    ldrb w14, [x10], #1
    sub w14, w14, #128
    cmp w14, #64
    b.hs .Kbad_utf8
    subs x13, x13, #1
    b.ne .Kcontinuation
    b .Kvalidate
.Kbad_utf8:
    mov x0, #0
.Kread_error:
    ret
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
