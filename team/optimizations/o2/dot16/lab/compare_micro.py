"""Separate historical means, identical ELF replays and new candidate results."""
from collections import defaultdict
import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import zipfile
from common import pin,digest,require,save
from run import RELEASE
from observer import CHECK_SHA,micro_trace
from micro import parse

BASE_JSON="9959e77ab6143a0047378dd589b150430e22722abd34932a052a6442e7c138ec"
BASE=Path("submission/reports/evidence/sp1-4ns-comparison-20261108/performance-reference/METRICS.json")
SCENARIOS={"single":"single-1","chain":"chain-256","batch":"batch","stream":"stream"}


def compare(release,records):
    checker=pin(release/"team/workloads/unified-vdot/check.py",CHECK_SHA)
    sys.path.insert(0,str(checker.parent))
    import check
    pin(Path(check.__file__),CHECK_SHA)
    archive=pin(release/BASE,BASE_JSON)
    base=json.loads(archive.read_text())
    require(base["default_changed"] is False and base["stable_default"].startswith("0f "),"Wrong baseline")
    rows=[x for x in base["historical_workload_metrics"] if x["workload"] in SCENARIOS.values()]
    require(len(rows)==12 and all(x["historical_qualified"] for x in rows),"Historical scope")
    historical={(x["workload"],x["dataset"]):x["baseline"] for x in rows}
    sp1={(x["workload"],x["dataset"]):x["candidate"] for x in rows}
    require(len(historical)==12 and all(sp1[k]["rvv_mean_cycles"]==v["rvv_mean_cycles"]
                                      for k,v in historical.items()),"Historical candidates")
    runs={}
    reference=None
    inputs=None
    for rec in records:
        d=json.loads(rec.read_text())
        require(d["release"]==RELEASE and type(d["trace_qualified"]) is bool,"Wrong release or scope")
        path=pin(rec.with_suffix(".zip"),d["evidence"])
        hw=d["core"]
        with zipfile.ZipFile(path) as z:
            ids=[n for n in z.namelist() if n.endswith("/result.json") and n.count("/")==1]
            result=json.loads(z.read(ids[0]))
            require(len(ids)==1 and result["hardware"]==hw and hw not in runs and
                    result["trace_qualified"] is d["trace_qualified"] and
                    result["source"]==RELEASE and result["status"]=="UART_PASS" and
                    result["summary"]==d["summary"] and len(set(z.namelist()))==len(z.namelist()),"Run identity")
            checked_samples=[]
            for name,im in d["images"].items():
                from common import sha
                loc=ids[0].split("/")[0]+f"/{name}/"
                for item,h in ((f"micro/{name}/vdot-perf.bin",im["binary"]),
                               (f"micro/{name}/vdot-perf.elf",im["elf"]),
                               (loc+"result.json",im["evidence"]),(loc+"stdout.log",im["log"])):
                    require(sha(z.read(item))==h,item)
                manifest=json.loads(z.read(f"micro/{name}/data/manifest.json"))
                samples=parse(check,manifest,z.read(loc+"stdout.log").decode())
                info=json.loads(z.read(loc+"result.json"))
                require(info["samples"]==samples and info["image"]==im["binary"] and
                        info["hardware"]==d["hardware"] and info["exit_code"]==0 and
                        info["status"]=="UART_PASS" and info["reference"]==d["reference"],"Image identity")
                checked_samples.extend(samples)
                stderr=z.read(loc+"stderr.log")
                require(sha(stderr)==info["stderr"] and ("observer" in info)==d["trace_qualified"],"Observer identity")
                if d["trace_qualified"]:
                    with tempfile.TemporaryDirectory() as tmp:
                        elf=Path(tmp)/"vdot-perf.elf"
                        elf.write_bytes(z.read(f"micro/{name}/vdot-perf.elf"))
                        trace=micro_trace(check,manifest,elf,samples,stderr.decode("ascii"))
                    require(trace==info["observer"] and trace["counts"]==im["events"] and
                            sha(stderr)==im["observer"],"T13 comparison")
                else:
                    require(not stderr,"Unexpected stderr")
            require(checked_samples==result["samples"],"Aggregated UART rows")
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
                                      sp1_mean=sp1[name,idx][method+"_mean_cycles"],
                                      replay_mean=measured,saved_fraction=1-measured/old))
        runs[hw]=dict(source=digest(rec),emu=d["hardware"],trace_qualified=d["trace_qualified"],
                      summary=d["summary"],historical=cells,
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
