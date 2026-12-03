/* Both paths read the same token from a resident model tile. */
.option norvc
.option norelax
.section .text.start,"ax"
.global _start
_start:
  la sp, stack_end
  li t0, 0x2200
  csrs mstatus, t0
  li t0, 0x64
  csrw fcsr, t0
  vsetivli zero, 5, e16, m1, ta, ma
  la s1, mode
  fence iorw, iorw
  rdcycle s2
  fence iorw, iorw
  lw t0, 0(s1)
  la a0, output
  bnez t0, 1f
  la a1, fp_tile
  li t0, 7 * 1152
  add a1, a1, t0
  li a2, 1152
  call memcpy
  j 2f
1:
  la a1, q_tile
  la a2, s_tile
  li a3, 7
  call research_decode_embedding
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
  li a0, 1
  li t1, 0x64
  bne t0, t1, 5f
  csrr t0, vl
  li t1, 5
  bne t0, t1, 5f
  csrr t0, vtype
  li t1, 0xc8
  bne t0, t1, 5f
  la t1, output
  la t2, expected
  li t3, 288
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
  .space 1152
.balign 16
  .space 1024
stack_end:
