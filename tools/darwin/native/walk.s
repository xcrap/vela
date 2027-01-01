// Kernels for the fs module's directory traversal. See search.s for the ABI.
//
// hook user_9600_fs_walkSettled .Nwalk_settled
.text
.p2align 2
// walkSettled(fd). XNU fills a read of a regular file on APFS and HFS+ from
// the page cache until the request or the file ends. Other filesystems,
// unmounted volumes and bad descriptors get the answer of the Vela body.
.Nwalk_settled:
    lsr x9, x0, #31
    cbnz x9, .Nwalk_settled_body
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    sub sp, sp, #2176               // struct statfs is 2168 bytes
    str xzr, [sp, #72]
    mov x1, sp
    bl _fstatfs
    ldr w9, [sp, #64]               // f_flags
    ldr x10, [sp, #72]              // the first half of f_fstypename
    mov sp, x29
    ldp x29, x30, [sp], #16
    cbnz w0, .Nwalk_settled_no
    tbz w9, #12, .Nwalk_settled_no  // MNT_LOCAL
    and x11, x10, #0xffffffff
    mov w12, #0x6668                // "hfs" and its NUL
    movk w12, #0x73, lsl #16
    cmp x11, x12
    b.eq .Nwalk_settled_yes
    and x11, x10, #0xffffffffff
    mov w12, #0x7061                // "apfs" and its NUL
    movk w12, #0x7366, lsl #16
    cmp x11, x12
    b.eq .Nwalk_settled_yes
.Nwalk_settled_no:
    mov x0, #0
    b .Nwalk_settled_body
.Nwalk_settled_yes:
    mov x0, #1
    ret
