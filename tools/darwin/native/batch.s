// Shared windows for batch.vel. native/search.s explains the kernel ABI.
//
// hook user_9600_batch_hostCores .Nbatch_cores
// hook user_9600_batch_windowOpen .Nbatch_open
// hook user_9600_batch_windowClose .Nbatch_close
// hook user_9600_batch_windowSplit .Nbatch_split
// hook user_9600_batch_windowLoad .Nbatch_load
// hook user_9600_batch_windowStore .Nbatch_store
// hook user_9600_batch_windowSwap .Nbatch_swap
// hook user_9600_batch_windowClaim .Nbatch_claim
// hook user_9600_batch_windowWrite .Nbatch_write
// hook user_9600_batch_windowBlob .Nbatch_blob
// hook user_9600_batch_windowText .Nbatch_text
//
// A window is anonymous shared memory that workers inherit at fork. Vela
// code only ever holds its number from 1 to 16. The address and size stay
// in the table below, so no caller can name memory here. Each operation
// checks its number, alignment and range against that table before the
// first access and otherwise runs the Vela body, which reports the misuse.
// Another process can change a window at any time. Nothing here reads a
// length or an index from one. Results are copied or detached before use.
.bss
.p2align 4
.Nbatch_table:                            // sixteen [address, size] pairs
    .skip 256

.section .rodata
.Nbatch_performance:
    .asciz "hw.perflevel0.logicalcpu"

.text
.p2align 2
// Load the address and size of window x0 into x9 and x10, using x11.
.macro window body
    sub x11, x0, #1
    cmp x11, #16
    b.hs \body
    adrp x9, .Nbatch_table
    add x9, x9, :lo12:.Nbatch_table
    add x9, x9, x11, lsl #4
    ldp x9, x10, [x9]
    cbz x9, \body
.endm
// Point x9 at an aligned word. Sizes are whole pages, so an aligned
// offset below the size leaves room for all eight bytes.
.macro window_word offset, body
    window \body
    tst \offset, #7
    b.ne \body
    cmp \offset, x10
    b.hs \body
    add x9, x9, \offset
.endm
// Point x9 at a byte range without adding its offset and length.
.macro window_span offset, length, body
    window \body
    subs x10, x10, \offset
    b.lo \body
    cmp \length, x10
    b.hi \body
    add x9, x9, \offset
.endm

