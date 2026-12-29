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

// argv[argc] is followed by the initial environment vector. Do not read
// past the terminator of a short variable. Missing or invalid HOME is "".
entry vx_home
    adrp x9, .Linitial_stack
    ldr x9, [x9, :lo12:.Linitial_stack]
    ldr x10, [x9]
    add x9, x9, x10, lsl #3
    add x9, x9, #16
1:  ldr x0, [x9], #8
    cbz x0, 4f
    ldrb w10, [x0]
    cmp w10, #72
    b.ne 1b
    ldrb w10, [x0, #1]
    cmp w10, #79
    b.ne 1b
    ldrb w10, [x0, #2]
    cmp w10, #77
    b.ne 1b
    ldrb w10, [x0, #3]
    cmp w10, #69
    b.ne 1b
    ldrb w10, [x0, #4]
    cmp w10, #61
    b.ne 1b
    add x0, x0, #5
    mov x1, #0
2:  ldrb w10, [x0, x1]
    cbz w10, 3f
    add x1, x1, #1
    b 2b
3:  b vx_blob_to_text
4:  adrp x0, .Lempty
    add x0, x0, :lo12:.Lempty
    ret

entry vx_ext_monotonicClock
    b vx_host_osTime

// A program that creates net workers selects the native net runtime.
// Outside those worker processes the public worker ID is always zero.
entry vx_net_worker_id
    mov x0, #0
    ret

// Rows are one count followed by stable, zeroed three-word vector headers.
entry vx_rows_new
    mov x9, #24
    umulh x10, x0, x9
    cbnz x10, .Laborted
    mul x1, x0, x9
    adds x1, x1, #8
    b.cs .Laborted
    tbnz x1, #63, 1f
    stp x0, x30, [sp, #-16]!
    mov x0, #1
    bl calloc
    ldp x9, x30, [sp], #16
    cbz x0, .Laborted
    str x9, [x0]
    ret
1:  b .Laborted

entry vx_rows_swap
    ldp x9, x10, [x0]
    ldr x11, [x0, #16]
    ldp x12, x13, [x1]
    ldr x14, [x1, #16]
    stp x12, x13, [x0]
    str x14, [x0, #16]
    stp x9, x10, [x1]
    str x11, [x1, #16]
    ret

entry vx_rows_free
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    str x0, [sp, #32]
    ldr x20, [x0]
    add x19, x0, #8
    cbz x20, 2f
1:  ldr x0, [x19], #24
    bl free
    subs x20, x20, #1
    b.ne 1b
2:  ldr x0, [sp, #32]
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #48
    b free

// Linux ARM64 openat: O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC and
// optionally O_PATH for search-only directory components.
entry vx_ext_directoryOpen
    cmp x2, #0
    mov x2, #0xc000
    movk x2, #8, lsl #16
    b.eq 1f
    orr x2, x2, #0x200000
1:  mov x3, #0
    mov x8, #56
    svc #0
    ret

entry vx_ext_directoryClose
    mov x8, #57
    svc #0
    ret

// getdents64 takes the borrowed buffer and capacity in x1 and x2.
entry vx_ext_directoryRead
    mov x8, #61
    svc #0
    ret

entry vx_ext_directoryStat
    cmp x2, #128
    b.lo .Lshort_stat
    mov x8, #80
    svc #0
    ret

entry vx_ext_directoryEntry
    cmp x3, #128
    b.lo .Lshort_stat
    mov x3, #256                    // AT_SYMLINK_NOFOLLOW
    mov x8, #79
    svc #0
    ret
.Lshort_stat:
    mov x0, #-22
    ret

entry vx_ext_directoryError
    b .Lfile_error
