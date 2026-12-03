"""Link a standalone trained-model session consumer and audit its actual writable memory."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.trained_screen import CHECKPOINT_SHA,SOURCE,convert
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import compile_upstream
from small_embedding.pack_raw import write_model
from small_layout.pilot import LINKER


def sha(data):return sha256(data).hexdigest()


def link_consumer(b,out,target,extra=(),include_dirs=(),libraries=()):
    """Link the supplied probe.c and fixture.S against the frozen compact consumer build."""
    prefix="riscv64-linux-gnu-"
    (out/"probe.ld").write_text(LINKER)
    commands=json.loads((b/"commands.json").read_bytes())
    cmd=commands[0].copy()
    if Path(cmd[-1])!=b/"source/consumer.c" or Path(cmd[-2])!=b/"consumer-core.o":raise ValueError("Unexpected compiler invocation")
    cmd[-2:]=[str(out/"session-core.o"),str(out/"probe.c")]
    for inc in (HERE,*include_dirs):cmd.insert(cmd.index("-c"),"-I"+str(inc))
    with (out/"compile.log").open("wb") as f:subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,check=True)
    deps=list(map(Path,commands[1][6:]))
    if not deps or any(not p.is_relative_to(b) for p in deps):raise ValueError("Unexpected consumer object list")
    deps.extend(b/"objects"/n for n in ("attention_scores.o","attention_values.o","decode.o","packed.o"))
    frozen=json.loads((b/"input-hashes.json").read_bytes())
    klib,=[Path(p) for p in frozen if p.endswith("/klib-riscv64-xs.a")]
    math=Path("/usr/riscv64-linux-gnu/lib/libm.a")
    for p in (math,klib):
        if sha(p.read_bytes())!=frozen[str(p)]:raise ValueError(p)
    cmd=[prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-ffreestanding","-fno-builtin","-fno-stack-protector",
         "-ffp-contract=off","-nostdlib","-static","-no-pie","-Wl,--gc-sections,--build-id=none,--no-relax,-T,probe.ld,-Map,probe.map",
         *extra,HERE/"entry.S",target,out/"session-core.o",*deps,
         "fixture.S",*libraries,klib,math,"-lgcc","-o","session.elf"]
    with (out/"link.log").open("wb") as f:subprocess.run(cmd,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True)
    elf=out/"session.elf";subprocess.run([prefix+"objcopy","-O","binary",elf,out/"session.bin"],check=True)
    return elf


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("git_dir","root","checkpoint","build","out"):ap.add_argument(n,type=Path)
    ap.add_argument("--growth",action="store_true",help="grow two initially one-token sessions during the interleaved trace")
    a=ap.parse_args();r=a.root.resolve();b=a.build.resolve();out=a.out.resolve();out.mkdir()
    manifest=json.loads((b/"build-result.json").read_bytes())
    if not manifest["known_prompt_last_layer_kv"] or sha((b/"first-forward-w2np.elf").read_bytes())!=manifest["elf"]:
        raise ValueError("Expected qualified compact forward")
    ref=r/"inputs/reference.so";prefix="riscv64-linux-gnu-"
    if sha(ref.read_bytes())!=HASHES["reference.so"]:raise ValueError("Reference identity")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);v2=tmp/"gs32.bin";raw=convert(a.checkpoint,v2)
        raw_file=tmp/"weights.bin";raw_file.write_bytes(raw)
        with (out/"model.bin").open("w+b") as stream:write_model(raw_file,stream)
        exe,pins=compile_upstream(a.git_dir,tmp,HERE/"pilot.c")
        with (out/"upstream.log").open("wb") as f:subprocess.run([exe,v2,out/"gold.bin"],stdout=f,check=True)
    (out/"fixture.S").write_text('.section .rodata,"a"\n.balign 64\n.global compact_model,compact_end\n'
                  'compact_model:\n.incbin "model.bin"\ncompact_end:\n.balign 64\n.global session_gold,session_gold_end\n'
                  'session_gold:\n.incbin "gold.bin"\nsession_gold_end:\n.section .note.GNU-stack,"",@progbits\n')
    (out/"probe.c").write_text('#include "consumer.c"\n#include "compact_session.inc"\n#include "check_fields.inc"\n')
    elf=link_consumer(b,out,HERE/"target.c",extra=["-DSESSION_GROW_TEST"] if a.growth else [])
    names=symbols(elf);image=(out/"session.bin").read_bytes()
    size=subprocess.check_output([prefix+"size","-A",elf],text=True)
    (out/"sections.txt").write_text(size)
    sections={t[0]:int(t[1]) for line in size.splitlines() if len(t:=line.split())==3 and t[0].startswith(".") and t[1].isdigit()}
    bss=sum(v for k,v in sections.items() if k.startswith((".bss",".sbss",".tbss")))
    if bss>=320000 or "target_guarded" in names:raise ValueError("Linked image retains a full-size hidden state")
    gold=(out/"gold.bin").read_bytes();model=(out/"model.bin").read_bytes()
    for name,blob in (("session_gold",gold),("compact_model",model)):
        at=names[name]-names["_start"]
        if image[at:at+len(blob)]!=blob:raise ValueError("Linked fixture mismatch")
    trials={}
    for negative in (False,True):
        dest=out/("corrupt_gold" if negative else "positive");dest.mkdir()
        guest=bytearray(image)
        if negative:guest[names["session_gold"]-names["_start"]]^=1
        plan=dest/"dump-plan.txt";plan.write_text(f"session-report.bin {names['session_report']:x} 128\n")
        with tempfile.NamedTemporaryFile(dir=dest) as f:
            f.write(guest);f.flush()
            args=[r/"reference-tools/reference-runner",ref,f.name,dest,"builtin","40000000","180",plan,"1"]
            with (dest/"run.log").open("wb") as log:proc=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=190)
        run=json.loads((dest/"reference-result.json").read_bytes())
        rep=struct.unpack("<16Q",(dest/"session-report.bin").read_bytes())
        expected=(run["reason"]=="bad_trap" and run["halt_ret"]==5 and rep[0]==0) if negative else (
            proc.returncode==0 and run["reason"]=="good_trap" and rep[0]==5 and all(rep[1:6]) and
            rep[6:11]==(1,)*5 and rep[11]==217556 and rep[12]==len(gold))
        if not expected or run["halt_pc"]!=names["session_trap"]:raise ValueError(f"Unexpected session result {run}, {rep}")
        if a.growth and not negative and not all(rep[13:16]):raise ValueError("Missing three successful growth windows")
        trials[dest.name]=dict(image_sha256=sha(guest),report=rep,trap=run["reason"],exit_reason=run["halt_ret"])
    data=dict(source=SOURCE,fp32_sha256=CHECKPOINT_SHA,gs32_sha256=sha(raw),compact_sha256=sha(model),
              upstream_sources=pins,gold_sha256=sha(gold),compared_bytes=len(gold),elf=sha(elf.read_bytes()),baseline=manifest["elf"],
              sections=sections,linked_bss_bytes=bss,worker_and_sessions_bytes=217556,fixed_state_bytes=2*3691424,trials=trials,
              growing=a.growth,peak_extra_old_storage=13824 if a.growth else 0)
    (out/"result.json").write_text(json.dumps(data,indent=2)+"\n");print(json.dumps(dict(bss=bss,compared=len(gold),trials=trials)))


if __name__=="__main__":main()