.Nbatch_cores:
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    mov x9, #4
    stp xzr, x9, [sp, #16]          // value, its length
    adrp x0, .Nbatch_performance
    add x0, x0, :lo12:.Nbatch_performance
    add x1, sp, #16
    add x2, sp, #24
    mov x3, #0
    mov x4, #0
    bl _sysctlbyname
    ldr w9, [sp, #16]
    ldp x29, x30, [sp], #32
    cbnz w0, .Nbatch_cores_body
    cbz w9, .Nbatch_cores_body
    mov x0, x9
    ret

// Reserve address space only. Pages get memory when first written. Zero
// means that no window is available and the caller uses channels instead.
.Nbatch_open:
    sub x9, x0, #1
    lsr x9, x9, #36                 // 1 byte to 64 GiB
    cbnz x9, .Nbatch_open_body
    adrp x10, .Nbatch_table
    add x10, x10, :lo12:.Nbatch_table
    mov x11, #0
1:  add x13, x10, x11, lsl #4
    ldr x12, [x13]
    cbz x12, 2f
    add x11, x11, #1
    cmp x11, #16
    b.lo 1b
    b .Nbatch_open_body
2:  stp x29, x30, [sp, #-32]!
    mov x29, sp
    add x9, x0, #4, lsl #12
    sub x9, x9, #1
    and x1, x9, #-16384
    str x13, [sp, #16]
    str x1, [sp, #24]
    mov x0, #0
    mov x2, #3                      // PROT_READ | PROT_WRITE
    mov x3, #0x1001                 // MAP_ANON | MAP_SHARED
    mov x4, #-1
    mov x5, #0
    bl _mmap
    ldp x9, x10, [sp, #16]
    ldp x29, x30, [sp], #32
    cmn x0, #1
    b.eq 3f
    stp x0, x10, [x9]
    adrp x10, .Nbatch_table
    add x10, x10, :lo12:.Nbatch_table
    sub x0, x9, x10
    lsr x0, x0, #4
    add x0, x0, #1
    ret
3:  mov x0, #0
    ret

.Nbatch_close:
    window .Nbatch_close_body
    adrp x12, .Nbatch_table
    add x12, x12, :lo12:.Nbatch_table
    add x12, x12, x11, lsl #4
    stp xzr, xzr, [x12]
    stp x29, x30, [sp, #-16]!
    mov x29, sp
    mov x0, x9
    mov x1, x10
    bl _munmap
    ldp x29, x30, [sp], #16
    ret

// windowSplit(window, at, size, each). Give every `each` bytes of a range
// shared memory of their own, which clears them. Taking a snapshot costs
// time for every page of the memory object below its end, so small objects
// keep it cheap. Workers must not exist yet. All three numbers are whole
// pages and there are at most 64 parts.
.Nbatch_split:
    cbz x3, .Nbatch_split_body
    orr x12, x1, x2
    orr x12, x12, x3
    tst x12, #16383
    b.ne .Nbatch_split_body
    window_span x1, x2, .Nbatch_split_body
    udiv x12, x2, x3
    cmp x12, #64
    b.hi .Nbatch_split_body
    msub x13, x12, x3, x2
    cbnz x13, .Nbatch_split_body
    stp x29, x30, [sp, #-48]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    str x21, [sp, #32]
    mov x19, x9
    add x20, x9, x2
    mov x21, x3
1:  cmp x19, x20
    b.hs 2f
    mov x0, x19
    mov x1, x21
    mov x2, #3                      // PROT_READ | PROT_WRITE
    mov x3, #0x1011                 // MAP_ANON | MAP_FIXED | MAP_SHARED
    mov x4, #-1
    mov x5, #0
    bl _mmap
    cmp x0, x19
    add x19, x19, x21
    b.eq 1b
    mov x0, #0
    b 3f
2:  mov x0, #1
3:  ldp x19, x20, [sp, #16]
    ldr x21, [sp, #32]
    ldp x29, x30, [sp], #48
    ret

// Word operations are sequentially consistent. A store followed by a load
// of another word on both sides of a handshake cannot miss each other.
.Nbatch_load:
    window_word x1, .Nbatch_load_body
    ldar x0, [x9]
    ret
.Nbatch_store:
    window_word x1, .Nbatch_store_body
    stlr x2, [x9]
    ret
.Nbatch_swap:
    window_word x1, .Nbatch_swap_body
    swpal x2, x0, [x9]
    ret

// windowClaim(window, cursor, table, count, tag). Mark the first zero byte
// of the table at or after the cursor and return its index, or count. One
// atomic exchange records both that an item is taken and by whom.
.Nbatch_claim:
    sub x12, x4, #1
    cmp x12, #255
    b.hs .Nbatch_claim_body
    window_span x2, x3, .Nbatch_claim_body
    mov x12, x9
    window_word x1, .Nbatch_claim_body
    ldar x13, [x9]
1:  cmp x13, x3
    b.hs 3f
    add x14, x12, x13
    mov w15, #0
    casalb w15, w4, [x14]
    add x13, x13, #1
    cbnz w15, 1b
    ldumaxal x13, x15, [x9]
    sub x0, x13, #1
    ret
3:  mov x0, x3
    ret

// windowWrite(window, at, data, start, count). Resolve the source once,
// check both ranges, then copy.
.Nbatch_write:
    window_span x1, x4, .Nbatch_write_body
    mov x12, x2
    tbz x2, #63, 1f
    and x12, x2, #0x7fffffffffffffff
1:  ldur x13, [x12, #-8]
    tbz x2, #63, 2f
    ldr x12, [x12]
2:  subs x13, x13, x3
    b.lo .Nbatch_write_body
    cmp x4, x13
    b.hi .Nbatch_write_body
    add x12, x12, x3
    subs x4, x4, #64
    b.lo 4f
3:  ldp q0, q1, [x12], #32
    ldp q2, q3, [x12], #32
    stp q0, q1, [x9], #32
    stp q2, q3, [x9], #32
    subs x4, x4, #64
    b.hs 3b
4:  adds x4, x4, #64
    b.eq 7f
    subs x4, x4, #8
    b.lo 6f
5:  ldr x13, [x12], #8
    str x13, [x9], #8
    subs x4, x4, #8
    b.hs 5b
6:  adds x4, x4, #8
    b.eq 7f
8:  ldrb w13, [x12], #1
    strb w13, [x9], #1
    subs x4, x4, #1
    b.ne 8b
7:  mov x0, #1
    ret

// Return a private value with the x2 bytes at window address x1. From
// 1 MiB on a value has a mapping of its own. If it lies like the source
// within its pages, take a copy-on-write snapshot of the whole pages in
// between and copy only both ends. The kernel detaches the snapshot before
// it returns: a later write to the window, by any process, goes to another
// page. Nothing outside the value's own bytes is replaced.
.Nbatch_take:
    cmp x2, #256, lsl #12
    b.lo .Kstring
    stp x29, x30, [sp, #-112]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    str x23, [sp, #48]
    mov x21, x1
    mov x22, x2
    mov x0, x2
    bl .Aoverwrite_bytes_v1
    mov x19, x0
    mov x1, x21
    mov x2, x22
    eor x9, x0, x21
    tst x9, #16383
    b.ne 2f
    neg x9, x0
    and x20, x9, #16383             // bytes before the first whole page
    mov x2, x20
    bl .Kcopy
    sub x23, x22, x20
    and x23, x23, #-16384           // bytes in whole pages
    bl _task_self_trap
    mov w5, w0
    add x9, x19, x20
    str x9, [sp, #64]
    add x9, sp, #72
    add x10, sp, #76
    stp x9, x10, [sp, #80]
    sub sp, sp, #32
    stp x9, x10, [sp]               // current and maximum protection
    mov w9, #1                      // VM_INHERIT_COPY
    str w9, [sp, #16]
    add x1, x29, #64
    mov x2, x23
    mov x3, #0
    mov w4, #0x4000                 // VM_FLAGS_FIXED | VM_FLAGS_OVERWRITE
    add x6, x21, x20
    mov w7, #1                      // copy
    bl _mach_vm_remap
    add sp, sp, #32
    cbnz w0, 4f
1:  add x20, x20, x23
    add x0, x19, x20
    add x1, x21, x20
    sub x2, x22, x20
2:  bl .Kcopy
    mov x0, x19
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldr x23, [sp, #48]
    ldp x29, x30, [sp], #112
    ret
4:  // No snapshot. Make sure that the pages exist and copy them.
    add x0, x19, x20
    mov x1, x23
    mov x2, #3
    mov x3, #0x1012                 // MAP_ANON | MAP_FIXED | MAP_PRIVATE
    mov x4, #-1
    mov x5, #0
    bl _mmap
    cmn x0, #1
    b.eq vc_trap
    add x0, x19, x20
    add x1, x21, x20
    mov x2, x23
    bl .Kcopy
    b 1b

// Copy a range into a new immutable value. Text is validated in its own
// copy, where a worker can no longer change it.
.Nbatch_blob:
    window_span x1, x2, .Nbatch_blob_body
    mov x1, x9
    stp x29, x30, [sp, #-16]!
    bl .Nbatch_take
    ldp x29, x30, [sp], #16
    b vc_success
.Nbatch_text:
    window_span x1, x2, .Nbatch_text_body
    mov x1, x9
    stp x29, x30, [sp, #-16]!
    bl .Nbatch_take
    ldp x29, x30, [sp], #16
    b .Vowned_text
