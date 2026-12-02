"""Validate a focused guest in NEMU or measure its cycles with DiffTest on f149."""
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

SELECTORS=dict(nq=0x44313651,fused=0x4e465131,vector=0x56465131,packed=0x4e575331,
               schedule=0x47505258,quad=0x51443432,expand=0x45585031,
               pack_rvv=0x52565753,pack_scalar=0x42595753)


def records(log, pattern, fields):
    return [dict(zip(fields,map(int,match.groups()))) for line in log if (match:=re.fullmatch(pattern,line))]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("build",type=Path)
    p.add_argument("inputs",type=Path)
    p.add_argument("runner",type=Path)
    p.add_argument("method",choices=SELECTORS)
    p.add_argument("out",type=Path)
    p.add_argument("--target",type=Path,help="validation.json from the NEMU pass")
    p.add_argument("--cpu",type=int)
    p.add_argument("--experimental-reference",type=Path)
    args=p.parse_args()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    build=args.build.resolve(); inputs=args.inputs.resolve();names=symbols(build/"first-forward-w2np.elf")
    ref=inputs/"reference.so"
    ref_sha=HASHES["reference.so"]
    if args.experimental_reference:
        if args.target: p.error("f149 requires the original reference")
        record=json.loads(args.experimental_reference.read_text())
        ref=Path(record["binary"]);ref_sha=record["sha256"]
    assert hashlib.sha256(ref.read_bytes()).hexdigest()==ref_sha
    data=bytearray((build/"first-forward-w2np.bin").read_bytes())
    offset=names["target_control"]-names["_start"]
    assert data[offset:offset+12]==struct.pack("<III",3,0,1)
    fused=2 if args.method=="vector" else int(args.method=="fused")
    selector=SELECTORS[args.method]
    is_schedule=args.method in ("packed","schedule","quad")
    is_stream=is_schedule and json.loads((build/"build-result.json").read_text()).get("stream_probe",False)
    is_pack=args.method in ("pack_rvv","pack_scalar")
    struct.pack_into("<III",data,offset,selector,0,0)
    ref_digest=hashlib.sha256(data).hexdigest()
    image=out/"stimulus.bin"
    if args.target:
        qualified=json.loads(args.target.read_text())
        if qualified["status"]!="PASS" or qualified["reference_guest"]!=ref_digest or args.method=="quad":
            raise ValueError("Mismatched functional control")
        if args.cpu is None: p.error("--target also requires --cpu")
        os.sched_setaffinity(0,{args.cpu});os.nice(5)
        for name in ("f149","boot.bin"):
            assert hashlib.sha256((inputs/name).read_bytes()).hexdigest()==HASHES[name]
        struct.pack_into("<I",data,offset+8,1)
        cycle_limit=70000000 if args.method=="pack_scalar" else 18000000
        command=[str(inputs/"f149"),"-i",str(image),f"--flash={inputs/'boot.bin'}","--ram-size=128MB",
                 f"--diff={ref}",f"--max-cycles={cycle_limit}","--seed=1","--log-end=0"]
    else:
        plan=out/"dump-plan.txt"
        plan.write_text(f"report.bin {names['target_report']:x} 512\n")
        command=[str(args.runner.resolve()),str(ref),str(image),str(out),"builtin","50000000","300",str(plan),"1"]
    image.write_bytes(data)
    with (out/"stdout.log").open("w") as stdout,(out/"stderr.log").open("w") as stderr:
        with subprocess.Popen(command,cwd=out,stdout=stdout,stderr=stderr) as job:
            (out/"launch.json").write_text(json.dumps(dict(cmd=command,pid=job.pid,supervisor=os.getpid()),indent=2)+"\n")
            timeout=(129600 if args.method=="pack_scalar" else 21600) if args.target else 330
            try:
                code=job.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                job.kill()
                code=job.wait()
    evidence=dict(method=args.method,reference_guest=ref_digest,reference_sha256=ref_sha,exit_code=code,rows=[])
    if args.target:
        log=re.sub(r"\x1b\[[\d;]*m","",(out/"stdout.log").read_text()).splitlines()
        if is_pack:
            evidence["bind"]=records(log,r"BIND cycles=(\d+) instret=(\d+)",("cycles","instret"))
            evidence["rows"]=records(log,r"PACK_SHAPE k=(\d+) panels=(\d+) cycles=(\d+) instret=(\d+)",
                                     ("k","panels","cycles","instret"))
            checked=("PACKING_PASS bytes=1949184" in log and len(evidence["bind"])==1 and
                     [(d["k"],d["panels"]) for d in evidence["rows"]]==[(288,172),(768,6)])
        elif args.method=="expand":
            evidence["rows"]=records(log,r"EXPAND k=(\d+) token=(\d+) cycles=(\d+) instret=(\d+)",("k","token","cycles","instret"))
            checked=("EXPAND_PASS shapes=2 tokens=2" in log and
                     [(d["k"],d["token"]) for d in evidence["rows"]]==[(288,0),(288,1),(768,0),(768,1)])
        elif is_stream:
            evidence["rows"]=records(log,r"STREAM token=(\d+) panels=(\d+) cycles=(\d+) instret=(\d+) flags=(\d+)",
                                     ("token","panels","cycles","instret","flags"))
            checked=("STREAM_PASS rows=4608 tokens=2" in log and
                     [(d["token"],d["panels"],d["flags"]) for d in evidence["rows"]]==[(0,16,0),(1,16,0)])
        elif is_schedule:
            evidence["rows"]=records(log,r"SHAPE k=(\d+) token=(\d+) cycles=(\d+) instret=(\d+) flags=(\d+)",("k","token","cycles","instret","flags"))
            evidence["repack"]=records(log,r"REPACK k=(\d+) cycles=(\d+) instret=(\d+)",("k","cycles","instret"))
            checked=("SCHEDULE_PASS rows=288 shapes=2 tokens=2" in log and
                     [(d["k"],d["token"]) for d in evidence["rows"]]==[(288,0),(288,1),(768,0),(768,1)]
                     and [d["k"] for d in evidence["repack"]]==[288,768])
        else:
            expected_edges=qualified["report"][2]
            evidence["rows"]=records(log,r"LAYER n=(\d+) cycles=(\d+) instret=(\d+) flags=(\d+)",("layer","cycles","instret","flags"))
            checked=f"LAYERS_PASS layers=6 edges={expected_edges}" in log and [d["layer"] for d in evidence["rows"]]==list(range(6))
        good=(code==0 and checked and any("Difftest enabled" in l for l in log)
              and sum(f"HIT GOOD TRAP at pc = 0x{names['full_success_trap']:x}" in l for l in log)==1
              and not (out/"stderr.log").stat().st_size)
    else:
        run=json.loads((out/"reference-result.json").read_text())
        report=struct.unpack("<64Q",(out/"report.bin").read_bytes())
        evidence["report"]=report
        expected_magic={"expand":selector,"pack_rvv":0x5041434b,"pack_scalar":0x5041434b}
        if is_stream:
            checked=report[:3]==(0x5354524d,selector,16) and report[6]==report[9]==0
        elif is_schedule or args.method in expected_magic:
            checked=report[:2]==(expected_magic.get(args.method,0x53434844),selector)
        else:
            checked=report[0]==0x4c415952 and report[1]==6 and report[2] in (12,36) and report[3]==fused
        good=(code==0 and checked and run["reason"]=="good_trap" and run["halt_pc"]==names["full_success_trap"])
    evidence["status"]="PASS" if good else "FAIL"
    (out/"validation.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print(evidence["status"],args.method,evidence.get("report",[])[:4],evidence["rows"])
    return 0 if good else 1


if __name__=="__main__":
    raise SystemExit(main())
