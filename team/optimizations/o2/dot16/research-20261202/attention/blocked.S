/* Eight logical time slots are contiguous for each head dimension. */
#define BLOCKED_SCORES
#include "scores.S"

.option push
.option norvc
.option norelax
.text
.balign 64
.global research_append_head_48
.type research_append_head_48,@function
research_append_head_48:
  csrr t0, vl
  csrr t1, vtype
  vsetivli zero, 16, e32, m4, ta, ma
  li t2, 3
  li t3, 32
1:
  vle32.v v8, (a0)
  vse32.v v8, (a1)
  beqz a2, 2f
  vsse32.v v8, (a2), t3
  addi a2, a2, 512
2:
  addi a0, a0, 64
  addi a1, a1, 64
  addi t2, t2, -1
  bnez t2, 1b
  vsetvl zero, t0, t1
  ret
.size research_append_head_48,.-research_append_head_48
.option pop
