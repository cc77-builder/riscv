"""Independent checks of the deployed archive output and every classifier bound."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import numpy as np
from common import SRC, digest, require, pin, sha, save, symbols
from forward import GOLD, MODEL, DEC
from segment_model import GS32, HEADER, MAGIC, original, verify
from reuse_oracle import compile_upstream


def probes(root,probe,delivery,gold):
    result=json.loads((probe/"result.json").read_text())
    nm=symbols(probe/"probe.elf")
    pin(probe/"probe.elf",result["elf"])
    lib=pin(delivery/"libvdot.a",result["lib"]["sha256"])
    require(result["gold_sha256"]==GOLD,"Unexpected oracle")
    result_rows={}
    for mode,name in enumerate(("all","greedy"),1):
        dst=probe/name
        d=result["trials"][name]
        seen=json.loads((dst/"reference-result.json").read_text())
        require(seen["reason"]=="good_trap" and not seen["halt_ret"] and seen["halt_pc"]==nm["session_trap"]
                and not seen["xiangshan_cycles_measured"],"Reference trap")
        raw=bytearray((probe/"probe.bin").read_bytes())
        struct.pack_into("<I",raw,nm["probe_mode"]-nm["_start"],mode)
        require(sha(raw)==d["image_sha256"] and d["positive"]=="PASS" and d["flags"]==[1]*5,"Test image")
        store=(delivery/"model.bin").read_bytes()
        off=nm["compact_model"]-nm["_start"]
        require(nm["compact_end"]-nm["compact_model"]==len(store) and raw[off:off+len(store)]==store,
                "Unbound classifier")
        report=struct.unpack("<24Q",(dst/"report.bin").read_bytes())
        require(report[0]==5 and report[1]==d["bind"] and list(report[2:7])==d["per_forward"],"Count mismatch")
        expected=bytearray()
        offset=0
        for i,pos in enumerate((0,0,1,1,2)):
            limit=offset+156092+pos*13848
            values=np.frombuffer(gold,"<f4",32000,offset+14244)
            winner=int(values.argmax())
            require(np.isfinite(values).all(),"Unsupported nonfinite classifier")
            if mode==2:
                require(report[7+i]==winner==d["winners"][i] and
                        report[12+i]==int(values.view("<u4")[winner])==d["score_bits"][i] and
                        report[17+i]==d["rows"][i],"Winner ID, FP32 score, or evaluated rows")
            expected.extend(gold[offset:offset+14244])
            if mode==1:
                expected.extend(values.tobytes())
            expected.extend(gold[offset+14244+128000:limit])
            offset=limit
        require(offset==len(gold) and report[22]==len(expected)==d["compared_bytes"] and
                (dst/"trace.bin").read_bytes()[:report[22]]==expected and sha(expected)==d["trace_sha256"],
                "Changed state or logits")
        result_rows[name]=dict(**d,total_forward=sum(d["per_forward"]),report=digest(dst/"report.bin"),
                               result=digest(dst/"reference-result.json"))
    return dict(library=digest(lib),model=digest(delivery/"model.bin"),trials=result_rows)


def compare(blob,x,xs,y):
    """Recompute the bound in binary64 on all panels, including skipped panels."""
    magic,*h=HEADER.unpack_from(blob)
    require(magic in (MAGIC,b"XSQRB001"),"Wrong model")
    a=h[19];b=h[21] if magic==MAGIC else a
    ids=np.frombuffer(blob,"<u2",32000,h[13])
    ends=np.r_[h[6],np.frombuffer(blob,"<u4",h[7],h[15])]
    radii=np.frombuffer(blob,"<f4",h[18],h[17])
    largest=struct.unpack("<f",struct.pack("<I",h[20]))[0]
    norm=float(np.linalg.norm(x.reshape(9,32)*xs[:,None].astype("f8")))
    margin=(1+norm*largest)*2**-14
    best=min((a,b),key=lambda i:(-float(y[i]),i))
    first=index=scored=0
    lowest=float("inf")
    for bank,end in enumerate(ends):
        upper=float(y[a]) if bank else max(float(y[a]),float(y[b]))
        skipped=False
        for j in range(first,end,288):
            ix=ids[j:min(end,j+288)]
            bound=upper+norm*float(radii[index])+margin
            top=float(y[ix].max())
            lowest=min(lowest,bound-top)
            require(top<=bound,"Pruned a possible winner")
            index+=1
            if skipped or bound<float(y[best]):
                skipped=True
                continue
            scored+=len(ix)
            winner=int(ix[y[ix]==top].min())
            if top>y[best] or (top==y[best] and winner<best):
                best=winner
        first=int(end)
    require(index==len(radii) and best==int(y.argmax()),"Tie or argmax")
    return dict(winner=best,bits=int(y.view("<u4")[best]),rows=scored,worst_slack=lowest)


def trials(root,git,weights,candidate,out):
    raw=pin(weights,GS32).read_bytes()
    gold=pin(root/"screen/gold.bin",GOLD).read_bytes()
    old=pin(root/"delivery/model.bin",MODEL).read_bytes()
    pin(root/"delivery/libvdot.a",DEC)
    files=json.loads((candidate/"result.json").read_text())
    new=pin(candidate/"model.bin",files["packing"]["model"]).read_bytes()
    coeff=np.fromfile(pin(candidate/"coeff.bin",files["packing"]["coeff"]),"<u2")
    require(coeff.shape==(32000,),"Incomplete witness")
    checked=verify(raw,new,coeff)
    q,s=original(raw,0)
    rows=[]
    def append(label,x,xs,expected=None):
        z=np.zeros(32000,dtype="<f4")
        for g in range(9):
            dots=q[:,g,:].astype("i4")@x[g*32:g*32+32].astype("i4")
            z+=dots.astype("<f4")*s[:,g]*xs[g]
        if expected is not None:
            require(expected.tobytes()==z.tobytes(),"Independent GS32 or full-logit mismatch")
        left,right=(compare(v,x,xs,z) for v in (old,new))
        require(left["winner"]==right["winner"] and left["bits"]==right["bits"],"Top1 mismatch")
        rows.append(dict(label=label,before=left["rows"],after=right["rows"],winner=right["winner"],
                         bits=right["bits"],worst_slack=right["worst_slack"]))
    at=0
    for i,pos in enumerate((0,0,1,1,2)):
        append("probe"+str(i),np.frombuffer(gold,"i1",288,at+9600),np.frombuffer(gold,"<f4",9,at+9888),
               np.frombuffer(gold,"<f4",32000,at+14244))
        at+=156092+pos*13848
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        exe,_=compile_upstream(git,Path(tmp),SRC/"greedy_bound/trained_trace.c")
        trace=subprocess.check_output([exe,weights.parent/"gs32.bin"])
    require(len(trace)==8*128332,"Incomplete trajectory")
    for i in range(8):
        at=i*128332
        append("autoregressive"+str(i),np.frombuffer(trace,"i1",288,at+8),
               np.frombuffer(trace,"<f4",9,at+296),np.frombuffer(trace,"<f4",32000,at+332))
        require(rows[-1]["winner"]==struct.unpack_from("<I",trace,at+4)[0],"Trace decision")
    append("zero",np.zeros(288,"i1"),np.zeros(9,"<f4"))
    require(rows[-1]["winner"]==0 and rows[-1]["after"]==32000,"Strict tie handling")
    for sign in (-128,127):
        append(f"limit{sign}",np.full(288,sign,"i1"),np.ones(9,"<f4"))
    rng=np.random.default_rng(20261212)
    for i in range(32):
        append(f"random{i}",rng.integers(-128,128,288,dtype="i1"),np.exp2(rng.integers(-30,31,9)).astype("<f4"))
    return dict(proof=checked,trajectory=sha(trace),cases=rows,panels=len(rows)*checked["panels"])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("root","git","weights","candidate","before","after","out"):
        ap.add_argument(key,type=Path)
    a=ap.parse_args()
    root=a.root.resolve()
    test=trials(root,a.git.resolve(),a.weights.resolve(),a.candidate.resolve(),a.out.resolve())
    gold=pin(root/"screen/gold.bin",GOLD).read_bytes()
    before=probes(root,a.before,root/"delivery",gold)
    after=probes(root,a.after,a.candidate,gold)
    for side,label in ((before,"before"),(after,"after")):
        require([x[label] for x in test["cases"][:5]]==side["trials"]["greedy"]["rows"],"Unequal skip decision")
    save(a.out,dict(gold=GOLD,check=test,before=before,after=after))
    print("PASS",test["panels"],[r["after"] for r in test["cases"][:13]])
