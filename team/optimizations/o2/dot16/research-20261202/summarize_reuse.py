"""Compare common-ELF reuse windows and charge one-time preparation to each method."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from restore_nq import HASHES


METHODS = {"nq":0x44313651, "pq":0x50535131, "packed_nq":0x4e575331, "packed_pq":0x50575331}


def first_forward_timestamps(run):
    counters = [line for line in run["transcript"] if line.startswith("CONSUMER_COUNTERS ")]
    if len(counters) != 1:
        raise ValueError("Expected one first-forward UART counter record")
    match = re.fullmatch(r"CONSUMER_COUNTERS (\d+) ([0-9a-f]{16}) [0-9a-f]{16} [0-9a-f]{16} ([0-9a-f]{16})", counters[0])
    if not match or int(match[1]) != run["method"]:
        raise ValueError("Unrecognized first-forward counter record")
    start, finish = int(match[2], 16), int(match[3], 16)
    if finish - start != run["cycles"]:
        raise ValueError("First-forward timestamps do not match the accepted ROI")
    return start, finish


def comparison(candidate, other):
    # A tie counts as break-even. Costs are complete per-token rdcycle windows
    # with the measured preparation charged once before the first token.
    gains=[b-a for a,b in zip(candidate["cycles"],other["cycles"])]
    debt=candidate["pack_cycles"]-other["pack_cycles"]
    cumulative=[sum(gains[:i])-debt for i in range(1,len(gains)+1)]
    from_start = [b-a for a,b in zip(candidate["first_timestamp_plus_warm"],other["first_timestamp_plus_warm"])]
    warm=Fraction(sum(gains[1:]),len(gains)-1)
    extrapolated=None
    if cumulative[-1]<0 and warm>0:
        extrapolated=len(gains)+math.ceil(Fraction(-cumulative[-1],1)/warm)
    return dict(candidate=candidate["name"],comparator=other["name"],saved_per_forward=gains,
                cumulative_saved_including_preparation=cumulative,
                first_observed_break_even=next((i+1 for i,v in enumerate(cumulative) if v>=0),None),
                saved_including_cold_guest_preamble=from_start,
                first_break_even_including_cold_guest_preamble=next((i+1 for i,v in enumerate(from_start) if v>=0),None),
                mean_observed_warm_saving=float(warm),extrapolated_token_if_observed_warm_mean_persists=extrapolated)


def measure(path):
    done = path/"run/result.json"
    if not done.is_file():
        raise SystemExit(f"Awaiting {done}")
    run = json.loads(done.read_text())
    stimulus = json.loads((path/"stimulus.json").read_text())
    build = json.loads((Path(stimulus["build"])/"build-result.json").read_text())
    reference = json.loads(Path(stimulus["reference"]).read_text())
    names = {v:k for k,v in METHODS.items()}
    count = run["tokens"]
    if (run["status"] != "PASS" or run["method"] not in names or count < 2 or
            run["hardware_sha256"] != HASHES["f149"] or run["reference_sha256"] != HASHES["reference.so"] or
            run["flash_sha256"] != HASHES["boot.bin"] or stimulus["uart_image_sha256"] != run["image_sha256"] or
            reference["status"] != "PASS" or reference["negative"] or reference["tokens"] != count or
            reference["method"] != run["method"] or
            ("reference_sha256" in reference and reference["reference_sha256"] != run["reference_sha256"]) or
            sha256((path/"run/stdout.log").read_bytes()).hexdigest() != run["stdout_sha256"] or
            [v["position"] for v in run["warm"]] != list(range(1,count))):
        raise ValueError(f"Unqualified reuse experiment at {path}")
    identity = (build["elf"],build["common_bin"],run["hardware_sha256"],run["reference_sha256"],
                run["flash_sha256"],reference["state_sha256"],count)
    cycles = [run["cycles"],*[x["cycles"] for x in run["warm"]]]
    pack = run["pack"][0]["cycles"] if run["pack"] else 0
    start, finish = first_forward_timestamps(run)
    return identity,dict(name=names[run["method"]],cycles=cycles,pack_cycles=pack,cold_first=pack+cycles[0],
                         first_forward_start_rdcycle=start,first_logits_rdcycle=finish,
                         first_timestamp_plus_warm=[finish+sum(cycles[1:n]) for n in range(1,count+1)],
                         total_by_token=[pack+sum(cycles[:n]) for n in range(1,count+1)],
                         added_scale_bytes=run["pack"][0]["bytes"] if run["pack"] else 0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--pair", type=Path, nargs=2, metavar=("CANDIDATE","BASELINE"),
                        help="compare two completed run directories relative to run, at their measured horizon")
    args=parser.parse_args()
    rows={}
    identities=set()
    for directory in args.pair or ["reuse-target-02-"+name for name in METHODS]:
        identity,row=measure(args.run/directory)
        if row["name"] in rows or (not args.pair and (identity[-1]!=3 or directory!="reuse-target-02-"+row["name"])):
            raise ValueError(f"Unexpected or duplicate method at {directory}")
        rows[row["name"]]=row
        identities.add(identity)
    if len(identities)!=1:raise ValueError("Mismatched application or target identity")
    identity=identities.pop()
    result=dict(identity=identity,tokens=[(1,7,19)[i%3] for i in range(identity[-1])],rows=rows)
    if args.pair:
        result["comparisons"]=[comparison(*rows.values())]
    else:
        result["comparisons"]=[comparison(rows[a],rows[b]) for a,b in [("packed_nq","nq"),("packed_pq","pq"),
                                                                      ("packed_nq","pq"),("packed_nq","packed_pq")]]
        result["fastest_qualified_rvv_for_cumulative_token_counts_1_to_3"]=[
            min(("pq","packed_pq"),key=lambda n:rows[n]["total_by_token"][i]) for i in range(3)]
        result["fastest_rvv_including_cold_guest_preamble"]=[
            min(("pq","packed_pq"),key=lambda n:rows[n]["first_timestamp_plus_warm"][i]) for i in range(3)]
        result["fastest_rvv_for_two_reuse_windows"]=min(("pq","packed_pq"),key=lambda n:sum(rows[n]["cycles"][1:]))
    content=json.dumps(result,indent=2)+"\n"
    if args.out:args.out.write_text(content)
    print(content)


if __name__=="__main__":main()
