/* Vector lanes represent separate time positions. Each lane accumulates all
 * 48 query coordinates in the same order as the scalar reference. */
.option push
.option norvc
.option norelax
.text
.balign 64
#ifdef BLOCKED_SCORES
#define SCORES_ENTRY research_tiled_scores_48
#else
#define SCORES_ENTRY research_attention_scores_48
#endif
.global SCORES_ENTRY
.type SCORES_ENTRY,@function
SCORES_ENTRY:
  csrr t3, vl
  csrr t4, vtype
  slli a4, a4, 2
  beqz a3, 3f
1:
#ifdef BLOCKED_SCORES
  li t0, 8
  bgeu a3, t0, 4f
  mv t0, a3
4:
  vsetvli zero, t0, e32, m2, ta, ma
#else
  vsetvli t0, a3, e32, m2, ta, ma
#endif
  vmv.v.i v8, 0
  mv t1, a1
  mv t2, a2
  li t5, 48
2:
#ifdef BLOCKED_SCORES
  vle32.v v12, (t1)
#else
  vlse32.v v12, (t1), a4
#endif
  flw ft0, 0(t2)
  vfmul.vf v12, v12, ft0
  vfadd.vv v8, v8, v12
#ifdef BLOCKED_SCORES
  addi t1, t1, 32
#else
  addi t1, t1, 4
#endif
  addi t2, t2, 4
  addi t5, t5, -1
  bnez t5, 2b
  vfdiv.vf v8, v8, fa0
  vse32.v v8, (a0)
#ifdef BLOCKED_SCORES
  slli t6, a4, 3
#else
  mul t6, t0, a4
#endif
  add a1, a1, t6
  sub a3, a3, t0
  slli t0, t0, 2
  add a0, a0, t0
  bnez a3, 1b
3:
  vsetvl zero, t3, t4
  ret
.size SCORES_ENTRY,.-SCORES_ENTRY
.option pop
.section .note.GNU-stack,"",@progbits
