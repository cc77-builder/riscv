"""Force a tied winner and a strictly better non-hint row in the real full vocabulary."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.certificate import bounds,unpack_model
from greedy_bound.guest import FULL,BOUNDED,CERTIFIED,public_state
from greedy_bound.projection import real_weights,row_bounds
from greedy_bound.replay_survey import code_end,digest,replay
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import compile_upstream,check_frozen,FROZEN,read_record


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("git_dir","root","build","ordinary","out"):ap.add_argument(n,type=Path)
    a=ap.parse_args()
    r,b,out=a.root.resolve(),a.build.resolve(),a.out.resolve();out.mkdir()
    fx=r/"seed/build-01/fixture";elf=b/"first-forward-w2np.elf";base=(b/"first-forward-w2np.bin").read_bytes()
    names=symbols(elf);limit=code_end(elf,names);anchor=names["_start"]
    build=json.loads((b/"build-result.json").read_text())
    if (digest(base)!=build["common_bin"] or digest(elf.read_bytes())!=build["elf"] or
        digest((r/"inputs/reference.so").read_bytes())!=HASHES["reference.so"]):raise ValueError("Wrong guest or reference")
    ordinary=json.loads((a.ordinary/"result.json").read_text())
    control,=[i for i in ordinary["requests"] if i["token"]==31999]
    if ordinary["elf_sha256"]!=build["elf"]:raise ValueError("Base case used different code")
    field=build["compact_model"]["fields"]
    matrix=json.loads((fx/"matrix-layout.json").read_text())[-1]
    if matrix["rows"]!=32000:raise ValueError("Expected tied vocabulary matrix")
    model=names["compact_model"]-anchor
    weight=model+field["q288"]+matrix["first_block"]*82944
    scale=model+field["s288"]+matrix["first_block"]*10368
    norm=names["greedy_tile_norms"]-anchor
    if min(weight,scale,norm)<limit:raise ValueError("Model patch overlaps code")
    cases={}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        exe,pins=compile_upstream(a.git_dir,Path(tmp),HERE/"survey.c")
        for name,factor in (("duplicate-last",1),("double-last",2)):
            with subprocess.Popen([exe,"--full","--"+name,"31999"],stdout=subprocess.PIPE) as proc:
                raw=bytearray(read_record(proc.stdout,FROZEN["weights.bin"][0]));check_frozen("weights.bin",raw,fx)
                check_frozen("embedding.bin",read_record(proc.stdout,FROZEN["embedding.bin"][0]),fx)
                state=read_record(proc.stdout,3691424)
                if proc.stdout.read(1) or proc.wait():raise ValueError("Host variant failed")
            scores=np.frombuffer(state,"<f4",32000,24480)
            if np.argmax(scores)!=0 or scores[0]!=factor*scores[-1] or digest(public_state(state))!=control["bounded"]["public_sha256"]:
                raise ValueError("The independent model did not produce the specified fork")
            q,s=unpack_model(raw)
            q[0]=q[-1];s[0]=s[-1]*factor
            image=bytearray(base)
            for g in range(9):
                off_q=weight+g*8*32;off_s=scale+g*8*4
                last=(31999//8*9+g)*8+31999%8
                if base[weight+last*32:weight+(last+1)*32]!=q[-1,g].tobytes():
                    raise ValueError("Last row packing does not match the original model")
                if base[scale+last*4:scale+(last+1)*4]!=s[-1,g].tobytes():
                    raise ValueError("Last scale packing does not match the original model")
                image[off_q:off_q+32]=q[0,g].tobytes();image[off_s:off_s+4]=s[0,g].tobytes()
            tiles,full=bounds(q,s);data=tiles.tobytes()+full.tobytes()
            image[norm:norm+len(data)]=data
            seed_hash=None
            if CERTIFIED in build["greedy"]["methods"]:
                # Row zero is the only changed participant. Keep any overestimate
                # of its old dot product and also cover its new competitor value.
                start=names["greedy_seed_table"]-anchor
                meta=build["greedy"]["seed_table"]
                original=base[start:start+meta["table_bytes"]]
                if start<limit or digest(original)!=meta["table_sha256"]:raise ValueError("Seed table identity")
                updated=np.frombuffer(original,"<f4").reshape(32000,2).copy()
                mat=real_weights(q,s)
                sq=np.einsum("ij,ij->i",mat,mat)
                dots=np.einsum("ij,j->i",mat,mat[0])
                cushion=(1+np.sqrt(sq.max())*np.sqrt(sq))*2**-38
                upper=np.nextafter((dots+cushion).astype("<f4"),np.float32(np.inf))
                updated[:,0]=np.maximum(updated[:,0],upper)
                updated[0]=row_bounds(mat,[0],sq)[0]
                patched=updated.tobytes()
                image[start:start+len(patched)]=patched
                seed_hash=digest(patched)
            if image[:limit]!=base[:limit]:raise ValueError("Modified instructions")
            bits=int(scores.view("<u4")[0]);dest=out/name;dest.mkdir()
            rows=[replay(r,dest,image,names,limit,31999,m,state,(0,bits)) for m in (FULL,BOUNDED)]
            cases[name]=dict(seed=31999,winner=0,winning_score_bits=bits,seed_score_bits=int(scores.view("<u4")[-1]),
                             normative_state_sha256=digest(state),norms_sha256=digest(data),dense=rows[0],bounded=rows[1])
            if seed_hash:
                trial=replay(r,dest,image,names,limit,31999,CERTIFIED,state,(0,bits))
                if trial["seed_certified"] or trial["skipped"]!=rows[1]["skipped"]:
                    raise ValueError("Inconclusive projection must fall back to the exact search")
                cases[name].update(certified=trial,seed_table_sha256=seed_hash)
    result=dict(status="PASS",source_sha256=pins,base_elf=build["elf"],text_prefix_sha256=digest(base[:limit]),cases=cases)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print([(k,v["winning_score_bits"],v["seed_score_bits"],v["bounded"]["skipped"]) for k,v in cases.items()])


if __name__=="__main__":main()
