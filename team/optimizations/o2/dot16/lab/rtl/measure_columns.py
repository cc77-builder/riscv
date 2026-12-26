"""Like-for-like combinational area and virtual-clock timing of the two reduction banks."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from prove_columns import DIRECT,SOURCE,STATIC,WIDTHS
from common import digest,pin,require,save
from cost import LIB,SV2V,frozen
import output_drive
from hardware_cost import audit_setup,worst_setup_path


def measure(folder,source,vlen,lib,converter):
    import canonical
    import compact
    top=source.stem
    folder.mkdir()
    def run(cmd,name,to=None):
        with (folder/(name+".log")).open("xb") as f:
            if to:
                with (folder/to).open("xb") as z:
                    subprocess.run(cmd,cwd=folder,check=True,stdout=z,stderr=f,timeout=240)
            else:
                subprocess.run(cmd,cwd=folder,check=True,stdout=f,stderr=subprocess.STDOUT,timeout=240)
    with (folder/"design.v").open("xb") as v,(folder/"sv2v.log").open("xb") as f:
        subprocess.run([converter,source.name],cwd=source.parent,check=True,stdout=v,stderr=f)
    (folder/"abc.constr").write_text("set_driving_cell BUF_X1\nset_load 5.0\n")
    opts=[f"read_liberty -lib {lib}","read_verilog design.v",f"chparam -set VLEN {vlen} {top}",
          f"hierarchy -check -top {top}","proc","opt",f"synth -top {top} -flatten -noabc",
          f"abc -exe /usr/bin/berkeley-abc -liberty {lib} -D 4000 -constr abc.constr","clean",
          "check -assert",f"stat -liberty {lib}","write_json mapped.json"]
    (folder/"map.ys").write_text("\n".join(opts)+"\n")
    run(["yosys","-T","-s","map.ys"],"map")
    m=json.loads((folder/"mapped.json").read_text())["modules"][top]
    require({name:(p["direction"],len(p["bits"])) for name,p in m["ports"].items()}==
            dict(products=("input",2*vlen),mode=("input",2),value=("output",128)),"Ports")
    counts=Counter(c["type"] for c in m["cells"].values())
    require(counts and all("_X" in k and not re.search(r"DFF|DLH|DLL|CLKGATE",k) for k in counts),
            "Combinational only")
    area,=re.findall(r"Chip area for module .*?:\s*([0-9.]+)",(folder/"map.log").read_text())
    raw=timing(folder,m,top,lib,run)
    driven,index=output_drive.insert(m)
    output_drive.contract(m,driven,index)
    buf=output_drive.spec(lib)
    buffered_area=float(area)+buf["area"]*len(index)
    save(folder/"isolation.json",dict(config=buf,instances=index))
    leg=folder/"buffered"
    leg.mkdir()
    def launch(cmd,name):
        with (leg/(name+".log")).open("xb") as log:
            subprocess.run(cmd,cwd=leg,check=True,stdout=log,stderr=subprocess.STDOUT,timeout=240)
    fixed=timing(leg,driven,top,lib,launch)
    cell_area,=re.findall(r"Chip area for module .*?:\s*([0-9.]+)",(leg/"readback.log").read_text())
    require(abs(float(cell_area)-buffered_area)<1e-5,"Buffer area")
    line=dict(top=top,vlen=vlen,area=float(area),counts=counts,**raw,buffers=len(index),
              buffered_area=buffered_area,buffered=fixed,
              files={p.relative_to(folder).as_posix():digest(p) for p in sorted(folder.rglob("*")) if p.is_file()})
    save(folder/"result.json",line)
    print(top,vlen,area,len(index),raw["slack"]["global"],fixed["slack"],flush=True)
    return line


def timing(folder,m,top,lib,run):
    import canonical
    import compact
    by_name=canonical.emit(m,top,folder/"sta.v")
    lines=[f"read_liberty -lib {lib}","read_verilog sta.v",f"hierarchy -check -top {top}",
           f"stat -liberty {lib}","write_json readback.json"]
    (folder/"readback.ys").write_text("\n".join(lines)+"\n")
    run(["yosys","-Q","-T","-s","readback.ys"],"readback")
    reread=json.loads((folder/"readback.json").read_text())["modules"][top]
    require(compact.topology(m)==compact.topology(canonical.bind(reread,m,by_name),True),"Netlist changed")
    tcl=[f"read_liberty {lib}","set_cmd_units -time ns -capacitance fF","set_wire_load_mode top",
        "set_wire_load_model -name 5K_hvratio_1_1","read_verilog sta.v",f"link_design {top}",
        "create_clock -name boundary -period 4.0","set_clock_uncertainty 0.05 [get_clocks boundary]",
        "set_input_delay -max 0.1 -clock boundary [all_inputs]",
        "set_output_delay -max 0.1 -clock boundary [all_outputs]","set_input_transition 0.05 [all_inputs]",
        "set_load 5.0 [all_outputs]","set sta_crpr_enabled 0"]
    specs={"global":"[all_inputs]","products":"[get_ports products*]","mode":"[get_ports mode*]"}
    for name,ports in specs.items():
        tcl.append(f"report_checks -from {ports} -to [all_outputs] -path_delay max -digits 6 "
                   f"-format full_clock_expanded -no_line_splits > {name}.rpt")
    tcl+=["check_setup -verbose > setup.rpt",'puts "TIMING_COMPLETE"',"exit"]
    (folder/"timing.tcl").write_text("\n".join(tcl)+"\n")
    run(["sta","-exit","timing.tcl"],"sta")
    msg=(folder/"sta.log").read_text()
    require("TIMING_COMPLETE" in msg and not re.search(r"^Error[: ]",msg,re.M),"STA failed")
    setup=audit_setup(folder,m,by_name,[])
    slacks={n:worst_setup_path((folder/(n+".rpt")).read_text())[0] for n in specs}
    require(slacks["global"]==min(slacks["products"],slacks["mode"]),"Missing path")
    return dict(setup=setup,slack=slacks)


def main(root,out,screen=False):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive build")
    lib=pin(Path(os.environ["NANGATE45_LIB"]).resolve(),LIB)
    converter=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    out.mkdir()
    sources=[STATIC] if screen else [SOURCE,DIRECT,STATIC]
    for name in ("canonical","compact"):
        (out/(name+".py")).write_bytes(frozen(f"team/optimizations/o4/{name}.py"))
    sys.path.insert(0,str(out))
    for src in sources:
        (out/src.name).write_bytes(src.read_bytes())
    tools={s:digest(Path(shutil.which(s)).resolve()) for s in ("yosys","berkeley-abc","sta")}
    plan=dict(tools=tools,liberty=LIB,converter=SV2V,script=digest(Path(__file__)),
              output_drive=digest(Path(output_drive.__file__)),
              inputs={p.name:digest(p) for p in sorted(out.iterdir())})
    save(out/"plan.json",plan)
    rows=[]
    for vlen in WIDTHS:
        result=[measure(out/(src.stem+str(vlen)),out/src.name,vlen,lib,converter) for src in sources]
        if screen:
            continue
        a,b,c=result
        buffered={label:dict(area=t["buffered_area"],count=t["buffers"],slack=t["buffered"]["slack"]["global"],
                             saved=1-t["buffered_area"]/b["buffered_area"])
                  for label,t in zip(("columns","direct","late"),result,strict=True)}
        rows.append(dict(vlen=vlen,columns=a["area"],direct=b["area"],saved=1-a["area"]/b["area"],
                         late=c["area"],saved_late=1-c["area"]/b["area"],buffered=buffered,
                         slack_columns=a["slack"]["global"],slack_direct=b["slack"]["global"],
                         slack_late=c["slack"]["global"]))
    for src in sources:
        pin(src,plan["inputs"][src.name])
    save(out/"result.json",dict(status="SCREEN_ONLY" if screen else "MAPPED_COLUMNS",
                                 plan=digest(out/"plan.json"),comparison=rows))
    print(rows,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--screen",action="store_true")
    a=p.parse_args()
    main(Path.cwd(),a.out.resolve(),a.screen)
