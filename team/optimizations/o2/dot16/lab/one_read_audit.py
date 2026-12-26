"""Read the actual RISC-V instructions, symbolically checking byte addresses and products."""
from pathlib import Path
from collections import Counter
import argparse
import struct
from common import require,symbols,sha

METHODS=("stock8","seg64","segbyte","shift8")


def proof(image,pc,k,mode):
    require(k in (288,768) and mode in METHODS and pc>=0 and pc%4==0,"Kernel boundary")
    first=struct.unpack_from("<32I",image,pc)
    start=(k//32)<<20|0x313  # addi t1,zero,K/32
    require(first.count(start)==1,"Unexpected loop entry")
    begin=pc+4*(1+first.index(start))
    lo=begin
    # Bytes are represented by their address. Each dot produces a list of
    # pairs in its low word, and exact zeros in its remaining three words.
    mem={11:("x",0),12:("w",0)}
    reads={"x":Counter(),"w":Counter()}
    size={"x":32,"w":256}
    vec={}
    sums={}
    steps=Counter()
    setting=None
    while steps["add"]<6:
        require(lo<begin+96*4 and lo+4<=len(image),"Incomplete group")
        ins,=struct.unpack_from("<I",image,lo)
        lo+=4
        rd,rs1,rs2=((ins>>b)&31 for b in (7,15,20))
        op,func,nf=ins&127,(ins>>12)&7,1+(ins>>29)
        if (ins&0xc0007fff)==0xc0007057:
            vtype=ins>>20&1023
            require(vtype&0x380==0 and (vtype&7)<=3,"Unsupported vtype")
            vl,ew,emul=rs1,1<<((vtype>>3)&7),1<<(vtype&7)
            require(0<vl*ew<=emul*16,"Bad VL")
            setting=(vl,ew,emul)
            steps["vset"]+=1
        elif (ins&0x707f)==0x13:
            require(rd in (29,31) and rs1 in (11,12) and ins>>31==0,"Pointer update")
            mem[rd]=mem[rs1][0],ins>>20
        elif op==7:
            require(setting and (ins>>25)&15==1 and func in (0,7) and rs1 in mem,"Unexpected load")
            tag,address=mem[rs1]
            stride={0:1,7:8}[func]
            if rs2==8:
                require(func==0 and nf in (2,8) and rd%nf==0,"Whole-register load")
                # A whole-register load ignores the currently active VL.
                offsets=[range(16*j,16*j+16) for j in range(nf)]
            else:
                require(rs2==0 and stride==ew and emul==1 and nf in (1,4,8),"Unit-stride segment")
                offsets=[[(i*nf+j)*stride+b for i in range(vl) for b in range(stride)] for j in range(nf)]
            require(rd+nf<=32,"Overflow in register allocation")
            for j,ids in enumerate(offsets):
                dest=rd+j
                require(dest not in (8,9) and dest not in sums,"Clobbered result")
                vec[dest]=[None]*16
                for off,n in enumerate(ids):
                    require(0<=address+n<size[tag],"Out-of-bounds tile read")
                    reads[tag][address+n]+=1
                    vec[dest][off]=(tag,address+n)
            steps["load"]+=1
        elif (ins&0xfe00707f)==0x3e003057:
            require(ew==8 and vl==2*emul and rs1==1 and rd%emul==rs2%emul==0 and
                    max(rd,rs2)+emul<=32,"Slide configuration")
            data=sum((vec[rs2+j] for j in range(emul)),[])
            data=data[8:]+[None]*8
            for j in range(emul):
                require(rd+j not in sums and rd+j not in (8,9),"Slide clobber")
                vec[rd+j]=data[16*j:16*j+16]
            steps["slide"]+=1
        elif (ins&0xfe00707f)==0x0200000b:
            require(setting==(8,1,1) and rd not in (8,9) and rd not in sums and
                    rs1 in vec and rs2 in vec,"dot8 operands")
            w,x=vec[rs1][:8],vec[rs2][:8]
            require(all(a and b and a[0]=="w" and b[0]=="x" for a,b in zip(w,x)),"Operand provenance")
            sums[rd]=[(a[1],b[1]) for a,b in zip(w,x)]
            vec.pop(rd,None)
            steps["dot"]+=1
        elif (ins&0xfe00707f)==0x02000057:
            require(setting==(16,4,4) and rd==rs2 and rd!=rs1 and rs1%4==rd%4==0,"Fold registers")
            for j in range(4):
                require(rd+j in sums and rs1+j in sums,"Missing product")
                sums[rd+j].extend(sums.pop(rs1+j))
            steps["add"]+=1
        else:
            raise ValueError(f"Unexpected {ins:08x} at 0x{lo-4:x}")
    require(struct.unpack_from("<I",image,lo)[0]==0xb2003857,"Expected vnsrl.wi v16,v0,0")
    require(set(sums)==set(range(8)) and steps["dot"]==32,"Missing row")
    for j in range(8):
        require(sorted(sums[j])==[(32*j+i,i) for i in range(32)],"Partial sum is not one dot row")
    volume={s:sum(c.values()) for s,c in reads.items()}
    require(all(set(reads[s])==set(range(n)) for s,n in size.items()),"Missing byte")
    require(volume==({"x":48,"w":520} if mode=="stock8" else size),"Traffic")
    return dict(code=sha(image[begin:lo]),offset=begin,insns=(lo-begin)//4,ops=dict(steps),requested=volume,
                distinct=size,products=256)


def inspect(image,nm):
    records={}
    for method in METHODS:
        for k in (288,768):
            label=f"lab_{method}_{k}"
            point=nm[label]-nm["_start"]
            row=proof(image,point,k,method)
            if k==768:
                require(row["code"]==records[method+"288"]["code"],"Different inner loops")
            records[method+str(k)]=row
    return records


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("build",type=Path)
    root=p.parse_args().build
    print(inspect((root/"guest.bin").read_bytes(),symbols(root/"guest.elf")))
