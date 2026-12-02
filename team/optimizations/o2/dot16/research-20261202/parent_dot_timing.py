"""Measure the actual VFEX4 arithmetic paths on its previously qualified mapped netlists."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from collect_cost import digest
from hardware_cost import worst_setup_path


def stage_pins(module, arm):
    nets = module["netnames"]
    products = ([f"Vdot.pProducts_{i}" for i in range(16)] if arm == "f149" else
                [f"Vdot.pRows_{i}_{j}" for i in range(2) for j in range(2)])
    result = ["Vdot.rPacket_res_data"]
    pins = {}
    for number,name in enumerate(sorted(module["cells"])):
        cell = module["cells"][name]
        if cell["type"] == "DFF_X1":
            bit, = cell["connections"]["Q"]
            pins[bit] = f"c{number}"
    stages = {}
    for stage,names,count in (("first",products,256 if arm=="f149" else 76),
                               ("result",result,32 if arm=="f149" else 20)):
        bits = [bit for name in names for bit in nets[name]["bits"]]
        if len(set(bits)) != count or len(bits) != count or any(bit not in pins for bit in bits):
            raise ValueError(f"Could not bind every {arm} {stage} register directly to a mapped Q pin")
        stages[stage] = {pins[bit]:f"{name}[{i}]" for name in names for i,bit in enumerate(nets[name]["bits"])}
    if stages["first"].keys() & stages["result"].keys():
        raise ValueError("Register stages overlap")
    return stages


def timed_paths(bundle, entry, out):
    arm = entry["arm"]
    out.mkdir()
    def member(name):
        return bundle.read(entry["run"]+"/"+name)
    mapped = member("mapped.json")
    if sha256(mapped).hexdigest() != entry["mapped_sha256"]:
        raise ValueError("Mapped JSON digest mismatch")
    module = json.loads(mapped)["modules"]["ExeUnit_17"]
    del mapped
    stages = stage_pins(module, arm)
    del module
    (out/"cells.json").write_text(json.dumps(stages,indent=2)+"\n")
    setup = member("timing.tcl").decode().split("report_checks ",1)[0]
    if setup.count("set_case_analysis 0") != 3 or setup.count("read_verilog sta.v") != 1:
        raise ValueError("Unexpected parent constraints")
    lib = Path(re.search(r"^read_liberty (.+)$",setup,re.M)[1])
    if digest(lib) != entry["liberty_sha256"]:
        raise ValueError("Timing library mismatch")
    tcl = [setup]
    def select(variable, objects, count):
        tcl.append(f"set {variable} [{objects}]")
        selected = "$" + variable
        tcl.append(f'if {{[llength {selected}] != {count}}} {{error "incomplete {variable} selection"}}')
    select("operands","get_ports {io_in_bits_src_0* io_in_bits_src_1*}",256)
    select("destinations","get_ports {io_out_bits_data_0* io_out_bits_data_1* io_out_bits_data_2*}",384)
    for stage,group in stages.items():
        for pin in ("Q","D"):
            select(stage+pin,"get_pins {"+" ".join(f"{c}/{pin}" for c in group)+"}",len(group))
    groups = {"global":"", "operands_to_first":"-from $operands -to $firstD",
              "first_to_result":"-from $firstQ -to $resultD",
              "result_to_outputs":"-from $resultQ -to $destinations",
              "any_to_first":"-to $firstD", "any_to_result":"-to $resultD"}
    for name,selection in groups.items():
        tcl.append(f"report_checks {selection} -path_delay max -digits 6 -format full_clock_expanded -no_line_splits > {name}.rpt")
    tcl += ['puts "DOT_PARENT_TIMING_COMPLETE"', "exit"]
    (out/"timing.tcl").write_text("\n".join(tcl)+"\n")
    netlist = member("sta.v")
    if sha256(netlist).hexdigest() != entry["netlist_sha256"]:
        raise ValueError("Mapped Verilog digest mismatch")
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        file = Path(scratch)/"sta.v"
        file.write_bytes(netlist)
        del netlist
        link = out/"sta.v"
        link.symlink_to(file.resolve())
        try:
            with (out/"sta.log").open("w") as log:
                subprocess.run(["sta","-exit","timing.tcl"],cwd=out,stdout=log,stderr=subprocess.STDOUT,
                               check=True,timeout=300)
        finally:
            link.unlink()
    log = (out/"sta.log").read_text()
    if "DOT_PARENT_TIMING_COMPLETE" not in log or re.search(r"^Error[: ]",log,re.M):
        raise ValueError(f"OpenSTA failed: {log[-1000:]}")
    paths={}
    aliases = {**stages["first"],**stages["result"]}
    for name in groups:
        report = out/(name+".rpt")
        slack, block = worst_setup_path(report.read_text())
        points={}
        for label in ("Startpoint","Endpoint"):
            point=re.search("^"+label+r": (\S+)",block,re.M)[1]
            points[label]=dict(mapped=point,signal=aliases.get(point,point))
        paths[name]=dict(slack_ns=slack,points=points,raw_sha256=digest(report))
    if paths["global"]["slack_ns"] != entry["slacks"]["global"]:
        raise ValueError("Global path failed to reproduce")
    return dict(arm=arm,netlist_sha256=entry["netlist_sha256"],parent_dff_x1=entry["cell_counts"]["DFF_X1"],
                first_registers=len(stages["first"]),
                result_registers=len(stages["result"]),paths=paths)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("integrated_receipt",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    receipt=json.loads(args.integrated_receipt.read_text())
    archive=Path(receipt["archive"])
    if digest(archive)!=receipt["archive_sha256"]:
        raise ValueError("Input archive digest mismatch")
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    rows=[]
    with zipfile.ZipFile(archive) as bundle:
        for entry in receipt["arms"]:
            if entry["top"]=="ExeUnit_17":
                rows.append(timed_paths(bundle,entry,out/entry["arm"]))
    if [r["arm"] for r in rows]!=["f149","prefix"]:
        raise ValueError("Both native parent netlists are required")
    (out/"result.json").write_text(json.dumps(dict(source_archive_sha256=digest(archive),arms=rows),indent=2)+"\n")
    for r in rows:
        print(r["arm"],{k:v["slack_ns"] for k,v in r["paths"].items()})


if __name__=="__main__":
    main()
