"""Archive qualified experiments. Recheck stored UART logs without the EMU or model."""
import argparse
import json
from pathlib import Path
import tempfile
import zipfile
from audit import audit,check_ref,read,summarize
from common import digest,require,save,sha,known_profile,REF_RUNNER
from run import replay


def inputs(root,folder,trials,records):
    paths=set()
    def add(path):
        require(path.is_file() and not path.is_symlink() and
                path.resolve().is_relative_to(root),"Nonlocal evidence")
        paths.add(path)
    for k in ("command.json","cases.json","fixture.S"):
        add(folder/k)
    for f in folder.iterdir():
        if f.is_file() and f.stat().st_size<512*1024 and f.name in (
            "guest.bin","guest.elf","kernels.S","methods.h","variant.S","ax.bin",
            "expected.bin","before.bin","after.bin","pairs.bin","copy_pairs.bin"):
            add(f)
    for name in list(records["cases"])+list(records["negatives"]):
        sub=folder/name
        for k in ("reference-result.json","report.bin","reference.log","abi.json","plan"):
            add(sub/k)
        for f in sub.iterdir():
            if f.is_file() and f.stat().st_size<512*1024 and f.name in (
                "steps.jsonl","final-registers.bin","initial-registers.bin","final-csrs.bin","initial-csrs.bin"):
                add(f)
    for d in trials:
        for k in ("stdout.log","stderr.log","launch.json","result.json"):
            add(d/k)
        if (d/"image.bin").stat().st_size<512*1024:
            add(d/"image.bin")
    return sorted(paths)


def store(root,folder,trials,dest,reference_only=False):
    target=dest.with_suffix(".zip")
    index=dest.with_suffix(".json")
    require((not trials)==reference_only and len(set(trials))==len(trials) and not target.exists() and not index.exists(),
            "No duplicate trials or overwrites")
    require(all(p.parent==root and p.resolve()==p for p in [folder,*trials]),"Single run directory")
    records=read(folder/"cases.json")
    result=audit(root,folder,trials)
    if reference_only:
        result["reference_only"]=True
    paths=inputs(root,folder,trials,records)
    checks={p.relative_to(root).as_posix():digest(p) for p in paths}
    with zipfile.ZipFile(target,"x",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for path,name in zip(paths,checks,strict=True):
            z.write(path,name)
    result.update(bundle=dict(build=folder.name,sha256=digest(target),files=checks))
    save(index,result)
    verify(dest)


def verify(stem):
    summary=read(stem.with_suffix(".json"))
    meta=summary["bundle"]
    archive=stem.with_suffix(".zip")
    require(digest(archive)==meta["sha256"],"Bundle checksum")
    build=meta["build"]
    with zipfile.ZipFile(archive) as z:
        require(len(z.namelist())==len(meta["files"]) and set(z.namelist())==set(meta["files"]),"Nonunique names")
        for key,h in meta["files"].items():
            require(len(Path(key).parts) in (2,3) and not Path(key).is_absolute()
                    and "\\" not in key and ".." not in Path(key).parts and sha(z.read(key))==h,key)
        def read_json(name):
            return json.loads(z.read(name))
        require(meta["files"][build+"/cases.json"]==summary["index"],"Guest index")
        records=read_json(build+"/cases.json")
        require(known_profile(records) and records["runner"]==REF_RUNNER,"Reference identity")
        require((not summary["trials"])==summary.get("reference_only",False) and
                {Path(k).parts[0] for k in meta["files"]}=={build,*summary["trials"]},
                "Missing hardware evidence or undeclared trial")
        for key in ("elf","reference","suite","meta"):
            require(records[key]==summary[key],"Summary "+key)
        require(list(records["negatives"])==summary["rejected"] and len(records["cases"])==summary["cases"],
                "Entries")
        for name in list(records["cases"])+list(records["negatives"]):
            negative=name in records["negatives"]
            case=records["negatives" if negative else "cases"][name]
            ref=read_json(build+"/"+name+"/reference-result.json")
            require(case["reason"]==ref["reason"]==("bad_trap" if negative else "good_trap")
                    and case["retired"]==ref["retired"] and case["code"]==ref["halt_ret"]
                    and ref["halt_pc"]==records["trap"] and negative==(case["code"]!=0),"Reference "+name)
            import struct
            require([list(r) for r in struct.iter_unpack("<12Q",z.read(build+"/"+name+"/report.bin"))]
                    ==case["records"],"Reference output "+name)
        # Only small guests are shipped. Use the same ELF and image checks
        # as the live audit for these. For large guests rerun the live audit
        # in the lab to also check the externally held weights and executable.
        full=all(build+"/"+p in meta["files"] for p in ("guest.bin","guest.elf"))
        if full:
            with tempfile.TemporaryDirectory() as tmp:
                for name in meta["files"]:
                    if name.startswith(build+"/"):
                        z.extract(name,tmp)
                require(check_ref(Path(tmp)/build,records)==summary["counter_pcs"],"ELF counters")
        for label,row in summary["trials"].items():
            info=read_json(label+"/result.json")
            launch=read_json(label+"/launch.json")
            case=records["cases"][info["case"]]
            for k in ("suite","case","hw","hardware","reference","image","index","elf","flash","argv","pid"):
                require(info[k]==launch[k],"Launch "+k)
            require(meta["files"][label+"/result.json"]==row["receipt"] and
                    meta["files"][label+"/stdout.log"]==row["log"]==info["stdout"] and
                    meta["files"][label+"/stderr.log"]==info["stderr"] and
                    info["index"]==summary["index"] and info["elf"]==summary["elf"] and
                    info["suite"]==summary["suite"] and info["image"]==case["native"]==row["native"]
                    and info["case"]==row["name"] and info["hw"]==row["core"] and
                    info["hardware"]==row["hardware"] and info["reference"]==row["reference"],"Receipt "+label)
            if label+"/image.bin" in meta["files"]:
                require(meta["files"][label+"/image.bin"]==info["image"],"Guest image")
            observed=info.get("t13",False)
            require(observed is launch.get("t13",False) and ("observer" in info)==observed,"T13 identity")
            stream=None
            if observed and records["suite"]=="stream":
                require(full,"Observed stream needs the full executable")
                stream=(row["name"],z.read(build+"/guest.elf"),records["elf"])
            result=replay(z.read(label+"/stdout.log").decode(),info["exit_code"],
                          z.read(label+"/stderr.log"),case,records["trap"],observed,stream)
            require(result["status"]=="PASS" and all(info[k]==v for k,v in result.items()),"Rerun "+label)
            require(("observer" in row)==observed and row.get("observer")==result.get("observer"),
                    "Published observer coverage "+label)
            metrics=summarize(info["suite"],case,result["records"])
            require(all(row[k]==v for k,v in metrics.items()),"Published metrics")
    print(stem.name,"verified",len(summary["trials"]),"trials",len(meta["files"]),"files",
          "includes guest" if full else "external guest")
    return summary


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stem",type=Path)
    p.add_argument("build",type=Path,nargs="?")
    p.add_argument("trials",nargs="*",type=Path)
    p.add_argument("--reference-only",action="store_true",help="No EMU or cycle measurements")
    a=p.parse_args()
    if a.build:
        store(Path.cwd(),a.build.absolute(),[t.absolute() for t in a.trials],a.stem,a.reference_only)
    else:
        verify(a.stem)
