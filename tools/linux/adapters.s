# Linux x86-64 native boundary. The SysV ABI returns vx_result as
# (value in RAX, error in RDX). Each owned string is preceded by its
# reference count and byte length, then followed by a zero terminator.
.section .rodata
.p2align 3
    .quad 0, 0
.Lempty:
    .byte 0
.Linvalid_text:
    .ascii "expected NUL-free UTF-8 text"
.Linvalid_end:
.Ldefault_error:
    .ascii "operation failed"
.Ldefault_end:
.Lallocation_error:
    .ascii "runtime error: allocation failed\n"
.Lallocation_end:

# Validate exactly RSI bytes at RDI. Keep both arguments for the copy.
# Bound the first continuation separately to reject non-minimal encodings,
# surrogates, and code points beyond U+10FFFF.
.section .text.vx_utf8,"ax",@progbits
.globl vx_utf8
.type vx_utf8,@function
vx_utf8:
.Lvalidate:
    xor %ecx, %ecx
    test %rsi, %rsi
    jz .Lvalid
    js .Linvalid
    test %rdi, %rdi
    jz .Linvalid
.Llead:
    movzbl (%rdi,%rcx), %eax
    inc %rcx
    test %al, %al
    jz .Linvalid
    jns .Lnext
    cmp $0xc2, %al
    jb .Linvalid
    cmp $0xf4, %al
    ja .Linvalid
    cmp %rsi, %rcx
    jae .Linvalid
    mov $1, %edx
    cmp $0xe0, %al
    jb .Lcontinuation
    inc %edx
    cmp $0xf0, %al
    jae .Lfour
    cmp $0xe0, %al
    jne 1f
    cmpb $0xa0, (%rdi,%rcx)
    jb .Linvalid
1:
    cmp $0xed, %al
    jne .Lcontinuation
    cmpb $0xa0, (%rdi,%rcx)
    jae .Linvalid
    jmp .Lcontinuation
.Lfour:
    inc %edx
    cmp $0xf0, %al
    jne 1f
    cmpb $0x90, (%rdi,%rcx)
    jb .Linvalid
1:
    cmp $0xf4, %al
    jne .Lcontinuation
    cmpb $0x90, (%rdi,%rcx)
    jae .Linvalid
.Lcontinuation:
    cmp %rsi, %rcx
    jae .Linvalid
    movzbl (%rdi,%rcx), %eax
    and $0xc0, %eax
    cmp $0x80, %eax
    jne .Linvalid
    inc %rcx
    dec %edx
    jnz .Lcontinuation
.Lnext:
    cmp %rsi, %rcx
    jb .Llead
.Lvalid:
    mov $1, %eax
    ret
.Linvalid:
    xor %eax, %eax
    ret
.size vx_utf8, .-vx_utf8

.section .text.vx_retain,"ax",@progbits
.globl vx_retain
.type vx_retain,@function
vx_retain:
    cmpq $0, -16(%rdi)
    je 1f
    addq $1, -16(%rdi)
    jc .Loom
1:
    ret
.size vx_retain, .-vx_retain

.section .text.vx_release,"ax",@progbits
.globl vx_release
.type vx_release,@function
vx_release:
    cmpq $0, -16(%rdi)
    je 1f
    subq $1, -16(%rdi)
    jne 1f
    sub $16, %rdi
.ifdef VELA_STATIC
    mov 8(%rdi), %rsi
    add $17, %rsi
    mov $11, %eax                  # munmap
    syscall
.else
    jmp free@PLT
.endif
1:
    ret
.size vx_release, .-vx_release

.section .text.vx_copy,"ax",@progbits
.Lcopy:
    lea .Lempty(%rip), %rax
    test %rsi, %rsi
    jz .Lcopied
    push %rdi
    push %rsi
    sub $8, %rsp
    lea 17(%rsi), %rdi
    test %rdi, %rdi
    js .Loom
