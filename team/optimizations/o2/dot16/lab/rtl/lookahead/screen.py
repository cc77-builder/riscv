"""Compare a fixed set of structures with the actual integer ALU and a full SAT miter."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import zipfile
from render import MODES
from common import HERE,digest,pin,require,save
from prove_byte import SUB,BYTE,full,GOLD
from byte_cost import helper,measure,extract,LIB,SV2V


def prove(p,rtl,spec,conv):
    for label,top,body in (("bytes","ByteMiter",spec[0]),("alu","IntMiter",spec[1])):
        (p/(label+".sv")).write_text(rtl.read_text()+"\n"+body)
        with (p/(label+".v")).open("xb") as f:
            subprocess.run([conv,label+".sv"],stdout=f,check=True,cwd=p)
        (p/(label+".ys")).write_text(f"read_verilog {label}.v\nprep -top {top} -flatten\ncheck -assert\n"
                                   "sat -verify -prove different 0 -show-inputs -show-outputs\n")
        log=p/(label+".log")
        with log.open("xb") as f:
            subprocess.run(["yosys","-T",label+".ys"],cwd=p,check=True,stdout=f,
                           stderr=subprocess.STDOUT,timeout=180)
        require("SAT proof finished - no model found: SUCCESS!" in log.read_text(),"Proof incomplete")


def screen(root,src,out,stem):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    out.mkdir()
    meta=json.loads((src/"inputs.json").read_text())
    for k,h in meta["inputs"].items():
        pin(Path(__file__).with_name(k),h)
    lib=pin(Path(os.environ["NANGATE45_LIB"]).resolve(),LIB)
    conv=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    table=extract(lib)
    canon=helper(out,"canonical")
    compact=helper(out,"compact")
    evidence=HERE/"evidence/byte-cost.json"
    previous=json.loads(evidence.read_text())
    require(previous["tools"]=={s:digest(Path(shutil.which(s)).resolve()) for s in
                               ("yosys","berkeley-abc","sta")},"Different technology tools")
    gold=pin(root/"unit8/VFEX0"/SUB,GOLD)
    wrapper=pin(root/"unitpaired/VFEX0"/SUB,previous["costs"]["after"]["rtl"][SUB])
    spec=((HERE/"rtl/ByteMiter.sv").read_text(),full(gold.read_text(),wrapper.read_text()))
    results={}
    for mode in MODES:
        label="m"+str(mode)
        rtl=pin(src/label/BYTE,meta["rtl"][str(mode)])
        rec=measure(out,label,[rtl,wrapper],lib,conv,table,canon,compact)
        p=out/label
        require(json.loads(json.dumps(rec["ports"]))==previous["costs"]["before"]["ports"],"Different ports")
        prove(p,rtl,spec,conv)
        shutil.copyfile(rtl,p/BYTE)
        rec.pop("ports")
        rec.update(bits=[8,4,2,1][mode//6],inclusive=mode%6>=3,
                   sum_form=["add","select","toggle"][mode%3] if mode<18 else "xor")
        results[label]=rec
        save(p/"receipt.json",rec)
    # Minimize the maximum path across all 160 outputs subject to the area
    # cost of the two ALU slices remaining under 0.5% of the prior VFEX0.
    base=previous["costs"]["before"]["area"]
    parent=json.loads((root/"map-unit8-ex0/result.json").read_text())["area"]
    passing={k:r for k,r in results.items() if 2*(r["area"]-base)<=parent*0.005}
    chosen=min(passing,key=lambda k:(passing[k]["paths"]["all"]["delay"],passing[k]["area"],k))
    frontier=[k for k,v in results.items() if not any(w["area"]<=v["area"] and
               w["paths"]["all"]["delay"]<=v["paths"]["all"]["delay"] and
               (w["area"]<v["area"] or w["paths"]["all"]["delay"]<v["paths"]["all"]["delay"])
               for w in results.values())]
    shutil.copyfile(src/"inputs.json",out/"inputs.json")
    keep={"inputs.json",BYTE,"map.ys","timing.tcl","abc.constr","map.log","sta.log",
          "bytes.log","alu.log","alu.ys","bytes.ys","receipt.json","design.v","sta.v","readback.ys"}
    files={p.relative_to(out).as_posix():p for p in sorted(out.rglob("*"))
           if p.is_file() and (p.name in keep or p.suffix==".rpt")}
    with zipfile.ZipFile(stem.with_suffix(".zip"),"x") as z:
        for k,p in files.items():
            z.writestr(zipfile.ZipInfo(k),p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    save(stem.with_suffix(".json"),dict(status="CHECKED_ALU_STRUCTURES",results=results,winner=chosen,
         pareto=frontier,area_limit=base+parent*0.0025,reference=digest(evidence),
         script=digest(Path(__file__)),measure=digest(HERE/"rtl/byte_cost.py"),
         files={k:digest(p) for k,p in files.items()},sha256=digest(stem.with_suffix(".zip"))))
    print("WINNER",chosen,"PARETO",frontier,flush=True)


if __name__=="__main__":
    screen(Path.cwd(),*(Path(a).resolve() for a in sys.argv[1:]))
