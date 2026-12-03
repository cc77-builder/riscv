"""Stratify actual first-token activations across the frozen model's vocabulary."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.certificate import activation,bounds,screen_activation,unpack_model
from reuse_oracle import REVISION,FROZEN,compile_upstream,check_frozen,read_record


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("git_dir",type=Path)
    ap.add_argument("fixture",type=Path)
    ap.add_argument("out",type=Path)
    a=ap.parse_args()
    out=a.out.resolve();out.mkdir()
    tokens=[1,31999,0,*[(2*i+1)*32000//26 for i in range(13)]]
    records=[]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        binary,pins=compile_upstream(a.git_dir,Path(tmp),HERE/"survey.c")
        with subprocess.Popen([binary,*map(str,tokens)],stdout=subprocess.PIPE) as proc:
            raw=read_record(proc.stdout,FROZEN["weights.bin"][0]);check_frozen("weights.bin",raw,a.fixture)
            emb=read_record(proc.stdout,FROZEN["embedding.bin"][0]);check_frozen("embedding.bin",emb,a.fixture)
            w,s=unpack_model(raw);norms=bounds(w,s)
            for token in tokens:
                source=read_record(proc.stdout,288+36+128000)
                x=np.frombuffer(source,"i1",288).reshape(9,32)
                xs=np.frombuffer(source,"<f4",9,288)
                logits=np.frombuffer(source,"<f4",32000,324)
                if token==1:
                    state=(a.fixture/"host-state-p0.bin").read_bytes()
                    x0,xs0=activation(state)
                    if source!=x0.tobytes()+xs0.tobytes()+state[24480:152480]:
                        raise ValueError("Original first token differs from frozen reference")
                survey=screen_activation(w,s,x,xs,logits,token,norms)
                records.append(dict(token=token,fixture_sha256=sha256(source).hexdigest(),**survey))
                (out/f"input-{token}.bin").write_bytes(source)
            if proc.stdout.read(1) or proc.wait():raise ValueError("Bad upstream export")
    # Use a deliberately unrelated seed and a tied activation to test the
    # safety of the strict comparison, in addition to ordinary reached states.
    tied_x=np.zeros_like(x)
    tied=screen_activation(w,s,tied_x,xs,np.zeros_like(logits),31999,norms)
    wrong=screen_activation(w,s,x,xs,logits,(tokens[-1]+16000)%32000,norms)
    if tied["winner"]!=0 or tied["tiles_skipped"] or wrong["winner"]!=records[-1]["winner"]:
        raise ValueError("Tie or seed-dependence regression")
    result=dict(status="PASS",revision=REVISION,source_sha256=pins,records=records,
                additional=dict(all_zero_tie=tied,unrelated_hint=wrong))
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print([(v["token"],v["winner"],v["tiles_skipped"]) for v in records])


if __name__=="__main__":main()
