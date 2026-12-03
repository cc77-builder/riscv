/* For several rows with identical INT8 coordinates, the nine integer dots
 * are identical. Maintain each row's own FP32 scales and group sum order. */
.option push
.option norvc
.option norelax
.text
.balign 64
.global shared_group_scores
.type shared_group_scores,@function
shared_group_scores:
  csrr t3, vl
  csrr t4, vtype
  vsetivli zero, 8, e32, m2, ta, ma
  beqz a4, .Lshared_done
.Lshared_tile:
  vmv.v.i v8, 0
  mv t0, a0
  mv t1, a1
  li t2, 9
.Lshared_group:
  flw ft0, 0(t0)
  flw ft1, 0(t1)
  vle32.v v12, (a2)
  vfmul.vf v12, v12, ft0
  vfmul.vf v12, v12, ft1
  vfadd.vv v8, v8, v12
  addi a2, a2, 32
  addi t0, t0, 4
  addi t1, t1, 4
  addi t2, t2, -1
  bnez t2, .Lshared_group
  vse32.v v8, (a3)
  addi a3, a3, 32
  addi a4, a4, -1
  bnez a4, .Lshared_tile
.Lshared_done:
  vsetvl zero, t3, t4
  ret
.size shared_group_scores,.-shared_group_scores

/* All panels contain complete eight-row tiles. The certified classifier
 * computes finite FP32 scores, including zero in the equal-score case. */
.balign 16
.global shared_panel_max
.type shared_panel_max,@function
shared_panel_max:
  csrr t0, vl
  csrr t1, vtype
  vsetivli zero, 8, e32, m2, ta, ma
  vle32.v v8, (a0)
  addi a0, a0, 32
  addi a1, a1, -8
  beqz a1, .Lpanel_reduce
.Lpanel_max:
  vle32.v v10, (a0)
  vfmax.vv v8, v8, v10
  addi a0, a0, 32
  addi a1, a1, -8
  bnez a1, .Lpanel_max
.Lpanel_reduce:
  vfredmax.vs v12, v8, v8
  vfmv.f.s fa0, v12
  vsetvl zero, t0, t1
  ret
.size shared_panel_max,.-shared_panel_max
.option pop
.section .note.GNU-stack,"",@progbits
