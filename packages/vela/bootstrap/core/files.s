// Recoverable file I/O for hosted programs. Keep the bootstrap compiler's
// fail-fast vc_input and the linker's exclusive vc_write_blob independent.
.text
vc_read_blob:
    mov x2, #1
    b .Fread_start
vc_read_file:
    mov x2, #0
.Fread_start:
    mov x1, #0
    b .Fstart
vc_write_file:
    mov x2, #0
.Fstart:
    stp x19, x20, [sp, #-64]!
    stp x21, x22, [sp, #16]
    stp x23, x30, [sp, #32]
    str x2, [sp, #48]
    mov x19, x0
    mov x21, x1                    // zero for reads, borrowed contents for writes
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
    // A read only needs a terminated path until openat completes.
    // Keep short paths on the stack, including across EINTR retries.
    mov x22, sp
    cbnz x21, .Fowned_path
    cmp x2, #256
    b.hs .Fowned_path
    sub sp, sp, #256
    mov x20, sp
    strb wzr, [x20, x2]
    mov x0, x20
    mov x1, x19
    bl .Kcopy
    b .Fopen
.Fowned_path:
    mov x1, x19
    bl .Kstring
    mov x20, x0
    cbnz x21, .Finspect
    // Like readFile, accept streams and follow links (e.g. resolv.conf).
.Fopen:
    mov x0, #-100
    mov x1, x20
    mov x2, #524288
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Fopen
    mov sp, x22
    tbnz x0, #63, .Ferror
    mov x20, x0
    adrp x21, .Ksource
    add x21, x21, :lo12:.Ksource
    mov x22, #0
    adrp x23, .Kinput_limit
    ldr x23, [x23, :lo12:.Kinput_limit]
    // A regular file can fill its final private buffer directly. Treat
    // st_size only as a hint. Descriptors without a size (including the
    // Darwin adapter), short inputs and streams retain the shared path.
    str xzr, [sp, #56]
    sub sp, sp, #128
    str xzr, [sp, #48]
    mov x0, x20
    mov x1, sp
    mov x8, #80
    svc #0
    ldr w9, [sp, #16]
    ldr x10, [sp, #48]
    add sp, sp, #128
    cbnz x0, .Fread
    and w9, w9, #0xf000
    cmp w9, #0x8000
    b.ne .Fread
    cmp x10, #16, lsl #12
    b.lo .Fread
    cmp x10, x23
    b.hi .Fread
    str x23, [sp, #56]
    mov x23, x10
    mov x0, x23
    bl vc_bytes
    mov x21, x0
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
    // If the file grew, the probe occupied the spare NUL. Keep the
    // entire prefix including that byte and continue from the same fd.
    ldr x23, [sp, #56]
    cmp x22, x23
    b.hi .Ftoo_large
    str xzr, [sp, #56]
    mov x1, x21
    mov x2, x22
    adrp x21, .Ksource
    add x21, x21, :lo12:.Ksource
    mov x0, x21
    bl .Kcopy
    b .Fread
.Ftoo_large:
    mov x0, #-27
    b .Fabort
.Feof:
    mov x0, x20
    bl vc_osClose
    cbnz x0, .Ferror
    ldr x9, [sp, #48]
    ldr x10, [sp, #56]
    cbz x10, .Fshared
    // A short read leaves zero-filled padding. Only bytes actually
    // received are visible to validation, the caller and the collector.
    stur x22, [x21, #-8]
    mov x0, x21
    cbnz x9, .Fowned_blob
    bl .Vowned_text
    b .Freturn
.Fowned_blob:
    bl vc_success
    b .Freturn
.Fshared:
    cbnz x9, .Fblob
    // A temporary read-only view lets vc_as_text validate and copy exactly
    // once. No returned value aliases the reusable input buffer.
    stp x22, x21, [sp, #48]
    add x0, sp, #56
    orr x0, x0, #0x8000000000000000
    bl vc_as_text
    b .Freturn
.Fblob:
    mov x1, x21
    mov x2, x22
    bl .Kstring
    bl vc_success
    b .Freturn

// writeFile can rendezvous with a reader on a named pipe. Keep the
// descriptor API itself nonblocking and restricted to regular files.
.Finspect:
    sub sp, sp, #128
.Fstat:
    mov x0, #-100
    mov x1, x20
    mov x2, sp
    mov x3, #256                   // AT_SYMLINK_NOFOLLOW
    mov x8, #79                    // newfstatat
    svc #0
    cmn x0, #4
    b.eq .Fstat
    ldr w9, [sp, #16]
    ldp x22, x23, [sp]
    add sp, sp, #128
    cbnz x0, .Fcreate
    and w9, w9, #0xf000
    cmp w9, #0x1000                // S_IFIFO
    b.ne .Fcreate
.Fpipe:
    mov x0, #-100
    mov x1, x20
    mov x2, #0x8101                // WRONLY | NOCTTY | NOFOLLOW
    movk x2, #8, lsl #16           // CLOEXEC, never create or truncate
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Fpipe
    tbnz x0, #63, .Ferror
    mov x20, x0
    // A rename during open must not redirect a write to another object.
    sub sp, sp, #128
    mov x1, sp
    mov x8, #80
    svc #0
    ldr w9, [sp, #16]
    ldp x10, x11, [sp]
    add sp, sp, #128
    cbnz x0, .Fabort
    mov x0, #-22
    and w9, w9, #0xf000
    cmp w9, #0x1000
    b.ne .Fabort
    cmp x10, x22                   // st_dev
    b.ne .Fabort
    cmp x11, x23                   // st_ino
    b.ne .Fabort
    b .Fbegin_write
.Fcreate:
    mov x0, x20
    mov x1, #1                     // no-follow, truncate only a regular file
    bl .Ksys_osOpen                // already terminated and checked above
    cmn x0, #4
    b.eq .Fcreate
    tbnz x0, #63, .Ferror
    mov x20, x0
.Fbegin_write:
    mov x22, #0
    ldur x23, [x21, #-8]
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

.Ferror:
    mov x1, x0
    mov x0, x19
    bl .Freport
.Freturn:
    ldp x23, x30, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #64
    ret

// Keep the full UTF-8 path and use a stable suffix without libc strerror.
// File and directory services share this Result(path, negative errno).
.Freport:
    stp x0, x30, [sp, #-16]!
    neg x9, x1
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
    ldr x0, [sp]
    bl vc_plus
    ldp x9, x30, [sp], #16
    b vc_failure

.section .rodata
.Fmessages:
    .byte 2
    .asciz ": No such file or directory"
    .byte 12
    .asciz ": Cannot allocate memory"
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
