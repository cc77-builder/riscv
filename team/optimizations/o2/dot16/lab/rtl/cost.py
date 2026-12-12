"""Measure the same synthesized boundaries on both sides of the VDOT move."""
import argparse
from collections import Counter
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
from check_exu import verify
from common import SRC,digest,pin,require,save
from hardware_cost import BASE,audit_setup,mapped_scan_ports
import pathcheck
from stage_core_cost import dependencies

LIB="8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1"
SV2V="b80a8ac6212aa72a196d9d6129cda35f16dbfa799ec61848c46321f845b6b635"
TOPS={"dot":("VFEX4","VDotElastic"),"mac":("VFEX0","VIMacU"),
      "ex0":("VFEX0","ExeUnit"),"ex4":("VFEX4","ExeUnit")}


def frozen(name):
    return subprocess.check_output(["git","--git-dir="+os.environ["GITDB"],"show",f"{BASE}:{name}"])


def map_unit(src,boundary,out):
    require((Path.cwd()/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive build")
    pin(SRC/"hardware_cost.py","b924bc47e74b9e6f0bce33e5b0b56dae11ac154fe6691479a659b920cf2daf04")
    pin(SRC/"stage_core_cost.py","5c50ae2b29fe4900311d860e8ad361dee22676223ad9d76bc0b320377f7ebc43")
    lib=pin(Path(os.environ["NANGATE45_LIB"]).resolve(),LIB)
    converter=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    unit,top=TOPS[boundary]
    plan=verify(src,unit)
    hw=plan["profile"]
    icg={"mac":0,"dot":0,"ex0":4,"ex4":3 if hw=="release" else 2}[boundary]
    folder=src/unit
    closure=dependencies(top,lambda name:(folder/name).read_bytes(),{p.stem for p in folder.glob("*.sv")})
    if unit=="VFEX0":
        require(("VDotFold" in closure)==(hw!="release"),"Unexpected MAC")
    else:
        require(("VDotElastic" in closure)==(hw=="release"),"Unexpected VDOT")
    out.mkdir()
    rtl=out/"rtl"
    rtl.mkdir()
    for name,source in closure.items():
        (rtl/(name+".sv")).write_bytes(source)
    if icg:
        gate=(rtl/"ClockGate.sv").read_text()
        require(all(x in gate for x in ("EN = TE | E","assign Q = CK & EN")),"ClockGate")
        mapping="team/optimizations/o2/r3-div-gate/c1/evidence/20261025-screen/payload/work/parent-map-01/ClockGate.map.v"
        (rtl/"ClockGate.map.v").write_bytes(frozen(mapping))
    for helper in ("canonical","compact"):
        (out/(helper+".py")).write_bytes(frozen(f"team/optimizations/o4/{helper}.py"))
    sys.path.insert(0,str(out))
    import canonical
    import compact

    def command(argv,name):
        with (out/(name+".log")).open("xb") as log:
            subprocess.run(argv,cwd=out,check=True,timeout=1800,stdout=log,stderr=subprocess.STDOUT)

    ids={p.name:digest(p) for p in sorted(rtl.iterdir())}
    tools={s:digest(Path(shutil.which(s)).resolve()) for s in ("yosys","berkeley-abc","sta")}
    save(out/"identity.json",dict(rtl_sha256=ids,liberty_sha256=LIB,sv2v=SV2V,exu=digest(src/"result.json"),
         profile=hw,top=top,period_ns=4,load_ff=5,tools=tools,boundary=boundary,script=digest(Path(__file__)),
         pathcheck=digest(Path(pathcheck.__file__))))
    files=[p for p in sorted(rtl.iterdir()) if p.name!="ClockGate.sv"]
    with (out/"design.v").open("xb") as design,(out/"sv2v.log").open("xb") as log:
        subprocess.run([converter,"-DSYNTHESIS",*files],stdout=design,stderr=log,check=True)
    (out/"abc.constr").write_text("set_driving_cell BUF_X1\nset_load 5.0\n")
    yosys=[f"read_liberty -lib {lib}","read_verilog design.v", f"hierarchy -check -top {top}","proc","opt",
           f"synth -top {top} -flatten -noabc",f"dfflibmap -liberty {lib}",
           f"abc -exe /usr/bin/berkeley-abc -liberty {lib} -D 4000 -constr abc.constr",
           "clean","check -assert",f"stat -liberty {lib}","write_json mapped.json"]
    (out/"map.ys").write_text("\n".join(yosys)+"\n")
    command(["yosys","-T","-s","map.ys"],"map")
    m=json.loads((out/"mapped.json").read_text())["modules"][top]
    counts=Counter(c["type"] for c in m["cells"].values())
    require(counts["CLKGATETST_X1"]==icg,"Mismatch in clock-gate count")
    area,=re.findall(r"Chip area for module .*?:\s*([0-9.]+)",(out/"map.log").read_text())
    by_name=canonical.emit(m,top,out/"sta.v")
    (out/"readback.ys").write_text(f"read_liberty -lib {lib}\nread_verilog sta.v\nhierarchy -check -top {top}\nwrite_json readback.json\n")
    command(["yosys","-Q","-T","-s","readback.ys"],"readback")
    reread=json.loads((out/"readback.json").read_text())["modules"][top]
    require(compact.topology(m)==compact.topology(canonical.bind(reread,m,by_name),True),"Netlist changed")
    del reread
    tcl=[f"read_liberty {lib}","set_cmd_units -time ns -capacitance fF","set_wire_load_mode top",
         "set_wire_load_model -name 5K_hvratio_1_1","read_verilog sta.v",f"link_design {top}",
         "create_clock -name core_clk -period 4.0 [get_ports clock]",
         "set_clock_uncertainty 0.05 [get_clocks core_clk]","set_clock_transition 0.05 [get_clocks core_clk]",
         "set inputs {}",'foreach p [all_inputs] {if {[get_full_name $p] ne "clock"} {lappend inputs $p}}',
         "set outputs [all_outputs]","set_input_delay -max 0.1 -clock core_clk $inputs",
         "set_output_delay -max 0.1 -clock core_clk $outputs","set_input_transition 0.05 $inputs",
         "set_load 5.0 $outputs","set sta_crpr_enabled 0"]
    scan=mapped_scan_ports(m)
    require(len(set(scan))==icg and all(s.endswith("cgen") for s in scan),"External test gate pins")
    tcl+=[f"set_case_analysis 0 [get_ports {s}]" for s in sorted(scan)]
    groups={"global":"","r2r":"-from $q -to $d","i2r":"-from $inputs -to $d",
            "r2o":"-from $q -to $outputs","i2o":"-from $inputs -to $outputs",
            "ready":"-from [get_ports io_out_ready] -to [get_ports io_in_ready]"}
    tcl+=["set q [all_registers -output_pins]","set d [all_registers -data_pins]"]
    for name,select in groups.items():
        tcl.append(f"report_checks {select} -path_delay max -digits 6 -format full_clock_expanded -no_line_splits > {name}.rpt")
    tcl+=["check_setup -verbose > setup.rpt",'puts "TIMING_COMPLETE"',"exit"]
    (out/"timing.tcl").write_text("\n".join(tcl)+"\n")
    command(["sta","-exit","timing.tcl"],"sta")
    log=(out/"sta.log").read_text()
    require("TIMING_COMPLETE" in log and not re.search(r"^Error[: ]",log,re.M),"OpenSTA failed")
    require(tuple(groups)==pathcheck.GROUPS,"Path groups changed")
    paths,empty=pathcheck.check(out,m)
    coverage=audit_setup(out,m,by_name,scan)
    coverage["empty_path_groups"]=empty
    save(out/"coverage.json",coverage)
    nets={n:(p["direction"],len(p["bits"])) for n,p in m["ports"].items()}
    require(verify(src,unit)==plan and ids=={p.name:digest(p) for p in rtl.iterdir()},"Changed inputs")
    save(out/"result.json",dict(status="MAPPED_AND_TIMED",top=top,arm=hw,area=float(area),
         ports=nets,cell_counts=counts,setup_slack_ns=paths,identity=digest(out/"identity.json")))
    print(hw,unit,top,area,paths,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("src",type=Path)
    p.add_argument("boundary",choices=TOPS.keys())
    p.add_argument("out",type=Path)
    a=p.parse_args()
    map_unit(a.src.resolve(),a.boundary,a.out.resolve())
