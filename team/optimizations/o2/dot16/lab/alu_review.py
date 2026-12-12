"""Independently compare the constrained ALU sweep, its SAT logs, and its reference."""
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import zipfile
from common import HERE,pin,require,digest,sha
from area import area,byte_proof,LIB


def open_archive(folder,stem):
    d=json.loads((folder/(stem+".json")).read_text())
    with zipfile.ZipFile(pin(folder/(stem+".zip"),d["sha256"])) as z:
        require(len(z.namelist())==len(d["files"]) and set(z.namelist())==set(d["files"]),"Wrong file set")
        data={k:z.read(k) for k in z.namelist()}
    require(all(sha(data[k])==v for k,v in d["files"].items()),"Changed ALU payload")
    return d,data


def path_checks(row,folder,table):
    cells=area(row["cells"],table)
    v,=re.findall(rb"Chip area for module .*?:\s*([0-9.]+)",folder("map.log"))
    require(cells==Decimal(str(row["area"]))==Decimal(v.decode()),"Cell sum or map area")
    require(not folder("setup.rpt").strip() and b"TIMING_COMPLETE" in folder("sta.log")
            and b"Error:" not in folder("sta.log"),"Unconstrained timing")
    paths=row["paths"]
    require(set(paths)=={"all","result","cmp","carry","pre_round"},"Timing groups")
    for name,p in paths.items():
        report=folder(name+".rpt").decode()
        slack,=re.findall(r"(-?[\d.]+)\s+slack \((?:VIOLATED|MET)\)",report)
        arrival,=re.findall(r"^\s*(\d+\.\d+)\s+data arrival time",report,re.M)
        require(("Startpoint: "+p["start"]+" (") in report and ("Endpoint: "+p["end"]+" (") in report
                and float(slack)==p["slack"] and p["arrival"]==float(arrival)
                and math.isclose(p["delay"],p["arrival"]-0.1)
                and abs(p["slack"]+p["arrival"]-3.85)<0.000003,"Endpoint or delay mismatch")
    require(paths["all"]["delay"]==max(x["delay"] for x in paths.values()),"Not the worst endpoint")


def pick(rows,limit):
    score=lambda k:rows[k]["paths"]["all"]["delay"]
    cost=lambda k:rows[k]["area"]
    viable=[k for k in rows if cost(k)<=limit]
    return min(viable,key=lambda k:(score(k),cost(k),k))


def integration(folder,mode,block):
    trial,z=open_archive(folder,"alu-integration")
    require(trial["mode"]==mode and trial["status"]=="EXU_PREFIX_PROVED" and
            trial["study"]==digest(folder/"alu-screen.json"),"Integration identity")
    pin(HERE/"rtl/lookahead/integrate.py",trial["script"])
    variants=trial["variants"]
    require(set(variants)=={"8","16"} and variants["8"]["classes"]==variants["16"]["classes"],"Class files")
    for width,info in variants.items():
        suffix="8" if width=="8" else ""
        prefix="unitlook"+suffix+"/"
        require(info["unit"]==sha(z[prefix+"result.json"]) and
                info["rtl"]==json.loads(z[prefix+"result.json"])["rtl"]["VFEX0"] and
                all(sha(z[prefix+"VFEX0/"+k])==h for k,h in info["rtl"].items()),"Emitted RTL")
        log=z["exulook"+suffix+"/check.log"]
        require(log==z["exupaired"+suffix+"/check.log"] and
                dict(s.split("=") for s in log.decode().split()[1:])==info["coverage"] and
                info["coverage"]["mode"]==width,"EXU execution")
        marker=b"module VDotByteAdder("
        integrated=z[prefix+"VFEX0/VDotByteAdder.sv"]
        require(integrated.split(marker)[1:]==block.split(marker)[1:] and block.count(marker)==1,
                "Different selected logic")
        for k in ("alu","bytes"):
            require(z["proof/"+k+".sv"].startswith(integrated+b"\n") and
                    b"SAT proof finished - no model found: SUCCESS!" in z["proof/"+k+".log"] and
                    b"proof did fail" in z["proof/"+k+"_bad.log"] and
                    z["proof/"+k+"_bad.sv"]==z["proof/"+k+".sv"].replace(
                        b"assign carries =",b"assign carries = 8'h01 ^"),"Wrong integrated proof")


def review(folder,table,integrated=False):
    base,archive=open_archive(folder,"byte-cost")
    require(base["status"]=="CHECKED_INT_ADDER" and base["liberty"]==LIB,"Technology")
    control=("map.ys","timing.tcl","abc.constr","readback.ys")
    for k,row in base["costs"].items():
        path_checks(row,lambda key:archive[k+"/"+key],table)
        require(all(archive[k+"/"+f]==archive["before/"+f] for f in control),"Constraints")
    for suffix in ("","8"):
        d=byte_proof(folder,suffix)
        require(base["proofs"][suffix or "16"]==d["sha256"],"Proof mismatch")
        for side,target in (("before","old"),("after","new")):
            for k,h in base["costs"][side]["rtl"].items():
                require(d["source"][target][k]==h,"Mapped RTL mismatch")
        trial=archive["exupaired"+suffix+"/check.log"]
        require(trial==archive["exucarry"+suffix+"/check.log"] and trial.startswith(b"PASS "),"EXU results")
    before=base["costs"]["before"]
    size=before["area"]
    delay=before["paths"]["all"]["delay"]
    u=archive["map-unit8-ex0/result.json"]
    require(sha(u)==base["baseline"]["cost"],"Parent area")
    limit=size+json.loads(u)["area"]/400
    study,z=open_archive(folder,"alu-screen")
    require(study["status"]=="CHECKED_ALU_STRUCTURES" and
            study["reference"]==digest(folder/"byte-cost.json") and study["area_limit"]==limit,"Sweep base")
    source=HERE/"rtl/lookahead"
    pin(source/"screen.py",study["script"])
    pin(HERE/"rtl/byte_cost.py",study["measure"])
    inputs=json.loads(z["inputs.json"])
    pin(source/"render.py",inputs["script"])
    for k,h in inputs["inputs"].items():
        pin(source/k,h)
    rows=study["results"]
    require(set(rows)=={"m"+str(n) for n in list(range(19))+[21]},"Design space incomplete")
    for k,row in rows.items():
        get=lambda name:z[k+"/"+name]
        path_checks(row,get,table)
        require(all(get(f)==archive["before/"+f] for f in control),"Timing constraints changed")
        require(json.loads(get("receipt.json"))==row and
                row["rtl"]["VIntAdder64b.sv"]==base["costs"]["after"]["rtl"]["VIntAdder64b.sv"] and
                row["rtl"]["VDotByteAdder.sv"]==sha(get("VDotByteAdder.sv"))==inputs["rtl"][k[1:]],
                "Arithmetic block identity")
        for m in ("bytes","alu"):
            require(b"SAT proof finished - no model found: SUCCESS!" in get(m+".log")
                    and b"sat -verify -prove different 0" in get(m+".ys"),"Unproven adder")
    win=pick(rows,limit)
    require(study["winner"]==win,"Winner")
    v=rows[win]
    if integrated:
        integration(folder,int(win[1:]),z[win+"/VDotByteAdder.sv"])
    return dict(mode=int(win[1:]),area=v["area"],reference_area=size,delay=v["paths"]["all"]["delay"],
                reference_delay=delay,reference_slack=before["paths"]["all"]["slack"],
                slack=v["paths"]["all"]["slack"],limit=limit,
                initial={k:base["costs"]["after"][k] for k in ("area","paths")})
