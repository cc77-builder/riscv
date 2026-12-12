"""Link a bare-metal example from an extracted kit and a qualified model."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def pin(p,h):
    with p.open("rb") as f:
        m=hashlib.sha256()
        while chunk:=f.read(1<<18):
            m.update(chunk)
    if m.hexdigest()!=h:
        raise ValueError("Unexpected input: "+str(p))
    return p


def build(home,variant,model,klib,out):
    if variant not in ("dot8","dot16"):
        raise ValueError("Select exactly one library")
    info=json.loads((home/"manifest.json").read_text())
    for name,h in info["files"].items():
        pin(home/name,h)
    pin(klib,info["klib"])
    pin(model,info["model"])
    if any(c in str(model) for c in ('\n','\r','"','\\')):
        raise ValueError("Use an ordinary Linux path to the model")
    out.mkdir()
    source=out/"model.S"
    source.write_text('.section .rodata,"a"\n.balign 64\n.global compact_model,compact_end\n'
                      'compact_model:\n.incbin "'+str(model)+'"\ncompact_end:\n'
                      '.section .note.GNU-stack,"",@progbits\n')
    flags=["riscv64-linux-gnu-gcc","-march=rv64gcv","-mcmodel=medany","-mabi=lp64d","-O2","-ffp-contract=off",
           "-ffreestanding","-fno-builtin","-fno-stack-protector","-nostdlib","-static","-no-pie"]
    # Named objects keep the unstripped ELF reproducible, including STT_FILE.
    objects=[]
    for src in (home/"entry.S",home/"model_demo.c",source):
        obj=out/(src.stem+".o")
        subprocess.run([*flags,"-I"+str(home/"include"),"-c",src,"-o",obj],check=True)
        objects.append(obj)
    cmd=[*flags,"-Wl,--gc-sections,--build-id=none,--no-relax,-T,"+str(home/"probe.ld"),
         *objects,home/variant/"libvdot.a",klib,"-lm","-lgcc","-o",out/"demo.elf"]
    subprocess.run(cmd,check=True)
    subprocess.run(["riscv64-linux-gnu-objcopy","-O","binary",out/"demo.elf",out/"demo.bin"],check=True)
    print(variant,out/"demo.bin")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("variant",choices=("dot8","dot16"))
    ap.add_argument("model",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--klib",type=Path)
    a=ap.parse_args()
    klib=a.klib or Path(os.environ["AM_HOME"],"libs/klib/build/klib-riscv64-xs.a")
    build(Path(__file__).resolve().parent,a.variant,a.model.resolve(),klib.resolve(),a.out.resolve())
