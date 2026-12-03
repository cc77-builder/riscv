/* Keep the 48 query coordinates in registers and read each key head
 * contiguously. Both ordered reductions consume the preceding FP32 sum. */
.option push
.option norvc
.option norelax
.text
.balign 64
.global research_row_scores_48
.type research_row_scores_48,@function
research_row_scores_48:
  beqz a3, .Lrow_return
  csrr t3, vl
  csrr t4, vtype
  slli a4, a4, 2
  li t5, 32
  vsetvli zero, t5, e32, m8, ta, ma
  vle32.v v8, (a2)
  addi t1, a2, 128
  vsetivli zero, 16, e32, m4, ta, ma
  vle32.v v16, (t1)
  vmv.s.x v0, zero
.Lrow_key:
  vsetvli zero, t5, e32, m8, ta, ma
  vle32.v v24, (a1)
  vfmul.vv v24, v24, v8
  vfredosum.vs v1, v24, v0
  addi t1, a1, 128
  vsetivli zero, 16, e32, m4, ta, ma
  vle32.v v24, (t1)
  vfmul.vv v24, v24, v16
  vfredosum.vs v1, v24, v1
  vfmv.f.s ft0, v1
  fdiv.s ft0, ft0, fa0
  fsw ft0, 0(a0)
  addi a0, a0, 4
  add a1, a1, a4
  addi a3, a3, -1
  bnez a3, .Lrow_key
  vsetvl zero, t3, t4
.Lrow_return:
  ret
.size research_row_scores_48,.-research_row_scores_48
.option pop
.section .note.GNU-stack,"",@progbits
