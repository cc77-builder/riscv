"""Bundle auditable block-level evidence without the temporary build caches."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import zipfile
from check_exu import verify
from common import digest,pin,require,save
from hardware_cost import worst_setup_path
import pathcheck
import logic_cut

ARMS={"unit8":("exu8","release"),"unit8s":("exu8s","shared8"),"unit16":("exu16a","shared"),
      "unitcarry8":("exucarry8","carry8"),"unitcarry":("exucarry","carry")}


def read(p):
    return json.loads(p.read_text())


def net_digest(path):
    # Stream large, closed netlists. Release these private, read-only pages
    # once hashed so that the archive step has bounded cache pressure.
    h=hashlib.sha256()
    with path.open("rb") as f:
        while True:
            pos=f.tell()
            b=f.read(2<<20)
            if not b:
                break
            h.update(b)
            os.posix_fadvise(f.fileno(),pos,len(b),os.POSIX_FADV_DONTNEED)
    return h.hexdigest()


def cost(root,folder,kind,files):
    stem=root/("map-"+folder.name+"-"+kind)
    trial=read(stem/"result.json")
    ident=read(pin(stem/"identity.json",trial["identity"]))
    pin(folder/"result.json",ident["exu"])
    require(ident["boundary"]==kind and ident["profile"]==trial["arm"] and
            trial["status"]=="MAPPED_AND_TIMED","Incorrect profile")
    unit="VFEX4" if kind in ("ex4","dot") else "VFEX0"
    plan=verify(folder,unit)
    require(plan["profile"]==ident["profile"],"RTL variant")
    if kind=="ex0":
        info=ident["literal_check"]
        require(set(info)=={"converted.v","design.v","converted.canonical","design.canonical"} and
                info["converted.canonical"]==info["design.canonical"],"VFEX0 canonical forms")
        for name,h in info.items():
            pin(stem/name,h)
        text=(stem/"design.v").read_bytes()
        for x in (b"4'hd",b"4'hb"):
            before=b"vsew_bytes_reg0 > ("+x+b") ? "
            require(text.count(before)==1,"Literal guard")
            text=text.replace(before,b"vsew_bytes_reg0 > "+x+b" ? ")
        require(text==(stem/"converted.v").read_bytes(),"Other changes to converted RTL")
        files.update([stem/"converted.v",stem/"design.v"])
        state=logic_cut.check(stem)
        require(state["recipe"]==ident["checkpoint"],"Mismatched synthesis and mapping")
        files.update([stem/"logic.json",stem/"roundtrip.json"])
    for name,h in ident["rtl_sha256"].items():
        pin(stem/"rtl"/name,h)
        if name!="ClockGate.map.v":
            pin(folder/unit/name,h)
    coverage=read(stem/"coverage.json")
    require(not coverage["other_unconstrained"],"Unconstrained endpoint")
    area,=re.findall(r"Chip area for module .*?:\s*([0-9.]+)",(stem/"map.log").read_text())
    require(float(area)==trial["area"],"Incorrect area")
    paths=trial["setup_slack_ns"]
    require(set(paths)=={"global","r2r","i2r","r2o","i2o","ready"},"Timing groups")
    if "pathcheck" in ident:
        pin(Path(pathcheck.__file__),ident["pathcheck"])
    if None in paths.values():
        require("pathcheck" in ident,"Empty path without proof")
        m=read(stem/"mapped.json")["modules"][ident["top"]]
        require(pathcheck.check(stem,m)==(paths,coverage["empty_path_groups"]),"Structural path proof")
        del m
    else:
        require(not coverage.get("empty_path_groups"),"Spurious empty path group")
        for name,v in paths.items():
            require(worst_setup_path((stem/(name+".rpt")).read_text())[0]==v,"Timing path")
    eq=[p for p in stem.iterdir() if p.suffix in (".rpt",".ys",".tcl",".constr",".py")]
    eq.extend(stem/s for s in ["identity.json","coverage.json","result.json","sta.log","sv2v.log"])
    if (stem/"rtl/ClockGate.map.v").exists():
        eq.append(stem/"rtl/ClockGate.map.v")
    files.update(eq)
    cells=trial["cell_counts"]
    return dict(cost=digest(stem/"result.json"),mapped=net_digest(stem/"mapped.json"),
                readback=net_digest(stem/"readback.json"),canonical=net_digest(stem/"sta.v"),
                map_log=digest(stem/"map.log"),area=trial["area"],slack=paths["global"],
                dff=sum(v for k,v in cells.items() if "DFF" in k),icg=cells.get("CLKGATETST_X1",0),
                setup=paths,corner=[ident[k] for k in ("liberty_sha256","period_ns","load_ff","sv2v","tools")])


def test(folder,run,files):
    trial=read(run/"result.json")
    plan=read(pin(run/"plan.json",trial["plan"]))
    pin(folder/"result.json",plan["rtl"])
    pin(Path(__file__).with_name("check_exu.cpp"),plan["harness"])
    pin(run/"obj/VLabUnit",trial["binary"])
    log=pin(run/"check.log",trial["check"]).read_text().strip()
    pin(run/"compile.log",trial["compile"])
    require(trial["status"]=="EXU_COMPONENT_PASS" and log.startswith("PASS ") and
            dict(x.split("=") for x in log.split()[1:])==trial["coverage"],"EXU output")
    files.update(run/n for n in ("result.json","plan.json","check.log","compile.log"))
    return trial["coverage"]


PARENTS=("unitcarry","unitcarry8","unitpaired","unitpaired8","unitlook","unitlook8",
         "unitwide","unitwide8")


def archive(root,out,parents=False,arms=()):
    files={root/"shared-src"/n for n in ("shared.patch","source.json")}
    results={}
    costs={}
    def add_cost(folder,kind):
        row=cost(root,folder,kind,files)
        costs[folder.name+"-"+kind]=row
        return row
    for label,(check,name) in ARMS.items():
        folder=root/label
        plan=verify(folder,"VFEX0")
        require(plan["profile"]==name,"Variant mismatch")
        results[name]=test(folder,root/check,files)
        add_cost(folder,"mac")
        files.update(folder/n for n in ["plan.json","result.json","scalac.log","VFEX0.log"])
        files.update(folder.glob("*.scala"))
        for unit in ("VFEX0","VFEX4"):
            if (folder/unit).exists():
                verify(folder,unit)
                files.update((folder/unit).glob("*"))
                files.add(folder/(unit+".log"))
    for x,y in (("shared","carry"),("shared8","carry8")):
        require(results[x]==results[y],"The replacement changed EXU results")
    proof=root/"proofcarry"
    carry=read(proof/"result.json")
    require(carry["status"]=="PROVED_SEGMENT_ADDER" and carry["free_bits"]==259,"Adder certificate")
    for k,v in carry["checks"].items():
        for key,ext in (("source","v"),("script","ys"),("log","log")):
            pin(proof/(k+"."+ext),v[key])
    pin(proof/"CarryMiter.sv",carry["miter"])
    require("no model found: SUCCESS!" in (proof/"all.log").read_text() and
            "proof did fail" in (proof/"wrong.log").read_text(),"SAT transcript")
    files.update(proof.glob("*"))
    for suffix in ("8",""):
        unit=root/("unitcarry"+suffix)/"VFEX0"
        pin(unit/"VDotSegmentAdder.sv",carry["rtl"])
        fold=root/("prooffold"+(suffix or "16"))
        receipt=read(fold/"result.json")
        pin(unit/"VDotFold.sv",receipt["rtl"])
        pin(root/("unit8s" if suffix else "unit16")/"VFEX0/VDotFold.sv",receipt["rtl"])
        pin(fold/"fold.json",receipt["json"])
        pin(Path(__file__).with_name("prove_fold.py"),receipt["checker"])
        require(receipt["status"]=="PROVED_FOLD" and
                [c["active"] for c in receipt["checks"]]==([8] if suffix else [8,16]) and
                all(c["remainder"]==0 for c in receipt["checks"]),"Fold certificate")
        files.update(fold.glob("*"))
    dot=add_cost(root/"unit8","dot")
    require(not arms or parents,"Set --parents with --arms")
    if parents:
        from register_paths import trace
        from prove_byte import iso
        arms=arms or ("unitcarry8","unitcarry")
        require(set(arms)<=set(PARENTS) and len(set(arms))==len(arms),"Unknown or duplicate parent")
        for name in ("unit8","unit16"):
            add_cost(root/name,"ex4")
        for name in ("unit8",*arms):
            folder=root/name
            if name.startswith("unitwide"):
                from byte_overlay import check_wide
                from wide_review import review
                from common import HERE
                suffix="8" if name.endswith("8") else ""
                qualified,_=review(HERE/"evidence")
                checked=check_wide(root,folder,folder/"source.json")
                require(qualified[suffix or "16"]==checked,"Different FMA proof")
                old=root/("unitlook"+suffix)/"VFEX0"
                new=folder/"VFEX0"
                names=lambda p:sorted((p/"filelist.f").read_text().splitlines())
                bb="firrtl_black_box_resource_files.f"
                require(names(new)==sorted(names(old)+["VDotWideSum.sv"]) and
                        digest(new/bb)==digest(old/bb),"Unexpected RTL module list")
                results["wide"+suffix]=test(folder,root/("exuwide"+suffix),files)
                require(results["wide"+suffix]==results["carry"+suffix],"FP edit changed integer signature")
                files.update(folder/n for n in ["plan.json","result.json","scalac.log","VFEX0.log",
                                                 "VDotByteAdder.scala","VDotWideSum.scala"])
                files.update((folder/"VFEX0").glob("*"))
            elif name.startswith("unitlook"):
                from byte_overlay import check_look
                suffix="8" if name.endswith("8") else ""
                checked=check_look(root,folder,folder/"source.json")
                results["look"+suffix]=test(folder,root/("exulook"+suffix),files)
                require(results["look"+suffix]==results["carry"+suffix]==checked["coverage"],
                        "Lookahead EXU changed")
                files.update(folder/n for n in ["plan.json","result.json","scalac.log","VFEX0.log"])
                files.update(folder.glob("*.scala"))
                files.update((folder/"VFEX0").glob("*"))
            elif name.startswith("unitpaired"):
                suffix="8" if name.endswith("8") else ""
                old=root/("installed"+suffix)
                evidence=iso(root,old,folder)
                proof=root/"evidence"/("byte-proof-"+("02" if suffix else "01")+".json")
                require(evidence==read(proof)["source"],"Wrong proof source")
                files.add(proof)
                results["paired"+suffix]=test(folder,root/("exupaired"+suffix),files)
                require(results["paired"+suffix]==results["carry"+suffix],"New EXU test mismatch")
                files.update(folder/n for n in ["plan.json","result.json","scalac.log","VFEX0.log"])
                files.update(folder.glob("*.scala"))
                files.update((folder/"VFEX0").glob("*"))
            result=add_cost(folder,"ex0")
            result["paths"]=trace(root/("map-"+name+"-ex0"))
            require(result["cost"]==result["paths"]["cost"],"Inconsistent timing netlist")
    corner=dot["corner"]
    require(all(row.pop("corner")==corner for row in costs.values()),"Cost assumptions")
    def compare(a,b):
        return dict(baseline=a,candidate=b,reduction=1-b/a)
    diff={}
    mac=costs["unit8-mac"]["area"]
    for label in ("unitcarry8","unitcarry"):
        new=costs[label+"-mac"]["area"]
        diff[label]=dict(mac_and_dot=compare(mac+dot["area"],new),
                         extra_area=compare(dot["area"],new-mac))
    if parents:
        for label in arms:
            a=costs["unit8-ex0"]["area"]+costs["unit8-ex4"]["area"]
            b=costs[label+"-ex0"]["area"]+costs["unit16-ex4"]["area"]
            diff.setdefault(label,{})["exu_pair"]=compare(a,b)
    dest=out.with_suffix(".zip")
    require(not out.with_suffix(".json").exists(),"No overwrites")
    with zipfile.ZipFile(dest,"x",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(files):
            if p.is_file():
                z.write(p,p.relative_to(root))
    save(out.with_suffix(".json"),dict(scope="isolated synchronous RTL, Nangate45 prelayout",
         corner=corner,tests=results,costs=costs,comparisons=diff,sha256=digest(dest)))
    print(json.dumps(diff,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--parents",action="store_true")
    p.add_argument("--arms",nargs="+",choices=PARENTS)
    a=p.parse_args()
    archive(Path.cwd(),a.out.resolve(),a.parents,a.arms or ())
