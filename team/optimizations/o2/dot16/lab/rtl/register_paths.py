"""Find RTL names of the actual timing registers, using canonical instance and net IDs."""
from pathlib import Path
import argparse
import json
import os
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common import require,save,digest


def locate(f,marker):
    # Do not expand a complete 160 MB Yosys netlist into Python dictionaries.
    while True:
        piece=f.read(1<<20)
        offset=piece.find(marker)
        if offset>=0:
            f.seek(offset-len(piece)+len(marker),1)
            return
        require(len(piece)==1<<20,"Missing "+repr(marker))
        f.seek(-len(marker)+1,1)


def names(path,net_ids):
    result={k:[] for k in net_ids}
    ids={str(n).encode():n for n in net_ids}
    with path.open("rb") as f:
        locate(f,b'\n    "ExeUnit": {\n')
        locate(f,b'\n      "netnames": {\n')
        while True:
            key=f.readline()
            if key.rstrip()==b"      }":
                break
            require(key.startswith(b'        "') and key.endswith(b': {\n'),"Net name")
            info=[]
            while True:
                field=f.readline()
                require(field,"Truncated Yosys output")
                if field in (b"        }\n",b"        },\n"):
                    break
                info.append(field)
            raw=b"{"+b"".join(info)+b"}"
            if not any(i in raw for i in ids):
                continue
            rec=json.loads(raw)
            if rec["hide_name"]:
                continue
            name=json.loads(key[8:-4])
            for i,bit in enumerate(rec["bits"]):
                if bit in result:
                    pos=len(rec["bits"])-1-i if rec.get("upto",0) else i
                    result[bit].append([name,pos+rec.get("offset",0)])
        os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED)
    return result


def trace(folder):
    cost=json.loads((folder/"result.json").read_text())
    require(cost["top"]=="ExeUnit" and cost["status"]=="MAPPED_AND_TIMED","Wrong boundary")
    ends={}
    wanted=set()
    for group in ("global","r2r","i2r","r2o"):
        report=folder/(group+".rpt")
        text=report.read_text()
        pair={}
        for tag in ("Startpoint","Endpoint"):
            m,=re.findall("^"+tag+r": (\S+) \(([^)]*)\)",text,re.M)
            label,kind=m
            is_reg="flip-flop" in kind
            require(is_reg==bool(re.fullmatch("c[0-9]+",label)),"Register naming")
            if is_reg:
                wanted.add(label)
            pair[tag]=label
        slack,=re.findall(r"(-?[\d.]+)\s+slack \((?:VIOLATED|MET)\)",text)
        require(float(slack)==cost["setup_slack_ns"][group],"Path mismatch")
        pair.update(slack=float(slack),report=digest(report))
        ends[group]=pair
    regs={}
    pin=re.compile(rb"^  (DFF\w*) (c\d+) \(.+\.Q\(n(\d+)\),")
    with (folder/"sta.v").open("rb") as f:
        for line in f:
            if not line.startswith(b"  DFF"):
                continue
            m=pin.match(line)
            if m and m[2].decode() in wanted:
                name=m[2].decode()
                require(name not in regs,"Repeated register")
                regs[name]=dict(cell=m[1].decode(),q=int(m[3]),line=line.decode().strip())
    require(set(regs)==wanted,"Missing register")
    net=names(folder/"mapped.json",{v["q"] for v in regs.values()})
    for reg in regs.values():
        reg["aliases"]=net[reg["q"]]
    return dict(registers=regs,paths=ends,cost=digest(folder/"result.json"))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    result=trace(a.folder)
    save(a.out,result)
    for k,v in result["registers"].items():
        print(k,v["q"],v["aliases"][:4])
