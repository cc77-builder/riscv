"""Prove that the freshly compiled source patches emit the actually measured RTL."""
import argparse
import json
from pathlib import Path
import os
import zipfile
from check_exu import verify
from collect import test
from common import HERE,digest,pin,require,save
from installed import log_events
from production import check_tree,signature
from wide_review import review


def run(root,work,out):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    tree=work/"tree"
    receipt=work/"installation.json"
    spec=json.loads(receipt.read_text())
    pin(HERE/"evidence/hardware-kit.json",spec["kit"])
    files={receipt,work/"classes.sh"}
    pin(work/"classes.sh",spec["compiler"])
    for k,v in spec["logs"].items():
        files.add(pin(work/k,v))
    proofs,_=review(HERE/"evidence")
    results=[]
    tests={}
    identities=set()
    for suffix in ("","8"):
        width=suffix or "16"
        proto=root/("unitwide"+suffix)
        pin(proto/"result.json",proofs[width]["unit"])
        base=root/("unitkit"+suffix)
        identity=json.loads((base/"source.json").read_text())
        require(check_tree(root,tree,identity)==spec,"Different source installation")
        identities.add(signature(identity))
        files.update(base/k for k in ("result.json","plan.json","scalac.log","VFEX0.log","VFEX4.log"))
        for unit,orig in (("VFEX0",proto),("VFEX4",root/"unit16")):
            v=verify(base,unit)
            control=verify(orig,unit)
            require(v["profile"]=="kit"+suffix and v["generator"]==control["generator"] and
                    not v["extra"] and v["compiler"]==control["compiler"] and
                    v["flags"]["VDOT_DOT16"]==str(int(not suffix)),"Wrong compilation options")
            hashes=lambda folder:{p.name:digest(p) for p in (folder/unit).glob("*.sv")}
            old,new=hashes(orig),hashes(base)
            logger="LogPerfEndpoint.sv"
            require(set(old)==set(new) and "ExeUnit.sv" in new and logger in new,"Different RTL boundaries")
            changed=sorted(k for k in new if new[k]!=old[k])
            require(not changed or changed==[logger],("Functional RTL differs",changed))
            before,after=orig/unit/logger,base/unit/logger
            require(log_events(before)==log_events(after),"Different log predicate")
            files.update((base/unit).glob("*"))
            files.add(before)
            files.add(orig/"result.json")
            results.append(dict(width=width,unit=unit,baseline=digest(orig/"result.json"),
                                installed=digest(base/"result.json"),rtl=new,byte_differences=changed,
                                log_before=digest(before),events=len(log_events(after)[1])))
        trial=test(base,root/("exukit"+suffix),files)
        require(trial==test(proto,root/("exuwide"+suffix),files),"Different functional signature")
        tests[width]=trial
    require(len(identities)==1,"The two modes used different bytecode inputs")
    dest=out.with_suffix(".zip")
    table={}
    with zipfile.ZipFile(dest,"x") as z:
        for p in sorted(files):
            k=p.relative_to(root).as_posix()
            table[k]=digest(p)
            z.writestr(zipfile.ZipInfo(k),p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    save(out.with_suffix(".json"),dict(status="INSTALLED_PAIR_EQUIVALENT",source=spec["source_tree"],
         identity=identities.pop(),installation=digest(receipt),kit=spec["kit"],units=results,
         tests=tests,files=table,checker=digest(Path(__file__)),sha256=digest(dest)))
    print("INSTALLED_PAIR_EQUIVALENT",[(x["width"],x["unit"],len(x["rtl"]),x["byte_differences"])
                                       for x in results])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("work",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    run(Path.cwd(),a.work.resolve(),a.out.resolve())
