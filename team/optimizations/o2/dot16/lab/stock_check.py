"""Prove that the final application only uses dot8, then replay it on the 0f reference."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile
from common import CC,HERE,GOLD,HASHES,REF8,REF_RUNNER,digest,pin,require,save,sha,symbols
from stock8 import group


def dot_words(code):
    # Decode instruction lengths, including compressed instructions. Do not
    # scan arbitrary aligned words in constants or in the quantized model.
    pos=0
    result=[]
    while pos<len(code):
        low,=struct.unpack_from("<H",code,pos)
        n=2 if low&3!=3 else 4
        require((low&31)!=31 and pos+n<=len(code),"Unsupported RV64 instruction length")
        if n==4:
            v,=struct.unpack_from("<I",code,pos)
            if v&127 in (11,43,91,123):
                require(v&0xfe00707f==0x0200000b,f"Unexpected custom opcode {v:08x}")
                result.append((pos,v))
        pos+=n
    return result


def text(probe):
    elf=probe/"probe.elf"
    sections=subprocess.check_output([CC+"objdump","-h",elf],text=True).splitlines()
    code,=[sections[i-1].split() for i,s in enumerate(sections) if "CODE" in s]
    require(code[1]==".text" and int(code[3],16)==int(code[4],16)==0x80000000,"Linked program base")
    n=int(code[2],16)
    with elf.open("rb") as f:
        f.seek(int(code[5],16))
        program=f.read(n)
    with (probe/"probe.bin").open("rb") as f:
        require(len(program)==n and f.read(n)==program,"Raw code differs from ELF")
    sy=symbols(elf)
    words=dot_words(program)
    wanted=[int(line.split()[1],16) for line in group() if line.startswith(".word")]
    require(len(words)==64 and [v for _,v in words]==wanted*2,"Two tiled kernels only")
    symbols_with_size=subprocess.check_output([CC+"nm","-S","--defined-only",elf],text=True).splitlines()
    for label,chunk in (("shared_dense_kernel",words[:32]),("stock8_w2",words[32:])):
        entry,=[v.split() for v in symbols_with_size if v.split()[-1:]==[label]]
        lo=sy[label]-sy["_start"]
        require(entry[2]=="T" and all(lo<=p and p+4<=lo+int(entry[1],16) for p,v in chunk),
                "Dot outside tiled loop")
    # A full-width dot is illegal on 0f. The binary scanner must detect
    # even one such instruction, independently of branch coverage.
    bad=bytearray(program)
    struct.pack_into("<I",bad,words[-1][0],words[-1][1]^0x0c000000)
    try:
        dot_words(bad)
    except ValueError as e:
        require("Unexpected custom opcode" in str(e),"Wrong negative")
    else:
        raise ValueError("Accepted a dot16")
    return program,dict(dot8_sites=len(words),dot16_sites=0,mutation_rejected=True,
                         bytes=n,sha256=sha(program),locations=[p for p,v in words])


def check(root,delivery,probe,out,stem):
    from segment_check import probes
    out.mkdir()
    oracle=pin(root/"screen/gold.bin",GOLD).read_bytes()
    receipt=probes(root,probe,delivery,oracle)
    baseline=json.loads((HERE/"evidence/segment-check.json").read_text())["after"]
    require(receipt["model"]==baseline["model"] and
            json.loads((delivery/"result.json").read_text())["isa"]=="dot8","Model/ISA mismatch")
    program,scan=text(probe)
    sy=symbols(probe/"probe.elf")
    ref=pin(root/"ref8/reference/build/riscv64-nemu-interpreter-so",REF8)
    runner=pin(root/"reference-tools/reference-runner",REF_RUNNER)
    pin(root/"inputs/reference.so",HASHES["reference.so"])
    payload={"program.bin":program,"dense.S":(delivery/"dense.S").read_bytes(),
             "probe.json":(probe/"result.json").read_bytes()}
    for mode,name in enumerate(("all","greedy"),1):
        old=baseline["trials"][name]
        trial=receipt["trials"][name]
        require(all(trial[k]==old[k] for k in ("winners","score_bits","rows","trace_sha256","compared_bytes")),
                "Different model outputs")
        dest=out/name
        dest.mkdir()
        image=bytearray((probe/"probe.bin").read_bytes())
        struct.pack_into("<I",image,sy["probe_mode"]-sy["_start"],mode)
        require(sha(image)==trial["image_sha256"],"Not the qualified image")
        spec=dest/"plan"
        spec.write_text(f"report.bin {sy['probe_report']:x} 192\ntrace.bin {sy['probe_trace']:x} {len(oracle)}\n")
        with tempfile.NamedTemporaryFile(dir="/dev/shm") as f,(dest/"run.log").open("xb") as log:
            f.write(image)
            f.flush()
            subprocess.run([runner,ref,f.name,dest,"builtin","55000000","220",spec,"1"],
                           check=True,stdout=log,stderr=subprocess.STDOUT,timeout=240)
        r=json.loads((dest/"reference-result.json").read_text())
        require(r["reason"]=="good_trap" and r["halt_pc"]==sy["session_trap"] and
                r["halt_ret"]==0 and not r["xiangshan_cycles_measured"],"0f reference trap")
        require((dest/"report.bin").stat().st_size==192 and (dest/"trace.bin").stat().st_size==len(oracle),
                "Truncated dumps")
        require(digest(dest/"report.bin")==trial["report"] and
                sha((dest/"trace.bin").read_bytes()[:trial["compared_bytes"]])==trial["trace_sha256"],
                "Old reference disagreement")
        trial.update(legacy_reference_result=digest(dest/"reference-result.json"),retired=r["retired"])
        for fname in ("plan","reference-result.json","report.bin"):
            payload[name+"/"+fname]=(dest/fname).read_bytes()
        print("MATCH ON 0f",name,trial["total_forward"],trial["compared_bytes"],flush=True)
    archive=stem.with_suffix(".zip")
    require(not stem.with_suffix(".json").exists(),"Fresh output required")
    with zipfile.ZipFile(archive,"x") as z:
        for k,v in sorted(payload.items()):
            z.writestr(zipfile.ZipInfo(k),v,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(archive) as z:
        require(not z.testzip() and all(z.read(k)==v for k,v in payload.items()),"Archive contents")
    save(stem.with_suffix(".json"),dict(**receipt,scan=scan,reference=REF8,runner=REF_RUNNER,
                                        gold=GOLD,sha256=digest(archive),files={k:sha(v) for k,v in payload.items()}))


def check_records(data,proof,oracle):
    meta=data["meta"]
    require(data["reference"]==proof["reference"]==REF8 and data["runner"]==proof["runner"]==REF_RUNNER and
            proof["gold"]==meta["oracle"]==oracle["gold"]==GOLD,"Reference selection")
    require(meta["model"]==proof["model"]==oracle["after"]["model"] and
            meta["library"]==proof["library"] and meta["fields"]["model"]==proof["model"] and
            meta["fields"]["gold"]==GOLD and meta["dot8_only"] and meta["code"]["dot16"]==0 and
            meta["code"]["dot8"]==192,"0f-only build provenance")
    require(meta["sessions"]==[0,1,0,1,1] and meta["tokens"]==[1,31999,9038,1,7] and
            meta["positions"]==[0,0,1,1,2] and len(data["cases"])==6 and
            list(data["negatives"])==["bad_input_state","bad_last_logit","bad_kv"],"Request sequence")
    outputs=oracle["after"]["trials"]["greedy"]
    result={}
    for idx,name in enumerate(("ta","fr","stock8")):
        short,long=[data["cases"][k]["records"] for k in (name,name+"_five")]
        require(len(short)==1 and len(long)==5 and short[0][0]==idx and short[0][1:]==long[0][1:],
                "First request disagrees with first of five")
        for j,row in enumerate(long):
            require(row[:2]==[idx+3,j] and row[5]==row[4]+4 and row[4]>0 and
                    (row[3]==row[2]+4 and row[2]>0 if j==0 else row[2:4]==[0,0]) and
                    row[6:]==[1,outputs["winners"][j],outputs["score_bits"][j],32000,
                              156092+13848*meta["positions"][j],1],"0f window or checked outputs")
        result[name]=dict(first=short[0][5],setup=short[0][3],per_forward=[r[5] for r in long],
                          total=sum(r[5] for r in long),including_setup=sum(r[5]+r[3] for r in long))
    return result


def review(folder):
    root=folder/"stock8"
    proof=json.loads(root.with_suffix(".json").read_text())
    oracle=json.loads((folder/"segment-check.json").read_text())
    with zipfile.ZipFile(pin(root.with_suffix(".zip"),proof["sha256"])) as z:
        require(len(z.namelist())==len(proof["files"]) and
                all(sha(z.read(k))==v for k,v in proof["files"].items()),"Standalone proof")
        words=dot_words(z.read("program.bin"))
        require([p for p,v in words]==proof["scan"]["locations"] and
                [v for p,v in words]==[int(s.split()[1],16) for s in group() if s.startswith(".word")]*2 and
                sha(z.read("program.bin"))==proof["scan"]["sha256"],"Unexpected custom operation")
        for mode in ("all","greedy"):
            r=proof["trials"][mode]
            raw=z.read(mode+"/report.bin")
            run=z.read(mode+"/reference-result.json")
            require(sha(raw)==r["report"] and sha(run)==r["legacy_reference_result"] and
                    list(struct.unpack("<24Q",raw)[2:7])==r["per_forward"] and
                    json.loads(run)["reason"]=="good_trap" and
                    r["trace_sha256"]==oracle["after"]["trials"][mode]["trace_sha256"],"0f output")
    # bundle.verify checks the individual NEMU reports against these records.
    with zipfile.ZipFile(folder/"stock8-paired.zip") as z:
        return check_records(json.loads(z.read("bos-05/cases.json")),proof,oracle)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("delivery","probe","out","stem"):
        ap.add_argument(name,type=Path)
    a=ap.parse_args()
    check(Path.cwd(),a.delivery.resolve(),a.probe.resolve(),a.out.resolve(),a.stem.resolve())
