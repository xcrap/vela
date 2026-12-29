# Linux x86-64 seed scanner for cross-compiling ARM64 programs.
# The source is not NUL terminated. Never load a byte past the slice.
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

# Return the consumed length in rax and line break flag in rdx.
.globl vela_scan_trivia
vela_scan_trivia:
    xor %eax, %eax
    xor %edx, %edx
.Lspace:
    cmp %rsi, %rax
    jae .Ldone
    movzbl (%rdi,%rax), %ecx
    cmp $32, %cl
    je .Ladvance
    cmp $9, %cl
    je .Ladvance
    cmp $10, %cl
    je .Lline
    cmp $13, %cl
    je .Lline
    cmp $47, %cl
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
    cmp $10, %cl
    je .Lline
    cmp $13, %cl
    je .Lline
    inc %rax
    jmp .Lcomment
.Lline:
    mov $1, %edx
.Ladvance:
    inc %rax
    jmp .Lspace
.Ldone:
    ret
.section .note.GNU-stack,"",@progbits
