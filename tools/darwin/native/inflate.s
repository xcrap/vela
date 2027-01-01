// The middle of a DEFLATE stream for the flate module. See search.s for the
// kernel ABI and inflate.vel for the state words and the table entries.
//
// A step looks up one table entry and applies it without branching on what it
// holds. It stores the literals of the entry, copies 64 bytes for a match that
// may be empty, and selects the table for the next step. So literals, lengths
// and distances in any order cost no mispredicted branches. One compare sends
// every unusual entry to .Ninflate_rare.
//
// The state words, including the tables, may hold anything, because a program
// can write them. Every field of an entry has a fixed width, a table index has
// 11 bits, and every copy is checked against the start of the output. The
// margins at both ends cover the largest step, and longer copies check the
// room themselves. The kernel never reports an
// error. It stops before whatever it does not handle and leaves that to the
// Vela code, which starts from the same state.
//
// Near the end of the input the rest of it moves to the stack, with zeros
// behind it. A step there may use bits that do not exist. The next one
// notices, and returns to the state before it.
//
// hook user_9600_flate_inflateFast .Ninflate
.set Ninflate_s_phase, 8
.set Ninflate_s_bits, 16
.set Ninflate_s_in, 32
.set Ninflate_s_begin, 48
.set Ninflate_s_final, 56
.set Ninflate_s_length, 88
.set Ninflate_s_fixed, 144
.set Ninflate_s_joined, 152
.set Ninflate_s_mask, 160
.set Ninflate_s_counts, 2944
.set Ninflate_s_sorted, 3200
.set Ninflate_s_lit, 5760
.set Ninflate_s_dist, 22144
.set Ninflate_s_join, 38528
.set Ninflate_s_words, 6864
// Stack frame below the saved registers.
.set Ninflate_f_lens, 0                   // 288 literal and length code lengths
.set Ninflate_f_dists, 288                // 32 distance code lengths
.set Ninflate_f_spill, 320                // room for the longest repeat past the end
.set Ninflate_f_start, 464      // ip, bits and count at the block header
.set Ninflate_f_args, 488
.set Ninflate_f_order, 496      // 19 lengths for the code length code
.set Ninflate_f_quick, 528      // its 128 entries, symbol * 8 + length
.set Ninflate_f_count, 656      // 16 counters for each alphabet
.set Ninflate_f_next, 784       // 16 positions for each
.set Ninflate_f_codes, 912      // reversed codes, 288 and then 32 halfwords
.set Ninflate_f_seen, 1552       // next input at the last check for progress
.set Ninflate_f_bounced, 1560    // the input now ends in the frame
.set Ninflate_f_mark, 1568       // the state before the last careful step
.set Ninflate_f_input, 1616      // the end of the input, then zeros
.set Ninflate_f_size, 2256
.set Ninflate_room, 136          // two steps of 3 literals and 64 copied bytes

.section .rodata
.p2align 4
// Entries for each symbol, to which the code length is added.
.Ninflate_symbols:
.set Ninflate_i, 0
.rept 256
    .quad 0x7f00 + (Ninflate_i << 40)
    .set Ninflate_i, Ninflate_i + 1
.endr
    .quad 0x1ff3f80
.macro Ninflate_value base, extra, flag
    .quad \extra + \flag + ((63 - \extra) << 8) + (\base << 25)
.endm
.irp base, 3, 4, 5, 6, 7, 8, 9, 10
    Ninflate_value \base, 0, 64
.endr
.set Ninflate_width, 1
.rept 5
    .set Ninflate_i, 4
    .rept 4
    Ninflate_value ((Ninflate_i << Ninflate_width) + 3), Ninflate_width, 64
    .set Ninflate_i, Ninflate_i + 1
    .endr
    .set Ninflate_width, Ninflate_width + 1
.endr
    Ninflate_value 258, 0, 64
    .quad 0x1fe3f80, 0x1fe3f80
.Ninflate_distances:
.irp base, 1, 2, 3, 4
    Ninflate_value \base, 0, 0
.endr
.set Ninflate_width, 1
.rept 13
    Ninflate_value ((2 << Ninflate_width) + 1), Ninflate_width, 0
    Ninflate_value ((3 << Ninflate_width) + 1), Ninflate_width, 0
    .set Ninflate_width, Ninflate_width + 1
.endr
    .quad 0x1fe3f80, 0x1fe3f80
// Repeat the last d bytes over a vector, for d below 16.
.Ninflate_pattern:
    .fill 16, 1, 0
.set Ninflate_d, 1
.rept 15
    .set Ninflate_i, 0
    .rept 16
    .byte Ninflate_i % Ninflate_d
    .set Ninflate_i, Ninflate_i + 1
    .endr
    .set Ninflate_d, Ninflate_d + 1
.endr
// The largest multiple of d that fits into 16 bytes.
.Ninflate_stride:
    .byte 16, 16, 16, 15, 16, 15, 12, 14, 16, 9, 10, 11, 12, 13, 14, 15
.Ninflate_order:
    .byte 16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15

