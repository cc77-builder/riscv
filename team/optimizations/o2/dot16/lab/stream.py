"""Build a separate, register-preserving stream experiment using the original submission inputs."""
from pathlib import Path
import argparse
import json
import struct
import sys
from common import HERE,digest,fixture,link,pin,qualify,require

ASM="4dce656359fa3d5474de4245182ed1c48343ecb5f30963d0e21f3768908c512a"
DATA=["33452ee85b89a231bce18c83993fb0a9e1bf899ed564e5d1473ae2922cc3ebfa",
      "f4a7fe444bcde9c792b0955521d7a69355b4cfa97d9a50e2abf3e059076cec49",
      "067fa199b1dea01907d418169e5f352e9a8b463833243acab05ff267e8de2540"]
LABELS=("dot8","rvv","pair","quad","oct","rvv4")


def custom(dst,left,right):
    return f".word 0x{0x0200000b|(dst<<7)|(left<<15)|(right<<20):08x}"


def body(k,rvv=False):
    """In-place pairs [v8,v9], [v10,v11], ... become contiguous output
    registers v8, v9, ... Only overwrite a register after its last read."""
    if k==1:
        return ["li t6,64",".Lloop:","vl2re8.v v8,(a2)","addi a2,a2,32",
                custom(10,8,9),"vs1r.v v10,(a3)","addi a3,a3,16",
                "addi t5,t5,1","addi t6,t6,-1","bnez t6,.Lloop"]
    require(k in (4,8) and (k==4 or not rvv),"Width")
    # Preserve every register except the three destinations. Charge all
    # stack space, memory traffic and moves to the measured body.
    size=208 if k==8 or rvv else 80
    save=[f"addi sp,sp,-{size}","vs1r.v v11,(sp)","addi t0,sp,16","vs4r.v v12,(t0)"]
    restore=["vl1re8.v v11,(sp)","vl4re8.v v12,(t0)",f"addi sp,sp,{size}"]
    if size==208:
        save+=["addi t1,sp,80","vs8r.v v16,(t1)"]
        restore.insert(0,"vl8re8.v v16,(t1)")
    loop=[f"li t6,{64//k}",".Lloop:","vl8re8.v v8,(a2)"]
    if k==8:
        loop+=["addi t2,a2,128","vl8re8.v v16,(t2)"]
    loop.append(f"addi a2,a2,{32*k}")
    if rvv:
        loop+=[f"vwmul.vv v{16+2*j},v{8+2*j},v{9+2*j}" for j in range(k)]
        loop+=["vsetivli zero,8,e16,m1,tu,mu"]
        loop+=[f"vmv.v.i v{8+j},0" for j in range(k)]
        loop+=[f"vwredsum.vs v{8+j},v{16+2*j},v{8+j}" for j in range(k)]
        loop+=["vsetivli zero,8,e8,m1,tu,mu"]
    else:
        loop+=[custom(8+j,8+2*j,9+2*j) for j in range(k)]
    loop+=[f"vs{k}r.v v8,(a3)",f"addi a3,a3,{16*k}",f"addi t5,t5,{k}",
           "addi t6,t6,-1","bnez t6,.Lloop",f"vmv1r.v v10,v{7+k}",f"vmv2r.v v8,v{6+2*k}"]
    return save+loop+restore


def assembly(stock):
    begin=stock.index(".balign 4096")
    end=stock.index(".balign 4096",begin+1)
    kernel=stock[begin:end]
    pre=kernel[:kernel.index("  li t6, 64")]
    post=kernel[kernel.index("  fence rw, rw\n  csrr a7, cycle"):]
    extra=[]
    for n,ins in enumerate((body(1),body(4),body(8),body(4,True)),2):
        code=pre+"".join("  "+s.replace(".Lloop",f".Lloop_{n}")+"\n" for s in ins)+post
        extra.append(code.replace("t13_kernel_0",f"t13_kernel_{n}"))
    return stock+"".join(extra)+'.section .note.GNU-stack,"",@progbits\n'


def independent(row):
    def dot(x,y):
        return struct.pack("<i12x",sum(a*b for a,b in zip(struct.unpack("<8b",x[:8]),
                                                         struct.unpack("<8b",y[:8]))))
    inputs=list(map(bytes.fromhex,row["stream"]))
    require(len(inputs)==128 and all(len(s)==16 for s in inputs),"Stream")
    outputs=[dot(x,y) for x,y in zip(inputs[::2],inputs[1::2])]
    before=list(map(bytes.fromhex,row["before"]))
    after=before.copy()
    after[8:11]=[inputs[-2],inputs[-1],outputs[-1]]
    require(outputs==list(map(bytes.fromhex,row["outputs"])) and
            after==list(map(bytes.fromhex,row["expected"])) and len(after)==32,"Scalar oracle")
    return dict(before=b"".join(before),after=b"".join(after),expected=b"".join(outputs),
                pairs=b"".join(inputs),copy_pairs=b"".join(inputs))


def build(root,out):
    sys.path.insert(0,str(root/"dot8/team/workloads/unified-vdot"))
    import check
    out.mkdir()
    parts={}
    for d,h in enumerate(DATA):
        folder=root/f"micro/performance-d{d}-s03/data"
        manifest=json.loads(pin(folder/"manifest.json",h).read_text())
        a,b=manifest["rows"]
        require(a["method"]=="vdot" and b["method"]=="rvv" and
                all(a[k]==b[k] for k in ("before","expected","stream","outputs")),"Pair identity")
        for name,raw in independent(a).items():
            parts[name]=parts.get(name,b"")+raw
        stock=pin(folder/"kernels.S",ASM).read_text()
    paths={k:out/(k+".bin") for k in parts}
    for name,raw in parts.items():
        paths[name].write_bytes(raw)
    fixture(out,paths)
    source=out/"kernels.S"
    source.write_text(assembly(stock))
    nm=link(root,out,[HERE/"stream.c",source,out/"fixture.S"])
    kernels=check.elf_kernels(out/"guest.elf")
    sites={}
    for m,label in enumerate(LABELS):
        path=[word for _,word in check.walk(kernels[m])]
        a,b,c,d=pos=[path.index(w) for w in check.COUNTERS]
        require(all(path[i-1]==path[i+1]==0x0330000f for i in pos),"Counter fences")
        custom_count=sum(w&0xfe00707f==0x0200000b for w in path[b+2:c-1])
        require(custom_count==(0 if label.startswith("rvv") else 64),"Wrong dot count")
        sites[label]=dict(instret=d-a,custom=custom_count,pc=nm[f"t13_kernel_{m}"])
    def validate(m,rows):
        for i,row in enumerate(rows):
            require(row[:4]==(m,i,0,0) and row[5:]==(sites[LABELS[m]]["instret"],i//6,i%6,64,8,7,1024),
                    ("Stream path",row,sites[LABELS[m]]))
    cases={s:(m,18) for m,s in enumerate(LABELS)}
    meta=dict(stock=ASM,data=DATA,kernels=sites,source=digest(source),caller=digest(HERE/"stream.c"))
    qualify(root,out,nm,cases,"stream",meta,validate,
            [("wrong_output","quad","expected",1023,3),("clobber","oct","after",16*11,4),
             ("old_output","rvv4","expected",1024,3),("lost_input","pair","copy_pairs",63,6)])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    build(a.root.resolve(),a.out.resolve())
