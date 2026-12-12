"""Separate historical means, identical ELF replays and new candidate results."""
from collections import defaultdict
import argparse
import json
from pathlib import Path
import statistics
import zipfile
from common import pin,digest,require,save
from run import RELEASE

BASE_JSON="9959e77ab6143a0047378dd589b150430e22722abd34932a052a6442e7c138ec"
BASE=Path("submission/reports/evidence/sp1-4ns-comparison-20261108/performance-reference/METRICS.json")
SCENARIOS={"single":"single-1","chain":"chain-256","batch":"batch","stream":"stream"}


def compare(release,records):
    archive=pin(release/BASE,BASE_JSON)
    base=json.loads(archive.read_text())
    require(base["default_changed"] is False and base["stable_default"].startswith("0f "),"Wrong baseline")
    rows=[x for x in base["historical_workload_metrics"] if x["workload"] in SCENARIOS.values()]
    require(len(rows)==12 and all(x["historical_qualified"] for x in rows),"Historical scope")
    historical={(x["workload"],x["dataset"]):x["baseline"] for x in rows}
    runs={}
    reference=None
    inputs=None
    for rec in records:
        d=json.loads(rec.read_text())
        require(d["release"]==RELEASE and not d["trace_qualified"],"Wrong release or scope")
        path=pin(rec.with_suffix(".zip"),d["evidence"])
        hw=d["core"]
        with zipfile.ZipFile(path) as z:
            ids=[n for n in z.namelist() if n.endswith("/result.json") and n.count("/")==1]
            result=json.loads(z.read(ids[0]))
            require(len(ids)==1 and result["hardware"]==hw and hw not in runs,"Run identity")
            for name,im in d["images"].items():
                from common import sha
                for item,h in ((f"micro/{name}/vdot-perf.bin",im["binary"]),
                               (f"micro/{name}/vdot-perf.elf",im["elf"]),
                               (ids[0].split("/")[0]+f"/{name}/stdout.log",im["log"])):
                    require(sha(z.read(item))==h,item)
        identity={name:(im["binary"],im["elf"],im["instret"]) for name,im in d["images"].items()}
        inputs=inputs or identity
        require(len(identity)==16 and identity==inputs,"Different guest inputs or ELF count")
        samples=result["samples"]
        reference=reference or samples
        require(len(samples)==len(reference)==d["total_windows"]==215,"Missing window")
        require(all({k:v for k,v in a.items() if k!="cycles"}==
                    {k:v for k,v in b.items() if k!="cycles"}
                    for a,b in zip(reference,samples,strict=True)),"Different workload or retired count")
        paired=defaultdict(dict)
        for x in samples:
            if x["stage"]=="performance" and x["phase"]=="measured":
                g=paired[x["scenario"],x["dataset"],x["method"]]
                require(x["repeat"] not in g,"Duplicate window")
                g[x["repeat"]]=x["cycles"]
        cells=[]
        for label,name in SCENARIOS.items():
            for idx in range(3):
                for method in ("vdot","rvv"):
                    values=paired[label,idx,method]
                    require(set(values)=={2,3,4,5},"Unpaired windows")
                    measured=statistics.mean(values.values())
                    old=historical[name,idx][method+"_mean_cycles"]
                    cells.append(dict(scenario=label,dataset=idx,method=method,november_mean=old,
                                      replay_mean=measured,saved_fraction=1-measured/old))
        runs[hw]=dict(source=digest(rec),emu=d["hardware"],summary=d["summary"],historical=cells,
                      changed_windows_vs_first=sum(a!=b for a,b in zip(reference,samples,strict=True)))
    return dict(release=RELEASE,baseline="historical 0f published means, no new stock run implied",
                metrics=BASE_JSON,first=next(iter(runs)),runs=runs)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("release",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("receipts",nargs="+",type=Path)
    a=p.parse_args()
    require(not a.output.exists(),"Preserve earlier comparison")
    report=compare(a.release,a.receipts)
    save(a.output,report)
    for name,d in report["runs"].items():
        print(name,d["changed_windows_vs_first"],max(abs(x["saved_fraction"]) for x in d["historical"]))
