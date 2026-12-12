"""Retarget a tiled GS32 inner loop to the original dot8 ISA, with no padding."""
from common import require,sha

PACKED="445ff9a47f182e8f876caf1dcd89eac2d13a25ebccd3ceb91d21a194d31edb15"


def word(vd,vs1,vs2):
    require(all(0<=v<32 for v in (vd,vs1,vs2)),"Vector register")
    return 0x0200000b|(vs2<<20)|(vs1<<15)|(vd<<7)


def group():
    """A tile is eight consecutive 32-byte rows. Consume four rows at a time.
    v8:v9 carry the FP32 sum, v12:v15 carry the four activation quarters.
    Store the next row sum in a source register only after its *last* read.
    """
    code=["vsetivli zero, 8, e8, m1, ta, mu",
          "vl2re8.v v12, (a1)","addi t4, a1, 8","vle8.v v14, (t4)",
          "addi t4, a1, 24","vle8.v v15, (t4)"]
    x={12:0,13:16,14:8,15:24}
    live={}
    terms={}
    loads=[]

    def read(rd,offset):
        require(offset%8==0 and 0<=offset<=248,"Q range")
        n=8 if rd==10 else 128
        require(offset+n<=256,"Reading past the tile")
        loads.append((offset,n))
        require(not any(v in terms for v in range(rd,rd+n//16)),"Overwritten sum")
        for j in range(max(1,n//16)):
            live[rd+j]=offset+j*16
        if offset:
            code.append(f"addi t6, a2, {offset}")
        src="t6" if offset else "a2"
        op="vle8.v" if rd==10 else "vl8re8.v"
        code.append(f"{op} v{rd}, ({src})")

    def part(dst,regs,activation,first):
        for j,rs1 in enumerate(regs):
            require(live[rs1]==32*(first+j)+x[activation],"Mismatched column")
            live.pop(dst+j,None)
            require(dst+j not in terms,"Partial sum clobbered")
            terms[dst+j]={(first+j,x[activation])}
            code.append(f".word 0x{word(dst+j,rs1,activation):08x}")

    def fold(dst,other):
        require(dst%4==other%4==0,"LMUL=4 alignment")
        for k in range(4):
            left,right=terms[dst+k],terms.pop(other+k)
            require(not left.intersection(right),"Repeated contribution")
            left.update(right)
        code.append(f"vadd.vv v{dst}, v{dst}, v{other}")

    # Whole loads at +0 and +8 expose four rows' low and high 64-bit halves.
    read(16,0)
    part(0,[16,18,20,22],12,0)
    part(4,[17,19,21,23],13,0)
    read(16,8)
    part(24,[16,18,20,22],14,0)
    part(28,[17,19,21,23],15,0)
    code.append("vsetivli zero, 16, e32, m4, tu, mu")
    fold(0,4)
    fold(24,28)
    fold(0,24)
    code.append("vsetivli zero, 8, e8, m1, ta, mu")

    # Never load +136..263. Slide the source address *backwards* one
    # register, skip v16, and read only the final eight bytes with VL=8.
    read(16,128)
    part(4,[16,18,20,22],12,4)
    part(24,[17,19,21,23],13,4)
    read(16,120)
    read(10,248)
    part(28,[17,19,21,23],14,4)
    part(16,[18,20,22,10],15,4)
    code.append("vsetivli zero, 16, e32, m4, tu, mu")
    fold(4,24)
    fold(28,16)
    fold(4,28)
    require(terms=={row:{(row,col) for col in range(0,32,8)} for row in range(8)},"Coverage")
    require(loads==[(0,128),(8,128),(128,128),(120,128),(248,8)],"Load pattern")
    return code


def retarget(code):
    first="  vsetivli zero, 16, e8, m1, ta, mu\n"
    last="  vnsrl.wi v16, v0, 0\n"
    require(code.count(first)==code.count(last)==1,"Unexpected loop")
    begin,end=code.index(first),code.index(last)
    require(code[begin:end].count("  .word 0x0e")==16,"Expected 16 full products")
    return code[:begin]+"".join("  "+v+"\n" for v in group())+code[end:]


def adapt(base,out):
    from kernels import one_kernel
    dense=(out/"dense.S").read_text()
    require("ld t2, 48(a0)" in dense,"Dynamic tile count")
    packed=(base/"source/packed.S").read_text()
    require(sha(packed.encode())==PACKED,"Matrix source")
    narrow=retarget(dense)
    long=one_kernel(packed,768,"stock8_w2","stock8")
    combined=(narrow.rstrip()+"\n"+long).replace("dot16_whole8_narrow","dot8_gs32")
    require(combined.count(".word 0x0")==64 and ".word 0x0e" not in combined,"Unexpected operation")
    (out/"dense.S").write_text(combined)
    header=out/"packed_routes.inc"
    route=header.read_text()
    src="q768_dot16_whole8_narrow_packed_ws(&c);"
    require(route.count(src)==1,"W2 routing")
    header.write_text(route.replace(src,
        "extern void stock8_w2(const struct q768_packed_ws_context *);\n        stock8_w2(&c);"))
