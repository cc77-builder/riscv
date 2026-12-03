"""Time a single exact-winner certificate for the full vocabulary on f149."""
import argparse
from hashlib import sha256
import json
import os
os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import resource
import struct
import subprocess
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.certificate import activation,bounds,unpack_model
from greedy_bound.projection import real_weights,row_bounds
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import FROZEN
from small_layout.pilot import LINKER,run


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args()
    root,out=a.root.resolve(),a.out.resolve();out.mkdir()
    os.sched_setaffinity(0,{a.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for key in ("f149","boot.bin","reference.so"):
        if sha256((root/"inputs"/key).read_bytes()).hexdigest()!=HASHES[key]:raise ValueError(key)
    fx=root/"seed/build-01/fixture";raw=(fx/"weights.bin").read_bytes();state=(fx/"host-state-p0.bin").read_bytes()
    if sha256(raw).hexdigest()!=FROZEN["weights.bin"][1] or sha256(state).hexdigest()!=FROZEN["host-state-p0.bin"][1]:
        raise ValueError("Wrong frozen input")
    w,s=unpack_model(raw);x,xs=activation(state)
    _,largest=bounds(w,s);entries=row_bounds(real_weights(w,s),[0,1])
    logits=np.frombuffer(state,"<f4",32000,24480)
    if np.argmax(logits)!=1 or logits[0]>=logits[1]:raise ValueError("Invalid positive and nonwinning seed pair")
    expected=struct.pack("<4I",1,int(logits.view("<u4")[1]),0,int(logits.view("<u4")[0]))
    blobs=dict(weights=w[:8].transpose(1,0,2).tobytes(),input_scales=s[:8].T.tobytes(),activation=x.tobytes(),
               activation_scales=xs.tobytes(),entries=entries.tobytes(),largest=largest.tobytes(),expected=expected)
    asm='.section .rodata,"a"\n'
    for name,data in blobs.items():
        (out/(name+".bin")).write_bytes(data)
        asm+=f'.balign 64\n.global {name}\n{name}:\n.incbin "{name}.bin"\n'
    (out/"model.S").write_text(asm);(out/"pilot.ld").write_text(LINKER)
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-fno-builtin",
                    "-ffreestanding","-ffp-contract=off","-fno-fast-math","-fno-tree-vectorize","-fno-stack-protector",
                    "-nostdlib","-static","-no-pie","-Wl,--build-id=none,--no-relax,-T,pilot.ld",
                    HERE.parent/"prefix_cache/entry.S",HERE/"seed_pilot.c","model.S","-o","pilot.elf"],cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    names=symbols(out/"pilot.elf");image=(out/"pilot.bin").read_bytes()
    trials={n:run(root,out/n,image,names,i,b"") for i,n in enumerate(("winner","wrong_hint"))}
    bad=run(root,out/"corrupt_expected",image,names,0,b"",negative=True)
    result=dict(model_sha256=FROZEN["weights.bin"][1],winner=1,full_vocabulary=32000,
                entries={i:{"competitor_dot_upper":float(v[0]),"seed_squared_norm_upper":float(v[1])} for i,v in enumerate(entries)},
                trials=trials,negative=bad)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))


if __name__=="__main__":main()
