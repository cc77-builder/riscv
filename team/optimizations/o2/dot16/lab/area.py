"""Review same-boundary historical and current area & setup measurements."""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import zipfile
from common import HERE,SRC,digest,pin,require,save,sha

INDEX="a96e0078a843679129f9cdeb742df06e9a5b2eb4e21b3cf06141d653b5ad191c"
STAGE="ca918a892b37560c6ffedc7005e90c033d50bd9e18a35dd8624dd0bbb7cbdc0a"
LIB="8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1"
TABLE="f82f10023bfaeea4d013438e3cc282296b749ba27d02d557967d9d05488294de"
GATES="f6fae647cc9eb33759bf77f1d1dc8cf0c47ca728007630e9f7ad4bc97f5ec15a"
GROUPS=("global","i2r","r2o","r2r","i2o","ready")
SETUP=("map.ys","readback.ys","abc.constr","timing.tcl")
FILES=("identity.json","coverage.json","result.json",*SETUP,*(n+".rpt" for n in GROUPS))
REGIONS={"fu":"unit8-dot","parent":"unit8-ex4"}
PROFILES=("release","f149","prefix")


def extract(lib):
    s=pin(lib,LIB).read_text()
    sections=re.split(r"(?m)^  cell \((\w+)\) \{",s)
    items={}
    for name,body in zip(sections[1::2],sections[2::2],strict=True):
        v,=re.findall(r"(?m)^\tarea[ \t]+: ([0-9.]+);",body)
        require(name not in items and Decimal(v)>0,"Library area")
        items[name]=v
    require(len(items)==135,"Unexpected library")
    return items


def area(cells,table):
    require(cells and all(type(n) is int and n>0 for n in cells.values()),"Nonpositive cell count")
    return sum(n*Decimal(table[name]) for name,n in cells.items())


def check_one(get,table,summary=None):
    raw=get("result.json")
    t=json.loads(raw)
    i=json.loads(get("identity.json"))
    c=json.loads(get("coverage.json"))
    require(t["status"]=="MAPPED_AND_TIMED" and t["top"]==i["top"] and
            not c["other_unconstrained"] and
            (i["liberty_sha256"],i["period_ns"],i["load_ff"])==(LIB,4,5),"Mapping scope")
    if "identity" in t:
        require(t["identity"]==sha(get("identity.json")),"Source identity")
    size=area(t["cell_counts"],table)
    require(size==Decimal(str(t["area"])),"Standard cell area")
    dff=sum(n for name,n in t["cell_counts"].items() if "DFF" in name)
    icg=t["cell_counts"].get("CLKGATETST_X1",0)
    r=t["setup_slack_ns"]
    require(set(r)==set(GROUPS) and r["global"] is not None,"Setup groups")
    missing=c.get("empty_path_groups",{})
    require(set(missing)=={name for name,v in r.items() if v is None},"Missing path evidence")
    for name,value in r.items():
        text=get(name+".rpt").decode()
        if value is None:
            require(name in {"ready","i2o"} and text.strip()=="No paths found." and
                    missing[name]["reachable_source_bits"]==0,"Unproven empty group")
            continue
        reports=re.findall(r"(?m)^\s*(-?[0-9.]+)\s+slack \((MET|VIOLATED)\)\s*$",text)
        require(reports and min(Decimal(x) for x,_ in reports)==Decimal(str(value)) and
                all((Decimal(x)<0)==(status=="VIOLATED") for x,status in reports),"Timing mismatch")
    require(r["global"]==min(v for v in r.values() if v is not None),"Setup priority")
    if summary is not None:
        require((sha(raw),t["area"],r,r["global"],dff,icg)==
                tuple(summary[k] for k in ("cost","area","setup","slack","dff","icg")),"Changed summary")
    return dict(area=t["area"],dff=dff,icg=icg,slack=r["global"],setup=r,record=sha(raw))


def review(get,table):
    old=json.loads(pin(SRC/"receipts/integrated-ppa01.json",INDEX).read_text())
    staged=get("stage.json")
    require(sha(staged)==STAGE,"Production closure")
    cores=json.loads(staged)
    rows={}
    for level in REGIONS:
        comparison=None
        for arm in PROFILES:
            prefix=f"{level}/{arm}/"
            read=lambda name:get(prefix+name)
            value=check_one(read,table)
            i,c,t=[json.loads(read(n)) for n in FILES[:3]]
            require(t["arm"]==arm,"Profile")
            ports=t["ports"]
            require(len(ports)==(81 if level=="fu" else 91),"Boundary size")
            if level=="parent":
                stem="te" if arm=="release" else "cg"
                scans={stem+"_bore"+tag+"_cgen" for tag in ("","_1","_2")}
                require(set(c["disabled_test_enable"].values())==scans and
                        all(ports[k]==["input",1] for k in scans) and
                        i["rtl_sha256"]["ClockGate.map.v"]==GATES,"Scan fan-in")
            if arm!="release":
                ref,=[a for a in old["arms"] if a["run"]==f"native-cost-{level}-{arm}-01"]
                require(t["cell_counts"]==ref["cell_counts"] and t["area"]==ref["area"] and
                        t["setup_slack_ns"]==ref["slacks"] and t["top"]==ref["top"],"Historic receipt")
                core=cores["cores"][arm]
                actual={name:d for name,d in i["rtl_sha256"].items() if name!="ClockGate.map.v"}
                require(actual=={n:core["pins"][n] for n in core[level]},"Full-core RTL")
            else:
                require(i["boundary"]==("dot" if level=="fu" else "ex4") and
                        i["profile"]=="release","Submission boundary")
            # Ignore only generated instance and test-enable port names.
            def canonical(s):
                return s.replace("ExeUnit_17","ExeUnit").replace("cg_bore","te_bore")
            common=[{canonical(k):v for k,v in ports.items()},*[canonical(read(n).decode()) for n in SETUP]]
            comparison=comparison or common
            require(common==comparison,"Different ports, flow or setup assumptions")
            rows.setdefault(level,{})[arm]=value
    return dict(observations=rows,emulators=cores["emulators"],prior=old["archive_sha256"])


