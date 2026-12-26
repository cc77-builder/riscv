"""Word-level certificate of the *emitted* compressor trees.

Read the actual Yosys generic netlist. Treat multiplication results as
arbitrary 16-bit inputs (a strict superset of signed-byte products). Expand
the weighted word minus the signed mathematical sum modulo the word width.
Use x^2=x on Boolean variables and process each gate fanout before its
fanin. A zero polynomial and signed range inclusion prove bit-exactness.
"""
import argparse
from collections import Counter
from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
from check_exu import verify
from common import digest,pin,require,save
from cost import SV2V


def prepare(folder,out):
    verify(folder,"VFEX0")
    out.mkdir()
    sv=folder/"VFEX0/VDotFold.sv"
    (out/sv.name).write_bytes(sv.read_bytes())
    converter=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    with (out/"fold.v").open("xb") as v:
        subprocess.run([converter,sv],check=True,stdout=v)
    script="read_verilog fold.v\nhierarchy -check -top VDotFold\nproc\nopt_clean\ncheck -assert\nwrite_json fold.json\n"
    (out/"fold.ys").write_text(script)
    with (out/"yosys.log").open("xb") as log:
        subprocess.run(["yosys","-T","fold.ys"],cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)


def difference(m,active):
    word=m["ports"]["word"]["bits"]
    raw=m["ports"]["products"]["bits"]
    lanes=len(raw)//16
    width=16+(lanes-1).bit_length()
    mask=(1<<width)-1
    require(lanes in (8,16) and active in (8,lanes) and len(raw)==lanes*16,"Input size")
    require(len(word)==32 and len(set(word[width-1:]))==1,"Sign extension")
    require(-(1<<(width-1))<=-32768*active and 32767*active<1<<(width-1),"Signed range")
    constants={"0":0,"1":1}
    if lanes==16:
        wide,=m["ports"]["wide"]["bits"]
        constants[wide]=int(active==16)
    require(len(set(raw))==len(raw) and not set(raw).intersection(constants),"Input alias")
    adds=[]
    gate={}
    for c in m["cells"].values():
        kind=c["type"]
        ports=c["connections"]
        y=ports["Y"]
        if kind=="$add":
            adds.append(ports)
            continue
        require(kind in ("$not","$xor","$and","$or","$mux"),kind)
        for i,z in enumerate(y):
            require(type(z)==int and z not in gate,"Duplicate driver")
            require(all(len(ports[k])==len(y) for k in ("A","B") if k in ports),"Unequal gate width")
            x=ports["A"][i]
            if kind=="$not": terms=[(1,()),(-1,(x,))]
            else:
                b=ports["B"][i]
                if kind=="$mux":
                    s,=ports["S"]
                    require(s in constants,"Unexpected select")
                    terms=[(1,(b if constants[s] else x,))]
                elif kind=="$and": terms=[(1,(x,b))]
                else: terms=[(1,(x,)),(1,(b,)),(-2 if kind=="$xor" else -1,(x,b))]
            gate[z]=terms
    final,=adds
    y=final["Y"]
    require(all(len(v)==width for v in final.values()),"Unexpected addition width")
    require(word[:width-1]==y[:-1] and gate[word[width-1]]==[(1,()),(-1,(y[-1],))],"Offset decoding")
    require(not (set(raw)|set(constants)|set(y)) & set(gate),"Multiple drivers")
    inputs=set(raw)
    @lru_cache(None)
    def depth(z):
        if z in inputs or z in constants:
            return 0
        return 1+max(depth(x) for k,xs in gate[z] for x in xs)
    poly=Counter()
    def add(k,xs):
        ids=set()
        for x in xs:
            if x in constants:
                if not constants[x]:
                    return
            else:
                ids.add(x)
        key=frozenset(ids)
        poly[key]=(poly[key]+k)&mask
        if not poly[key]:
            del poly[key]
    # Complementing the top bit adds 2^(width-1) modulo 2^width.
    add(1<<(width-1),())
    for operand in ("A","B"):
        for i,x in enumerate(final[operand]):
            add(1<<i,(x,))
    for i,x in enumerate(raw[:16*active]):
        add((1<<15) if i%16==15 else -(1<<(i%16)),(x,))
    peak=len(poly)
    # Expand level by level. Repeated monomials cancel exactly over Z/2^W.
    while True:
        level=max((depth(x) for t in poly for x in t),default=0)
        if not level:
            break
        todo=[(t,max(t,key=depth)) for t in list(poly) if t and max(map(depth,t))==level]
        for t,z in todo:
            k=poly.pop(t,0)
            if k:
                for sign,inputs_of_term in gate[z]:
                    add(k*sign, (t-{z})|set(inputs_of_term))
        peak=max(peak,len(poly))
        require(peak<=40000,"Unrecognized compressor structure")
    return dict(active=active,inputs=16*lanes,width=width,gates=len(gate),
                peak_terms=peak,remainder=len(poly))


def check(out):
    m=json.loads((out/"fold.json").read_text())["modules"]["VDotFold"]
    widths=[8,16] if len(m["ports"]["products"]["bits"])==256 else [8]
    cases=[difference(m,n) for n in widths]
    require(all(r["remainder"]==0 for r in cases),cases)
    # Cross two actual output bits. A proof that ignores the DUT must fail.
    bits=m["ports"]["word"]["bits"]
    bits[0],bits[1]=bits[1],bits[0]
    try:
        difference(m,8)
    except ValueError as err:
        require(str(err)=="Offset decoding","Unexpected rejection")
    else:
        raise ValueError("Undetected swapped output")
    bits[0],bits[1]=bits[1],bits[0]
    # Reverse the weights of two input bits. This time the polynomial,
    # rather than the output structure check, must expose the discrepancy.
    raw=m["ports"]["products"]["bits"]
    raw[0],raw[1]=raw[1],raw[0]
    require(difference(m,8)["remainder"]==2,"Undetected input permutation")
    result=dict(status="PROVED_FOLD",checks=cases,mutations=["output_swap","input_swap"],
                rtl=digest(out/"VDotFold.sv"),json=digest(out/"fold.json"),checker=digest(Path(__file__)))
    save(out/"result.json",result)
    print(result,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("src",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--replay",action="store_true")
    a=p.parse_args()
    if not a.replay:
        require((Path.cwd()/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
        prepare(a.src.resolve(),a.out.resolve())
    pin(a.out/"VDotFold.sv",digest(a.src/"VFEX0/VDotFold.sv"))
    check(a.out)
