// Static bounds for the bootstrap linker, including large generated assembly inputs.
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
    b .Kterminate