.ifdef VELA_STATIC
    # A freestanding adapter can use vx_ok and vx_error without bringing
    # a foreign allocator into the process.
    mov %rdi, %rsi
    xor %edi, %edi
    mov $3, %edx                  # PROT_READ | PROT_WRITE
    mov $0x22, %r10d              # MAP_PRIVATE | MAP_ANONYMOUS
    mov $-1, %r8d
    xor %r9d, %r9d
    mov $9, %eax                  # mmap
    syscall
    cmp $-4095, %rax
    jae .Loom
.else
    call malloc@PLT
    test %rax, %rax
    jz .Loom
.endif
    add $8, %rsp
    pop %rcx
    pop %rsi
    movq $1, (%rax)
    mov %rcx, 8(%rax)
    add $16, %rax
    mov %rax, %rdi
    rep movsb
    movb $0, (%rdi)
.Lcopied:
    ret

.section .text.vx_oom,"ax",@progbits
.Loom:
    mov $1, %eax
    mov $2, %edi
    lea .Lallocation_error(%rip), %rsi
    mov $(.Lallocation_end-.Lallocation_error), %edx
    syscall
    mov $70, %edi
.ifdef VELA_STATIC
    mov $231, %eax                # exit_group
    syscall
.else
    and $-16, %rsp
    call exit@PLT
.endif
    ud2

.section .text.vx_result,"ax",@progbits
.globl vx_ok
.type vx_ok,@function
vx_ok:
    sub $8, %rsp
    call .Lvalidate
    test %eax, %eax
    jz .Ltext_error
    call .Lcopy
    lea .Lempty(%rip), %rdx
    add $8, %rsp
    ret
.Ltext_error:
    lea .Linvalid_text(%rip), %rdi
    mov $(.Linvalid_end-.Linvalid_text), %esi
    jmp .Lerror_copy
.size vx_ok, .-vx_ok

.globl vx_error
.type vx_error,@function
vx_error:
    sub $8, %rsp
    test %rdi, %rdi
    jz .Lfallback
    xor %esi, %esi
1:
    cmpb $0, (%rdi,%rsi)
    je 2f
    inc %rsi
    jmp 1b
2:
    test %rsi, %rsi
    jz .Lfallback
    call .Lvalidate
    test %eax, %eax
    jnz .Lerror_copy
.Lfallback:
    lea .Ldefault_error(%rip), %rdi
    mov $(.Ldefault_end-.Ldefault_error), %esi
.Lerror_copy:
    call .Lcopy
    mov %rax, %rdx
    lea .Lempty(%rip), %rax
    add $8, %rsp
    ret
.size vx_error, .-vx_error

# A vx_count has a number in RAX, not a string. Error pointers use the
# immutable (zero reference count) form accepted by vx_retain/vx_release.
.section .rodata.vx_net_watch_fd,"a",@progbits
.macro watch_text symbol, message
    .p2align 3
    .quad 0, .Lwatch_end\@ - \symbol - 1
\symbol:
    .asciz "\message"
.Lwatch_end\@:
.endm
    watch_text .Lno_slot, "missing socket slot"
    watch_text .Lcancelled, "cancelled"
    watch_text .Lbusy_slot, "invalid socket state"
    watch_text .Lblocking, "expected a nonblocking socket"
    watch_text .Lwatch_failed, "socket error"
    watch_text .Lperm, "Operation not permitted"
    watch_text .Lintr, "Interrupted system call"
    watch_text .Lbadfd, "Bad file descriptor"
    watch_text .Lagain, "would block"
    watch_text .Lnomem, "Cannot allocate memory"
    watch_text .Laccess, "Permission denied"
    watch_text .Lfault, "Bad address"
    watch_text .Linval, "Invalid argument"
    watch_text .Lnfile, "Too many open files in system"
    watch_text .Lmfile, "Too many open files"
    watch_text .Lnotsock, "Socket operation on non-socket"
    watch_text .Lnoproto, "Protocol not available"
    watch_text .Lnotsup, "Operation not supported"
    watch_text .Lnobufs, "No buffer space available"
.purgem watch_text

