/* Cross the custom and standard multiplier opcodes with no bubbles. Keep
 * the original low byte inputs, a dirty destination and a nonzero vxrm. */
.option push
.option norvc
.option norelax
.text
.macro dot n,d,a,b
    .if \n == 8
        .word (0x0200000b | (\a << 15) | (\b << 20) | (\d << 7))
    .else
        .word (0x0e00000b | (\a << 15) | (\b << 20) | (\d << 7))
    .endif
.endm
.macro mix n
.balign 64
.globl mix\n
.type mix\n,@function
mix\n:
    csrwi vstart,0
    csrwi vcsr,4
1:
    vl2re8.v v4,(a0)
    li t1,128
    vsetvli zero,t1,e8,m8,tu,mu
    vmv.v.i v8,-7
    vmv.v.i v16,-7
    vsetivli zero,\n,e8,m1,tu,mu
    vmul.vv v12,v4,v5
    dot \n,0,4,5
    vmulh.vv v13,v4,v5
    dot \n,8,5,4
    vmacc.vv v14,v4,v5
    dot \n,9,8,5
    vwmul.vv v16,v4,v5
    dot \n,10,4,9
    vsmul.vv v15,v4,v5
    dot \n,11,0,4
    vdiv.vv v18,v4,v5
    vmul.vv v19,v8,v5
    dot \n,4,4,5
    dot \n,5,4,5
    vs8r.v v8,(a1)
    addi t1,a1,128
    vs4r.v v16,(t1)
    addi t1,a1,192
    vs1r.v v0,(t1)
    addi t1,a1,208
    vs2r.v v4,(t1)
    addi a0,a0,32
    addi a1,a1,240
    addi a2,a2,-1
    bnez a2,1b
    ret
.size mix\n,.-mix\n
.endm
mix 8
mix 16

/* Trap checks run outside any timing window. Each illegal operation
 * must trap once, report the faulting PC and preserve vector state. */
.balign 16
.Lhandler:
    csrr t0,mcause
    li t1,2
    bne t0,t1,.Lunexpected
    csrr t0,mepc
    bne t0,t3,.Lunexpected
    addi t0,t0,4
    csrw mepc,t0
    addi t4,t4,1
    mret
.Lunexpected:
    li a0,82
    j session_trap

.macro illegal n,vl,sew,lmul,start,masked=0,vill=0,late=0
    vsetivli zero,16,e8,m1,tu,mu
    vmv.v.i v8,-7
    .if \vill
        li t0,256
        vsetvl zero,zero,t0
    .else
        vsetivli zero,\vl,\sew,\lmul,tu,mu
    .endif
    csrwi vstart,\start
    csrr t5,vl
    csrr t6,vtype
    la t3,2f
    li t4,0
2:
    .if \masked
        .if \n == 8
            .word 0x0052040b
        .else
            .word 0x0c52040b
        .endif
    .else
        dot \n,8,4,5
    .endif
    li t0,1
    bne t4,t0,.Lbad\n
#ifdef CHECK_TVAL
    csrr t0,mtval
    .if \late
        bnez t0,.Lbad\n
    .else
        lwu t1,0(t3)
        bne t0,t1,.Lbad\n
    .endif
#endif
    csrr t0,vl
    bne t0,t5,.Lbad\n
    csrr t0,vtype
    bne t0,t6,.Lbad\n
    csrr t0,vstart
    li t1,\start
    bne t0,t1,.Lbad\n
    csrr t0,vcsr
    li t1,5
    bne t0,t1,.Lbad\n
    csrwi vstart,0
    vsetivli zero,16,e8,m1,tu,mu
    vmsne.vi v0,v8,-7
    vcpop.m t0,v0
    bnez t0,.Lbad\n
.endm

.macro traps n,small,alt
.balign 16
.globl traps\n
.type traps\n,@function
traps\n:
    la t0,.Lhandler
    csrrw a3,mtvec,t0
    csrwi vcsr,5
    illegal \n,0,e8,m1,0,0,0,1
    illegal \n,\small,e8,m1,0,0,0,1
    illegal \n,\alt,e8,m1,0,0,0,1
    illegal \n,\n,e16,m1,0
    illegal \n,\n,e8,m2,0
    illegal \n,\n,e8,m1,3
    illegal \n,\n,e8,m1,0,1
    illegal \n,\n,e8,m1,0,0,1
    li a0,0
    j .Lend\n
.Lbad\n:
    li a0,1
.Lend\n:
    csrw mtvec,a3
    ret
.size traps\n,.-traps\n
.endm
traps 8,7,16
traps 16,15,8
.option pop
.section .note.GNU-stack,"",@progbits
