"""Check the new boundary algebra and every output bit of the actual integer ALU adder."""
from pathlib import Path
import argparse
import json
import os
import re
import subprocess
import zipfile

from check_exu import verify
from common import digest,pin,require,save
from byte_overlay import ADDER,SOURCE,splice
from installed import log_events
from cost import SV2V

SUB="VIntAdder64b.sv"
BYTE="VDotByteAdder.sv"
GOLD="15e30ab2863eb579099f32ca938c0b50e5d5b0dc2831ca5a1ed4da15013aad95"


def iso(root,old,new):
    a=verify(old,"VFEX0")
    b=verify(new,"VFEX0")
    require(a["profile"] in ("installed","installed8") and
            b["profile"]==a["profile"].replace("installed","paired") and
            all(a[k]==b[k] for k in ("source","generator","compiler","flags")),"Wrong build pair")
    require((new/SOURCE.name).read_text()==splice(root/"carrytree") and
            digest(new/ADDER.name)==digest(ADDER),"Wrong source body")
    x=old/"VFEX0"
    y=new/"VFEX0"
    pin(x/SUB,GOLD)
    a={p.name:digest(p) for p in x.glob("*.sv")}
    b={p.name:digest(p) for p in y.glob("*.sv")}
    require(set(a)|{BYTE}==set(b) and BYTE not in a and b[SUB]!=GOLD,"Unexpected RTL change")
    for k,v in a.items():
        if k=="LogPerfEndpoint.sv":
            require(log_events(x/k)==log_events(y/k),"Logger change")
        elif k!=SUB:
            require(b[k]==v,k)
    return dict(old=a,new=b,prior=digest(old/"result.json"),candidate=digest(new/"result.json"),
                inputs={p.name:digest(p) for p in (new/SOURCE.name,new/ADDER.name)})


def full(gold,gate):
    head=lambda s:s.split("module VIntAdder64b(\n")[1].split("\n);")[0]
    ports=head(gold)
    require(head(gate)==ports,"Port types changed")
    ins=[]
    outs=[]
    for line in ports.splitlines():
        m=re.fullmatch(r"  (input|output) +(?:\[(\d+):0\] +)?(io_\w+),?",line)
        require(m is not None,line)
        t,w,name=m.groups()
        (ins if t=="input" else outs).append((name,int(w or 0)+1))
    require(sum(n for _,n in ins)==169 and sum(n for _,n in outs)==160,"Port coverage")
    lines=["module IntMiter("+"".join(f"input [{n-1}:0] {k}, " for k,n in ins)+
           "output different);"]
    for label in ("Reference","Candidate"):
        for k,n in outs:
            lines.append(f"  wire [{n-1}:0] {label}_{k};")
        pins=[f".{k}({k})" for k,_ in ins]+[f".{k}({label}_{k})" for k,_ in outs]
        lines.append(f"  {label} u{label} ("+", ".join(pins)+");")
    lines.append("  assign different = "+" | ".join(
        f"(Reference_{k} != Candidate_{k})" for k,_ in outs)+";\nendmodule\n")
    return ("\n".join(lines)+gold.replace("module VIntAdder64b(","module Reference(")+
            "\n"+gate.replace("module VIntAdder64b(","module Candidate("))


def prove(root,src,out,stem):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    base=root/("installed8" if verify(src,"VFEX0")["profile"]=="paired8" else "installed")
    evidence=iso(root,base,src)
    conv=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    out.mkdir()
    old=(base/"VFEX0"/SUB).read_text()
    new=(src/"VFEX0"/SUB).read_text()
    block=(src/"VFEX0"/BYTE).read_text()
    expected=Path(__file__).with_name("ByteMiter.sv").read_text()
    both=full(old,new)
    cases={"all_links":("ByteMiter",expected,block,143,72),
           "whole_alu":("IntMiter",both,block,169,160)}
    checks={}
    for name,(module,miter,rtl,n,m) in cases.items():
        for faulty in (False,True):
            label=name+("_bad" if faulty else "")
            # Dropping the XOR preserves the 64 data bits but loses internal carries.
            if faulty:
                require(rtl.count(" ^ link};")==1,"Unknown separator syntax")
                rtl=rtl.replace(" ^ link};","};")
            sv=out/(label+".sv")
            sv.write_text(rtl+"\n"+miter)
            with (out/(label+".v")).open("xb") as f:
                subprocess.run([conv,sv],stdout=f,check=True)
            script=out/(label+".ys")
            script.write_text(f"read_verilog {label}.v\nprep -top {module} -flatten\ncheck -assert\n"
                              "sat -verify -prove different 0 -show-inputs -show-outputs\n")
            log=out/(label+".log")
            with log.open("xb") as f:
                rc=subprocess.run(["yosys","-T",script.name],cwd=out,stdout=f,stderr=subprocess.STDOUT,
                                  timeout=240)
            text=log.read_text()
            if faulty:
                require(rc.returncode!=0 and "proof did fail" in text,"Fault escaped: "+label)
            else:
                require(rc.returncode==0 and "SAT proof finished - no model found: SUCCESS!" in text,
                        "Incomplete proof: "+label)
            checks[label]=dict(inputs=n,outputs=m,fault=faulty,exit=rc.returncode,log=digest(log))
            print(label,n,m,rc.returncode,flush=True)
    for file,target in ((base/"VFEX0"/SUB,"before.sv"),(src/"VFEX0"/SUB,"after.sv"),
                        (src/"VFEX0"/BYTE,BYTE),(src/"plan.json","plan.json"),
                        (src/"result.json","result.json")):
        (out/target).write_bytes(file.read_bytes())
    require(iso(root,base,src)==evidence,"Inputs changed")
    files={p.name:digest(p) for p in sorted(out.iterdir())}
    with zipfile.ZipFile(stem.with_suffix(".zip"),"x") as z:
        for k in files:
            z.writestr(zipfile.ZipInfo(k),(out/k).read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    save(stem.with_suffix(".json"),dict(status="PROVED_BYTE_ADDER",checks=checks,source=evidence,
         files=files,sha256=digest(stem.with_suffix(".zip")),checker=digest(Path(__file__)),
         miter=digest(Path(__file__).with_name("ByteMiter.sv"))))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("src","out","stem"):
        p.add_argument(name,type=Path)
    args=p.parse_args()
    prove(Path.cwd(),args.src.resolve(),args.out.resolve(),args.stem.resolve())
