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
