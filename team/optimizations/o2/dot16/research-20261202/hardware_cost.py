"""Paired Nangate45 4 ns mapping of the archived dot16 FU and its VFEX4 parent."""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

from restore_nq import BASE, HASHES

INTEGRATION = "team/optimizations/o2/dot16/rtl-integration/"
BUNDLES = {
    ("f149", "parent"): ("evidence/production-validation-v1/raw.zip", "runs/parent-flag1-01/campaign/rtl/"),
    ("prefix", "parent"): ("cost/signed8/prefix/parent/raw.zip", "wsl/parent-01/feature1/rtl/"),
    ("f149", "fu"): ("cost/production-fu-common-nominal-20261107.zip", "raw/nominal-01/feature1/generated-rtl/"),
    ("prefix", "fu"): ("cost/signed8/prefix/raw.zip", "local-01/cost-feature1/rtl/"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("git_dir")
    parser.add_argument("liberty", type=Path)
    parser.add_argument("arm", choices=("f149", "prefix", "scalar16", "quad4", "selectable", "mixed-fu"))
    parser.add_argument("boundary", choices=("parent", "fu", "prototype"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--sv2v", type=Path, required=True)
    parser.add_argument("--core-inputs", type=Path, help="verified full-core module closure from stage_core_cost.py")
    args = parser.parse_args()
    out, lib = args.out.resolve(), args.liberty.resolve(strict=True)
    out.mkdir(parents=True, exist_ok=False)
    def frozen(path):
        return subprocess.check_output(["git", "--git-dir=" + args.git_dir, "show", f"{BASE}:{path}"])
    def command(argv, label):
        with (out / (label+".log")).open("w") as log:
            subprocess.run(argv, cwd=out, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=1800)
    def dump(name, value):
        (out / name).write_text(json.dumps(value, indent=2) + "\n")
    rtl = out / "rtl"
    rtl.mkdir()
    prototype = args.boundary == "prototype"
    top = {"parent":"ExeUnit","fu":"CommonFuCostTop","prototype":"GroupDot"}[args.boundary]
    if args.core_inputs:
        if args.arm not in ("f149","prefix") or prototype:
            parser.error("--core-inputs measures an actual core's FU or parent")
        stage = args.core_inputs.resolve()
        manifest = json.loads((stage/"manifest.json").read_text())
        if manifest["base"]!=BASE or manifest["emulators"]!={n:HASHES[n] for n in ("f149","prefix")}:
            raise ValueError("Unexpected full-core source binding")
        top = manifest[args.boundary]
        binding = manifest["cores"][args.arm]
        for name in binding[args.boundary]:
            source = (stage/args.arm/name).read_bytes()
            if hashlib.sha256(source).hexdigest()!=binding["pins"][name]:
                raise ValueError(f"Changed generated source: {name}")
            (rtl/name).write_bytes(source)
        bundle, prefix = str(stage/"manifest.json"), args.arm+"/"
    elif prototype:
        if args.arm not in ("scalar16", "quad4", "selectable"):
            parser.error("prototype requires a standalone arithmetic arm")
        bundle, prefix = "local", "multi/"
        (rtl/"GroupDot.sv").write_bytes((Path(__file__).parent/"multi/GroupDot.sv").read_bytes())
    else:
        if args.arm=="mixed-fu" and args.boundary!="fu":parser.error("mixed-fu is an FU boundary experiment")
        bundle, prefix = BUNDLES["f149" if args.arm=="mixed-fu" else args.arm, args.boundary]
        with zipfile.ZipFile(io.BytesIO(frozen(INTEGRATION+bundle))) as z:
            for entry in z.namelist():
                if not entry.startswith(prefix) or not entry.endswith(".sv"):
                    continue
                name = Path(entry).name
                if name not in ("LogPerfEndpoint.sv", "VDotElasticParentTestTop.sv"):
                    (rtl / name).write_bytes(z.read(entry))
        if args.arm=="mixed-fu":
            sys.path.insert(0,str(Path(__file__).resolve().parent/"multi"))
            from fu_variant import apply
            apply(rtl)
    if args.boundary == "parent":
        gate = rtl / "ClockGate.sv"
        if not all(x in gate.read_text() for x in ("EN = TE | E", "assign Q = CK & EN")):
            raise ValueError("ICG functional binding changed")
        mapping = frozen("team/optimizations/o2/r3-div-gate/c1/evidence/20261025-screen/payload/work/parent-map-01/ClockGate.map.v")
        (rtl / "ClockGate.map.v").write_bytes(mapping)
    for helper in ("canonical", "compact"):
        (out / (helper+".py")).write_bytes(frozen("team/optimizations/o4/"+helper+".py"))
    sys.path.insert(0, str(out))
    import canonical
    import compact

    files = [p for p in sorted(rtl.iterdir()) if p.name != "ClockGate.sv"]
    pins = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in rtl.iterdir()}
    dump("identity.json", dict(rtl_sha256=pins, liberty_sha256=hashlib.sha256(lib.read_bytes()).hexdigest(),
                               archive=bundle, member_prefix=prefix, top=top, period_ns=4, load_ff=5))
    (out/"abc.constr").write_text("set_driving_cell BUF_X1\nset_load 5.0\n")
    converter = args.sv2v.resolve(strict=True)
    if hashlib.sha256(converter.read_bytes()).hexdigest() != "b80a8ac6212aa72a196d9d6129cda35f16dbfa799ec61848c46321f845b6b635":
        raise ValueError("Expected sv2v v0.0.13 Linux release")
    with (out/"design.v").open("w") as design, (out/"sv2v.log").open("w") as log:
        subprocess.run([converter, "-DSYNTHESIS", *files], stdout=design, stderr=log, check=True)
    modes = {"scalar16":0,"quad4":1,"selectable":2}
    params = [f"chparam -set FOUR_RESULTS {modes[args.arm]} {top}"] if prototype else []
    ys = [f"read_liberty -lib {lib}", "read_verilog design.v", *params,
          f"hierarchy -check -top {top}", "proc", "opt", f"synth -top {top} -flatten -noabc",
          f"dfflibmap -liberty {lib}",
          f"abc -exe /usr/bin/berkeley-abc -liberty {lib} -D 4000 -constr abc.constr",
          "clean", "check -assert", f"stat -liberty {lib}", "write_json mapped.json"]
    (out/"map.ys").write_text("\n".join(ys)+"\n")
    command(["yosys","-T","-s","map.ys"], "map")
    m = json.loads((out/"mapped.json").read_text())["modules"][top]
    nets = {n:(p["direction"],len(p["bits"])) for n,p in m["ports"].items()}
    counts = Counter(c["type"] for c in m["cells"].values())
    if counts["CLKGATETST_X1"] != (3 if args.boundary=="parent" else 0):
        raise ValueError("Unexpected ICG count")
    area, = re.findall(r"Chip area for module .*?:\s*([0-9.]+)", (out/"map.log").read_text())
    by_name = canonical.emit(m,top,out/"sta.v")
    (out/"readback.ys").write_text(f"read_liberty -lib {lib}\nread_verilog sta.v\nhierarchy -check -top {top}\nwrite_json readback.json\n")
    command(["yosys","-Q","-T","-s","readback.ys"], "readback")
    reread = json.loads((out/"readback.json").read_text())["modules"][top]
    if compact.topology(m) != compact.topology(canonical.bind(reread,m,by_name),True):
        raise ValueError("Serialization changed cell connectivity")
    del reread
    tcl = [f"read_liberty {lib}", "set_cmd_units -time ns -capacitance fF", "set_wire_load_mode top",
           "set_wire_load_model -name 5K_hvratio_1_1", "read_verilog sta.v", f"link_design {top}",
           "create_clock -name core_clk -period 4.0 [get_ports clock]",
           "set_clock_uncertainty 0.05 [get_clocks core_clk]", "set_clock_transition 0.05 [get_clocks core_clk]",
           "set inputs {}", 'foreach p [all_inputs] {if {[get_full_name $p] ne "clock"} {lappend inputs $p}}',
           "set outputs [all_outputs]", "set_input_delay -max 0.1 -clock core_clk $inputs",
           "set_output_delay -max 0.1 -clock core_clk $outputs", "set_input_transition 0.05 $inputs",
           "set_load 5.0 $outputs", "set sta_crpr_enabled 0"]
    scan_ports = mapped_scan_ports(m)
    if args.boundary=="parent":
        if len(set(scan_ports))!=3 or any(not p.endswith("cgen") for p in scan_ports):
            raise ValueError("Each clock gate must have a distinct external test enable")
        tcl += [f"set_case_analysis 0 [get_ports {p}]" for p in sorted(scan_ports)]
    groups={"global":"", "r2r":"-from $q -to $d", "i2r":"-from $inputs -to $d",
            "r2o":"-from $q -to $outputs", "i2o":"-from $inputs -to $outputs",
            "ready":"-from [get_ports io_out_ready] -to [get_ports io_in_ready]"}
    if prototype:
        groups["ready"] = "-from [get_ports out_ready] -to [get_ports in_ready]"
    tcl += ["set q [all_registers -output_pins]", "set d [all_registers -data_pins]"]
    for name, path_filter in groups.items():
        tcl += [f"report_checks {path_filter} -path_delay max -digits 6 -format full_clock_expanded -no_line_splits > {name}.rpt"]
    tcl += ["check_setup -verbose > setup.rpt", 'puts "TIMING_COMPLETE"', "exit"]
    (out/"timing.tcl").write_text("\n".join(tcl)+"\n")
    command(["sta","-exit","timing.tcl"], "sta")
    log=(out/"sta.log").read_text()
    if "TIMING_COMPLETE" not in log or re.search(r"^Error[: ]",log,re.M):
        raise ValueError("OpenSTA failed to read or execute the analysis")
    paths={}
    for name in groups:
        report=(out/(name+".rpt")).read_text()
        paths[name], _ = worst_setup_path(report)
    audited = audit_setup(out,m,by_name,scan_ports)
    dump("coverage.json",audited)
    dump("result.json",dict(status="MAPPED_AND_TIMED",top=top,arm=args.arm,area=float(area),
                            ports=nets,cell_counts=counts,setup_slack_ns=paths))
    print(top,args.arm,area,paths)


def worst_setup_path(report):
    # OpenSTA returns one path per path group. The first may be reset recovery.
    paths = []
    for block in re.split(r"(?m)(?=^Startpoint: )", report):
        if not block.startswith("Startpoint: "):
            continue
        matches = re.findall(r"^\s*(-?[\d.]+)\s+slack \((?:MET|VIOLATED)\)",block,re.M)
        if len(matches)!=1:
            raise ValueError("Incomplete timing path in OpenSTA report")
        paths.append((float(matches[0]),block))
    if not paths:
        raise ValueError("Missing setup path")
    return min(paths,key=lambda path:path[0])


def mapped_scan_ports(m):
    scan_ports = []
    for cell in m["cells"].values():
        if cell["type"]=="CLKGATETST_X1":
            selected, = [p for p,v in m["ports"].items()
                         if v["direction"]=="input" and v["bits"]==cell["connections"]["SE"]]
            scan_ports.append(selected)
    return scan_ports


def audit_setup(out,m,by_name,scan_ports=None):
    """Check every reported exception against a constant port or case-disabled ICG pin."""
    if scan_ports is None:
        scan_ports = mapped_scan_ports(m)
    floating = (out/"setup.rpt").read_text().splitlines()
    constants, disabled = [], {}
    for line in floating:
        if line.startswith("Warning: There are ") and line.endswith(" unconstrained endpoints."):
            continue
        se = re.fullmatch(r"  (c\d+)/SE",line)
        if se:
            cell = m["cells"][by_name[se[1]]]
            net = cell["connections"]["SE"]
            ports = [p for p in scan_ports if m["ports"][p]["bits"]==net]
            if cell["type"]!="CLKGATETST_X1" or len(ports)!=1 or f"set_case_analysis 0 [get_ports {ports[0]}]" not in (out/"timing.tcl").read_text().splitlines():
                raise ValueError(f"Unconstrained non-test gate pin {line}")
            disabled[line.strip()]=ports[0]
            continue
        pin = re.fullmatch(r"  ([\w]+)(?:\[(\d+)\])?",line)
        if not pin or not pin[1] in m["ports"] or m["ports"][pin[1]]["bits"][int(pin[2] or 0)] not in ("0","1"):
            raise ValueError(f"Timing-coverage audit needed for {line!r}")
        constants.append(line.strip())
    return dict(constant_outputs=constants,disabled_test_enable=disabled,other_unconstrained=[])


if __name__=="__main__":
    main()
