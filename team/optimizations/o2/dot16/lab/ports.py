"""Check port-sharing costs with identical per-register streams in different orders."""
import argparse
from pathlib import Path
import random
import statistics
import struct
from common import HERE, digest, fixture, link, qualify, require
from stream import custom

LABELS=("empty","dot","mul","add","dm25","dm75","dm","dm_split","da","da_split","ma","ma_split")
MASKS=("", "d","m","a","dmmm","dddm","dm","dm","da","da","ma","ma")
SETUP=""".text
.option norvc
.option norelax
.balign 64
.globl port_seed
port_seed:
    csrwi vstart,0
    csrwi vcsr,4
    vl4re8.v v4,(a0)
    addi a0,a0,64
    vl8re8.v v8,(a0)
    addi a0,a0,128
    vl8re8.v v16,(a0)
    vsetivli zero,8,e8,m1,tu,mu
    ret
.globl port_store
port_store:
    vs8r.v v8,(a0)
    addi a0,a0,128
    vs8r.v v16,(a0)
    ret
"""


def schedule(i):
    # Each destination always executes its own 32 updates in program order.
    # Interleaving two streams only changes the order between destinations.
    pattern=MASKS[i]
    if not pattern:
        return []
    ops=[(pattern[j%len(pattern)],8+j,4+(step+j//2)%2,6+(step//2+j//4)%2)
         for step in range(32) for j in range(16)]
    if LABELS[i].endswith("_split"):
        ops.sort(key=lambda op:pattern.index(op[0]))
    return ops


def assembly():
    code=[SETUP]
    for i,name in enumerate(LABELS):
        code.extend([".balign 64",f".globl ports_{name}",f"ports_{name}:"])
        for op,d,x,y in schedule(i):
            word=custom(d,x,y) if op=="d" else (
                ("vmul.vv" if op=="m" else "vadd.vv")+f" v{d},v{x},v{y}")
            code.append("    "+word)
        code.append("    ret")
    code+=['.section .rodata,"a"',".balign 64",".globl port_functions","port_functions:"]
    code.extend(f".dword ports_{k}" for k in LABELS)
    code.append('.section .note.GNU-stack,"",@progbits')
    return "\n".join(code)+"\n"


def inputs():
    gen=random.Random(2643)
    first=bytes((128,127,255,0,1,193,93,22,14,44,120,11,32,55,132,201))
    return [first+gen.randbytes(304),gen.randbytes(320)]


def expected(seed,i):
    # Read operands as signed bytes and keep the upper half for ordinary RVV.
    regs=list(struct.iter_unpack("16b",seed))
    result=bytearray(seed[64:])
    for op,d,x,y in schedule(i):
        left,right=regs[x-4],regs[y-4]
        at=16*(d-8)
        pairs=zip(left[:8],right[:8],strict=True)
        if op=="d":
            result[at:at+16]=struct.pack("<i12x",sum(a*b for a,b in pairs))
        else:
            result[at:at+8]=bytes((a*b if op=="m" else a+b)&255 for a,b in pairs)
    return bytes(result)


def verify_body(words,i):
    require(len(words)==(513 if i else 1) and words[-1]==0x8067,"Body length or return")
    raw=words[:-1]
    trace=[]
    for n,word in enumerate(raw):
        opcode=word&0xfe00707f
        tag={0x0200000b:"d",0x96002057:"m",0x02000057:"a"}.get(opcode)
        require(tag is not None,"Non-arithmetic operation in body")
        d,x,y=(word>>7)&31,(word>>15)&31,(word>>20)&31
        if tag!="d":
            x,y=y,x
        require(8<=d<24 and x in (4,5) and y in (6,7),"Register allocation")
        if i in (7,9,11):
            require(tag==MASKS[i][n//256] and d==8+2*(n%8)+n//256,"Separated order")
        else:
            require(d==8+n%16 and tag==MASKS[i][n%len(MASKS[i])],"Interleaved order")
        trace.append((tag,d,x,y))
    intended=schedule(i)
    for d in range(8,24):
        require([op for op in trace if op[1]==d]==[op for op in intended if op[1]==d],
                "Operand sequence")
    return trace


def check_image(path,nm):
    raw=path.read_bytes()
    base=nm["_start"]
    def data(symbol,n):
        offset=nm[symbol]-base
        require(0<=offset<=len(raw)-n,"Outside executable")
        return raw[offset:offset+n]
    entries=struct.unpack("<12Q",data("port_functions",96))
    seeds=inputs()
    require(data("seeds",640)==b"".join(seeds),"Inputs")
    answers=data("expected",2*12*256)
    traces=[]
    for i,label in enumerate(LABELS):
        name="ports_"+label
        require(nm[name]%64==0 and nm[name]==entries[i],"Different function")
        n=513 if i else 1
        traces.append(verify_body(struct.unpack("<%dI"%n,data(name,n*4)),i))
        for s,seed in enumerate(seeds):
            start=256*(s*12+i)
            require(answers[start:start+256]==expected(seed,i),"Result bytes")
    for i in (6,8,10):
        require(traces[i]!=traces[i+1] and sorted(traces[i],key=lambda row:row[1])==
                sorted(traces[i+1],key=lambda row:row[1]),"Per-destination equivalence")
    return dict(labels=list(LABELS),arithmetic=sum(map(len,traces)),alignment=64,
                destinations=16,checked_bytes=2*12*5*256)


def protocol(row,n):
    s=n//60
    i=n%60//5
    if s:
        i=11-i
    pattern=MASKS[i]
    counts=[pattern.count(tag)*(512//max(1,len(pattern))) for tag in "dma"]
    require(list(row[:4])==[0,n,0,0] and list(row[6:])==[s,i,n%5,*counts],"Port protocol")
    return i


def summarize(rows):
    require(len(rows)==120,"Missing sample")
    groups={k:[] for k in LABELS}
    for n,row in enumerate(rows):
        i=protocol(row["fields"],n)
        groups[LABELS[i]].append(row)
    overhead=groups["empty"][0]["instret"]
    out={}
    for name,samples in groups.items():
        require(len(samples)==10 and all(t["instret"]==overhead+512*(name!="empty") for t in samples),
                "Unequal measured paths")
        steady=[t["cycles"] for j,t in enumerate(samples) if j%5]
        out[name]=dict(windows=steady,cycles=statistics.mean(steady),retired=samples[0]["instret"],
                       first=[t["cycles"] for t in samples[::5]])
    return dict(mixes=out)


def build(root,out):
    out.mkdir()
    seeds=inputs()
    paths=dict(seeds=out/"pairs.bin",expected=out/"expected.bin")
    paths["seeds"].write_bytes(b"".join(seeds))
    paths["expected"].write_bytes(b"".join(expected(s,i) for s in seeds for i in range(12)))
    fixture(out,paths)
    (out/"kernels.S").write_text(assembly())
    objs=[HERE/"ports.c",out/"kernels.S",out/"fixture.S"]
    nm=link(root,out,objs)
    meta=check_image(out/"guest.bin",nm)
    meta["digests"]={p.name:digest(p) for p in [*objs,*paths.values()]}
    def check(method,rows):
        require(method==0,"Selector")
        summarize([dict(fields=r,instret=r[5],cycles=r[4]) for r in rows])
    qualify(root,out,nm,{"issue":(0,120)},"ports",meta,check,[
        ("bad_high","issue","expected",256+14,3),
        ("bad_vmul","issue","expected",7*256+16,3),
        ("bad_final","issue","expected",6143,3)])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    a=ap.parse_args()
    build(a.root.resolve(),a.out.resolve())
