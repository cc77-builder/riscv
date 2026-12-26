/* Two independent activations, both complete FP32 score vectors.
 * Four original weight rows stay in v16..v23 while both queries use them. */
.option norvc
.option norelax
.text
.balign 64
.global register_pair_kernel
.type register_pair_kernel,@function
register_pair_kernel:
  mv t0, a0
  ld a0, 0(t0)
  ld a1, 16(t0)
  ld a6, 32(t0)
  li t6, ROWS * 4
  add a7, a6, t6
  li t2, ROWS / 8
  li t3, 0
  csrwi vstart, 0
  csrwi vcsr, 7
.Lpair_half:
  slli t6, t3, 7
  add a2, a0, t6
  slli t6, t3, 4
  add a4, a1, t6
  ld a3, 8(t0)
  ld a5, 24(t0)
  la t4, second_activation
  la t5, second_activation_scales
  li t1, GROUPS
  vsetivli zero, 8, e32, m2, tu, mu
  vmv.v.i v8, 0
.Lpair_group:
  vsetivli zero, 16, e8, m1, ta, mu
  vl2re8.v v12, (a3)
  vl2re8.v v14, (t4)
  vl8re8.v v16, (a2)
  .insn r 0x0b, 0, 7, x0,  x16, x12
  .insn r 0x0b, 0, 7, x1,  x18, x12
  .insn r 0x0b, 0, 7, x2,  x20, x12
  .insn r 0x0b, 0, 7, x3,  x22, x12
  .insn r 0x0b, 0, 7, x4,  x16, x14
  .insn r 0x0b, 0, 7, x5,  x18, x14
  .insn r 0x0b, 0, 7, x6,  x20, x14
  .insn r 0x0b, 0, 7, x7,  x22, x14
  .insn r 0x0b, 0, 7, x24, x17, x13
  .insn r 0x0b, 0, 7, x25, x19, x13
  .insn r 0x0b, 0, 7, x26, x21, x13
  .insn r 0x0b, 0, 7, x27, x23, x13
  .insn r 0x0b, 0, 7, x28, x17, x15
  .insn r 0x0b, 0, 7, x29, x19, x15
  .insn r 0x0b, 0, 7, x30, x21, x15
  .insn r 0x0b, 0, 7, x31, x23, x15
  vsetvli t6, zero, e32, m8, tu, mu
  vadd.vv v0, v0, v24
  vsetivli zero, 16, e32, m4, tu, mu
  vnsrl.wi v16, v0, 0
  vsetivli zero, 8, e32, m2, tu, mu
  vnsrl.wi v10, v16, 0
  vfcvt.f.x.v v10, v10
  vsetivli zero, 4, e32, m1, tu, mu
  vle32.v v12, (a4)
  vmv1r.v v13, v12
  flw ft0, 0(a5)
  flw ft1, 0(t5)
  vfmv.v.f v14, ft0
  vfmv.v.f v15, ft1
  vsetivli zero, 8, e32, m2, tu, mu
  vfmul.vv v10, v10, v12
  vfmul.vv v10, v10, v14
  vfadd.vv v8, v8, v10
  addi a2, a2, 256
  addi a4, a4, 32
  addi a3, a3, 32
  addi t4, t4, 32
  addi a5, a5, 4
  addi t5, t5, 4
  addi t1, t1, -1
  bnez t1, .Lpair_group
  vsetivli zero, 4, e32, m1, tu, mu
  vse32.v v8, (a6)
  vse32.v v9, (a7)
  addi a6, a6, 16
  addi a7, a7, 16
  li t6, 1
  bne t2, t6, .Lpair_next
  ld t6, 40(t0)
  slli t1, t3, 6
  add t6, t6, t1
  vs1r.v v4, (t6)
  addi t6, t6, 16
  vs1r.v v5, (t6)
  addi t6, t6, 16
  vs1r.v v6, (t6)
  addi t6, t6, 16
  vs1r.v v7, (t6)
.Lpair_next:
  xori t3, t3, 1
  bnez t3, .Lpair_half
  li t6, GROUPS * 256
  add a0, a0, t6
  addi a1, a1, GROUPS * 32
  addi t2, t2, -1
  bnez t2, .Lpair_half
  ret
.size register_pair_kernel,.-register_pair_kernel
.section .note.GNU-stack,"",@progbits
