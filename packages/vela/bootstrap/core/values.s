// Bootstrap values use kernel.s arena allocations. Strings and Blobs are
// immutable, length-prefixed byte sequences. A Result is a pointer to a
// pair of words: the payload and an error string, or zero on success.
.section .rodata
.p2align 3
    .quad 0
.Vempty:
    .byte 0
.p2align 3
    .quad .Vfailed_end - .Vfailed
.Vfailed:
    .ascii "operation failed"
.Vfailed_end:
.p2align 3
    .quad .Vbad_range_end - .Vbad_range
.Vbad_range:
    .ascii "invalid byte range"
.Vbad_range_end:
.p2align 3
    .quad .Vbad_text_end - .Vbad_text
.Vbad_text:
    .ascii "expected NUL-free UTF-8 text"
.Vbad_text_end:
.p2align 3
    .quad .Vbad_slice_end - .Vbad_slice
.Vbad_slice:
    .ascii "slice index out of bounds"
.Vbad_slice_end:
.p2align 3
    .quad .Vbad_split_end - .Vbad_split
.Vbad_split:
    .ascii "slice splits a UTF-8 character"
.Vbad_split_end:
.p2align 3
    .quad .Vbad_view_end - .Vbad_view
.Vbad_view:
    .ascii "byte view out of bounds"
.Vbad_view_end:
.p2align 3
    .quad .Vbad_numeric_end - .Vbad_numeric
.Vbad_numeric:
    .ascii "array view out of bounds"
.Vbad_numeric_end:
.p2align 3
    .quad .Vbad_read_end - .Vbad_read
.Vbad_read:
    .ascii "64-bit read out of bounds"
.Vbad_read_end:
.p2align 3
    .quad .Vbad_byte_end - .Vbad_byte
.Vbad_byte:
    .ascii "byte exceeds 255"
.Vbad_byte_end:
.p2align 3
    .quad 4
.Vtrue:
    .ascii "true"
.p2align 3
    .quad 5
.Vfalse:
    .ascii "false"
// The shared Results of vc_success, 32 bytes apart. Each payload has its
// length word at -8 like one from vc_array.
.p2align 3
    .quad 2
.Vsmall:
    .quad 0, 0, 0
    .quad 2
    .quad 1, 0

.text
vc_empty:
    adrp x0, .Vempty
    add x0, x0, :lo12:.Vempty
    ret

