"""Compose the emitted FU's two-state arithmetic and pipeline equivalence certificates."""
import argparse
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from prove_prefix_controls import harness, renamed_design
from restore_nq import BASE, ROOT


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def extend(bits, width):
    require(0 < len(bits) <= width, "Invalid sign extension")
    return bits + [bits[-1]] * (width - len(bits))


class Net:
    def __init__(self, module):
        self.module = module
        self.cells = module["cells"]
        self.drivers = {}
        for cell in self.cells.values():
            for port, bits in cell["connections"].items():
                if cell["port_directions"][port] == "output":
                    self.drivers.setdefault(tuple(bits), []).append(cell)

    def bits(self, name):
        return self.module["netnames"][name]["bits"]

    def driver(self, bits, kind):
        matches = [cell for cell in self.drivers.get(tuple(bits), []) if cell["type"] == kind]
        require(len(matches) == 1, f"Expected a unique {kind} driver on {bits[:2]}")
        return matches[0]

    def check_bus(self, name, bits):
        require(self.bits(name) == bits, f"Unexpected wiring of {name}")

    def instance(self, name, kind):
        cell = self.cells[name]
        require(cell["type"] == kind, f"Unexpected instance {name}")
        return cell["connections"]

    def enabled_data(self, name, enable):
        q = self.bits(name)
        flop = self.driver(q, "$dff")
        require(flop["parameters"]["CLK_POLARITY"] == 1 and flop["connections"]["CLK"] == self.bits("clock"),
                f"{name} is not a rising-edge register on the FU clock")
        mux = self.driver(flop["connections"]["D"], "$mux")["connections"]
        require(mux["A"] == q and mux["S"] == self.bits(enable), f"Wrong capture or hold on {name}")
        return mux["B"]

    def operation(self, bits, op, a, b):
        cell = self.driver(bits, op)
        c = cell["connections"]
        require(c["A"] == a and c["B"] == b and len(a) == len(b) == len(bits),
                f"Unexpected operands on {op}")
        for field in ("A_WIDTH", "B_WIDTH", "Y_WIDTH"):
            require(cell["parameters"][field] == len(bits), f"Unexpected width on {op}")


def original_leafs(modules):
    products = Net(modules["VDotProducts"])
    reduce = Net(modules["VDotReduce"])
    require(len(products.cells) == 8 and len(reduce.cells) == 7, "Unexpected multiplier/reduction cells")
    for i in range(8):
        ab = [extend(products.bits(n)[8*i:8*(i+1)], 16) for n in ("io_vs1", "io_vs2")]
        products.operation(products.bits(f"io_products_{i}"), "$mul", *ab)
    terms = [reduce.bits(f"io_products_{i}") for i in range(8)]
    for width, names in [(17, [f"sums17_{i}" for i in range(4)]),
                         (18, ["sums18_0", "sums18_1"]), (19, ["sum19"])]:
        sums = []
        for i, name in enumerate(names):
            bits = reduce.bits(name)
            require(len(bits) == width, name)
            reduce.operation(bits, "$add", extend(terms[2*i], width), extend(terms[2*i+1], width))
            sums.append(bits)
        terms = sums
    reduce.check_bus("io_result", extend(terms[0], 32) + ["0"]*96)


