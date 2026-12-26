.option norvc
.option norelax
.section .text.start,"ax"
.global _start
_start:
  la sp, stack_end
  li t0, 0x2200
  csrs mstatus, t0
  csrwi fcsr, 0
  la t0, mode
  lw s1, 0(t0)
  fence iorw, iorw
  rdcycle s2
  fence iorw, iorw
  mv a0, s1
  call timed
  fence iorw, iorw
  rdcycle s3
  fence iorw, iorw
.global observed_cycles
observed_cycles:
  sub t0, s3, s2
.global observed_fcsr
observed_fcsr:
  csrr t0, fcsr
  beqz a0, 1f
  mv a0, s1
  call verify
  seqz a0, a0
  j pilot_trap
1:
  li a0, 1
.global pilot_trap
pilot_trap:
  .word 0x0005006b
  j .
.section .data,"aw"
.global mode
mode:
  .word 0
.section .bss,"aw",@nobits
.balign 16
  .space 2048
stack_end:
.section .note.GNU-stack,"",@progbits
