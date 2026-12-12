"""Check the actual two-edge signed VMUL datapath, including cross-lane isolation.

The transition comes from the Yosys FF cut, not from a reimplemented multiplier.
All incoming register values and the second cycle's operation are free. After
constant propagation each 16-bit result must be structurally independent of
everything except the corresponding pair of bytes. Exhaust every such pair
with Python integer bitsets, including both signed extrema.
"""
import argparse
from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
from check_exu import verify
from common import digest,require,save,sha,pin
from prove_slice import cut


def wrapper(contract):
    pins=contract["contract"]
    # Signed types 0100 encode e8. Only the first operation is constrained.
    cfg={"reset":0,"io_fire":1,"io_srcType_0":4,"io_srcType_1":4,
         "io_highHalf":0,"io_isMacc":0,"io_isSub":0,"io_widen":0,"io_isFixP":0}
    args=["output [127:0] result"]
    wires=[]
    stages=[[],[]]
    require(set(cfg)<=set(pins),"Expected operation controls")
    for key,(direction,width) in pins.items():
        bus=f"[{width-1}:0]"
        if direction=="input":
            if key.startswith("state_"):
                args.append(f"input {bus} {key}")
                a=key
                b="next_"+key[6:]
                require(pins[b]==("output",width),"Stage transfer")
                wires.append(f"wire {bus} {b};")
            else:
                a=f"{width}'d{cfg[key]}" if key in cfg else "first_"+key
                b=f"{width}'d0" if key=="reset" else "second_"+key
                if key not in cfg:
                    args.append(f"input {bus} {a}")
                if key!="reset":
                    args.append(f"input {bus} {b}")
        else:
            a=key if key.startswith("next_") else ""
            b="result" if key=="next_walOut_r" else ""
        for col,signal in zip(stages,(a,b),strict=True):
            if signal:
                col.append(f".{key}({signal})")
    return ("module TwoEdges(\n  "+",\n  ".join(args)+"\n);\n"+"\n".join(wires)+"\n"+
            "".join("VDotMacSlice stage%d(\n  %s\n);\n"%(i,",\n  ".join(cols))
                    for i,cols in enumerate(stages))+"endmodule\n")


def truth():
    bits=[bytearray(8192) for _ in range(16)]
    for i in range(65536):
        a=((i&255)^128)-128
        b=((i>>8)^128)-128
        word=a*b
        for j,row in enumerate(bits):
            row[i>>3]|=((word>>j)&1)<<(i&7)
    return [int.from_bytes(row,"little") for row in bits]


def check_net(dut):
    ports=dut["ports"]
    x=ports["first_io_vs1"]["bits"]
    y=ports["first_io_vs2"]["bits"]
    out=ports["result"]["bits"]
    require(len(x)==len(y)==64 and len(set(x+y))==128 and len(out)==128,"Inputs and product")
    drivers={}
    for cell in dut["cells"].values():
        kind=cell["type"]
        require(kind in ("$_AND_","$_NOT_"),"Not an AND-inverter graph: "+kind)
        ps=cell["connections"]
        dst,=ps["Y"]
        require(dst not in drivers and isinstance(dst,int),"Ambiguous drivers")
        drivers[dst]=(ps["A"][0],ps["B"][0] if kind=="$_AND_" else None)
    @lru_cache(None)
    def sources(wire):
        if wire in ("0","1"):
            return frozenset()
        if wire not in drivers:
            return frozenset([wire])
        a,b=drivers[wire]
        return sources(a) if b is None else sources(a)|sources(b)
    limit=(1<<65536)-1
    vars=[(limit//((1<<(2<<j))-1))*((1<<(1<<j))-1)<<(1<<j) for j in range(16)]
    expected=truth()
    result=[]
    for lane in range(8):
        inputs=x[8*lane:8*lane+8]+y[8*lane:8*lane+8]
        outputs=out[16*lane:16*lane+16]
        deps=frozenset().union(*(sources(w) for w in outputs))
        require(set(inputs)==deps,("Nonlocal fan-in",lane,sorted(map(str,deps-set(inputs)))[:20]))
        table=dict(zip(inputs,vars,strict=True))
        table.update({"0":0,"1":limit})
        def value(w):
            if w not in table:
                a,b=drivers[w]
                table[w]=(limit^value(a)) if b is None else (value(a)&value(b))
            return table[w]
        got=[value(w) for w in outputs]
        require(got==expected,"Signed byte product "+str(lane))
        require(got[::-1]!=expected and
                sources(out[16*((lane+1)%8)])-set(inputs),"Insensitive control")
        result.append(dict(lane=lane,free=len(deps),cases=65536,
                           truth=sha(b"".join(v.to_bytes(8192,"little") for v in got))))
    return result


def prove(root,base,proof,out):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    verify(base,"VFEX0")
    receipt=json.loads((proof/"result.json").read_text())
    require(receipt["status"]=="PROVED_MAC_TRANSITION","Transition not proved")
    pin(Path(__file__).with_name("prove_slice.py"),receipt["checker"])
    gate=receipt["evidence"]["gate"]
    for name,h in gate["rtl"].items():
        pin(base/"VFEX0"/name,h)
    src=pin(proof/"gate-cut.json",gate["cut"])
    net,contract=cut(proof/"gate.json","VDotMacSlice")
    require(net==json.loads(src.read_text()),"Cut changed")
    out.mkdir()
    (out/"slice.json").write_bytes(src.read_bytes())
    (out/"two.v").write_text(wrapper(contract))
    commands=["read_json slice.json","read_verilog two.v","hierarchy -check -top TwoEdges","flatten",
              "opt -full","check -assert","techmap","opt -full","abc -g AND","clean",
              "check -assert","stat","write_json two.json"]
    (out/"two.ys").write_text("\n".join(commands)+"\n")
    with (out/"yosys.log").open("xb") as f:
        subprocess.run(["yosys","-T","two.ys"],cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=120)
    dut=json.loads((out/"two.json").read_text())["modules"]["TwoEdges"]
    rows=check_net(dut)
    save(out/"result.json",dict(status="PROVED_E8_PRODUCTS",checker=digest(Path(__file__)),
         proof=digest(proof/"result.json"),rtl=gate["rtl"],lanes=rows,
         files={p.name:digest(p) for p in sorted(out.iterdir()) if p.is_file()}))
    print("PROVED_E8_PRODUCTS",len(rows),sum(v["cases"] for v in rows))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("src","proof","out"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    prove(Path.cwd(),a.src.resolve(),a.proof.resolve(),a.out.resolve())
