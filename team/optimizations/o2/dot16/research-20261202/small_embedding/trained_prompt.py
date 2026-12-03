"""Replay a trained prompt in an unchanged, qualified RISC-V text image."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from attention.live import FAST_PROMPT,ORDERED_KV_PROMPT
from greedy_bound.replay_survey import code_end
from greedy_bound.trained_screen import CHECKPOINT_SHA,SOURCE,convert
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import FROZEN,compile_upstream
from small_embedding.pack_raw import write_model
from small_embedding.compact_guest import COMPACT_NQ
from small_embedding.prefill_guest import KV_ONLY_PROMPT


def digest(data):return sha256(data).hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("git_dir","root","checkpoint","build","out"):ap.add_argument(n,type=Path)
    a=ap.parse_args();r=a.root.resolve();out=a.out.resolve();b=a.build.resolve();out.mkdir()
    manifest=json.loads((b/"build-result.json").read_bytes());elf=b/"first-forward-w2np.elf"
    image=bytearray((b/"first-forward-w2np.bin").read_bytes());names=symbols(elf)
    reference=r/"inputs/reference.so"
    if (not manifest["known_prompt_last_layer_kv"] or digest(elf.read_bytes())!=manifest["elf"] or
            digest(image)!=manifest["common_bin"] or digest(reference.read_bytes())!=HASHES["reference.so"]):
        raise ValueError("Wrong build or reference")
    length=manifest.get("prompt_table_tokens",3)
    extended="research_warm" in names
    if extended and manifest.get("reuse_tokens")!=length:raise ValueError("Require one linked token slot per position")
    gold_symbol="fixture_gold_last" if extended else "fixture_gold_2"
    gold_identity=manifest["final_state_sha256"] if extended else FROZEN["host-state-p2.bin"][1]
    changed=("token_ids","compact_model",gold_symbol,"research_tokens","target_control")
    end=code_end(elf,names,changed);text_hash=digest(image[:end])
    def offset(k):return names[k]-names["_start"]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);ckpt=tmp/"gs32.bin";raw=convert(a.checkpoint,ckpt)
        path=tmp/"weights.bin";path.write_bytes(raw)
        with (tmp/"compact.bin").open("w+b") as stream:write_model(path,stream)
        packed=(tmp/"compact.bin").read_bytes()
        exe,pins=compile_upstream(a.git_dir,tmp,HERE.parent/"attention/trained_head.c")
        data=subprocess.check_output([exe,ckpt,str(length)])
        if len(data)!=3691424+8*length:raise ValueError("Incomplete trained forward")
        tokens=struct.unpack_from(f"<{length}I",data);gold=data[4*length:-4*length]
        old_tokens=tuple((1,7,19)[i%3] for i in range(length))
        if (tokens[0]!=1 or struct.unpack_from(f"<{length}i",image,offset("token_ids"))!=old_tokens or
            len(packed)!=manifest["compact_model"]["model_bytes"] or
            digest(image[offset("compact_model"):offset("compact_end")])!=manifest["compact_model"]["sha256"] or
            digest(image[offset(gold_symbol):offset(gold_symbol)+len(gold)])!=gold_identity or
            struct.unpack_from("<III",image,offset("target_control"))!=(3,0,1) or
            struct.unpack_from("<I",image,offset("research_tokens"))!=(1,)):
            raise ValueError("Unknown linked input layout")
        image[offset("compact_model"):offset("compact_end")]=packed
        image[offset(gold_symbol):offset(gold_symbol)+len(gold)]=gold
        struct.pack_into(f"<{length}i",image,offset("token_ids"),*tokens)
        struct.pack_into("<I",image,offset("research_tokens"),length)
        results={}
        methods=[("last_logits",FAST_PROMPT,False),("last_layer_kv",KV_ONLY_PROMPT,False)]
        if manifest.get("ordered_softmax"):
            methods=[("full",COMPACT_NQ,False),("last_logits",FAST_PROMPT,False),("combined",ORDERED_KV_PROMPT,False)]
        methods.append(("corrupt_logit",methods[-1][1],True))
        for name,method,negative in methods:
            d=out/name;d.mkdir()
            struct.pack_into("<3I",image,offset("target_control"),method,int(negative),0)
            if digest(image[:end])!=text_hash:raise ValueError("Executable text changed")
            scratch=tmp/name;scratch.mkdir()
            target=scratch/"guest.bin";target.write_bytes(image)
            plan=scratch/"dump-plan.txt";plan.write_text(f"report.bin {names['target_report']:x} 512\nstate.bin {names['target_guarded']:x} 3691456\n")
            if extended:
                with plan.open("a") as f:f.write(f"warm.bin {names['research_warm']:x} {24*(length-1)}\n")
            argv=[r/"reference-tools/reference-runner",reference,target,scratch,"builtin",str(max(40000000,8000000*length)),"600",plan,"1"]
            with (d/"run.log").open("wb") as log:proc=subprocess.run(argv,stdout=log,stderr=subprocess.STDOUT,timeout=620)
            run=json.loads((scratch/"reference-result.json").read_bytes())
            (d/"reference-result.json").write_text(json.dumps(run,indent=2)+"\n")
            report_bytes=(scratch/"report.bin").read_bytes();(d/"report.bin").write_bytes(report_bytes)
            report=struct.unpack("<64Q",report_bytes)
            if extended:
                raw_warm=(scratch/"warm.bin").read_bytes();(d/"warm.bin").write_bytes(raw_warm)
                warm=list(struct.iter_unpack("<3Q",raw_warm))
            else:warm=[report[24+3*i:27+3*i] for i in range(length-1)]
            flags=[report[20],*[v[2] for v in warm]]
            observed=(scratch/"state.bin").read_bytes()
            guard=struct.pack("<2Q",*([0xb5e9c13f6a0742d8]*2))
            expected=bytearray(gold);last=24480+4*31999
            if negative:expected[last]^=1
            idx=np.flatnonzero(np.frombuffer(observed[16:-16],"u1")!=np.frombuffer(expected,"u1"))
            positive=(proc.returncode==0 and run["reason"]=="good_trap" and run["halt_pc"]==names["full_success_trap"]
                      and report[3]==0 and report[8]==len(gold))
            rejected=(run["reason"]=="bad_trap" and (report[3],report[9])==(94,last))
            passed=(len(idx)==0 and observed[:16]==observed[-16:]==guard and report[2]==method and
                    len(flags)==length and all(f==1 for f in flags) and all(c>0 and i>0 for c,i,_ in warm) and
                    (rejected if negative else positive))
            results[name]=dict(status="PASS" if passed else "FAIL",method=method,negative=negative,
                   image_sha256=digest(image),state_sha256=digest(observed[16:-16]),trap=run["reason"],
                   mismatched_bytes=len(idx),first_mismatch=int(idx[0]) if len(idx) else None,
                   first_expected=int(expected[idx[0]]) if len(idx) else None,
                   first_observed=int(observed[16+idx[0]]) if len(idx) else None,
                   diagnostic=report[3],diagnostic_offset=report[9],flags=flags,
                   per_position_instret=[report[18]-report[17],*[v[1] for v in warm]])
    result=dict(status="PASS" if all(i["status"]=="PASS" for i in results.values()) else "FAIL",model_source=SOURCE,
                public_fp32_sha256=CHECKPOINT_SHA,raw_gs32_sha256=digest(raw),compact_sha256=digest(packed),
                tokens=tokens,upstream_state=digest(gold),source_sha256=pins,base_elf=manifest["elf"],
                text_sha256=text_hash,trials=results)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(results))
    return int(result["status"]!="PASS")


if __name__=="__main__":raise SystemExit(main())
