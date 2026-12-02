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
from reuse_oracle import FROZEN

CLASSIFIERS=dict(class_panel=0x434c5031,class_tail=0x434c5431,class_stream=0x434c5331)
SELECTORS=dict(nq=0x44313651,fused=0x4e465131,vector=0x56465131,packed=0x4e575331,
               schedule=0x47505258,quad=0x51443432,expand=0x45585031,
               pack_rvv=0x52565753,pack_scalar=0x42595753,**CLASSIFIERS)


def classifier_logits(build, info):
    fixture=build/"classifier-fixture.json"
    if hashlib.sha256(fixture.read_bytes()).hexdigest()!=info["classifier_fixture"]:
        raise ValueError("Classifier fixture identity mismatch")
    meta=json.loads(fixture.read_text())
    state=Path(meta["source"]).read_bytes()
    if (len(state),hashlib.sha256(state).hexdigest())!=FROZEN["host-state-p0.bin"]:
        raise ValueError("Original position-0 state mismatch")
    logits=state[24480:24480+128000]
    if (meta["logit_offset"],meta["logit_bytes"],meta["logits_sha256"])!=(24480,len(logits),hashlib.sha256(logits).hexdigest()):
        raise ValueError("Classifier oracle slice mismatch")
    return logits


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
    p.add_argument("--bad-last-logit",action="store_true",help="flip logit 31999 for the classifier NEMU rejection check")
    args=p.parse_args()
    is_classifier=args.method in CLASSIFIERS
    if args.bad_last_logit and (not is_classifier or args.target):
        p.error("--bad-last-logit requires a classifier reference run")
    if is_classifier and args.experimental_reference:
        p.error("classifier qualification requires the original reference")
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    build=args.build.resolve(); inputs=args.inputs.resolve();names=symbols(build/"first-forward-w2np.elf")
    info=json.loads((build/"build-result.json").read_text())
    if bool(info.get("classifier_probe"))!=is_classifier:
        p.error("classifier controls require the dedicated classifier guest")
    if is_classifier:
        logits=classifier_logits(build,info)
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
    is_stream=is_schedule and info.get("stream_probe",False)
    is_pack=args.method in ("pack_rvv","pack_scalar")
    struct.pack_into("<III",data,offset,selector,int(args.bad_last_logit),0)
    ref_digest=hashlib.sha256(data).hexdigest()
    image=out/"stimulus.bin"
    if args.target:
        qualified=json.loads(args.target.read_text())
        if qualified["status"]!="PASS" or qualified["reference_guest"]!=ref_digest or args.method=="quad":
            raise ValueError("Mismatched functional control")
        if is_classifier and (qualified["method"]!=args.method or qualified["negative"] or
                              qualified["logits_sha256"]!=hashlib.sha256(logits).hexdigest()):
            raise ValueError("Expected a positive classifier qualification with upstream logits")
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
        dumps=f"report.bin {names['target_report']:x} 512\n"
        if is_classifier:
            dumps+=f"guarded-logits.bin {names['class_guarded']:x} 128032\n"
        plan.write_text(dumps)
        command=[str(args.runner.resolve()),str(ref),str(image),str(out),"builtin","50000000","300",str(plan),"1"]
    image.write_bytes(data)
    with (out/"stdout.log").open("w") as stdout,(out/"stderr.log").open("w") as stderr:
        with subprocess.Popen(command,cwd=out,stdout=stdout,stderr=stderr) as job:
            (out/"launch.json").write_text(json.dumps(dict(cmd=command,pid=job.pid,supervisor=os.getpid()),indent=2)+"\n")
            timeout=(129600 if args.method=="pack_scalar" else 21600) if args.target else 330
            if args.target and is_classifier:
                timeout=86400
            try:
                code=job.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                job.kill()
                code=job.wait()
    evidence=dict(method=args.method,reference_guest=ref_digest,reference_sha256=ref_sha,exit_code=code,rows=[])
    if is_classifier:
        evidence.update(negative=args.bad_last_logit,logits_sha256=hashlib.sha256(logits).hexdigest(),logits_bytes=len(logits))
    if args.target:
        log=re.sub(r"\x1b\[[\d;]*m","",(out/"stdout.log").read_text()).splitlines()
        if is_classifier:
            evidence["rows"]=records(log,r"CLASS_WINDOW rows=(\d+) cycles=(\d+) instret=(\d+) flags=(\d+)",
                                     ("outputs","cycles","instret","flags"))
            checked=(len(evidence["rows"])==1 and log.count("CLASS_PASS rows=32000 input_bytes=324 guard_bytes=32")==1
                     and not any(line.startswith("CLASS_REJECT") for line in log))
            if checked:
                row=evidence["rows"][0]
                checked=(row["outputs"]==32000 and row["cycles"]>0 and
                         (row["flags"],row["instret"])==(qualified["report"][3],qualified["report"][5]))
        elif is_pack:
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
        if is_classifier:
            guard=struct.pack("<QQ",0xb5e9c13f6a0742d8,0xb5e9c13f6a0742d8)
            expected=bytearray(logits)
            if args.bad_last_logit:
                expected[-4]^=1
            observed=(out/"guarded-logits.bin").read_bytes()
            checked=(observed==guard+expected+guard and report[:3]==(0x434c4153,selector,32000)
                     and report[4]>0 and report[5]>0)
            evidence["observed_sha256"]=hashlib.sha256(observed[16:-16]).hexdigest()
            checked=checked and report[6:8]==((94,31999) if args.bad_last_logit else (0,0))
        elif is_stream:
            checked=report[:3]==(0x5354524d,selector,16) and report[6]==report[9]==0
        elif is_schedule or args.method in expected_magic:
            checked=report[:2]==(expected_magic.get(args.method,0x53434844),selector)
        else:
            checked=report[0]==0x4c415952 and report[1]==6 and report[2] in (12,36) and report[3]==fused
        if args.bad_last_logit:
            good=checked and run["reason"]=="bad_trap" and run["halt_pc"]!=names["full_success_trap"]
        else:
            good=(code==0 and checked and run["reason"]=="good_trap" and run["halt_pc"]==names["full_success_trap"])
    evidence["status"]="PASS" if good else "FAIL"
    (out/"validation.json").write_text(json.dumps(evidence,indent=2)+"\n")
    print(evidence["status"],args.method,evidence.get("report",[])[:4],evidence["rows"])
    return 0 if good else 1


if __name__=="__main__":
    raise SystemExit(main())
