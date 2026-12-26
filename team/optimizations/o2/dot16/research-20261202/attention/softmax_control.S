/* Reference-only differential test. Both paths receive identical raw words,
 * rounding mode and incoming flags. The original libm uses a TLS errno slot. */
.option norvc
.option norelax
.section .text.start,"ax"
.global _start
_start:
  la sp, stack_end
  la tp, errno_slot
  li t0, 0x2200
  csrs mstatus, t0
  call compare_cases
.global control_trap
control_trap:
  .word 0x0005006b
  j .
.section .bss,"aw",@nobits
.balign 64
errno_slot:
  .space 64
  .space 8192
stack_end:
.section .note.GNU-stack,"",@progbits
