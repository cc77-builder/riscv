"""Compare four accepted, common-ELF three-token runs, including one-time preparation."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path


def comparison(candidate, other):
    # A tie counts as break-even. Costs are complete per-token rdcycle windows
    # with the measured preparation charged once before the first token.
    gains=[b-a for a,b in zip(candidate["cycles"],other["cycles"])]
    debt=candidate["pack_cycles"]-other["pack_cycles"]
    cumulative=[sum(gains[:i])-debt for i in range(1,len(gains)+1)]
    warm=Fraction(sum(gains[1:]),len(gains)-1)
    extrapolated=None
    if cumulative[-1]<0 and warm>0:
        extrapolated=len(gains)+math.ceil(Fraction(-cumulative[-1],1)/warm)
    return dict(candidate=candidate["name"],comparator=other["name"],saved_per_forward=gains,
                cumulative_saved_including_preparation=cumulative,
                first_observed_break_even=next((i+1 for i,v in enumerate(cumulative) if v>=0),None),
                mean_observed_warm_saving=float(warm),extrapolated_token_if_observed_warm_mean_persists=extrapolated)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    rows={}
    identities=set()
    for name,method in (("nq",0x44313651),("pq",0x50535131),("packed_nq",0x4e575331),("packed_pq",0x50575331)):
        path=args.run/("reuse-target-02-"+name)
        done=path/"run/result.json"
        if not done.is_file():raise SystemExit(f"Awaiting {done}")
        run=json.loads(done.read_text());stim=json.loads((path/"stimulus.json").read_text())
        if run["status"]!="PASS" or run["tokens"]!=3 or run["method"]!=method:
            raise ValueError(f"Unqualified run {name}")
        build=json.loads((Path(stim["build"])/"build-result.json").read_text())
        identities.add((build["elf"],build["common_bin"],run["hardware_sha256"],run["reference_sha256"],run["flash_sha256"]))
        cycles=[run["cycles"],*[x["cycles"] for x in run["warm"]]]
        pack=run["pack"][0]["cycles"] if run["pack"] else 0
        rows[name]=dict(name=name,cycles=cycles,pack_cycles=pack,cold_first=pack+cycles[0],
                        total_by_token=[pack+sum(cycles[:n]) for n in (1,2,3)],
                        added_scale_bytes=run["pack"][0]["bytes"] if run["pack"] else 0)
    if len(identities)!=1:raise ValueError("Mismatched application or target identity")
    pairs=[comparison(rows[a],rows[b]) for a,b in [("packed_nq","nq"),("packed_pq","pq"),
                                                    ("packed_nq","pq"),("packed_nq","packed_pq")]]
    fastest_rvv=[min(("pq","packed_pq"),key=lambda n:rows[n]["total_by_token"][i]) for i in (0,1,2)]
    result=dict(identity=next(iter(identities)),tokens=[1,7,19],rows=rows,comparisons=pairs,
                fastest_qualified_rvv_for_cumulative_token_counts_1_to_3=fastest_rvv)
    content=json.dumps(result,indent=2)+"\n"
    if args.out:args.out.write_text(content)
    print(content)


if __name__=="__main__":main()
