/* One VLEN128 e32m2 register group holds the eight rows of one scale group.
 * a0 and a1 are the distinct aligned packed destination and row-major source.
 * a2 is 9 (K288) or 24 (K768). No floating-point conversion is performed.
 */
.option push
.option norvc
.option norelax
.text
.balign 16
.global research_pack_scales_rvv
.type research_pack_scales_rvv, @function
research_pack_scales_rvv:
    csrr t4, vl
    csrr t5, vtype
    vsetivli zero, 8, e32, m2, ta, ma
    slli t0, a2, 2
    slli t1, t0, 3
    li t2, 36
.Lpack_tile:
    mv t3, a2
    mv a3, a1
.Lpack_group:
    vlse32.v v8, (a3), t0
    vse32.v v8, (a0)
    addi a3, a3, 4
    addi a0, a0, 32
    addi t3, t3, -1
    bnez t3, .Lpack_group
    add a1, a1, t1
    addi t2, t2, -1
    bnez t2, .Lpack_tile
    vsetvl zero, t4, t5
    ret
.size research_pack_scales_rvv, .-research_pack_scales_rvv
.option pop
.section .note.GNU-stack,"",@progbits
