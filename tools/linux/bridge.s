// One process-local register bank and Vela stack. Each C call enters
// synchronously. Library callers wait their turn. Recursive entry traps.
.bss
.Lbusy:
    .long 0
.p2align 12
.Lguard:
    .skip 65536
    .skip 33554432
.Ltop:
    .skip 4194304

.text
.Lenter:
    push %rbp
    push %rbx
    push %r12
    push %r13
    push %r14
    push %r15
    push %rax
    .ifdef VELA_LIBRARY
    // Keep the owner thread ID to reject recursive entry. Preserve the
    // fourth argument across gettid and sched_yield (syscall clobbers rcx).
    push %rcx
    mov $186, %eax
    syscall
    test %eax, %eax
    jle .Linvalid
    mov %eax, %r10d
.Lacquire:
    xor %eax, %eax
    lock cmpxchg %r10d, .Lbusy(%rip)
    je .Lacquired
    cmp %r10d, %eax
    je .Linvalid
    mov $24, %eax
    syscall
    jmp .Lacquire
.Lacquired:
    pop %rcx
    .else
    mov $1, %al
    xchg %al, .Lbusy(%rip)
    test %al, %al
    jnz .Linvalid
    .endif
    lea .Lbank(%rip), %r15
    cmpq $0, 520(%r15)
    jne .Lready
    // Protect the lower edge of the language stack once per process.
    push %rdi
    push %rsi
    push %rdx
    push %rcx
    mov $10, %eax
    lea .Lguard(%rip), %rdi
    mov $65536, %esi
    xor %edx, %edx
    syscall
    pop %rcx
    pop %rdx
    pop %rsi
    pop %rdi
    test %rax, %rax
    jnz .Linvalid
    lea .Limage(%rip), %rax
    mov %rax, 520(%r15)
.Lready:
    movq $514, 512(%r15)
    lea .Ltop(%rip), %rax
    mov %rax, 248(%r15)
    mov %rax, vx_args(%rip)
    lea .Lleave(%rip), %rax
    mov %rax, 240(%r15)
    // Keep host RSP 16-byte aligned until leaving Vela.
    mov (%rsp), %rax
    jmp *%rax

.Lleave:
    call vx_spill
.Lleave_bank:
    mov (%r15), %rax
    movl $0, .Lbusy(%rip)
    add $8, %rsp
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rbx
    pop %rbp
    ret

// Recreate argc, argv[], NULL, envp[], NULL at the top of the Vela
// stack. Pointers stay valid for the duration of the process.
.Larguments:
    mov %edi, %ecx
    cmp $524285, %ecx
    ja .Linvalid
    lea .Ltop(%rip), %rdi
    mov %rcx, (%rdi)
    add $8, %rdi
    inc %ecx
    rep movsq
    lea .Ltop+4194304(%rip), %rcx
1:
    cmp %rcx, %rdi
    jae .Linvalid
    mov (%rdx), %rax
    mov %rax, (%rdi)
    add $8, %rdx
    add $8, %rdi
    test %rax, %rax
    jne 1b
    ret

.Lcopy_string:
    test %rax, %rax
    jz .Linvalid
    mov -8(%rax), %rdx
.Lcopy_bytes:
    mov %rax, 8(%r15)
    mov %rdx, 16(%r15)
    lea 1f(%rip), %rax
    mov %rax, 240(%r15)
    call vx_fill
    jmp vx_copy
1:
    call vx_spill
    ret

.Linvalid:
    ud2
