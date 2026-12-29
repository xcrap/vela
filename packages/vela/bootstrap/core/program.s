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
