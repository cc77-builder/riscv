"""Time the actual scalar libm and an ordered RVV softmax on one reached head."""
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
from small_layout.pilot import LINKER,run


def digest(path):return sha256(path.read_bytes()).hexdigest()


def scalar_inputs(root):
    obj=root/"seed/build-01/consumer-core.o"
    libm=Path("/usr/riscv64-linux-gnu/lib/libm.a")
    if digest(obj)!="a621bfc42eb7077dd40e93d7a1b794aaa05a13d52b9a90dbe439fc155e355c61" or digest(libm)!="fab30dd1171318d09d987f7f84a9542e2b0504b27bca4170ddc22454c6b8041b":
        raise ValueError("Unexpected scalar softmax object or RISC-V math library")
    return obj,libm


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","oracle","score_pilot","out"):ap.add_argument(n,type=Path)
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args()
    r=a.root.resolve();out=a.out.resolve()
    os.sched_setaffinity(0,{a.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for n in ("f149","boot.bin","reference.so"):
        if digest(r/"inputs"/n)!=HASHES[n]:raise ValueError(n)
    meta=json.loads((a.score_pilot/"result.json").read_bytes())
    length=meta["context"]
    if (meta["scope"]!="scores" or meta["layer"]!=5 or meta["head"]!=5 or
        meta["trials"]["scalar"]["trap"]!="GOOD" or meta["trials"]["rvv"]["trap"]!="GOOD" or
        digest(a.score_pilot/"expected.bin")!=meta["gold_sha256"]):
        raise ValueError("Unqualified pre-softmax scores")
    scores=(a.score_pilot/"expected.bin").read_bytes()
    row=json.loads(a.oracle.read_bytes())["positions"][length-1]
    state=a.oracle.parent/f"host-state-p{length-1}.bin"
    if length<=3 and not state.is_file():state=r/"seed/build-01/fixture"/state.name
    if row["sha256"]!=digest(state) or meta["state_sha256"]!=row["sha256"]:raise ValueError("Upstream state differs")
    begin=24480-256*4
    gold=state.read_bytes()[begin:begin+length*4]
    if len(scores)!=len(gold) or len(gold)!=length*4:raise ValueError("Score window differs")
    measure(r,out,scores,gold,row["sha256"])


def measure(r,out,scores,gold,state_sha):
    length=len(gold)//4
    if not 1<=length<=256 or len(scores)!=len(gold) or len(gold)!=length*4:raise ValueError("Invalid head")
    out.mkdir()
    (out/"scores.bin").write_bytes(scores);(out/"expected.bin").write_bytes(gold)
    (out/"pilot.ld").write_text(LINKER)
    (out/"model.S").write_text('.section .data,"aw"\n.balign 64\n.global scores\nscores:\n.incbin "scores.bin"\n'
        '.section .rodata,"a"\n.balign 64\n.global expected\nexpected:\n.incbin "expected.bin"\n.section .note.GNU-stack,"",@progbits\n')
    obj,math=scalar_inputs(r)
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-ffreestanding","-fno-builtin",
           "-fno-stack-protector","-nostdlib","-static","-no-pie","-Wl,--gc-sections,--build-id=none,--no-relax,-T,pilot.ld",
           f"-DCOUNT={length}",HERE.parent/"prefix_cache/entry.S",HERE/"softmax.S",HERE/"softmax_probe.c","model.S",obj,math,"-lgcc",
           "-o","pilot.elf"],cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    names=symbols(out/"pilot.elf")
    image=(out/"pilot.bin").read_bytes()
    trials={n:run(r,out/n,image,names,i,b"") for i,n in enumerate(("scalar","ordered_rvv"))}
    bad=run(r,out/"corrupt_score",image,names,1,b"",negative=True)
    if trials["scalar"]["fcsr"]!=trials["ordered_rvv"]["fcsr"]:raise ValueError("Floating flags differ")
    result=dict(context=length,state_sha256=state_sha,scores_sha256=digest(out/"scores.bin"),
                expected_sha256=digest(out/"expected.bin"),libm_sha256=digest(math),object_sha256=digest(obj),trials=trials,negative=bad)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))
    return result


if __name__=="__main__":main()
