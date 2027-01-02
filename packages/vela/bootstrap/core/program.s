// Static bounds for the bootstrap compiler and its programs.
.bss
.p2align 3
.Karena:
    .skip 67108864
.Karena_end:
.Ksource:
    .skip 1048576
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
    .ascii "input exceeds 1 MiB"
.Klarge_end:

.text
// Each aligned allocation owns a fresh zero-filled part of .bss. Check
// both additions before committing the extent. Leave room for a final NUL.
vc_bytes:
.Kwords_allocate:
.Kallocate:
    adds x9, x0, #16
    b.cs .Kallocation_error
    and x9, x9, #-8
    adrp x10, .Kused
    ldr x11, [x10, :lo12:.Kused]
    adds x9, x9, x11
    b.cs .Kallocation_error
    adrp x12, .Kcapacity
    ldr x12, [x12, :lo12:.Kcapacity]
    cmp x9, x12
    b.hi .Kallocation_error
    str x9, [x10, :lo12:.Kused]
    adrp x12, .Karena
    add x12, x12, :lo12:.Karena
    add x12, x12, x11
    str x0, [x12]
    add x0, x12, #8
    ret

// This profile uses a simple bump allocator without physical headers.
// Leave vector growth to the ordinary allocate-and-copy path.
.Kvector_pair:
    mov x0, #0
    ret
.Kvector_extend:
    mov x1, #0
    ret

.text
.Kexit:
    b .Kterminate
