"""Check the complete emitted VIMac64b transition for arbitrary operands and state.

proc + flatten preserves every FF. Cut only $dff, keep the enable/reset logic
in its D cone, and bind Q ports by exact signal name. A miter compares all
next-state bits and the vector, saturation and tapped product outputs.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from check_exu import verify
from common import digest, pin, require, save
from cost import SV2V


def run(out,label,steps,want_fail=False):
    script=out/(label+".ys")
    log=out/(label+".log")
    script.write_text("\n".join(steps)+"\n")
    with log.open("xb") as f:
        rc=subprocess.run(["yosys","-T",script.name],cwd=out,stdout=f,stderr=subprocess.STDOUT,timeout=180)
    text=log.read_text()
    if want_fail:
        require(rc.returncode!=0 and "proof did fail" in text,"Negative control")
    else:
        require(rc.returncode==0,"Yosys failure: "+label)
        if label=="same":
            require("SAT proof finished - no model found: SUCCESS!" in text,"Proof not obtained")
    return {"exit":rc.returncode,"log":digest(log),"script":digest(script)}


def cut(path,name):
    raw=json.loads(path.read_text())
    dut=raw["modules"][name]
    original=set(dut["ports"])
    out={k for k,p in dut["ports"].items() if p["direction"]=="output"}
    gold=name=="VIMac64b"
    require(out==({"io_vd","io_vxsat"} if gold else {"io_vd","io_vxsat","fullProducts"}),"IO missing")
    # Name and size of every state vector come directly from its unique Q wire.
    ff={}
    qbits=set()
    for label,cell in list(dut["cells"].items()):
        kind=cell["type"]
        if kind!="$dff":
            require(kind in {"$reduce_and","$or","$mux","$not","$ne","$and","$add","$eq","$xor","$reduce_or"},
                    "Unknown combinational cell or uncut state "+kind)
            continue
        pins=cell["connections"]
        require(set(pins)=={"CLK","Q","D"} and pins["CLK"]==dut["ports"]["clock"]["bits"]
                and int(str(cell["parameters"]["CLK_POLARITY"]),2)==1,"Nonstandard register")
        q,d=pins["Q"],pins["D"]
        require(len(q)==len(d)>0 and len(set(q))==len(q) and all(isinstance(i,int) for i in q)
                and not qbits.intersection(q),"State bit alias")
        qbits.update(q)
        matches=[s for s,v in dut["netnames"].items()
                 if v["bits"]==q and not v["hide_name"] and "fullProducts"!=s]
        require(len(matches)==1,("Ambiguous register",label,matches))
        signal,=matches
        if signal=="walOut_r_1":
            require(not gold,"Unexpected old product name")
            signal="walOut_r"
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_]*",signal) and signal not in ff,"Invalid state map")
        ff[signal]=len(q)
        if signal=="walOut_r":
            require(len(q)==128,"Product register width")
            if gold:
                dut["ports"]["fullProducts"]={"direction":"output","bits":q}
            else:
                require(dut["ports"]["fullProducts"]["bits"]==q,"Tap was moved or narrowed")
        for k,direction,bits in (("state_", "input",q),("next_", "output",d)):
            port=k+signal
            require(port not in original and port not in dut["ports"],"Duplicate")
            dut["ports"][port]={"direction":direction,"bits":bits}
            dut["netnames"][port]={"hide_name":0,"bits":bits,"attributes":{}}
        del dut["cells"][label]
    require(len(ff)==22 and ff["walOut_r"]==128 and ff["fireS1_last_r"]==1 and
            [ff["wallaceOut_mid_reg_"+str(j)] for j in range(6)]==[128]*6,"Unexpected state")
    # Both module names must be visible when Yosys creates the miter.
    dut["attributes"].pop("top",None)
    dut["attributes"].pop("src",None)
    contract={k:(p["direction"],len(p["bits"])) for k,p in dut["ports"].items()}
    return {"modules":{name:dut}},dict(registers=ff,contract=contract)


def prove(root,old,alt,out):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    require(verify(old,"VFEX0")["profile"]=="release" and
            verify(alt,"VFEX0")["profile"] in ("carry","carry8","installed","installed8"),"Variants")
    out.mkdir()
    converter=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    artifacts={}
    layouts=[]
    for base,label,name in ((old,"gold","VIMac64b"),(alt,"gate","VDotMacSlice")):
        source=base/("VFEX0/"+name+".sv")
        files=[source]
        if label=="gate":
            files.append(source.with_name("VDotSegmentAdder.sv"))
        v=out/(label+".v")
        with v.open("xb") as fp:
            subprocess.run([converter,*files],stdout=fp,check=True)
        stats=run(out,label,["read_verilog "+v.name,"hierarchy -check -top "+name,"proc","flatten","opt_clean",
                             "check -assert","write_json "+label+".json"])
        cutnet,layout=cut(out/(label+".json"),name)
        layouts.append(layout)
        for_neg=label=="gate"
        net=out/(label+"-cut.json")
        net.write_text(json.dumps(cutnet,separators=(",",":"))+"\n")
        artifacts[label]=dict(rtl={f.name:digest(f) for f in files},sv2v=digest(v),yosys=stats,cut=digest(net))
        if for_neg:
            # A swapped pair of bits of the next 128-bit product tests the
            # state comparison even though current-cycle outputs still agree.
            bits=cutnet["modules"][name]["ports"]["next_walOut_r"]["bits"]
            bits[0],bits[1]=bits[1],bits[0]
            (out/"wrong-cut.json").write_text(json.dumps(cutnet,separators=(",",":"))+"\n")
    require(layouts[0]==layouts[1],"Mismatch in cut interfaces")
    for variant in ("wrong","same"):
        impl="wrong" if variant=="wrong" else "gate"
        steps=["read_json gold-cut.json","read_json "+impl+"-cut.json",
               "miter -equiv -flatten VIMac64b VDotMacSlice transition","hierarchy -check -top transition",
               "opt -full","check -assert","stat","sat -verify -prove trigger 0 -show trigger"]
        artifacts[variant]=run(out,variant,steps,variant=="wrong")
    inputs=sum(w for d,w in layouts[0]["contract"].values() if d=="input")
    state=sum(layouts[0]["registers"].values())
    save(out/"result.json",dict(status="PROVED_MAC_TRANSITION",checker=digest(Path(__file__)),
         tools=dict(sv2v=SV2V,yosys=digest(Path(shutil.which("yosys")).resolve())),
         state_bits=state,inputs=inputs-state,interface=layouts[0],evidence=artifacts))
    print("PROVED_MAC_TRANSITION",state,inputs-state,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("gold","gate","out"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    prove(Path.cwd(),a.gold.resolve(),a.gate.resolve(),a.out.resolve())
