"""Measure ordered QK scores or weighted values of the last head at a reached position."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import struct
import subprocess
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from small_layout.pilot import LINKER,run
from reference_forward import symbols
from restore_nq import HASHES


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("oracle",type=Path,help="reuse_oracle.py result.json")
    ap.add_argument("out",type=Path)
    ap.add_argument("--cpu",type=int,required=True)
    ap.add_argument("--position",type=int,help="select a saved state or one of the three frozen positions")
    ap.add_argument("--scores",action="store_true",help="measure ordered QK scores instead of weighted values")
    a=ap.parse_args()
    root,out=a.root.resolve(),a.out.resolve()
    os.sched_setaffinity(0,{a.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for name in ("f149","boot.bin","reference.so"):
        if sha256((root/"inputs"/name).read_bytes()).hexdigest()!=HASHES[name]:raise ValueError(name)
    oracle=json.loads(a.oracle.read_text())
    rows=oracle["positions"]
    pos=len(rows)-1 if a.position is None else a.position
    if not 0<=pos<len(rows)<=256 or rows[pos]["position"]!=pos:
        raise ValueError("Requested position is outside the recorded sequence")
    name=f"host-state-p{pos}.bin"
    path=a.oracle.parent/name
    if not path.is_file() and pos<3:
        path=root/"seed/build-01/fixture"/name
    state=path.read_bytes()
    count=pos+1
    if (oracle["status"]!="PASS" or len(state)!=3691424 or
            sha256(state).hexdigest()!=rows[pos]["sha256"]):
        raise ValueError("Unqualified model state")
    start=152480+(6+5)*256*288*4
    values=state[start:start+count*288*4]
    att=np.frombuffer(state,dtype="<f4",offset=24480-6*256*4+5*256*4,count=count)
    v=np.frombuffer(values,dtype="<f4").reshape(count,288)[:,240:288]
    expected=np.zeros(48,dtype="<f4")
    for t in range(count):
        expected=np.add(expected,np.multiply(att[t],v[t],dtype="<f4"),dtype="<f4")
    denominator = np.sqrt(np.float32(48))
    if a.scores:
        start=152480+5*256*288*4
        values=state[start:start+count*288*4]
        v=np.frombuffer(values,dtype="<f4").reshape(count,288)[:,240:288]
        att=np.frombuffer(state,dtype="<f4",offset=14880+240*4,count=48)
        expected=np.zeros(count,dtype="<f4")
        for i in range(48):
            expected=np.add(expected,np.multiply(att[i],v[:,i],dtype="<f4"),dtype="<f4")
        expected=np.divide(expected,denominator,dtype="<f4")
    out.mkdir()
    src='.section .rodata,"a"\n'
    for name,data in (("values",values),("attention",att.tobytes()),("expected",expected.tobytes())):
        (out/(name+".bin")).write_bytes(data)
        src+=f'.balign 64\n.global {name}\n{name}:\n.incbin "{name}.bin"\n'
    (out/"model.S").write_text(src)
    (out/"pilot.ld").write_text(LINKER)
    qualified=json.loads((root/"direct-layout-full-01/input-hashes.json").read_text())
    path,=[p for p in qualified if p.endswith("/klib-riscv64-xs.a")]
    klib=Path(path)
    if sha256(klib.read_bytes()).hexdigest()!=qualified[path]:raise ValueError("Benchmark klib differs")
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2",
                    "-ffreestanding","-fno-builtin","-ffp-contract=off","-fno-fast-math","-fno-tree-vectorize",
                    "-fno-tree-slp-vectorize","-fno-stack-protector","-nostdlib","-static","-no-pie",
                    "-Wl,--gc-sections,--build-id=none,--no-relax,-T,pilot.ld",f"-DCOUNT={count}",f"-DOUTPUTS={len(expected)}",
                    f"-DDENOM={struct.unpack('<I',denominator.tobytes())[0]}",*(["-DSCORES"] if a.scores else []),
                    HERE/"entry.S",HERE/("scores.S" if a.scores else "values.S"),HERE/"scalar.c","model.S",klib,"-o","pilot.elf"],cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    names=symbols(out/"pilot.elf");img=(out/"pilot.bin").read_bytes()
    trials={name:run(root,out/name,img,names,mode,b"") for mode,name in enumerate(("scalar","rvv"))}
    bad=run(root,out/"corrupt_gold",img,names,1,b"",negative=True)
    if trials["scalar"]["fcsr"]!=trials["rvv"]["fcsr"]:raise ValueError("FP flags differ")
    result=dict(context=count,scope="scores" if a.scores else "values",layer=5,head=5,dim=48,cache_stride=288,trials=trials,negative=bad,
                state_sha256=sha256(state).hexdigest(),gold_sha256=sha256(expected.tobytes()).hexdigest())
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))


if __name__=="__main__":
    main()
