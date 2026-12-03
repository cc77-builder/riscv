"""Measure an exact top-1 scan on a systematic sample of sorted trained classifier rows."""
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
import tempfile
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.anchor_tiles import build_bounds,scan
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
    a=ap.parse_args();out=a.out.resolve();out.mkdir();root=a.root.resolve()
    os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_FSIZE,(80<<20,80<<20))
    for key in ("boot.bin","f149","reference.so"):
        if sha256((root/"inputs"/key).read_bytes()).hexdigest()!=HASHES[key]:raise ValueError(key)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);model=tmp/"gs32.bin";raw=convert(a.checkpoint,model)
        exe,_=compile_upstream(a.git_dir,tmp,HERE/"trained_trace.c")
        trace=subprocess.check_output([exe,model])
    q,s=unpack_model(raw);idx,dist,largest=build_bounds(q,s)
    if not np.all((s==0)|((s>=2**-30)&(s<=2**10))):raise ValueError("Scale envelope")
    ordered=np.argsort(-dist,kind="stable")
    ids=ordered[np.linspace(0,len(q)-1,a.rows,dtype=int)]
    if ids[-1]!=idx or len(np.unique(ids))!=a.rows:raise ValueError("Sample lacks real anchor")
    record=trace[a.position*128332:(a.position+1)*128332]
    x=np.frombuffer(record,"i1",288,8).reshape(9,32);xs=np.frombuffer(record,"<f4",9,296)
    logits=np.frombuffer(record,"<f4",32000,332)[ids]
    length=float(np.linalg.norm(x*xs.astype("f8")[:,None]))
    result=scan(logits,a.rows-1,length,largest,dist[ids],8)
    win=int(ids[np.flatnonzero(logits==logits.max())].min());scored=a.rows-result["rows_skipped"]
    radii=dist[ids].reshape(-1,8).max(axis=1)
    blobs=dict(activation=x.tobytes(),activation_scales=xs.tobytes(),original_ids=ids.astype("<u2").tobytes(),
               largest=struct.pack("<f",largest),radii=radii.tobytes(),
               weights=q[ids].reshape(-1,8,9,32).transpose(0,2,1,3).tobytes(),
               input_scales=s[ids].reshape(-1,8,9).transpose(0,2,1).tobytes(),
               expected=struct.pack("<4I",win,int(logits.max().view("<u4")),a.rows,scored))
    modelasm='.section .rodata,"a"\n'
    for name,data in blobs.items():
        (out/(name+".bin")).write_bytes(data)
        modelasm+=f'.balign 64\n.global {name}\n{name}:\n.incbin "{name}.bin"\n'
    (out/"model.S").write_text(modelasm);(out/"pilot.ld").write_text(LINKER)
    packed=(HERE.parent.parent/"whole2/packed-ws/packed.S").read_text();entry="q288_dot16_whole8_narrow_packed_ws"
    kernels=".option norvc\n.option norelax\n.text\n"+class_kernel(packed,entry,"dense_sample",a.rows//8)+class_kernel(packed,entry,"one_tile",1)
    (out/"kernels.S").write_text(kernels)
    prefix="riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-fno-builtin","-ffreestanding",
                    "-ffp-contract=off","-fno-fast-math","-fno-tree-vectorize","-fno-stack-protector","-nostdlib","-static","-no-pie",
                    "-Wl,--build-id=none,--no-relax,-T,pilot.ld",f"-DROWS={a.rows}",HERE.parent/"prefix_cache/entry.S",
                    HERE/"anchor_pilot.c","kernels.S","model.S","-o","pilot.elf"],cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    names=symbols(out/"pilot.elf");image=(out/"pilot.bin").read_bytes()
    trials={n:run(root,out/n,image,names,i,b"") for i,n in enumerate(("dense","anchor"))}
    bad=run(root,out/"corrupt_expected",image,names,1,b"",negative=True)
    if trials["dense"]["fcsr"]!=trials["anchor"]["fcsr"]:raise ValueError("FP flags changed")
    result=dict(source_model=CHECKPOINT_SHA,scope="systematic subsample of sorted rows; includes anchor and all query setup",
                pos=a.position,rows=a.rows,scored_rows=scored,anchor=int(idx),winner=win,sample_ids=ids.tolist(),
                expected=blobs["expected"].hex(),trials=trials,negative=bad)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({k:result[k] for k in ("pos","rows","scored_rows","winner","trials")}),flush=True)


if __name__=="__main__":main()
