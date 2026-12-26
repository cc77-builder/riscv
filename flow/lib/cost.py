"""对编入仿真器的执行单元 RTL 做逻辑综合与布局前时序估算。

比较边界是 VFEX0（向量乘加）与 VFEX4（向量除法，比赛版还含独立点积）两个完整执行单元。
条件：Nangate45 typical 库，4 ns 周期，0.05 ns 不确定性，输入输出各 0.1 ns，5 fF 负载。
只用于同条件下的相对比较，不代表布局布线后的频率、面积或功耗。
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from common import WORK, config, load, logged, need, save, sha
from env import environment
from build import cost_rtl

UNITS = {"VFEX0": "VIMacU", "VFEX4": "VIDiv"}
GATE = "module ClockGate(input TE, input E, input CK, output Q); CLKGATETST_X1 g(.CK(CK),.E(E),.SE(TE),.GCK(Q)); endmodule\n"


def closure(rtl, top):
    names = {p.stem for p in rtl.glob("*.sv")} | {p.stem for p in rtl.glob("*.v")}
    seen, todo = {}, [top]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        path = next(p for p in (rtl / f"{name}.sv", rtl / f"{name}.v") if p.exists())
        seen[name] = path
        text = path.read_text()
        todo += [w for w in set(re.findall(r"^\s*([A-Za-z_]\w*)\s+(?:#\s*\(.*?\)\s*)?[A-Za-z_]\w*\s*\(", text, re.M | re.S)) if w in names]
    return dict(sorted(seen.items()))     # 综合结果对文件顺序敏感，固定顺序才能复现


def find_unit(rtl, marker):
    hits = [p.stem for p in rtl.glob("ExeUnit*.sv") if re.search(rf"^\s*{marker}\s+\w+\s*\(", p.read_text(), re.M)]
    need(len(hits) == 1, f"找不到唯一包含 {marker} 的执行单元：{hits}")
    return hits[0]


def netlist(module, top, path):
    """按位写出标准单元网表。OpenSTA 不支持 assign 左侧的拼接，会跳过那些连线。"""
    def signal(b):
        return f"n{b}" if isinstance(b, int) else f"1'b{b}"

    ports, cells = module["ports"], module["cells"]
    names = [*ports, *(c["type"] for c in cells.values()), *(k for c in cells.values() for k in c["connections"])]
    need(all(re.fullmatch(r"[A-Za-z_]\w*", n) for n in names), "网表里有不能直接写出的名字")
    need(all(not c["parameters"] and all(len(b) == 1 for b in c["connections"].values()) for c in cells.values()),
         "网表里还有未映射到标准单元的逻辑")
    bits = {b for x in (*(p["bits"] for p in ports.values()), *(b for c in cells.values() for b in c["connections"].values()))
            for b in x if isinstance(b, int)}
    lines = [f"module {top}(" + ", ".join(ports) + ");"]
    for name, p in ports.items():
        need(p["direction"] in ("input", "output"), f"不支持的端口方向：{name}")
        width = len(p["bits"])
        lines.append(f"  {p['direction']} " + (f"[{width - 1}:0] " if width > 1 else "") + f"{name};")
    lines += [f"  wire n{b};" for b in sorted(bits)]
    for name, p in ports.items():
        for i, b in enumerate(p["bits"]):
            port = name if len(p["bits"]) == 1 else f"{name}[{i}]"
            lines.append(f"  assign {signal(b)} = {port};" if p["direction"] == "input" else f"  assign {port} = {signal(b)};")
    for i, (_, c) in enumerate(sorted(cells.items())):
        lines.append(f"  {c['type']} c{i} (" + ", ".join(f".{k}({signal(b[0])})" for k, b in c["connections"].items()) + ");")
    path.write_text("\n".join(lines) + "\nendmodule\n")


def synthesize(core, unit, rtl, tools, lib, e):
    top = find_unit(rtl, UNITS[unit])
    files = closure(rtl, top)
    out = WORK / "cost" / core / unit
    identity = dict(script=sha(Path(__file__)), rtl={k: sha(v) for k, v in sorted(files.items())}, library=sha(lib), top=top)
    if (out / "result.json").exists() and load(out / "result.json")["identity"] == identity:
        return load(out / "result.json")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    log, began = out / "run.log", time.time()
    (out / "gate.v").write_text(GATE)
    p = subprocess.run([tools["sv2v"], "-DSYNTHESIS", *[v for k, v in files.items() if k != "ClockGate"]],
                       capture_output=True, text=True)
    need(p.returncode == 0, "sv2v 失败：" + p.stderr[-500:])
    # Yosys 0.9 会把常量后紧跟的问号当成无关位，补一个空格不够，需要括号。
    text = re.sub(r"(\d+'h[0-9a-fA-F]+) \?", r"(\1) ?", p.stdout)
    (out / "design.v").write_text(text)
    (out / "abc.constr").write_text("set_driving_cell BUF_X1\nset_load 5.0\n")
    (out / "map.ys").write_text("\n".join([
        f"read_liberty -lib {lib}", "read_verilog gate.v design.v", f"hierarchy -check -top {top}", "proc", "opt",
        f"synth -top {top} -flatten -noabc", f"dfflibmap -liberty {lib}",
        f"abc -exe {tools['abc']} -liberty {lib} -D 4000 -constr abc.constr", "clean", "check -assert",
        f"stat -liberty {lib}", "write_json mapped.json"]) + "\n")
    logged([tools["yosys"], "-T", "-s", "map.ys"], log, out, e, f"综合 {core} {unit}")
    text = log.read_text()
    area = float(re.findall(r"Chip area for module .*?:\s*([0-9.]+)", text)[-1])
    cells = dict((k, int(v)) for k, v in re.findall(r"^\s+([A-Z]\w*_X\d+)\s+(\d+)\s*$", text[text.rindex("Number of cells"):], re.M))
    flops = sum(v for k, v in cells.items() if k.startswith(("DFF", "SDFF")))
    netlist(load(out / "mapped.json")["modules"][top], top, out / "sta.v")
    (out / "timing.tcl").write_text("\n".join([
        f"read_liberty {lib}", "set_cmd_units -time ns -capacitance fF", "set_wire_load_mode top",
        "set_wire_load_model -name 5K_hvratio_1_1", "read_verilog sta.v", f"link_design {top}",
        "create_clock -name core_clk -period 4.0 [get_ports clock]", "set_clock_uncertainty 0.05 [get_clocks core_clk]",
        "set_clock_transition 0.05 [get_clocks core_clk]", "set inputs {}",
        'foreach p [all_inputs] {if {[get_full_name $p] ne "clock"} {lappend inputs $p}}',
        "set_input_delay -max 0.1 -clock core_clk $inputs", "set_output_delay -max 0.1 -clock core_clk [all_outputs]",
        "set_input_transition 0.05 $inputs", "set_load 5.0 [all_outputs]", "set sta_crpr_enabled 0",
        "foreach p [all_inputs] {if {[string match *cgen* [get_full_name $p]]} {set_case_analysis 0 $p}}",
        "report_checks -path_delay max -digits 6 -format full_clock_expanded -no_line_splits > global.rpt",
        'puts "TIMING_COMPLETE"', "exit"]) + "\n")
    logged([tools["sta"], "-exit", "timing.tcl"], log, out, e, f"时序 {core} {unit}")
    text = log.read_text()
    need("TIMING_COMPLETE" in text and not re.search(r"^Error[: ]", text, re.M), f"OpenSTA 报错，见 {log}")
    slack = float(re.findall(r"(-?\d+\.\d+)\s+slack", (out / "global.rpt").read_text())[-1])
    result = dict(core=core, unit=unit, area=area, flops=flops, slack_ns=slack, seconds=round(time.time() - began), identity=identity)
    save(out / "result.json", result)
    print(f"  {core} {unit}: 面积 {area:,.3f} μm²，触发器 {flops:,}，最差裕量 {slack:+.6f} ns", flush=True)
    return result


def cost(cores, jobs):
    e = environment()
    tools = {k: shutil.which(v, path=os.pathsep.join([str(WORK / "tools/bin"), e["PATH"]]))
             for k, v in {"yosys": "yosys", "abc": "berkeley-abc", "sta": "sta", "sv2v": "sv2v"}.items()}
    missing = [k for k, v in tools.items() if not v]
    need(not missing, "缺少综合工具 " + "、".join(missing) + "，见 flow/README.md 的“面积与时序”一节")
    lib = Path(e.get("NANGATE45_LIB", "/nonexistent"))
    need(lib.exists(), "请把 NANGATE45_LIB 设为 NangateOpenCellLibrary_typical.lib 的路径")
    want = config()["cost"]["library_sha256"]
    need(sha(lib) == want, "标准单元库与记录的版本不同")
    c = config()
    rtl = {n: cost_rtl(n, c) for n in cores}
    work = [(n, u, rtl[n]) for u in UNITS for n in cores]
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(lambda x: synthesize(*x, tools, lib.resolve(), e), work))
    return 0
