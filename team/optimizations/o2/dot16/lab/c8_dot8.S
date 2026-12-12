/* Stock 8-byte instruction only. VLEN=128. A and x are still row-major
 * and contiguous (288 bytes). No prepack or user-provided padding.
 *
 * One 128-byte block holds four complete rows. In v16..23, the low halves
 * represent columns 0..7 and 16..23. For columns 8..15 and 24..31 either
 * shift by 64 bits across the register group, or read at base + 8.
 * The latter's last read ends at byte 263, within the activation.
 */
.option push
.option norvc
.option norelax
.text
.macro dot8 dest, w, x
    .word (0x0200000b | (\x << 20) | (\w << 15) | (\dest << 7))
.endm

.macro block base, dst, slide
    vl8re8.v v16,(\base)
    .if \slide
        vsetivli zero,16,e64,m8,ta,mu
        vslidedown.vi v24,v16,1
        vsetivli zero,8,e8,m1,ta,mu
    .else
        addi t2,\base,8
        vl8re8.v v24,(t2)
    .endif
    dot8 0,16,12
    dot8 1,18,12
    dot8 2,20,12
    dot8 3,22,12
    dot8 4,17,13
    dot8 5,19,13
    dot8 6,21,13
    dot8 7,23,13
    dot8 8,24,14
    dot8 9,26,14
    dot8 10,28,14
    dot8 11,30,14
    dot8 16,25,15
    dot8 17,27,15
    dot8 18,29,15
    dot8 19,31,15
    vsetivli zero,16,e32,m4,ta,mu
    vadd.vv v0,v0,v4
    vadd.vv v8,v8,v16
    vadd.vv v0,v0,v8
    vs4r.v v0,(\dst)
.endm

.macro gemv name, slide
    .balign 64
    .globl \name
    .type \name,@function
\name:
    csrwi vstart,0
    csrwi vcsr,7
    vsetivli zero,8,e8,m1,ta,mu
    addi t0,a0,256
    vl2re8.v v12,(t0)
    addi t0,a0,264
    vle8.v v14,(t0)
    addi t0,a0,280
    vle8.v v15,(t0)
    addi t0,a0,128
    addi t1,a1,64
    block a0,a1,\slide
    .if !\slide
        vsetivli zero,8,e8,m1,ta,mu
    .endif
    block t0,t1,\slide
    vsetivli zero,8,e8,m1,tu,mu
    ret
    .size \name,.-\name
.endm

gemv lab_c8_offset,0
gemv lab_c8_slide,1
.option pop
.section .note.GNU-stack,"",@progbits
