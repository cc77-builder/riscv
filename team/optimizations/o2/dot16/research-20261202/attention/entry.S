/* Both methods consume the same final-layer head and the real cache stride. */
.option norvc
.option norelax
.section .text.start,"ax"
.global _start
_start:
  la sp, stack_end
  li t0, 0x2200
  csrs mstatus, t0
  csrwi fcsr, 0
  la s1, mode
  fence iorw, iorw
  rdcycle s2
  fence iorw, iorw
  lw t0, 0(s1)
  la a0, output
  la a1, values
  addi a1, a1, 960
  la a2, attention
  li a3, COUNT
  li a4, 288
#ifdef SCORES
  li t1, DENOM
  fmv.w.x fa0, t1
  bnez t0, 1f
  call scalar_scores
  j 2f
1:
  call research_attention_scores_48
#else
  bnez t0, 1f
  call scalar_values
  j 2f
1:
  call research_attention_values_48
#endif
2:
  fence iorw, iorw
  rdcycle s4
  fence iorw, iorw
.global observed_cycles
observed_cycles:
  sub t0, s4, s2
.global observed_fcsr
observed_fcsr:
  csrr t0, fcsr
  la t1, output
  la t2, expected
  li t3, OUTPUTS
  li a0, 1
3:
  lw t4, 0(t1)
  lw t5, 0(t2)
  bne t4, t5, 5f
  addi t1, t1, 4
  addi t2, t2, 4
  addi t3, t3, -1
  bnez t3, 3b
  li a0, 0
5:
.global pilot_trap
pilot_trap:
  .word 0x0005006b
  j .
.section .data,"aw"
.global mode
mode:
  .word 0
.section .bss,"aw",@nobits
.balign 64
output:
  .space OUTPUTS * 4
.balign 16
  .space 1024
stack_end:
