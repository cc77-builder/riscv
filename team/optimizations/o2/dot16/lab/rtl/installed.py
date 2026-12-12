"""Verify each complete EXU in the integrated candidate against the tested prototypes."""
import argparse
import json
from pathlib import Path
import zipfile
from check_exu import verify
from common import digest,pin,require,save
from rtl.overlay import RELEASE,git


def compare(root,dest):
    src=root/"carrytree"
    stamped=root/"carry-src/source.json"
    receipt=json.loads(stamped.read_text())
    patch=pin(stamped.with_name("shared.patch"),receipt["diff"])
    require(git(src,"rev-parse","HEAD^")==receipt["release"]==RELEASE and
            git(src,"rev-parse","HEAD^{tree}")==receipt["source_tree"] and
            not git(src,"status","--porcelain"),"Source identity")
    for name,h in receipt["files"].items():
        pin(src/name,h)
    results=[]
    members={stamped,patch}
    for suffix in ("8",""):
        folder=root/("installed"+suffix)
        proto=root/("unitcarry"+suffix)
        source=json.loads((folder/"source.json").read_text())
        require(source["tree"]==receipt["source_tree"] and source["commit"]==git(src,"rev-parse","HEAD"),
                "Installed tree changed")
        for unit,base,oldname in (("VFEX0",proto,"carry"+suffix),("VFEX4",root/"unit16","shared")):
            a=verify(base,unit)
            b=verify(folder,unit)
            require(a["profile"]==oldname and b["profile"]=="installed"+suffix and
                    b["flags"]["VDOT_DOT16"]==str(int(not suffix)) and not b.get("extra"),
                    "Unexpected profile or class overlay")
            require(a["generator"]==b["generator"],"Different harness")
            def hardware(d):
                return {p.name:digest(p) for p in (d/unit).iterdir()
                        if p.is_file() and p.suffix in (".v",".sv",".svh",".vh")}
            x,y=hardware(base),hardware(folder)
            require(x and x==y,("RTL differs",sorted(set(x)^set(y)),
                                [k for k in sorted(set(x)&set(y)) if x[k]!=y[k]]))
            results.append(dict(unit=unit,mode=b["profile"],rtl=y,
                                baseline=digest(base/"result.json"),installed=digest(folder/"result.json")))
            members.update(folder/n for n in ("result.json","plan.json",unit+".log","scalac.log"))
    zip_path=dest.with_suffix(".zip")
    with zipfile.ZipFile(zip_path,"x",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(members):
            z.write(p,p.relative_to(root))
    save(dest.with_suffix(".json"),dict(status="INSTALLED_RTL_IDENTICAL",receipt=digest(stamped),
         patch=digest(patch),source=receipt["source_tree"],commit=git(src,"rev-parse","HEAD"),
         units=results,archive=digest(zip_path)))
    print("INSTALLED_RTL_IDENTICAL",len(results),[len(x["rtl"]) for x in results])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    compare(Path.cwd(),p.parse_args().out)
