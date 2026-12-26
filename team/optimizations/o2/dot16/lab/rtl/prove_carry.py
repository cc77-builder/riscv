"""Exhaustive final adder equivalence and a wrong-boundary negative control."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
from check_exu import verify
from common import digest,pin,require,save
from cost import SV2V


def prove(base,out):
    require((Path.cwd()/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    plan=verify(base,"VFEX0")
    require(plan["profile"] in ("carry8","carry"),"Not the segmented profile")
    out.mkdir()
    converter=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    sv=base/"VFEX0/VDotSegmentAdder.sv"
    miter=Path(__file__).with_name("CarryMiter.sv")
    target=out/miter.name
    shutil.copyfile(sv,out/sv.name)
    check=miter.read_text()
    results={}
    for label,source in [("wrong",check.replace("pass[2] & carries[i]","pass[0] & carries[i]")),
                         ("all",check)]:
        target.write_text(source)
        with (out/(label+".v")).open("xb") as v:
            subprocess.run([converter,out/sv.name,target],stdout=v,check=True)
        script=out/(label+".ys")
        script.write_text(f"read_verilog {label}.v\nprep -top CarryMiter -flatten\ncheck -assert\n"
                          "sat -verify -prove different 0 -show a,b,pass,reference,test\n")
        log=out/(label+".log")
        with log.open("xb") as f:
            rc=subprocess.run(["yosys","-T",script.name],cwd=out,stdout=f,stderr=subprocess.STDOUT,timeout=120)
        text=log.read_text()
        if label=="all":
            require(rc.returncode==0 and "SAT proof finished - no model found: SUCCESS!" in text,"Unproved adder")
        else:
            require(rc.returncode!=0 and "proof did fail" in text,"Negative control must fail")
        results[label]=dict(log=digest(log),exit=rc.returncode,script=digest(script),source=digest(out/(label+".v")))
    save(out/"result.json",dict(status="PROVED_SEGMENT_ADDER",rtl=digest(sv),miter=digest(miter),
                                free_bits=259,checks=results))
    print("PROVED_SEGMENT_ADDER",digest(sv),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("src",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    prove(a.src.resolve(),a.out.resolve())
