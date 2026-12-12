"""Bind formal checks, VCD, simulation, and equal-boundary cost to one source pair."""
import argparse
import json
import os
from pathlib import Path
import zipfile
import check_columns
import measure_columns
import output_drive
import prove_columns
from check_exu import verify
from common import digest,pin,require,save
from hardware_cost import worst_setup_path
from prove_columns import WIDTHS,SOURCE,DIRECT,STATIC


def read(p):
    return json.loads(p.read_text())


def collect(root,proof,base,late,trial,mapped,out):
    require((root/"exclusive").exists() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    members=set()
    facts=[]
    implementations=((proof,SOURCE),(base,DIRECT),(late,STATIC))
    for folder,src in implementations:
        r=read(folder/"result.json")
        require(r["status"]=="PROVED_COLUMNS" and r["top"]==src.stem,"Proof configuration")
        pin(Path(prove_columns.__file__),r["checker"])
        pin(folder/src.name,digest(pin(src,r["source"])))
        pin(folder/"design.v",r["converted"])
        checks=[]
        for i,t in enumerate(r["runs"]):
            key=t["vlen"],t["mode"]
            require(key==(WIDTHS[i//4],i%4),"Missing mode")
            step=folder/f"v{key[0]}m{key[1]}"
            for f,k in (("network.json","network"),("proof.ys","script"),("check.sv","wrapper"),("yosys.log","log")):
                pin(step/f,t[k])
            result=prove_columns.check(step,*key)
            require(all(t[k]==v for k,v in result.items()),"Invalid proof summary")
            checks.append(result)
        require(len(checks)==12,"Incomplete family")
        facts.append(dict(top=src.stem,source=r["source"],checks=checks))
        members.update(folder.rglob("*"))
    data=read(trial/"result.json")
    require(data["status"]=="COLUMNS_SIMULATED","Simulation status")
    for name,h in data["files"].items():
        pin(trial/name,h)
    plan=read(trial/"plan.json")
    require(verify(root/"installed","VFEX0")["profile"]=="installed","Source identity")
    pin(root/"installed/result.json",plan["identity"])
    pin(Path(check_columns.__file__),plan["checker"])
    for name,h in plan["sources"].items():
        p=(root/"installed/VFEX0"/name if name in ("VDotMacSlice.sv","VDotSegmentAdder.sv")
                else SOURCE.with_name(name))
        pin(trial/name,digest(pin(p,h)))
    require(data["trace"]==check_columns.trace(trial/"columns.vcd"),"Trace summary")
    line=(trial/"check.log").read_text().strip()
    require(line.startswith("PASS ") and data["stats"]=={k:int(v) for k,v in
            (x.split("=") for x in line.split()[1:])},"Coverage counts")
    members.update(trial.iterdir())
    result=read(mapped/"result.json")
    require(result["status"]=="MAPPED_COLUMNS","Mapping status")
    setup=read(pin(mapped/"plan.json",result["plan"]))
    pin(Path(measure_columns.__file__),setup["script"])
    pin(Path(output_drive.__file__),setup["output_drive"])
    for name,h in setup["inputs"].items():
        pin(mapped/name,h)
    for f,p in implementations:
        pin(mapped/p.name,digest(p))
        r=read(f/"result.json")
        require(r["converter"]==setup["converter"] and r["yosys"]==setup["tools"]["yosys"],"Same tools")
        for v in WIDTHS:
            pin(mapped/(p.stem+str(v))/"design.v",r["converted"])
    members.update(mapped.iterdir())
    require(len(result["comparison"])==3,"Widths")
    for v,row in zip(WIDTHS,result["comparison"],strict=True):
        require(row["vlen"]==v and row["saved"]==1-row["columns"]/row["direct"],"Comparison")
        require(row["saved_late"]==1-row["late"]/row["direct"],"Late selection area")
        for col,src in (("columns",SOURCE),("direct",DIRECT),("late",STATIC)):
            path=mapped/(src.stem+str(v))
            d=read(path/"result.json")
            for name,h in d["files"].items():
                pin(path/name,h)
            require(d["vlen"]==v and d["top"]==src.stem and row[col]==d["area"] and
                    row["slack_"+col]==d["slack"]["global"] and not d["setup"]["other_unconstrained"],"Cost")
            for name,value in d["slack"].items():
                require(worst_setup_path((path/(name+".rpt")).read_text())[0]==value,"Timing")
            buf=read(path/"isolation.json")
            m=read(path/"mapped.json")["modules"][src.stem]
            driven,ids=output_drive.insert(m)
            output_drive.contract(m,driven,buf["instances"])
            require(json.loads(json.dumps(ids))==buf["instances"],"Drive groups")
            c=row["buffered"][col]
            require(len(ids)==d["buffers"]==c["count"] and c["area"]==d["buffered_area"]==
                    d["area"]+len(ids)*buf["config"]["area"] and
                    c["saved"]==1-c["area"]/row["buffered"]["direct"]["area"] and
                    c["slack"]==d["buffered"]["slack"]["global"] and
                    not d["buffered"]["setup"]["other_unconstrained"],"Output load isolation")
            for name,value in d["buffered"]["slack"].items():
                require(worst_setup_path((path/"buffered"/(name+".rpt")).read_text())[0]==value,"Loaded timing")
            del m,driven
            members.update(p for p in path.rglob("*") if p.name not in ("mapped.json","readback.json"))
    target=out.with_suffix(".zip")
    require(not out.with_suffix(".json").exists(),"No overwrites")
    with zipfile.ZipFile(target,"x",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(members):
            if p.is_file():
                require(not p.is_symlink() and p.resolve().is_relative_to(root),"Evidence path")
                z.write(p,p.relative_to(root))
    save(out.with_suffix(".json"),dict(status="CHECKED_COLUMNS",scope="standalone, no ISA changes",
         costs=result["comparison"],proofs=facts,simulation=data["stats"],vcd_transactions=len(data["trace"]),
         clocked_source=plan["identity"],sha256=digest(target)))
    print("CHECKED_COLUMNS",len(members),target)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("proof","base","late","trial","mapped","out"):
        p.add_argument(name,type=Path)
    collect(Path.cwd(),*(x.resolve() for x in vars(p.parse_args()).values()))
