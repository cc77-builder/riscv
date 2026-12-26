/* The harness, data addresses and measurement boundaries are shared by all three modes. */
.option norvc
.option norelax
.section .text.start,"ax"
.global _start
_start:
  la sp, stack_end
  li t0, 0x2200
  csrs mstatus, t0
  csrwi fcsr, 0
  la s0, args
  la s1, mode
  fence iorw, iorw
  rdcycle s2
  fence iorw, iorw
  lw s3, 0(s1)
#ifdef BATCH_PROBE
  mv a0, s0
  mv a1, s3
  call batch_probe
#elif defined(LAST_LOGITS_PROBE)
  bnez s3, 7f
  mv a0, s0
  call packed_kernel
7:
  la t0, second_activation
  sd t0, 8(s0)
  la t0, second_activation_scales
  sd t0, 24(s0)
  mv a0, s0
  call packed_kernel
#else
  li t0, 1
  bne s3, t0, 1f
  la a0, scratch
  la a1, input_scales
  li a2, GROUPS
  sd a0, 16(s0)
  call research_pack_scales_rvv
1:
  mv a0, s0
  beqz s3, 2f
#ifdef HAS_VARIANT
  li t0, 3
  bne s3, t0, 6f
  call variant_kernel
  j 3f
6:
#endif
  call packed_kernel
  j 3f
2:
  call ordinary_kernel
3:
#endif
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
#ifdef BATCH_PROBE
  li t3, 2 * ROWS
#else
  li t3, ROWS
#endif
  li a0, 1
4:
  lw t4, 0(t1)
  lw t5, 0(t2)
  bne t4, t5, 5f
  addi t1, t1, 4
  addi t2, t2, 4
  addi t3, t3, -1
  bnez t3, 4b
  li a0, 0
5:
.global pilot_trap
pilot_trap:
  .word 0x0005006b
  j .
.section .data,"aw"
.balign 64
args:
  .dword weights, activation, input_scales, activation_scales, output, slots, 0
.global mode
mode:
  .word 0
.section .bss,"aw",@nobits
.balign 64
scratch:
  .space ROWS * GROUPS * 4
.balign 64
output:
#ifdef BATCH_PROBE
  .space ROWS * 8
#else
  .space ROWS * 4
#endif
.balign 64
slots:
  .space 128
.balign 16
  .space 256
stack_end:
