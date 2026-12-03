/* a0: 288 FP32 outputs, a1/a2: eight-row packed classifier weights/scales,
 * a3: checked token index. Preserve FP and vector configuration across the call. */
.option push
.option norvc
.option norelax
.text
.balign 64
.global research_decode_embedding
.type research_decode_embedding, @function
research_decode_embedding:
  csrr t0, vl
  csrr t1, vtype
  csrrw t2, fcsr, zero
  srli t3, a3, 3
  andi t4, a3, 7
  li t5, 2304
  mul t5, t3, t5
  add a1, a1, t5
  slli t5, t4, 5
  add a1, a1, t5
  li t5, 288
  mul t5, t3, t5
  add a2, a2, t5
  slli t5, t4, 2
  add a2, a2, t5
  li a4, 32
  li a5, 9
1:
  vsetvli zero, a4, e8, m2, ta, ma
  vle8.v v8, (a1)
  flw ft0, 0(a2)
  vsetvli zero, a4, e32, m8, ta, ma
  vsext.vf4 v16, v8
  vfcvt.f.x.v v16, v16
  vfmul.vf v16, v16, ft0
  vse32.v v16, (a0)
  addi a1, a1, 256
  addi a2, a2, 32
  addi a0, a0, 128
  addi a5, a5, -1
  bnez a5, 1b
  csrw fcsr, t2
  vsetvl zero, t0, t1
  ret
.size research_decode_embedding, .-research_decode_embedding
.option pop
.section .note.GNU-stack,"",@progbits
