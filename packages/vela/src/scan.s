#if defined(__x86_64__)
#include "x86/scan.s"
#else
// Vela's scanner for Darwin arm64. Both leaf functions take a byte pointer
// in x0 and its remaining length in x1. The source has no NUL sentinel.
// Only caller-saved registers are used. Every load is strictly in bounds.

.text
.p2align 4
.globl _vela_scan_word
_vela_scan_word:
    // The Rust lexer has recognized the initial ASCII letter, digit or '_'.
    // Run over [A-Za-z0-9_]*. Parsing validates the radix of numeric words.
    mov     x2, #0
    cbz     x1, Lword_end
Lword:
    ldrb    w3, [x0, x2]
    orr     w4, w3, #32
    sub     w4, w4, #97        // fold ASCII case and subtract 'a'
    cmp     w4, #25
    b.ls    Lword_next
    sub     w4, w3, #48
    cmp     w4, #9
    b.ls    Lword_next
    cmp     w3, #95
    b.ne    Lword_end
Lword_next:
    add     x2, x2, #1
    cmp     x2, x1
    b.lo    Lword
Lword_end:
    mov     x0, x2
    ret

.p2align 4
.globl _vela_scan_trivia
_vela_scan_trivia:
    // Return a C pair: consumed length in x0, crossed a line in x1.
    mov     x2, #0
    mov     x3, #0
Lspace:
    cmp     x2, x1
    b.hs    Lspace_end
    ldrb    w4, [x0, x2]
    cmp     w4, #32
    b.eq    Lspace_next
    cmp     w4, #9
    b.eq    Lspace_next
    cmp     w4, #10
    b.eq    Lline
    cmp     w4, #13
    b.eq    Lline
    cmp     w4, #47             // '/' could be division or a comment
    b.ne    Lspace_end
    add     x5, x2, #1
    cmp     x5, x1
    b.hs    Lspace_end
    ldrb    w4, [x0, x5]
    cmp     w4, #47
    b.ne    Lspace_end
    add     x2, x5, #1
Lcomment:
    cmp     x2, x1
    b.hs    Lspace_end
    ldrb    w4, [x0, x2]
    cmp     w4, #10
    b.eq    Lline
    cmp     w4, #13
    b.eq    Lline
    add     x2, x2, #1
    b       Lcomment
Lline:
    mov     x3, #1
Lspace_next:
    add     x2, x2, #1
    b       Lspace
Lspace_end:
    mov     x0, x2
    mov     x1, x3
    ret
#endif
