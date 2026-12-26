/* Ordered binary32 softmax, using the constants and fused binary64 operations
 * of the qualified RISC-V libm expf. a0 points at scores, a1 is their count. */
.option norvc
.option norelax
.text
.balign 32
.global research_ordered_softmax
.type research_ordered_softmax,@function
research_ordered_softmax:
  blez a1, .Lsoft_return
  frcsr a7
  srli t0, a7, 5
  bnez t0, .Lsoft_fallback
  mv t0, a0
  mv t1, a1
  flw ft5, 0(a0)
  vsetivli zero, 1, e32, m1, ta, ma
  vmv.s.x v6, zero
  vfmv.s.f v7, ft5
.Lsoft_range:
  vsetvli t2, t1, e32, m2, ta, ma
  vle32.v v0, (t0)
  vsll.vi v2, v0, 1
  vredmaxu.vs v6, v2, v6
  vfredmax.vs v7, v0, v7
  sub t1, t1, t2
  slli t2, t2, 2
  add t0, t0, t2
  bnez t1, .Lsoft_range
  vmv.x.s t0, v6
  slli t0, t0, 32
  srli t0, t0, 32
  li t1, 0x84000000
  bgtu t0, t1, .Lsoft_fallback
  vfmv.f.s ft5, v7
  la a2, __exp2f_data
  fld ft0, 288(a2)
  fld ft1, 296(a2)
  fld ft2, 304(a2)
  fld ft3, 312(a2)
  fld ft4, 320(a2)
  li t5, 1
  fcvt.d.w ft6, t5
  li t5, 31
  li t6, 47
  vmv.s.x v6, zero
  mv t0, a0
  mv t1, a1
.Lsoft_exp:
  vsetvli t2, t1, e32, m2, ta, ma
  vle32.v v0, (t0)
  vfsub.vf v0, v0, ft5
  vfwcvt.f.f.v v8, v0
  vsetvli zero, t2, e64, m4, ta, ma
  vfmv.v.f v12, ft0
  vfmacc.vf v12, ft1, v8
  vand.vx v16, v12, t5
  vsll.vi v16, v16, 3
  vluxei64.v v20, (a2), v16
  vsll.vx v16, v12, t6
  vadd.vv v20, v20, v16
  vfsub.vf v12, v12, ft0
  vfmsac.vf v12, ft1, v8
  vfmv.v.f v16, ft3
  vfmacc.vf v16, ft2, v12
  vfmul.vv v24, v12, v12
  vfmv.v.f v28, ft6
  vfmacc.vf v28, ft4, v12
  vfmacc.vv v28, v16, v24
  vfmul.vv v28, v28, v20
  vsetvli zero, t2, e32, m2, ta, ma
  vfncvt.f.f.w v4, v28
  vse32.v v4, (t0)
  vfredosum.vs v6, v4, v6
  sub t1, t1, t2
  slli t2, t2, 2
  add t0, t0, t2
  bnez t1, .Lsoft_exp
  vfmv.f.s ft0, v6
.Lsoft_div:
  vsetvli t2, a1, e32, m4, ta, ma
  vle32.v v8, (a0)
  vfdiv.vf v8, v8, ft0
  vse32.v v8, (a0)
  sub a1, a1, t2
  slli t2, t2, 2
  add a0, a0, t2
  bnez a1, .Lsoft_div
.Lsoft_return:
  ret
.Lsoft_fallback:
  fscsr a7
  tail softmax
.size research_ordered_softmax,.-research_ordered_softmax
.section .note.GNU-stack,"",@progbits
