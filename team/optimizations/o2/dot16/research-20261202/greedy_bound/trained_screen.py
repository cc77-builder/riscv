"""Screen exact vocabulary bounds on eight reached tokens of the public TinyStories 15M checkpoint."""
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
from greedy_bound.certificate import bounds,screen_activation,unpack_model
from greedy_bound.projection import real_weights,row_bounds
from reuse_oracle import compile_upstream

CHECKPOINT_SHA="cd590644d963867a2b6e5a1107f51fad663c41d79c149fbecbbb1f95fa81f49a"
SOURCE="https://huggingface.co/karpathy/tinyllamas/blob/58e1696980dcbdf80b2dfe876819104a174f5e78/stories15M.bin"
CONFIG=(288,768,6,6,6,32000,256)


def convert(path,dest):
    data=path.read_bytes()
    if sha256(data).hexdigest()!=CHECKPOINT_SHA or struct.unpack_from("<7i",data)!=CONFIG:
        raise ValueError("Trained checkpoint identity or dimensions differ")
    d,h,l,heads,_,v,s=CONFIG
    cursor=28
    def take(n):
        nonlocal cursor
        values=np.frombuffer(data,"<f4",n,cursor)
        cursor+=4*n
        if not np.all(np.isfinite(values)):raise ValueError("Nonfinite weights")
        return values
    embedding=take(v*d)
    att_norm=take(l*d)
    tensors=[take(d*d) for _ in range(4*l)]
    ffn_norm=take(l*d)
    tensors.extend(take(h*d) for _ in range(3*l))
    final_norm=take(d)
    take(s*(d//heads))
    if cursor!=len(data):raise ValueError("Legacy checkpoint layout differs")
    header=struct.pack("<II7iBi",0x616b3432,2,*CONFIG,1,32)
    with dest.open("xb") as out:
        out.write(header.ljust(256,b"\0"))
        for norm in (att_norm,ffn_norm,final_norm):out.write(norm.tobytes())
        for tensor in (embedding,*tensors):
            blocks=tensor.reshape(-1,32)
            scale=np.abs(blocks).max(axis=1)/np.float32(127)
            normalized=np.divide(blocks,scale[:,None],out=np.zeros_like(blocks),where=scale[:,None]!=0)
            q=np.rint(normalized).astype("i1")
            if np.max(np.abs(q.astype("i2")))>127 or np.any(np.abs(blocks-q*scale[:,None])>(0.50002*scale[:,None])):
                raise ValueError("GS32 quantization no longer round-to-nearest")
            out.write(q.tobytes());out.write(scale.tobytes())
    raw=dest.read_bytes()[256:]
    if len(raw)!=17101440:raise ValueError("Unexpected GS32 payload")
    return raw


def projection(row,x,hint,matrix,table,largest,logits):
    vector=x.reshape(-1)
    a=vector@vector
    inner=vector@matrix[hint]
    cross,weight=map(float,table[row])
    alpha=max(0.,inner/weight)
    residual=a-2*alpha*inner+alpha*alpha*weight+(1+a+alpha*alpha*weight)*2**-34
    upper=alpha*cross+float(largest)*np.sqrt(max(0.,residual))+(1+np.sqrt(a)*float(largest))*2**-15
    pass_bound=bool(inner>=0 and residual>=0 and float(logits[hint])>upper)
    return dict(hint=int(hint),score=float(logits[hint]),upper=upper,passes=pass_bound)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("git_dir","checkpoint","out"):ap.add_argument(n,type=Path)
    a=ap.parse_args();out=a.out.resolve();out.mkdir()
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);ckpt=tmp/"gs32.bin"
        raw=convert(a.checkpoint,ckpt)
        w,ws=unpack_model(raw);norms=bounds(w,ws)
        matrix=real_weights(w,ws)
        exe,pins=compile_upstream(a.git_dir,tmp,HERE/"trained_trace.c")
        trace=subprocess.check_output([exe,ckpt])
        record_bytes=8+324+128000
        if len(trace)!=8*record_bytes:raise ValueError("Partial eight-token trajectory")
        rows=[]
        hints=sorted({n for i in range(8) for n in struct.unpack_from("<2I",trace,i*record_bytes)})
        table=row_bounds(matrix,hints)
        for pos in range(8):
            record=trace[pos*record_bytes:(pos+1)*record_bytes]
            token,winner=struct.unpack_from("<2I",record)
            x=np.frombuffer(record,"i1",288,8).reshape(9,32);xs=np.frombuffer(record,"<f4",9,296)
            logits=np.frombuffer(record,"<f4",32000,332)
            if int(np.argmax(logits))!=winner or token!=(rows[-1]["winner"] if rows else 1):
                raise ValueError("Invalid greedy trajectory")
            partial=screen_activation(w,ws,x,xs,logits,token,norms)
            query=x*xs.astype("f8")[:,None]
            p=[projection(hints.index(h),query,h,matrix,table,norms[1],logits) for h in (token,winner)]
            if p[0]["passes"] and token!=winner:raise ValueError("False certificate")
            rows.append(dict(pos=pos,token=token,winner=winner,tiles_skipped=partial["tiles_skipped"],
                             input_hint=p[0],oracle_winner=p[1],logits_sha256=sha256(logits.tobytes()).hexdigest()))
        result=dict(source=SOURCE,source_sha256=CHECKPOINT_SHA,config=CONFIG,
                    gs32_payload_sha256=sha256(raw).hexdigest(),upstream_sources=pins,
                    host_trajectory_sha256=sha256(trace).hexdigest(),rows=rows)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print([(r["token"],r["winner"],r["tiles_skipped"],r["input_hint"]["passes"],r["oracle_winner"]["passes"]) for r in rows])


if __name__=="__main__":main()
