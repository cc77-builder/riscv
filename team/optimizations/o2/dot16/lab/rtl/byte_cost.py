"""Same-interface combinational timing for the fixed-point ALU plus independent EXU checks."""
from pathlib import Path
from collections import Counter
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from check_exu import verify
from common import HERE,digest,pin,require,save
from pathcheck import LOGIC
from cost import SV2V,LIB,frozen
from prove_byte import BYTE,SUB,iso
from collect import test
from register_paths import trace
from area import area,extract,byte_proof

TOP="VIntAdder64b"


def load(path):
    return json.loads(path.read_text())


def helper(root,name):
    p=root/(name+".py")
    p.write_bytes(frozen(f"team/optimizations/o4/{name}.py"))
    spec=importlib.util.spec_from_file_location(name,p)
    mod=importlib.util.module_from_spec(spec)
    require(name not in sys.modules,"Refusing to shadow helper")
    sys.modules[name]=mod
    spec.loader.exec_module(mod)
    return mod


def run(command,folder,out):
    with (folder/out).open("xb") as f:
        subprocess.run(command,cwd=folder,stdout=f,stderr=subprocess.STDOUT,timeout=120,check=True)


def measure(parent,name,sv,lib,conv,table,canonical,compact):
    p=parent/name
    p.mkdir()
    run([conv,*sv],p,"design.v")
    (p/"abc.constr").write_text("set_driving_cell BUF_X1\nset_load 5.0\n")
    yosys=[f"read_liberty -lib {lib}","read_verilog design.v",f"hierarchy -check -top {TOP}",
           "proc","opt",f"synth -top {TOP} -flatten -noabc",f"dfflibmap -liberty {lib}",
           f"abc -exe /usr/bin/berkeley-abc -liberty {lib} -D 4000 -constr abc.constr",
           "clean","check -assert",f"stat -liberty {lib}","write_json mapped.json"]
    (p/"map.ys").write_text("\n".join(yosys)+"\n")
    run(["yosys","-T","-s","map.ys"],p,"map.log")
    m=load(p/"mapped.json")["modules"][TOP]
    ports={k:(v["direction"],len(v["bits"])) for k,v in m["ports"].items()}
    require([sum(w for d,w in ports.values() if d==key) for key in ("input","output")]==[169,160],
            "Missing ALU ports")
    cells=Counter(c["type"] for c in m["cells"].values())
    require(all(LOGIC.fullmatch(k) for k in cells),"Unexpected cells: "+str([k for k in cells if not LOGIC.fullmatch(k)]))
    value,=re.findall(r"Chip area for module .*?:\s*([0-9.]+)",(p/"map.log").read_text())
    require(float(value)==float(area(cells,table)),"Wrong area")
    by_name=canonical.emit(m,TOP,p/"sta.v")
    (p/"readback.ys").write_text(f"read_liberty -lib {lib}\nread_verilog sta.v\n"
                                f"hierarchy -check -top {TOP}\nwrite_json readback.json\n")
    run(["yosys","-T","-s","readback.ys"],p,"readback.log")
    back=load(p/"readback.json")["modules"][TOP]
    topology=compact.topology(m)
    require(topology==compact.topology(canonical.bind(back,m,by_name),True),"Netlist changed")
    timing=[f"read_liberty {lib}","set_cmd_units -time ns -capacitance fF","set_wire_load_mode top",
            "set_wire_load_model -name 5K_hvratio_1_1","read_verilog sta.v",f"link_design {TOP}",
            "create_clock -name core_clk -period 4.0","set_clock_uncertainty 0.05 [get_clocks core_clk]",
            "set inputs [all_inputs]",
            "set outputs [all_outputs]","set_input_delay -max 0.1 -clock core_clk $inputs",
            "set_output_delay -max 0.1 -clock core_clk $outputs","set_input_transition 0.05 $inputs",
            "set_load 5.0 $outputs","set sta_crpr_enabled 0"]
    groups={"all":"$outputs","result":"[get_ports io_vd*]","cmp":"[get_ports io_cmpOut*]",
            "carry":"[get_ports io_toFixP_cout*]","pre_round":"[get_ports io_toFixP_vd*]"}
    for group,end in groups.items():
        timing.append(f"report_checks -from $inputs -to {end} -path_delay max -digits 6 "
                      f"-format full_clock_expanded -no_line_splits > {group}.rpt")
    timing.extend(["check_setup -verbose > setup.rpt",'puts "TIMING_COMPLETE"',"exit"])
    (p/"timing.tcl").write_text("\n".join(timing)+"\n")
    run(["sta","-exit","timing.tcl"],p,"sta.log")
    log=(p/"sta.log").read_text()
    require("TIMING_COMPLETE" in log and "Error:" not in log and not (p/"setup.rpt").read_text().strip(),
            "Unconstrained setup or tool failure")
    paths={}
    for key in groups:
        text=(p/(key+".rpt")).read_text()
        a,=re.findall(r"^Startpoint: (\S+)",text,re.M)
        b,=re.findall(r"^Endpoint: (\S+)",text,re.M)
        slack,=re.findall(r"(-?[\d.]+)\s+slack \((?:VIOLATED|MET)\)",text)
        arrival,=re.findall(r"^\s*(\d+\.\d+)\s+data arrival time",text,re.M)
        require(abs(float(arrival)+float(slack)-3.85)<3e-6,"Wrong timing budget")
        paths[key]=dict(start=a,end=b,slack=float(slack),arrival=float(arrival),delay=float(arrival)-0.1)
    require(min(q["slack"] for q in paths.values())==paths["all"]["slack"],"Timing groups")
    print(name,value,paths["all"],flush=True)
    return dict(ports=ports,area=float(value),cells=dict(cells),topology=topology,
                rtl={p.name:digest(p) for p in sv},paths=paths)


