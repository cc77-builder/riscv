"""Audit the mapped timing exceptions and retain a portable, checksummed evidence bundle."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile
from hardware_cost import audit_setup, worst_setup_path


def digest(path):
    sha=hashlib.sha256()
    with path.open("rb") as f:
        while block:=f.read(2**20): sha.update(block)
    return sha.hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("index",type=Path)
    p.add_argument("runs",type=Path,nargs="+")
    p.add_argument("--include-json-netlists",action="store_true",
                   help="archive the mapped and readback JSONs so their uncompressed copies can be reclaimed")
    args=p.parse_args()
    arms=[]
    with zipfile.ZipFile(args.archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for run in args.runs:
            result=json.loads((run/"result.json").read_text())
            ident=json.loads((run/"identity.json").read_text())
            m=json.loads((run/"mapped.json").read_text())["modules"][result["top"]]
            names={f"c{i}":name for i,name in enumerate(sorted(m["cells"]))}
            cov=audit_setup(run,m,names)
            (run/"coverage.json").write_text(json.dumps(cov,indent=2)+"\n")
            endpoints={}
            for report in ("global","r2r","i2r","r2o","i2o","ready"):
                slack, block = worst_setup_path((run/(report+".rpt")).read_text())
                if slack != result["setup_slack_ns"][report]:
                    raise ValueError(f"Timing summary disagrees with full report: {run} {report}")
                lines=block.splitlines()
                endpoints[report]={}
                for line in lines[:3]:
                    if not line.startswith(("Startpoint: ","Endpoint: ")): continue
                    key,value=line.split(": ",1)
                    cell=value.split()[0]
                    info={"timing_point":value}
                    if cell in names:
                        mapped=m["cells"][names[cell]]
                        info["mapped_cell"]=names[cell]
                        out_bits={b for n,bs in mapped["connections"].items()
                                  if mapped["port_directions"][n]=="output" for b in bs}
                        aliases=[n for n,v in m["netnames"].items() if not n.startswith("$") and out_bits.intersection(v["bits"])]
                        info["rtl_aliases"]=sorted(aliases,key=lambda s:(len(s),s))[:5]
                    endpoints[report][key]=info
            del m
            files=[*run.glob("*.rpt"),*run.glob("*.ys"),run/"map.log",run/"sta.log",run/"sv2v.log",
                   run/"readback.log",run/"abc.constr",run/"timing.tcl",run/"coverage.json",run/"identity.json",
                   run/"result.json",run/"sta.v",*sorted((run/"rtl").glob("*"))]
            if args.include_json_netlists:
                files.extend([run/"mapped.json",run/"readback.json"])
                files.extend(run.glob("result-before-*.json"))
            for f in files:z.write(f,run.name+"/"+str(f.relative_to(run)))
            arms.append(dict(run=run.name,top=result["top"],arm=result["arm"],area=result["area"],
                             slacks=result["setup_slack_ns"],endpoints=endpoints,cell_counts=result["cell_counts"],
                             liberty_sha256=ident["liberty_sha256"],period_ns=ident["period_ns"],
                             constant_outputs=len(cov["constant_outputs"]),disabled_test_enable=cov["disabled_test_enable"],
                             mapped_sha256=digest(run/"mapped.json"),readback_sha256=digest(run/"readback.json"),
                             netlist_sha256=digest(run/"sta.v")))
    with zipfile.ZipFile(args.archive) as z:
        if z.testzip() is not None:raise ValueError("Archive CRC failure")
    result=dict(archive=str(args.archive.resolve()),archive_sha256=digest(args.archive),
                archive_bytes=args.archive.stat().st_size,arms=arms)
    args.index.write_text(json.dumps(result,indent=2)+"\n")
    for arm in arms: print(arm["run"],arm["area"],arm["slacks"]["global"])


if __name__=="__main__":
    main()
