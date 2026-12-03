"""Measure an exact two-token KV entry on the signed f149 core."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import FROZEN
from small_layout.pilot import LINKER, run


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args()
    root,out=a.root.resolve(),a.out.resolve()
    os.sched_setaffinity(0,{a.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for n in ("f149","boot.bin","reference.so"):
        if sha256((root/"inputs"/n).read_bytes()).hexdigest()!=HASHES[n]:raise ValueError(n)
    state=(root/"seed/build-01/fixture/host-state-p1.bin").read_bytes()
    if sha256(state).hexdigest()!=FROZEN["host-state-p1.bin"][1]:raise ValueError("wrong KV source")
    out.mkdir()
    start,stride,live=152480,256*288*4,2*288*4
    parts=[state[start+i*stride:start+i*stride+live] for i in range(12)]
    payload=b"".join(data for pair in zip(parts[:6],parts[6:]) for data in pair)
    (out/"prefix.bin").write_bytes(payload)
    asm='.section .rodata,"a"\n.global model_id\nmodel_id: .byte 1\n'
    for j,name in enumerate(("source_key","source_value")):
        asm+=f'.balign 64\n.global {name}\n{name}:\n'
        for l in range(6):
            asm+=f'.incbin "prefix.bin",{(2*l+j)*live},{live}\n.zero {stride-live}\n'
    asm+='.balign 64\n.global expected\nexpected:\n.incbin "prefix.bin"\n'
    asm+='.balign 64\n.global stored\nstored:\n.quad model_id\n.word 2,0x4b565031,1,7\n.incbin "prefix.bin"\n'
    (out/"fixture.S").write_text(asm)
    (out/"pilot.ld").write_text(LINKER)
    pins=json.loads((root/"direct-layout-full-01/input-hashes.json").read_text())
    klib,=[Path(p) for p in pins if p.endswith("/klib-riscv64-xs.a")]
    if sha256(klib.read_bytes()).hexdigest()!=pins[str(klib)]:raise ValueError("klib mismatch")
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-fno-builtin",
                    "-ffreestanding","-fno-stack-protector","-nostdlib","-static","-no-pie",
                    "-Wl,--gc-sections,--build-id=none,--no-relax,-T,pilot.ld",
                    HERE/"entry.S",HERE/"native.c","fixture.S",klib,"-o","pilot.elf"],cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    names=symbols(out/"pilot.elf");image=(out/"pilot.bin").read_bytes()
    rows={name:run(root,out/name,image,names,mode,b"") for mode,name in enumerate(("capture","restore"))}
    bad=run(root,out/"corrupt_gold",image,names,1,b"",negative=True)
    data=dict(prefix=[1,7],entry_bytes=16+8+len(payload),state_sha256=sha256(state).hexdigest(),
              payload_sha256=sha256(payload).hexdigest(),trials=rows,negative=bad)
    (out/"result.json").write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps(data))


if __name__=="__main__":main()
