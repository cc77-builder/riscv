"""Verify all classifier scores on real rows whose quantized coordinates match a shared template."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import resource
import struct
import subprocess
import sys
import tempfile
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.certificate import unpack_model
from greedy_bound.trained_screen import CHECKPOINT_SHA,convert
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import compile_upstream
from small_layout.pilot import LINKER,run
from study_forward import class_kernel


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("git_dir","root","checkpoint","out"):ap.add_argument(key,type=Path)
    ap.add_argument("--rows",type=int,choices=(96,288),default=96)
    ap.add_argument("--position",type=int,choices=range(8),default=0)
    ap.add_argument("--cpu",type=int,required=True)
    ap.add_argument("--preloaded",action="store_true",help="compare preloaded factors and indexed vector stores")
    a=ap.parse_args();out=a.out.resolve();out.mkdir();root=a.root.resolve()
    os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_FSIZE,(80<<20,80<<20))
    for key in ("boot.bin","f149","reference.so"):
        if sha256((root/"inputs"/key).read_bytes()).hexdigest()!=HASHES[key]:raise ValueError(key)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);model=tmp/"gs32.bin";raw=convert(a.checkpoint,model)
        exe,_=compile_upstream(a.git_dir,tmp,HERE.parent/"greedy_bound/trained_trace.c")
        trace=subprocess.check_output([exe,model])
    q,s=unpack_model(raw)
    ids=np.linspace(0,31999,a.rows,dtype=int)
    subset=q[ids]
    patterns=Counter(row.tobytes() for row in subset)
    pattern,frequency=patterns.most_common(1)[0]
    matches=np.flatnonzero(np.all(subset==np.frombuffer(pattern,"i1").reshape(9,32),axis=(1,2)))
    count=len(matches)//8*8
    if count<8 or count==a.rows:raise ValueError("Sample lacks both useful shared groups and dense controls")
    common=matches[:count];dense=np.flatnonzero(~np.isin(np.arange(a.rows),common))
    positions=np.concatenate((dense,common))
    record=trace[a.position*128332:(a.position+1)*128332]
    x=np.frombuffer(record,"i1",288,8).reshape(9,32);xs=np.frombuffer(record,"<f4",9,296)
    gold=np.frombuffer(record,"<f4",32000,332)[ids]
    def packed(physical):
        qpart=q[physical].reshape(-1,8,9,32).transpose(0,2,1,3).tobytes()
        spart=s[physical].reshape(-1,8,9).transpose(0,2,1).tobytes()
        return qpart,spart
    ordered_w,ordered_s=packed(ids[positions]);orig_w,orig_s=packed(ids)
    blobs=dict(template_row=pattern,weights=ordered_w,input_scales=ordered_s,original_weights=orig_w,original_scales=orig_s,
               activation=x.tobytes(),activation_scales=xs.tobytes(),positions=positions.astype("<u2").tobytes(),expected=gold.tobytes())
    asm='.section .rodata,"a"\n'
    for key,blob in blobs.items():
        (out/(key+".bin")).write_bytes(blob)
        asm+=f'.balign 64\n.global {key}\n{key}:\n.incbin "{key}.bin"\n'
    (out/"model.S").write_text(asm);(out/"pilot.ld").write_text(LINKER)
    packed_source=(HERE.parent.parent/"whole2/packed-ws/packed.S").read_text();entry="q288_dot16_whole8_narrow_packed_ws"
    (out/"kernels.S").write_text(".option norvc\n.option norelax\n.text\n"+class_kernel(packed_source,entry,"dense_all",a.rows//8)+
                                 class_kernel(packed_source,entry,"dense_only",len(dense)//8))
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-fno-builtin","-ffreestanding",
                    "-ffp-contract=off","-fno-fast-math","-fno-tree-vectorize","-fno-stack-protector","-nostdlib","-static","-no-pie",
                    "-Wl,--build-id=none,--no-relax,-T,pilot.ld",f"-DROWS={a.rows}",f"-DDENSE_ROWS={len(dense)}",
                    *(["-DPRELOADED",HERE/"shared_preload.S"] if a.preloaded else []),
                    HERE.parent/"prefix_cache/entry.S",HERE/"shared_rows.c",HERE/"shared_rows.S","kernels.S","model.S","-o","pilot.elf"],
                    cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    names=symbols(out/"pilot.elf");image=(out/"pilot.bin").read_bytes()
    modes=(("ordinary",2),("dense_reordered",0),("shared",1))
    if a.preloaded:modes=(("ordinary",2),("shared",1),("preloaded_scatter",3))
    trials={n:run(root,out/n,image,names,i,b"") for n,i in modes}
    bad=run(root,out/"corrupt_expected",image,names,modes[-1][1],b"",negative=True)
    if len({v["fcsr"] for v in trials.values()})!=1:raise ValueError("FP flags changed")
    record=dict(source_model=CHECKPOINT_SHA,pos=a.position,rows=a.rows,sample_ids=ids.tolist(),same_q=count,
                same_q_found=frequency,dense_rows=len(dense),independent_scale_vectors=len({s[j].tobytes() for j in ids[common]}),
                expected_sha256=sha256(gold.tobytes()).hexdigest(),trials=trials,negative=bad)
    (out/"result.json").write_text(json.dumps(record,indent=2)+"\n")
    print(a.rows,count,[(k,v["cycles"]) for k,v in trials.items()])


if __name__=="__main__":main()
