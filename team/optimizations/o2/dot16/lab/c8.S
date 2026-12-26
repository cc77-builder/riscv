/* Drop-in C8. Preserve the eight 16-byte output slots. No row swizzle.
 * Each whole-register load covers four rows. Even and odd registers contain
 * adjacent halves of a row. One LMUL=8 add combines all sixteen partial dots. */
.option push
.option norvc
.option norelax
.text
.balign 64
.globl lab_c8_dot16
.type lab_c8_dot16,@function
lab_c8_dot16:
    csrwi vstart,0
    csrwi vcsr,7
    vsetivli zero,16,e8,m1,ta,mu
    addi t1,a0,256
    vl2re8.v v14,(t1)
    vl8re8.v v16,(a0)
    addi t0,a0,128
    .macro pair row,half
        .word (0x0e00000b | (14 << 20) | ((16+2*\half) << 15) | (\row << 7))
        .word (0x0e00000b | (15 << 20) | ((17+2*\half) << 15) | ((24+\row) << 7))
    .endm
    pair 0,0
    pair 1,1
    pair 2,2
    pair 3,3
    vl8re8.v v16,(t0)
    pair 4,0
    pair 5,1
    pair 6,2
    pair 7,3
    vsetvli t0,zero,e32,m8,ta,mu
    vadd.vv v0,v0,v24
    vs8r.v v0,(a1)
    vsetivli zero,8,e8,m1,tu,mu
    ret
.size lab_c8_dot16,.-lab_c8_dot16
.option pop
.section .note.GNU-stack,"",@progbits
