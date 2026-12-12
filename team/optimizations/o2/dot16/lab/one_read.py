"""Consume one 8x32 GS32 tile once with the exact 11 November dot8 contract."""
from common import require
from stock8 import word

E8="vsetivli zero, 8, e8, m1, ta, mu"
E64="vsetivli zero, 1, e64, m1, ta, mu"
E32="vsetivli zero, 16, e32, m4, tu, mu"
METHODS=("seg64","segbyte","shift8")


def dot_order(weights,destinations,activations):
    # v8:v9 hold FP32 accumulators. v12:v15 still feed the second half.
    # Topologically order reads before destructive writes, even if their
    # write and read addresses happen to be identical for one particular dot.
    todo=[(dst+j,weights[j][q],activations[q])
          for q,dst in enumerate(destinations) for j in range(4)]
    require({s for _,s,_ in todo}==set(range(16,32)) and len({d for d,_,_ in todo})==16,
            "Each contribution and destination exactly once")
    while todo:
        item=next((p for p in todo if all(p==q or p[0]!=q[1] for q in todo)),None)
        require(item is not None,"Register cycle")
        todo.remove(item)
        yield item


def group(mode):
    require(mode in METHODS,"Unexpected one-read mode")
    rows=[]
    quarters=(12,13,14,15)
    if mode=="seg64":
        rows.extend([E64,"vlseg4e64.v v12, (a1)"])
    elif mode=="segbyte":
        rows.extend([E8,"vlseg4e8.v v12, (a1)"])
    else:
        rows.extend(["vsetivli zero, 4, e64, m2, ta, mu","vl2re8.v v12, (a1)",
                     "vslidedown.vi v14, v12, 1"])
        quarters=(12,14,13,15)
    for half,bases in enumerate(((0,4,16,20),(4,16,20,24))):
        def load(op,rd,at):
            offset=half*128+at
            if offset:
                rows.extend([f"addi t6, a2, {offset}",f"{op} v{rd}, (t6)"])
            else:
                rows.append(f"{op} v{rd}, (a2)")
        weights=[list(range(r,r+4)) for r in (16,20,24,28)]
        if mode=="seg64":
            # Single 64-bit element per destination, hence one dot8 operand.
            if half:
                rows.append(E64)
            load("vlseg8e64.v",16,0)
            load("vlseg8e64.v",24,64)
            rows.append(E8)
        elif mode=="segbyte":
            # Both sides use the same j mod 4 permutation. Reordering the
            # integer partial sums is exact. Scale and FP order never change.
            if half:
                rows.append(E8)
            for i in range(4):
                load("vlseg4e8.v",16+4*i,32*i)
        else:
            rows.append("vsetivli zero, 16, e64, m8, ta, mu")
            load("vl8re8.v",16,0)
            rows.extend(["vslidedown.vi v24, v16, 1",E8])
            weights=[[16+2*j,24+2*j,17+2*j,25+2*j] for j in range(4)]
        for rd,rs1,rs2 in dot_order(weights,bases,quarters):
            rows.append(f".word 0x{word(rd,rs1,rs2):08x}")
        rows.append(E32)
        a,b,c,d=bases
        for l,r in ((a,b),(c,d),(a,c)):
            rows.append(f"vadd.vv v{l}, v{l}, v{r}")
    return rows


def retarget(code,mode):
    before="  vsetivli zero, 16, e8, m1, ta, mu\n"
    after="  vnsrl.wi v16, v0, 0\n"
    require(code.count(before)==code.count(after)==1,"Unexpected narrow loop")
    begin,end=code.index(before),code.index(after)
    require(code[begin:end].count("  .word 0x0e")==16,"Unexpected wide loop")
    return code[:begin]+"".join("  "+s+"\n" for s in group(mode))+code[end:]
