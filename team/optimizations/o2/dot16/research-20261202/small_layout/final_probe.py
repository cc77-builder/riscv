"""Link only the delivery archive and exercise its public logits/greedy outputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from reference_forward import symbols
from restore_nq import HASHES


def digest(x):return sha256(x).hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("root","base_build","delivery","qualification","out"):ap.add_argument(key,type=Path)
    ap.add_argument("--native",action="store_true",help="sign the one-position public library images for hardware replay")
    a=ap.parse_args();d=a.out.resolve();d.mkdir();r=a.root.resolve();b=a.delivery.resolve();q=a.qualification.resolve()
    receipt=json.loads((b/"result.json").read_bytes());trials=json.loads((q/"result.json").read_bytes())
    if any(digest((b/p).read_bytes())!=v["sha256"] for p,v in receipt["files"].items()):raise ValueError("Delivery changed")
    expected=(q/"gold.bin").read_bytes()
    if digest(expected)!=trials["gold_sha256"] or digest((r/"inputs/reference.so").read_bytes())!=HASHES["reference.so"]:raise ValueError("Oracle identity")
    (d/"fixture.S").write_text('.section .rodata,"a"\n.balign 64\n.global compact_model,compact_end\ncompact_model:\n'
        +f'.incbin "{b/"model.bin"}"\ncompact_end:\n.section .note.GNU-stack,"",@progbits\n')
    if a.native:
        (d/"expected.bin").write_bytes(expected[:156092])
        with (d/"fixture.S").open("a") as f:f.write('.section .rodata,"a"\n.balign 8\n.global expected_fields\nexpected_fields:\n'
                                                    +f'.incbin "{d/"expected.bin"}"\n')
    frozen=json.loads((a.base_build/"input-hashes.json").read_bytes())
    klib,=[Path(p) for p in frozen if p.endswith("/klib-riscv64-xs.a")]
    am,=[Path(p) for p in frozen if p.endswith("/am-riscv64-xs.a")]
    extra=["-DFINAL_NATIVE",HERE.parent/"greedy_bound/anchor_entry.c"] if a.native else []
    subprocess.run(["riscv64-linux-gnu-gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-ffp-contract=off",
        "-ffreestanding","-fno-builtin","-fno-stack-protector","-nostdlib","-static","-no-pie",
        "-Wl,--gc-sections,--build-id=none,--no-relax,-T,"+str(b/"probe.ld"),"-I"+str(HERE.parent/"session_kv"),
        *extra,HERE.parent/"session_kv/entry.S",HERE/"final_probe.c",d/"fixture.S",b/"libvdot.a",*([am] if a.native else []),klib,"-lm","-lgcc","-o",d/"probe.elf"],check=True)
    subprocess.run(["riscv64-linux-gnu-objcopy","-O","binary",d/"probe.elf",d/"probe.bin"],check=True)
    sy=symbols(d/"probe.elf");base=(d/"probe.bin").read_bytes();results={}
    for mode,name in [(1,"all"),(2,"greedy")]:
        if a.native:name="first_all" if mode==1 else "first_bound"
        dest=d/name;dest.mkdir();image=bytearray(base)
        struct.pack_into("<I",image,sy["anchor_mode" if a.native else "probe_mode"]-sy["_start"],mode)
        with tempfile.NamedTemporaryFile(dir=dest) as f:
            f.write(image);f.flush();plan=dest/"plan"
            plan.write_text(f"report.bin {sy['probe_report']:x} 192\ntrace.bin {sy['probe_trace']:x} {len(expected)}\n")
            with (dest/"run.log").open("wb") as log:
                proc=subprocess.run([r/"reference-tools/reference-runner",r/"inputs/reference.so",f.name,dest,"builtin","55000000","220",plan,"1"],stdout=log,stderr=subprocess.STDOUT,timeout=240)
        run=json.loads((dest/"reference-result.json").read_bytes());rep=struct.unpack("<24Q",(dest/"report.bin").read_bytes())
        obs=(dest/"trace.bin").read_bytes()[:rep[22]];filtered=bytearray();at=0
        for i,used in enumerate((1,) if a.native else (1,1,2,2,3)):
            values=expected[at+14244:at+14244+128000]
            if mode==2:
                best=max(range(32000),key=struct.unpack("<32000f",values).__getitem__)
                if (rep[7+i],rep[12+i])!=(best,struct.unpack_from("<I",values,best*4)[0]):raise ValueError("Greedy choice")
            end=at+14244+128000+6*used*(4+2*288*4)
            filtered.extend(expected[at:at+14244]);filtered.extend(values if mode==1 else b"");filtered.extend(expected[at+14244+128000:end]);at=end
        if (proc.returncode or run["reason"]!="good_trap" or run["halt_pc"]!=sy["session_trap"] or
            rep[0]!=(1 if a.native else 5) or at!=(156092 if a.native else len(expected)) or obs!=filtered):raise ValueError((name,len(obs),len(filtered),run))
        if a.native:
            image_sha256=digest(image);struct.pack_into("<I",image,sy["anchor_uart"]-sy["_start"],1)
            (dest/"native.bin").write_bytes(image)
            results[name]=dict(trap=run["reason"],bind=rep[1],forward=[rep[2]],winner=[rep[7]],score_bits=[rep[12]],flags=[1],
                scored_rows=[rep[17]],compared_stream=156092,image_sha256=image_sha256,native_uart_image_sha256=digest(image))
            continue
        results[name]=dict(positive="PASS",flags=[1]*5,per_forward=rep[2:7],bind=rep[1],compared_bytes=len(obs),
                           winners=rep[7:12] if mode==2 else None,score_bits=rep[12:17] if mode==2 else None,
                           rows=rep[17:22] if mode==2 else None,image_sha256=digest(image),trace_sha256=digest(obs))
    if a.native:shutil.copyfile(d/"probe.elf",d/"session.elf")
    (d/"result.json").write_text(json.dumps(dict(lib=receipt["files"]["libvdot.a"],elf=digest((d/"probe.elf").read_bytes()),
                                gold_sha256=digest(expected),trials=results),indent=2)+"\n")
    print(list(results))


if __name__=="__main__":main()
