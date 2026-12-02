/* Calculate 32 activated FP32 values and quantize the very same vector register.
 * The C caller uses this entry for VLEN128, legal vector state, GS32 and RNE.
 * a0 = {q,s}; a1 = hb group in/out; a2 = hb2; a3 = scalar expf results.
 */
.option push
.option norvc
.option norelax
.text
.balign 64
.global research_activate_quant32
.type research_activate_quant32,@function
research_activate_quant32:
    csrr t4, vtype
    csrr t5, vl
    li t2, 32
    vsetvli zero, t2, e32, m8, ta, ma
    vle32.v v8, (a3)
    li t0, 0x3f800000
    fmv.w.x ft0, t0
    vfadd.vf v8, v8, ft0
    vfrdiv.vf v8, v8, ft0
    vle32.v v16, (a1)
    vfmul.vv v8, v16, v8
    vle32.v v16, (a2)
    vfmul.vv v8, v8, v16
    vse32.v v8, (a1)

    frcsr t3
    li t6, 0x7fffffff
    vand.vx v16, v8, t6
    vmv.s.x v1, zero
    vredmaxu.vs v1, v16, v1
    vmv.x.s t0, v1
    beqz t0, .Lfused_fallback
    li t1, 0x7f800000
    bgeu t0, t1, .Lfused_fallback
    fmv.w.x ft0, t0
    li t0, 0x42fe0000
    fmv.w.x ft2, t0
    fdiv.s ft1, ft0, ft2, rne
    fmv.x.w t0, ft1
    li t1, 0x00800000
    bltu t0, t1, .Lfused_fallback
    ld a3, 0(a0)
    ld a4, 8(a0)
    fsw ft1, 0(a4)
    vfdiv.vf v8, v8, ft1
    frcsr t0
    fsrmi 4
    vfcvt.x.f.v v16, v8
    fscsr t0
    vsetvli zero, t2, e16, m4, ta, ma
    vncvt.x.x.w v8, v16
    vsetvli zero, t2, e8, m2, ta, ma
    vncvt.x.x.w v16, v8
    vse8.v v16, (a3)
    vsetvl zero, t5, t4
    ret
.Lfused_fallback:
    fscsr t3
    vsetvl zero, t5, t4
    li a2, 32
    tail quantize
.size research_activate_quant32,.-research_activate_quant32
.option pop
.section .note.GNU-stack,"",@progbits
