"""Compare the sequential f149 and prefix FU interfaces after synchronous reset."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def observe_stages(text, transfers=False, expected_fields=52):
    """Expose existing Q nets as read-only outputs for the induction hypothesis."""
    leaf = re.search(r"(?ms)^module VDotElastic\s*\((.*?)\);(.*?)^endmodule", text)
    regs = re.findall(r"^\s*reg\s+(?:\[(\d+):0\]\s+)?(\w+)\s*;", leaf[2], re.M)
    groups = {"pv": [("", "pValid")], "rv": [("", "rValid")],
              "pm": [(h,n) for h,n in regs if n.startswith(("pCtrl_","pPerf_"))],
              "rm": [(h,n) for h,n in regs if n.startswith(("rPacket_ctrl_","rPacket_perfDebugInfo_"))]}
    if transfers:
        groups.update(take=[("", "_pValid_T_2")], move=[("", "move")],
                      wide=[("", "isDot16")], exc=[("", "pCtrl_exceptionVec_2")])
    widths = {key:sum(int(h or 0)+1 for h,_ in fields) for key,fields in groups.items()}
    if len(groups["pm"]) != expected_fields or len(groups["rm"]) != expected_fields or widths["pm"] != widths["rm"]:
        raise ValueError("Unexpected stage metadata layout")
    names = ["obs_"+key for key in groups]
    suffix = ",\n"+",\n".join(names)
    decl = "\n".join(f"output wire [{widths[k]-1}:0] obs_{k};" for k in groups)
    assigns = "\n".join("assign obs_"+k+" = {"+",".join(n for _,n in fields)+"};" for k,fields in groups.items())
    updated = "module VDotElastic ("+leaf[1]+suffix+");\n"+decl+leaf[2]+assigns+"\nendmodule"
    text = text[:leaf.start()]+updated+text[leaf.end():]
    top = re.search(r"(?ms)^module CommonFuCostTop\s*\((.*?)\);(.*?)^endmodule", text)
    body, count = re.subn(r"\bVDotElastic dut\(", "VDotElastic dut("+",".join(f".{n}({n})" for n in names)+",", top[2])
    if count != 1:
        raise ValueError("Expected one VDotElastic instance")
    updated = "module CommonFuCostTop ("+top[1]+suffix+");\n"+decl+body+"endmodule"
    return text[:top.start()]+updated+text[top.end():], groups


def renamed_design(path, tag, transfers=False, expected_fields=52):
    text = path.read_text()
    top = re.search(r"(?ms)^module CommonFuCostTop\s*\((.*?)\);(.*?)^endmodule", text)
    declared = [s.strip() for s in top[1].split(",")]
    ports = re.findall(r"^\s*(input|output)\s+(?:wire\s+)?(?:\[(\d+):0\]\s+)?(\w+);", top[2], re.M)
    if declared != [n for _,_,n in ports]:
        raise ValueError("Top-level port declarations changed")
    text, groups = observe_stages(text, transfers, expected_fields)
    modules = re.findall(r"^module\s+(\w+)", text, re.M)
    pattern = r"\b(?:" + "|".join(modules) + r")\b"
    return re.sub(pattern, lambda m: tag+"_"+m[0], text), ports, groups


def harness(ports, groups):
    inputs = []
    wires = []
    outputs = []
    connections = {"a":[], "b":[]}
    for direction, high, name in ports:
        bits = f"[{high}:0] " if high else ""
        if direction == "input":
            inputs.append("input "+bits+name)
        else:
            outputs.append(name)
        for tag in connections:
            signal = name if direction == "input" else tag+"_"+name
            connections[tag].append(f".{name}({signal})")
            if direction == "output":
                wires.append(f"wire {bits}{signal};")
    for stage, fields in groups.items():
        width = sum(int(h or 0)+1 for h,_ in fields)
        for tag, conn in connections.items():
            signal = tag+"_"+stage
            wires.append(f"wire [{width-1}:0] {signal};")
            conn.append(f".obs_{stage}({signal})")
    lines = ["module check("+",\n".join(inputs+["output same","output changed_tag_same"])+");", *wires]
    for tag, conn in connections.items():
        lines.append(f"{tag}_CommonFuCostTop {tag}(\n"+",\n".join(conn)+");")
    fields = []
    for name in outputs:
        if name in ("io_in_ready","io_out_valid"):
            continue
        select = "[127:32]" if name=="io_out_bits_res_data" else ""
        fields.append(f"(a_{name}{select} == b_{name}{select})")
    lines += ["reg initialized = 1'b0;", "always @(posedge clock) if (reset) initialized <= 1'b1;",
              "wire flow_ok = (a_io_in_ready == b_io_in_ready) && (a_io_out_valid == b_io_out_valid);",
              "wire response_ok = "+" &&\n".join(fields)+";",
              "wire stages_ok = (a_pv == b_pv) && (a_rv == b_rv) && (!a_pv || a_pm == b_pm) && (!a_rv || a_rm == b_rm);",
              "assign same = !initialized || (stages_ok && flow_ok && (!a_io_out_valid || response_ok));",
              # Perturb only one valid response's ROB tag. Invalid cycles do not expose stale data.
              "assign changed_tag_same = same && (!initialized || !a_io_out_valid ||",
              "    (a_io_out_bits_ctrl_robIdx_value[0] == ~b_io_out_bits_ctrl_robIdx_value[0]));", "endmodule"]
    if "take" in groups:
        # These witnesses distinguish meaningful datapath state after reset
        # from arbitrary power-on register contents.
        lines.insert(-1, """reg p_written = 0, r_written = 0;
