"""Count retired kernel entries on the original NEMU during one complete first forward."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from build_forward import replace_once
from reference_forward import symbols
from scale_oracle import W2_METHODS
from study_forward import FUSION_COMBINATIONS


METHODS = {"nq": 0x44313651, "pq": 0x50535131, "packed_nq": 0x4e575331, "packed_pq": 0x50575331,
           "class": 0x4e434c31, "packed_class": 0x57434c31}
BASE = 0x80000000
SLOTS = 1 << 17
ADAPTER_SHA = "6ea9a43ddfa4420f00c7e62f101035e1e7fbf85610e607c4d7762b96c803bd2b"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_observer(adapter, headers, names, out, *, stack=False, segment_pcs=()):
    if sha(adapter) != ADAPTER_SHA:
        raise ValueError("Unexpected reference adapter source")
    text = adapter.read_text()
    text = replace_once(text, "    while(calls<max_calls) {", f"""
    static uint32_t histogram[{SLOTS}];
    unsigned inside=0,entries=0,exits=0;
    while(calls<max_calls) {{""")
    text = replace_once(text, "idle=count==last_retired?idle+1:0;", f"""
        if(count != last_retired) {{
            require(count==last_retired+1,"single retirement");
            if(before_pc=={names['first_forward_call_end']}ull) {{++exits;inside=0;}}
            if(before_pc=={names['first_forward_call_begin']}ull) {{++entries;inside=1;}}
            if(inside) {{
                require(before_pc>={BASE}ull && before_pc<{BASE+2*SLOTS}ull && !(before_pc&1),"forward text range");
                ++histogram[(before_pc-{BASE}ull)/2];
            }}
        }}
        idle=count==last_retired?idle+1:0;""")
    text = replace_once(text, '    require(fclose(trace)==0,"trace close");', """
    require(entries==1 && exits==1 && !inside,"one completed forward");
    save_bytes(argv[3],"forward-pc.bin",histogram,sizeof(histogram));
    require(fclose(trace)==0,"trace close");""")
    if stack:
        text = replace_once(text, "unsigned inside=0,entries=0,exits=0;",
                            "unsigned inside=0,entries=0,exits=0; uint64_t sp_window[4]={0};")
        text = replace_once(text, "uint64_t before_pc=current.pc;",
                            "uint64_t before_pc=current.pc, before_sp=current.gpr[2]._64;")
        text = replace_once(text, "++entries;inside=1;", "++entries;inside=1;sp_window[0]=sp_window[1]=before_sp;")
        text = replace_once(text, "++exits;inside=0;", "++exits;inside=0;sp_window[2]=before_sp;")
        text = replace_once(text, "if(inside) {", """if(inside) {
                if(current.gpr[2]._64<sp_window[1]) {
                    sp_window[1]=current.gpr[2]._64;
                    sp_window[3]=before_pc;
                }""")
        text = replace_once(text, 'save_bytes(argv[3],"forward-pc.bin",histogram,sizeof(histogram));',
                            'save_bytes(argv[3],"forward-pc.bin",histogram,sizeof(histogram));\n'
                            '    save_bytes(argv[3],"stack-window.bin",sp_window,sizeof(sp_window));')
    if segment_pcs:
        if not stack or len(set(segment_pcs)) != 4:
            raise ValueError("Expected four distinct fenced cycle reads in one consumer")
        match_pc = " || ".join(f"before_pc == {pc}ull" for pc in segment_pcs)
        text = replace_once(text, "uint64_t sp_window[4]={0};", """uint64_t sp_window[4]={0};
    uint64_t spans[7][8]={0};
    unsigned boundaries=0;""")
        text = replace_once(text, "if(inside) {", f"""if(inside) {{
                if ({match_pc}) {{
                    require(boundaries < 14,"too many fused or classifier regions");
                    uint64_t *span=spans[boundaries/2];
                    if ((boundaries & 1) == 0) {{
                        span[0]=span[1]=before_sp;
                        span[4]=before_pc;
                    }} else {{
                        span[2]=before_sp;
                        span[5]=before_pc;
                    }}
                    ++boundaries;
                }}
                if (boundaries & 1) {{
                    uint64_t *span=spans[boundaries/2];
                    if (current.gpr[2]._64 < span[1]) {{
                        span[1]=current.gpr[2]._64;
                        span[3]=before_pc;
                    }}
                    if (before_pc=={names.get('research_activate_quant32',0)}ull) ++span[6];
                    if (before_pc=={names['r2_quantize_gs32_rvv']}ull) ++span[7];
                }}""")
        text = replace_once(text, 'save_bytes(argv[3],"stack-window.bin",sp_window,sizeof(sp_window));',
                            'save_bytes(argv[3],"stack-window.bin",sp_window,sizeof(sp_window));\n'
                            '    require(boundaries==14,"six activation regions and one classifier");\n'
                            '    save_bytes(argv[3],"segment-stack.bin",spans,sizeof(spans));')
    return compile_observer(text, headers, out)


def compile_observer(text, headers, out):
    source = out / "observed-adapter.c"
    source.write_text(text)
    binary = out / "observed-adapter"
    subprocess.run(["gcc", "-O2", "-DMODE_SYSTEM", "-D__ISA_riscv64__", "-I"+str(headers/"include"),
                    "-I"+str(headers/"src/isa/riscv64/include"), str(source), "-ldl", "-o", str(binary)], check=True)
    return binary


def kernel_layout(elf, mnemonics=("vlse32.v","vle32.v","vse32.v")):
    table = subprocess.check_output(["riscv64-linux-gnu-nm", "-S", "-n", elf], text=True)
    sizes = {parts[3]: int(parts[1], 16) for line in table.splitlines()
             if len(parts := line.split()) == 4 and parts[2] in ("t","T")}
    listing = subprocess.check_output(["riscv64-linux-gnu-objdump", "-d", elf], text=True)
    ops = "|".join(re.escape(op) for op in mnemonics)
    memory_ops = [(int(pc,16), mnemonic) for pc, mnemonic in
                  re.findall(rf"^\s*([0-9a-f]+):\s+[0-9a-f]+\s+({ops})\s", listing, re.MULTILINE)]
    return sizes, memory_ops


def check_case(name, rows, addresses, layout):
    def hits(symbol):
        return rows[(addresses[symbol] - BASE)//2]

    rvv = name in ("pq", "packed_pq","w2_packed_pq")
    packed = name.startswith("packed")
    classifier = name in ("class", "packed_class", "class_vector_fused_nq", "packed_class_vector_fused_nq")
    stem = "paired16_rvv" if rvv else "dot16_whole8_narrow"
    suffix = "_packed_ws" if packed else ""
    kernels = {f"q{k}_{kind}{layout}": 0 for k in (288,768)
               for kind in ("paired16_rvv","dot16_whole8_narrow") for layout in ("","_packed_ws")}
    kernels.update(q288_classifier_contiguous=0, q288_classifier_packed_contiguous=0, matmul=0)
    kernels["q288_"+stem+suffix] = 60 if classifier else 172
    w2_suffix="_packed_ws" if name in W2_METHODS else suffix
    kernels["q768_"+stem+w2_suffix] = 6
    if classifier:
        kernels["q288_classifier_"+("packed_" if packed else "")+"contiguous"] = 1
    counts = {symbol:hits(symbol) if symbol in addresses else 0 for symbol in kernels}
    if counts != kernels:
        raise ValueError(f"{name} kernel counts {counts} differ from {kernels}")
    guards = {}
    if rvv:
        for k in (288, 768):
            entry = f"q{k}_{stem}{w2_suffix if k==768 else suffix}"
            fast = hits(entry+"_fast_begin")
            fallback = hits(entry+"_fallback_begin")
            if fast+fallback != counts[entry]:
                raise ValueError(f"Missing RVV guard outcome for {entry}")
            guards[entry] = dict(fast=fast, fallback=fallback)
    sizes, memory_ops = layout
    kernel_retired = {}
    for symbol, count in counts.items():
        if count == 0:
            continue
        start = addresses[symbol]
        end = start + sizes[symbol]
        total = sum(rows[(start-BASE)//2:(end-BASE)//2])
        operations = {op:0 for op in ("vlse32.v", "vle32.v", "vse32.v")}
        for pc, mnemonic in memory_ops:
            if start <= pc < end:
                operations[mnemonic] += rows[(pc-BASE)//2]
        kernel_retired[symbol] = dict(retired=total, vector_memory=operations)
    if classifier:
        symbol = "q288_classifier_"+("packed_" if packed else "")+"contiguous"
        if kernel_retired[symbol]["vector_memory"]["vse32.v"] != 32000//8:
            raise ValueError("Classifier did not store exactly 4,000 eight-row outputs")
    activation_groups = hits("research_activate_quant32") if "research_activate_quant32" in addresses else 0
    if activation_groups != (6*768//32 if name.endswith("vector_fused_nq") else 0):
        raise ValueError(f"Unexpected grouped activation call count for {name}: {activation_groups}")
    return dict(entries=counts, rvv_guard=guards, kernels=kernel_retired, grouped_activation_calls=activation_groups)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("adapter", "headers", "build", "reference", "gold", "out"):
        p.add_argument(n, type=Path)
    selectors={**METHODS,**W2_METHODS,**{route[1]:route[0] for route in FUSION_COMBINATIONS}}
    p.add_argument("--methods", nargs="+", choices=selectors, default=list(METHODS))
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    elf = args.build / "first-forward-w2np.elf"
    names = symbols(elf)
    layout = kernel_layout(elf)
    runner = build_observer(args.adapter, args.headers, names, out)
    cases = {}
    for method in args.methods:
        dest = out / method
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("reference_forward.py")),
               str(args.build), str(runner), str(args.reference), str(args.gold), str(dest),
               "--method", hex(selectors[method])]
        subprocess.run(cmd, check=True)
        results = json.loads((dest/"validation.json").read_text())
        if results["status"] != "PASS":
            raise ValueError(f"Invalid full state for {method}")
        data = dest/"forward-pc.bin"
        rows = struct.unpack(f"<{SLOTS}I", data.read_bytes())
        counts = check_case(method, rows, names, layout)
        cases[method] = dict(**counts, histogram_sha256=sha(data), observed_retirements=sum(rows),
                             counted_window_instret=results["forward_instret"], stimulus_sha256=results["image"],
                             state_sha256=results["state_sha256"])
    result = dict(status="PASS", original_adapter=ADAPTER_SHA, reference_sha256=sha(args.reference),
                  elf_sha256=sha(elf), observer_sha256=sha(runner), cases=cases)
    (out/"kernel-paths.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__ == "__main__":
    main()
