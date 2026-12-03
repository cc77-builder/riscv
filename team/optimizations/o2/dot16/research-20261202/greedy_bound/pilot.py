"""Measure full argmax against exact three-group bounds on a real classifier slice."""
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
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.certificate import activation,bounds,exact_groups,unpack_model
from greedy_bound.kernel import pruning_kernel
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import FROZEN
from small_layout.pilot import LINKER,run
from study_forward import class_kernel


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--rows",type=int,default=96)
    ap.add_argument("--first",type=int,default=0)
    ap.add_argument("--position",type=int,choices=range(3),default=0)
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args()
    if a.rows<8 or a.rows%8 or a.first%8 or a.first<0 or a.first+a.rows>32000:
        ap.error("choose complete eight-row tiles")
    root,out=a.root.resolve(),a.out.resolve();out.mkdir()
    os.sched_setaffinity(0,{a.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for name in ("f149","boot.bin","reference.so"):
        if sha256((root/"inputs"/name).read_bytes()).hexdigest()!=HASHES[name]:raise ValueError(name)
    fx=root/"seed/build-01/fixture";name=f"host-state-p{a.position}.bin"
    raw=(fx/"weights.bin").read_bytes();state=(fx/name).read_bytes()
    if sha256(raw).hexdigest()!=FROZEN["weights.bin"][1] or sha256(state).hexdigest()!=FROZEN[name][1]:
        raise ValueError("Wrong model or reached state")
    w,s=unpack_model(raw);x,xs=activation(state)
    norms,full=bounds(w,s)
    begin,end=a.first,a.first+a.rows
    w,s=w[begin:end],s[begin:end]
    logits=np.frombuffer(state,"<f4",32000,24480)[begin:end]
    if not np.array_equal(exact_groups(w,s,x,xs)[:,-1].view("<u4"),logits.view("<u4")):
        raise ValueError("Classifier logits disagree with original forward")
    pick=int(np.argmax(logits));score=int(logits.view("<u4")[pick])
    blobs=dict(weights=w.reshape(-1,8,9,32).transpose(0,2,1,3).tobytes(),
               input_scales=s.reshape(-1,8,9).transpose(0,2,1).tobytes(),activation=x.tobytes(),
               activation_scales=xs.tobytes(),tile_norms=norms[begin//8:end//8].tobytes(),
               full_norm=full.tobytes(),expected=struct.pack("<II",pick,score))
    defs='.section .rodata,"a"\n'
    for n,b in blobs.items():
        (out/(n+".bin")).write_bytes(b)
        defs+=f'.balign 64\n.global {n}\n{n}:\n.incbin "{n}.bin"\n'
    (out/"model.S").write_text(defs)
    packed=(HERE.parent.parent/"whole2/packed-ws/packed.S").read_text()
    name="q288_dot16_whole8_narrow_packed_ws"
    baseline=class_kernel(packed,name,"packed_kernel",a.rows//8)
    pruned=pruning_kernel(class_kernel(packed,name,"pruned_kernel",a.rows//8))
    (out/"kernels.S").write_text(".option norvc\n.option norelax\n.text\n"+baseline+pruned)
    (out/"pilot.ld").write_text(LINKER)
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-fno-builtin",
                    "-ffreestanding","-ffp-contract=off","-fno-fast-math","-fno-tree-vectorize",
                    "-fno-stack-protector","-nostdlib","-static","-no-pie",f"-DROWS={a.rows}",
                    "-Wl,--build-id=none,--no-relax,-T,pilot.ld",HERE/"entry.S",HERE/"greedy.c",
                    "model.S","kernels.S","-o","pilot.elf"],cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    table=symbols(out/"pilot.elf");image=(out/"pilot.bin").read_bytes()
    methods={nm:run(root,out/nm,image,table,m,b"") for m,nm in enumerate(("full","bounded"))}
    bad=run(root,out/"corrupt_gold",image,table,1,b"",negative=True)
    for nm,row in methods.items():
        trace=(out/nm/"trace.log").read_text()
        sk,=re.findall(rf"(?m)^\[\d+\] commit pc 0*{table['observed_skipped']:x} inst [\da-f]+ wen 1 dst 0*5 data ([\da-f]+)",trace)
        row["skipped_tiles"]=int(sk,16)
    if methods["full"]["fcsr"]!=methods["bounded"]["fcsr"]:raise ValueError("FP flags differ")
    result=dict(first=a.first,rows=a.rows,position=a.position,winner=a.first+pick,score_bits=hex(score),
                norm_metadata_bytes=a.rows//8*4+4,trials=methods,negative=bad)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))


if __name__=="__main__":main()
