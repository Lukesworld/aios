/* AIOS v1 bootloader: BIOS El Torito no-emulation, loaded at 0x7c00.
   Boot image = this 512B sector + kernel flat binary appended.
   El Torito sector-count loads the whole image; we copy kernel to 1MiB,
   identity-map 1GiB with 2MiB pages, enter long mode, jump to kernel. */
    .code16
    .global _start
_start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $0x7c00, %sp
    /* VESA: try 1280x1024, 1024x768, 800x600 (LFB), info at 0x6000,
       handoff at 0x6100: magic, fb_addr, width, height, bpp, pitch */
    movw $modes, %si
mode_loop:
    movw (%si), %cx
    testw %cx, %cx
    jz vga_fallback
    pushw %si
    movw $0x6000, %di
    movw $0x4f01, %ax
    int $0x10
    popw %si
    cmpw $0x004f, %ax
    jne mode_next
    movw 0x6000, %ax
    testw $0x0080, %ax
    jz mode_next
    movb 0x6019, %al
    cmpb $24, %al
    jb mode_next
    movw (%si), %bx
    orw $0x4000, %bx
    movw $0x4f02, %ax
    int $0x10
    cmpw $0x004f, %ax
    jne mode_next
    movl $0x6100, %edi
    movl $0xA105FB01, (%edi)
    movl 0x6028, %eax
    movl %eax, 4(%edi)
    movzwl 0x6012, %eax
    movl %eax, 8(%edi)
    movzwl 0x6014, %eax
    movl %eax, 12(%edi)
    movzbw 0x6019, %ax
    movl %eax, 16(%edi)
    movzwl 0x6010, %eax
    movl %eax, 20(%edi)
    jmp gui_done
mode_next:
    addw $2, %si
    jmp mode_loop
vga_fallback:
    movw $0x0013, %ax
    int $0x10
    movl $0x6100, %edi
    movl $0, (%edi)
gui_done:
    /* A20 via fast gate */
    inb $0x92, %al
    orb $0x02, %al
    andb $0xfe, %al
    outb %al, $0x92
    lgdt gdt32_desc
    movl %cr0, %eax
    orl $1, %eax
    movl %eax, %cr0
    ljmp $0x08, $pm32
    .code32
pm32:
    movw $0x10, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movl $0x90000, %esp
    /* copy kernel 0x7e00 -> 0x100000, KERNEL_SIZE bytes (defsym) */
    /* backwards copy: dest>src overlap safe for multi-MB kernel+AI */
    movl $(0x7e00+KERNEL_SIZE-1), %esi
    movl $(0x100000+KERNEL_SIZE-1), %edi
    movl $KERNEL_SIZE, %ecx
    std
    rep movsb
    cld
    /* zero page tables 0x10000..0x12fff */
    movl $0x10000, %edi
    xorl %eax, %eax
    movl $0x1800, %ecx
    rep stosl
    movl $0x11003, 0x10000        /* PML4[0] -> PDPT */
    movl $0x12003, 0x11000        /* PDPT[0..3] -> PDs, identity 4GiB (VBE LFB) */
    movl $0x13003, 0x11008
    movl $0x14003, 0x11010
    movl $0x15003, 0x11018
    movl $0x12000, %edi
    movl $0x83, %eax
    movl $2048, %ecx
1:  movl %eax, (%edi)
    movl $0, 4(%edi)
    addl $0x200000, %eax
    addl $8, %edi
    loop 1b
    movl $0x10000, %eax
    movl %eax, %cr3
    movl %cr4, %eax
    orl $0x20, %eax               /* PAE */
    movl %eax, %cr4
    movl $0xC0000080, %ecx        /* EFER */
    rdmsr
    orl $0x100, %eax              /* LME */
    wrmsr
    movl %cr0, %eax
    orl $0x80000001, %eax         /* PG|PE */
    movl %eax, %cr0
    lgdt gdt64_desc
    ljmp $0x08, $0x100000
    .align 8
gdt32:
    .quad 0
    .quad 0x00cf9a000000ffff      /* 32-bit code */
    .quad 0x00cf92000000ffff      /* 32-bit data */
gdt32_desc:
    .word 23
    .long gdt32
    .align 8
gdt64:
    .quad 0
    .quad 0x00209a0000000000      /* 64-bit code */
    .quad 0x0000920000000000      /* data */
gdt64_desc:
    .word 23
    .long gdt64
    modes:
    .word 0x11b, 0x118, 0x115, 0
    .org 510
    .word 0xaa55
