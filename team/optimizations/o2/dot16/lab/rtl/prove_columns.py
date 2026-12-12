"""Certify VDotColumns on arbitrary products for each configuration of one hardware module."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
from check_exu import digest,pin,require,save
from cost import SV2V

SOURCE=Path(__file__).with_name("VDotColumns.sv")
DIRECT=SOURCE.with_name("VDotTrees.sv")
STATIC=SOURCE.with_name("VDotStatic.sv")
WIDTHS=(128,256,512)


def config(vlen,mode):
    require(vlen in WIDTHS and mode in range(4),"Shape")
    sew=(8,8,16,32)[mode]
    lanes=8 if mode==0 else vlen//sew
    # The hardware fills inactive e8 lanes with biased zero.
    width=2*sew+(vlen//sew-1).bit_length()
    return sew,lanes,width,4*sew


def certify(m,vlen,mode):
    """Expand the signed output as a weighted sum of the input bits modulo 2^W.

    Keep adders as word operations. Before expanding a used adder, show all
    its output coefficients are powers of two times ONE weight. Discarding a
    carry is allowed only if the carry weight is zero modulo 2^W or if the
    two operands provably cannot overflow. The last test compares every free
    bit with its independent signed-place coefficient, including inactive bits.
    """
    sew,lanes,width,dst=config(vlen,mode)
    modulus=1<<width
    raw=m["ports"]["products"]["bits"]
    out=m["ports"]["value"]["bits"]
    require(set(m["ports"])=={"products","value"} and len(out)==128 and len(raw)==vlen*2 and
            len(set(raw))==len(raw) and all(type(x) is int for x in raw),"Signal contract")
    require(out[dst:]==["0"]*(128-dst) and len(set(out[width-1:dst]))==1,"Result formatting")
    require(-(1<<(width-1))<=-lanes*(1<<(2*sew-1)) and
            lanes*((1<<(2*sew-1))-1)<1<<(width-1),"Range")
    driver={}
    used=set()
    cells=m["cells"]
    for name,c in cells.items():
        ports=c["connections"]
        require(c["type"] in ("$add","$not","$xor","$logic_not","$pos"),("Cell",c["type"]))
        for bit in ports["Y"]:
            require(type(bit) is int and bit not in driver and bit not in raw,"Multiple drivers")
            driver[bit]=name
    deps=[]
    live=set()
    def visit(x):
        if x in ("0","1") or x in raw:
            return
        require(x in driver,"No driver")
        name=driver[x]
        if name in used:
            return
        require(name not in live,"Cycle")
        live.add(name)
        for port,bits in cells[name]["connections"].items():
            if port!="Y":
                for z in bits:
                    visit(z)
        live.remove(name)
        used.add(name)
        deps.append(name)
    weights=Counter()
    for i,x in enumerate(out[:width]):
        visit(x)
        weights[x]+=1<<i
    # Keep interval bounds on complete low-to-high chunks. A k-bit count of
    # N one-bit signs is bounded by N, often far less than 2^k-1.
    blocks={}
    def upper_bound(bits):
        result=i=0
        while i<len(bits):
            block,bound=blocks.get(bits[i],([],0))
            if block and bits[i:i+len(block)]==block:
                result+=bound<<i
                i+=len(block)
            else:
                if bits[i]!="0":
                    result+=1<<i
                i+=1
        return result
    maximum={}
    for name in deps:
        c=cells[name]
        if c["type"]=="$add":
            p=c["connections"]
            y=p["Y"]
            upper=upper_bound(p["A"])+upper_bound(p["B"])
            maximum[name]=upper
            blocks[y[0]]=y,min(upper,(1<<len(y))-1)
    adders=0
    for name in reversed(deps):
        c=cells[name]
        kind=c["type"]
        p=c["connections"]
        y=p["Y"]
        coeff=[weights.pop(bit,0)%modulus for bit in y]
        if kind=="$add":
            adders+=1
            require(all(int(str(c["parameters"][s+"_SIGNED"]),2)==0 for s in ("A","B")),
                    "Signed internal add")
            k=coeff[0]
            require(coeff==[(k<<i)%modulus for i in range(len(y))],"Partial carry omitted")
            for side in ("A","B"):
                for i,x in enumerate(p[side]):
                    weights[x]+=k<<i
            require((k<<len(y))%modulus==0 or maximum[name]<(1<<len(y)),"Carry lost")
        elif kind=="$pos":
            require(len(y)==len(p["A"]),"Resize")
            for x,w in zip(p["A"],coeff,strict=True):
                weights[x]+=w
        else:
            if kind=="$logic_not":
                require(len(y)==1,"Logical inversion")
            require(len(y)==len(p["A"]),"Inversion sizing")
            if kind=="$xor":
                require(len(y)==len(p["B"]),"XOR sizing")
            for i,x in enumerate(p["A"]):
                if kind=="$xor":
                    other=p["B"][i]
                    if x in ("0","1"):
                        x,other=other,x
                    require(other in ("0","1"),"Non-constant XOR")
                    if other=="0":
                        weights[x]+=coeff[i]
                        continue
                weights[x]-=coeff[i]
                weights["1"]+=coeff[i]
    for i,x in enumerate(raw[:lanes*sew*2]):
        pos=i%(2*sew)
        weights[x]-=(-1 if pos==2*sew-1 else 1)<<pos
    weights.pop("0",None)
    require(adders and set(weights)<=set(raw)|{"1"},"Residual internal nets")
    return dict(vlen=vlen,mode=mode,sew=sew,lanes=lanes,free_bits=len(raw),signed_width=width,
                result_bits=dst,adders=adders,nonzero_terms=sum(bool(x%modulus) for x in weights.values()))


def check(folder,vlen,mode):
    m=json.loads((folder/"network.json").read_text())["modules"]["Check"]
    result=certify(m,vlen,mode)
    require(result["nonzero_terms"]==0,result)
    bits=m["ports"]["products"]["bits"]
    # In low-eight mode swap an active bit with an inactive bit. Otherwise
    # exchange the signed bit of a full product with its neighbor.
    i=0 if mode==0 else 2*result["sew"]-1
    j=128 if mode==0 else i-1
    bits[i],bits[j]=bits[j],bits[i]
    require(certify(m,vlen,mode)["nonzero_terms"]==2,"No reaction to permuted products")
    bits[i],bits[j]=bits[j],bits[i]
    out=m["ports"]["value"]["bits"]
    out[-1]="1" if result["result_bits"]<128 else out[0]
    try:
        certify(m,vlen,mode)
    except ValueError as err:
        require(str(err)=="Result formatting","Unexpected rejection")
    else:
        raise ValueError("No reaction to upper-bit corruption")
    return result


def main(out,source):
    require((Path.cwd()/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    out.mkdir()
    src=out/source.name
    src.write_bytes(source.read_bytes())
    converter=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    with (out/"design.v").open("xb") as v,(out/"converter.log").open("xb") as log:
        subprocess.run([converter,src.name],cwd=out,check=True,stdout=v,stderr=log)
    runs=[]
    for vlen in WIDTHS:
        for mode in range(4):
            folder=out/f"v{vlen}m{mode}"
            folder.mkdir()
            wrapper=(f"module Check(input [{vlen*2-1}:0] products, output [127:0] value);\n"
                     f" {source.stem} #(.VLEN({vlen})) dut(.products(products),.mode(2'd{mode}),.value(value));\n"
                     "endmodule\n")
            (folder/"check.sv").write_text(wrapper)
            script=("read_verilog -sv ../design.v check.sv\nhierarchy -check -top Check\n"
                    "proc\nflatten\nopt_expr\nopt_clean\ncheck -assert\nwrite_json network.json\n")
            (folder/"proof.ys").write_text(script)
            with (folder/"yosys.log").open("xb") as f:
                subprocess.run(["yosys","-T","proof.ys"],cwd=folder,check=True,stdout=f,stderr=subprocess.STDOUT)
            entry=check(folder,vlen,mode)
            entry.update(network=digest(folder/"network.json"),script=digest(folder/"proof.ys"),
                         wrapper=digest(folder/"check.sv"),log=digest(folder/"yosys.log"))
            runs.append(entry)
            print(vlen,mode,entry["signed_width"],entry["nonzero_terms"],flush=True)
    pin(src,digest(source))
    save(out/"result.json",dict(status="PROVED_COLUMNS",top=source.stem,runs=runs,source=digest(src),
         converter=SV2V,converted=digest(out/"design.v"),
         yosys=digest(Path(shutil.which("yosys"))),checker=digest(Path(__file__)),
         mutations=["product_permutation","upper_output"]))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    g=p.add_mutually_exclusive_group()
    g.add_argument("--direct",action="store_true")
    g.add_argument("--late",action="store_true")
    a=p.parse_args()
    main(a.out,DIRECT if a.direct else STATIC if a.late else SOURCE)
