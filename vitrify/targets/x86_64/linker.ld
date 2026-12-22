OUTPUT_FORMAT(elf64-x86-64)
ENTRY(_start)
SECTIONS
{
  . = 1M;
  .multiboot_header ALIGN(8) : { KEEP(*(.multiboot_header)) }
  .note.Xen ALIGN(4) : { KEEP(*(.note.Xen)) }
  .text ALIGN(4K) : { *(.text.boot) *(.text .text.*) }
  .rodata ALIGN(4K) : { *(.rodata .rodata.*) }
  .data ALIGN(4K) : { *(.data .data.*) }
  .bss ALIGN(4K) (NOLOAD) : { *(COMMON) *(.bss .bss.*) }
  /DISCARD/ : { *(.comment) *(.note .note.*) *(.eh_frame .eh_frame_hdr) }
}