def package(root,out,stem):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    out.mkdir()
    conv=pin(Path(os.environ["OLD"])/"tools/sv2v",SV2V)
    lib=pin(Path(os.environ["NANGATE45_LIB"]).resolve(),LIB)
    table=extract(lib)
    canon=helper(out,"canonical")
    compact=helper(out,"compact")
    inputs={}
    tests={}
    logs=set()
    for suffix in ("","8"):
        src=root/("unitpaired"+suffix)
        before=root/("installed"+suffix)
        proof=byte_proof(HERE/"evidence",suffix)
        require(iso(root,before,src)==proof["source"],"Different SAT input")
        inputs[suffix or "16"]=proof["sha256"]
        results=test(src,root/("exupaired"+suffix),logs)
        require(results==test(root/("unitcarry"+suffix),root/("exucarry"+suffix),logs),"Changed EXU")
        tests[suffix or "16"]=results
    old=root/"unit8/VFEX0"/SUB
    require(verify(root/"unit8","VFEX0")["profile"]=="release","Wrong baseline")
    new=root/"unitpaired/VFEX0"
    named=trace(root/"map-unit8-ex0")
    require(named==load(root/"unit8-ex0-paths.json"),"Timing paths")
    source=root/"map-unit8-ex0"
    logs.update(source/(k+".rpt") for k in named["paths"])
    logs.update((source/"result.json",source/"identity.json",root/"unit8-ex0-paths.json"))
    pin(old,digest(source/"rtl"/SUB))
    data={key:measure(out,key,files,lib,conv,table,canon,compact)
          for key,files in (("before",[old]),("after",[new/BYTE,new/SUB]))}
    require(data["before"]["ports"]==data["after"]["ports"],"Wrong ALU interface")
    for k in ("timing.tcl","map.ys","abc.constr","readback.ys"):
        require(digest(out/"before"/k)==digest(out/"after"/k),"Changed setup")
    files={p.relative_to(out).as_posix():p for p in out.rglob("*") if p.is_file() and p.suffix!=".json"}
    files.update({p.relative_to(root).as_posix():p for p in logs})
    with zipfile.ZipFile(stem.with_suffix(".zip"),"x") as z:
        for k,p in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(k),p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    save(stem.with_suffix(".json"),dict(status="CHECKED_INT_ADDER",proofs=inputs,costs=data,
         tests=tests,baseline=named,liberty=LIB,converter=SV2V,checker=digest(Path(__file__)),
         tools={name:digest(Path(shutil.which(name)).resolve()) for name in ("yosys","berkeley-abc","sta")},
         files={k:digest(v) for k,v in files.items()},sha256=digest(stem.with_suffix(".zip"))))


if __name__=="__main__":
    package(Path.cwd(),Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