always @(posedge clock) begin
    if (reset) begin p_written <= 0; r_written <= 0; end
    else begin
        if (a_take) p_written <= 1;
        if (a_move) r_written <= 1;
    end
end
wire transfers_ok = a_take == b_take && a_take == (a_io_in_ready && io_in_valid) &&
    a_move == b_move && a_wide == b_wide &&
    (!a_move || (a_pv && p_written && a_exc == b_exc)) &&
    (!a_pv || p_written) && (!a_rv || r_written) && (!a_io_out_valid || a_rv);
""")
        if any(n == "research_clock_edge" for _,_,n in ports):
            lines[-2] = lines[-2].replace("else begin", "else if (research_clock_edge) begin")
        i = next(i for i,line in enumerate(lines) if line.startswith("assign same"))
        lines[i] = lines[i].replace("(stages_ok &&", "(transfers_ok && stages_ok &&")
    return "\n".join(lines)+"\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("f149", type=Path, help="sv2v design.v from the f149 FU cost run")
    p.add_argument("prefix", type=Path, help="sv2v design.v from the prefix FU cost run")
    p.add_argument("out", type=Path)
    p.add_argument("--cpu", type=int)
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if args.cpu is not None:
        os.sched_setaffinity(0,{args.cpu})
        os.nice(10)
    a, ports, groups = renamed_design(args.f149,"a")
    b, other, other_groups = renamed_design(args.prefix,"b")
    if ports != other or groups != other_groups:
        raise ValueError("The two FU interfaces differ")
    (out/"pair.v").write_text(a+"\n"+b+"\n"+harness(ports,groups))
    ys = out/"prove.ys"
    ys.write_text("""read_verilog -sv pair.v
hierarchy -check -top check
proc
flatten
opt -full
memory_map
opt -full
stat
sat -verify -tempinduct -seq 2 -maxsteps 8 -timeout 60 -prove same 1
sat -falsify -seq 6 -set-at 1 reset 1 -prove changed_tag_same 1 -show reset,io_in_valid,io_out_ready,a_io_out_valid,a_io_out_bits_ctrl_robIdx_value,b_io_out_bits_ctrl_robIdx_value -dump_vcd changed-tag.vcd
""")
    log = out/"solver.log"
    with log.open("wb") as f:
        result = subprocess.run(["yosys","-s",ys.name],cwd=out,stdout=f,stderr=subprocess.STDOUT,timeout=195)
    raw = log.read_text()
    expected_failure = "SAT proof finished - model found: FAIL!" in raw
    proved = "Induction step proven: SUCCESS!" in raw
    counterexample = out/"changed-tag.vcd"
    passes = result.returncode == 0 and proved and expected_failure and counterexample.is_file()
    outputs = {n:int(h or 0)+1 for d,h,n in ports if d=="output"}
    record = dict(status="PASS" if passes else "FAIL", f149=sha(args.f149),prefix=sha(args.prefix),
                  input_ports=sum(d=="input" for d,_,_ in ports),outputs=outputs,
                  compared_output_bits=sum(outputs.values())-32,excluded="io_out_bits_res_data[31:0]",
                  arbitrary_inputs_after_reset=True,compare_response_on_valid=True,induction=proved,
                  inductive_stage_fields={key:len(fields) for key,fields in groups.items()},
                  flipped_valid_rob_tag_detected=expected_failure,solver_returncode=result.returncode,
                  solver_log_sha256=sha(log),counterexample_sha256=sha(counterexample) if counterexample.exists() else None,
                  yosys=subprocess.check_output(["yosys","-V"],text=True).strip(),raw=str(out))
    (out/"result.json").write_text(json.dumps(record,indent=2)+"\n")
    print(record["status"],"induction",proved,"negative",expected_failure)
    return 0 if passes else 1


if __name__ == "__main__":
    raise SystemExit(main())
