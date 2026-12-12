"""Check VDOT/VIMAC interlocks, signed reductions, traps and v0/alias writes."""
import argparse
from pathlib import Path
import random
import struct
from common import HERE, HASHES, REFXS, digest, fixture, link, qualify, require


def answer(a,b,n):
    def dot(x,y):
        return list(struct.unpack("<16b",struct.pack("<i12x",sum(u*v for u,v in zip(x[:n],y[:n],strict=True)))))
    def op(fn,x=a,y=b):
        return [fn(u,v) for u,v in zip(x[:n],y[:n],strict=True)]+[-7]*(16-n)
    def divide(u,v):
        if not v: return -1
        return (-1 if (u<0)!=(v<0) else 1)*(abs(u)//abs(v))
    d=dot(a,b)
    d2=dot(d,b)
    wide=list(struct.pack(f"<{n}h",*(u*v for u,v in zip(a[:n],b[:n],strict=True))))+[-7]*(32-2*n)
    vals=(d+d2+dot(a,d2)+dot(d,a)+op(lambda u,v:u*v)+op(lambda u,v:(u*v)>>8)
          +op(lambda u,v:u*v-7)+op(lambda u,v:min(127,(u*v)>>7))
          +wide+op(divide)+op(lambda u,v:u*v,d,b)+d+d+d2)
    require(len(vals)==240,"Register count")
    return bytes(v&255 for v in vals)


def build(root,out,xs=False,tval=False):
    out.mkdir()
    rng=random.Random(287777)
    pairs=[([-128]*16,[-128]*16),([127]*16,[-128]*16),([0]*16,[127]*16),
           ([-128,-1,0,1,127,79,-2,32]*2,[-1,0,-128,-128,127,2,3,-4]*2)]
    pairs.extend(([rng.randrange(-128,128) for _ in range(16)],
                  [rng.randrange(-128,128) for _ in range(16)]) for _ in range(12))
    count=len(pairs)
    data=dict(pairs=b"".join(struct.pack("<32b",*a,*b) for a,b in pairs))
    for n in (8,16):
        data["answers"+str(n)]=b"".join(answer(a,b,n) for a,b in pairs)
    paths={k:out/(k+".bin") for k in data}
    for k,v in data.items():
        paths[k].write_bytes(v)
    fixture(out,paths)
    objs=[HERE/"mixed.c",HERE/"mixed.S",out/"fixture.S"]
    nm=link(root,out,objs,[f"-DTRIALS={count}"]+(["-DCHECK_TVAL"] if tval else []))
    def check(method,rows):
        row,=rows
        require(row[:4]==(method,0,0,0) and row[5]>0 and
                row[6:]==(8<<method,count,count*7,count*7,8,count*240),"Mixed VIMAC record")
    cases={"mix8":(0,1),"mix16":(1,1)}
    meta=dict(pairs=count,bytes_per_pair=240,digests={p.name:digest(p) for p in [*objs,*paths.values()]})
    meta["explicit_tval"]=tval
    qualify(root,out,nm,cases,"mixed",meta,check,
            [("wrong_tail","mix8","answers8",15,3),("wrong_standard","mix16","answers16",71,3)],traps=8,
            reference=REFXS if xs else HASHES["reference.so"])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--xs",action="store_true",help="Select the pinned XiangShan dot16 tval profile")
    ap.add_argument("--tval",action="store_true",help="Also check mtval inside the guest")
    a=ap.parse_args()
    build(a.root.resolve(),a.out.resolve(),a.xs,a.tval)