def check_pipeline(modules, prefix):
    net = Net(modules["VDotElastic"])
    parent = Net(modules["CommonFuCostTop"])
    top = parent.instance("dut", "VDotElastic")
    for n in ("clock", "reset", "io_in_bits_data_src_0", "io_in_bits_data_src_1", "io_out_bits_res_data"):
        parent.check_bus(n, top[n])
    counts = 2 if prefix else 8
    finish = net.instance("prefixSum", "VDotPrefixFinish20") if prefix else None
    reductions = []
    for half, name in enumerate(("products", "highProducts")):
        generate = net.instance(name, "VDotCarrySaveRows" if prefix else "VDotProducts")
        if not prefix:
            reduce = net.instance(("reduce", "highReduce")[half], "VDotReduce")
            reductions.append(reduce["io_result"][:19])
        for j in range(2):
            physical = net.bits(f"io_in_bits_data_src_{j}")
            expected = physical[64*half:64*(half+1)] if prefix or half else physical
            if not prefix and half:
                expected += ["0"]*64
            port = ("vs" if prefix else "io_vs") + str(j+1)
            require(generate[port] == expected, f"{name} operand {j} slice")
        for lane in range(counts):
            port = f"row{lane}" if prefix else f"io_products_{lane}"
            reg = f"pRows_{half}_{lane}" if prefix else f"pProducts_{half*8+lane}"
            captured = net.enabled_data(reg, "_pValid_T_2")
            if half:
                mask = net.driver(captured, "$mux")["connections"]
                require(mask["S"] == net.bits("isDot16") and mask["A"] == ["0"]*len(captured),
                        f"High-half mode mask on {reg}")
                captured = mask["B"]
            require(captured == generate[port], f"Wrong product/row capture on {reg}")
            regbits = net.bits(reg)
            if prefix:
                require(finish[f"rows_{2*half+lane}"] == extend(regbits, 20), f"Prefix row input {reg}")
            else:
                require(reduce[port] == regbits, f"Reduction input {reg}")
    if prefix:
        total = finish["result"]
    else:
        total = net.bits("dot16Result32_sum20")
        net.operation(total, "$add", *(extend(v, 20) for v in reductions))
    data = net.enabled_data("rPacket_res_data", "move")
    illegal = net.driver(data[:20], "$mux")["connections"]
    require(illegal["S"] == net.bits("pCtrl_exceptionVec_2") and illegal["A"] == total
            and illegal["B"] == ["0"]*20 and data == extend(illegal["Y"], len(data)), "Illegal/extension at R")
    net.check_bus("io_out_bits_res_data", extend(net.bits("rPacket_res_data"), 32) + ["0"]*96)


def yosys(out, name, script, expected=()):
    (out / (name+".ys")).write_text(script)
    log = out / (name+".log")
    with log.open("wb") as stream:
        proc = subprocess.run(["yosys", "-s", name+".ys"], cwd=out, stdout=stream,
                              stderr=subprocess.STDOUT, timeout=180)
    data = log.read_bytes()
    require(proc.returncode == 0 and all(s.encode() in data for s in expected), f"Yosys failed: {log}")
    return digest(data)


