"""Re-measure the cell area and STA of the exact four frozen fullcore netlists."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from hardware_cost import worst_setup_path


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("root","receipt","liberty","out"):ap.add_argument(key,type=Path)
    a=ap.parse_args();a.out.mkdir()
    source=json.loads(a.receipt.read_bytes());report=[]
    for arm in source["arms"]:
        src=a.root/arm["run"];out=a.out/arm["run"];out.mkdir()
        if sha256((src/"sta.v").read_bytes()).hexdigest()!=arm["netlist_sha256"] or sha256(a.liberty.read_bytes()).hexdigest()!=arm["liberty_sha256"]:
            raise ValueError("Library or netlist mismatch")
        shutil.copyfile(src/"timing.tcl",out/"timing.tcl")
        (out/"sta.v").symlink_to(src/"sta.v")
        (out/"area.ys").write_text(f'read_liberty -lib {a.liberty}\nread_verilog sta.v\nhierarchy -check -top {arm["top"]}\nstat -liberty {a.liberty}\n')
        for args,name in ((["yosys","-s","area.ys"],"area.log"),(["sta","-exit","timing.tcl"],"sta.log")):
            with (out/name).open("wb") as f:subprocess.run(args,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True)
        areas=re.findall(r"Chip area for module.*?:\s*([\d.]+)",(out/"area.log").read_text())
        if len(areas)!=1 or abs(float(areas[0])-arm["area"])>1e-4:raise ValueError(areas)
        log=(out/"sta.log").read_text()
        if "TIMING_COMPLETE" not in log or re.search(r"^Error[: ]",log,re.M):raise ValueError(log[-1000:])
        slacks={k:worst_setup_path((out/(k+".rpt")).read_text())[0] for k in arm["slacks"]}
        if slacks!=arm["slacks"] or (out/"setup.rpt").read_bytes()!=(src/"setup.rpt").read_bytes():raise ValueError("STA changed")
        report.append(dict(top=arm["top"],arm=arm["arm"],area_um2=float(areas[0]),slack_ns=slacks,
                           netlist_sha256=arm["netlist_sha256"],timing_sha256=sha256((out/"timing.tcl").read_bytes()).hexdigest()))
    (a.out/"result.json").write_text(json.dumps(dict(library_sha256=arm["liberty_sha256"],period_ns=4,load_ff=5,arms=report),indent=2)+"\n")
    print([(v["arm"],v["top"],v["area_um2"],v["slack_ns"]["global"]) for v in report])


if __name__=="__main__":main()
