"""Export per-token competitor bounds for an immutable GS32 classifier."""
import argparse
from hashlib import sha256
import json
import os
os.environ["OPENBLAS_NUM_THREADS"]="1"
os.environ["OMP_NUM_THREADS"]="1"
from pathlib import Path
import resource
import sys
import time
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.certificate import ROWS,unpack_model
from greedy_bound.projection import real_weights,row_bounds
from small_layout.model_layout import MODEL_BYTES


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("weights",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--cpu",type=int)
    a=ap.parse_args()
    if a.cpu is not None:os.sched_setaffinity(0,{a.cpu})
    start=time.monotonic();out=a.out.resolve();out.mkdir()
    raw=a.weights.read_bytes()
    if len(raw)!=MODEL_BYTES:raise ValueError("Wrong fixed model extent")
    w,s=unpack_model(raw);matrix=real_weights(w,s)
    sq=np.einsum("ij,ij->i",matrix,matrix)
    answer=np.empty((ROWS,2),dtype="<f4")
    block=128
    for first in range(0,ROWS,block):
        ids=np.arange(first,min(first+block,ROWS))
        answer[ids]=row_bounds(matrix,ids,sq)
    if not np.all(np.isfinite(answer)):raise ValueError("Model norms exceed the certificate format")
    # Independently order the coordinate sum for selected rows, including
    # both endpoints. The stored bounds must dominate each of their rivals.
    check_ids=[0,1,7,19,1230,8191,16000,24576,30769,31999]
    for idx in check_ids:
        dot=np.einsum("ij,j->i",matrix,matrix[idx],optimize=False)
        dot[idx]=-np.inf
        if answer[idx,0]<max(dot) or answer[idx,1]<sq[idx]:
            raise ValueError("Underestimated competitor or seed norm")
    table=out/"seed-bounds.bin";table.write_bytes(answer.tobytes())
    result=dict(status="PASS",format="greedy-seed-dot-upper-v1",rows=ROWS,columns=2,block_rows=block,
                directed_competitors=ROWS*(ROWS-1),independent_rows=check_ids,
                model_sha256=sha256(raw).hexdigest(),table_sha256=sha256(table.read_bytes()).hexdigest(),
                table_bytes=table.stat().st_size,max_cross=max(map(float,answer[:,0])),
                generator_sha256=sha256((HERE/"projection.py").read_bytes()).hexdigest(),
                build_seconds=time.monotonic()-start,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))


if __name__=="__main__":main()
