/* a0..a6 = tile-packed weights, x int8, packed Ws, Xs, y, GS32 count, tile count.
 * Each tile has eight rows. Each chunk of four K values packs four bytes per row.
 * The instruction is custom-0/funct7=9/funct3=0 with one int32 output per group.
 */
.option push
.option norvc
.option norelax
.text
.macro quad dst, act, w
    .word ((9<<25) | (\w<<20) | (\act<<15) | (\dst<<7) | 0x0b)
.endm
.macro accumulate xreg, index, low, high
    vrgather.vi v4, \xreg, \index
    quad 12, 4, \low
    quad 13, 4, \high
    vadd.vv v8, v8, v12
    vadd.vv v9, v9, v13
.endm
.balign 64
.global research_quad_matmul
.type research_quad_matmul,@function
research_quad_matmul:
    csrwi vstart, 0
    csrwi vcsr, 7
.Lquad_tile:
    mv t0, a1
    mv t1, a3
    mv t2, a5
    vsetivli zero, 8, e32, m2, ta, ma
    vmv.v.i v10, 0
.Lquad_group:
    vsetivli zero, 4, e32, m1, ta, ma
    vl2re32.v v2, (t0)
    vl8re8.v v16, (a0)
    addi t3, a0, 128
    vl8re8.v v24, (t3)
    vrgather.vi v4, v2, 0
    quad 8, 4, 16
    quad 9, 4, 17
    accumulate v2, 1, 18, 19
    accumulate v2, 2, 20, 21
    accumulate v2, 3, 22, 23
    accumulate v3, 0, 24, 25
    accumulate v3, 1, 26, 27
    accumulate v3, 2, 28, 29
    accumulate v3, 3, 30, 31
    vsetivli zero, 8, e32, m2, ta, ma
    vfcvt.f.x.v v8, v8
    vle32.v v12, (a2)
    vfmul.vv v8, v8, v12
    flw ft0, 0(t1)
    vfmul.vf v8, v8, ft0
    vfadd.vv v10, v10, v8
    addi t0, t0, 32
    addi t1, t1, 4
    addi a0, a0, 256
    addi a2, a2, 32
    addi t2, t2, -1
    bnez t2, .Lquad_group
    vse32.v v10, (a4)
    addi a4, a4, 32
    addi a6, a6, -1
    bnez a6, .Lquad_tile
    ret
.size research_quad_matmul,.-research_quad_matmul
.option pop
.section .note.GNU-stack,"",@progbits
