// Two POSIX operations missing from /bin/sh on macOS. No arguments
// acquires flock(LOCK_EX) on the launcher's open file description.
// The parent holds fd 9 through publication and pinning, even after
// this child exits. Closing it releases the lock, including on failure.
// Two paths replace a file atomically, never moving it into a directory.
.text
.p2align 2
.globl _main
_main:
    cmp w0, #1
    b.eq Llock
    cmp w0, #3
    b.ne Lbad
    ldp x0, x1, [x1, #8]
    b _rename
Llock:
    mov w0, #9
    mov w1, #2
    b _flock
Lbad:
    mov w0, #1
    ret
