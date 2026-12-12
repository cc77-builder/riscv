"""Re-read the actual counter sites, reference results, images and EMU logs."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import statistics
import struct
import subprocess
from common import CC, HASHES, REF_RUNNER, digest, pin, require, save, symbols, known_profile
from run import replay, prepare
from observer import active


def read(p):
    return json.loads(p.read_text())


def counters(elf,symbol="session_main"):
    code=subprocess.check_output([CC+"objdump","-d","--disassemble="+symbol,elf],text=True)
    rows=re.findall(r"^\s*([0-9a-f]+):\s+([0-9a-f]+)\s+(\w+)",code,re.M)
    names=[r[2] for r in rows]
    pcs=[]
    for i,(pc,word,op) in enumerate(rows):
        if op not in ("rdcycle","rdinstret"):
            continue
        require(0<i<len(rows)-1 and rows[i-1][1]==rows[i+1][1]=="0330000f",f"Missing adjacent fence at {pc}")
        start=i if (i+2<len(rows) and names[i+2] in ("rdcycle","rdinstret")) else i-2
        require(start>0 and names[start-1:start+4] in (
            ["fence","rdinstret","fence","rdcycle","fence"],
            ["fence","rdcycle","fence","rdinstret","fence"]),"Unexpected counter pair")
        require(int(pc,16)==int(rows[i-1][0],16)+4==int(rows[i+1][0],16)-4,"Non-contiguous counter site")
        pcs.append([pc,op])
    require(len(pcs)>=4 and len(pcs)%2==0,"Missing windows")
    return pcs


def image_hashes(source,data,nm):
    """Hash all selectors, UART forms and one-bit negative controls in one read.
    Fork SHA-256 state only at bytes that actually differ between the images.
    """
    size=source.stat().st_size
    origin=nm["_start"]
    sel,uart=nm["selector"]-origin,nm["uart"]-origin
    require((sel,uart)==(data["selector"],data["uart"]) and abs(sel-uart)>=4 and
            0<=min(sel,uart) and max(sel,uart)+4<=size<128<<20,"Image bounds")
    require(len(data["negatives"])>=2 and not data["negatives"].keys() & data["cases"].keys(),
            "Missing or ambiguous negative control")
    # None means flip one bit of the source. Every patch has disjoint byte ranges.
    forms=[("base",data["base"],{})]
    for name,case in data["cases"].items():
        word=struct.pack("<I",case["method"])
        forms.append(("NEMU "+name,case["image"],{sel:word}))
        forms.append(("Native "+name,case["native"],{sel:word,uart:struct.pack("<I",1)}))
    for name,case in data["negatives"].items():
        off=nm[case["symbol"]]-origin+case["offset"]
        require(0<=off<size and not any(x<=off<x+4 for x in (sel,uart)),"Mutation outside fixture")
        word=struct.pack("<I",data["cases"][case["case"]]["method"])
        forms.append(("NEMU "+name,case["image"],{off:None,sel:word}))
    groups=[(hashlib.sha256(),forms)]
    with source.open("rb") as f:
        for pos in sorted({size} | {k for _,_,patch in forms for k in patch}):
            while f.tell()<pos:
                block=f.read(min(256*1024,pos-f.tell()))
                require(block,"Truncated guest")
                for h,_ in groups:
                    h.update(block)
            if pos==size:
                require(not f.read(1),"Guest grew")
                break
            length=4 if pos in (sel,uart) else 1
            original=f.read(length)
            require(len(original)==length and (pos!=uart or original==bytes(4)),"Control field")
            children=[]
            for h,group in groups:
                by_value={}
                for form in group:
                    v=form[2].get(pos,original)
                    if v is None:
                        v=bytes([original[0]^1])
                    by_value.setdefault(v,[]).append(form)
                for value,items in by_value.items():
                    copy=h.copy()
                    copy.update(value)
                    children.append((copy,items))
            groups=children
    require(sum(len(g) for _,g in groups)==len(forms),"Missing image")
    for h,group in groups:
        for label,expected,_ in group:
            require(h.hexdigest()==expected,"Image mismatch "+label)


def check_ref(build,data):
    require(known_profile(data) and data["runner"]==REF_RUNNER,
            "Reference identities")
    elf=pin(build/"guest.elf",data["elf"])
    nm=symbols(elf)
    if data["suite"]=="gemv" and set(data["meta"]["labels"])&{"segbyte","seg64","shift8"}:
        from one_read_audit import inspect
        require(data["meta"]["access"]==inspect((build/"guest.bin").read_bytes(),nm),"GEMV inside loop")
    if data["suite"]=="ports":
        from ports import check_image
        for key,value in check_image(build/"guest.bin",nm).items():
            require(data["meta"][key]==value,"Port experiment "+key)
    if data["suite"]=="stream":
        code={name:counters(elf,f"t13_kernel_{case['method']}") for name,case in data["cases"].items()}
        for name,case in data["cases"].items():
            k=data["meta"]["kernels"][name]
            require(k["pc"]==nm[f"t13_kernel_{case['method']}"] and len(code[name])==4 and
                    k["custom"]==(0 if name.startswith("rvv") else 64) and
                    all(row[5]==k["instret"] for row in case["records"]),"Stream ELF path")
        if "rvvequal" in data["cases"]:
            from stream import memory_schedule
            for name in ("rvvequal","flat"):
                sym=f't13_kernel_{data["cases"][name]["method"]}'
                text=subprocess.check_output([CC+"objdump","-d","--disassemble="+sym,elf],text=True)
                words=[int(w,16) for w in re.findall(r"^\s*[0-9a-f]+:\s+([0-9a-f]+)\s+",text,re.M)]
                require(memory_schedule(words)==data["meta"]["matched_memory"],"ELF memory trace")
    else:
        code=counters(elf)
    origin=nm["_start"]
    require(origin==0x80000000 and nm["session_trap"]==data["trap"],"Entry/trap")
    image_hashes(build/"guest.bin",data,nm)
    for name,case in {**data["cases"],**data["negatives"]}.items():
        negative=name in data["negatives"]
        result=read(build/name/"reference-result.json")
        require(result["reason"]==case["reason"]==("bad_trap" if negative else "good_trap") and
                result["halt_pc"]==nm["session_trap"] and result["halt_ret"]==case["code"]
                and (case["code"]!=0)==negative and result["retired"]==case["retired"],name)
        report=(build/name/"report.bin").read_bytes()
        require([list(r) for r in struct.iter_unpack("<12Q",report)]==case["records"],name)
        if not negative:
            if data["suite"]=="mixed":
                require(result["api_calls"]-result["retired"]==9 and result["mcause"]==2,
                        "Missing or extra illegal instruction")
            require(case["rows"]==len(case["records"])>0,"Reference row count")
            for row in case["records"]:
                require(row[0]==case["method"] and row[5]-row[4]==4 and
                        ((row[2]==row[3]==0) or row[3]-row[2]==4),"NEMU counter order")
    return code


def summarize(suite,case,rows):
    if suite=="ports":
        from ports import summarize as summarize_ports
        return summarize_ports(rows)
    if suite=="stream":
        require(len(rows)==18 and all(r["fields"][1]==j and
                r["fields"][6:]==[j//6,j%6,64,8,7,1024] for j,r in enumerate(rows)),"Stream protocol")
        measured=[r["cycles"] for i,r in enumerate(rows) if i%6>=2]
        return dict(first=[r["cycles"] for r in rows[::6]],cycles=statistics.mean(measured),
                    windows=measured,cycles_per_pair=statistics.mean(measured)/64,
                    instret=sorted(set(r["instret"] for r in rows)))
    if suite=="c8":
        require(len(rows)==13 and [x["fields"][1] for x in rows]==list(range(13))
                and [x["fields"][7] for x in rows]==[1]+[16]*12,"C8 protocol")
        warm=[x["cycles"] for x in rows[1:]]
        return dict(cold=rows[0]["cycles"],warm_total=sum(warm),calls=192,
                    cycles_per_call=sum(warm)/192,median_per_call=statistics.median(warm)/16,
                    range_per_call=[min(warm)/16,max(warm)/16],
                    instret_per_window=sorted(set(x["instret"] for x in rows[1:])))
    row,=rows
    return dict(cycles=row["cycles"],instret=row["instret"],overhead=row["overhead_cycles"],
                total=row["cycles"]+row["overhead_cycles"],fields=row["fields"][6:])


def audit(root,build,runs):
    path=build/"cases.json"
    data=read(path)
    identity=digest(path)
    sites=check_ref(build,data)
    trials={}
    for trial in runs:
        detail=read(trial/"result.json")
        start=read(trial/"launch.json")
        for k in ("suite","case","hw","hardware","reference","image","index","elf","flash","argv","pid"):
            require(detail[k]==start[k],"Launch identity "+k)
        name=detail["case"]
        case=data["cases"][name]
        emu,ref=prepare(root,detail["hw"],data["reference"])
        require(detail["index"]==identity and detail["elf"]==data["elf"] and detail["suite"]==data["suite"]
                and detail["image"]==case["native"] and detail["flash"]==HASHES["boot.bin"]
                and detail["hardware"]==digest(emu) and detail["reference"]==digest(ref),"Wrong binary")
        pin(trial/"image.bin",detail["image"])
        out=pin(trial/"stdout.log",detail["stdout"])
        err=pin(trial/"stderr.log",detail["stderr"])
        observed=active(root,detail["hw"])
        require(observed is start.get("t13",False) is detail.get("t13",False),"T13 flags")
        stream=(name,build/"guest.elf",data["elf"]) if data["suite"]=="stream" else None
        checked=replay(out.read_text(errors="strict"),detail["exit_code"],err.read_bytes(),case,data["trap"],
                       observed,stream)
        require(checked["status"]=="PASS" and all(detail[k]==v for k,v in checked.items()),
                f"Unsigned or partial result {trial.name}")
        trials[trial.name]=dict(core=detail["hw"],name=name,hardware=detail["hardware"],reference=detail["reference"],
                                native=detail["image"],log=detail["stdout"],receipt=digest(trial/"result.json"),
                                **summarize(data["suite"],case,checked["records"]))
        if observed:
            trials[trial.name]["observer"]=checked["observer"]
    return dict(suite=data["suite"],elf=data["elf"],index=identity,counter_pcs=sites,meta=data["meta"],
                reference=data["reference"],
                cases=len(data["cases"]),rejected=list(data["negatives"]),trials=trials)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("build",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("trials",type=Path,nargs="*")
    a=ap.parse_args()
    require(not a.out.exists(),"Preserve earlier reports")
    result=audit(Path.cwd(),a.build,a.trials)
    save(a.out,result)
    print(result["suite"],result["cases"],result["rejected"])
    for label,r in result["trials"].items():
        print(label,r.get("cycles",r.get("cycles_per_call")))
