"""Attribute differences between three classifier routes to retired calls, outputs and slot stores."""
import argparse
import json
from pathlib import Path
import re
import struct
import subprocess

from audit_kernel_paths import BASE, SLOTS, build_observer, kernel_layout, sha
from layer_run import CLASSIFIERS, classifier_logits
from reference_forward import symbols
from restore_nq import HASHES


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("adapter","headers","build","reference","out"):
        p.add_argument(n,type=Path)
    p.add_argument("qualifications",nargs=3,type=Path)
    args=p.parse_args()
    build=args.build.resolve()
    dest=args.out.resolve()
    elf=build/"first-forward-w2np.elf"
    info=json.loads((build/"build-result.json").read_text())
    logits=classifier_logits(build,info)
    assert info["elf"]==sha(elf) and sha(args.reference)==HASHES["reference.so"]
    names=symbols(elf)
    listing=subprocess.check_output(["riscv64-linux-gnu-objdump","-d","--disassemble=team_forward_main",elf],text=True)
    calls=re.findall(r"^\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+jalr\s+[^\n]*<research_class_only>$",listing,re.M)
    if len(calls)!=1: raise ValueError("Expected one 4-byte classifier call instruction")
    dest.mkdir(parents=True,exist_ok=False)
    runner=build_observer(args.adapter,args.headers,dict(first_forward_call_begin=names["research_class_only"],
                          first_forward_call_end=int(calls[0],16)+4),dest,stack=True)
    kernels=("q288_dot16_whole8_narrow","q288_classifier_last32","q288_classifier_contiguous")
    routes={"class_panel":(112,0,0),"class_tail":(111,1,0),"class_stream":(0,0,1)}
    ops=("vse32.v","vs1r.v","vlse32.v")
    sizes,insns=kernel_layout(elf,ops)
    cases={}
    for qual in args.qualifications:
        qual=qual.resolve()
        v=json.loads((qual/"validation.json").read_text())
        mode=v["method"]
        assert mode in CLASSIFIERS and mode not in cases and v["status"]=="PASS" and not v["negative"]
        assert v["reference_guest"]==sha(qual/"stimulus.bin")
        out=dest/mode
        out.mkdir()
        command=[str(runner),str(args.reference.resolve()),str(qual/"stimulus.bin"),str(out),"builtin",
                 "50000000","300",str(qual/"dump-plan.txt"),"1"]
        with (out/"stdout.log").open("wb") as log:
            subprocess.run(command,cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)
        run=json.loads((out/"reference-result.json").read_text())
        assert run["reason"]=="good_trap" and run["halt_pc"]==names["full_success_trap"]
        assert (out/"report.bin").read_bytes()==(qual/"report.bin").read_bytes()
        guards=(out/"guarded-logits.bin").read_bytes()
        assert guards==(qual/"guarded-logits.bin").read_bytes() and guards[16:-16]==logits
        rows=struct.unpack(f"<{SLOTS}I",(out/"forward-pc.bin").read_bytes())
        def hits(pc): return rows[(pc-BASE)//2]
        counts={s:hits(names[s]) for s in kernels}
        assert tuple(counts.values())==routes[mode] and hits(names["matmul"])==0
        totals={op:sum(hits(pc) for pc,mnemonic in insns if mnemonic==op and
                       any(names[s]<=pc<names[s]+sizes[s] for s in kernels)) for op in ops}
        groups=(4032 if mode=="class_panel" else 4000)
        assert totals=={"vse32.v":groups,"vs1r.v":8*sum(counts.values()),"vlse32.v":9*groups}
        initial,lowest,restored,at_pc=struct.unpack("<4Q",(out/"stack-window.bin").read_bytes())
        assert 0x80000000<lowest<initial==restored<=0x88000000 and not ((lowest|initial)&15) and hits(at_pc)>0
        cases[mode]=dict(calls=counts,vector_memory=totals,classifier_retired=sum(rows),
                         measured_window_instret=v["report"][5],flags=v["report"][3],
                         stack_bytes=initial-lowest,entry_sp=hex(initial),lowest_sp=hex(lowest),
                         restored_sp=hex(restored),minimum_reached_at=hex(at_pc),
                         stimulus_sha256=v["reference_guest"],histogram_sha256=sha(out/"forward-pc.bin"))
    assert cases.keys()==routes.keys()
    result=dict(elf_sha256=sha(elf),reference_sha256=sha(args.reference),observer_sha256=sha(runner),cases=cases)
    (dest/"classifier-paths.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(cases))


if __name__=="__main__":main()
