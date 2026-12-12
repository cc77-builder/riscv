"""Reduce compiler memory by canonicalizing *only* Chisel source locations.

The original FIR is kept unchanged. A second pass normalizes independently
when comparing the original with the shortened file. Do not touch annotations,
string literals, names, instance topology or operators. No module dedup here.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from common import digest,pin,require,save

LOC=b" @[L 1:1]\n"
FILENAME=re.compile(rb"^[A-Za-z0-9_./+$:-]+ [0-9]+:[0-9]+$")
SUFFIX=re.compile(rb" @\[[A-Za-z0-9_./+$:-]+ [0-9]+:[0-9]+\]\n\Z")
BLOCK=8<<20


def lines(fp):
    seen=done=0
    for row in fp:
        seen+=len(row)
        if seen-done>=BLOCK:
            os.posix_fadvise(fp.fileno(),done,BLOCK,os.POSIX_FADV_DONTNEED)
            done+=BLOCK
        yield row


def compact(src,out):
    raw=hashlib.sha256()
    thin=hashlib.sha256()
    short=False
    count=0
    with src.open("rb",buffering=1<<20) as fr,out.open("xb",buffering=1<<20) as fw:
        for row in lines(fr):
            raw.update(row)
            if short and row.endswith(b"]\n"):
                at=row.rfind(b" @[")
                if at>=0 and FILENAME.fullmatch(row[at+3:-2]):
                    row=row[:at]+LOC
                    count+=1
            elif row==b"]]\n":
                short=True
            thin.update(row)
            fw.write(row)
    require(count>1000 and out.stat().st_size<src.stat().st_size,"No compression")
    # Compare every changed line by a second path. A locator must be a
    # complete terminal token following a space outside all strings.
    revised=0
    with src.open("rb",buffering=1<<20) as a,out.open("rb",buffering=1<<20) as b:
        for i,(x,y) in enumerate(zip(lines(a),lines(b),strict=True)):
            if x==y:
                continue
            require(i>1 and y.endswith(LOC),"Unexpected edit")
            pos=len(y)-len(LOC)
            require(x[:pos]==y[:pos] and SUFFIX.fullmatch(x,pos) and
                    (b'"' not in x[:pos] or re.sub(rb'\\.',b'',x[:pos]).count(b'"')%2==0),
                    "Non-location changed")
            revised+=1
    require(count==revised,"Location count")
    return dict(raw=raw.hexdigest(),packed=thin.hexdigest(),count=count,lines=i+1,
                original_bytes=src.stat().st_size,bytes=out.stat().st_size,script=digest(Path(__file__)))


def develop(root,probe,out):
    from core import lower
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    saved=json.loads((probe/"result.json").read_text())
    require(saved["status"]=="LAB_SPLIT_VERIFIED","Use the two-stage probe")
    src=pin(probe/"VFEX0/LabUnit.fir",saved["fir"])
    out.mkdir()
    path=out/"LabUnit.fir"
    stats=compact(src,path)
    target=out/"lowered"
    target.mkdir()
    cmd=lower(root,path,target,short=True)
    with (out/"lower.log").open("xb") as log:
        subprocess.run(cmd,cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)
    def sources(p):
        return {s.name:digest(s) for s in p.iterdir() if s.is_file() and s.suffix in (".sv",".v",".vh")}
    old=sources(probe/"lowered")
    new=sources(target)
    require(old and old==new and all(new[k]==h for k,h in saved["sv"].items()),
            ("Different emitted RTL",sorted(k for k in old if old[k]!=new.get(k))[:10]))
    save(out/"result.json",dict(status="SOURCE_LOCATIONS_ONLY",stats=stats,command=cmd,rtl=old,
                                probe=digest(probe/"result.json"),firtool=digest(Path(cmd[0]))))
    print("SOURCE_LOCATIONS_ONLY",stats,len(old),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("probe",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    develop(Path.cwd(),a.probe.resolve(),a.out.resolve())