def stream(z,name):
    h=hashlib.sha256()
    with z.open(name) as f:
        while block:=f.read(1<<19):
            h.update(block)
    return h.hexdigest()


def create(root,archive,lib,path):
    require(not path.with_suffix(".json").exists(),"Use a fresh output")
    old=json.loads(pin(SRC/"receipts/integrated-ppa01.json",INDEX).read_text())
    payload={"stage.json":pin(root/"stage/manifest.json",STAGE).read_bytes(),
             "areas.json":json.dumps(extract(lib),sort_keys=True).encode()}
    with zipfile.ZipFile(pin(archive,old["archive_sha256"])) as z:
        require(len(z.namelist())==len(set(z.namelist())),"Duplicate member")
        for level,ref in REGIONS.items():
            for filename in FILES:
                payload[f"{level}/release/"+filename]=(root/("map-"+ref)/filename).read_bytes()
            for arm in ("f149","prefix"):
                name=f"native-cost-{level}-{arm}-01"
                original,=[a for a in old["arms"] if a["run"]==name]
                d=root/("map-"+arm+"-fu")
                for filename,field in (("mapped.json","mapped"),("readback.json","readback"),("sta.v","netlist")):
                    h=stream(z,name+"/"+filename)
                    require(h==original[field+"_sha256"],"Archived netlist")
                    if level=="fu":
                        pin(d/filename,h)
                for filename in FILES:
                    data=z.read(name+"/"+filename)
                    payload[f"{level}/{arm}/"+filename]=data
                    if level=="fu" and filename!="identity.json":
                        require(data==(d/filename).read_bytes(),"Recreated independent FU measurement")
    result=review(payload.__getitem__,json.loads(payload["areas.json"]))
    dest=path.with_suffix(".zip")
    with zipfile.ZipFile(dest,"x") as z:
        for name,body in sorted(payload.items()):
            z.writestr(zipfile.ZipInfo(name),body,compress_type=zipfile.ZIP_DEFLATED)
    save(path.with_suffix(".json"),dict(**result,sha256=digest(dest),table=sha(payload["areas.json"])))
    verify(path)
    print("MATCH",[(k,m,v["area"],v["slack"]) for k,u in result["observations"].items() for m,v in u.items()])


def verify(path):
    meta=json.loads(path.with_suffix(".json").read_text())
    with zipfile.ZipFile(pin(path.with_suffix(".zip"),meta["sha256"])) as z:
        require(len(z.namelist())==len(set(z.namelist())) and sha(z.read("areas.json"))==meta["table"]==TABLE,
                "Cell reference")
        table=json.loads(z.read("areas.json"))
        result=review(z.read,table)
        require(all(v==meta[k] for k,v in result.items()),"Review differs")
    return result,table


def byte_proof(folder,suffix):
    stem=folder/("byte-proof"+suffix)
    d=json.loads(stem.with_suffix(".json").read_text())
    require(d["status"]=="PROVED_BYTE_ADDER" and set(d["checks"])==
            {"all_links","all_links_bad","whole_alu","whole_alu_bad"},"Byte-adder proof set")
    for name,key in (("prove_byte.py","checker"),("ByteMiter.sv","miter")):
        pin(HERE/"rtl"/name,d[key])
    new=d["source"]["new"]
    old=d["source"]["old"]
    require(set(new)==set(old)|{"VDotByteAdder.sv"} and
            all(new[k]==v for k,v in old.items() if k not in ("VIntAdder64b.sv","LogPerfEndpoint.sv")),
            "Unexpected changes to the execution unit")
    with zipfile.ZipFile(pin(stem.with_suffix(".zip"),d["sha256"])) as z:
        require(z.namelist()==sorted(d["files"]) and
                all(sha(z.read(k))==v for k,v in d["files"].items()),"Adder evidence changed")
        require(d["files"]["before.sv"]==old["VIntAdder64b.sv"] and
                d["files"]["after.sv"]==new["VIntAdder64b.sv"] and
                d["files"]["VDotByteAdder.sv"]==new["VDotByteAdder.sv"] and
                d["files"]["result.json"]==d["source"]["candidate"],"Unexpected SAT design")
        for name,t in d["checks"].items():
            bad=name.endswith("_bad")
            a,b=(143,72) if name.startswith("all_links") else (169,160)
            raw=z.read(name+".log")
            require(t["inputs"]==a and t["outputs"]==b and t["fault"]==bad and
                    (t["exit"]!=0)==bad and sha(raw)==t["log"] and
                    ((b"proof did fail" in raw) if bad else
                     (b"SAT proof finished - no model found: SUCCESS!" in raw)),"Wrong SAT result")
            rtl=z.read("VDotByteAdder.sv")
            if bad:
                rtl=rtl.replace(b" ^ link};",b"};")
            require(z.read(name+".sv").startswith(rtl+b"\n"),"Wrong DUT in proof")
    return d


