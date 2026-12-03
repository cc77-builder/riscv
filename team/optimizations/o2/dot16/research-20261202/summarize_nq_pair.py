"""Verify the frozen, guarded first forward on each actual core and compare guest windows."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct

from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import FROZEN


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text())


def binding(root):
    seed=root/"seed/build-01"
    elf=seed/"first-forward-w2np.elf"
    if digest(elf.read_bytes())!="62a73b9d16cea43ad03eec3ec09b27edfab7da90ce895d33baa72bf9d84723c4":
        raise ValueError("Unexpected frozen symbol table")
    names=symbols(elf)
    for k,expected in HASHES.items():
        if digest((root/"inputs"/k).read_bytes())!=expected: raise ValueError(k)
    img=(root/"inputs/nq.bin").read_bytes()
    start=names["_start"]
    control=names["target_control"]-start
    gold=img[names["fixture_gold"]-start:names["fixture_gold_end"]-start]
    if ((len(gold),digest(gold))!=FROZEN["host-state-p0.bin"] or
            gold!=(seed/"fixture/host-state-p0.bin").read_bytes() or
            struct.unpack_from("<III",img,control)!=(0x44313651,0,1)):
        raise ValueError("Frozen state or method differs from the upstream qualification")
    return dict(image=HASHES["nq.bin"],state_bytes=len(gold),state_sha256=digest(gold),
                logits_sha256=digest(gold[24480:152480]),success_pc=hex(names["full_success_trap"]))


def measure(root, hardware, oracle):
    run=root/"nq-pair-01"/hardware
    result=read(run/"result.json")
    launch=read(run/"launch.json")
    identity=[str(root/"inputs"/hardware),"-i",str(root/"inputs/nq.bin"),
              "--flash="+str(root/"inputs/boot.bin"),"--ram-size=128MB",
              "--diff="+str(root/"inputs/reference.so"),"--max-cycles=40000000","--seed=1","--log-end=0"]
    if "inputs" in launch:
        if launch["inputs"]!=HASHES: raise ValueError("Incorrect frozen input manifest")
    elif (launch["hardware_sha256"],launch["flash_sha256"],launch["reference_sha256"],launch["image_sha256"])!=(
            HASHES[hardware],HASHES["boot.bin"],HASHES["reference.so"],HASHES["nq.bin"]):
        raise ValueError("Incorrect native launch hashes")
    if (result["status"]!="PASS" or result["exit_code"]!=0 or result["argv"]!=launch["argv"] or
            launch["argv"]!=identity or launch["pid"]!=result["pid"] or (run/"stderr.log").stat().st_size):
        raise ValueError(f"Invalid native terminal for {hardware}")
    raw=(run/"stdout.log").read_bytes()
    if digest(raw)!=result["stdout_sha256"]: raise ValueError("Transcript digest mismatch")
    log=re.sub(r"\x1b\[[\d;]*m","",raw.decode()).splitlines()
    markers=[s for s in log if s.startswith("CONSUMER_")]
    if (markers!=result["transcript"] or len(markers)!=3 or markers[0]!="CONSUMER_BEGIN token=1 position=0" or
            markers[-1]!=f"CONSUMER_PASS bytes={oracle['state_bytes']} flags=1" or
            sum("Difftest enabled" in s for s in log)!=1 or
            sum("HIT GOOD TRAP at pc = "+oracle["success_pc"] in s for s in log)!=1 or
            any("HIT BAD TRAP" in s for s in log)):
        raise ValueError("Missing ordered forward, state or terminal evidence")
    c=re.fullmatch(r"CONSUMER_COUNTERS 1144075857 ((?:[0-9a-f]{16} ){3}[0-9a-f]{16})",markers[1])
    if not c: raise ValueError("Invalid NQ counter record")
    c0,i0,i1,c1=map(lambda w:int(w,16),c[1].split())
    cycles,retired=(c1-c0)%(1<<64),(i1-i0)%(1<<64)
    total,=re.findall(r"Seed=1 Guest cycle spent: (\d+)","\n".join(log))
    if (cycles,retired)!=(result["cycles"],result["instret"]) or not 0<cycles<=int(total):
        raise ValueError("Native measurement disagrees with raw CSRs")
    return dict(status="PASS",cycles=cycles,retired=retired,terminal_guest_cycles=int(total),
                raw=markers[1],image=oracle["image"],checked_state=oracle["state_sha256"],
                stdout_sha256=digest(raw),run=str(run),pid=launch["pid"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--arm",choices=("f149","prefix"),help="check one signed arm independently")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    root=args.root.resolve()
    oracle=binding(root)
    arms={k:measure(root,k,oracle) for k in ([args.arm] if args.arm else ["f149","prefix"])}
    data=dict(oracle=oracle,hardware=HASHES,arms=arms)
    if not args.arm:
        data["prefix_minus_f149"]={k:arms["prefix"][k]-arms["f149"][k]
                                   for k in ("cycles","retired","terminal_guest_cycles")}
    content=json.dumps(data,indent=2)+"\n"
    if args.out: args.out.write_text(content)
    print(content,end="")


if __name__=="__main__":main()
