"""Test all widths through the real 64-bit multiplier slices. Check a trace independently."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from check_exu import verify
from common import digest,pin,require,save
from prove_columns import SOURCE,STATIC,WIDTHS,config

PORTS=dict(clock=1,reset=1,fire=1,mode=2,a=512,b=512,valid=1,result_mode=2,
           products=1024,result128=128,result256=128,result512=128)


def oracle(a,b,mode):
    def signed(x,width):
        sign=1<<(width-1)
        return (x&(sign-1))-(x&sign)
    sew,lanes,width,dst=config(512,mode)
    full=[signed(a>>i,sew)*signed(b>>i,sew) for i in range(0,512,sew)]
    bits=sum((x%(1<<(2*sew)))<<(i*2*sew) for i,x in enumerate(full))
    return dict(result_mode=mode,products=bits,**{
        "result"+str(v):sum(full[:config(v,mode)[1]])%(1<<dst) for v in WIDTHS})


def trace(path):
    # Parse scalar and vector changes for the top pins. Evaluate once all
    # events at a given VCD timestamp are present, including NBA updates.
    pins={}
    codes={}
    values={}
    last=None
    at=None
    waiting=None
    records=[]
    ticks=0
    ps=False
    def event(t):
        nonlocal last,waiting,ticks
        curr=values["clock"]
        if last==0 and curr==1:
            ticks+=1
            if values["reset"]:
                waiting=None
            require(values["valid"]==int(waiting is not None),"Trace latency")
            if waiting:
                tag,desired=waiting
                require(t==tag+4000 and all(values[k]==v for k,v in desired.items()),"Trace data")
                records.append(dict(issue_ps=tag,result_ps=t,mode=values["result_mode"],
                                    low128=f'{values["result128"]:032x}',
                                    full512=f'{values["result512"]:032x}'))
            waiting=(t,oracle(values["a"],values["b"],values["mode"])) if (
                values["fire"] and not values["reset"]) else None
        last=curr
    for line in path.read_text().splitlines():
        s=line.strip()
        if s.startswith("$var "):
            _,_,w,code,k,*rest=s.split()
            if k in PORTS and k not in pins:
                require(int(w)==PORTS[k],"Trace pin width")
                pins[k]=code
                codes[code]=k
        elif s.startswith("$timescale"):
            ps=bool(re.fullmatch(r"\$timescale\s+1\s*ps\s+\$end",s))
        elif s.startswith("#"):
            if at is not None:
                event(at)
            at=int(s[1:])
        elif s.startswith("b"):
            num,code=s.split()
            if code in codes:
                values[codes[code]]=int(num[1:],2)
        elif s[:1] in ("0","1") and s[1:] in codes:
            values[codes[s[1:]]]=int(s[0])
    event(at)
    require(ps and set(pins)==set(PORTS) and ticks==64 and len(records)==61 and
            {r["mode"] for r in records}==set(range(4)),"Incomplete trace")
    # With all e32 elements equal to INT32_MIN the exact VLEN=512 sum is 2^66.
    require(any(int(r["full512"],16)==1<<66 and r["mode"]==3 for r in records),"Missing overflow example")
    return records


def run(src,out):
    require((Path.cwd()/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    proof=verify(src,"VFEX0")
    require(proof["profile"]=="installed","Require the actual installed source")
    out.mkdir()
    files=[SOURCE,STATIC,SOURCE.with_name("ColumnsLab.sv"),src/"VFEX0/VDotMacSlice.sv",
           src/"VFEX0/VDotSegmentAdder.sv",SOURCE.with_name("check_columns.cpp")]
    for p in files:
        (out/p.name).write_bytes(p.read_bytes())
    exe=Path(shutil.which("verilator")).resolve()
    cmd=[str(exe),"--cc","--exe","--build","-j","1","--threads","1","--assert","--trace",
         "--trace-depth","1","--trace-max-width","1024","--timescale-override","1ns/1ps",
         "--top-module","ColumnsLab","--Mdir","obj","-Wno-fatal",*[p.name for p in files]]
    plan=dict(exe=digest(exe),cmd=cmd,identity=digest(src/"result.json"),
              sources={p.name:digest(p) for p in files},checker=digest(Path(__file__)))
    save(out/"plan.json",plan)
    for argv,log in ((cmd,"compile.log"),(["obj/VColumnsLab"],"check.log")):
        with (out/log).open("xb") as f:
            subprocess.run(argv,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=500)
    line=(out/"check.log").read_text().strip()
    require(line.startswith("PASS ") and "\n" not in line,line)
    stats={k:int(v) for k,v in (s.split("=") for s in line.split()[1:])}
    require(stats["products"]==sum(stats[n]*(512//w) for n,w in
            zip(("e8_low","e8_full","e16","e32"),(8,8,16,32),strict=True)),"Missing products")
    vcd=out/"columns.vcd"
    data=trace(vcd)
    for p in files:
        pin(p,plan["sources"][p.name])
        pin(out/p.name,plan["sources"][p.name])
    require(verify(src,"VFEX0")==proof,"Changed source")
    save(out/"result.json",dict(status="COLUMNS_SIMULATED",stats=stats,trace=data,
        files={p:digest(out/p) for p in ("plan.json","compile.log","check.log","columns.vcd","obj/VColumnsLab")}))
    print(line,"VCD rows",len(data))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("src",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(a.src.resolve(),a.out.resolve())
