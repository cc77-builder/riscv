"""Validate the six-layer focused guest in NEMU or execute its paid-for cycles on f149."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
from reference_forward import symbols
from restore_nq import HASHES


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("build",type=Path)
    p.add_argument("inputs",type=Path)
    p.add_argument("runner",type=Path)
    p.add_argument("method",choices=("nq","fused"))
    p.add_argument("out",type=Path)
    p.add_argument("--target",type=Path,help="validation.json from the NEMU pass")
    p.add_argument("--cpu",type=int)
    args=p.parse_args()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    build=args.build.resolve(); inputs=args.inputs.resolve();names=symbols(build/"first-forward-w2np.elf")
    ref=inputs/"reference.so"
    assert hashlib.sha256(ref.read_bytes()).hexdigest()==HASHES["reference.so"]
    data=bytearray((build/"first-forward-w2np.bin").read_bytes())
    offset=names["target_control"]-names["_start"]
    assert data[offset:offset+12]==struct.pack("<III",3,0,1)
    fused=int(args.method=="fused")
    struct.pack_into("<III",data,offset,0x4e465131 if fused else 0x44313651,0,0)
    ref_digest=hashlib.sha256(data).hexdigest()
    image=out/"stimulus.bin"
    if args.target:
        qualified=json.loads(args.target.read_text())
        if qualified["status"]!="PASS" or qualified["reference_guest"]!=ref_digest:
            raise ValueError("Mismatched functional control")
        if args.cpu is None: p.error("--target also requires --cpu")
        os.sched_setaffinity(0,{args.cpu});os.nice(5)
        for name in ("f149","boot.bin"):
            assert hashlib.sha256((inputs/name).read_bytes()).hexdigest()==HASHES[name]
        struct.pack_into("<I",data,offset+8,1)
        command=[str(inputs/"f149"),"-i",str(image),f"--flash={inputs/'boot.bin'}","--ram-size=128MB",
                 f"--diff={ref}","--max-cycles=18000000","--seed=1","--log-end=0"]
    else:
        plan=out/"dump-plan.txt"
        plan.write_text(f"report.bin {names['target_report']:x} 512\n")
        command=[str(args.runner.resolve()),str(ref),str(image),str(out),"builtin","50000000","300",str(plan),"1"]
    image.write_bytes(data)
    with (out/"stdout.log").open("w") as stdout,(out/"stderr.log").open("w") as stderr:
        with subprocess.Popen(command,cwd=out,stdout=stdout,stderr=stderr) as job:
            (out/"launch.json").write_text(json.dumps(dict(cmd=command,pid=job.pid,supervisor=os.getpid()),indent=2)+"\n")
            code=job.wait(timeout=21600 if args.target else 330)
    evidence=dict(method=args.method,reference_guest=ref_digest,exit_code=code,rows=[])
    if args.target:
        log=re.sub(r"\x1b\[[\d;]*m","",(out/"stdout.log").read_text()).splitlines()
        for line in log:
            match=re.fullmatch(r"LAYER n=(\d+) cycles=(\d+) instret=(\d+) flags=(\d+)",line)
            if match:
                l,c,i,f=map(int,match.groups());evidence["rows"].append(dict(layer=l,cycles=c,instret=i,flags=f))
        good=(code==0 and any("Difftest enabled" in l for l in log) and "LAYERS_PASS layers=6 edges=12" in log
              and sum(f"HIT GOOD TRAP at pc = 0x{names['full_success_trap']:x}" in l for l in log)==1
              and [d["layer"] for d in evidence["rows"]]==list(range(6)) and not (out/"stderr.log").stat().st_size)
    else:
        run=json.loads((out/"reference-result.json").read_text())
        report=struct.unpack("<64Q",(out/"report.bin").read_bytes())
        evidence["report"]=report
        good=(code==0 and run["reason"]=="good_trap" and run["halt_pc"]==names["full_success_trap"]
              and report[:4]==(0x4c415952,6,12,fused))
    evidence["status"]="PASS" if good else "FAIL"
    (out/"validation.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print(evidence["status"],args.method,evidence.get("report",[])[:4],evidence["rows"])
    return 0 if good else 1


if __name__=="__main__":
    raise SystemExit(main())
