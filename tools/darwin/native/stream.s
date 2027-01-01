// Apple Silicon kernels for fs_stream.vel. See search.s for the contract.
// Every entry first checks its arguments against the real lengths, because
// a program can call these helpers directly. Anything unexpected runs the
// Vela body, which then traps or reports the error itself.
//
// hook user_9600_fs_streamSplit .Nstream_split
// hook user_9600_fs_streamEdit .Nstream_edit
// hook user_9600_fs_streamEmit .Nstream_emit
// hook user_9600_fs_put .Nstream_put
// hook user_9600_fs_streamClone .Nstream_clone
// hook user_9600_fs_drain .Nstream_drain
// hook user_9600_builder_appendU64 .Nstream_decimal
.text
.p2align 2

// streamSplit(data, from, stop, cursor, state, each) and
// streamEdit(data, from, stop, cursor, sink, state, out, each).
// Find line ends 64 bytes at a time. One view on this stack serves every
// call, so a line costs no allocation. The handler cannot keep a loan, and
// the collector sees its owner here and in x27.
//   x19 data, x20 line start, x21 stop, x22 cursor, x23 state, x24 handler,
//   x25 block, x26 line ends left in it, x27 output vector or zero, x28 calls
// Stack: 16 the view (length, address, owner), 40 sink, 48 saved registers.
.Nstream_edit:
    ldur x9, [x3, #-8]
    cmp x9, #3
    b.lo .Nstream_edit_body
    tbnz x3, #63, .Nstream_edit_body
    tbnz x6, #63, .Nstream_edit_body
    mov x10, x0
    and x11, x0, #0x7fffffffffffffff
    ldur x12, [x11, #-8]
    tbz x0, #63, 1f
    ldp x10, x11, [x11]
1:  cmp x2, x12
    b.hi .Nstream_edit_body
    cmp x1, x2
    b.hs .Nstream_edit_body
    mov x13, x6
    mov x14, x7
    mov x15, x4
    mov x4, x5
    b .Nstream_lines
.Nstream_split:
    tbnz x3, #63, .Nstream_split_body
    ldur x9, [x3, #-8]
    cmp x9, #2
    b.lo .Nstream_split_body
    mov x10, x0
    and x11, x0, #0x7fffffffffffffff
    ldur x12, [x11, #-8]
    tbz x0, #63, 1f
    ldp x10, x11, [x11]
1:  cmp x2, x12
    b.hi .Nstream_split_body
    cmp x1, x2
    b.hs .Nstream_split_body
    mov x13, #0
    mov x14, x5
    mov x15, #0

// x10 data, x11 owner, x1 from, x2 stop, x3 cursor, x4 state, x13 output,
// x14 handler, x15 sink. The range is not empty and lies inside the data.
.Nstream_lines:
    stp x29, x30, [sp, #-128]!
    mov x29, sp
    stp x19, x20, [sp, #48]
    stp x21, x22, [sp, #64]
    stp x23, x24, [sp, #80]
    stp x25, x26, [sp, #96]
    stp x27, x28, [sp, #112]
    stp x11, x15, [sp, #32]
    mov x19, x10
    mov x20, x10
    add x21, x10, x2
    mov x22, x3
    mov x23, x4
    mov x24, x14
    add x25, x10, x1
    mov x27, x13
    mov x28, #0

.Nstream_block:
    sub x9, x21, x25
    cmp x9, #64
    b.lo .Nstream_tail
    mov x10, x25
    bl .Nstream_mask
    mov x26, x11
    cbnz x26, .Nstream_line
.Nstream_next:
    add x25, x25, #64
    cmp x25, x21
    b.lo .Nstream_block
.Nstream_end:
    mov x0, #1
.Nstream_finish:
    cbz x28, .Nstream_done
    ldr x9, [x22, #8]
    sub x10, x20, x19
    add x9, x9, x28
    stp x10, x9, [x22]
.Nstream_done:
    bl .Nstream_restore
    b vc_success

// Fewer than 64 bytes are left. Mask the last 64 bytes before the end and
// drop those already seen, or step through a short range.
.Nstream_tail:
    cbz x9, .Nstream_end
    sub x10, x21, #64
    cmp x10, x19
    b.lo .Nstream_short
    bl .Nstream_mask
    mov x10, #64
    sub x10, x10, x9
    lsr x26, x11, x10
    cbnz x26, .Nstream_line
    b .Nstream_end
.Nstream_short:
    mov x26, #0
    mov x10, #0
1:  ldrb w11, [x25, x10]
    cmp w11, #10
    cset x11, eq
    lsl x11, x11, x10
    orr x26, x26, x11
    add x10, x10, #1
    cmp x10, x9
    b.lo 1b
    cbz x26, .Nstream_end

.Nstream_line:
    rbit x9, x26
    clz x9, x9
    sub x10, x26, #1
    and x26, x26, x10
    add x9, x25, x9                // the LF
    sub x10, x9, x20
    stp x10, x20, [sp, #16]
    add x20, x9, #1
    add x28, x28, #1
    add x0, sp, #24
    orr x0, x0, #0x8000000000000000
    mov x1, x23
    mov x2, x27
    mov x15, x24
    ldr x16, [x24]
    blr x16
    ldp x9, x10, [x0]
    cbnz x10, .Nstream_failed
    cbnz x27, .Nstream_batch
.Nstream_more:
    cbz x9, .Nstream_stopped
    cbnz x26, .Nstream_line
    b .Nstream_next
.Nstream_stopped:
    mov x0, #0
    b .Nstream_finish

// The error leaves through the same constructor as the ? operator. Only
// lines that were handed over before this one move cursor[0].
.Nstream_failed:
    ldr x9, [x22, #8]
    add x9, x9, x28
    str x9, [x22, #8]
    cmp x28, #1
    b.eq 1f
    ldr x9, [sp, #24]
    sub x9, x9, x19
    str x9, [x22]
1:  mov x0, x10
    mov x1, #0
    bl .Nstream_restore
    b vc_failure_value

// Write full batches. A write error ends the walk like a stop.
.Nstream_batch:
    ldr x10, [x27]
    cmp x10, #32, lsl #12
    b.lo .Nstream_more
    stp x9, xzr, [sp, #-16]!
    ldr x0, [sp, #56]
    mov x1, x27
    bl .Nstream_emit
    ldp x9, x10, [sp], #16
    str x0, [x22, #16]
    cbz x0, .Nstream_more
    b .Nstream_stopped

// Restore everything .Nstream_lines saved. Keeps x0 and x1.
.Nstream_restore:
    mov x9, x30
    ldp x27, x28, [sp, #112]
    ldp x25, x26, [sp, #96]
    ldp x23, x24, [sp, #80]
    ldp x21, x22, [sp, #64]
    ldp x19, x20, [sp, #48]
    ldp x29, x30, [sp], #128
    br x9

// One bit in x11 for every LF in the 64 bytes at x10. Keeps x9.
.Nstream_mask:
    ldp q0, q1, [x10]
    ldp q2, q3, [x10, #32]
    movi v4.16b, #10
    mov x11, #0x0201
    movk x11, #0x0804, lsl #16
    movk x11, #0x2010, lsl #32
    movk x11, #0x8040, lsl #48
    dup v5.2d, x11
    cmeq v0.16b, v0.16b, v4.16b
    cmeq v1.16b, v1.16b, v4.16b
    cmeq v2.16b, v2.16b, v4.16b
    cmeq v3.16b, v3.16b, v4.16b
    and v0.16b, v0.16b, v5.16b
    and v1.16b, v1.16b, v5.16b
    and v2.16b, v2.16b, v5.16b
    and v3.16b, v3.16b, v5.16b
    addp v0.16b, v0.16b, v1.16b
    addp v2.16b, v2.16b, v3.16b
    addp v0.16b, v0.16b, v2.16b
    addp v0.16b, v0.16b, v0.16b
    fmov x11, d0
    ret

// streamEmit(fd, out): write straight from the vector's storage, which has
// its capacity at -8 like any byte buffer. After a short or failed write
// keep the rest at the front. The Vela body repeats the write, waits for a
// nonblocking stream and reports errors.
.Nstream_emit:
    tbnz x1, #63, .Nstream_emit_body
    ldp x9, x10, [x1]
    cmp x9, x10
    b.hi .Nstream_emit_body
    cbz x9, .Nstream_emit_body
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    str x19, [sp, #32]
    mov x19, #0                    // bytes written
.Nstream_write:
    ldp x0, x1, [sp, #16]
    ldr x3, [x1]
    ldr x1, [x1, #16]
    mov x2, x19
    sub x3, x3, x19
    bl vc_osFileWrite
    cmn x0, #4                     // EINTR
    b.eq .Nstream_write
    cmp x0, #0
    b.le .Nstream_keep
    add x19, x19, x0
    ldr x1, [sp, #24]
    ldr x3, [x1]
    cmp x19, x3
    b.lo .Nstream_write
    str xzr, [x1]
    mov x0, #0
    ldr x19, [sp, #32]
    ldp x29, x30, [sp], #48
    ret
.Nstream_keep:
    ldr x1, [sp, #24]
    ldp x3, x4, [x1]
    ldr x4, [x1, #16]
    sub x3, x3, x19
    str x3, [x1]
    add x5, x4, x19
    mov x0, x4
    mov x1, x5
    mov x2, x3
    bl .Kcopy                      // forward, so the overlap is safe
    ldp x0, x1, [sp, #16]
    ldr x19, [sp, #32]
    ldp x29, x30, [sp], #48
    b .Nstream_emit_body

// put(out, data): one capacity check and a bounded copy. Growth doubles
// like push. The stack roots both owners while vc_bytes may collect.
.Nstream_put:
    tbnz x0, #63, .Nstream_put_body
    and x9, x1, #0x7fffffffffffffff
    ldur x2, [x9, #-8]
    tbz x1, #63, 1f
    ldr x9, [x9]
1:  cbz x2, .Nstream_put_done
    ldr x10, [x0]                   // see the pair loads in assembly.vel
    ldr x11, [x0, #8]
    adds x12, x10, x2
    b.cs .Nstream_put_body
    cmp x12, x11
    b.hi .Nstream_put_grow
.Nstream_put_copy:
    ldr x3, [x0, #16]
    add x3, x3, x10
    str x12, [x0]
// Copy x2 > 0 bytes from x9 to x3. The ranges are distinct.
    cmp x2, #16
    b.lo .Nstream_put_small
    add x4, x9, x2
    add x5, x3, x2
    ldr q1, [x4, #-16]             // the last 16 bytes, which may overlap
1:  ldr q0, [x9], #16
    str q0, [x3], #16
    sub x2, x2, #16
    cmp x2, #16
    b.hi 1b
    str q1, [x5, #-16]
    ret
.Nstream_put_small:
    tbz x2, #3, 1f
    ldr x4, [x9], #8
    str x4, [x3], #8
1:  tbz x2, #2, 1f
    ldr w4, [x9], #4
    str w4, [x3], #4
1:  tbz x2, #1, 1f
    ldrh w4, [x9], #2
    strh w4, [x3], #2
1:  tbz x2, #0, .Nstream_put_done
    ldrb w4, [x9]
    strb w4, [x3]
.Nstream_put_done:
    ret
.Nstream_put_grow:
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    mov x0, x11
    cbnz x0, 1f
    mov x0, #8
1:  cmp x0, x12
    b.hs 2f
    adds x0, x0, x0
    b.cs 3f                        // b.cond reaches 1 MiB, b 128 MiB
    b 1b
2:  bl vc_bytes
    ldr x4, [sp, #16]              // the header
    ldp x2, x5, [x4]
    ldr x9, [x4, #16]
    ldur x5, [x0, #-8]
    stp x5, x0, [x4, #8]
    mov x1, x9
    bl .Kcopy
    ldp x0, x1, [sp, #16]
    ldp x29, x30, [sp], #32
    b .Nstream_put
3:  b vc_trap

// streamClone(input, to): share storage on APFS through fclonefileat and
// return the open copy. A clone inherits mode, times, flags and extended
// attributes, and copy promises contents alone. So refuse a file with flags
// or attributes, then narrow the mode and touch the times. Provenance is the
// tag macOS puts on every file itself. The Vela body's refusal sends copy to
// the ordinary loop, and nothing exists at that point.
// Stack: 0 input, 8 new descriptor, 16 path, 1040 stat, 1184 names.
.Nstream_clone:
    lsr x9, x0, #31
    cbnz x9, .Nstream_clone_body
    ldur x9, [x1, #-8]
    sub x10, x9, #1
    cmp x10, #1022
    b.hi .Nstream_clone_body
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    sub sp, sp, #1264
    str x0, [sp]
    add x10, sp, #16
    strb wzr, [x10, x9]
1:  sub x9, x9, #1
    ldrb w11, [x1, x9]
    cbz w11, .Nstream_clone_refuse
    strb w11, [x10, x9]
    cbnz x9, 1b
    add x1, sp, #1040
    bl _fstat
    cbnz w0, .Nstream_clone_refuse
    ldrh w9, [sp, #1044]
    and w10, w9, #0xf000
    cmp w10, #0x8000               // a regular file
    b.ne .Nstream_clone_refuse
    tbz w9, #8, .Nstream_clone_refuse  // that its owner can open again
    ldr w9, [sp, #1156]
    cbnz w9, .Nstream_clone_refuse
    ldr x0, [sp]
    add x1, sp, #1184
    mov x2, #64
    mov x3, #0
    bl _flistxattr
    cbz x0, .Nstream_clone_plain
    cmp x0, #21
    b.ne .Nstream_clone_refuse
    adrp x9, .Nstream_provenance
    add x9, x9, :lo12:.Nstream_provenance
    add x16, sp, #1184
    ldp x10, x11, [x9]
    ldur x12, [x9, #13]
    ldp x13, x14, [x16]
    ldur x15, [x16, #13]
    cmp x10, x13
    ccmp x11, x14, #0, eq
    ccmp x12, x15, #0, eq
    b.ne .Nstream_clone_refuse
.Nstream_clone_plain:
    ldr x0, [sp]
    mov x1, #-2                    // AT_FDCWD
    add x2, sp, #16
    mov x3, #2                     // CLONE_NOOWNERCOPY
    bl _fclonefileat
    cbnz w0, .Nstream_clone_refuse
    add x0, sp, #16
    mov w1, #0x104                 // NOFOLLOW | NONBLOCK
    movk w1, #0x100, lsl #16       // CLOEXEC
    bl _open
    str x0, [sp, #8]
    tbnz w0, #31, .Nstream_clone_unlink
    mov w1, #384                   // 0600
    bl _fchmod
    cbnz w0, .Nstream_clone_close
    ldr x0, [sp, #8]
    mov x1, #0
    bl _futimes
    cbnz w0, .Nstream_clone_close
    ldr w0, [sp, #8]
    mov sp, x29
    ldp x29, x30, [sp], #32
    ret
.Nstream_clone_close:
    ldr x0, [sp, #8]
    bl _close
.Nstream_clone_unlink:
    add x0, sp, #16
    bl _unlink
.Nstream_clone_refuse:
    mov sp, x29
    ldp x0, x1, [sp, #16]
    ldp x29, x30, [sp], #32
    b .Nstream_clone_body

.section .rodata
.p2align 3
.Nstream_provenance:
    .ascii "com.apple.provenance"
    .byte 0
.text

// drain(out, least) usually finds too little to write.
.p2align 4
.Nstream_drain:
    ldr x9, [x0]
    cbz x9, 1f
    cmp x9, x1
    b.hs .Nstream_drain_body
1:
    adrp x0, .Vsmall
    add x0, x0, :lo12:.Vsmall
    ret

// builder.appendU64(out, value): up to three groups of eight digits. One
// register holds a group, which splits into fours, pairs and digits with a
// multiplication by a reciprocal at each step. Paul Khuong describes the
// method in "How to print integers really fast" (2017). The Vela body grows
// a full vector.
.p2align 4
.Nstream_decimal:
    ldr x9, [x0]
    ldr x10, [x0, #8]
    subs x10, x10, x9
    b.lo .Nstream_decimal_body
    cmp x10, #20
    b.lo .Nstream_decimal_body
    ldr x10, [x0, #16]
    add x11, x10, x9
    mov x9, #0                      // groups after this one
    mov x2, #0x0100000000000000     // keeps the last digit of a zero
    mov w12, #0xe100
    movk w12, #0x05f5, lsl #16      // 100,000,000
    cmp x1, x12
    b.hs .Nstream_long
.Nstream_group:
    mov w14, #0x8bad
    movk w14, #0x68db, lsl #16      // ceil(2^44 / 10,000)
    umull x13, w1, w14
    lsr x13, x13, #44
    mov w14, #10000
    msub w1, w13, w14, w1
    orr x13, x13, x1, lsl #32
    mov w14, #10486                 // ceil(2^20 / 100)
    mul x15, x13, x14
    lsr x15, x15, #20
    and x15, x15, #0x0000007f0000007f
    mov w14, #100
    msub x13, x15, x14, x13
    orr x13, x15, x13, lsl #16
    mov w14, #103                   // ceil(2^10 / 10)
    mul x15, x13, x14
    lsr x15, x15, #10
    and x15, x15, #0x000f000f000f000f
    mov w14, #10
    msub x13, x15, x14, x13
    orr x13, x15, x13, lsl #8       // the first digit is the low byte
    orr x14, x13, x2
    rbit x14, x14
    clz x14, x14
    and x14, x14, #56               // bits of leading zeros
    orr x13, x13, #0x3030303030303030
    lsr x13, x13, x14
    str x13, [x11], #8
    sub x11, x11, x14, lsr #3
    cbnz x9, .Nstream_following
    sub x9, x11, x10
    str x9, [x0]
    ret
.Nstream_following:
    subs x9, x9, #1
    csel x1, x4, x3, eq
    mov x2, #1                      // later groups keep their zeros
    b .Nstream_group
.Nstream_long:
    udiv x13, x1, x12
    msub x4, x13, x12, x1           // the last eight digits
    mov x1, x13
    mov x9, #1
    cmp x13, x12
    b.lo .Nstream_group
    udiv x1, x13, x12
    msub x3, x1, x12, x13           // the eight before them
    mov x9, #2
    b .Nstream_group
