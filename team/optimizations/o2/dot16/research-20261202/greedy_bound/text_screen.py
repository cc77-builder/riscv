"""Test exact sorted-panel bounds at independent text endpoints and two continuations each."""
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
from greedy_bound.anchor_tiles import build_bounds,scan
from greedy_bound.certificate import exact_groups,unpack_model
from greedy_bound.trained_screen import CHECKPOINT_SHA,convert
from reuse_oracle import compile_upstream

TOKENIZER_SHA="50a52ef822ee9e83de5ce9d0be0a025a773d019437f58b5ff9dcafb063ece361"
TOKENIZER_SOURCE="https://github.com/karpathy/llama2.c/blob/c02865df300f3bd9e567ce061000dc23bf785a17/tokenizer.bin"
PROMPTS=[
    "Mia heard a tap at the window.",
    "The fox carried a green ribbon across the bridge",
    '"Will it float?" asked Ben.',
    "First, count the blue stones. Then count the red ones.",
    "17 + 26 =",
    "Input: 0x1ff. Output:",
    "今天下了一场雨。",
    "Well... wait!  Really?",
]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("git_dir","checkpoint","tokenizer","out"):ap.add_argument(key,type=Path)
    a=ap.parse_args();out=a.out.resolve();out.mkdir()
    if sha256(a.tokenizer.read_bytes()).hexdigest()!=TOKENIZER_SHA:raise ValueError("Tokenizer identity")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);ckpt=tmp/"gs32.bin";raw=convert(a.checkpoint,ckpt)
        exe,sources=compile_upstream(a.git_dir,tmp,HERE/"text_trace.c")
        q,s=unpack_model(raw);anchor,dist,largest=build_bounds(q,s);order=np.argsort(-dist,kind="stable")
        cases=[]
        for prompt in PROMPTS:
            data=subprocess.check_output([exe,ckpt,a.tokenizer.resolve(),prompt])
            length,=struct.unpack_from("<I",data)
            ids=struct.unpack_from(f"<{length}I",data,4);cursor=4+len(ids)*4
            records=[]
            for extra in range(3):
                winner,=struct.unpack_from("<I",data,cursor)
                x=np.frombuffer(data,"i1",288,cursor+4).reshape(9,32)
                xs=np.frombuffer(data,"<f4",9,cursor+292)
                logits=np.frombuffer(data,"<f4",32000,cursor+328)
                original=exact_groups(q,s,x,xs)[:,-1]
                if not np.array_equal(original.view("<u4"),logits.view("<u4")):raise ValueError("Original GS32 logits mismatch")
                norm=float(np.linalg.norm(x*xs.astype("f8")[:,None]))
                trial=scan(logits,anchor,norm,largest,dist,288,order)
                if trial["winner"]!=winner:raise ValueError("Wrong original greedy ID")
                records.append(dict(position=length-1+extra,winner=winner,bits=int(logits.view("<u4")[winner]),
                                    rows_skipped=trial["rows_skipped"],scores_sha256=sha256(logits.tobytes()).hexdigest()))
                cursor+=128328
            if cursor!=len(data):raise ValueError("Bad trace length")
            cases.append(dict(text=prompt,tokens=ids,trace_sha256=sha256(data).hexdigest(),decisions=records))
    tied=np.zeros(32000,dtype="<f4");zero=scan(tied,anchor,0.0,largest,dist,288,order)
    if zero["winner"]!=0 or zero["rows_skipped"]!=0:raise ValueError("Equal-score control")
    result=dict(checkpoint_sha256=CHECKPOINT_SHA,tokenizer=TOKENIZER_SOURCE,tokenizer_sha256=TOKENIZER_SHA,
                source_sha256=sources,anchor=anchor,panel=288,cases=cases,zero_activation=zero)
    (out/"result.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    skim=[d["rows_skipped"] for c in cases for d in c["decisions"]]
    print(len(cases),len(skim),min(skim),float(np.median(skim)),max(skim))


if __name__=="__main__":main()
