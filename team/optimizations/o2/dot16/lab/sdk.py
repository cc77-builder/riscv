"""Build an opt-in C8 archive. Prove each selected leaf matches a timed ELF."""
import argparse
import json
import os
from pathlib import Path
from random import Random
import shutil
import struct
import subprocess
import zipfile
from bundle import verify
from common import CC,HERE,HASHES,REF_RUNNER,digest,fixture,link,pin,require,run_ref,save,sha

LEGACY={
    "include/config_reuse_gemv.h":"d6cbdadb8ed601e1ccd4d308970111588c5fe7e10098b821625630e2b5360be9",
    "include/selected_gemv_c8.h":"1563cace464d589e491132a2bf0f9b8a88314399712112fe8bdbf0d949313926",
    "libxs_gemv_c8.a":"92c8941d440f55b1ebf824b0a937a17648f4a769dfe62de6a53b47054369dc28",
    "CONTRACT.md":"4532cd1365b1436660df3207f265853f7d8a8f253b8b9765ae96cef947651941",
}
RVV="config_reuse_gemv_8x32_reuse_rvv"
LEAVES={"xs_c8_fast_8x32":"lab_c8_offset","xs_c8_fast16_8x32":"lab_c8_dot16",RVV:RVV}
ARCH=["-march=rv64gcv","-mabi=lp64d","-mno-relax"]


def vectors():
    # Probe all 32 x 32 combinations of the weight and activation positions.
    # Distinct row markers detect lane permutation. Both signs are covered.
    for i in range(32):
        for j in range(32):
            for x in (-128,127):
                a=[0]*288
                for k,z in enumerate([-128,127,61,-47,1,-1,32,-11]):
                    a[32*k+i]=z
                a[256+j]=x
                yield a
    for k in range(8):
        for j in range(32):
            a=[0]*256+[-128]*32
            a[k*32+j]=-128
            yield a
    for x in (-128,0,127):
        for w in (-128,0,127):
            yield [w]*256+[x]*32
    rng=Random(5419)
    for _ in range(128):
        yield [rng.randrange(-128,128) for _ in range(288)]


