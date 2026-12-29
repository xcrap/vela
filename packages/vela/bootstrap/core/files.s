// Recoverable text I/O for hosted programs. Keep the bootstrap compiler's
// fail-fast vc_input and the linker's exclusive vc_write_blob independent.
.text
vc_read_file:
    stp x19, x20, [sp, #-64]!
    stp x21, x22, [sp, #16]
    stp x23, x30, [sp, #32]
    mov x19, x0
    // Like readFile, accept streams and follow links (e.g. resolv.conf).
    // Reject embedded NULs before making a terminated copy of the path.
    ldur x2, [x19, #-8]
    mov x0, #-36
    cmp x2, #4096
    b.hs .Ferror
    mov x0, #-22
    mov x9, #0
.Fvalidate:
    cmp x9, x2
    b.eq .Fpath
    ldrb w10, [x19, x9]
    cbz w10, .Ferror
    add x9, x9, #1
    b .Fvalidate
.Fpath:
    mov x1, x19
    bl .Kstring
    mov x20, x0
.Fopen:
    mov x0, #-100
    mov x1, x20
    mov x2, #524288
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Fopen
    tbnz x0, #63, .Ferror
    mov x20, x0
    adrp x21, .Ksource
    add x21, x21, :lo12:.Ksource
    mov x22, #0
    adrp x23, .Kinput_limit
    ldr x23, [x23, :lo12:.Kinput_limit]
.Fread:
    mov x0, x20
    add x1, x21, x22
    sub x2, x23, x22
    add x2, x2, #1                 // reserve one probe byte beyond the limit
    mov x8, #63
    svc #0
    cmn x0, #4
    b.eq .Fread
    tbnz x0, #63, .Fabort
    cbz x0, .Feof
    add x22, x22, x0
    cmp x22, x23
    b.ls .Fread
    mov x0, #-27
    b .Fabort
.Feof:
    mov x0, x20
    bl vc_osClose
    cbnz x0, .Ferror
    // A temporary read-only view lets vc_as_text validate and copy exactly
    // once. No returned value aliases the reusable input buffer.
    stp x22, x21, [sp, #48]
    add x0, sp, #56
    orr x0, x0, #0x8000000000000000
    bl vc_as_text
    b .Freturn

vc_write_file:
    stp x19, x20, [sp, #-64]!
    stp x21, x22, [sp, #16]
    stp x23, x30, [sp, #32]
    mov x19, x0
    mov x21, x1
    mov x22, #0
    ldur x23, [x21, #-8]
.Fcreate:
    mov x0, x19
    mov x1, #1                     // no-follow, truncate only a regular file
    bl vc_osOpen
    cmn x0, #4
    b.eq .Fcreate
    tbnz x0, #63, .Ferror
    mov x20, x0
.Fwrite:
    mov x0, x20
    mov x1, x21
    mov x2, x22
    subs x3, x23, x22
    b.eq .Ffinish
    bl vc_osFileWrite
    cmn x0, #4
    b.eq .Fwrite
    tbnz x0, #63, .Fabort
    cbz x0, .Fstalled
    add x22, x22, x0
    b .Fwrite
.Ffinish:
    bl vc_osClose
    cbnz x0, .Ferror
    bl vc_empty
    bl vc_success
    b .Freturn
.Fstalled:
    mov x0, #-5
.Fabort:
    mov x23, x0
    mov x0, x20
    bl vc_osClose
    mov x0, x23

// Keep the full UTF-8 path and use a stable suffix without libc strerror.
.Ferror:
    neg x9, x0
    adrp x1, .Fmessages
    add x1, x1, :lo12:.Fmessages
.Fmessage:
    ldrb w10, [x1], #1
    mov x2, #0
.Flength:
    ldrb w11, [x1, x2]
    cbz w11, .Fmatch
    add x2, x2, #1
    b .Flength
.Fmatch:
    cbz w10, .Ffound
    cmp x10, x9
    b.eq .Ffound
    add x1, x1, x2
    add x1, x1, #1
    b .Fmessage
.Ffound:
    bl .Kstring
    mov x1, x0
    mov x0, x19
    bl vc_plus
    bl vc_failure
.Freturn:
    ldp x23, x30, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #64
    ret

.section .rodata
.Fmessages:
    .byte 2
    .asciz ": No such file or directory"
    .byte 13
    .asciz ": Permission denied"
    .byte 20
    .asciz ": Not a directory"
    .byte 21
    .asciz ": Is a directory"
    .byte 22
    .asciz ": Invalid argument"
    .byte 24
    .asciz ": Too many open files"
    .byte 27
    .asciz ": File too large"
    .byte 28
    .asciz ": No space left on device"
    .byte 30
    .asciz ": Read-only file system"
    .byte 36
    .asciz ": File name too long"
    .byte 40
    .asciz ": Too many levels of symbolic links"
    .byte 0
    .asciz ": Input/output error"
.text
