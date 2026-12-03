"""Measure the address blocks covered by each weight-scale load on an unmodified full forward."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from audit_kernel_paths import ADAPTER_SHA, METHODS, compile_observer, sha
from build_forward import replace_once
from reference_forward import symbols
from scale_oracle import W2_METHODS


def scale_sites(elf):
    sites = {}
    for k in (288, 768):
        for kernel in ("dot16_whole8_narrow", "paired16_rvv"):
            for packed in (False, True):
                name = f"q{k}_{kernel}" + ("_packed_ws" if packed else "")
                listing = subprocess.check_output(
                    ["riscv64-linux-gnu-objdump","-d","--disassemble="+name,elf], text=True)
                matches = re.findall(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(vle32\.v|vlse32\.v)\s+v12,\(a4\)(,t3)?$", listing,re.M)
                if len(matches) != (2 if kernel=="paired16_rvv" else 1):
                    raise ValueError(f"Unexpected weight-scale load sites for {name}")
                for addr,encoded,instruction,index_register in matches:
                    expected = ("02076607","vle32.v","") if packed else ("0bc76607","vlse32.v",",t3")
                    if (encoded,instruction,index_register)!=expected:
                        raise ValueError(f"Unexpected weight-scale instruction in {name}")
                    sites[int(addr,16)] = (k, 4 if packed else 4*(k//32))
    return sites


def observer(adapter, headers, elf, out, sites):
    if sha(adapter) != ADAPTER_SHA:
        raise ValueError("Unexpected reference adapter source")
    names = symbols(elf)
    text = adapter.read_text()
    text = replace_once(text, "    while(calls<max_calls) {", """    static uint32_t scale_reads[60912][3];
    size_t samples=0;
    unsigned in_forward=0, begins=0, ends=0;
    while(calls<max_calls) {""")
    switches = "\n".join(f"case {pc}ull: scale_stride={stride}; break;" for pc,(_,stride) in sites.items())
    text = replace_once(text, "uint64_t before_pc=current.pc;", f"""uint64_t before_pc=current.pc;
        unsigned scale_stride=0;
        switch (before_pc) {{
            {switches}
        }}
        uint64_t base=current.gpr[14]._64;
        if (scale_stride && in_forward) {{
            require(current.vstart==0 && current.vl==8 && (current.vtype>>63)==0 &&
                    (current.vtype&63)==17,"eight active FP32 lanes at LMUL=2");
            require(scale_stride==4 || current.gpr[28]._64==scale_stride,"row-major scale stride");
            require(!(base&3) && base>=0x80000000ull &&
                    base+7*scale_stride+4<=0x88000000ull,"aligned guest scale range");
        }}""")
    text = replace_once(text, "idle=count==last_retired?idle+1:0;", f"""
        if (count!=last_retired) {{
            require(count==last_retired+1,"single retirement");
            if (before_pc=={names['first_forward_call_begin']}ull) {{in_forward=1; ++begins;}}
            if (before_pc=={names['first_forward_call_end']}ull) {{in_forward=0; ++ends;}}
            if (scale_stride && in_forward) {{
                require(samples<60912,"scale sample extent");
                scale_reads[samples][0]=before_pc;
                scale_reads[samples][1]=base;
                scale_reads[samples][2]=scale_stride;
                ++samples;
            }}
        }}
        idle=count==last_retired?idle+1:0;""")
    text = replace_once(text, '    require(fclose(trace)==0,"trace close");', """    require(begins==1 && ends==1 && !in_forward && samples==60912,"full scale trace");
    save_bytes(argv[3],"scale-addresses.bin",scale_reads,sizeof(scale_reads));
    require(fclose(trace)==0,"trace close");""")
    return compile_observer(text,headers,out)


def footprint(data, sites):
    bins = {k:Counter() for k in (288,768)}
    distinct = {k:set() for k in bins}
    address_hash = hashlib.sha256()
    for pc,base,stride in struct.iter_unpack("<III",data):
        k,expected = sites[pc]
        if stride != expected:
            raise ValueError("Trace and disassembly disagree on stride")
        blocks = {(base+lane*stride)//64 for lane in range(8)}
        bins[k][len(blocks)] += 1
        distinct[k].update(blocks)
        address_hash.update(struct.pack("<II",base,stride))
    if [sum(bins[k].values()) for k in (288,768)] != [172*36*9, 6*36*24]:
        raise ValueError("Unexpected number of scale reads per matrix shape")
    return dict(shapes={k:dict(loads=sum(v.values()), loads_by_block_count=dict(sorted(v.items())),
                               summed_blocks=sum(n*freq for n,freq in v.items()),distinct_blocks=len(distinct[k]))
                        for k,v in bins.items()},
                address_stride_sha256=address_hash.hexdigest(),
                distinct_blocks=len(distinct[288] | distinct[768]))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("adapter","headers","build","reference","gold","out"):
        p.add_argument(name,type=Path)
    args=p.parse_args()
    build=args.build.resolve()
    info=json.loads((build/"build-result.json").read_text())
    elf=build/"first-forward-w2np.elf"
    if not info["study"] or info.get("segments") or "research_segments" in symbols(elf) or sha(elf)!=info["elf"]:
        raise ValueError("Expected a qualified plain study image")
    sites=scale_sites(elf)
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    runner=observer(args.adapter,args.headers,elf,out,sites)
    methods={"nq":METHODS["nq"],"pq":METHODS["pq"]}
    packed=W2_METHODS if info.get("w2_scale_reuse") else {n:METHODS[n] for n in ("packed_nq","packed_pq")}
    methods.update(packed)
    cases={}
    for name,code in methods.items():
        d=out/name
        cmd=[sys.executable,"-B",str(Path(__file__).with_name("reference_forward.py")),str(build),str(runner),
             str(args.reference.resolve()),str(args.gold.resolve()),str(d),"--method",hex(code)]
        subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL)
        result=json.loads((d/"validation.json").read_text())
        if result["status"]!="PASS":
            raise ValueError("Address observation failed the full state check")
        raw=(d/"scale-addresses.bin").read_bytes()
        cases[name]=dict(**footprint(raw,sites),sha256=hashlib.sha256(raw).hexdigest(),
                         forward_instret=result["forward_instret"],state_sha256=result["state_sha256"])
    for left,right in (("nq","pq"),tuple(packed)):
        if cases[left]["address_stride_sha256"]!=cases[right]["address_stride_sha256"]:
            raise ValueError("NQ and RVV observed different scale address sequences for the same layout")
    result=dict(status="PASS",elf=info["elf"],observer=sha(runner),block_bytes=64,cases=cases)
    (out/"scale-access.json").write_text(json.dumps(result,indent=2)+"\n")
    for name,case in cases.items():
        print(name,case["shapes"])


if __name__=="__main__":
    main()
