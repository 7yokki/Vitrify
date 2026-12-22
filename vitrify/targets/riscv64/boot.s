.section .text.init,"ax"
.globl _start
.type _start,@function
_start:
    .option push
    .option norvc
    la sp, _stack_top
    call main
1:
    wfi
    j 1b
    .option pop

.section .bss.stack,"aw",@nobits
.align 16
_stack_bottom:
    .skip 16384
_stack_top:
