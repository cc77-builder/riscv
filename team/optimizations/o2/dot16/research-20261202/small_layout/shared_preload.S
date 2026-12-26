/* Per-query GS32 activation scales and shared integer dots stay in scalar
 * FP registers while the rows retain their original group rounding order. */
.option push
.option norvc
.option norelax
.text
.balign 64
.global shared_preloaded_scores
.type shared_preloaded_scores,@function
shared_preloaded_scores:
  beqz a4, .Lpreloaded_return
  csrr t3, vl
  csrr t4, vtype
  vsetivli zero, 8, e32, m2, ta, ma
.macro loadpair off,dot,xs
  flw \dot, \off(a0)
  flw \xs, \off(a1)
.endm
  loadpair 0,ft0,ft9
  loadpair 4,ft1,ft10
  loadpair 8,ft2,ft11
  loadpair 12,ft3,fa0
  loadpair 16,ft4,fa1
  loadpair 20,ft5,fa2
  loadpair 24,ft6,fa3
  loadpair 28,ft7,fa4
  loadpair 32,ft8,fa5
.macro scoregroup dot,xs
  vle32.v v12, (a2)
  vfmul.vf v12, v12, \dot
  vfmul.vf v12, v12, \xs
  vfadd.vv v8, v8, v12
  addi a2, a2, 32
.endm
.Lpreloaded_tile:
  vmv.v.i v8, 0
  scoregroup ft0,ft9
  scoregroup ft1,ft10
  scoregroup ft2,ft11
  scoregroup ft3,fa0
  scoregroup ft4,fa1
  scoregroup ft5,fa2
  scoregroup ft6,fa3
  scoregroup ft7,fa4
  scoregroup ft8,fa5
  vse32.v v8, (a3)
  addi a3, a3, 32
  addi a4, a4, -1
  bnez a4, .Lpreloaded_tile
  vsetvl zero, t3, t4
.Lpreloaded_return:
  ret
.size shared_preloaded_scores,.-shared_preloaded_scores

/* The serialized ID map is a permutation, so all destination words in each
 * unordered scatter are distinct. Original row IDs are unsigned 16-bit. */
.balign 64
.global shared_scatter
.type shared_scatter,@function
shared_scatter:
  beqz a3, .Lscatter_return
  csrr t3, vl
  csrr t4, vtype
.Lscatter:
  vsetvli t0, a3, e32, m4, ta, ma
  vle16.v v8, (a1)
  vzext.vf2 v12, v8
  vsll.vi v12, v12, 2
  vle32.v v16, (a0)
  vsuxei32.v v16, (a2), v12
  slli t1, t0, 2
  add a0, a0, t1
  slli t1, t0, 1
  add a1, a1, t1
  sub a3, a3, t0
  bnez a3, .Lscatter
  vsetvl zero, t3, t4
.Lscatter_return:
  ret
.size shared_scatter,.-shared_scatter
.option pop
.section .note.GNU-stack,"",@progbits
