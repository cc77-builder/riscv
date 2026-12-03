"""Insert an exact tail bound after three of the nine GS32 groups."""
from build_forward import replace_once


def pruning_kernel(body):
    body=replace_once(body,"  li t3, 36","""  li t3, 0
  la t4, tile_norms
  la t6, tail_length
  flw ft4, 0(t6)
  la t6, guard
  flw ft5, 0(t6)
  li t6, 0xff800000
  fmv.w.x ft1, t6
  fmv.s ft6, ft1""")
    progress="  addi t1, t1, -1"
    body=replace_once(body,progress,progress+"""
  li t5, 6
  bne t1, t5, .Lgreedy_continue
  frflags t5
  vfredmax.vs v12, v8, v8
  vfmv.f.s ft2, v12
  flw ft3, 0(t4)
  fmul.s ft3, ft3, ft4
  fadd.s ft2, ft2, ft3
  flt.s t6, ft2, ft6
  fsflags t5
  beqz t6, .Lgreedy_continue
  addi a2, a2, 1536
  addi a4, a4, 192
  li t6, 0xff800000
  vmv.v.x v8, t6
  addi t3, t3, 1
  j .Lgreedy_store
.Lgreedy_continue:""")
    store="  vse32.v v8, (a6)"
    body=replace_once(body,store,"""  frflags t5
  vfredmax.vs v12, v8, v8
  vfmv.f.s ft2, v12
  fmax.s ft1, ft1, ft2
  fsub.s ft6, ft1, ft5
  fsflags t5
.Lgreedy_store:
  addi t4, t4, 4
"""+store)
    return replace_once(body,"  ret","  la t6, rejected_tiles\n  sw t3, 0(t6)\n  ret")
