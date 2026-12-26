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
  lw a0, 0(s1)
  call choose
  fence iorw, iorw
  rdcycle s3
  fence iorw, iorw
.global observed_cycles
observed_cycles:
  sub t0, s3, s2
.global observed_fcsr
observed_fcsr:
  csrr t0, fcsr
  la t1, rejected_tiles
.global observed_skipped
observed_skipped:
  lw t0, 0(t1)
  la t1, expected
  la t2, result
  ld t1, 0(t1)
  ld t2, 0(t2)
  xor a0, t1, t2
  snez a0, a0
.global pilot_trap
pilot_trap:
  .word 0x0005006b
  j .
.section .data,"aw"
.balign 64
.global args
args: .dword weights, activation, input_scales, activation_scales, output, slots, 0
.global mode
mode: .word 0
.section .bss,"aw",@nobits
.balign 64
.global output
output: .space ROWS * 4
.balign 64
slots: .space 128
.global tail_length, guard, rejected_tiles
tail_length: .space 4
guard: .space 4
rejected_tiles: .space 4
.balign 16
  .space 2048
stack_end:
.section .note.GNU-stack,"",@progbits
