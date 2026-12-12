"""Validate delivered SV hashes and exercise a production VFEX0 with the clock gates on."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common import digest,require,save,pin


def verify(build,unit):
    info=json.loads((build/"result.json").read_text())
    require(info["status"]=="LAB_EXU_READY","Incomplete EXU")
    plan=json.loads(pin(build/"plan.json",info["plan"]).read_text())
    pin(build/"source.json",plan["source"])
    for name,h in plan.get("extra",{}).items():
        pin(build/name,h)
    folder=build/unit
    hashes=info["rtl"][unit]
    require(hashes=={p.name:digest(p) for p in folder.iterdir() if p.is_file()},"Modified EXU")
    return plan


def test(src,out):
    require((Path.cwd()/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive build")
    plan=verify(src,"VFEX0")
    mode={"shared":16,"shared8":8,"carry":16,"carry8":8,"installed":16,"installed8":8,
          "paired":16,"paired8":8,"look":16,"look8":8,"wide":16,"wide8":8,
          "kit":16,"kit8":8,"release":0}[plan["profile"]]
    out.mkdir()
    rtl=src/"VFEX0"
    harness=Path(__file__).with_name("check_exu.cpp").resolve()
    exe=Path(shutil.which("verilator")).resolve()
    obj=out/"obj"
    cmd=[str(exe),"--cc","--exe","--build","-j","2","--assert","--threads","1","-Wno-fatal",
         "--top-module","LabUnit","--Mdir",str(obj),"-f","filelist.f",str(harness)]
    run=[str(obj/"VLabUnit"),str(mode)]
    record=dict(profile=plan["profile"],cmd=cmd,run=run,rtl=digest(src/"result.json"),
                harness=digest(harness),verilator=digest(exe),verilator_bin=digest(exe.with_name("verilator_bin")),
                version=subprocess.check_output([exe,"--version"],text=True).strip())
    save(out/"plan.json",record)
    for name,args in [("compile",cmd),("check",run)]:
        with (out/(name+".log")).open("xb") as log:
            subprocess.run(args,cwd=rtl if name=="compile" else out,check=True,
                           stdout=log,stderr=subprocess.STDOUT)
    line=(out/"check.log").read_text().strip()
    require(line.startswith(f"PASS mode={mode} ") and "\n" not in line,line)
    require(verify(src,"VFEX0")==plan,"Changed EXU")
    pin(harness,record["harness"])
    save(out/"result.json",dict(status="EXU_COMPONENT_PASS",plan=digest(out/"plan.json"),
         binary=digest(Path(run[0])),check=digest(out/"check.log"),compile=digest(out/"compile.log"),
         coverage=dict(x.split("=") for x in line.split()[1:])))
    print(line)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("src",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    test(a.src.resolve(),a.out.resolve())
