// Linux x86-64 seed scanner. The input need not have a sentinel.
// Return the byte count in rax, and the second word of Trivia in rdx.
.text
.globl vela_scan_word
vela_scan_word:
    xor %eax, %eax
.Lword:
    cmp %rsi, %rax
    jae .Ldone
    movzbl (%rdi,%rax), %ecx
    cmp $95, %ecx
    je .Lnext
    lea -48(%rcx), %edx
    cmp $9, %edx
    jbe .Lnext
    or $32, %ecx
    sub $97, %ecx
    cmp $25, %ecx
    ja .Ldone
.Lnext:
    inc %rax
    jmp .Lword
.Ldone:
    ret

.globl vela_scan_trivia
vela_scan_trivia:
    xor %eax, %eax
    xor %edx, %edx
.Lspace:
    cmp %rsi, %rax
    jae .Ldone
    movzbl (%rdi,%rax), %ecx
    cmp $32, %ecx
    je .Lskip
    cmp $9, %ecx
    je .Lskip
    cmp $10, %ecx
    je .Lline
    cmp $13, %ecx
    je .Lline
    cmp $47, %ecx
    jne .Ldone
    lea 1(%rax), %rcx
    cmp %rsi, %rcx
    jae .Ldone
    cmpb $47, (%rdi,%rcx)
    jne .Ldone
    add $2, %rax
.Lcomment:
    cmp %rsi, %rax
    jae .Ldone
    movzbl (%rdi,%rax), %ecx
    cmp $10, %ecx
    je .Lline
    cmp $13, %ecx
    je .Lline
    inc %rax
    jmp .Lcomment
.Lline:
    mov $1, %edx
.Lskip:
    inc %rax
    jmp .Lspace
.section .note.GNU-stack,"",@progbits
