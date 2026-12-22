.section .multiboot_header,"a"
.align 8
multiboot_header:
.long 0xe85250d6
.long 0
.long multiboot_header_end - multiboot_header
.long -(0xe85250d6 + (multiboot_header_end - multiboot_header))
.short 0
.short 0
.long 8
multiboot_header_end:

.section .note.Xen,"a",@note
.align 4
.long 4
.long 4
.long 18
.asciz "Xen"
.align 4
.long _start
.align 4

.section .text.boot,"ax"
.code32
.global _start
.type _start,@function
_start:
    cli
    mov $boot_stack_top, %esp
    mov $page_directory, %edi
    xor %ebx, %ebx
1:
    mov %ebx, %eax
    shl $21, %eax
    or $0x83, %eax
    mov %eax, (%edi,%ebx,8)
    movl $0, 4(%edi,%ebx,8)
    inc %ebx
    cmp $512, %ebx
    jne 1b
    mov $pdpt, %eax
    or $3, %eax
    mov %eax, pml4
    mov $page_directory, %eax
    or $3, %eax
    mov %eax, pdpt
    mov $pml4, %eax
    mov %eax, %cr3
    mov %cr4, %eax
    or $0x20, %eax
    mov %eax, %cr4
    mov $0xc0000080, %ecx
    rdmsr
    or $0x100, %eax
    wrmsr
    mov %cr0, %eax
    or $0x80000000, %eax
    mov %eax, %cr0
    lgdt gdt64_ptr
    ljmp $0x08, $long_mode_start

.code64
long_mode_start:
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    mov $boot_stack_top, %rsp
    xor %rbp, %rbp
    call main
2:
    cli
    hlt
    jmp 2b

.align 8
gdt64:
    .quad 0x0000000000000000
    .quad 0x00af9a000000ffff
    .quad 0x00cf92000000ffff
gdt64_end:
gdt64_ptr:
    .word gdt64_end - gdt64 - 1
    .long gdt64

.section .bss,"aw",@nobits
.align 4096
pml4:
    .skip 4096
pdpt:
    .skip 4096
page_directory:
    .skip 4096
.align 16
boot_stack:
    .skip 16384
boot_stack_top:
