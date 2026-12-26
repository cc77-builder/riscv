/* Same quad4 operation as kernel.S. Eight-result partials are reduced with LMUL
 * 8, 4, 2. The caller pre-expands activations once per matrix multiplication.
 */
.option push
.option norvc
.option norelax
.text
.balign 32
.global research_quad_expand
.type research_quad_expand,@function
research_quad_expand:
    /* a0 dst, a1 source four-byte activation chunks, a2 number of GS32s. */
    vsetivli zero, 8, e32, m2, ta, ma
.Lexpand:
    vle32.v v0, (a1)
    vmv2r.v v2, v0
    vmv2r.v v4, v0
    vmv2r.v v6, v0
    vsseg4e32.v v0, (a0)
    addi a0, a0, 128
    addi a1, a1, 32
    addi a2, a2, -1
    bnez a2, .Lexpand
    ret
.size research_quad_expand,.-research_quad_expand

.global research_quad_pack_rvv
.type research_quad_pack_rvv,@function
research_quad_pack_rvv:
    /* a0 output, a1 old [8 rows][8 words], a2 number of 256-byte blocks. */
    vsetivli zero, 8, e32, m2, ta, ma
    li t0, 32
.Lpack_block:
    mv t1, a1
    li t2, 8
.Lpack_col:
    vlse32.v v8, (t1), t0
    vse32.v v8, (a0)
    addi t1, t1, 4
    addi a0, a0, 32
    addi t2, t2, -1
    bnez t2, .Lpack_col
    addi a1, a1, 256
    addi a2, a2, -1
    bnez a2, .Lpack_block
    ret
.size research_quad_pack_rvv,.-research_quad_pack_rvv

.macro inplace dst, act
    .word ((9<<25) | (\dst<<20) | (\act<<15) | (\dst<<7) | 0x0b)
.endm
.balign 64
.global research_quad_grouped
.type research_quad_grouped,@function
research_quad_grouped:
    csrwi vstart, 0
    csrwi vcsr, 7
.Lg_tile:
    mv t0, a1
    mv t1, a3
    mv t2, a5
    vsetivli zero, 8, e32, m2, ta, ma
    vmv.v.i v8, 0
.Lg_group:
    vsetivli zero, 4, e32, m1, ta, ma
    vl8re32.v v16, (t0)
    vl8re8.v v0, (a0)
    addi t3, a0, 128
    vl8re8.v v24, (t3)
    inplace 0,16
    inplace 1,16
    inplace 2,17
    inplace 3,17
    inplace 4,18
    inplace 5,18
    inplace 6,19
    inplace 7,19
    inplace 24,20
    inplace 25,20
    inplace 26,21
    inplace 27,21
    inplace 28,22
    inplace 29,22
    inplace 30,23
    inplace 31,23
    vsetvli t3, zero, e32, m8, ta, ma
    vadd.vv v0, v0, v24
    vsetivli zero, 16, e32, m4, ta, ma
    vadd.vv v0, v0, v4
    vsetivli zero, 8, e32, m2, ta, ma
    vadd.vv v0, v0, v2
    vfcvt.f.x.v v0, v0
    vle32.v v12, (a2)
    vfmul.vv v0, v0, v12
    flw ft0, 0(t1)
    vfmul.vf v0, v0, ft0
    vfadd.vv v8, v8, v0
    addi t0, t0, 128
    addi t1, t1, 4
    addi a0, a0, 256
    addi a2, a2, 32
    addi t2, t2, -1
    bnez t2, .Lg_group
    vse32.v v8, (a4)
    addi a4, a4, 32
    addi a6, a6, -1
    bnez a6, .Lg_tile
    ret
.size research_quad_grouped,.-research_quad_grouped
.option pop
.section .note.GNU-stack,"",@progbits
