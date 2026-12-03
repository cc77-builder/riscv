"""Build the deployable RV64 library, model and example from a qualified compact source build."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from build_forward import replace_once
from greedy_bound.trained_screen import CHECKPOINT_SHA,convert
from reference_forward import symbols
from reuse_oracle import compile_upstream
from session_kv.rv64 import link_consumer
from small_layout.shared_model import encode
from study_forward import class_kernel


def digest(data):return sha256(data).hexdigest()


def prepare(build,out,check=False):
    if not json.loads((build/"build-result.json").read_bytes()).get("ordered_softmax"):
        raise ValueError("Ordered-attention consumer required")
    base=(build/"source/consumer.c").read_text()
    (out/"shared_base.c").write_text(replace_once(base,'#include "compact_init.inc"','#include "shared_init.inc"'))
    shutil.copyfile(HERE.parent/"small_embedding/compact_init.inc",out/"shared_init.inc")
    source=('#define FINAL_SHARED_MODEL 1\n#define research_decode_embedding shared_decode_embedding\n'
            '#include "shared_base.c"\n#undef research_decode_embedding\n#include "compact_session.inc"\n')
    if check:source+='#include "check_fields.inc"\n'
    source+='#include "shared_consumer.inc"\n#include "final_decode.inc"\n'
    source+='#include "anchor_target.inc"\n' if check else '#include "final_api.inc"\n'
    (out/"probe.c").write_text(source)
    original=(HERE.parent.parent/"whole2/packed-ws/packed.S").read_text()
    kernel=class_kernel(original,"q288_dot16_whole8_narrow_packed_ws","shared_dense_kernel",36)
    (out/"dense.S").write_text(".option norvc\n.option norelax\n.text\n"+replace_once(kernel,"  li t2, 36","  ld t2, 48(a0)"))
    return [out/"dense.S",HERE/"shared_rows.S",build/"objects/attention_softmax.o"],[HERE,HERE.parent/"greedy_bound"]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("build","checkpoint","git_dir","out"):ap.add_argument(k,type=Path)
    a=ap.parse_args();out=a.out.resolve();out.mkdir();b=a.build.resolve()
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        tmp=Path(scratch);raw=convert(a.checkpoint,tmp/"gs32.bin");p=tmp/"raw.bin";p.write_bytes(raw)
        payload,metadata=encode(p,bounded=True)
        host,_=compile_upstream(a.git_dir,tmp,HERE.parent/"attention/trained_head.c")
        trace=subprocess.check_output([host,tmp/"gs32.bin","256"])
        if len(trace)!=3691424+8*256:raise ValueError("Incomplete independent prompt")
    (out/"model.bin").write_bytes(payload)
    (out/"prompt.bin").write_bytes(trace[:256*4])
    (out/"fixture.S").write_text('.section .rodata,"a"\n.balign 64\n.global compact_model,compact_end,prompt_tokens\n'
            'compact_model:\n.incbin "model.bin"\ncompact_end:\n.balign 4\nprompt_tokens:\n.incbin "prompt.bin"\n'
            '.section .note.GNU-stack,"",@progbits\n')
    extra,includes=prepare(b,out)
    elf=link_consumer(b,out,HERE/"final_app.c",extra=["-I"+str(HERE),"-I"+str(HERE.parent/"session_kv"),*extra],include_dirs=includes)
    sym=symbols(elf)
    if sym["compact_end"]-sym["compact_model"]!=len(payload) or "session_gold" in sym:raise ValueError("Unexpected deployable layout")
    cmd=["riscv64-linux-gnu-gcc","-march=rv64gcv","-mabi=lp64d","-c"]
    for p in extra[:2]:subprocess.run([*cmd,p,"-o",out/(p.stem+".o")],check=True)
    deps=json.loads((b/"commands.json").read_bytes())[1][6:]
    obj=[out/"session-core.o",out/"dense.o",out/"shared_rows.o",*deps,
         *[b/"objects"/name for name in ("attention_scores.o","attention_values.o","attention_softmax.o","decode.o","packed.o")]]
    subprocess.run(["riscv64-linux-gnu-ld","-r","--gc-sections","-u","vdot_bind","-u","vdot_step",*obj,"-o",out/"vdot.o"],check=True)
    subprocess.run(["riscv64-linux-gnu-objcopy","--strip-debug",out/"vdot.o"],check=True)
    subprocess.run(["riscv64-linux-gnu-ar","rcsD",out/"libvdot.a",out/"vdot.o"],check=True)
    # Relink the actual sample strictly through the public archive and compare its output in the independent run.
    frozen=json.loads((b/"input-hashes.json").read_bytes())
    klib,=[Path(p) for p in frozen if p.endswith("/klib-riscv64-xs.a")]
    math=Path("/usr/riscv64-linux-gnu/lib/libm.a")
    link=["riscv64-linux-gnu-gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-ffp-contract=off",
          "-ffreestanding","-fno-builtin","-fno-stack-protector","-nostdlib","-static","-no-pie",
          "-Wl,--gc-sections,--build-id=none,--no-relax,-T,probe.ld","-I"+str(HERE),"-I"+str(HERE.parent/"session_kv"),
          HERE.parent/"session_kv/entry.S",HERE/"final_app.c","fixture.S","libvdot.a",klib,math,"-lgcc","-o","vdot.elf"]
    subprocess.run(link,cwd=out,check=True)
    subprocess.run(["riscv64-linux-gnu-objcopy","--strip-debug",out/"vdot.elf"],check=True)
    subprocess.run(["riscv64-linux-gnu-objcopy","-O","binary",out/"vdot.elf",out/"vdot.bin"],check=True)
    nm=symbols(out/"vdot.elf")
    if nm["compact_end"]-nm["compact_model"]!=len(payload) or any(k in nm for k in ("session_gold","fixture_gold","target_guarded")):
        raise ValueError("Oracle or dead storage entered the deployed artifact")
    offset=nm["compact_model"]-nm["_start"]
    if (out/"vdot.bin").read_bytes()[offset:offset+len(payload)]!=payload:raise ValueError("Deployed model changed")
    files=["model.bin","libvdot.a","vdot.elf","vdot.bin"]
    metadata.update(files={n:dict(bytes=(out/n).stat().st_size,sha256=digest((out/n).read_bytes())) for n in files},
                    fp32_sha256=CHECKPOINT_SHA,example_tokens_sha256=digest((out/"prompt.bin").read_bytes()))
    (out/"result.json").write_text(json.dumps(metadata,indent=2)+"\n")
    print(metadata["files"])


if __name__=="__main__":main()
