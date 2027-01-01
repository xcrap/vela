// Scanning loops of the regex module. native/search.s explains hooks and
// the calling convention. Every function here checks each argument against
// the real lengths first and runs the Vela body if one is out of range.
//
// The checks branch to a nearby label first, because a conditional branch
// cannot reach a Vela body in a large program.
//
// Table entries are never trusted. Each step compares its index with the
// length of the table before the load. An entry with a flag is at least
// 2^24, so one compare finds both an event and a damaged row. Kernels only
// serve tables of fewer than 2^24 entries.
//
// hook user_9600_regex_walk .Nregex_walk
// hook user_9600_regex_walkTo .Nregex_to
// hook user_9600_regex_walkBack .Nregex_back
// hook user_9600_regex_walkLines .Nregex_lines
// hook user_9600_regex_newline .Nregex_newline
// hook user_9600_regex_lineStart .Nregex_start
// hook user_9600_regex_mark .Nregex_mark
// hook user_9600_regex_nextBit .Nregex_next
// hook user_9600_regex_candidate .Nregex_candidate
.text

// Resolve a buffer argument to its first element and its length.
.macro rx_data address, count, argument
    and \address, \argument, #0x7fffffffffffffff
    ldur \count, [\address, #-8]
    tbz \argument, #63, 9f
    ldr \address, [\address]
9:
.endm

// One step at byte \k of the cursor x14. x11 is the map, x12 the table,
// x13 its length and x15 the row. Leaves the next entry in x15.
.macro rx_step k, event
    ldrb w8, [x14, #\k]
    ldr w8, [x11, x8, lsl #2]
    add x17, x12, x8, lsl #2
    add x8, x8, x15
    cmp x8, x13
    b.hs \event
    ldr w15, [x17, x15, lsl #2]
.endm

// The groups of a filter that the low half of each byte can belong to.
.macro rx_low v, low
    and \v\().16b, \v\().16b, v22.16b
    tbl \v\().16b, {\low\().16b}, \v\().16b
.endm
.macro rx_high v, high
    ushr \v\().16b, \v\().16b, #4
    tbl \v\().16b, {\high\().16b}, \v\().16b
.endm

// walk(data, from, map, table, first, home, early) -> last, place
// x9 data, x10 its end, x16 the latest match.
.p2align 4
.Nregex_walk_slow:
    b .Nregex_walk_body
.p2align 4
.Nregex_walk:
    rx_data x9, x10, x0
    cmp x1, x10
    b.hi .Nregex_walk_slow
    rx_data x11, x12, x2
    cmp x12, #256
    b.lo .Nregex_walk_slow
    rx_data x12, x13, x3
    cmp x13, #4095, lsl #12
    b.hi .Nregex_walk_slow
    cmp x4, x13
    b.hs .Nregex_walk_slow
    add x14, x9, x1
    add x10, x9, x10
    mov x15, x4
    mov x16, #-1
    cmp x5, x13
    b.lo .Nregex_walk_home
.p2align 4
.Nregex_walk_loop:
    sub x8, x10, x14
    cmp x8, #8
    b.lo .Nregex_walk_tail
    rx_step 0, .Nregex_walk_0
    rx_step 1, .Nregex_walk_1
    rx_step 2, .Nregex_walk_2
    rx_step 3, .Nregex_walk_3
    rx_step 4, .Nregex_walk_4
    rx_step 5, .Nregex_walk_5
    rx_step 6, .Nregex_walk_6
    rx_step 7, .Nregex_walk_7
    add x14, x14, #8
    b .Nregex_walk_loop
.Nregex_walk_tail:
    cmp x14, x10
    b.hs .Nregex_walk_edge
    rx_step 0, .Nregex_walk_0
    add x14, x14, #1
    b .Nregex_walk_tail
.Nregex_walk_7:
    add x14, x14, #1
.Nregex_walk_6:
    add x14, x14, #1
.Nregex_walk_5:
    add x14, x14, #1
.Nregex_walk_4:
    add x14, x14, #1
.Nregex_walk_3:
    add x14, x14, #1
.Nregex_walk_2:
    add x14, x14, #1
.Nregex_walk_1:
    add x14, x14, #1
// x15 came from the byte behind x14. Without a flag it is a bad row.
.Nregex_walk_0:
    lsr w8, w15, #29
    cbz w8, .Nregex_walk_slow
    tbz w15, #30, 1f
    sub x16, x14, x9
    sub x16, x16, #1
    cbnz x6, .Nregex_walk_done
1:  tbnz w15, #29, .Nregex_walk_unknown
    tbnz w15, #31, .Nregex_walk_done
    and w15, w15, #0xffffff
    cmp x15, x5
    b.eq .Nregex_walk_place
    cmp x5, x13
    b.lo .Nregex_walk_home
    // A run of matches raises an event for each byte. Stay here for it.
    cmp x14, x10
    b.hs .Nregex_walk_edge
    rx_step 0, .Nregex_walk_slow
    add x14, x14, #1
    tbnz w15, #30, .Nregex_walk_0
    b .Nregex_walk_loop
.Nregex_walk_unknown:
    and w15, w15, #0xffffff
    sub x14, x14, #1
.Nregex_walk_place:
    sub x1, x14, x9
    orr x1, x15, x1, lsl #24
    mov x0, x16
    ret
.Nregex_walk_done:
    mov x0, x16
    mov x1, #-1
    ret
// The last entry may still hold an event. Then read column 0.
.Nregex_walk_edge:
    cmp x15, x13
    b.hs .Nregex_walk_0
    ldr w15, [x12, x15, lsl #2]
    tbz w15, #30, 1f
    sub x16, x14, x9
    cbnz x6, .Nregex_walk_done
1:  tbz w15, #29, .Nregex_walk_done
    and w15, w15, #0xffffff
    b .Nregex_walk_place

// The same loop, but it stops when the search is back at home.
.p2align 4
.Nregex_walk_home:
    cmp x14, x10
    b.hs .Nregex_walk_edge
    rx_step 0, .Nregex_walk_0
    add x14, x14, #1
    cmp x15, x5
    b.ne .Nregex_walk_home
    b .Nregex_walk_place

// walkTo(data, from, stop, map, table, first) -> last, place
.p2align 4
.Nregex_to_slow:
    b .Nregex_to_body
.p2align 4
.Nregex_to:
    rx_data x9, x10, x0
    cmp x2, x10
    b.hi .Nregex_to_slow
    cmp x1, x2
    b.hi .Nregex_to_slow
    rx_data x11, x12, x3
    cmp x12, #256
    b.lo .Nregex_to_slow
    rx_data x12, x13, x4
    cmp x13, #4095, lsl #12
    b.hi .Nregex_to_slow
    cmp x5, x13
    b.hs .Nregex_to_slow
    add x14, x9, x1
    add x10, x9, x2
    mov x15, x5
    mov x16, #-1
.p2align 4
.Nregex_to_loop:
    sub x8, x10, x14
    cmp x8, #4
    b.lo .Nregex_to_tail
    rx_step 0, .Nregex_to_0
    rx_step 1, .Nregex_to_1
    rx_step 2, .Nregex_to_2
    rx_step 3, .Nregex_to_3
    add x14, x14, #4
    b .Nregex_to_loop
.Nregex_to_tail:
    cbz x8, .Nregex_to_end
    rx_step 0, .Nregex_to_0
    add x14, x14, #1
    sub x8, x10, x14
    b .Nregex_to_tail
.Nregex_to_3:
    add x14, x14, #1
.Nregex_to_2:
    add x14, x14, #1
.Nregex_to_1:
    add x14, x14, #1
// x15 came from the byte behind x14. Without a flag it is a bad row.
.Nregex_to_0:
    lsr w8, w15, #29
    cbz w8, .Nregex_to_slow
    tbz w15, #30, 1f
    sub x16, x14, x9
    sub x16, x16, #1
1:  tbnz w15, #29, .Nregex_walk_done
    tbnz w15, #31, .Nregex_walk_done
    and w15, w15, #0xffffff
    b .Nregex_to_loop
// The last entry may still hold an event.
.Nregex_to_end:
    cmp x15, x13
    b.hs .Nregex_to_0
    b .Nregex_walk_place

// walkBack(data, from, floor, map, table, first) -> last, place
.p2align 4
.Nregex_back_slow:
    b .Nregex_back_body
.p2align 4
.Nregex_back:
    rx_data x9, x10, x0
    cmp x1, x10
    b.hi .Nregex_back_slow
    cmp x2, x1
    b.hi .Nregex_back_slow
    rx_data x11, x12, x3
    cmp x12, #256
    b.lo .Nregex_back_slow
    rx_data x12, x13, x4
    cmp x13, #4095, lsl #12
    b.hi .Nregex_back_slow
    cmp x5, x13
    b.hs .Nregex_back_slow
    add x14, x9, x1
    add x10, x9, x2
    mov x15, x5
    mov x16, #-1
.Nregex_back_loop:
    cmp x14, x10
    b.ls .Nregex_back_floor
    rx_step -1, .Nregex_back_event
    sub x14, x14, #1
    b .Nregex_back_loop
// x15 came from the byte at x14.
.Nregex_back_event:
    lsr w8, w15, #29
    cbz w8, .Nregex_back_slow
    tbz w15, #30, 1f
    sub x16, x14, x9
    add x16, x16, #1
1:  tbnz w15, #29, .Nregex_back_unknown
    tbnz w15, #31, .Nregex_walk_done
    and w15, w15, #0xffffff
    b .Nregex_back_loop
.Nregex_back_unknown:
    add x14, x14, #1
.Nregex_back_place:
    and w15, w15, #0xffffff
    b .Nregex_walk_place
// The byte behind the floor only gives context.
.Nregex_back_floor:
    cmp x15, x13
    b.hs .Nregex_back_event
    mov x8, #0
    cbz x2, 1f
    ldurb w8, [x14, #-1]
    ldr w8, [x11, x8, lsl #2]
1:  add x8, x8, x15
    cmp x8, x13
    b.hs .Nregex_back_slow
    ldr w15, [x12, x8, lsl #2]
    tbz w15, #30, 2f
    sub x16, x14, x9
2:  tbnz w15, #29, .Nregex_back_place
    b .Nregex_walk_done

// walkLines(data, from, stop, map, table, first) -> last, place
.p2align 4
.Nregex_lines_slow:
    b .Nregex_lines_body
.p2align 4
.Nregex_lines:
    rx_data x9, x10, x0
    cmp x2, x10
    b.hi .Nregex_lines_slow
    cmp x1, x2
    b.hi .Nregex_lines_slow
    rx_data x11, x12, x3
    cmp x12, #512
    b.lo .Nregex_lines_slow
    add x11, x11, #1024
    rx_data x12, x13, x4
    cmp x13, #4095, lsl #12
    b.hi .Nregex_lines_slow
    cmp x5, x13
    b.hs .Nregex_lines_slow
    add x14, x9, x1
    add x10, x9, x2
    mov x15, x5
.p2align 4
.Nregex_lines_loop:
    sub x8, x10, x14
    cmp x8, #8
    b.lo .Nregex_lines_tail
    rx_step 0, .Nregex_lines_0
    rx_step 1, .Nregex_lines_1
    rx_step 2, .Nregex_lines_2
    rx_step 3, .Nregex_lines_3
    rx_step 4, .Nregex_lines_4
    rx_step 5, .Nregex_lines_5
    rx_step 6, .Nregex_lines_6
    rx_step 7, .Nregex_lines_7
    add x14, x14, #8
    b .Nregex_lines_loop
.Nregex_lines_tail:
    cmp x14, x10
    b.hs .Nregex_lines_edge
    rx_step 0, .Nregex_lines_0
    add x14, x14, #1
    b .Nregex_lines_tail
.Nregex_lines_7:
    add x14, x14, #1
.Nregex_lines_6:
    add x14, x14, #1
.Nregex_lines_5:
    add x14, x14, #1
.Nregex_lines_4:
    add x14, x14, #1
.Nregex_lines_3:
    add x14, x14, #1
.Nregex_lines_2:
    add x14, x14, #1
.Nregex_lines_1:
    add x14, x14, #1
.Nregex_lines_0:
    lsr w8, w15, #29
    cbz w8, .Nregex_lines_slow
    sub x14, x14, #1
    sub x0, x14, x9
    tbnz w15, #30, .Nregex_lines_found
    orr x1, x15, #0xffffff          // a dead row
    tbz w15, #29, 1f
    mov x1, x15
1:  and x1, x1, #0xffffff
    orr x1, x1, x0, lsl #24
    mov x0, #-1
    ret
.Nregex_lines_found:
    mov x1, #-1
    ret
// A last line without LF is still open.
.Nregex_lines_edge:
    cmp x15, x13
    b.hs .Nregex_lines_0
    sub x0, x14, x9
    cbz x0, .Nregex_lines_none
    ldurb w8, [x14, #-1]
    cmp w8, #10
    b.eq .Nregex_lines_none
    ldr w15, [x12, x15, lsl #2]
    tbnz w15, #30, 2f
    tbz w15, #29, .Nregex_lines_none
    and x1, x15, #0xffffff
    orr x1, x1, x0, lsl #24
    mov x0, #-1
    ret
2:  sub x0, x0, #1
    b .Nregex_lines_found
.Nregex_lines_none:
    mov x0, #-1
    mov x1, #-1
    ret

// newline(data, from, stop) -> offset
.p2align 4
.Nregex_newline_slow:
    b .Nregex_newline_body
.p2align 4
.Nregex_newline:
    rx_data x9, x10, x0
    cmp x2, x10
    b.hi .Nregex_newline_slow
    cmp x1, x2
    b.hs .Nregex_newline_slow
    add x11, x9, x1
    add x12, x9, x2
    movi v1.16b, #10
1:  sub x13, x12, x11
    cmp x13, #16
    b.lo 3f
    ldr q0, [x11]
    cmeq v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x13, d0
    cbnz x13, 2f
    add x11, x11, #16
    b 1b
2:  rbit x13, x13
    clz x13, x13
    add x11, x11, x13, lsr #2
    sub x0, x11, x9
    ret
3:  cbz x13, 4f
    ldrb w14, [x11]
    cmp w14, #10
    b.eq 4f
    add x11, x11, #1
    sub x13, x13, #1
    b 3b
4:  sub x0, x11, x9
    ret

// lineStart(data, from, floor) -> offset
.p2align 4
.Nregex_start_slow:
    b .Nregex_start_body
.p2align 4
.Nregex_start:
    rx_data x9, x10, x0
    cmp x1, x10
    b.hi .Nregex_start_slow
    cmp x1, x2
    b.ls .Nregex_start_slow
    add x11, x9, x1
    add x12, x9, x2
    movi v1.16b, #10
1:  sub x13, x11, x12
    cmp x13, #16
    b.lo 3f
    ldr q0, [x11, #-16]!
    cmeq v0.16b, v0.16b, v1.16b
    shrn v0.8b, v0.8h, #4
    fmov x13, d0
    cbz x13, 1b
    clz x13, x13
    add x11, x11, #16
    sub x11, x11, x13, lsr #2
    sub x0, x11, x9
    ret
3:  cbz x13, 4f
    ldurb w14, [x11, #-1]
    cmp w14, #10
    b.eq 4f
    sub x11, x11, #1
    sub x13, x13, #1
    b 3b
4:  sub x0, x11, x9
    ret

// nextBit(bits, from, stop) -> index
.p2align 4
.Nregex_next_slow:
    b .Nregex_next_body
.p2align 4
.Nregex_next:
    rx_data x9, x10, x0
    cmp x1, x2
    b.hs .Nregex_next_none
    lsr x11, x2, #6
    tst x2, #63
    cinc x11, x11, ne
    cmp x11, x10
    b.hi .Nregex_next_slow
    lsr x12, x1, #6
    ldr x13, [x9, x12, lsl #3]
    lsr x13, x13, x1
    lsl x13, x13, x1
1:  cbnz x13, 2f
    add x12, x12, #1
    cmp x12, x11
    b.hs .Nregex_next_none
    ldr x13, [x9, x12, lsl #3]
    b 1b
2:  rbit x13, x13
    clz x13, x13
    add x13, x13, x12, lsl #6
    cmp x13, x2
    csel x0, x13, x2, lo
    ret
.Nregex_next_none:
    mov x0, x2
    ret

// candidate(data, from, stop, filters, slot, shape) -> offset
//
// Look up the low halves of the three probed bytes at many starts at once.
// The few starts that get past all three are then checked in full.
// x9 data, x10 x11 x13 the probes, x12 the window, x6 its size, x7 the
// first start, x14 one past the last, x15 the next, x8 the starts to check.
.p2align 4
.Nregex_candidate_slow:
    b .Nregex_candidate_body
.p2align 4
.Nregex_candidate:
    rx_data x9, x10, x0
    cmp x2, x10
    b.hi .Nregex_candidate_slow
    rx_data x12, x13, x3
    cmp x4, x13
    b.hs .Nregex_candidate_slow
    lsr x6, x5, #24
    sub x8, x6, #1
    cmp x8, #8
    b.hs .Nregex_candidate_slow     // no size or an unusual one
    lsl x8, x4, #8
    add x14, x8, x6, lsl #5
    cmp x14, x13
    b.hi .Nregex_candidate_slow
    add x12, x12, x8
    and x10, x5, #255
    ubfx x11, x5, #8, #8
    ubfx x13, x5, #16, #8
    cmp x10, x6
    ccmp x11, x6, #2, lo
    ccmp x13, x6, #2, lo
    b.hs .Nregex_candidate_slow
    subs x8, x2, x6
    b.lo .Nregex_candidate_none
    cmp x1, x8
    b.hi .Nregex_candidate_none
    add x14, x9, x8
    add x14, x14, #1
    add x15, x9, x1
    mov x7, x15
    add x8, x12, x10, lsl #5
    ldp q16, q17, [x8]
    add x8, x12, x11, lsl #5
    ldp q18, q19, [x8]
    add x8, x12, x13, lsl #5
    ldp q20, q21, [x8]
    movi v22.16b, #15
    mov x8, #0x0201
    movk x8, #0x0804, lsl #16
    movk x8, #0x2010, lsl #32
    movk x8, #0x8040, lsl #48
    dup v23.2d, x8
.Nregex_candidate_next:
    sub x8, x14, x15
    cmp x8, #64
    b.lo .Nregex_candidate_near
.p2align 4
.Nregex_candidate_loop:
    add x8, x15, x10
    add x16, x15, x11
    add x17, x15, x13
    ldp q0, q1, [x8]
    ldp q2, q3, [x8, #32]
    ldp q4, q5, [x16]
    ldp q6, q7, [x16, #32]
    ldp q24, q25, [x17]
    ldp q26, q27, [x17, #32]
    rx_low v0, v16
    rx_low v1, v16
    rx_low v2, v16
    rx_low v3, v16
    rx_low v4, v18
    rx_low v5, v18
    rx_low v6, v18
    rx_low v7, v18
    rx_low v24, v20
    rx_low v25, v20
    rx_low v26, v20
    rx_low v27, v20
    and v0.16b, v0.16b, v4.16b
    and v1.16b, v1.16b, v5.16b
    and v2.16b, v2.16b, v6.16b
    and v3.16b, v3.16b, v7.16b
    and v0.16b, v0.16b, v24.16b
    and v1.16b, v1.16b, v25.16b
    and v2.16b, v2.16b, v26.16b
    and v3.16b, v3.16b, v27.16b
    orr v4.16b, v0.16b, v1.16b
    orr v5.16b, v2.16b, v3.16b
    orr v4.16b, v4.16b, v5.16b
    umaxp v4.16b, v4.16b, v4.16b
    fmov x8, d4
    cbnz x8, 1f
    add x15, x15, #64
    sub x8, x14, x15
    cmp x8, #64
    b.hs .Nregex_candidate_loop
    b .Nregex_candidate_near
// Now the high halves too.
1:  mov x3, #64
    add x8, x15, x10
    add x16, x15, x11
    add x17, x15, x13
    ldp q4, q5, [x8]
    ldp q6, q7, [x8, #32]
    ldp q24, q25, [x16]
    ldp q26, q27, [x16, #32]
    ldp q28, q29, [x17]
    ldp q30, q31, [x17, #32]
    rx_high v4, v17
    rx_high v5, v17
    rx_high v6, v17
    rx_high v7, v17
    rx_high v24, v19
    rx_high v25, v19
    rx_high v26, v19
    rx_high v27, v19
    rx_high v28, v21
    rx_high v29, v21
    rx_high v30, v21
    rx_high v31, v21
    and v4.16b, v4.16b, v24.16b
    and v5.16b, v5.16b, v25.16b
    and v6.16b, v6.16b, v26.16b
    and v7.16b, v7.16b, v27.16b
    and v4.16b, v4.16b, v28.16b
    and v5.16b, v5.16b, v29.16b
    and v6.16b, v6.16b, v30.16b
    and v7.16b, v7.16b, v31.16b
    cmtst v0.16b, v0.16b, v4.16b
    cmtst v1.16b, v1.16b, v5.16b
    cmtst v2.16b, v2.16b, v6.16b
    cmtst v3.16b, v3.16b, v7.16b
    and v0.16b, v0.16b, v23.16b
    and v1.16b, v1.16b, v23.16b
    and v2.16b, v2.16b, v23.16b
    and v3.16b, v3.16b, v23.16b
    addp v0.16b, v0.16b, v1.16b
    addp v2.16b, v2.16b, v3.16b
    addp v0.16b, v0.16b, v2.16b
    addp v0.16b, v0.16b, v0.16b
    fmov x8, d0
    cbz x8, 3f
// Check the lowest start left in x8. A group stays in w0 while each byte
// so far can belong to it.
.Nregex_candidate_check:
    rbit x16, x8
    clz x16, x16
    add x16, x15, x16
    mov w0, #255
    mov x4, #0
    mov x5, x12
1:  ldrb w1, [x16, x4]
    add x4, x4, #1
    and w17, w1, #15
    lsr w1, w1, #4
    ldrb w17, [x5, x17]
    add x1, x1, #16
    ldrb w1, [x5, x1]
    add x5, x5, #32
    and w0, w0, w17
    ands w0, w0, w1
    b.eq 2f
    cmp x4, x6
    b.lo 1b
    sub x0, x16, x9
    ret
2:  sub x16, x8, #1
    ands x8, x8, x16
    b.ne .Nregex_candidate_check
3:  add x15, x15, x3
    b .Nregex_candidate_next
// x8 is the number of starts left, below 64.
.Nregex_candidate_near:
    cmp x8, #16
    b.hs 4f
    cbz x8, .Nregex_candidate_none
    // Repeat some of the last 16 if the range has that many. They failed.
    sub x16, x14, #16
    cmp x16, x7
    mov x8, #1
    mov x3, #1
    b.lo .Nregex_candidate_check
    mov x15, x16
4:  ldr q0, [x15, x10]
    ldr q1, [x15, x11]
    ldr q2, [x15, x13]
    mov v3.16b, v0.16b
    mov v4.16b, v1.16b
    mov v5.16b, v2.16b
    rx_low v0, v16
    rx_low v1, v18
    rx_low v2, v20
    rx_high v3, v17
    rx_high v4, v19
    rx_high v5, v21
    and v0.16b, v0.16b, v1.16b
    and v3.16b, v3.16b, v4.16b
    and v0.16b, v0.16b, v2.16b
    and v3.16b, v3.16b, v5.16b
    cmtst v0.16b, v0.16b, v3.16b
    and v0.16b, v0.16b, v23.16b
    ext v1.16b, v0.16b, v0.16b, #8
    zip1 v0.16b, v0.16b, v1.16b
    addv h0, v0.8h
    fmov w8, s0
    mov x3, #16
    cbnz x8, .Nregex_candidate_check
    add x15, x15, #16
    sub x8, x14, x15
    b .Nregex_candidate_near
.Nregex_candidate_none:
    mov x0, x2
    ret

// Set bit x3 and count it. Uses x4 and x5.
.macro rx_mark_bit
    lsr x4, x3, #6
    mov x5, #1
    lsl x3, x5, x3
    ldr x5, [x26, x4, lsl #3]
    orr x5, x5, x3
    str x5, [x26, x4, lsl #3]
    ldr x5, [sp, #56]
    add x5, x5, #1
    str x5, [sp, #56]
.endm

// mark(data, from, stop, map, table, bits) -> count
//
// Loads from a table depend on each other, so one line at a time waits
// for most of its cycles. Six independent groups of lines use them. Each
// takes the next group when it is done, and the last ones finish alone.
//
// Frame: 0 the end of each group, 48 the first line not handed out, 56
// the count, 64 the arguments, 128 scratch, 192 rows and cursors, 288
// saved registers.
// x25 data, x26 bits, x27 the first line, x28 the end, v16 LF.
.macro rx_lane_step lane, k, cursor, row, word
.Nregex_m_\lane\()_\k:
    ubfx x8, \word, #8 * \k, #8
    ldr w8, [x11, x8, lsl #2]
    add x17, x12, x8, lsl #2
    add x8, x8, x\row
    cmp x8, x13
    b.hs .Nregex_e_\lane\()_\k
    ldr w\row, [x17, x\row, lsl #2]
.endm
.macro rx_lane_event lane, k, cursor, row, word
.Nregex_e_\lane\()_\k:
    add x8, \cursor, #\k
    mov x17, x\row
    mov x16, #\lane + 256 * \k
    bl .Nregex_mark_turn
    cbz x8, .Nregex_mark_last
    sub \cursor, x8, #\k
    mov x\row, x17
    ldr \word, [\cursor]
    b .Nregex_m_\lane\()_\k
.endm
.macro rx_lanes action, k
    \action 0, \k, x0, 1, x2
    \action 1, \k, x3, 4, x5
    \action 2, \k, x6, 7, x9
    \action 3, \k, x10, 14, x15
    \action 4, \k, x19, 20, x21
    \action 5, \k, x22, 23, x24
.endm
// Load eight bytes for a lane that has them.
.macro rx_lane_load lane, k, cursor, row, word
    ldr x8, [sp, #8 * \lane]
    add x17, \cursor, #8
    cmp x17, x8
    b.hi .Nregex_f_\lane
    ldr \word, [\cursor]
.Nregex_l_\lane:
.endm
.macro rx_lane_refill lane, k, cursor, row, word
.Nregex_f_\lane:
    mov x8, \cursor
    mov x17, x\row
    mov x16, #\lane + 4096
    bl .Nregex_mark_turn
    cbz x8, .Nregex_mark_last
    mov \cursor, x8
    mov x\row, x17
    ldr \word, [\cursor]
    b .Nregex_l_\lane
.endm
.macro rx_lane_begin lane, k, cursor, row, word
    add \cursor, x28, #1            // done with an empty group
    mov x\row, #0
.endm
.macro rx_lane_next lane, k, cursor, row, word
    add \cursor, \cursor, #8
.endm
.macro rx_lane_save lane, k, cursor, row, word
    stp \cursor, x\row, [sp, #192 + 16 * \lane]
.endm

.p2align 4
.Nregex_mark_slow:
    b .Nregex_mark_body
.p2align 4
.Nregex_mark:
    cmp x1, x2
    b.hs .Nregex_mark_slow
    tbnz x5, #63, .Nregex_mark_slow
    rx_data x9, x10, x0
    cmp x2, x10
    b.hi .Nregex_mark_slow
    rx_data x11, x12, x3
    cmp x12, #512
    b.lo .Nregex_mark_slow
    add x11, x11, #1024
    rx_data x12, x13, x4
    cmp x13, #4095, lsl #12
    b.hi .Nregex_mark_slow
    cbz x13, .Nregex_mark_slow
    sub x8, x2, x1
    sub x8, x8, #1
    lsr x8, x8, #6                  // the last word of bits
    ldur x10, [x5, #-8]
    cmp x8, x10
    b.hs .Nregex_mark_slow
    sub sp, sp, #384
    stp x0, x1, [sp, #64]
    stp x2, x3, [sp, #80]
    stp x4, x5, [sp, #96]
    stp x19, x20, [sp, #288]
    stp x21, x22, [sp, #304]
    stp x23, x24, [sp, #320]
    stp x25, x26, [sp, #336]
    stp x27, x28, [sp, #352]
    stp x29, x30, [sp, #368]
    mov x25, x9
    mov x26, x5
    add x27, x9, x1
    add x28, x9, x2
    movi v16.16b, #10
    mov x9, x5
1:  str xzr, [x9], #8
    subs x8, x8, #1
    b.pl 1b
    stp x27, xzr, [sp, #48]
    stp x28, x28, [sp]
    stp x28, x28, [sp, #16]
    stp x28, x28, [sp, #32]
    rx_lanes rx_lane_begin, 0
    sub x8, x28, x27
    cmp x8, #2048
    b.hs .Nregex_mark_loop
    // Short ranges are not worth splitting.
    str x28, [sp, #48]
    mov x0, x27
    mov x16, #6 + 4096
    b .Nregex_mark_last
.p2align 4
.Nregex_mark_loop:
    rx_lanes rx_lane_load, 0
    rx_lanes rx_lane_step, 0
    rx_lanes rx_lane_step, 1
    rx_lanes rx_lane_step, 2
    rx_lanes rx_lane_step, 3
    rx_lanes rx_lane_step, 4
    rx_lanes rx_lane_step, 5
    rx_lanes rx_lane_step, 6
    rx_lanes rx_lane_step, 7
    rx_lanes rx_lane_next, 0
    b .Nregex_mark_loop
    rx_lanes rx_lane_refill, 0
    rx_lanes rx_lane_event, 0
    rx_lanes rx_lane_event, 1
    rx_lanes rx_lane_event, 2
    rx_lanes rx_lane_event, 3
    rx_lanes rx_lane_event, 4
    rx_lanes rx_lane_event, 5
    rx_lanes rx_lane_event, 6
    rx_lanes rx_lane_event, 7

// No lines are left to hand out. x16 is the lane that noticed, the byte
// of its group of eight and a bit if the group was still unread. Lanes
// before it have already read that byte.
.Nregex_mark_last:
    rx_lanes rx_lane_save, 0
    and x19, x16, #7
    ubfx x20, x16, #8, #3
    add x21, x20, #1
    tst x16, #4096
    csel x21, xzr, x21, ne
    mov x22, #0
1:  cmp x22, x19
    b.eq 2f
    add x9, sp, #192
    add x9, x9, x22, lsl #4
    ldp x8, x17, [x9]
    csel x10, x21, x20, lo
    add x8, x8, x10
    mov x0, x22
    mov x1, #-0x10000000000         // never return to the lanes
    bl .Nregex_mark_drain
2:  add x22, x22, #1
    cmp x22, #6
    b.lo 1b
    ldr x0, [sp, #56]
    ldp x19, x20, [sp, #288]
    ldp x21, x22, [sp, #304]
    ldp x23, x24, [sp, #320]
    ldp x25, x26, [sp, #336]
    ldp x27, x28, [sp, #352]
    ldp x29, x30, [sp, #368]
    add sp, sp, #384
    ret
.Nregex_mark_bad:
    ldp x0, x1, [sp, #64]
    ldp x2, x3, [sp, #80]
    ldp x4, x5, [sp, #96]
    ldp x19, x20, [sp, #288]
    ldp x21, x22, [sp, #304]
    ldp x23, x24, [sp, #320]
    ldp x25, x26, [sp, #336]
    ldp x27, x28, [sp, #352]
    ldp x29, x30, [sp, #368]
    add sp, sp, #384
    b .Nregex_mark_slow

// Bring a lane to a place where it can read eight bytes again, of which
// the first k are behind it. x8 is the next byte, x17 the entry that led
// there and x16 the lane and k. Returns x8 and the row in x17, or zero if
// there is nothing left. Every other lane register is preserved.
.Nregex_mark_turn:
    stp x0, x1, [sp, #128]
    stp x2, x3, [sp, #144]
    stp x4, x5, [sp, #160]
    and x0, x16, #7
    ubfx x1, x16, #8, #3
    stp x0, x30, [sp, #112]
    // A lane whose next load is out of range needs a flag in its row as the
    // reason. Otherwise the row or the map is damaged, and returning to the
    // lane would repeat the step forever.
    tbnz x16, #12, 1f
    lsr w2, w17, #29
    cbz w2, .Nregex_mark_bad
1:  bl .Nregex_mark_drain
    ldr x30, [sp, #120]
    ldp x0, x1, [sp, #128]
    ldp x2, x3, [sp, #144]
    ldp x4, x5, [sp, #160]
    ret
// x0 is the lane and x1 is k. Uses x2 to x5.
.Nregex_mark_drain:
    ldr x2, [sp, x0, lsl #3]
1:  lsr w3, w17, #29
    cbnz w3, .Nregex_mark_event
2:  sub x3, x8, x1
    add x3, x3, #8
    cmp x3, x2
    b.gt 3f
    ret
3:  cmp x8, x2
    b.hs .Nregex_mark_end
    ldrb w3, [x8], #1
    ldr w3, [x11, x3, lsl #2]
    add x3, x3, x17
    cmp x3, x13
    b.hs .Nregex_mark_bad
    ldr w17, [x12, x3, lsl #2]
    b 1b
.Nregex_mark_event:
    tbnz w17, #29, .Nregex_mark_bad
    sub x8, x8, #1
    tbz w17, #30, 1f
    sub x3, x8, x27
    rx_mark_bit
1:  mov x17, #0
2:  sub x3, x2, x8
    cmp x3, #16
    b.lo 4f
    ldr q0, [x8]
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x3, d0
    cbnz x3, 3f
    add x8, x8, #16
    b 2b
3:  rbit x3, x3
    clz x3, x3
    add x8, x8, x3, lsr #2
    add x8, x8, #1
    b .Nregex_mark_drain
4:  cmp x8, x2
    b.hs .Nregex_mark_fetch
    ldrb w3, [x8], #1
    cmp w3, #10
    b.ne 4b
    b .Nregex_mark_drain
// The end of a group. A last line without LF is still open.
.Nregex_mark_end:
    b.hi .Nregex_mark_fetch
    ldurb w3, [x2, #-1]
    cmp w3, #10
    b.ne 1f
    // The next group starts at row 0, so its LF has to lead there too.
    cbnz x17, .Nregex_mark_bad
    b .Nregex_mark_fetch
1:  cmp x17, x13
    b.hs .Nregex_mark_bad
    ldr w3, [x12, x17, lsl #2]
    tbz w3, #30, .Nregex_mark_fetch
    sub x3, x2, x27
    sub x3, x3, #1
    rx_mark_bit
// Hand out an eighth of the remaining lines, at least 1 KiB.
.Nregex_mark_fetch:
    ldr x8, [sp, #48]
    mov x17, #0
    subs x3, x28, x8
    b.ls 4f
    lsr x3, x3, #3
    mov w4, #1024
    cmp x3, x4
    csel x3, x3, x4, hi
    mov x2, x28
    sub x4, x28, x8
    cmp x3, x4
    b.hs 3f
    add x3, x8, x3
1:  sub x4, x28, x3
    cmp x4, #16
    b.lo 3f
    ldr q0, [x3]
    cmeq v0.16b, v0.16b, v16.16b
    shrn v0.8b, v0.8h, #4
    fmov x4, d0
    cbnz x4, 2f
    add x3, x3, #16
    b 1b
2:  rbit x4, x4
    clz x4, x4
    add x3, x3, x4, lsr #2
    add x2, x3, #1
3:  str x2, [sp, x0, lsl #3]
    str x2, [sp, #48]
    b .Nregex_mark_drain
4:  mov x8, #0
    ret
