"""Package both verified model libraries. Re-link and test clients from the extracted kit."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import zipfile
from common import HERE,SRC,REF8,HASHES,REF_RUNNER,GOLD,digest,pin,require,sha,save,symbols,model_ref
from stock_check import dot_words


def load(p):
    return json.loads(p.read_text())


def verify(root,kit,work,name,model,klib,gold):
    out=work/name
    subprocess.run([sys.executable,"-B",kit/"build_demo.py",name,model,out,"--klib",klib],check=True)
    elf=out/"demo.elf"
    nm=symbols(elf)
    require(nm["compact_model"]%64==0 and nm["compact_end"]-nm["compact_model"]==model.stat().st_size,
            "Model address")
    with (out/"demo.bin").open("rb") as f:
        f.seek(nm["compact_model"]-nm["_start"])
        require(f.read(model.stat().st_size)==model.read_bytes(),"Model in client")
    if name=="dot8":
        subprocess.run(["riscv64-linux-gnu-objcopy","-O","binary","-j",".text",elf,out/"text.bin"],check=True)
        program=(out/"text.bin").read_bytes()
        require(len(dot_words(program))==64,"Demo uses a different instruction set")
    ref=REF8 if name=="dot8" else HASHES["reference.so"]
    spec=out/"plan"
    head=nm["demo_work"]
    spec.write_text(f"result.bin {nm['demo_result']:x} 24\nwork.bin {head:x} 14244\n"
                    f"scores.bin {head+14244+6144:x} 128000\nkv.bin {nm['demo_kv']:x} 27648\n")
    runner=pin(root/"reference-tools/reference-runner",REF_RUNNER)
    with (out/"run.log").open("xb") as log:
        subprocess.run([runner,model_ref(root,ref),out/"demo.bin",out,"builtin","35000000","180",spec,"1"],
                       stdout=log,stderr=subprocess.STDOUT,timeout=200,check=True)
    result=load(out/"reference-result.json")
    require(result["reason"]=="good_trap" and result["halt_pc"]==nm["session_trap"]
            and result["halt_ret"]==0 and not result["xiangshan_cycles_measured"],"Unexpected exit")
    # Zero-based request 2 in the upstream trace is session A at position 1.
    target=gold[2*156092:2*156092+169940]
    scores=target[14244:142244]
    fields=struct.unpack("<32000f",scores)
    pick=max(range(32000),key=fields.__getitem__)
    bits,=struct.unpack_from("<I",scores,4*pick)
    obs=struct.unpack("<6I",(out/"result.bin").read_bytes())
    require(obs[:2]==(pick,bits) and 0<obs[2]<=32000 and obs[3:]==(2,2,27648),"Winner or capacity")
    expected=[[],[]]
    at=142244
    for _ in range(6):
        at+=8  # the two active attention scores are outside this dump
        for slab in expected:
            slab.append(target[at:at+2304])
            at+=2304
    require(at==len(target),"Gold interval")
    for key,truth in (("kv",b"".join(expected[0]+expected[1])),("scores",scores),("work",target[:14244])):
        require((out/(key+".bin")).read_bytes()==truth,key+" differs from upstream")
    print(name,obs,flush=True)
    return dict(elf=digest(elf),image=digest(out/"demo.bin"),reference=ref,report=obs,
                compared=14244+128000+27648,retired=result["retired"],
                outputs={k:digest(out/(k+".bin")) for k in ("result","kv","scores","work")})


def review(folder,proof=None):
    """Check the released libraries against independent application runs."""
    a=load(folder/"stock8.json")
    b=load(folder/"segment-check.json")["after"]
    if proof is None:
        proof=load(folder/"model-kit.json")
    require(proof["model"]==a["model"]==b["model"] and proof["gold"]==GOLD
            and proof["runner"]==REF_RUNNER,"Kit inputs")
    with zipfile.ZipFile(pin(folder/"model-kit.zip",proof["sha256"])) as z:
        files=proof["files"]
        require(z.namelist()==sorted(files) and all(sha(z.read(f))==h for f,h in files.items()),
                "Kit contents")
        manifest=json.loads(z.read("manifest.json"))
        require(manifest["model"]==a["model"] and manifest["model_bytes"]==12370948 and
                manifest["format"]=="XSQRS001" and
                manifest["files"]=={k:v for k,v in files.items() if k!="manifest.json"},
                "Kit manifest")
        for member,src in (("model_demo.c","model_demo.c"),("build_demo.py","build_demo.py"),
                           ("README.md","模型库说明.md")):
            require(z.read(member).decode()==(HERE/src).read_text(),"Different kit example")
    tests=proof["tests"]
    require(set(tests)=={"dot8","dot16"} and tests["dot8"]["outputs"]==tests["dot16"]["outputs"]
            and tests["dot8"]["image"]!=tests["dot16"]["image"],"Kit applications")
    for name,source,ref in (("dot8",a,REF8),("dot16",b,HASHES["reference.so"])):
        t=tests[name]
        greedy=source["trials"]["greedy"]
        values=[greedy[k][2] for k in ("winners","score_bits","rows")]+[2,2,27648]
        require(files[name+"/libvdot.a"]==source["library"] and t["reference"]==ref and
                t["report"]==values and t["compared"]==14244+128000+27648 and
                set(t["outputs"])=={"result","scores","kv","work"} and
                t["outputs"]["result"]==sha(struct.pack("<6I",*values)),"Kit result "+name)


def package(root,stock,extended,work,stem):
    work.mkdir()
    a=load(HERE/"evidence/stock8.json")
    b=load(HERE/"evidence/segment-check.json")["after"]
    model=pin(stock/"model.bin",a["model"])
    require(a["model"]==b["model"]==digest(extended/"model.bin"),"Different weight bundles")
    gold=pin(root/"screen/gold.bin",GOLD).read_bytes()
    sources={"dot8/libvdot.a":pin(stock/"libvdot.a",a["library"]),
             "dot16/libvdot.a":pin(extended/"libvdot.a",b["library"]),
             "entry.S":SRC/"session_kv/entry.S","include/session.h":SRC/"session_kv/session.h",
             "include/vdot_final.h":stock/"vdot_final.h","probe.ld":stock/"probe.ld",
             "model_demo.c":HERE/"model_demo.c","build_demo.py":HERE/"build_demo.py",
             "README.md":HERE/"模型库说明.md"}
    for f in ("vdot_final.h","probe.ld"):
        require(digest(stock/f)==digest(extended/f),"Incompatible interface")
    inputs=load(root/"base/input-hashes.json")
    path,=[s for s in inputs if s.endswith("/klib-riscv64-xs.a")]
    klib=pin(Path(path),inputs[path])
    metadata=dict(files={k:digest(v) for k,v in sources.items()},klib=inputs[path],
                  model=a["model"],model_bytes=model.stat().st_size,format="XSQRS001")
    save(work/"manifest.json",metadata)
    sources["manifest.json"]=work/"manifest.json"
    archive=work/"kit.zip"
    with zipfile.ZipFile(archive,"x") as z:
        for k,p in sorted(sources.items()):
            z.writestr(zipfile.ZipInfo(k),p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
    kit=work/"kit"
    kit.mkdir()
    with zipfile.ZipFile(archive) as z:
        require(z.namelist()==sorted(sources) and not z.testzip(),"Unexpected files")
        for k,p in sources.items():
            pin(Path(z.extract(k,kit)),digest(p))
    trials={name:verify(root,kit,work,name,model,klib,gold) for name in ("dot8","dot16")}
    require(trials["dot8"]["outputs"]==trials["dot16"]["outputs"],"ISA outputs disagree")
    dest=stem.with_suffix(".zip")
    require(not dest.exists() and not stem.with_suffix(".json").exists(),"Fresh destination")
    with dest.open("xb") as f:
        f.write(archive.read_bytes())
    save(stem.with_suffix(".json"),dict(tests=trials,runner=REF_RUNNER,gold=GOLD,model=a["model"],
                 sha256=digest(dest),files={k:digest(v) for k,v in sources.items()}))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("stock","extended","work","stem"):
        ap.add_argument(name,type=Path)
    a=ap.parse_args()
    package(Path.cwd(),a.stock.resolve(),a.extended.resolve(),a.work.resolve(),a.stem.resolve())
