// Hosted Linux program. The service tables are separate from this arena.
.bss
.p2align 3
.Karena:
    .skip 234881024
.Karena_end:
.Ksource:
    .skip 16777216
.Ksource_end:
    .skip 1

.section .rodata
.p2align 3
.Kcapacity:
    .quad .Karena_end - .Karena
.Kinput_limit:
    .quad .Ksource_end - .Ksource
    .quad .Klarge_end - .Klarge
.Klarge:
    .ascii "input exceeds 16 MiB"
.Klarge_end:

.text
.Kexit:
    bl vc_socket_cleanup
    b .Kterminate

// x2 is a byte owner whose scope has ended. Keep x0 and x1 intact
// for the caller's result. Only park a lone, exact mapping, using the
// same spare and size limit as .Amap_park. The next .Amap_reuse clears
// the whole payload. Leave all other storage to ordinary collection.
vc_bytes_drop:
    adrp x9, .Amaps
    add x9, x9, :lo12:.Amaps
    ldur x10, [x9, #-24]
    cmp x10, #1
    b.ne .Kdrop_done
    ldp x10, x11, [x9]
    cmp x10, x2
    b.ne .Kdrop_done
    cmp x11, #512, lsl #12
    b.hi .Kdrop_done
    ldur x12, [x9, #-40]
    cbnz x12, .Kdrop_done
    stp x10, x11, [x9, #-40]
    // Reset active count and active bytes. Keep .Amap_since, which
    // counts physical mappings obtained since the last collection.
    stp xzr, xzr, [x9, #-24]
.Kdrop_done:
    ret
