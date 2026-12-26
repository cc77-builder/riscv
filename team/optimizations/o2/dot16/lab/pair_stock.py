"""Same-executable TA, FR and optimized stock dot8, including two interleaved sessions."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
from common import HERE,CC,REF8,pin,digest,fixture,link,namespaced,qualify,require,sha
from forward import GOLD,TA
from stock_check import dot_words

BASE="95caaba62f57ea13d5a592a7e27be084df369b7f3efd56775d57381007541186"
ORDER=(0,0,1,1,2)


def reference(gold):
    expected=[]
    off=0
    for pos in ORDER:
        scores=struct.unpack_from("<32000f",gold,off+14244)
        winner=max(range(32000),key=scores.__getitem__)
        score,=struct.unpack_from("<I",gold,off+14244+4*winner)
        n=156092+13848*pos
        expected.append((1,winner,score,32000,n,1))
        off+=n
    require(off==len(gold)==835852,"Two-session trace")
    return expected


def program(out):
    h=subprocess.check_output([CC+"objdump","-h",out/"guest.elf"],text=True).splitlines()
    code,=[h[i-1].split() for i,s in enumerate(h) if "CODE" in s]
    require(code[1]==".text" and int(code[3],16)==int(code[4],16)==0x80000000,"Layout")
    with (out/"guest.bin").open("rb") as f:
        instructions=f.read(int(code[2],16))
    with (out/"guest.elf").open("rb") as f:
        f.seek(int(code[5],16))
        require(f.read(len(instructions))==instructions,"Instruction bytes")
    custom=dot_words(instructions)
    require(len(custom)>64,"Missing 0f baseline")
    return dict(dot8=len(custom),dot16=0,sha256=sha(instructions))


def build(root,lib,out):
    out.mkdir()
    original=root/"bos-04"
    facts=json.loads(pin(original/"cases.json",BASE).read_text())["meta"]
    require(facts["ta"]==TA,"Legacy binary")
    stock=json.loads((HERE/"evidence/stock8.json").read_text())
    new=pin(lib/"libvdot.a",stock["library"])
    gold=pin(root/"screen/gold.bin",GOLD)
    expected=reference(gold.read_bytes())
    parts={k:pin(original/(k+".bin"),facts["fields"][k]) for k in ("weights","embedding","packed","tails","w2")}
    parts.update(model=pin(lib/"model.bin",stock["model"]),gold=gold)
    fixture(out,parts)
    namespaced(pin(root/"seed/build-01/source/consumer-w2-norm.o",TA),out/"ta.o","ta_")
    obj=root/"base/objects"
    inputs=[HERE/"pair_stock.c",out/"fixture.S",out/"ta.o",obj/"fused.o",obj/"w2.o",obj/"q288.o",new]
    sy=link(root,out,inputs,["-iquote",str(lib)])
    require(all(sy[k]%64==0 and sy[k+"_end"]-sy[k]==p.stat().st_size for k,p in parts.items()),
            "Unaligned model")
    require(not any("dot16" in k for k in sy) and all(k in sy for k in
            ("shared_dense_kernel","stock8_w2","ta_r2_w2_forward","q288_tail_vdot","q768_ta")),"Linked symbols")
    labels=["ta","fr","stock8","ta_five","fr_five","stock8_five"]
    cases={name:(m,1 if m<3 else 5) for m,name in enumerate(labels)}
    meta=dict(dot8_only=True,code=program(out),oracle=GOLD,source=BASE,ta=TA,library=digest(new),
              model=digest(parts["model"]),tokens=[1,31999,9038,1,7],positions=ORDER,sessions=[0,1,0,1,1],
              fields={k:digest(p) for k,p in parts.items()},inputs={p.name:digest(p) for p in inputs})

    def check(m,rows):
        for i,row in enumerate(rows):
            require(row[:2]==(m,i) and row[6:]==expected[i] and row[5]>0 and
                    row[5]==row[4]+4 and ((row[3]==row[2]+4 and row[2]>0) if i==0 else row[2:4]==(0,0)),
                    ("Mismatch",m,i,row))
    qualify(root,out,sy,cases,"bos",meta,check,
            [("bad_input_state","ta","gold",0,11),("bad_last_logit","stock8","gold",14244+128000-1,11),
             ("bad_kv","fr","gold",156091,11)],reference=REF8,max_calls=90000000)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lib",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    build(Path.cwd(),args.lib.resolve(),args.out.resolve())