def gold(out):
    data,answers=bytearray(),bytearray()
    for a in vectors():
        data.extend(x&255 for x in a)
        for r in range(8):
            y=sum(a[32*r+i]*a[256+i] for i in range(32))
            answers.extend(struct.pack("<i12x",y))
    require(len(data)==2441*288 and len(answers)==2441*128,"Test vector count")
    (out/"vectors.bin").write_bytes(data)
    (out/"answers.bin").write_bytes(answers)
    return dict(trials=len(data)//288,inputs=sha(data),answers=sha(answers))


def assemble(root,sdk):
    (sdk/"include").mkdir()
    (sdk/"src").mkdir()
    (sdk/"lib").mkdir()
    for name,h in LEGACY.items():
        dst=sdk/"lib" if name.endswith(".a") else sdk
        shutil.copyfile(pin(root/"c8"/name,h),dst/name)
    for name,dst in [("xs_c8_fast.h","include/xs_c8_fast.h"),("C8快速库.md","README.md")]:
        shutil.copyfile(HERE/name,sdk/dst)
    objects=[]
    for basename,label in (("c8_dot8.S","xs_c8_fast_8x32"),("c8.S","xs_c8_fast16_8x32")):
        # Leave the rejected slide experiment out of the shipped object.
        src=(HERE/basename).read_text().replace("gemv lab_c8_slide,1\n","")
        src=src.replace(LEAVES[label],label)
        (sdk/"src"/basename).write_text(src)
        obj=basename[:-2]+".o"
        subprocess.run([CC+"gcc",*ARCH,"-c","src/"+basename,"-o",obj],cwd=sdk,check=True)
        objects.append(obj)
    lib="lib/libxs_c8_fast.a"
    subprocess.run([CC+"ar","rcsD",lib,*objects],cwd=sdk,check=True)
    contents=subprocess.check_output([CC+"ar","t",lib],cwd=sdk,text=True).splitlines()
    require(contents==objects,"Archive order")
    exports=subprocess.check_output([CC+"nm","-g","--defined-only",lib],cwd=sdk,text=True)
    require(sorted(s.split()[-1] for s in exports.splitlines() if " T " in s)==
            sorted(set(LEAVES)-{RVV}),"Unexpected library symbol")
    # Check the snippet distributed to users in each preprocessor mode.
    snippet=(sdk/"README.md").read_text().split("```c\n")[1].split("```")[0]
    (sdk/"src/example.c").write_text(snippet)
    for flag,target in ((None,"xs_c8_fast_8x32"),("0","xs_c8_fast_8x32"),("1",RVV),("2",None)):
        args=[CC+"gcc",*ARCH,"-std=c11","-ffreestanding","-Wall","-Werror","-Iinclude"]
        if flag is not None:
            args.append("-DXS_C8_GEMV_FORCE_RVV="+flag)
        check=subprocess.run([*args,"-c","src/example.c","-o","sample.o"],cwd=sdk,
                             stderr=subprocess.PIPE,text=True)
        if target is None:
            require(check.returncode!=0 and "must expand to the literal" in check.stderr,
                    "Invalid selection was accepted")
        else:
            require(check.returncode==0,check.stderr)
            refs=subprocess.check_output([CC+"nm","-u","sample.o"],cwd=sdk,text=True)
            require(refs.split()==["U",target],"Sample did not call the documented function")


def leaf(elf,binary,name):
    symbols=subprocess.check_output([CC+"nm","-S","--defined-only",elf],text=True)
    symbol,=[s.split() for s in symbols.splitlines() if s.split()[-1:]==[name]]
    addr,size=int(symbol[0],16)-0x80000000,int(symbol[1],16)
    require(symbol[2]=="T" and addr>=0 and size>0 and addr+size<=binary.stat().st_size,"ELF extent")
    with binary.open("rb") as f:
        f.seek(addr)
        return f.read(size)


def client(root,out,sdk,key,w,force,n,known):
    p=out/key
    p.mkdir()
    fixture(p,{"vectors":out/"vectors.bin","answers":out/"answers.bin"})
    args=["-I"+str(sdk/"include"),"-DTRIALS="+str(n),"-DUSE_WIDE="+str(w)]
    if force:
        args.append("-DXS_C8_GEMV_FORCE_RVV=1")
    nm=link(root,p,[HERE/"sdk_test.c",p/"fixture.S",sdk/"lib/libxs_c8_fast.a",
                    sdk/"lib/libxs_gemv_c8.a"],args)
    wanted=RVV if force else ("xs_c8_fast16_8x32" if w else "xs_c8_fast_8x32")
    require(set(LEAVES).intersection(nm)=={wanted},"Wrong library member")
    elf,binary=p/"guest.elf",p/"guest.bin"
    code=leaf(elf,binary,wanted)
    require(code==known[wanted],"Linked code differs from the measured leaf")
    data=bytearray(binary.read_bytes())
    trial=run_ref(root,p/"run",data,nm,1,max_calls=90000000)
    require(trial["records"]==[(n,8,7,w,force,0,0,0,0,0,0,0)],"Guest report")
    faults=[]
    # Flip a result bit in the first row and an upper slot bit in the last.
    for pos in [0,127]:
        i=nm["answers"]-nm["_start"]+pos
        data[i]^=1
        result=run_ref(root,p/f"flip-{pos}",data,nm,1,13)
        data[i]^=1
        faults.append(dict(byte=pos,reason=result["reason"],code=result["code"]))
    execution=json.loads((p/"run/reference-result.json").read_text())
    del execution["elapsed_seconds"]  # Host runtime is not part of the instruction or cycle evidence.
    return dict(symbol=wanted,code=sha(code),bytes=len(code),elf=digest(elf),test=trial,
                faults=faults,execution=execution)


def package(out,dest,receipt):
    archive=dest.with_suffix(".zip")
    require(not archive.exists() and not dest.with_suffix(".json").exists(),"Use an empty destination")
    files={str(p.relative_to(out/"sdk")):p.read_bytes() for p in sorted((out/"sdk").rglob("*"))
           if p.is_file() and p.suffix!=".o"}
    files["validation.json"]=(out/"validation.json").read_bytes()
    with zipfile.ZipFile(archive,"x") as z:
        for name,data in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(name),data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
    with zipfile.ZipFile(archive) as z:
        require(z.namelist()==sorted(files) and all(data==z.read(k) for k,data in files.items()),"SDK content")
    save(dest.with_suffix(".json"),dict(**receipt,sha256=digest(archive),files={k:sha(v) for k,v in files.items()}))


def build(root,out,dest):
    require((root/"exclusive").is_file() and 1<=len(os.sched_getaffinity(0))<=4,"Exclusive mode")
    out.mkdir()
    sdk=out/"sdk"
    sdk.mkdir()
    summary=verify(HERE/"evidence/c8-expanded")
    require(summary["bundle"]["build"]=="c8-04","Wrong benchmark")
    with zipfile.ZipFile(HERE/"evidence/c8-expanded.zip") as z:
        for name in ("guest.elf","guest.bin"):
            (out/name).write_bytes(z.read("c8-04/"+name))
    known={key:leaf(out/"guest.elf",out/"guest.bin",old) for key,old in LEAVES.items()}
    assemble(root,sdk)
    data=gold(out)
    tests={}
    for key,w,f in (("dot8",0,0),("dot16",1,0),("rvv8",0,1),("rvv16",1,1)):
        tests[key]=client(root,out,sdk,key,w,f,data["trials"],known)
        print(key,tests[key]["bytes"],tests[key]["test"]["retired"],flush=True)
    result=dict(status="MEASURED_LEAF_BYTES_AND_NEMU_PASS",basis=summary["elf"],
                benchmark_archive=summary["bundle"]["sha256"],runner=REF_RUNNER,reference=HASHES["reference.so"],
                compiler=digest(Path(shutil.which(CC+"gcc"))),checks=tests,**data,
                test=digest(HERE/"sdk_test.c"),script=digest(Path(__file__)))
    save(out/"validation.json",result)
    package(out,dest,result)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("stem",type=Path)
    a=ap.parse_args()
    build(Path.cwd(),a.out.resolve(),a.stem.resolve())
