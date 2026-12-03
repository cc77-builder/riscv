"""Screen four independently ordered banks in the already compressed trained model."""
import argparse
import json
import os
os.environ["OPENBLAS_NUM_THREADS"]="1"
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.anchor_tiles import build_bounds
from greedy_bound.certificate import unpack_model
from greedy_bound.trained_screen import convert
from reuse_oracle import compile_upstream


def ordered_banks(q,s,banks):
    anchor,dist,largest=build_bounds(q,s)
    parts=[bank[np.argsort(-dist[bank],kind="stable")] for bank in banks]
    radii=[np.maximum.reduceat(dist[bank],np.arange(0,len(bank),288)) if len(bank) else np.empty(0,dtype="<f4") for bank in parts]
    return anchor,largest,parts,radii


def scan_banks(logits,norm,anchor,largest,parts,radii):
    best=anchor;examined=[]
    for bank,table in zip(parts,radii,strict=True):
        n=0
        bound=float(logits[anchor])+norm*table.astype("f8")+(1+norm*largest)*2**-14
        if len(bank) and np.any(np.maximum.reduceat(logits[bank],np.arange(0,len(bank),288))>bound):
            raise ValueError("A bank excluded a true candidate")
        for panel,upper in enumerate(bound):
            if upper<float(logits[best]):break
            ids=bank[288*panel:288*(panel+1)];scores=logits[ids]
            top=float(scores.max());idx=int(ids[scores==top].min());n+=len(ids)
            if top>logits[best] or (top==logits[best] and idx<best):best=idx
        examined.append(n)
    if best!=int(logits.argmax()):raise ValueError("Wrong original-ID decision")
    return dict(winner=best,examined=examined,rows_skipped=len(logits)-sum(examined))


def main():
    from small_layout.shared_model import HEADER,MAGIC
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("git_dir","checkpoint","model","out"):ap.add_argument(key,type=Path)
    a=ap.parse_args();out=a.out.resolve();out.mkdir()
    blob=a.model.read_bytes();magic,*h=HEADER.unpack_from(blob)
    if magic!=MAGIC or h[16]!=len(blob):raise ValueError("Expected tied-row compressed model")
    ids=np.frombuffer(blob,"<u2",32000,h[13]);ends=np.frombuffer(blob,"<u4",h[7],h[15])
    banks=np.split(ids,[h[6],*map(int,ends[:-1])])
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);ckpt=tmp/"gs32.bin";q,s=unpack_model(convert(a.checkpoint,ckpt))
        anchor,largest,parts,radii=ordered_banks(q,s,banks)
        exe,_=compile_upstream(a.git_dir,tmp,HERE.parent/"greedy_bound/trained_trace.c")
        trace=subprocess.check_output([exe,ckpt])
    cases=[]
    for pos in range(8):
        data=trace[pos*128332:(pos+1)*128332]
        x=np.frombuffer(data,"i1",288,8).reshape(9,32);xs=np.frombuffer(data,"<f4",9,296)
        logits=np.frombuffer(data,"<f4",32000,332)
        norm=float(np.linalg.norm(x*xs.astype("f8")[:,None]))
        case=scan_banks(logits,norm,anchor,largest,parts,radii)
        if case["winner"]!=struct.unpack_from("<I",data,4)[0]:raise ValueError("Mismatch with canonical host")
        cases.append(case)
    zero=scan_banks(np.zeros(32000,dtype="<f4"),0.,anchor,largest,parts,radii)
    if zero["rows_skipped"] or zero["winner"]:raise ValueError("Equal-score fallback")
    result=dict(anchor=anchor,bank_sizes=list(map(len,banks)),panel_table_bytes=sum(t.nbytes for t in radii),
                cases=cases,zero_activation=zero)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result["panel_table_bytes"],[v["examined"] for v in cases])


if __name__=="__main__":main()
