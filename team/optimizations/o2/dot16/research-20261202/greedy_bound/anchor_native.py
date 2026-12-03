"""Measure one trained greedy request on the original f149, matching its signed reference windows."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import resource
import struct
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from reference_forward import symbols
from restore_nq import HASHES


def sha(data):return sha256(data).hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("root","build","out"):ap.add_argument(key,type=Path)
    ap.add_argument("--method",choices=("first_dense","first_bound","first_all","first_logits_base"),required=True)
    ap.add_argument("--hardware",choices=("f149","prefix"),default="f149")
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args();r=a.root.resolve();b=a.build.resolve();out=a.out.resolve()
    data=json.loads((b/"result.json").read_bytes());ref=data["trials"][a.method]
    inputs=r/"inputs"
    for p in (a.hardware,"reference.so","boot.bin"):
        if sha((inputs/p).read_bytes())!=HASHES[p]:raise ValueError(p)
    elf=b/"session.elf";names=symbols(elf);base=names["_start"]
    path=b/a.method/"native.bin";image=bytearray(path.read_bytes())
    if sha(elf.read_bytes())!=data["elf"] or sha(image)!=ref["native_uart_image_sha256"] or ref["trap"]!="good_trap":
        raise ValueError("Guest selection not signed by the reference")
    flag=names["anchor_uart"]-base
    if struct.unpack_from("<I",image,flag)!=(1,):raise ValueError("Expected UART flag")
    struct.pack_into("<I",image,flag,0)
    if sha(image)!=ref["image_sha256"]:raise ValueError("UART change is not isolated")
    del image
    mode={"first_dense":0,"first_all":1,"first_bound":2,"first_logits_base":4}[a.method]
    out.mkdir();d=out/"run";d.mkdir()
    os.sched_setaffinity(0,{a.cpu});os.nice(5)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));resource.setrlimit(resource.RLIMIT_FSIZE,(16<<20,16<<20))
    cmd=[str(inputs/a.hardware),"-i",str(path),f"--flash={inputs/'boot.bin'}","--ram-size=128MB",
         f"--diff={inputs/'reference.so'}","--max-cycles=40000000","--seed=1","--log-end=0"]
    env=dict(os.environ,OMP_NUM_THREADS="1",EMU_THREADS="1");env.pop("XS_NEGATIVE_VECTOR_TARGET",None)
    info=dict(argv=cmd,cpu=a.cpu,method=a.method,elf=data["elf"],gold=data["gold_sha256"],hardware_sha256=HASHES[a.hardware],
              reference_sha256=HASHES["reference.so"],flash_sha256=HASHES["boot.bin"],image_sha256=ref["native_uart_image_sha256"],
              reference_image_sha256=ref["image_sha256"],reference_result=str(b/"result.json"),started_unix=time.time())
    with (d/"stdout.log").open("wb") as log,(d/"stderr.log").open("wb") as err:
        with subprocess.Popen(cmd,stdout=log,stderr=err,cwd=d,env=env) as proc:
            info.update(pid=proc.pid,supervisor=os.getpid(),status="RUNNING")
            (d/"launch.json").write_text(json.dumps(info,indent=2)+"\n")
            code=proc.wait()
    raw=(d/"stdout.log").read_bytes()
    lines=re.sub(rb"\x1b\[[\d;]*m",b"",raw).decode(errors="replace").splitlines()
    events=[line for line in lines if line.startswith("ANCHOR_WINDOW ")]
    match=re.fullmatch("ANCHOR_WINDOW "+r"((?:[0-9a-f]{16} ){10}[0-9a-f]{16})",events[0]) if len(events)==1 else None
    good=(code==0 and not (d/"stderr.log").stat().st_size and match and
          any("Difftest enabled" in line for line in lines) and
          sum(f"HIT GOOD TRAP at pc = 0x{names['session_trap']:x}" in line for line in lines)==1)
    if match:
        m,pos,bcy,bi,fcy,fi,flags,win,bits,rows,compared=(int(t,16) for t in match[1].split())
        good=bool(good and (m,pos)==(mode,0) and bcy>0 and fcy>0 and
                  (bi,fi,flags,win,bits,rows,compared)==(ref["bind"],ref["forward"][0],ref["flags"][0],ref["winner"][0],
                  ref["score_bits"][0],ref["scored_rows"][0],ref["compared_stream"]))
        info.update(bind_cycles=bcy,forward_cycles=fcy,bind_plus_forward_cycles=bcy+fcy,bind_instret=bi,forward_instret=fi,
                    flags=flags,winner=win,score_bits=bits,scored_rows=rows,checked_oracle_bytes=compared)
    info.update(status="PASS" if good else "FAIL",exit_code=code,stdout_sha256=sha(raw),markers=events,finished_unix=time.time())
    tmp=d/"result.tmp";tmp.write_text(json.dumps(info,indent=2)+"\n");tmp.replace(d/"result.json")
    print(json.dumps(info))
    return 0 if good else 1


if __name__=="__main__":raise SystemExit(main())
