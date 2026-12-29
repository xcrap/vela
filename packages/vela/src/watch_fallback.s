
// Darwin ARM64, external adapters without the socket runtime. Return
// vx_count { 0, error } with an immutable Vela literal as in runtime.s.
.text
.p2align 2
.globl _vx_net_watch_fd
_vx_net_watch_fd:
    mov x0, #0
    adrp x1, Lvx_unavailable_watch@PAGE
    add x1, x1, Lvx_unavailable_watch@PAGEOFF
    ret

.section __TEXT,__const
.p2align 3
    .quad 0
    .quad Lvx_unavailable_end - Lvx_unavailable_watch
Lvx_unavailable_watch:
    .ascii "socket runtime unavailable"
Lvx_unavailable_end:
    .byte 0
.text
