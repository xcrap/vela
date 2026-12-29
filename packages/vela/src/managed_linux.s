// Hosted Linux enters directly from the kernel. Preserve the initial
// stack for arg(), and keep the usual hosted entry and return value.
.bss
.p2align 3
.Linitial_stack:
    .skip 8

entry _start
    adrp x9, .Linitial_stack
    mov x10, sp
    str x10, [x9, :lo12:.Linitial_stack]
    bl vx_linux_entry
    b vx_host_exit

// The shared allocation and trap reporters call write and exit.
entry write
    b vx_host_write
entry exit
    b vx_host_exit

// GNU ld puts .text.exit before the entire application. Keep short
// conditional branches from the managed helpers within their own group.
.section .text.vx_aborted,"ax",@progbits
.Laborted:
    b Lvx_failure

entry vx_fail
    mov x1, x0
    ldur x2, [x0, #-8]
    mov x0, #2
    bl .Lfile_write_all
    mov x0, #2
    adrp x1, .Lfile_lf
    add x1, x1, :lo12:.Lfile_lf
    mov x2, #1
    bl .Lfile_write_all
    mov x0, #1
    b vx_host_exit
