"""Proof of a 107-bit addition and of its exact substitution in both emitted FMA modules."""
from pathlib import Path
import argparse
import json
import os
import re
import shutil
import subprocess
import zipfile
from check_exu import verify
from common import HERE,digest,pin,require,save,sha
from installed import log_events
from wide_overlay import SOURCE,WIDE,SV_GOLD,splice
from byte_overlay import check_look
from cost import SV2V

MOD="VectorFloatFMA.sv"
ADD="VDotWideSum.sv"
LEGACY="  wire [106:0] _adder_lowbit_f64_T = 107'(_U_CSA3to2_io_out_sum + _U_CSA3to2_io_out_car);\n"
WIRE="  wire [106:0] _wideSum_z;\n"
INSTANCE="""  VDotWideSum wideSum (
    .a (_U_CSA3to2_io_out_sum),
    .b (_U_CSA3to2_io_out_car),
    .z (_wideSum_z)
  );
"""


def checked_replace(text,old,new=""):
    require(text.count(old)==1,"Unexpected expression: "+old[:48])
    return text.replace(old,new)


def context(a,b):
    require("_wideSum_z" not in a and "_adder_lowbit_f64_T" not in b,"Ambiguous net")
    before=checked_replace(a,LEGACY)
    after=checked_replace(checked_replace(b,WIRE),INSTANCE).replace("_wideSum_z","_adder_lowbit_f64_T")
    # Preserve every token and every comment or preprocessing line. CIRCT
    # reflows long concatenations because the replacement name is shorter.
    special=lambda s:[line for line in s.splitlines() if "//" in line or chr(96) in line or "/*" in line]
    require(special(before)==special(after) and before.split()==after.split(),"FMA context changed")
    return dict(references=before.count("_adder_lowbit_f64_T"),tokens=len(before.split()),
                context=sha(" ".join(before.split()).encode()))


def identity(root,suffix):
    old=root/("unitlook"+suffix)
    base=root/("unitwide"+suffix)
    a=verify(old,"VFEX0")
    b=verify(base,"VFEX0")
    require(b["profile"]=="wide"+suffix and all(a[k]==b[k] for k in
            ("source","compiler","generator","flags")),"Wrong arithmetic variant")
    check_look(root,old,old/"source.json")
    require((base/SOURCE.name).read_text()==splice(root/"carrytree") and
            digest(base/WIDE.name)==digest(WIDE),"Different FMA sources")
    require(all(b["extra"][k]==v for k,v in a["extra"].items()),"Earlier adders changed")
    x,y=old/"VFEX0",base/"VFEX0"
    hashes=lambda d:{p.name:digest(p) for p in sorted(d.glob("*.sv"))}
    first,second=hashes(x),hashes(y)
    require(set(first)|{ADD}==set(second) and ADD not in first and
            all(second[k]==h for k,h in first.items() if k not in (MOD,"LogPerfEndpoint.sv")),
            "Changed RTL outside the adder")
    require(log_events(x/"LogPerfEndpoint.sv")==log_events(y/"LogPerfEndpoint.sv"),"Logging")
    check=context(pin(x/MOD,SV_GOLD).read_text(),(y/MOD).read_text())
    classes=base/"classes"
    return dict(unit=digest(base/"result.json"),before=digest(old/"result.json"),common=check,
                rtl=second,inputs=b["extra"],source=b["source"],
                classes={p.relative_to(classes).as_posix():digest(p) for p in sorted(classes.rglob("*"))
                         if p.is_file()})


def prove(root,out,stem):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    out.mkdir()
    variants={s or "16":identity(root,s) for s in ("","8")}
    dual,narrow=variants.values()
    require(dual["classes"]==narrow["classes"] and dual["inputs"]==narrow["inputs"] and
            all(dual["rtl"][k]==narrow["rtl"][k] for k in (MOD,ADD)),"Different configurations")
    ctrl=root/"unitlook/VFEX0"
    new=root/"unitwide/VFEX0"
    for name,src in (("old.sv",ctrl/MOD),("new.sv",new/MOD),(ADD,new/ADD)):
        shutil.copyfile(src,out/name)
    # Deliberately break the carry input binding, independently of the arithmetic SAT.
    bad=checked_replace((new/MOD).read_text(),".b (_U_CSA3to2_io_out_car)",".b (_U_CSA3to2_io_out_sum)")
    try:
        context((ctrl/MOD).read_text(),bad)
    except ValueError as e:
        require("Unexpected expression" in str(e),"Wrong failure")
    else:
        raise ValueError("Accepted a swapped input")
    conv=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    miter=Path(__file__).with_name("WideMiter.sv").read_text()
    for name,body in (("all",miter),("bad",checked_replace(miter,".b(b)",".b(b ^ (107'd1 << 80))"))):
        (out/(name+".sv")).write_text(body)
        with (out/(name+".v")).open("xb") as v:
            subprocess.run([conv,ADD,name+".sv"],cwd=out,stdout=v,check=True)
        (out/(name+".ys")).write_text(f"read_verilog {name}.v\nprep -top WideMiter -flatten\ncheck -assert\n"
                                      "sat -verify -prove different 0 -show-inputs -show-outputs\n")
        log=out/(name+".log")
        with log.open("xb") as f:
            rc=subprocess.run(["yosys","-T",name+".ys"],cwd=out,stdout=f,stderr=subprocess.STDOUT,timeout=180)
        if name=="bad":
            require(rc.returncode!=0 and "proof did fail" in log.read_text(),"Uncaught carry-row fault")
        else:
            require(rc.returncode==0 and "SAT proof finished - no model found: SUCCESS!" in log.read_text(),
                    "No wide addition proof")
    require(variants=={s or "16":identity(root,s) for s in ("","8")},"Changed inputs")
    files={p.name:digest(p) for p in sorted(out.iterdir())}
    with zipfile.ZipFile(stem.with_suffix(".zip"),"x") as z:
        for name in files:
            z.writestr(zipfile.ZipInfo(name),(out/name).read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    save(stem.with_suffix(".json"),dict(status="WIDE_SUM_EQUIVALENT",inputs=214,outputs=107,
         wiring_fault_rejected=True,variants=variants,files=files,
         checker=digest(Path(__file__)),sha256=digest(stem.with_suffix(".zip"))))
    print("WIDE_SUM_EQUIVALENT",dual["common"],flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("stem",type=Path)
    args=ap.parse_args()
    prove(Path.cwd(),args.out.resolve(),args.stem.resolve())
