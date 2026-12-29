// Static bounds for large Vela projects and generated hosted bundles.
.bss
.p2align 3
.Karena:
    .skip 234881024
.Karena_end:
.Ksource:
    .skip 2097152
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
    .ascii "input exceeds 2 MiB"
.Klarge_end:

.text
.Kexit:
    b .Kterminate
