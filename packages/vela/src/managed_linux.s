// glibc calls main with argc and argv. The managed file adapter expects
// one word of argc immediately before argv. Save the two values separately
// here and access them using the ABI of the shared argument adapter.
.bss
.p2align 3
.Linitial_stack:
    .skip 8
.text
.globl main
main:
    // Preserve argv[argc] and all environment pointers. The C startup ABI
    // provides the original Linux argv vector, but does not guarantee that
    // the preceding word is argc. Make a private copy of that vector.
    stp x19, x30, [sp, #-32]!
    stp x0, x1, [sp, #16]
    add x0, x0, #1
    lsl x0, x0, #3
    bl _malloc
    cbz x0, .Laborted
    mov x19, x0
    ldp x2, x1, [sp, #16]
    str x2, [x0], #8
    lsl x2, x2, #3
    bl _memcpy
    adrp x9, .Linitial_stack
    str x19, [x9, :lo12:.Linitial_stack]
    bl vx_linux_entry
    str x0, [sp, #16]
    mov x0, x19
    bl _free
    ldr x0, [sp, #16]
    ldp x19, x30, [sp], #32
    ret

.Laborted:
    b Lvx_failure
vx_fail_owned:
vx_fail:
    mov x1, x0
    ldur x2, [x0, #-8]
    mov x0, #2
    bl _write
    mov x0, #2
    adrp x1, .Lfile_lf
    add x1, x1, :lo12:.Lfile_lf
    mov x2, #1
    bl _write
    mov x0, #1
    b _exit
