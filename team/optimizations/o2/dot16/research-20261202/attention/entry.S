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
#ifdef TILE_KEYS
  mv s5, t0
  la a0, current_key
  la a1, values
  li t1, ((COUNT-1)*288+240)*4
  add a1, a1, t1
  li a2, 0
  beqz s5, 6f
  la a2, blocked_keys
  li t1, (((COUNT-1)/8)*288*8+240*8+((COUNT-1)%8))*4
  add a2, a2, t1
6:
  call research_append_head_48
  mv t0, s5
#endif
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
#ifdef ROW_SCORES
#if COUNT >= 12
  call research_attention_scores_48
#else
  call scalar_scores
#endif
  j 2f
1:
  call research_row_scores_48
#elif defined(TILE_KEYS)
  call research_attention_scores_48
  j 2f
1:
  la a1, blocked_keys
  li t1, 240*8*4
  add a1, a1, t1
  call research_tiled_scores_48
#else
  call scalar_scores
  j 2f
1:
  call research_attention_scores_48
#endif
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
#ifdef TILE_KEYS
  la t1, current_key
  la t2, values
  li t3, ((COUNT-1)*288+240)*4
  add t2, t2, t3
  la t3, blocked_keys
  li t4, (((COUNT-1)/8)*288*8+240*8+((COUNT-1)%8))*4
  add t3, t3, t4
  li t6, 48
7:
  lw t4, 0(t1)
  lw t5, 0(t2)
  bne t4, t5, 5f
  beqz s5, 8f
  lw t5, 0(t3)
  bne t4, t5, 5f
8:
  addi t1, t1, 4
  addi t2, t2, 4
  addi t3, t3, 32
  addi t6, t6, -1
  bnez t6, 7b
#endif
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
