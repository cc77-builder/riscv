.option norvc
.text
.globl _start
_start:
 li t4,4
 li t5,0
 fence iorw,iorw
 rdcycle s1
 fence iorw,iorw
 rdinstret s2
loop:
 .rept 32
 addi t0,t0,1
 addi t1,t1,1
 addi t2,t2,1
 .endr
 addi t4,t4,-1
 bnez t4,loop
 rdinstret s3
 fence iorw,iorw
 rdcycle s4
 fence iorw,iorw
 rdinstret s5
 .rept 96
 lui t0, 5
 addiw t0,t0,13
 .endr
 rdinstret s6
 fence iorw,iorw
 rdcycle s7
 fence iorw,iorw
 la t3,report
 sub s3,s3,s2
 sub s6,s6,s5
 sd s3,0(t3)
 sd s6,8(t3)
 li a0,0
 .word 0x0005006b
 j .
.data
.balign 8
report: .dword 0,0
