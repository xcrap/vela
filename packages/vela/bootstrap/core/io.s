// Linux AArch64 bootstrap linker adapters. The pointer in each argument
// follows an eight-byte length. Only the owned path copy is NUL-terminated.
.section .rodata
.p2align 3
    .quad .Koutput_end - .Koutput
.Koutput:
    .ascii "cannot write output file"
.Koutput_end:
.p2align 3
    .quad .Kmissing_source_text_end - .Kmissing_source_text
.Kmissing_source_text:
    .ascii ": No such file or directory"
.Kmissing_source_text_end:

.text
// contains(haystack, needle). x3 counts the remaining starts after the
// current one. Never read a candidate that cannot fit the entire needle.
vc_contains:
    ldur x2, [x1, #-8]
    cbz x2, .Kcontains_yes
    ldur x3, [x0, #-8]
    subs x3, x3, x2
    b.lo .Kcontains_no
    ldrb w4, [x1]
.Kcandidate:
    ldrb w5, [x0]
    cmp w5, w4
    b.ne .Kadvance
    mov x6, #1
.Kmatch:
    cmp x6, x2
    b.eq .Kcontains_yes
    ldrb w5, [x0, x6]
    ldrb w7, [x1, x6]
    add x6, x6, #1
    cmp w5, w7
    b.eq .Kmatch
.Kadvance:
    add x0, x0, #1
    subs x3, x3, #1
    b.hs .Kcandidate
.Kcontains_no:
    mov x0, #0
    ret
.Kcontains_yes:
    mov x0, #1
    ret

// A bootstrap readFile result can distinguish an absent sibling from
// an invalid input. Pin the parent through openat and reject links,
// nonregular files and invalid UTF-8 before the loader sees the source.
vc_read_source:
    stp x0, x30, [sp, #-16]!
    bl .Kparent
    // A package search can also miss an intermediate directory. Keep
    // links, inaccessible parents and malformed paths distinct from ENOENT.
    cmn x0, #2
    b.eq .Ksource_missing
    tbnz x0, #63, .Ksource_error
.Ksource_open:
    mov x0, x9
    mov x1, x10
    mov x2, #0x8900                // O_NOFOLLOW | O_NONBLOCK | O_NOCTTY
    movk x2, #8, lsl #16           // O_CLOEXEC
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Ksource_open
    mov x14, x0
    cmn x9, #100
    b.eq .Ksource_child
    mov x0, x9
    mov x8, #57
    svc #0
.Ksource_child:
    cmn x14, #2                    // ENOENT on the final component only
    b.eq .Ksource_missing
    tbnz x14, #63, .Ksource_error
    sub sp, sp, #128
.Ksource_stat:
    mov x0, x14
    mov x1, sp
    mov x8, #80
    svc #0
    cmn x0, #4
    b.eq .Ksource_stat
    ldr w9, [sp, #16]
    add sp, sp, #128
    cbnz x0, .Ksource_abort
    and w9, w9, #0xf000
    cmp w9, #0x8000                // S_IFREG
    b.ne .Ksource_abort
    mov x0, x14
    bl .Ksource_read
    cbz x0, .Ksource_error
    tbnz x0, #63, .Ksource_error
    ldp x9, x30, [sp], #16
    b vc_success
.Ksource_abort:
    mov x0, x14
    mov x8, #57
    svc #0
.Ksource_error:
    adrp x0, .Kio
    add x0, x0, :lo12:.Kio
    ldp x9, x30, [sp], #16
    b vc_failure
.Ksource_missing:
    ldr x0, [sp]
    adrp x1, .Kmissing_source_text
    add x1, x1, :lo12:.Kmissing_source_text
    bl vc_plus
    ldp x9, x30, [sp], #16
    b vc_failure

// writeBlob(path, freeze(data))? publishes only an exclusive new file.
vc_write_blob:
    stp x1, x30, [sp, #-16]!
    bl .Kparent
    ldp x12, x30, [sp], #16
    tbnz x0, #63, .Koutput_error
    ldur x13, [x12, #-8]
    b .Kcreate

// Keep the checked directory descriptor in x9 and the basename in x10.
// Used by both the linker and the standalone source loader. On failure
// x0 holds a negative errno and no descriptor remains open.
.Kparent:
    ldur x2, [x0, #-8]
    cbz x2, .Kbad_path
    cmp x2, #4095
    b.hi .Kbad_path
    mov x3, #0
.Kcheck_path:
    ldrb w4, [x0, x3]
    cbz w4, .Kbad_path
    add x3, x3, #1
    cmp x3, x2
    b.lo .Kcheck_path
    stp x29, x30, [sp, #-16]!
    mov x1, x0
    bl .Kstring
    ldp x29, x30, [sp], #16

// Walk directory components one at a time with O_PATH, O_DIRECTORY,
// O_NOFOLLOW and O_CLOEXEC. Keep the parent pinned through creation.
// x9 is AT_FDCWD or the current directory fd. x10 starts a component.
    mov x9, #-100
    mov x10, x0
    mov x11, x0
// Keep leading slashes on the first absolute component.
.Kleading:
    ldrb w0, [x11]
    cmp w0, #47
    b.ne .Kscan_path
    add x11, x11, #1
    b .Kleading
.Kscan_path:
    ldrb w0, [x11]
    cbz w0, .Kparent_done
    cmp w0, #47
    b.eq .Kcomponent
    add x11, x11, #1
    b .Kscan_path
.Kcomponent:
    strb wzr, [x11]
    mov x1, x10
.Kopen_dir:
    mov x0, x9
    mov x2, #0xc000
    movk x2, #40, lsl #16
    mov x3, #0
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Kopen_dir
    tbnz x0, #63, .Kparent_error
    mov x14, x0
    cmn x9, #100
    b.eq .Knext_dir
    mov x0, x9
    mov x8, #57
    svc #0
.Knext_dir:
    mov x9, x14
.Kskip_slash:
    add x11, x11, #1
    ldrb w0, [x11]
    cmp w0, #47
    b.eq .Kskip_slash
    cbz w0, .Kempty_name
    mov x10, x11
    b .Kscan_path

.Kparent_done:
    mov x0, #0
    ret
.Kempty_name:
    mov x0, #-22
.Kparent_error:
    cmn x9, #100
    b.eq .Kparent_return
    mov x14, x0
    mov x0, x9
    mov x8, #57
    svc #0
    mov x0, x14
.Kparent_return:
    ret
.Kbad_path:
    mov x0, #-22
    ret

// openat(O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600).
// The flags use the AArch64 values. The caller grants execute permission
// only after the linker returns successfully.
.Kcreate:
    mov x0, x9
    mov x1, x10
    mov x2, #0x80c1
    movk x2, #8, lsl #16
    mov x3, #384
    mov x8, #56
    svc #0
    cmn x0, #4
    b.eq .Kcreate
    tbnz x0, #63, .Koutput_error
    mov x14, x0
    cbz x13, .Kfinish_blob
.Kwrite_blob:
    mov x0, x14
    mov x1, x12
    mov x2, x13
    mov x8, #64
    svc #0
    cmn x0, #4
    b.eq .Kwrite_blob
    cbz x0, .Kabort_blob
    cmp x0, x13
    b.hi .Kabort_blob
    add x12, x12, x0
    subs x13, x13, x0
    b.ne .Kwrite_blob
.Kfinish_blob:
    // Linux consumes the descriptor even on a delayed close error.
    mov x0, x14
    mov x8, #57
    svc #0
    cbnz x0, .Kremove_blob
    cmn x9, #100
    b.eq .Kblob_written
    mov x0, x9
    mov x8, #57
    svc #0
.Kblob_written:
    mov x0, #0
    ret
.Kabort_blob:
    mov x0, x14
    mov x8, #57
    svc #0
.Kremove_blob:
    // Only reached after our exclusive create. Discard an incomplete
    // output via the same directory descriptor before exiting.
    mov x0, x9
    mov x1, x10
    mov x2, #0
    mov x8, #35
    svc #0
.Koutput_error:
    adrp x0, .Koutput
    add x0, x0, :lo12:.Koutput
    b vc_fail
