// Bootstrap vectors hold words or immutable string pointers. The header
// stays put as the data grows: count, capacity, data. All allocations go
// through the kernel's bounded, zero-filled arena.
.text
vc_vector:
    mov x0, #3
    b vc_array

vc_vector_slot:
    ldr x9, [x0]
    cmp x1, x9
    b.hs vc_trap
    ldr x0, [x0, #16]
    add x0, x0, x1, lsl #3
    ret

vc_push:
    ldp x9, x10, [x0]
    cmp x9, x10
    b.lo .Kappend
    b.hi vc_trap
    stp x0, x1, [sp, #-32]!
    str x30, [sp, #16]
    // Capacities come from vc_array, which limits them to < 2^23 words.
    lsl x0, x10, #1
    cbnz x0, .Kreserve
    mov x0, #8
.Kreserve:
    bl vc_array
    mov x10, x0
    ldp x0, x1, [sp]
    ldr x30, [sp, #16]
    add sp, sp, #32
    ldr x11, [x0, #16]
    ldur x12, [x10, #-8]
    stp x12, x10, [x0, #8]
    ldr x9, [x0]
    cbz x9, .Kappend
    mov x12, x9
.Kmove_words:
    sub x12, x12, #1
    ldr x13, [x11, x12, lsl #3]
    str x13, [x10, x12, lsl #3]
    cbnz x12, .Kmove_words
.Kappend:
    ldr x10, [x0, #16]
    str x1, [x10, x9, lsl #3]
    add x9, x9, #1
    str x9, [x0]
    ret

// An ordered dictionary is a vector of entry pointers plus a bucket
// array of the same capacity. Entries are key, value, hash, next.
vc_dict:
    mov x0, #4
    b vc_array

vc_key_at:
    mov x2, #0
    b .Kentry_at
vc_value_at:
    mov x2, #8
.Kentry_at:
    stp x2, x30, [sp, #-16]!
    bl vc_vector_slot
    ldp x2, x30, [sp], #16
    ldr x0, [x0]
    ldr x0, [x0, x2]
    ret

vc_get:
    stp x29, x30, [sp, #-16]!
    bl .Kfind
    ldp x29, x30, [sp], #16
    cbz x0, .Kmissing
    ldr x0, [x0, #8]
.Kmissing:
    ret

vc_has:
    stp x29, x30, [sp, #-16]!
    bl .Kfind
    ldp x29, x30, [sp], #16
    cmp x0, #0
    cset x0, ne
    ret

// Return the matching entry or zero in x0, and a reusable hash in x1.
// Fold the high bits of FNV-1a into the bucket index. Hash equality
// alone never decides whether two assembly symbol names match.
.Kfind:
    stp x19, x20, [sp, #-32]!
    stp x21, x30, [sp, #16]
    mov x20, x1
    mov w21, #0x9dc5
    movk w21, #0x811c, lsl #16
    mov w10, #0x193
    movk w10, #0x100, lsl #16
    ldur x9, [x1, #-8]
    cbz x9, .Kbucket
.Khash:
    ldrb w11, [x1], #1
    eor w21, w21, w11
    mul w21, w21, w10
    subs x9, x9, #1
    b.ne .Khash
.Kbucket:
    eor w21, w21, w21, lsr #16
    ldr x19, [x0, #24]
    cbz x19, .Kfound
    ldr x9, [x0, #8]
    sub x9, x9, #1
    and x9, x21, x9
    ldr x19, [x19, x9, lsl #3]
.Kprobe:
    cbz x19, .Kfound
    ldr x9, [x19, #16]
    cmp x9, x21
    b.ne .Knext
    ldr x0, [x19]
    mov x1, x20
    bl vc_equal
    cbnz x0, .Kfound
.Knext:
    ldr x19, [x19, #24]
    b .Kprobe
.Kfound:
    mov x0, x19
    mov x1, x21
    ldp x21, x30, [sp, #16]
    ldp x19, x20, [sp], #32
    ret

vc_set:
    stp x19, x20, [sp, #-48]!
    stp x21, x22, [sp, #16]
    str x30, [sp, #32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    bl .Kfind
    cbz x0, .Kinsert
    str x21, [x0, #8]
    b .Kdone
.Kinsert:
    mov x22, x1
    mov x0, #4
    bl vc_array
    stp x20, x21, [x0]
    str x22, [x0, #16]
    mov x1, x0
    mov x0, x19
    ldr x20, [x19, #8]
    bl vc_push
    ldr x0, [x19, #8]
    cmp x0, x20
    b.eq .Klink_last
    // Capacity doubled. Rebuild only the bucket chains, keeping both
    // entry addresses and insertion order intact.
    bl vc_array
    str x0, [x19, #24]
    mov x9, #0
    b .Klink
.Klink_last:
    ldr x0, [x19, #24]
    ldr x9, [x19]
    sub x9, x9, #1
.Klink:
    ldp x10, x11, [x19]
    sub x11, x11, #1
    ldr x12, [x19, #16]
.Kchain:
    ldr x13, [x12, x9, lsl #3]
    ldr x14, [x13, #16]
    and x14, x14, x11
    ldr x15, [x0, x14, lsl #3]
    str x15, [x13, #24]
    str x13, [x0, x14, lsl #3]
    add x9, x9, #1
    cmp x9, x10
    b.lo .Kchain
.Kdone:
    ldp x21, x22, [sp, #16]
    ldr x30, [sp, #32]
    ldp x19, x20, [sp], #48
    ret
