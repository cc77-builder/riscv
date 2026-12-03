"""Execute the delivered archive-linked RV64 image and compare live tensors with upstream."""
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
from greedy_bound.trained_screen import convert
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import compile_upstream


def digest(blob):return sha256(blob).hexdigest()


def compare(worker,kv,gold,length):
    # Upstream allocates a float scale for every coordinate; GS32 uses one in 32.
    src=dst=0;checked=bytearray()
    for count,allocated in [(288*4,288*4)]*3+[(768*4,768*4)]*2+[(288,288),(36,288*4),(768,768),(96,768*4)]+[(288*4,288*4)]*3:
        if worker[dst:dst+count]!=gold[src:src+count]:raise ValueError(f"Workspace field at {src}")
        checked.extend(worker[dst:dst+count]);src+=allocated;dst+=count
    def match(actual,expected):
        if actual!=expected:raise ValueError("Live attention, vocabulary or KV mismatch")
        checked.extend(actual)
    for h in range(6):
        at=h*256*4;match(worker[dst+at:dst+at+length*4],gold[src+at:src+at+length*4])
    src+=6*256*4;dst+=6*256*4
    match(worker[dst:dst+128000],gold[src:src+128000]);src+=128000;dst+=128000
    stride=256*288*4
    for slab in range(12):
        at=slab*stride;n=length*288*4
        match(kv[at:at+n],gold[src+at:src+at+n])
    if src+12*stride!=len(gold) or len(kv)!=12*stride or dst!=len(worker):raise ValueError("Field inventory differs")
    return len(checked),digest(checked)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("git_dir","root","checkpoint","build","out"):ap.add_argument(k,type=Path)
    ap.add_argument("--keyed",type=Path,metavar="BASE_BUILD",help="relink the public client with exact-token prefix caching")
    a=ap.parse_args();out=a.out.resolve();out.mkdir();r=a.root.resolve();b=a.build.resolve()
    manifest=json.loads((b/"result.json").read_bytes());base=(b/"vdot.bin").read_bytes()
    if digest(base)!=manifest["files"]["vdot.bin"]["sha256"] or digest((r/"inputs/reference.so").read_bytes())!=HASHES["reference.so"]:
        raise ValueError("Input mismatch")
    elf=b/"vdot.elf"
    if a.keyed:
        pins=json.loads((a.keyed/"input-hashes.json").read_bytes())
        klib,=[Path(p) for p in pins if p.endswith("/klib-riscv64-xs.a")]
        elf=out/"keyed.elf"
        if digest((b/"libvdot.a").read_bytes())!=manifest["files"]["libvdot.a"]["sha256"]:raise ValueError("Archive changed")
        subprocess.run(["riscv64-linux-gnu-gcc","-march=rv64gcv","-mabi=lp64d","-mcmodel=medany","-O2","-ffp-contract=off",
            "-ffreestanding","-fno-builtin","-fno-stack-protector","-nostdlib","-static","-no-pie","-DVDOT_KEYED_PREFIX",
            "-Wl,--gc-sections,--build-id=none,--no-relax,-T,probe.ld","-I"+str(HERE.parent/"session_kv"),"-I"+str(HERE.parent/"prefix_cache"),
            HERE.parent/"session_kv/entry.S",HERE/"final_app.c","fixture.S","libvdot.a",klib,"-lm","-lgcc","-o",elf],cwd=b,check=True)
        subprocess.run(["riscv64-linux-gnu-objcopy","-O","binary",elf,out/"keyed.bin"],check=True)
        base=(out/"keyed.bin").read_bytes()
    sym=symbols(elf);offset=lambda n:sym[n]-sym["_start"];result={}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);model=tmp/"gs32.bin";convert(a.checkpoint,model)
        host,pins=compile_upstream(a.git_dir,tmp,HERE.parent/"attention/trained_head.c")
        for n in ((12,) if a.keyed else (12,256)):
            trace=subprocess.check_output([host,model,str(n)])
            if trace[:4*n]!=base[offset("prompt_tokens"):offset("prompt_tokens")+4*n]:raise ValueError("Token trace")
            gold=trace[4*n:-4*n]
            for cap,fork in ([(0,0),(2,2)] if a.keyed else ([(0,0),(1,0),(2,2)] if n==12 else [(2,2)])):
                name=f"prompt{n}-cap{cap}-fork{fork}";d=out/name;d.mkdir();img=bytearray(base)
                for k,v in (("prompt_length",n),("initial_capacity",cap),("fork_at",fork)):
                    struct.pack_into("<I",img,offset(k),v)
                plan=d/"plan";plan.write_text(f"report.bin {sym['final_report']:x} {264*8}\nwork.bin {sym['final_worker']:x} 148388\nkv.bin {sym['final_kv']:x} {12*256*288*4}\n")
                with tempfile.NamedTemporaryFile(dir=tmp) as f:
                    f.write(img);f.flush()
                    cmd=[r/"reference-tools/reference-runner",r/"inputs/reference.so",f.name,d,"builtin","800000000","1200",plan,"1"]
                    with (d/"run.log").open("wb") as log:pr=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=1230)
                run=json.loads((d/"reference-result.json").read_bytes())
                rep=struct.unpack("<264Q",(d/"report.bin").read_bytes())
                if (pr.returncode or run["reason"]!="good_trap" or run["halt_pc"]!=sym["session_trap"] or rep[0]!=n or
                    rep[2]!=sum(rep[8:8+n]) or not all(rep[8:8+n]) or rep[4]!=manifest["bytes"]):raise ValueError((name,run,rep[:5]))
                size,h=compare((d/"work.bin").read_bytes(),(d/"kv.bin").read_bytes(),gold,n)
                if a.keyed and fork and not (rep[5] and rep[6]):raise ValueError("Missing prefix capture/restore windows")
                result[name]=dict(positions=n,flags_all=1,bind_instret=rep[1],forward_instret=rep[2],copy_instret=rep[3],
                                  capture_instret=rep[6],hit_restore_instret=rep[5],
                                  hit_plus_suffix_instret=rep[5]+sum(rep[8+fork:8+n]) if a.keyed and fork else None,
                                  live_bytes=size,live_sha256=h,canonical_full_sha256=digest(gold),trap=run["reason"],
                                  selected_image_sha256=digest(img),per_position=list(rep[8:8+n]))
    (out/"result.json").write_text(json.dumps(dict(artifact=manifest["files"],source_pins=pins,trials=result),indent=2)+"\n")
    print([(k,v["forward_instret"],v["copy_instret"],v["live_bytes"]) for k,v in result.items()])


if __name__=="__main__":main()
