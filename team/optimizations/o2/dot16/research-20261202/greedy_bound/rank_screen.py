"""Small upper-bound screen on original trained-model logits; no inference changes."""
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
from greedy_bound.trained_screen import CHECKPOINT_SHA,convert
from greedy_bound.certificate import unpack_model
from greedy_bound.projection import real_weights
from reuse_oracle import compile_upstream


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("git_dir","checkpoint","out"):ap.add_argument(key,type=Path)
    args=ap.parse_args()
    out=args.out.resolve();out.mkdir()
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);model=tmp/"model.bin"
        raw=convert(args.checkpoint,model)
        exe,pins=compile_upstream(args.git_dir,tmp,HERE/"trained_trace.c")
        trace=subprocess.check_output([exe,model])
    width=332+32000*4
    if len(trace)!=8*width:raise ValueError("Incomplete upstream trajectory")
    records=[trace[i*width:(i+1)*width] for i in range(8)]
    winners=[struct.unpack_from("<I",row,4)[0] for row in records]
    rng=np.random.default_rng(20261203)
    permuted=rng.permutation(32000)
    held=list(dict.fromkeys(winners))
    held.extend(int(i) for i in permuted if i not in winners)
    ids=np.array(held[:512]); train=np.array(held[512:4608])
    weights,scales=unpack_model(raw)
    fitting=real_weights(weights[train],scales[train])
    matrix=real_weights(weights[ids],scales[ids])
    center=fitting.mean(axis=0)
    centered=fitting-center; rows=matrix-center
    eigenvalues,basis=np.linalg.eigh(centered.T@centered)
    basis=basis[:,::-1]
    cases=[]
    for rank in (8,16,32,64,128):
        directions=basis[:,:rank];projected=rows@directions
        residual=rows-projected@directions.T
        norms=np.linalg.norm(residual,axis=1)
        observed=[]
        for index,record in enumerate(records):
            x=np.frombuffer(record,"i1",288,8).reshape(9,32)
            xs=np.frombuffer(record,"<f4",9,296)
            query=(x*xs.astype("f8")[:,None]).reshape(-1)
            logits=np.frombuffer(record,"<f4",32000,332).astype("f8")[ids]
            win=np.flatnonzero(ids==winners[index]).item()
            if logits[win]!=logits.max():raise ValueError("Oracle row missing")
            qproj=query@directions
            qnorm=np.linalg.norm(query-directions@qproj)
            approximation=query@center+projected@qproj
            magnitude=np.linalg.norm(query)*np.linalg.norm(matrix,axis=1)
            margin=(1+magnitude)*2**-15
            upper=approximation+qnorm*norms+margin
            # Optimistic contrast to the true winning row. Actual deployment would
            # also need a way to access these per-winner residual distances.
            diff=(projected-projected[win])@qproj
            pair=diff+qnorm*np.linalg.norm(residual-residual[win],axis=1)+margin+margin[win]
            if np.any(upper<logits) or np.any(pair<logits-logits[win]):raise ValueError("Unsound sampled bound")
            observed.append(dict(position=index,winner=winners[index],pruned=int((upper<logits[win]).sum()),
                                 optimistic_pair_pruned=int((pair<0).sum()),max_observed_error=float(np.abs(logits-matrix@query).max())))
        cases.append(dict(rank=rank,variance=float(eigenvalues[-rank:].sum()/eigenvalues.sum()),rows=observed))
    result=dict(scope="Functional feasibility only. True winner supplied as incumbent.",weight_sha256=CHECKPOINT_SHA,
                trajectory_sha256=sha256(trace).hexdigest(),basis_fit_rows=len(train),disjoint_held_rows=len(ids),
                sampled_ids_sha256=sha256(ids.astype("<u4").tobytes()).hexdigest(),sources=pins,cases=cases)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print([(c["rank"],sum(r["pruned"] for r in c["rows"]),sum(r["optimistic_pair_pruned"] for r in c["rows"])) for c in cases])


if __name__=="__main__": main()
