"""Bracket guest-cycle zero for the frozen f149 without changing a full-forward run."""
import argparse
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

from restore_nq import HASHES

# rdcycle a1; li a0,0; nemu_trap a0; j .
WORDS = (0xc00025f3, 0x00000513, 0x0005006b, 0x0000006f)
PROBE = struct.pack("<4I", *WORDS)


@cache
def check_guest_counter_usage(elf, expected_sha):
    if digest(elf) != expected_sha:
        raise ValueError("ELF differs from the qualified build")
    dump = subprocess.check_output(["riscv64-linux-gnu-objdump","-d","-M","no-aliases",elf],text=True)
    reads=0
    for encoded in re.findall(r"(?m)^\s*[0-9a-f]+:\s+([0-9a-f]{8})\s",dump):
        insn=int(encoded,16)
        if insn & 0x7f != 0x73:
            continue
        csr,kind,source=insn>>20,(insn>>12)&7,(insn>>15)&31
        writes=kind in (1,5) or (kind in (2,3,6,7) and source!=0)
        if (writes and csr in (0xb00,0x320,0x7b0)) or insn in (0x10500073,0x7b200073):
            raise ValueError("Guest can change machine cycle accounting, suspend, or resume from debug")
        if csr==0xc00 and kind==2 and source==0:
            reads+=1
    if not reads:
        raise ValueError("No architectural rdcycle read found")
    return reads


def digest(path):
    h = sha256()
    with path.open("rb") as source:
        while block := source.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def trial(out, inputs, template, seed, extended):
    out.mkdir()
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        image = Path(scratch)/"probe.bin"
        with image.open("wb") as dest:
            dest.write(PROBE)
            if extended:
                with template.open("rb") as original:
                    original.seek(len(PROBE))
                    shutil.copyfileobj(original,dest)
        image_sha = digest(image)
        cmd = [str(inputs/"f149"),"-i",str(image),f"--flash={inputs/'boot.bin'}",
               f"--diff={inputs/'reference.so'}","--ram-size=128MB",f"--seed={seed}",
               "--max-cycles=5000","--dump-commit-trace","--log-begin=0","--log-end=5000"]
        with (out/"stdout.log").open("w") as log, (out/"statistics.log").open("w") as perf:
            subprocess.run(cmd,cwd=out,stdout=log,stderr=perf,check=True,timeout=90)
    raw = (out/"stdout.log").read_text()
    commits = re.findall(r"(?m)^\[\d+\] commit pc ([\da-f]+) inst ([\da-f]+) wen \d dst \d+ data ([\da-f]+)",raw)
    if [int(pc,16) for pc,_,_ in commits] != [0x10000000,0x10000004,0x10000008,0x80000000,0x80000004]:
        raise ValueError("Unexpected boot or calibration instruction sequence")
    if (int(commits[3][1],16) != WORDS[0] or raw.count("HIT GOOD TRAP at pc = 0x80000008") != 1 or
            "Difftest enabled" not in raw):
        raise ValueError("Missing DUT CSR read or terminal trap")
    total, = re.findall(r"Guest cycle spent: (\d+)",raw)
    return dict(seed=seed,template_sha256=digest(template) if extended else None,
                image_sha256=image_sha,rdcycle_hex=commits[3][2],guest_cycles=int(total),
                stdout_sha256=digest(out/"stdout.log"),statistics_sha256=digest(out/"statistics.log"))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inputs",type=Path)
    ap.add_argument("template",type=Path,help="actual full-forward raw image supplying all bytes after the probe")
    ap.add_argument("out",type=Path)
    ap.add_argument("--cpu",type=int,required=True)
    args=ap.parse_args()
    inputs=args.inputs.resolve()
    keys=("f149","reference.so","boot.bin")
    if any(digest(inputs/n) != HASHES[n] for n in keys):
        raise ValueError("Unexpected simulator, reference, or boot flash")
    os.sched_setaffinity(0,{args.cpu})
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    rows={}
    for label,seed,extended in (("seed1",1,False),("full_tail",1,True),("seed2_control",2,False)):
        rows[label]=trial(out/label,inputs,args.template,seed,extended)
    first=rows["seed1"]
    if (first["rdcycle_hex"]!=rows["full_tail"]["rdcycle_hex"] or
            first["guest_cycles"]!=rows["full_tail"]["guest_cycles"] or
            first["rdcycle_hex"]==rows["seed2_control"]["rdcycle_hex"]):
        raise ValueError("The calibration origin was not reproduced or the seed control failed")
    # The CSR executes after guest time zero and before the trap. The enclosing
    # interval is observed externally and makes no assumption about retire latency.
    result=dict(status="PASS",hardware={n:HASHES[n] for n in keys},seed=1,ram_mib=128,
                anchor_hex=first["rdcycle_hex"],anchor_tick_bounds=[0,first["guest_cycles"]],
                words=[f"{w:08x}" for w in WORDS],trials=rows)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(f"F149_CLOCK_ANCHOR {result['anchor_hex']} guest_ticks=0..{first['guest_cycles']}")


if __name__=="__main__":
    main()
