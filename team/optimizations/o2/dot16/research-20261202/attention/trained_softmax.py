"""Measure the last attention head reached by the trained TinyStories GS32 model."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import struct
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from attention.softmax_pilot import measure
from greedy_bound.trained_screen import CHECKPOINT_SHA,SOURCE,convert
from restore_nq import HASHES
from reuse_oracle import compile_upstream


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("git_dir","root","checkpoint","out"):ap.add_argument(n,type=Path)
    ap.add_argument("--length",type=int,choices=range(1,257),metavar="1..256",required=True)
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args();r=a.root.resolve();out=a.out.resolve();n=a.length
    os.sched_setaffinity(0,{a.cpu});resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for name in ("f149","boot.bin","reference.so"):
        if sha256((r/"inputs"/name).read_bytes()).hexdigest()!=HASHES[name]:raise ValueError(name)
    with tempfile.TemporaryDirectory(dir=r) as tmp:
        tmp=Path(tmp);path=tmp/"gs32.bin";weights=convert(a.checkpoint,path)
        exe,pins=compile_upstream(a.git_dir,tmp,HERE/"trained_head.c")
        data=subprocess.check_output([exe,path,str(n)])
    if len(data)!=3691424+8*n:raise ValueError("Invalid captured head")
    tokens=struct.unpack_from(f"<{n}I",data)
    state=data[4*n:-4*n]
    scores=data[-4*n:]
    gold=state[24480-1024:24480-1024+4*n]
    result=measure(r,out,scores,gold,sha256(state).hexdigest())
    result.update(source=SOURCE,fp32_sha256=CHECKPOINT_SHA,gs32_sha256=sha256(weights).hexdigest(),
                  tokens=tokens,upstream_sources=pins,layer=5,head=5)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":main()
