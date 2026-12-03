"""Screen whole original vocabulary panels against a representative trained row."""
import argparse
from hashlib import sha256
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
from greedy_bound.certificate import exact_groups,unpack_model
from greedy_bound.projection import real_weights
from greedy_bound.trained_screen import CHECKPOINT_SHA,convert
from reuse_oracle import compile_upstream


def build_bounds(weights,scales):
    matrix=real_weights(weights,scales)
    # The fixed evenly spaced sample uses only immutable model data.
    sample=matrix[::31]
    approx=np.median(sample,axis=0)
    idx=int(np.linalg.norm(sample-approx,axis=1).argmin())*31
    distance=np.linalg.norm(matrix-matrix[idx],axis=1)
    magnitude=np.linalg.norm(matrix,axis=1)
    def upward(values):
        return np.nextafter(np.asarray(values,dtype="<f4"),np.float32(np.inf))
    return idx,upward(distance),float(upward(magnitude.max()))


def scan(logits,idx,xnorm,largest,dist,tile,order=None):
    if order is None:order=np.arange(len(logits))
    starts=np.arange(0,len(logits),tile)
    radii=np.maximum.reduceat(dist[order],starts)
    # The score of the anchor has already been computed in the original FP32
    # group order. Budget the rounding error for it and for the candidate.
    bound=float(logits[idx])+xnorm*radii.astype("f8")+(1+xnorm*largest)*2**-14
    arranged=logits[order]
    if np.any(np.maximum.reduceat(arranged,starts)>bound):raise ValueError("Upper bound excludes a real score")
    best=idx
    skipped=0
    for i,start in enumerate(starts):
        end=min(int(start)+tile,len(logits))
        if bound[i]<float(logits[best]):
            skipped+=end-start
            continue
        values=arranged[start:end]
        candidate=int(order[start:end][values==values.max()].min())
        if logits[candidate]>logits[best] or (logits[candidate]==logits[best] and candidate<best):best=candidate
    if best!=int(logits.argmax()):raise ValueError("Streaming top-1 differs")
    return dict(winner=best,rows_skipped=int(skipped),norm_table_bytes=radii.nbytes)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("git_dir","checkpoint","out"):ap.add_argument(key,type=Path)
    a=ap.parse_args();out=a.out.resolve();out.mkdir()
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);model=tmp/"gs32.bin";raw=convert(a.checkpoint,model)
        exe,pins=compile_upstream(a.git_dir,tmp,HERE/"trained_trace.c")
        trace=subprocess.check_output([exe,model])
    q,s=unpack_model(raw);idx,dist,largest=build_bounds(q,s)
    order=np.argsort(-dist,kind="stable")
    sizes=(8,32,96,288)
    arrays={size:np.maximum.reduceat(dist,np.arange(0,len(dist),size)) for size in sizes}
    for size,v in arrays.items():
        (out/f"radii-{size}.bin").write_bytes(v.tobytes())
        (out/f"sorted-radii-{size}.bin").write_bytes(np.maximum.reduceat(dist[order],np.arange(0,len(dist),size)).tobytes())
    (out/"sorted-original-ids.bin").write_bytes(order.astype("<u2").tobytes())
    width=332+128000
    if len(trace)!=8*width:raise ValueError("Incomplete trajectory")
    rows=[]
    for pos in range(8):
        row=trace[pos*width:(pos+1)*width];token,gold=struct.unpack_from("<2I",row)
        x=np.frombuffer(row,"i1",288,8).reshape(9,32);xs=np.frombuffer(row,"<f4",9,296)
        logits=np.frombuffer(row,"<f4",32000,332)
        scores=exact_groups(q,s,x,xs)[:,-1]
        if not np.array_equal(scores.view("<u4"),logits.view("<u4")) or gold!=int(logits.argmax()):
            raise ValueError("Dense float32 oracle differs")
        xnorm=float(np.linalg.norm(x*xs.astype("f8")[:,None]))
        cases={size:scan(logits,idx,xnorm,largest,dist,size) for size in sizes}
        sorted_cases={size:scan(logits,idx,xnorm,largest,dist,size,order) for size in sizes}
        rows.append(dict(pos=pos,token=token,winner=gold,anchor_score=float(logits[idx]),score=float(logits[gold]),
                         cases=cases,sorted_cases=sorted_cases))
    result=dict(weight_sha256=CHECKPOINT_SHA,raw_gs32_sha256=sha256(raw).hexdigest(),sources=pins,
                trace_sha256=sha256(trace).hexdigest(),anchor=idx,largest=largest,rows=rows)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print("anchor",idx,[(size,[r["cases"][size]["rows_skipped"] for r in rows]) for size in sizes])
    print("sorted",[(size,[r["sorted_cases"][size]["rows_skipped"] for r in rows]) for size in sizes])


if __name__=="__main__":main()
