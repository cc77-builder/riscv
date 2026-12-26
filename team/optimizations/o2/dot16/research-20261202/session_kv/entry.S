.option norvc
.option norelax
.section .text.start,"ax"
.global _start
_start:
  la sp, session_stack_end
  la tp, session_tls
  li t0, 0x2200
  csrs mstatus, t0
  csrwi fcsr, 0
  call session_main
.global session_trap
session_trap:
  .word 0x0005006b
  j .
.section .bss,"aw",@nobits
.balign 64
session_tls:
  .space 64
  .space 32768
session_stack_end:
.section .note.GNU-stack,"",@progbits