.section .text.vx_net_watch_fd,"ax",@progbits
.globl vx_net_watch_fd
.type vx_net_watch_fd,@function
vx_net_watch_fd:
    lea .Lno_slot(%rip), %rdx
    test %rdi, %rdi
    jz .Lwatch_return
    # sockets.vel uses a zeroed 40-byte record. A dispatched worker can
    # still own the slot even when it has no descriptor.
    lea .Lcancelled(%rip), %rdx
    cmpb $5, 4(%rdi)
    je .Lwatch_return
    lea .Lbusy_slot(%rip), %rdx
    cmpb $0, 4(%rdi)
    jne .Lwatch_return
    cmpl $0, 36(%rdi)
    jne .Lwatch_return

    # Duplicate first. Every check and every close below uses the copy,
    # so recycling the driver's fd cannot substitute another socket.
    mov %rdi, %r9
    mov %esi, %edi
    mov $1030, %esi                # F_DUPFD_CLOEXEC
    mov $3, %edx
    mov $72, %eax                  # fcntl
    syscall
    test %rax, %rax
    js .Lwatch_errno
    mov %eax, %edi
    mov $3, %esi                   # F_GETFL
    mov $72, %eax
    syscall
    test %rax, %rax
    js .Lwatch_discard
    mov %eax, -12(%rsp)            # leaf function, SysV red zone
    mov $1, %esi                   # SOL_SOCKET
    mov $3, %edx                   # SO_TYPE
    lea -8(%rsp), %r10             # int kind
    movl $4, -4(%rsp)
    lea -4(%rsp), %r8              # socklen_t len
    mov $55, %eax                  # getsockopt
    syscall
    test %rax, %rax
    js .Lwatch_discard
    lea .Lblocking(%rip), %rdx
    testl $0x800, -12(%rsp)        # O_NONBLOCK
    jz .Lwatch_close
    mov %edi, (%r9)
    movb $6, 4(%r9)                # readiness-only watch
    lea .Lempty(%rip), %rdx
.Lwatch_return:
    xor %eax, %eax
    ret
.Lwatch_close:
    mov $3, %eax                   # close, preserving the error in RDX
    syscall
    jmp .Lwatch_return
.Lwatch_discard:
    mov %eax, %r9d
    mov $3, %eax
    syscall
    mov %r9d, %eax
.Lwatch_errno:
.macro watch_errno number, message
    cmp $-\number, %eax
    lea \message(%rip), %rdx
    je .Lwatch_return
.endm
    watch_errno 1, .Lperm
    watch_errno 4, .Lintr
    watch_errno 9, .Lbadfd
    watch_errno 11, .Lagain
    watch_errno 12, .Lnomem
    watch_errno 13, .Laccess
    watch_errno 14, .Lfault
    watch_errno 22, .Linval
    watch_errno 23, .Lnfile
    watch_errno 24, .Lmfile
    watch_errno 88, .Lnotsock
    watch_errno 92, .Lnoproto
    watch_errno 95, .Lnotsup
    watch_errno 105, .Lnobufs
.purgem watch_errno
    lea .Lwatch_failed(%rip), %rdx
    jmp .Lwatch_return
.size vx_net_watch_fd, .-vx_net_watch_fd

# When a manifest includes .c files the explicit C compiler supplies
# startup. For an object-only link GNU ld needs an entry point.
.ifdef VELA_ENTRY
.section .text.startup,"ax",@progbits
.globl _start
.type _start,@function
_start:
    xor %ebp, %ebp
.ifdef VELA_STATIC
    mov (%rsp), %rdi
    lea 8(%rsp), %rsi
    lea 8(%rsi,%rdi,8), %rdx
    call main
    mov %eax, %edi
    mov $231, %eax
    syscall
.else
    # Allow glibc to initialize TLS, constructors and standard streams.
    mov %rdx, %r9                 # interpreter's finalizer
    pop %rsi                      # argc
    mov %rsp, %rdx                # argv
    and $-16, %rsp
    push %rax
    push %rsp                     # stack end
    xor %r8d, %r8d
    xor %ecx, %ecx
    lea main(%rip), %rdi
    call __libc_start_main@PLT
.endif
    ud2
.size _start, .-_start
.endif
.section .note.GNU-stack,"",@progbits
