    .code64
    .global kernel_entry
    .section .text.entry
kernel_entry:
    movq $0x2f00000, %rsp
    /* zero BSS (bootloader copies file image only) */
    leaq __bss_start(%rip), %rdi
    leaq __bss_end(%rip), %rcx
    subq %rdi, %rcx
    xorb %al, %al
    rep stosb
    /* enable SSE */
    movq %cr0, %rax
    andq $~0x4, %rax
    orq $0x2, %rax
    movq %rax, %cr0
    movq %cr4, %rax
    orq $0x600, %rax
    movq %rax, %cr4
    call kmain
1:  hlt
    jmp 1b

/* interrupt stubs: push vector, call isr_handler(vector) */
    .macro ISR_NOERR n
    .global isr\n
isr\n:
    pushq $0
    pushq $\n
    jmp isr_common
    .endm
    .macro ISR_ERR n
    .global isr\n
isr\n:
    pushq $\n
    jmp isr_common
    .endm
    ISR_NOERR 0
    ISR_NOERR 1
    ISR_NOERR 2
    ISR_NOERR 3
    ISR_NOERR 4
    ISR_NOERR 5
    ISR_NOERR 6
    ISR_NOERR 7
    ISR_ERR 8
    ISR_NOERR 9
    ISR_ERR 10
    ISR_ERR 11
    ISR_ERR 12
    ISR_ERR 13
    ISR_ERR 14
    ISR_NOERR 15
    ISR_NOERR 16
    ISR_ERR 17
    ISR_NOERR 18
    ISR_NOERR 19
    ISR_NOERR 20
    ISR_ERR 21
    ISR_NOERR 22
    ISR_NOERR 23
    ISR_NOERR 24
    ISR_NOERR 25
    ISR_NOERR 26
    ISR_NOERR 27
    ISR_NOERR 28
    ISR_ERR 29
    ISR_ERR 30
    ISR_NOERR 31
    ISR_NOERR 32
    ISR_NOERR 33
    ISR_NOERR 44
isr_common:
    pushq %rax; pushq %rbx; pushq %rcx; pushq %rdx
    pushq %rsi; pushq %rdi; pushq %rbp
    pushq %r8; pushq %r9; pushq %r10; pushq %r11
    movq 88(%rsp), %rdi
    movq %rsp, %rsi
    call isr_handler
    popq %r11; popq %r10; popq %r9; popq %r8
    popq %rbp; popq %rdi; popq %rsi
    popq %rdx; popq %rcx; popq %rbx; popq %rax
    addq $16, %rsp
    iretq
    .global isr_table
isr_table:
    .quad isr0,isr1,isr2,isr3,isr4,isr5,isr6,isr7
    .quad isr8,isr9,isr10,isr11,isr12,isr13,isr14,isr15
    .quad isr16,isr17,isr18,isr19,isr20,isr21,isr22,isr23
    .quad isr24,isr25,isr26,isr27,isr28,isr29,isr30,isr31
    .quad isr32,isr33
    .quad 0,0,0,0,0,0,0,0,0,0
    .quad isr44