def recheck(folder,local,chip):
    from alu_review import review as review_alu
    from wide_review import review as review_wide
    reference=folder/"area-lineage"
    result,table=verify(reference)
    result["int_alu"]=review_alu(folder,table,integrated=True)
    widths,result["fp_trial"]=review_wide(folder)
    with zipfile.ZipFile(pin(local.with_suffix(".zip"),chip["sha256"])) as z:
        require(len(z.namelist())==len(set(z.namelist())),"Duplicate source")
        for key,row in chip["costs"].items():
            check_one(lambda name:z.read(f"map-{key}/"+name),table,row)
            if key.endswith("-ex0"):
                paths=row["paths"]
                require(paths["cost"]==row["cost"] and set(paths["paths"])=={"global","r2r","i2r","r2o"},
                        "Unidentified path")
                for group,record in paths["paths"].items():
                    data=z.read(f"map-{key}/"+group+".rpt")
                    require(record["slack"]==row["setup"][group] and record["report"]==sha(data),
                            "Wrong timing report")
                    for tag in ("Startpoint","Endpoint"):
                        end=record[tag]
                        require((tag+": "+end+" (").encode() in data,"Timing endpoint")
                        if re.fullmatch(r"c\d+",end):
                            r=paths["registers"][end]
                            require(r["line"].startswith(r["cell"]+" "+end+" (") and
                                    f'.Q(n{r["q"]})' in r["line"],"Missing Q")
                if key.startswith("unitwide"):
                    suffix="8" if "8-" in key else ""
                    ident=json.loads(z.read(f"map-{key}/identity.json"))
                    variant=widths[suffix or "16"]
                    rtl=ident["rtl_sha256"]
                    top=key.split("-")[0]+"/VFEX0/"
                    module_list=z.read(top+"filelist.f").decode().splitlines()
                    require(sorted(s.removeprefix("./") for s in module_list)==sorted(variant["rtl"]) and
                            z.read(top+"firrtl_black_box_resource_files.f").splitlines()==[b"ClockGate.sv"] and
                            all(sha(z.read(top+m))==h for m,h in variant["rtl"].items()),
                            "Mismatch in standalone source list")
                    require(variant["unit"]==ident["exu"] and
                            chip["tests"]["wide"+suffix]==chip["tests"]["carry"+suffix] and
                            {"VDotByteAdder.sv","VDotWideSum.sv","VIntAdder64b.sv","VectorFloatFMA.sv",
                             "VDotFold.sv","VDotSegmentAdder.sv"}<=set(rtl) and
                            all(v==variant["rtl"][mod] for mod,v in rtl.items() if mod!="ClockGate.map.v"),
                            "Wrong FMA mapping or signature")
                if key.startswith("unitlook"):
                    suffix="8" if "8-" in key else ""
                    ident=json.loads(z.read(f"map-{key}/identity.json"))
                    tested=json.loads((folder/"alu-integration.json").read_text())["variants"][suffix or "16"]
                    require(tested["unit"]==ident["exu"] and tested["coverage"]==chip["tests"]["look"+suffix]
                            ==chip["tests"]["carry"+suffix],"Prefix version mismatch")
                    for mod in ("VIntAdder64b.sv","VDotByteAdder.sv"):
                        require(tested["rtl"][mod]==ident["rtl_sha256"][mod],"Changed ALU")
                if key.startswith("unitpaired"):
                    suffix="8" if "8-" in key else ""
                    proof=byte_proof(folder,suffix)
                    ident=json.loads(z.read(f"map-{key}/identity.json"))
                    require(proof["source"]["candidate"]==ident["exu"] and
                            chip["tests"]["paired"+suffix]==chip["tests"]["carry"+suffix],
                            "Different proof and area netlists")
            for level,boundary in REGIONS.items():
                if boundary==key:
                    require(row["cost"]==result["observations"][level]["release"]["record"],"Different 0f")
    return result


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive",type=Path)
    ap.add_argument("lib",type=Path)
    ap.add_argument("stem",type=Path)
    args=ap.parse_args()
    create(Path.cwd(),args.archive,args.lib,args.stem)
