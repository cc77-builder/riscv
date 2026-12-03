/* The 48 dimensions have independent ordered FP32 sums across time. Three
 * vector accumulators retain them while the original KV layout stays intact. */
.option push
.option norvc
.option norelax
.text
.balign 64
.global research_attention_values_48
.type research_attention_values_48,@function
research_attention_values_48:
  csrr t3, vl
  csrr t4, vtype
  vsetivli zero, 16, e32, m4, ta, ma
  vmv.v.i v8, 0
  vmv.v.i v12, 0
  vmv.v.i v16, 0
  slli a4, a4, 2
  beqz a3, 2f
1:
  flw ft0, 0(a2)
  vle32.v v20, (a1)
  addi t0, a1, 64
  vle32.v v24, (t0)
  addi t0, a1, 128
  vle32.v v28, (t0)
  vfmul.vf v20, v20, ft0
  vfmul.vf v24, v24, ft0
  vfmul.vf v28, v28, ft0
  vfadd.vv v8, v8, v20
  vfadd.vv v12, v12, v24
  vfadd.vv v16, v16, v28
  add a1, a1, a4
  addi a2, a2, 4
  addi a3, a3, -1
  bnez a3, 1b
2:
  vse32.v v8, (a0)
  addi a0, a0, 64
  vse32.v v12, (a0)
  addi a0, a0, 64
  vse32.v v16, (a0)
  vsetvl zero, t3, t4
  ret
.size research_attention_values_48,.-research_attention_values_48
.option pop
.section .note.GNU-stack,"",@progbits
