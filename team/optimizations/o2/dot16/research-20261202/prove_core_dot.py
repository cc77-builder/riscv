"""Check the dot units as emitted for the two actual full-core simulation builds."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from prove_prefix_controls import harness, renamed_design
from prove_prefix_data import Net, check_pipeline, digest, original_leafs, prefix_leafs, require, yosys
from restore_nq import BASE, HASHES

LEAF = Path(__file__).resolve().parent


def core_inputs(git_dir, out):
    def frozen(path):
        return subprocess.check_output(["git", f"--git-dir={git_dir}", "show", f"{BASE}:{path}"])
    inventory = json.loads((LEAF/"receipts/core-inventories01.json").read_text())
    require(inventory["base"] == BASE and
            all(inventory["emulators"][n] == HASHES[n] for n in ("f149", "prefix")), "Wrong core inventory")
    origin = inventory["f149_inventory"]
    with zipfile.ZipFile(io.BytesIO(frozen(origin["archive"]))) as original:
        record = original.read(origin["entry"])
        require(digest(record) == origin["sha256"], "Original core build inventory changed")
        pinned = json.loads(record)["generated_files"]
    source_zip = LEAF/"receipts/f149-core-dot-rtl.zip"
    sources = {}
    for core in ("f149", "prefix"):
        dest = out/core
        dest.mkdir()
        names = dict(inventory[core+"_only"], **{"VDotElastic.sv":inventory["differing"]["VDotElastic.sv"][core]})
        if core == "f149":
            blob = source_zip.read_bytes()
            prefix = ""
        else:
            meta = inventory["prefix_inventory"]
            index = frozen(meta["index"])
            require(digest(index) == meta["index_sha256"], "Prefix core inventory changed")
            entries = {r["name"]:r for r in json.loads(index)}
            blob = frozen(meta["archive"])
            prefix = "core-build-02/cwd/build/rtl/"
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            for name, expected in names.items():
                raw = archive.read(prefix+name)
                entry = pinned["rtl/"+name] if core == "f149" else entries[prefix+name]
                require(len(raw)==expected["bytes"]==entry["bytes"] and
                        digest(raw)==expected["sha256"]==entry["sha256"], f"Core input mismatch: {core} {name}")
                (dest/name).write_bytes(raw)
        sources[core] = dict(inputs=names,archive_sha256=digest(blob))
    return sources


def top(text, event_clock=False, sync_fault=False):
    pat = r"(?ms)^module VDotElastic\s*\((.*?)\);(.*?)^endmodule"
    dut = re.search(pat, text)
    names = [n.strip() for n in dut[1].split(",")]
    decl = [m[0].strip() for m in re.finditer(r"(?m)^\s*(?:input|output)\s+(?:wire\s+)?(?:\[\d+:0\]\s+)?\w+;",dut[2])]
    require(len(decl)==len(names)==81, "Unexpected full-core interface")
    body = dut[2]
    if event_clock:
        # The solver clock enumerates external events. A reset assertion clears
        # the actual asynchronous flops immediately. All remaining data flops
        # advance only for an original rising clock edge.
        ar = "always @(posedge clock or posedge reset)\n\t\tif (reset) begin"
        clk = "always @(posedge clock) begin"
        require(body.count("always @")==2 and body.count(ar)==body.count(clk)==1, "Clocking changed")
        async_part, data_part = body.split(clk)
        reset_gate = "reset && research_clock_edge" if sync_fault else "reset"
        async_part = async_part.replace(ar,f"always @(posedge clock)\n\t\tif ({reset_gate}) begin")
        require(async_part.count("end\n\t\telse begin")==1, "Unexpected reset branch")
        async_part = async_part.replace("end\n\t\telse begin","end\n\t\telse if (research_clock_edge) begin")
        body = "\ninput research_clock_edge;\n"+async_part+"always @(posedge clock) if (research_clock_edge) begin"+data_part
        names.append("research_clock_edge")
        decl.append("input research_clock_edge;")
        dut_text = "module VDotElastic (\n"+",\n".join(names)+"\n);"+body+"endmodule"
        text = text[:dut.start()]+dut_text+text[dut.end():]
    connect = [f".{n}({n})" for n in names]
    wrapper = "\nmodule CommonFuCostTop (\n"+",\n".join(names)+"\n);\n"+"\n".join(decl)
    return text+wrapper+"\nVDotElastic dut(\n"+",\n".join(connect)+"\n);\nendmodule\n"


def check_cells(core, out, text):
    path = out/core/"native.v"
    path.write_text(top(text))
    log = yosys(out, core+"-native", f"read_verilog -sv {path}\nhierarchy -check -top CommonFuCostTop\nproc\nopt -full\nwrite_json {core}/native.json\n")
    modules = json.loads((out/core/"native.json").read_text())["modules"]
    check_pipeline(modules, core=="prefix")
    if core=="f149":
        original_leafs(modules)
    leaf = Net(modules["VDotElastic"])
    asynchronous = {}
    for cell in leaf.cells.values():
        if cell["type"] != "$adff":
            continue
        c = cell["connections"]
        require(c["CLK"]==leaf.bits("clock") and c["ARST"]==leaf.bits("reset") and
                cell["parameters"]["CLK_POLARITY"]==cell["parameters"]["ARST_POLARITY"]==1 and
                cell["parameters"]["ARST_VALUE"] in ("0",0), "Unexpected asynchronous reset")
        name, = [n for n in ("pValid","rValid","stalled")
                 if n in leaf.module["netnames"] and leaf.bits(n)==c["Q"]]
        asynchronous[name] = "zero"
    # The stalled flag only feeds simulation assertions. Synthesis may discard it.
    require(set(asynchronous) in ({"pValid","rValid"}, {"pValid","rValid","stalled"}), "Missing resettable stage state")
    leaf.check_bus("pipelineStatus_pValid",leaf.bits("pValid"))
    leaf.check_bus("pipelineStatus_rValid",leaf.bits("rValid"))
    return dict(netlist_log=log,async_reset_flops=asynchronous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("git_dir",type=Path)
    parser.add_argument("sv2v",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--cpu",type=int)
    args=parser.parse_args()
    if args.cpu is not None:
        os.sched_setaffinity(0,{args.cpu})
        os.nice(10)
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    sources=core_inputs(args.git_dir,out)
    require(digest(args.sv2v.read_bytes())=="b80a8ac6212aa72a196d9d6129cda35f16dbfa799ec61848c46321f845b6b635","Wrong sv2v")
    designs=[]
    metadata=[]
    for tag,core in [("a","f149"),("b","prefix")]:
        path=out/core
        text=subprocess.check_output([str(args.sv2v),"-DSYNTHESIS",*sorted(path.glob("*.sv"))],text=True)
        (path/"design.v").write_text(text)
        sources[core].update(check_cells(core,out,text))
        if core=="prefix":
            arithmetic=prefix_leafs(args.git_dir,path,out,text)
        path_event=path/"event.v"
        path_event.write_text(top(text,event_clock=True))
        design,ports,groups=renamed_design(path_event,tag,transfers=True,expected_fields=49)
        metadata.append((ports,groups))
        designs.append(design)
        if core=="prefix":
            faulty=path/"sync-fault.v"
            faulty.write_text(top(text,event_clock=True,sync_fault=True))
            mutated,_,_=renamed_design(faulty,tag,transfers=True,expected_fields=49)
    require(metadata[0]==metadata[1],"Actual full-core FU interfaces differ")
    wrapper=harness(ports,groups)
    (out/"pair.v").write_text("\n".join(designs+[wrapper]))
    preparation="hierarchy -check -top check\nproc\nflatten\nopt -full\nmemory_map\nopt -full\n"
    pos=yosys(out,"induction","read_verilog -sv pair.v\n"+preparation+
              "sat -verify -tempinduct -seq 2 -maxsteps 8 -timeout 60 -prove same 1\n",["Induction step proven: SUCCESS!"])
    (out/"fault.v").write_text("\n".join([designs[0],mutated,wrapper]))
    controls="-set io_out_ready 0 -set io_flush_valid 0 -set io_in_bits_ctrl_fuOpType 1 -set io_in_bits_data_src_4 16 "
    controls+="-set io_in_bits_ctrl_vpu_vm 1 -set io_in_bits_ctrl_vpu_vill 0 -set io_in_bits_ctrl_vpu_vsew 0 -set io_in_bits_ctrl_vpu_vlmul 0 -set io_in_bits_ctrl_vpu_vstart 0 "
    seq=[(1,1,0),(0,1,1),(0,1,0),(1,0,0),(0,0,0)]
    for i,(rst,edge,valid) in enumerate(seq,1):
        controls+=f"-set-at {i} reset {rst} -set-at {i} research_clock_edge {edge} -set-at {i} io_in_valid {valid} "
    # Expose the architectural valid wires even if the main SAT property can
    # optimize unobserved logic. A pulse without a core clock must discard R.
    neg=yosys(out,"reset-pulse-negative","read_verilog -sv fault.v\n"+preparation+
              "sat -falsify -seq 5 -prove-skip 4 -prove flow_ok 1 "+controls+
              "-show reset,research_clock_edge,io_in_valid,a_io_out_valid,b_io_out_valid -dump_vcd reset-pulse.vcd\n",
              ["SAT proof finished - model found: FAIL!"])
    log=(out/"reset-pulse-negative.log").read_text()
    for name,value in [("a_io_out_valid",0),("b_io_out_valid",1)]:
        require(re.search(r"(?m)^\s*5\s+\\"+name+r"\s+"+str(value)+r"\s",log) is not None, "Wrong reset-pulse witness")
    result=dict(status="PASS",boundary="VDotElastic source modules from full-core builds, two-state functional logic",
                ports=len(ports)-1,input_ports=sum(d=="input" for d,_,_ in ports)-1,
                output_ports=sum(d=="output" for d,_,_ in ports),output_bits=sum(int(h or 0)+1 for d,h,_ in ports if d=="output"),
                sources=sources,core_emulators={n:HASHES[n] for n in ("f149","prefix")},
                reset="Arbitrary clock edges, asynchronous reset assertions and deassertions, including reset pulses without any rising clock",
                sources_for_prefix_arithmetic=arithmetic,metadata_fields_per_stage=len(groups["pm"]),
                induction_log_sha256=pos,synchronous_reset_fault_log_sha256=neg,
                counterexample_sha256=digest((out/"reset-pulse.vcd").read_bytes()),raw=str(out))
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result["status"],result["ports"],"ports",result["output_bits"],"output bits")


if __name__=="__main__":
    main()
