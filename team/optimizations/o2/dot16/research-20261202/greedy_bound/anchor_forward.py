"""Run canonical dense, sorted dense and bounded greedy paths on five trained-model positions."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.anchor_model import OUTER,encode
from greedy_bound.trained_screen import CHECKPOINT_SHA,SOURCE,convert
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import compile_upstream
from session_kv.rv64 import link_consumer
from small_embedding.pack_raw import write_model
from study_forward import class_kernel


def sha(data):return sha256(data).hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("git_dir","root","checkpoint","build","out"):ap.add_argument(key,type=Path)
    ap.add_argument("--final",action="store_true",help="combine shared rows, bank-local bounds, compact sessions and prompt prefill")
    a=ap.parse_args();out=a.out.resolve();out.mkdir();root=a.root.resolve();build=a.build.resolve()
    manifest=json.loads((build/"build-result.json").read_bytes())
    if not manifest["known_prompt_last_layer_kv"] or sha((build/"first-forward-w2np.elf").read_bytes())!=manifest["elf"]:
        raise ValueError("Unqualified base application")
    reference=root/"inputs/reference.so"
    if sha(reference.read_bytes())!=HASHES["reference.so"]:raise ValueError("Reference identity")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);model=tmp/"gs32.bin";raw=convert(a.checkpoint,model)
        raw_file=tmp/"weights.bin";raw_file.write_bytes(raw)
        if a.final:
            from small_layout.shared_model import encode as encode_final
            payload,metadata=encode_final(raw_file,bounded=True)
        else:payload,metadata=encode(raw_file)
        (out/"model.bin").write_bytes(payload)
        stream=io.BytesIO();write_model(raw_file,stream);ordinary=stream.getvalue()
        exe,pins=compile_upstream(a.git_dir,tmp,HERE.parent/"session_kv/pilot.c")
        with (out/"upstream.log").open("wb") as log:subprocess.run([exe,model,out/"gold.bin"],stdout=log,check=True)
    gold=(out/"gold.bin").read_bytes()
    pad=f'.space {len(ordinary)-len(payload)}\n' if a.final else ''
    (out/"fixture.S").write_text('.section .rodata,"a"\n.balign 64\n.global compact_model,compact_end,final_end\n'
        'compact_model:\n.incbin "model.bin"\nfinal_end:\n'+pad+'compact_end:\n.balign 64\n.global session_gold,session_gold_end\n'
        'session_gold:\n.incbin "gold.bin"\nsession_gold_end:\n.section .note.GNU-stack,"",@progbits\n')
    (out/"probe.c").write_text('#include "consumer.c"\n#include "compact_session.inc"\n#include "anchor_consumer.inc"\n#include "anchor_target.inc"\n')
    original=(HERE.parent.parent/"whole2/packed-ws/packed.S").read_text()
    kernel=class_kernel(original,"q288_dot16_whole8_narrow_packed_ws","research_anchor_full",4000)
    (out/"dense.S").write_text(".option norvc\n.option norelax\n.text\n"+kernel)
    frozen=json.loads((build/"input-hashes.json").read_bytes())
    am,=[Path(p) for p in frozen if p.endswith("/am-riscv64-xs.a")]
    if sha(am.read_bytes())!=frozen[str(am)]:raise ValueError("AM UART library identity")
    extra=[out/"dense.S"];includes=[HERE]
    if a.final:
        from small_layout.final_build import prepare
        extra,layout_includes=prepare(build,out,check=True)
        includes=[HERE,layout_includes[0]]
    elf=link_consumer(build,out,HERE/"anchor_entry.c",extra=extra,include_dirs=includes,libraries=[am])
    sym=symbols(elf);base=sym["_start"];image=(out/"session.bin").read_bytes()
    model_at=sym["compact_model"]-base;oracle_at=sym["session_gold"]-base;control=sym["anchor_mode"]-base
    if image[model_at:model_at+len(payload)]!=payload or image[oracle_at:oracle_at+len(gold)]!=gold:raise ValueError("Linked fixture identity")
    trials={}
    cases=[("ordinary_dense",0,None),("sorted_dense",1,None),("sorted_bound",2,None),
           ("corrupt_winner",2,"pick"),("corrupt_inverse",2,"map"),("first_dense",0,None),("first_bound",2,None)]
    if a.final:cases.extend([("first_all",1,None),("known_prompt",3,None),("corrupt_tail_logit",1,"tail"),
                             ("first_logits_base",4,None)])
    for name,mode,damage in cases:
        d=out/name;d.mkdir()
        img=bytearray(image);struct.pack_into("<I",img,control,mode)
        length=1 if name.startswith("first_") else 5
        struct.pack_into("<I",img,sym["anchor_length"]-base,length)
        offset=model_at if a.final else model_at+64
        if not mode or mode==4:img[offset:offset+len(ordinary)]=ordinary
        if damage=="map":
            inverse_offset=struct.unpack_from("<I",payload,8+14*4)[0] if a.final else OUTER.unpack_from(payload)[8]
            img[model_at+inverse_offset]^=1
        if damage=="tail":img[oracle_at+14244+31999*4]^=1
        if damage=="pick":
            # The host stream puts all logits after the active workspace vectors, before attention and KV.
            first_logits=(3*288+2*768+3*288)*4+288+9*4+768+24*4
            actual,=struct.unpack_from("<I",gold,first_logits+9038*4)
            # This first BOS winner was independently obtained from the canonical model.
            if not 0x3f800000<actual<0x43000000:raise ValueError("Unexpected BOS golden score")
            img[oracle_at+first_logits+9038*4]^=1
        plan=d/"dump-plan.txt";plan.write_text(f"report.bin {sym['anchor_report']:x} 256\n")
        with tempfile.NamedTemporaryFile(dir=d) as f:
            f.write(img);f.flush()
            args=[root/"reference-tools/reference-runner",reference,f.name,d,"builtin","55000000","240",plan,"1"]
            with (d/"run.log").open("wb") as log:proc=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=250)
        run=json.loads((d/"reference-result.json").read_bytes());rep=struct.unpack("<32Q",(d/"report.bin").read_bytes())
        if damage:
            valid=run["reason"]=="bad_trap" and run["halt_ret"]==(2 if damage=="map" else 5) and rep[0]==0
        else:
            valid=(proc.returncode==0 and run["reason"]=="good_trap" and rep[0]==length and rep[7:7+length]==(1,)*length and
                   rep[27]==(156092 if length==1 else len(gold)))
        if not valid or run["halt_pc"]!=sym["session_trap"]:raise ValueError(f"Unqualified {name}: {run}, {rep}")
        trials[name]=dict(trap=run["reason"],code=run["halt_ret"],image_sha256=sha(img),bind=rep[1],forward=rep[2:2+length],
                          flags=rep[7:7+length],winner=rep[12:12+length],score_bits=rep[17:17+length],
                          scored_rows=rep[22:22+length],compared_stream=rep[27])
        if length==1:
            struct.pack_into("<I",img,sym["anchor_uart"]-base,1)
            (d/"native.bin").write_bytes(img)
            trials[name]["native_uart_image_sha256"]=sha(img)
    original=trials["ordinary_dense"]
    for key in ("sorted_dense","sorted_bound"):
        if any(trials[key][n]!=original[n] for n in ("winner","score_bits","flags")):raise ValueError("Remapped decisions differ")
    result=dict(source=SOURCE,fp32_sha256=CHECKPOINT_SHA,upstream_sources=pins,elf=sha(elf.read_bytes()),base_application=manifest["elf"],
                source_model=metadata,ordinary_sha256=sha(ordinary),gold_sha256=sha(gold),scope="two private KV sessions, five forward windows",
                trials=trials,combined=a.final)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print([(k,v["bind"],v["forward"],v["scored_rows"]) for k,v in trials.items() if v["code"]==0])


if __name__=="__main__":main()