def prefix_leafs(git_dir, rtl, out, design):
    path = f"{BASE}:{ROOT}rtl-integration/cost/signed8/prefix/raw.zip"
    archived = subprocess.check_output(["git", f"--git-dir={git_dir}", "show", path])
    with zipfile.ZipFile(io.BytesIO(archived)) as z:
        csa = json.loads(z.read("local-01/source-snapshot/csa-arithmetic-structure.json"))
        source = json.loads(z.read("local-01/result.json"))
        add, = [m for m in source["prefix_miters"] if m["width"] == 20]
        gold = z.read("local-01/prefix-proof-20/gold.sv")
        require(digest(gold) == add["gold_sha256"] and b"assign result=a0+a1+a2+a3;" in gold,
                "Original four-row sum contract changed")
        log = z.read("local-01/actual-prefix-20-miter.log")
        require(add["solver_equivalence_proved"] and add["unconstrained_inputs"] and add["status"] == "PASS"
                and digest(log) == add["log_sha256"] and b"no model found: SUCCESS!" in log,
                "Missing frozen arbitrary four-row proof")
    require(csa["combinational_identity_proved"] and csa["all_inputs_equivalent"]
            and csa["exact_signed_dot8_range"] == [-130048, 131072], "Missing CSA identity")
    require([csa["rows_msb_to_lsb"][r][0] for r in ("row0", "row1")] == ["1'b1", "1'b0"],
            "The signed rows need a new overflow proof")
    proofs = {}
    for module, pin in [("VDotCarrySaveRows", csa["rtl_sha256"]), ("VDotPrefixFinish20", add["actual_rtl_sha256"])]:
        original = (rtl / (module+".sv")).read_bytes()
        require(digest(original) == pin, f"Wrong frozen SV for {module}")
        converted = re.search(r"(?ms)^module "+module+r"\s*\(.*?^endmodule", design)
        require(converted is not None, f"Unused proof for {module}")
        (out / (module+"-original.sv")).write_bytes(original)
        (out / (module+"-converted.v")).write_text(converted[0]+"\n")
        checks = f"""read_verilog -sv {module}-original.sv
rename {module} Gold
read_verilog -sv {module}-converted.v
rename {module} Gate
miter -equiv -flatten Gold Gate miter
hierarchy -check -top miter
proc
flatten
opt -full
sat -verify -timeout 45 -prove trigger 0
"""
        proofs[module] = dict(source=pin, converted=digest(converted[0].encode()),
                              log=yosys(out, module, checks, ["no model found: SUCCESS!"]))
    return dict(source_git=path, archive_sha256=digest(archived), csa_compressors=[csa["full_adders"], csa["half_adders"]],
                original_prefix_proof_log=add["log_sha256"], leaf_bindings=proofs,
                row_top_bits=[1,0], signed19_pair_range=[-(1<<18),(1<<18)-2],
                signed_dot8_range=csa["exact_signed_dot8_range"], signed_dot16_range=[-260096,262144])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("git_dir", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cpu", type=int)
    args = parser.parse_args()
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
        os.nice(10)
    root, out = args.run.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    results = {}
    negatives = {}
    designs = []
    old_ports = old_groups = None
    for tag, core in [("a","f149"), ("b","prefix")]:
        path = root / ("cost-fu-"+core+"-02") / "design.v"
        text = path.read_text()
        log = yosys(out, core+"-cells", f"read_verilog -sv {path}\nhierarchy -check -top CommonFuCostTop\nproc\nopt -full\nwrite_json {core}.json\n")
        mods = json.loads((out/(core+".json")).read_text())["modules"]
        check_pipeline(mods, core == "prefix")
        if core == "f149":
            original_leafs(mods)
            changed = deepcopy(mods)
            products = Net(changed["VDotProducts"])
            multiplier = products.driver(products.bits("io_products_7"), "$mul")
            multiplier["connections"]["A"][8:] = ["0"]*8
            try:
                original_leafs(changed)
            except ValueError as exc:
                negatives["lane7_zero_extension"] = str(exc)
                require("Unexpected operands on $mul" in str(exc), "Unexpected sign diagnosis")
            else:
                raise ValueError("Checker missed lane 7 zero extension")
        else:
            evidence = prefix_leafs(args.git_dir, path.parent/"rtl", out, text)
            # A swapped signed high-row input still has the right width but changes dot16.
            changed = deepcopy(mods)
            c = changed["VDotElastic"]["cells"]["prefixSum"]["connections"]
            c["rows_2"] = c["rows_0"]
            try:
                check_pipeline(changed, True)
            except ValueError as exc:
                negatives["substituted_high_row"] = str(exc)
                require("Prefix row input pRows_1_0" in str(exc), "Unexpected negative diagnosis")
            else:
                raise ValueError("Checker missed a swapped high row")
            changed = deepcopy(mods)
            wrapper = Net(changed["VDotElastic"])
            flop = wrapper.driver(wrapper.bits("pRows_0_0"), "$dff")
            mux = wrapper.driver(flop["connections"]["D"], "$mux")
            mux["connections"]["S"] = wrapper.bits("isDot16")
            try:
                check_pipeline(changed, True)
            except ValueError as exc:
                negatives["incorrect_capture_enable"] = str(exc)
                require("Wrong capture or hold on pRows_0_0" in str(exc), "Unexpected enable diagnosis")
            else:
                raise ValueError("Checker missed a wrong P-stage capture enable")
        code, ports, groups = renamed_design(path, tag, transfers=True)
        if old_ports is not None:
            require((ports, groups) == (old_ports, old_groups), "FU interface changed")
        designs.append(code)
        old_ports, old_groups = ports, groups
        results[core] = dict(design=digest(path.read_bytes()), proc_log=log)
    (out/"pair.v").write_text("\n".join(designs + [harness(ports, groups)]))
    seq_log = yosys(out, "transfer", """read_verilog -sv pair.v
hierarchy -check -top check
proc
flatten
opt -full
memory_map
opt -full
sat -verify -tempinduct -seq 2 -maxsteps 8 -timeout 60 -prove same 1
""", ["Induction step proven: SUCCESS!"])
    result = dict(status="PASS", qualification="Compositional binary sequential FU equivalence after reset, on valid responses",
                  f149_and_prefix=results, registered_data_bits_equal=32,
                  interface_output_bits=sum(int(high or 0)+1 for d,high,_ in ports if d=="output"),
                  shared_inputs=len([n for d,_,n in ports if d=="input"]),
                  sampled_at_take=True, shared_move_and_exception=True, written_before_use=True,
                  structural_negatives=negatives, transfer_induction_log_sha256=seq_log,
                  prefix=evidence, raw=str(out), single_monolithic_arithmetic_sat=False)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result["qualification"])


if __name__ == "__main__":
    main()
