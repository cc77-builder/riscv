"""Compare an exact shared-row classifier with contiguous dense scoring in the real compact forward."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from build_forward import replace_once
from greedy_bound.certificate import unpack_model
from greedy_bound.trained_screen import CHECKPOINT_SHA,SOURCE,convert
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import compile_upstream
from session_kv.rv64 import link_consumer
from small_embedding.pack_raw import write_model
from small_layout.shared_model import HEADER,encode
from study_forward import class_kernel


def sha(data):return sha256(data).hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("git_dir","root","checkpoint","build","out"):ap.add_argument(key,type=Path)
    a=ap.parse_args();out=a.out.resolve();out.mkdir();r=a.root.resolve();b=a.build.resolve()
    manifest=json.loads((b/"build-result.json").read_bytes());reference=r/"inputs/reference.so"
    if not manifest["known_prompt_last_layer_kv"] or sha((b/"first-forward-w2np.elf").read_bytes())!=manifest["elf"] or sha(reference.read_bytes())!=HASHES["reference.so"]:
        raise ValueError("Unqualified compact build or reference")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);ckpt=tmp/"gs32.bin";raw=convert(a.checkpoint,ckpt)
        path=tmp/"raw.bin";path.write_bytes(raw);blob,model=encode(path)
        stream=io.BytesIO();write_model(path,stream);ordinary=stream.getvalue()
        exe,pins=compile_upstream(a.git_dir,tmp,HERE.parent/"session_kv/pilot.c")
        with (out/"upstream.log").open("wb") as log:subprocess.run([exe,ckpt,out/"gold.bin"],stdout=log,check=True)
    if len(blob)>len(ordinary):raise ValueError("Compact fixture would not fit canonical image")
    (out/"model.bin").write_bytes(blob)
    fields=HEADER.unpack_from(blob)[1:];dense,patterns=fields[6:8];id_offset=fields[13];end_offset=fields[15]
    ids=np.frombuffer(blob,"<u2",32000,id_offset);ends=np.frombuffer(blob,"<u4",patterns,end_offset)
    boundaries=[i for i in (0,dense-1,dense) if 0<=i<32000]
    for end in ends:boundaries.extend(i for i in (int(end)-1,int(end)) if 0<=i<32000)
    chosen=ids[sorted(set(boundaries))].astype("<u4")
    q,s=unpack_model(raw);expect=q[chosen].astype("<f4")*s[chosen,:,None]
    (out/"embed-ids.bin").write_bytes(struct.pack("<I",len(chosen))+chosen.tobytes())
    (out/"embed-gold.bin").write_bytes(expect.tobytes())
    gold=(out/"gold.bin").read_bytes()
    (out/"fixture.S").write_text(f'.section .rodata,"a"\n.balign 64\n.global compact_model,compact_end\n'
        f'compact_model:\n.incbin "model.bin"\n.space {len(ordinary)-len(blob)}\ncompact_end:\n'
        '.balign 64\n.global session_gold,session_gold_end,shared_test_ids,shared_test_embedding\n'
        'session_gold:\n.incbin "gold.bin"\nsession_gold_end:\n.balign 64\nshared_test_ids:\n.incbin "embed-ids.bin"\n'
        '.balign 64\nshared_test_embedding:\n.incbin "embed-gold.bin"\n.section .note.GNU-stack,"",@progbits\n')
    canonical=(b/"source/consumer.c").read_text()
    (out/"shared_base.c").write_text(replace_once(canonical,'#include "compact_init.inc"','#include "shared_init.inc"'))
    shutil.copyfile(HERE.parent/"small_embedding/compact_init.inc",out/"shared_init.inc")
    (out/"probe.c").write_text('#define research_decode_embedding shared_decode_embedding\n#include "shared_base.c"\n'
       '#undef research_decode_embedding\n#include "compact_session.inc"\n#include "check_fields.inc"\n'
       '#include "shared_consumer.inc"\n#include "shared_fixture.inc"\n')
    packed=(HERE.parent.parent/"whole2/packed-ws/packed.S").read_text()
    kernel=class_kernel(packed,"q288_dot16_whole8_narrow_packed_ws","shared_dense_kernel",36)
    kernel=replace_once(kernel,"  li t2, 36","  ld t2, 48(a0)")
    (out/"dense.S").write_text(".option norvc\n.option norelax\n.text\n"+kernel)
    opts=["-Dresearch_compact_init=shared_fixture_init","-Dresearch_session_step=shared_fixture_step",out/"dense.S",HERE/"shared_rows.S"]
    if manifest.get("ordered_softmax"):opts.append(b/"objects/attention_softmax.o")
    elf=link_consumer(b,out,HERE.parent/"session_kv/target.c",extra=opts,include_dirs=[HERE])
    names=symbols(elf);base=names["_start"];image=(out/"session.bin").read_bytes()
    ptr=lambda n:names[n]-base
    if image[ptr("compact_model"):ptr("compact_model")+len(blob)]!=blob or image[ptr("session_gold"):ptr("session_gold_end")]!=gold:
        raise ValueError("Linked weights or oracle mismatch")
    trials={}
    for case in ("dense","shared","corrupt_logit","corrupt_template_map"):
        d=out/case;d.mkdir();img=bytearray(image);declared=len(blob)
        if case=="dense":
            declared=len(ordinary);img[ptr("compact_model"):ptr("compact_end")]=ordinary
        struct.pack_into("<I",img,ptr("shared_payload_bytes"),declared)
        if case=="corrupt_logit":img[ptr("session_gold")+14244+4*31999]^=1
        if case=="corrupt_template_map":struct.pack_into("<I",img,ptr("compact_model")+end_offset,32001)
        plan=d/"dump-plan.txt";plan.write_text(f"report.bin {names['session_report']:x} 128\nbind.bin {names['shared_bind_instret']:x} 8\nchecked.bin {names['shared_test_rows']:x} 4\n")
        with tempfile.NamedTemporaryFile(dir=d) as f:
            f.write(img);f.flush();cmd=[r/"reference-tools/reference-runner",reference,f.name,d,"builtin","50000000","220",plan,"1"]
            with (d/"run.log").open("wb") as log:proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=240)
        run=json.loads((d/"reference-result.json").read_bytes());rep=struct.unpack("<16Q",(d/"report.bin").read_bytes())
        bind,=struct.unpack("<Q",(d/"bind.bin").read_bytes());checked,=struct.unpack("<I",(d/"checked.bin").read_bytes())
        if case.startswith("corrupt"):
            valid=run["reason"]=="bad_trap" and run["halt_ret"]==(5 if case=="corrupt_logit" else 1) and rep[0]==0
        else:
            valid=(proc.returncode==0 and run["reason"]=="good_trap" and rep[0]==5 and rep[6:11]==(1,)*5 and
                   rep[12]==len(gold) and checked==len(chosen) and all(rep[1:6]))
        if not valid or run["halt_pc"]!=names["session_trap"]:raise ValueError(f"{case} failed: {run}, {rep}, {checked}")
        trials[case]=dict(trap=run["reason"],halt=run["halt_ret"],image_sha256=sha(img),bind_instret=bind,embedding_rows=checked,
                          per_forward=rep[1:6],flags=rep[6:11],compared=rep[12])
    result=dict(elf_sha256=sha(elf.read_bytes()),model=model,weight_sha256=CHECKPOINT_SHA,source=SOURCE,
                upstream_sources=pins,embedding_ids=chosen.tolist(),independent_gold_sha256=sha(gold),trials=trials)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print([(k,v["bind_instret"],v["per_forward"]) for k,v in trials.items() if not v["halt"]])


if __name__=="__main__":main()