.text
// x0 state      x1 next input   x2 next output   x3 bits        x4 their count
// x5 literals   x6 distances    x7 table now     x8 index mask  x9 output start
// x10 last ip   x11 last op     x12 length whose distance follows
// x13 64        x14 first input  x28 where empty matches go
// x30 turns of the loop since the last check for progress
.macro Ninflate_step from, into, rare
    ldr x17, [x7, x16, lsl #3]
    neg w19, w17
    lsl x20, \from, x19
    lsr \into, \from, x17
    sub w4, w4, w17
    lsr x20, x20, #1
    lsr w19, w17, #8
    lsr x20, x20, x19
    ubfx x19, x17, #25, #15
    add x20, x20, x19               // match length or distance
    ubfx x21, x17, #16, #9
    add x21, x21, x12               // bytes to copy now
    lsr x22, x17, #40
    str w22, [x2]
    ubfx x22, x17, #14, #2
    add x2, x2, x22
    sub x23, x2, x9
    cmp x21, x20
    ccmp x21, x13, #2, ls
    ccmp x20, x23, #2, ls
    b.hi \rare
    sub x19, x2, x20
    cmp x21, #0
    csel x19, x28, x19, eq
    csel x22, x28, x2, eq
    ldp q0, q1, [x19]
    ldp q2, q3, [x19, #32]
    stp q0, q1, [x22]
    stp q2, q3, [x22, #32]
    add x2, x2, x21
    tst w17, #64
    csel x7, x6, x5, ne
    csel x12, x20, xzr, ne
.endm
// Branch if the steps so far used bits from behind the input.
.macro Ninflate_real otherwise
    sub x16, x1, x10
    and x19, x4, #63
    add x19, x19, #64
    cmp x19, x16, lsl #3
    b.lt \otherwise
.endm
.macro Ninflate_refill temp
    ldr \temp, [x1]
    lsl \temp, \temp, x4
    orr x3, x3, \temp
    ubfx \temp, x4, #3, #3
    sub x1, x1, \temp
    add x1, x1, #7
    orr w4, w4, #56
.endm

.p2align 4
.Ninflate:
    orr x9, x0, x2
    tbnz x9, #63, .Ninflate_body
    ldur x9, [x0, #-8]
    mov w10, #Ninflate_s_words
    cmp x9, x10
    b.lo .Ninflate_body
    and x11, x1, #0x7fffffffffffffff
    ldur x12, [x11, #-8]
    tbz x1, #63, 1f
    ldr x11, [x11]
1:  ldur x13, [x2, #-8]
    ldp x3, x4, [x0, #Ninflate_s_bits]
    ldp x5, x6, [x0, #Ninflate_s_in]
    ldr x7, [x0, #Ninflate_s_begin]
    ldr x14, [x0, #Ninflate_s_phase]
    cmp x4, #56
    b.hi .Ninflate_body
    cmp x5, x12
    b.hi .Ninflate_body
    cmp x6, x13
    b.hi .Ninflate_body
    cmp x7, x6
    b.hi .Ninflate_body
    cmp x14, #2
    b.eq 2f
    cmp x14, #1
    b.eq 1f
    cmp x14, #5
    b.ne .Ninflate_body
    ldr x15, [x0, #Ninflate_s_final]
    cbnz x15, .Ninflate_body
    b 2f
1:  cbnz x4, .Ninflate_body         // a stored block starts at a whole byte
    ldr x15, [x0, #Ninflate_s_length]
    cmp x15, #16, lsl #12
    b.hs .Ninflate_body             // its length is still to be read
    // Distinct arrays cannot overlap. Leave a caller that managed it to Vela.
2:  ldr x8, [x0, #Ninflate_s_mask]
    sub x15, x8, #255
    cmp x15, #2047 - 255
    b.ls 1f
    cmp x14, #2
    b.eq .Ninflate_body
    mov w8, #2047                   // no tables yet
1:  add x15, x11, x12
    add x16, x2, x13
    cmp x15, x2
    b.ls 3f
    cmp x16, x11
    b.hi .Ninflate_body
3:
.Ninflate_enter:
    stp x19, x20, [sp, #-96]!
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x30, [sp, #64]
    str x28, [sp, #80]
    sub sp, sp, #Ninflate_f_size
    str x2, [sp, #Ninflate_f_args]
    str xzr, [sp, #Ninflate_f_seen]
    str xzr, [sp, #Ninflate_f_bounced]
    mov x30, #0
    mov x17, x14
    mov x14, x11
    sub x10, x15, #8
    sub x11, x16, #Ninflate_room
    add x9, x2, x7
    add x2, x2, x6
    add x1, x14, x5
    mov x15, #-1
    lsl x15, x15, x4
    bic x3, x3, x15
    add x6, x0, #5, lsl #12
    add x6, x6, #Ninflate_s_dist - 20480
    add x5, x0, #1, lsl #12
    add x5, x5, #Ninflate_s_lit - 4096
    ldr x16, [x0, #Ninflate_s_joined]
    cmp x16, #1
    b.ne 4f
    add x5, x0, #9, lsl #12
    add x5, x5, #Ninflate_s_join - 36864
4:  mov x13, #64
    add x28, sp, #Ninflate_f_count
    mov x12, #0
    mov x7, x5
    cmp x17, #5
    b.eq .Ninflate_block
    cmp x17, #1
    b.eq .Ninflate_stored_rest

// Refill first where a long code may have left fewer than 11 bits.
.Ninflate_again:
    cmp x1, x10
    ccmp x2, x11, #2, ls
    b.hi .Ninflate_tail
    Ninflate_refill x15
.p2align 5
.Ninflate_loop:
    // Two steps take at most 45 bits, so the next index is ready before the
    // refill that follows it.
    and x16, x3, x8
    add x30, x30, #1
    cmp x1, x10
    ccmp x2, x11, #2, ls
    ccmp x30, x8, #2, ls
    b.hi .Ninflate_pause
    Ninflate_refill x15
    Ninflate_step x3, x15, .Ninflate_rare1
    and x16, x15, x8
    Ninflate_step x15, x3, .Ninflate_rare2
    b .Ninflate_loop

// A forged table can hold entries that take no bits and give no bytes. Real
// codes always move the input during this many turns.
.Ninflate_pause:
    cmp x30, x8
    b.ls .Ninflate_tail
    ldr x16, [sp, #Ninflate_f_seen]
    cmp x16, x1
    b.eq .Ninflate_stop
    str x1, [sp, #Ninflate_f_seen]
    mov x30, #0
    b .Ninflate_loop

// Take one step at a time near the end of either buffer.
.Ninflate_tail:
    Ninflate_real .Ninflate_rewind
    cmp x1, x10
    b.ls 1f
    ldr x16, [sp, #Ninflate_f_bounced]
    cbnz x16, 1f
    bl .Ninflate_bounce
1:  add x16, sp, #Ninflate_f_mark
    stp x1, x2, [x16]
    stp x3, x4, [x16, #16]
    stp x7, x12, [x16, #32]
    Ninflate_refill x15
    mov x15, x3
    and x16, x15, x8
    add x19, x11, #Ninflate_room - 68
    cmp x2, x19
    b.hi .Ninflate_close
    Ninflate_step x15, x3, .Ninflate_rare2
    tst w17, #63
    b.ne .Ninflate_tail
.Ninflate_rewind:
    add x16, sp, #Ninflate_f_mark
    ldp x1, x2, [x16]
    ldp x3, x4, [x16, #16]
    ldp x7, x12, [x16, #32]
    b .Ninflate_stop

// The same step where 64 bytes may not fit. It stores what the entry holds.
.Ninflate_close:
    ldr x17, [x7, x16, lsl #3]
    sub w4, w4, w17
    lsr x3, x15, x17
    mov x22, #0
    ubfx x16, x17, #16, #9
    cmp w16, #509
    b.hs .Ninflate_special
    tst w17, #63
    b.eq .Ninflate_rewind
    neg w19, w17
    lsl x20, x15, x19
    lsr x20, x20, #1
    lsr w19, w17, #8
    lsr x20, x20, x19
    ubfx x19, x17, #25, #15
    add x20, x20, x19
    add x21, x16, x12
    ubfx x23, x17, #14, #2
    add x19, x11, #Ninflate_room
    sub x19, x19, x2
    cmp x23, x19
    b.hi .Ninflate_undo
    lsr x24, x17, #40
    mov x22, x23
    cbz x23, 2f
1:  strb w24, [x2], #1
    lsr x24, x24, #8
    subs x23, x23, #1
    b.ne 1b
2:  cbnz x21, .Ninflate_rare
    tst w17, #64
    csel x7, x6, x5, ne
    csel x12, x20, xzr, ne
    b .Ninflate_tail

// Move the rest of the input, at most 334 bytes, to the frame. First return
// the whole bytes in the bit buffer, since a stored block may start in them.
// Uses x15 to x17, x19 and v0 to v3, and restarts the count of turns.
.Ninflate_bounce:
    and x4, x4, #63
    lsr x16, x4, #3
    sub x17, x1, x14
    cmp x16, x17
    csel x16, x16, x17, lo
    sub x1, x1, x16
    sub x4, x4, x16, lsl #3
    mov x16, #-1
    lsl x16, x16, x4
    bic x3, x3, x16
    add x15, sp, #Ninflate_f_input
    movi v0.2d, #0
    mov x16, x15
    mov w17, #640
1:  stp q0, q0, [x16], #32
    stp q0, q0, [x16], #32
    subs w17, w17, #64
    b.ne 1b
    sub x14, x1, x14
    sub x14, x15, x14               // keeps x1 - x14 as it was
    sub x16, x10, x1
    add x16, x16, #8
    add x10, x15, x16
    sub x10, x10, #8
    mov x17, x15
    subs x16, x16, #16
    b.lo 3f
2:  ldr q0, [x1], #16
    str q0, [x17], #16
    subs x16, x16, #16
    b.hs 2b
3:  adds x16, x16, #16
    b.eq 5f
4:  ldrb w19, [x1], #1
    strb w19, [x17], #1
    subs x16, x16, #1
    b.ne 4b
5:  mov x1, x15
    mov x16, #1
    str x16, [sp, #Ninflate_f_bounced]
    mov x17, x30
    mov x30, #0
    br x17

// Here x17 is the entry, x20 its value, x21 the bytes to copy and x22 the
// number of literals. Keep the earlier bits in x15 and the later ones in x3.
.Ninflate_rare1:
    mov x16, x3
    mov x3, x15
    mov x15, x16
.Ninflate_rare2:
    ubfx w16, w17, #16, #9
    cmp w16, #509
    b.hs .Ninflate_special
.Ninflate_rare:
    tbnz w17, #6, .Ninflate_early
    sub x23, x2, x9
    cmp x20, x23
    b.hi .Ninflate_undo             // reaches before the output
    cbz x20, .Ninflate_undo
    cmp x21, #258
    b.hi .Ninflate_undo
    add x16, x11, #Ninflate_room
    sub x16, x16, x2
    cmp x21, x16
    b.hi .Ninflate_undo             // Vela fills what is left
    sub x19, x2, x20
    add x24, x2, x21
    add x26, x21, #32
    cmp x26, x16
    b.hi .Ninflate_exact
    cmp x20, #16
    b.lo .Ninflate_repeat
    cmp x20, #32
    b.lo 2f
1:  ldp q0, q1, [x19], #32
    stp q0, q1, [x2], #32
    cmp x2, x24
    b.lo 1b
    b 3f
2:  ldr q0, [x19], #16
    str q0, [x2], #16
    cmp x2, x24
    b.lo 2b
3:  mov x2, x24
    mov x12, #0
    mov x7, x5
    b .Ninflate_again
.Ninflate_repeat:
    adrp x16, .Ninflate_pattern
    add x16, x16, :lo12:.Ninflate_pattern
    ldr q1, [x16, x20, lsl #4]
    add x16, x16, #256
    ldrb w16, [x16, x20]
    ldr q0, [x19]
    tbl v0.16b, {v0.16b}, v1.16b
4:  str q0, [x2]
    add x2, x2, x16
    cmp x2, x24
    b.lo 4b
    b 3b

// A copy that ends close to the end of the output.
.Ninflate_exact:
    cmp x20, #16
    b.lo 2f
    subs x21, x21, #16
    b.lo 2f
1:  ldr q0, [x19], #16
    str q0, [x2], #16
    subs x21, x21, #16
    b.hs 1b
2:  cmp x2, x24
    b.eq 4f
3:  ldrb w16, [x19], #1
    strb w16, [x2], #1
    cmp x2, x24
    b.ne 3b
4:  mov x12, #0
    mov x7, x5
    b .Ninflate_again

// A length near the start of the output is larger than the output so far.
.Ninflate_early:
    cbnz x21, .Ninflate_undo
    mov x12, x20
    mov x7, x6
    b .Ninflate_again

.Ninflate_special:
    cmp w16, #510
    b.eq .Ninflate_undo             // an invalid code
    b.hi .Ninflate_end
    // A code of 12 to 15 bits. Compare it with the last code of each length,
    // both aligned to 15 bits with the first bit highest.
    sub x2, x2, x22
    mov x22, #0
    and w16, w17, #63
    add w4, w4, w16
    ubfx w4, w4, #0, #6
    cmp w4, #15
    b.lo .Ninflate_undo_bits
    add x19, x0, #Ninflate_s_counts
    add x20, x0, #Ninflate_s_sorted
    adrp x25, .Ninflate_symbols
    add x25, x25, :lo12:.Ninflate_symbols
    mov w26, #288
    cmp x7, x5
    b.eq 1f
    add x19, x19, #128
    add x20, x20, #2304
    add x25, x25, #2304
    mov w26, #32
1:  mov x16, #0                     // code
    mov x23, #0                     // first code of this length
    mov x24, #0                     // symbols before it
    mov x21, x15
    mov w22, #1
2:  and x17, x21, #1
    lsr x21, x21, #1
    orr x16, x17, x16, lsl #1
    ldr x17, [x19, x22, lsl #3]
    sub x27, x16, x23
    cmp x27, x17
    b.lo 3f
    add x24, x24, x17
    add x23, x23, x17
    lsl x23, x23, #1
    add w22, w22, #1
    cmp w22, #15
    b.ls 2b
    mov x22, #0
    b .Ninflate_undo_bits
3:  add x24, x24, x27
    cmp x24, x26
    b.hs 4f
    ldr x24, [x20, x24, lsl #3]
    cmp x24, x26
    b.hs 4f
    ldr x17, [x25, x24, lsl #3]
    add x17, x17, x22
    // Redo the step with this entry. The general path takes any value.
    neg w19, w17
    lsl x20, x15, x19
    lsr x3, x15, x17
    sub w4, w4, w17
    lsr x20, x20, #1
    lsr w19, w17, #8
    lsr x20, x20, x19
    ubfx x19, x17, #25, #15
    add x20, x20, x19
    ubfx x16, x17, #16, #9
    cmp w16, #510
    mov x22, #0
    b.eq .Ninflate_undo
    b.hi .Ninflate_end
    add x21, x16, x12
    tbz w17, #14, 5f
    add x16, x11, #Ninflate_room
    cmp x2, x16
    b.hs .Ninflate_undo
    lsr x22, x17, #40
    strb w22, [x2], #1
    mov x22, #1
5:  tbnz w17, #6, .Ninflate_early
    cbnz x21, .Ninflate_rare
    cbnz x12, .Ninflate_undo
    mov x7, x5
    b .Ninflate_again
4:  mov x22, #0
    b .Ninflate_undo_bits

// Stop before the entry in x17 and let the Vela code judge it.
.Ninflate_undo:
    add w4, w4, w17
.Ninflate_undo_bits:
    sub x2, x2, x22
    mov x3, x15
.Ninflate_stop:
    mov x15, #2
    mov x16, #3
    cmp x7, x5
    csel x15, x15, x16, eq
.Ninflate_leave:
    // Put whole bytes back, as far as they come from this input.
    ubfx x4, x4, #0, #6
    lsr x16, x4, #3
    sub x17, x1, x14
    cmp x16, x17
    csel x16, x16, x17, lo
    sub x1, x1, x16
    sub x4, x4, x16, lsl #3
    mov x16, #-1
    lsl x16, x16, x4
    bic x3, x3, x16
    ldr x16, [sp, #Ninflate_f_args]
    sub x1, x1, x14
    sub x2, x2, x16
    str x15, [x0, #Ninflate_s_phase]
    stp x3, x4, [x0, #Ninflate_s_bits]
    stp x1, x2, [x0, #Ninflate_s_in]
    str x12, [x0, #Ninflate_s_length]
    add sp, sp, #Ninflate_f_size
    ldp x21, x22, [sp, #16]
    ldp x23, x24, [sp, #32]
    ldp x25, x26, [sp, #48]
    ldp x27, x30, [sp, #64]
    ldr x28, [sp, #80]
    ldp x19, x20, [sp], #96
    ret

// The block ended. Start the next one here if its header is complete.
.Ninflate_end:
    cbnz x12, .Ninflate_undo        // a length without a distance
    Ninflate_real .Ninflate_undo
    ldr x16, [x0, #Ninflate_s_final]
    cbnz x16, .Ninflate_wait
.Ninflate_block:
    // The longest header has 2286 bits. Allow for the reads past its end.
    sub x16, x10, x1
    cmp x16, #320
    b.ge 1f
    ldr x16, [sp, #Ninflate_f_bounced]
    cbnz x16, 1f
    bl .Ninflate_bounce
1:  stp x1, x3, [sp, #Ninflate_f_start]
    str x4, [sp, #Ninflate_f_start + 16]
    Ninflate_refill x15
    ubfx x16, x3, #1, #2
    cmp w16, #2
    b.ne .Ninflate_simple
    ubfx x24, x3, #3, #5
    add x24, x24, #257              // literal and length codes
    ubfx x25, x3, #8, #5
    add x25, x25, #1                // distance codes
    ubfx x26, x3, #13, #4
    add x26, x26, #4                // code length codes
    cmp x24, #286
    ccmp x25, #30, #2, ls
    b.hi .Ninflate_wait_header
    movi v0.2d, #0
    stp q0, q0, [sp, #Ninflate_f_order]
    stp q0, q0, [sp, #Ninflate_f_count]
    add x19, sp, #Ninflate_f_order
    adrp x20, .Ninflate_order
    add x20, x20, :lo12:.Ninflate_order
    // The first of these lengths still fits into the bits at hand.
    ubfx x21, x3, #17, #3
    ldrb w22, [x20], #1
    strb w21, [x19, x22]
    lsr x3, x3, #20
    sub w4, w4, #20
    Ninflate_refill x15
    sub w26, w26, #1
1:  and w21, w3, #7
    lsr x3, x3, #3
    sub w4, w4, #3
    ldrb w22, [x20], #1
    strb w21, [x19, x22]
    subs w26, w26, #1
    b.ne 1b
    // Count them, check that the code is complete and place the codes.
    add x20, sp, #Ninflate_f_count
    mov w21, #0
2:  ldrb w22, [x19, x21]
    ldrh w23, [x20, x22, lsl #1]
    add w23, w23, #1
    strh w23, [x20, x22, lsl #1]
    add w21, w21, #1
    cmp w21, #19
    b.ne 2b
    strh wzr, [x20]
    mov w21, #1
    mov w22, #0
    add x23, sp, #Ninflate_f_next
3:  lsl w22, w22, #1
    strh w22, [x23, x21, lsl #1]
    ldrh w26, [x20, x21, lsl #1]
    add w22, w22, w26
    add w21, w21, #1
    cmp w21, #8
    b.ne 3b
    cmp w22, #128
    b.ne .Ninflate_wait_header
    add x20, sp, #Ninflate_f_quick
    mov w21, #0
4:  ldrb w22, [x19, x21]
    cbz w22, 6f
    ldrh w26, [x23, x22, lsl #1]
    add w27, w26, #1
    strh w27, [x23, x22, lsl #1]
    rbit w26, w26
    neg w27, w22
    lsr w26, w26, w27
    mov w27, #1
    lsl w27, w27, w22
    orr w22, w22, w21, lsl #3
5:  and w16, w26, #127
    strb w22, [x20, x16]
    add w26, w26, w27
    cmp w26, #128
    b.lo 5b
6:  add w21, w21, #1
    cmp w21, #19
    b.ne 4b

    // Read both sets of code lengths. Each symbol takes at most 14 bits.
    add x19, sp, #Ninflate_f_lens
    add x26, x24, x25
    mov x21, #0
.Ninflate_lengths:
    Ninflate_refill x15
    and x22, x3, #127
    ldrb w22, [x20, x22]
    and w23, w22, #7
    lsr x3, x3, x23
    sub w4, w4, w23
    lsr w22, w22, #3
    cmp w22, #16
    b.hs 1f
    strb w22, [x19, x21]
    add x21, x21, #1
    cmp x21, x26
    b.lo .Ninflate_lengths
    b .Ninflate_read
1:  b.eq 2f
    movi v0.2d, #0
    cmp w22, #17
    and w23, w3, #7
    add w23, w23, #3
    mov w27, #3
    b.eq 3f
    and w23, w3, #127
    add w23, w23, #11
    mov w27, #7
    b 3f
2:  cbz x21, .Ninflate_wait_header
    add x23, x19, x21
    ldurb w23, [x23, #-1]
    dup v0.16b, w23
    and w23, w3, #3
    add w23, w23, #3
    mov w27, #2
3:  lsr x3, x3, x27
    sub w4, w4, w27
    add x22, x19, x21
    add x21, x21, x23
    cmp x21, x26
    b.hi .Ninflate_wait_header
    str q0, [x22]
    cmp w23, #16
    b.ls 4f
    stp q0, q0, [x22, #16]
    stp q0, q0, [x22, #48]
    stp q0, q0, [x22, #80]
    stp q0, q0, [x22, #112]
4:  cmp x21, x26
    b.lo .Ninflate_lengths
.Ninflate_read:
    Ninflate_real .Ninflate_wait_header
    add x19, sp, #Ninflate_f_lens
    ldrb w22, [x19, #256]
    cbz w22, .Ninflate_wait_header
    // Move the distance lengths to their own 32 bytes and clear the rest.
    add x22, x19, x24
    ldp q0, q1, [x22]
    movi v2.2d, #0
    stp q2, q2, [x22]
    add x22, x19, #Ninflate_f_dists
    stp q0, q1, [x22]
    add x22, x22, x25
    stp q2, q2, [x22]
    str xzr, [x0, #Ninflate_s_fixed]
.Ninflate_codes:
    // Once the lengths are in place, these tables replace the earlier ones.
    str xzr, [x0, #Ninflate_s_joined]
    str xzr, [x0, #Ninflate_s_mask]
    bl .Ninflate_tally
    add x25, sp, #Ninflate_f_count
    add x26, sp, #Ninflate_f_next
    add x21, x0, #Ninflate_s_counts
    mov x27, #8
    bl .Ninflate_space
    cbnz w16, .Ninflate_wait_header
    add x25, x25, #64
    add x26, x26, #64
    add x21, x21, #128
    bl .Ninflate_space
    cbnz w16, .Ninflate_wait_header
    // A short input does not repay tables beyond its longest code. Nothing
    // needs fewer than 8 bits, and longer codes than 11 are rare.
    mov w21, #11
    sub x16, x10, x1
    cmp x16, #2048
    ccmp x27, x21, #2, lt
    csel x21, x27, x21, lo
    mov x8, #-1
    lsl x8, x8, x21
    mvn x8, x8
    str x8, [x0, #Ninflate_s_mask]
    add x19, sp, #Ninflate_f_lens
    adrp x20, .Ninflate_symbols
    add x20, x20, :lo12:.Ninflate_symbols
    add x22, x0, #Ninflate_s_sorted
    add x23, x0, #1, lsl #12
    add x23, x23, #Ninflate_s_lit - 4096
    mov x24, #288
    add x8, sp, #Ninflate_f_codes
    add x25, sp, #Ninflate_f_count
    add x26, sp, #Ninflate_f_next
    bl .Ninflate_table
    add x19, sp, #Ninflate_f_dists
    add x20, x20, #2304
    add x22, x0, #4064
    add x22, x22, #Ninflate_s_sorted + 2304 - 4064
    mov x23, x6
    mov x24, #32
    add x8, x8, #576
    add x25, sp, #Ninflate_f_count + 64
    add x26, sp, #Ninflate_f_next + 64
    bl .Ninflate_table
    add x5, x0, #1, lsl #12
    add x5, x5, #Ninflate_s_lit - 4096
    sub x16, x10, x1
    cmp x16, #2048
    b.lt 1f
    bl .Ninflate_join
1:  ldr x8, [x0, #Ninflate_s_mask]
    mov x30, #0
    // The header is valid. Only now commit to this block.
    ldr x16, [sp, #Ninflate_f_start + 8]
    ldr x15, [sp, #Ninflate_f_start + 16]
    ldr x17, [sp, #Ninflate_f_start]
    ldr x17, [x17]
    lsl x17, x17, x15
    orr x16, x16, x17
    and x16, x16, #1
    str x16, [x0, #Ninflate_s_final]
    mov x12, #0
    mov x7, x5
    b .Ninflate_again

// Copy a stored block as far as both buffers go.
.Ninflate_stored_rest:
    mov x19, x1
    ldr x16, [x0, #Ninflate_s_length]
    b 1f
.Ninflate_stored:
    and x4, x4, #63
    sub x4, x4, #3
    and x21, x3, #1
    lsr x3, x3, #3
    and x15, x4, #7
    sub x4, x4, x15
    lsr x3, x3, x15
    and x16, x3, #65535
    ubfx x17, x3, #16, #16
    eor x17, x17, x16
    mov w19, #65535
    cmp x17, x19
    b.ne .Ninflate_wait_header
    sub x4, x4, #32
    sub x19, x1, x4, lsr #3         // where the data starts
    add x17, x10, #8
    cmp x19, x17
    b.hi .Ninflate_wait_header
    // A forged state can hold more bits than the header takes.
    ldr x17, [sp, #Ninflate_f_bounced]
    cmp x17, #0
    add x17, sp, #Ninflate_f_input
    csel x17, x17, x14, ne
    cmp x19, x17
    b.lo .Ninflate_wait_header
    str x21, [x0, #Ninflate_s_final]
1:  mov x3, #0
    mov x4, #0
    add x17, x10, #8
    sub x17, x17, x19
    cmp x16, x17
    csel x20, x16, x17, lo
    add x17, x11, #Ninflate_room
    sub x17, x17, x2
    cmp x20, x17
    csel x20, x20, x17, lo
    sub x12, x16, x20               // what remains for later
    add x1, x19, x20
    subs x20, x20, #64
    b.lo 3f
2:  ldp q0, q1, [x19], #32
    ldp q2, q3, [x19], #32
    stp q0, q1, [x2], #32
    stp q2, q3, [x2], #32
    subs x20, x20, #64
    b.hs 2b
3:  adds x20, x20, #64
    b.eq 6f
    cmp x20, #16
    b.lo 5f
4:  ldr q0, [x19], #16
    str q0, [x2], #16
    sub x20, x20, #16
    cmp x20, #16
    b.hs 4b
    cbz x20, 6f
5:  ldrb w17, [x19], #1
    strb w17, [x2], #1
    subs x20, x20, #1
    b.ne 5b
6:  mov x15, #1
    cbnz x12, .Ninflate_leave
    ldr x16, [x0, #Ninflate_s_final]
    cbnz x16, .Ninflate_wait
    b .Ninflate_block

.Ninflate_simple:
    cmp w16, #1
    b.lo .Ninflate_stored
    b.hi .Ninflate_wait_header      // an error
    lsr x3, x3, #3
    sub w4, w4, #3
    Ninflate_real .Ninflate_wait_header
    ldr x16, [x0, #Ninflate_s_fixed]
    cmp x16, #1
    b.ne 1f
    ldr x16, [x0, #Ninflate_s_mask]
    sub x17, x16, #255
    cmp x17, #2047 - 255
    b.hi 1f
    mov x8, x16
    ldr x16, [sp, #Ninflate_f_start + 8]
    ldr x15, [sp, #Ninflate_f_start + 16]
    ldr x17, [sp, #Ninflate_f_start]
    ldr x17, [x17]
    lsl x17, x17, x15
    orr x16, x16, x17
    and x16, x16, #1
    str x16, [x0, #Ninflate_s_final]
    mov x12, #0
    mov x7, x5
    b .Ninflate_again
1:  mov x16, #1
    str x16, [x0, #Ninflate_s_fixed]
    add x19, sp, #Ninflate_f_lens
    movi v0.16b, #8
    movi v1.16b, #9
    movi v2.16b, #7
    movi v3.16b, #5
    stp q0, q0, [x19]
    stp q0, q0, [x19, #32]
    stp q0, q0, [x19, #64]
    stp q0, q0, [x19, #96]
    str q0, [x19, #128]
    stp q1, q1, [x19, #144]
    stp q1, q1, [x19, #176]
    stp q1, q1, [x19, #208]
    str q1, [x19, #240]
    str q2, [x19, #256]
    str d2, [x19, #272]
    str d0, [x19, #280]
    stp q3, q3, [x19, #288]
    b .Ninflate_codes

// Return to the start of the block, whose header the Vela code will parse.
.Ninflate_wait_header:
    ldp x1, x3, [sp, #Ninflate_f_start]
    ldr x4, [sp, #Ninflate_f_start + 16]
.Ninflate_wait:
    mov x15, #5
    mov x12, #0
    b .Ninflate_leave

// Count the codes of each length in both alphabets at once. All 320 lengths
// fit into registers, so each length takes one compare per 16 symbols.
// Uses x15 to x17, v0 to v7 and v16 to v31.
.Ninflate_tally:
    add x15, sp, #Ninflate_f_lens
    ldp q0, q1, [x15]
    ldp q2, q3, [x15, #32]
    ldp q4, q5, [x15, #64]
    ldp q6, q7, [x15, #96]
    ldp q16, q17, [x15, #128]
    ldp q18, q19, [x15, #160]
    ldp q20, q21, [x15, #192]
    ldp q22, q23, [x15, #224]
    ldp q24, q25, [x15, #256]
    ldp q26, q27, [x15, #288]
    add x15, sp, #Ninflate_f_count
    mov w16, #15
1:  dup v28.16b, w16
    cmeq v29.16b, v26.16b, v28.16b
    cmeq v30.16b, v27.16b, v28.16b
    add v29.16b, v29.16b, v30.16b
    neg v29.16b, v29.16b
    addv b29, v29.16b
    add x17, x15, x16, lsl #2
    str s29, [x17, #64]
    cmeq v29.16b, v0.16b, v28.16b
    cmeq v30.16b, v1.16b, v28.16b
.irp a, 2, 4, 6, 16, 18, 20, 22, 24
    cmeq v31.16b, v\a\().16b, v28.16b
    add v29.16b, v29.16b, v31.16b
.endr
.irp a, 3, 5, 7, 17, 19, 21, 23, 25
    cmeq v31.16b, v\a\().16b, v28.16b
    add v30.16b, v30.16b, v31.16b
.endr
    add v29.16b, v29.16b, v30.16b
    neg v29.16b, v29.16b
    uaddlv h29, v29.16b
    str s29, [x17]
    subs w16, w16, #1
    b.ne 1b
    ret

// Turn the counts at x25 into the first position for each length at x26 and
// copy them to the words at x21. Codes of no length go behind all others.
// Returns w16 = 0 for a complete code, and the longest length in x27 if it
// is above the value there. Uses x12, x15 and x17.
.Ninflate_space:
    mov x15, #1
    mov w16, #0                     // code space used, in units of 2^-15
    mov w17, #0                     // symbols so far
    str xzr, [x21]
1:  str w17, [x26, x15, lsl #2]
    ldr w12, [x25, x15, lsl #2]
    str x12, [x21, x15, lsl #3]
    add w17, w17, w12
    lsl w16, w16, #1
    add w16, w16, w12
    cmp w12, #0
    ccmp x15, x27, #0, ne
    csel x27, x15, x27, hi
    add x15, x15, #1
    cmp x15, #16
    b.ne 1b
    str w17, [x26]
    sub w16, w16, #8, lsl #12
    ret

// Build a complete code. Takes x24 lengths at x19, the entry for each symbol
// at x20, the counts at x25 and the positions at x26. Writes the symbols in
// the order of their codes at x22, and a table for x21 bits at x23. Records
// the reversed codes of at most x21 bits at x8.
// Preserves x8 and x19 to x25. Uses x7, x12, x15 to x17, x26, x27, v0 to v3.
.Ninflate_table:
    mov x15, #0
1:  ldr x16, [x19, x15]
    cbz x16, 2f
.rept 8
    and w17, w16, #15
    lsr x16, x16, #8
    ldr w27, [x26, x17, lsl #2]
    str x15, [x22, x27, lsl #3]
    add w27, w27, #1
    str w27, [x26, x17, lsl #2]
    add x15, x15, #1
.endr
    sub x15, x15, #8
2:  add x15, x15, #8
    cmp x15, x24
    b.ne 1b
    // Fill the part of the table that the current length indexes, and double
    // it before moving on to the next length. x12 counts codes of x15 bits.
    mov x26, x22
    mov x12, #0
    mov x15, #1
3:  lsl x12, x12, #1
    ldr w27, [x25, x15, lsl #2]
    neg w7, w15
    cbz w27, 5f
4:  ldr x16, [x26], #8
    rbit w17, w12
    lsr w17, w17, w7
    strh w17, [x8, x16, lsl #1]
    ldr x16, [x20, x16, lsl #3]
    add x16, x16, x15
    str x16, [x23, x17, lsl #3]
    add x12, x12, #1
    subs w27, w27, #1
    b.ne 4b
5:  cmp x15, x21
    b.eq 8f
    mov x17, #8
    lsl x17, x17, x15
    add x16, x23, x17
    mov x7, x23
    add x15, x15, #1
    cmp x17, #64
    b.lo 7f
6:  ldp q0, q1, [x7], #32
    ldp q2, q3, [x7], #32
    stp q0, q1, [x16], #32
    stp q2, q3, [x16], #32
    subs x17, x17, #64
    b.ne 6b
    b 3b
7:  ldr q0, [x7], #16
    str q0, [x16], #16
    subs x17, x17, #16
    b.ne 7b
    b 3b
    // The remaining prefixes belong to longer codes.
8:  mov w17, #0x80
    movk w17, #0x1fd, lsl #16
    mov x26, #1
    lsl x26, x26, x21
9:  cmp x12, x26
    b.hs 1f
    rbit w16, w12
    lsr w16, w16, w7
    str x17, [x23, x16, lsl #3]
    add x12, x12, #1
    b 9b
1:  ret

// Join entries whose codes all fall within the 11 bits of the index. A length
// takes in its distance, and a short literal takes in what follows it. Joined
// entries consume at most 21 bits. Sets x5 to the joined table.
// Uses x6 to x8, x12, x13, x15 to x17 and x19 to x27. Restores x6 and x13.
.Ninflate_join:
    add x19, x0, #1, lsl #12
    add x19, x19, #Ninflate_s_lit - 4096
    add x5, x0, #9, lsl #12
    add x5, x5, #Ninflate_s_join - 36864
    mov x15, #0
1:  add x16, x19, x15
    ldp q0, q1, [x16]
    ldp q2, q3, [x16, #32]
    add x17, x5, x15
    stp q0, q1, [x17]
    stp q2, q3, [x17, #32]
    add x15, x15, #64
    cmp x15, #4, lsl #12
    b.ne 1b
    // Symbols 257 to 285 are lengths. Enter the code at every index whose
    // low bits are the code and one value of its extra bits.
    add x20, sp, #Ninflate_f_codes + 514
    add x21, sp, #Ninflate_f_lens + 257
    mov x22, #29
    mov w8, #74                     // 11 code bits, plus 63
2:  ldrb w23, [x21], #1
    ldrh w24, [x20], #2
    sub w16, w23, #1
    cmp w16, #9
    b.hi 5f
    ldr x25, [x19, x24, lsl #3]
    and w26, w25, #63               // code and extra bits
    cmp w26, #10
    b.hi 5f
    mov w12, #1
    lsl w12, w12, w23
    ubfx x27, x25, #25, #15
    add x27, x26, x27, lsl #16      // what the length adds to the distance
    mov w23, #8
    lsl w23, w23, w26
3:  lsl x15, x24, #3
    mov x16, x6
4:  ldr x7, [x16], #8
    and w17, w7, #63
    add w17, w17, w26
    ubfx w13, w7, #8, #6
    add w13, w13, w17
    tst w7, #0x80
    ccmp w13, w8, #2, eq
    ccmp w17, #21, #2, ls
    add x7, x7, x27
    csel x7, x7, x25, ls
    str x7, [x5, x15]
    add x15, x15, x23
    cmp x15, #4, lsl #12
    b.lo 4b
    add w24, w24, w12
    add x27, x27, #16, lsl #12
    cmp w24, w23, lsr #3
    b.lo 3b
5:  subs x22, x22, #1
    b.ne 2b
    // Literals. Prefer a joined successor, then a plain one.
    add x20, sp, #Ninflate_f_codes
    add x21, sp, #Ninflate_f_lens
    mov x22, #256
    mov w6, #74
6:  ldrb w23, [x21], #1
    ldrh w24, [x20], #2
    sub w16, w23, #1
    cmp w16, #5
    b.hi 8f
    ldr x25, [x19, x24, lsl #3]
    mov w16, #0x3f00
    sub x27, x25, x16               // its bits, one literal and the byte
    mov w12, #8
    lsl w12, w12, w23
    lsl x15, x24, #3
    mov x16, x5
    sub x26, x19, x5
7:  ldr x17, [x16, x26]
    ldr x7, [x16], #8
.irp last, 0, 1
    and w13, w7, #63
    add w13, w13, w23
    ubfx w8, w7, #8, #6
    add w8, w8, w13
    tst w7, #0x80
    ccmp w8, w6, #2, eq
    ccmp w13, #21, #2, ls
    ubfx w8, w7, #14, #2
    ccmp w8, #2, #2, ls
.if \last == 0
    csel x7, x7, x17, ls
.endif
.endr
    lsr x13, x7, #40
    and x7, x7, #0xffffffffff
    add x7, x7, x27
    orr x7, x7, x13, lsl #48
    csel x7, x7, x25, ls
    str x7, [x5, x15]
    add x15, x15, x12
    cmp x15, #4, lsl #12
    b.lo 7b
8:  subs x22, x22, #1
    b.ne 6b
    add x6, x0, #5, lsl #12
    add x6, x6, #Ninflate_s_dist - 20480
    mov x13, #64
    mov x16, #1
    str x16, [x0, #Ninflate_s_joined]
    ret

// Decode one raw stream that starts at byte x1 of x0 into x2, from its start to
// its end. The state lives on the stack, so nothing is allocated or cleared.
// The kernel reads no table before it has built it. Anything but a complete
// stream starts again in the Vela code.
// hook user_9600_flate_inflateWhole .Ninflate_whole
.set Ninflate_w_state, Ninflate_s_words * 8 + 32
.set Ninflate_w_pages, Ninflate_w_state / 4096
.p2align 4
.Ninflate_whole:
    tbnz x2, #63, .Ninflate_whole_body
    and x11, x0, #0x7fffffffffffffff
    ldur x12, [x11, #-8]
    tbz x0, #63, 1f
    ldr x11, [x11]
1:  ldur x13, [x2, #-8]
    lsr x9, x12, #32                // both results have 32 bits
    cbnz x9, .Ninflate_whole_body
    lsr x9, x13, #32
    cbnz x9, .Ninflate_whole_body
    cmp x1, x12
    b.hi .Ninflate_whole_body
    add x15, x11, x12
    add x16, x2, x13
    cmp x15, x2
    b.ls 2f
    cmp x16, x11
    b.hi .Ninflate_whole_body
2:  stp x0, x1, [sp, #-32]!
    stp x2, x30, [sp, #16]
.rept Ninflate_w_pages
    sub sp, sp, #1, lsl #12
    str xzr, [sp]
.endr
    sub sp, sp, #Ninflate_w_state - Ninflate_w_pages * 4096
    add x0, sp, #16
    mov x14, #5                     // at a block header
    stp xzr, x14, [x0]
    stp xzr, xzr, [x0, #Ninflate_s_final]
    str xzr, [x0, #Ninflate_s_length]
    stp xzr, xzr, [x0, #Ninflate_s_fixed]
    str xzr, [x0, #Ninflate_s_mask]
    mov x5, x1
    mov x6, #0
    mov x7, #0
    mov x3, #0
    mov x4, #0
    mov w8, #2047
    bl .Ninflate_enter
    ldr x3, [x0, #Ninflate_s_phase]
    ldr x4, [x0, #Ninflate_s_final]
    ldp x5, x6, [x0, #Ninflate_s_in]
    add sp, sp, #Ninflate_w_pages, lsl #12
    add sp, sp, #Ninflate_w_state - Ninflate_w_pages * 4096
    ldp x2, x30, [sp, #16]
    ldp x0, x1, [sp], #32
    cmp x3, #5
    ccmp x4, #1, #0, eq
    b.ne .Ninflate_whole_body
    orr x0, x6, x5, lsl #32
    ret

// Move count bytes at x1 in the buffer x0 down to its start. The source is
// never below the target, so copying forward is right for any distance.
// hook user_9600_flate_inflateSlide .Ninflate_slide
.p2align 4
.Ninflate_slide:
    tbnz x0, #63, .Ninflate_slide_body
    ldur x3, [x0, #-8]
    cmp x1, x3
    b.hi .Ninflate_slide_body
    sub x3, x3, x1
    cmp x2, x3
    b.hi .Ninflate_slide_body
    add x1, x0, x1
    subs x2, x2, #64
    b.lo 2f
1:  ldp q0, q1, [x1], #32
    ldp q2, q3, [x1], #32
    stp q0, q1, [x0], #32
    stp q2, q3, [x0], #32
    subs x2, x2, #64
    b.hs 1b
2:  adds x2, x2, #64
    b.eq 4f
3:  ldrb w3, [x1], #1
    strb w3, [x0], #1
    subs x2, x2, #1
    b.ne 3b
4:  ret
