"""Collect only qualified hardware windows, retaining exact source, output and cold costs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from restore_nq import HASHES


def digest(data):return sha256(data).hexdigest()


def read_run(path):
    path=path/"run"
    raw=(path/"stdout.log").read_bytes();err=(path/"stderr.log").read_bytes()
    data=json.loads((path/"result.json").read_bytes())
    if data["status"]!="PASS" or data["exit_code"] or err or digest(raw)!=data["stdout_sha256"]:
        raise ValueError(f"Unqualified terminal run at {path}")
    uart=re.sub(rb"\x1b\[[\d;]*m",b"",raw).decode(errors="replace").splitlines()
    checked=[s for s in uart if s.startswith("ANCHOR_WINDOW ")]
    if checked!=data["markers"] or len(checked)!=1 or sum("HIT GOOD TRAP" in s for s in uart)!=1:
        raise ValueError("Incomplete native output")
    source=json.loads(Path(data["reference_result"]).read_bytes())
    ref=source["trials"][data["method"]]
    if (data["image_sha256"]!=ref["native_uart_image_sha256"] or data["reference_image_sha256"]!=ref["image_sha256"] or
        data["elf"]!=source["elf"] or data["gold"]!=source["gold_sha256"] or data["reference_sha256"]!=HASHES["reference.so"] or
        data["flash_sha256"]!=HASHES["boot.bin"] or data["bind_instret"]!=ref["bind"] or
        data["forward_instret"]!=ref["forward"][0] or not data["bind_cycles"] or not data["forward_cycles"] or
        data["bind_cycles"]+data["forward_cycles"]!=data["bind_plus_forward_cycles"]):raise ValueError("Input or counter mismatch")
    return dict(result=data,public_library=source.get("lib"),terminal=[s for s in uart if "GOOD TRAP" in s or "instrCnt =" in s],
                instructions_per_cycle=data["forward_instret"]/data["forward_cycles"])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("runs",nargs="+",help="measurement=run-directory")
    a=ap.parse_args();runs={k:read_run(Path(v)) for k,v in (p.split("=",1) for p in a.runs)}
    expected={"original_f149_greedy","original_prefix_greedy","original_prefix_logits","final_f149_greedy",
              "final_prefix_greedy","final_prefix_logits"}
    if set(runs)!=expected or len(runs)!=len(a.runs):raise ValueError("Missing or duplicate comparison case")
    check=["gold","flags","winner","score_bits","checked_oracle_bytes"]
    first=next(iter(runs.values()))["result"]
    for k,v in runs.items():
        d=v["result"];hw="f149" if "f149" in k else "prefix"
        if d["hardware_sha256"]!=HASHES[hw] or any(d[f]!=first[f] for f in check):raise ValueError(k)
        if k.startswith("final") and not v["public_library"]:raise ValueError("Final image must link the published archive")
        if d["flags"]!=1 or d["checked_oracle_bytes"]!=156092 or d["winner"]!=9038:raise ValueError("Unexpected BOS oracle")
    for field in ("forward_instret","bind_instret","scored_rows"):
        for kind in ("original","final"):
            if runs[f"{kind}_f149_greedy"]["result"][field]!=runs[f"{kind}_prefix_greedy"]["result"][field]:raise ValueError(field)
    result=dict(contract="Resident trained TinyStories 15M, BOS token 1, position 0; separate bind and single-request windows.",
                runs=runs)
    with a.out.open("x") as f:json.dump(result,f,indent=2);f.write("\n")


if __name__=="__main__":main()
