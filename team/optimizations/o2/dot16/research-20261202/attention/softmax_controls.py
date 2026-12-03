"""Compare the exact RISC-V scalar and RVV outputs, flags and rounding modes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from reference_forward import symbols
from restore_nq import HASHES
from attention.softmax_pilot import scalar_inputs
from small_layout.pilot import LINKER


def fixtures():
    rng=np.random.default_rng(45231)
    cases=[]
    for n in (1,2,3,7,8,9,12,15,16,17,31,32,33,63,64,65,127,128,129,255,256):
        for lo,hi in ((-32,32),(-1.e-6,1.e-6)):
            cases.append((rng.uniform(lo,hi,n).astype("<f4").view("<u4"),0))
    # Straddle exp2 range-reduction boundaries. Each chunk has an exact zero max.
    boundaries=np.array([-np.log(2)*(i+0.5)/32 for i in range(255)],dtype="<f4")
    for toward in (np.float32(-np.inf),np.float32(np.inf)):
        cases.append((np.r_[np.float32(0),np.nextafter(boundaries,toward)].view("<u4"),0))
    for values in ([0,0x80000000,1,0x80000001,0x007fffff,0x00800000],
                   [0x7fc12345,0,0x3f800000,0x7f800001],[0xff800000,0x7f800000],
                   [0xff800000,0xff800000],[0,0xc2f00000,0x42800000],[0x42000001,0x42000000]):
        cases.append((np.array(values,dtype="<u4"),0))
    for rounding in (1,2,3,4):
        cases.append((rng.uniform(-3,3,17).astype("<f4").view("<u4"),rounding))
    return cases


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path);ap.add_argument("out",type=Path)
    a=ap.parse_args();r=a.root.resolve();out=a.out.resolve();out.mkdir()
    cases=fixtures()
    blobs=dict(lengths=np.array([len(v) for v,_ in cases],dtype="<u4").tobytes(),
               rounds=np.array([m for _,m in cases],dtype="<u4").tobytes(),
               fixture=b"".join(v.tobytes() for v,_ in cases),ncases=struct.pack("<I",len(cases)))
    lines=['.section .rodata,"a"']
    for name,data in blobs.items():
        (out/(name+".bin")).write_bytes(data)
        lines.extend([".balign 64",".global "+name,name+":",f'.incbin "{name}.bin"'])
    (out/"fixture.S").write_text("\n".join(lines)+"\n")
    (out/"pilot.ld").write_text(LINKER)
    obj,libm=scalar_inputs(r)
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-ffreestanding",
                    "-fno-stack-protector","-fno-builtin","-nostdlib","-static","-no-pie",
                    "-Wl,--gc-sections,--build-id=none,--no-relax,-T,pilot.ld",
                    HERE/"softmax_control.S",HERE/"softmax_control.c",HERE/"softmax.S","fixture.S",obj,libm,"-lgcc","-o","pilot.elf"],
                   cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    names=symbols(out/"pilot.elf");image=(out/"pilot.bin").read_bytes()
    if sha256((r/"inputs/reference.so").read_bytes()).hexdigest()!=HASHES["reference.so"]:raise ValueError("Reference identity")
    traces={}
    for negative in (False,True):
        d=out/("negative" if negative else "positive");d.mkdir()
        guest=bytearray(image);off=names["control_inject"]-names["_start"]
        if struct.unpack_from("<I",guest,off)[0]!=0x53540000:raise ValueError("Unexpected injection control")
        struct.pack_into("<I",guest,off,0x53540000+negative)
        (d/"image.bin").write_bytes(guest)
        plan=d/"dump-plan.txt";plan.write_text(f"control.bin {names['control_result']:x} 20\n")
        cmd=[r/"reference-tools/reference-runner",r/"inputs/reference.so",d/"image.bin",d,"builtin","4000000","60",plan,"1"]
        with (d/"run.log").open("wb") as log:proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=70)
        report=struct.unpack("<5I",(d/"control.bin").read_bytes())
        run=json.loads((d/"reference-result.json").read_bytes())
        if (run["reason"]!=("bad_trap" if negative else "good_trap") or run["halt_pc"]!=names["control_trap"] or
                report[0]!=len(cases)-int(negative) or report[3]!=report[4] or
                report[2]!=(len(cases[-1][0]) if negative else 0) or (not negative and proc.returncode)):
            raise ValueError(f"Scalar/vector mismatch {report}, {run}")
        traces[d.name]=dict(report=report,reference=run,image=sha256(guest).hexdigest())
    result=dict(cases=len(cases),values=sum(len(v) for v,_ in cases),fixture=sha256(blobs["fixture"]).hexdigest(),
                reference_sha256=HASHES["reference.so"],trials=traces)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))


if __name__=="__main__":main()