vc_result_error:
    ldr x0, [x0, #8]
    cbz x0, vc_empty
    ret

// Strings and Blobs have a non-null empty default. For other types the
// caller passes the appropriate default in x1 (e.g. zero for integers).
vc_failure:
    adrp x1, .Vempty
    add x1, x1, :lo12:.Vempty
vc_failure_value:
    ldur x9, [x0, #-8]
    cbnz x9, .Vfailure
    adrp x0, .Vfailed
    add x0, x0, :lo12:.Vfailed
.Vfailure:
    mov x9, x0
    mov x0, x1
    mov x1, x9
    b .Vresult

// The standalone Result of a pair of scalars has a zero default in
// both words. Normalize an empty failure exactly as vc_failure_value.
vc_pair_failure:
    mov x2, x0
    ldur x9, [x0, #-8]
    cbnz x9, .Vpair_zero
    adrp x2, .Vfailed
    add x2, x2, :lo12:.Vfailed
.Vpair_zero:
    mov x0, #0
    mov x1, #0
    ret

// Publish the two words and error as an ordinary Result only if the
// caller cannot keep them local. Root the error across both allocations.
vc_box_pair_result:
    stp x0, x1, [sp, #-32]!
    stp x2, x30, [sp, #16]
    mov x0, #2
    bl vc_array
    ldp x1, x2, [sp]
    stp x1, x2, [x0]
    ldp x1, x30, [sp, #16]
    add sp, sp, #32
    b .Vresult

// A string may share its immutable storage as a Blob.
vc_as_bytes:
vc_success:
    // Results are immutable, so success(false), success(true) and small
    // counts can share storage. A handler returns one for every line.
    cmp x0, #1
    b.hi .Vboxed
    adrp x9, .Vsmall
    add x9, x9, :lo12:.Vsmall
    add x0, x9, x0, lsl #5
    ret
.Vboxed:
    mov x1, #0
.Vresult:
    stp x0, x1, [sp, #-32]!
    str x30, [sp, #16]
    mov x0, #2
    bl vc_array
    ldp x9, x10, [sp]
    stp x9, x10, [x0]
    ldr x30, [sp, #16]
    add sp, sp, #32
    ret

vc_print_bool:
    cbz x0, .Vprint_false
    adrp x0, .Vtrue
    add x0, x0, :lo12:.Vtrue
    b vc_print
.Vprint_false:
    adrp x0, .Vfalse
    add x0, x0, :lo12:.Vfalse
    b vc_print

// Compare unsigned UTF-8 bytes, then lengths for a common prefix. String
// literals can end at their declared length without a trailing NUL.
vc_text_less:
    ldur x2, [x0, #-8]
    ldur x3, [x1, #-8]
    mov x4, #0
.Vcompare:
    cmp x4, x2
    b.eq .Vprefix
    cmp x4, x3
    b.eq .Vprefix
    ldrb w5, [x0, x4]
    ldrb w6, [x1, x4]
    add x4, x4, #1
    cmp w5, w6
    b.eq .Vcompare
    b .Vless
.Vprefix:
    cmp x2, x3
.Vless:
    cset x0, lo
    ret

// slice uses an exclusive end. Preserve the kernel's boundary check and
// distinguish a split character from a range outside the input.
vc_slice_result:
    cmp x1, x2
    b.hi .Vslice_range
    ldur x9, [x0, #-8]
    cmp x2, x9
    b.hi .Vslice_range
    stp x29, x30, [sp, #-16]!
    bl vc_slice
    ldp x29, x30, [sp], #16
    cbnz x0, vc_success
    adrp x0, .Vbad_split
    add x0, x0, :lo12:.Vbad_split
    b vc_failure
.Vslice_range:
    adrp x0, .Vbad_slice
    add x0, x0, :lo12:.Vbad_slice
    b vc_failure

// Resolve a u8[] argument to x0 = raw address, x1 = logical length.
// Preserve x2 through x17. Only read-only views have bit 63 set. Their
// descriptor is [length, address, owner], addressed at the second word.
// Strip the tag explicitly before dereferencing the descriptor.
vc_byte_data:
    tbz x0, #63, .Vplain
    and x0, x0, #0x7fffffffffffffff
    ldur x1, [x0, #-8]
    ldr x0, [x0]
    ret
.Vplain:
    ldur x1, [x0, #-8]
    ret

// view(data, start, count) borrows elements. Resolve the parent first to
// flatten nested views and check the range against its logical extent.
// Keep the original allocation rooted even for an empty view at its end.
vc_array32_view:
    mov x5, #2
    b .Vslice
vc_word_view:
    mov x5, #3
    b .Vslice
vc_view:
    mov x5, #0
.Vslice:
    stp x29, x30, [sp, #-48]!
    and x4, x0, #0x7fffffffffffffff
    tbz x0, #63, .Vowner
    ldr x4, [x4, #8]
.Vowner:
    str x4, [sp, #32]
    mov x3, x1
    bl vc_byte_data
    subs x1, x1, x3
    b.lo .Vview_error
    cmp x2, x1
    b.hi .Vview_error
    lsl x3, x3, x5
    add x0, x0, x3
    stp x2, x0, [sp, #16]
    mov x0, #16
    bl vc_bytes
    ldp x9, x10, [sp, #16]
    ldr x11, [sp, #32]
    stur x9, [x0, #-8]
    stp x10, x11, [x0]
    orr x0, x0, #0x8000000000000000
    ldp x29, x30, [sp], #48
    ret
.Vview_error:
    cbz x5, .Vbyte_view_error
    adrp x1, .Vbad_numeric
    add x1, x1, :lo12:.Vbad_numeric
    b .Vbounds
.Vbyte_view_error:
    adrp x1, .Vbad_view
    add x1, x1, :lo12:.Vbad_view
    b .Vbounds

// Linux AArch64 permits unaligned little-endian word loads.
vc_little64:
    mov x2, x1
    // Resolve the logical length and data without spilling a return
    // address. A tagged view carries its own (possibly shorter) length.
    and x1, x0, #0x7fffffffffffffff
    tbz x0, #63, .Vlittle_length
    ldr x0, [x1]
.Vlittle_length:
    ldur x1, [x1, #-8]
    subs x1, x1, x2
    b.lo .Vread_error
    cmp x1, #8
    b.lo .Vread_error
    ldr x0, [x0, x2]
    ret
.Vread_error:
    adrp x1, .Vbad_read
    add x1, x1, :lo12:.Vbad_read
.Vbounds:
    mov x0, #2
    bl .Kline
    b vc_trap

// A change of mutability in either direction requires an owned copy.
vc_thaw:
vc_freeze:
    stp x29, x30, [sp, #-16]!
    bl vc_byte_data
    ldp x29, x30, [sp], #16
    mov x2, x1
    mov x1, x0
    b .Kstring

vc_snapshot:
    stp x29, x30, [sp, #-16]!
    mov x3, x1
    bl vc_byte_data
    subs x1, x1, x3
    b.lo .Vsnapshot_error
    cmp x2, x1
    b.hi .Vsnapshot_error
    add x1, x0, x3
.Vcopy_result:
    // Borrowed spans have an address in x1. Only .Vowned_text has
    // a private, already terminated buffer ready to return in x2.
    cbz x1, .Vowned_ready
    bl .Kstring
    ldp x29, x30, [sp], #16
    b vc_success
.Vsnapshot_error:
    ldp x29, x30, [sp], #16
    adrp x0, .Vbad_range
    add x0, x0, :lo12:.Vbad_range
    b vc_failure

// copyBytes(mut dest, offset, src, start, count). Validate both ranges
// before writing. Copy backwards when a later destination overlaps.
vc_copy_bytes:
.Vcopy_bytes_v1:
    tbnz x0, #63, .Vcopy_failed
    ldur x5, [x0, #-8]
    subs x5, x5, x1
    b.lo .Vcopy_failed
    cmp x4, x5
    b.hi .Vcopy_failed
    add x5, x0, x1
    mov x0, x2
    stp x29, x30, [sp, #-16]!
    bl vc_byte_data
    ldp x29, x30, [sp], #16
    subs x1, x1, x3
    b.lo .Vcopy_failed
    cmp x4, x1
    b.hi .Vcopy_failed
    cbz x4, .Vcopy_done
    add x1, x0, x3
    mov x0, x5
    sub x6, x0, x1
    cmp x6, x4
    b.hs .Vforward
.Vbackward:
    sub x4, x4, #1
    ldrb w5, [x1, x4]
    strb w5, [x0, x4]
    cbnz x4, .Vbackward
    b .Vcopy_done
.Vforward:
    mov x2, x4
    stp x29, x30, [sp, #-16]!
    bl .Kcopy
    ldp x29, x30, [sp], #16
.Vcopy_done:
    mov x0, #1
    ret
.Vcopy_failed:
    mov x0, #0
    ret

// File reads may transfer a private allocation after the same validation.
.Vowned_text:
    stp x29, x30, [sp, #-16]!
    mov x1, #0
    mov x2, x0
    ldur x3, [x0, #-8]
    b .Vlead
.Vowned_ready:
    mov x0, x2
    ldp x29, x30, [sp], #16
    b vc_success

// scan.asText returns a recoverable error. A well-formed range is copied
// so later writes to a mutable source cannot change validated text.
vc_as_text:
    stp x29, x30, [sp, #-16]!
    bl vc_byte_data
    mov x2, x1
    mov x1, x0
    mov x3, x2
.Vlead:
    cbz x3, .Vcopy_result
    ldrb w4, [x0], #1
    sub x3, x3, #1
    cbz w4, .Vtext_error
    cmp w4, #128
    b.lo .Vlead
    cmp w4, #194
    b.lo .Vtext_error
    cmp w4, #244
    b.hi .Vtext_error
    mov x5, #1
    cmp w4, #224
    b.lo .Vcount
    mov x5, #2
    cmp w4, #240
    b.lo .Vcount
    mov x5, #3
.Vcount:
    subs x3, x3, x5
    b.lo .Vtext_error
    // Exclude overlong sequences, surrogates and values above U+10FFFF.
    ldrb w6, [x0]
    cmp w4, #224
    b.ne .Vsurrogate
    cmp w6, #160
    b.lo .Vtext_error
.Vsurrogate:
    cmp w4, #237
    b.ne .Vfour
    cmp w6, #160
    b.hs .Vtext_error
.Vfour:
    cmp w4, #240
    b.ne .Vmax
    cmp w6, #144
    b.lo .Vtext_error
.Vmax:
    cmp w4, #244
    b.ne .Vcontinuation
    cmp w6, #144
    b.hs .Vtext_error
.Vcontinuation:
    ldrb w6, [x0], #1
    sub w6, w6, #128
    cmp w6, #64
    b.hs .Vtext_error
    subs x5, x5, #1
    b.ne .Vcontinuation
    b .Vlead
.Vtext_error:
    ldp x29, x30, [sp], #16
    adrp x0, .Vbad_text
    add x0, x0, :lo12:.Vbad_text
    b vc_failure

// Byte vectors use the shared [count, capacity, data] header, with a
// packed payload so large wire buffers do not use one word per byte.
vc_byte_vector:
    cbz x0, vc_vector
    stp x0, x30, [sp, #-16]!
    mov x9, x0
    bl .Kvector_pair
    cbnz x0, .Kpair_ready
    bl vc_vector
    mov x1, x0
    ldr x0, [sp]
    bl vc_bytes
    b .Kvector_ready

vc_byte_slot:
    ldr x9, [x0]
    cmp x1, x9
    b.hs .Kbad_slot
    ldr x0, [x0, #16]
    add x0, x0, x1
    ret

vc_push_byte:
    cmp x1, #255
    b.hi .Vpush_invalid
    ldp x2, x12, [x0]
    cmp x2, x12
    b.hs .Vgrow
.Vappend:
    ldr x12, [x0, #16]
    strb w1, [x12, x2]
    add x2, x2, #1
    str x2, [x0]
    ret
.Vgrow:
    b.hi vc_trap
    mov x3, #0
    b .Kgrow_vector
.Vpush_invalid:
    adrp x1, .Vbad_byte
    add x1, x1, :lo12:.Vbad_byte
    b .Vbounds

// joinText(stringVector, separator). Count bytes before allocating the
// output. The length pass includes separators even for empty elements.
vc_join_text:
    ldr x9, [x0]
    cbz x9, vc_empty
    stp x19, x20, [sp, #-48]!
    stp x21, x22, [sp, #16]
    stp x23, x30, [sp, #32]
    ldr x19, [x0, #16]
    mov x20, x9
    mov x21, x1
    ldur x9, [x21, #-8]
    mov x0, #0
    mov x22, #0
.Vjoin_size:
    ldr x10, [x19, x22, lsl #3]
    ldur x10, [x10, #-8]
    adds x0, x0, x10
    b.cs vc_trap
    add x22, x22, #1
    cmp x22, x20
    b.eq .Vjoin_buffer
    adds x0, x0, x9
    b.cs vc_trap
    b .Vjoin_size
.Vjoin_buffer:
    bl vc_bytes
    mov x23, x0
    mov x22, #0
.Vjoin_copy:
    ldr x1, [x19, x22, lsl #3]
    ldur x2, [x1, #-8]
    bl .Kcopy
    add x22, x22, #1
    cmp x22, x20
    b.eq .Vjoin_done
    mov x1, x21
    ldur x2, [x1, #-8]
    bl .Kcopy
    b .Vjoin_copy
.Vjoin_done:
    mov x0, x23
    ldp x21, x22, [sp, #16]
    ldp x23, x30, [sp, #32]
    ldp x19, x20, [sp], #48
    ret
