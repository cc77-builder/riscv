"""Compare common-ELF reuse windows and charge one-time preparation to each method."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import struct

from calibrate_cold_clock import check_guest_counter_usage
from restore_nq import HASHES
from scale_oracle import W2_METHODS, expected_scale_bytes


METHODS = {"nq":0x44313651, "pq":0x50535131, "packed_nq":0x4e575331, "packed_pq":0x50575331}
MASK = (1 << 64) - 1


def first_forward_timestamps(run):
    counters = [line for line in run["transcript"] if line.startswith("CONSUMER_COUNTERS ")]
    if len(counters) != 1:
        raise ValueError("Expected one first-forward UART counter record")
    match = re.fullmatch(r"CONSUMER_COUNTERS (\d+) ([0-9a-f]{16}) [0-9a-f]{16} [0-9a-f]{16} ([0-9a-f]{16})", counters[0])
    if not match or int(match[1]) != run["method"]:
        raise ValueError("Unrecognized first-forward counter record")
    start, finish = int(match[2], 16), int(match[3], 16)
    if ((finish - start) & MASK) != run["cycles"]:
        raise ValueError("First-forward timestamps do not match the accepted ROI")
    return start, finish


def guest_epochs(start, finish, guest_total, calibration):
    if (calibration["status"] != "PASS" or calibration["seed"] != 1 or calibration["ram_mib"] != 128 or
            calibration["hardware"] != {key:HASHES[key] for key in ("f149","reference.so","boot.bin")}):
        raise ValueError("Incompatible cold-clock calibration")
    anchor = int(calibration["anchor_hex"],16)
    lower,upper = calibration["anchor_tick_bounds"]
    since = (finish-anchor) & MASK
    start_since = (start-anchor) & MASK
    if not (0 <= lower <= upper and start_since <= since and since+lower <= guest_total):
        raise ValueError("Raw CSR values cannot correspond to a tick in this native execution")
    return dict(first_forward_start_rdcycle_hex=f"{start:016x}",first_logits_rdcycle_hex=f"{finish:016x}",
                first_logits_since_calibration_read=since,
                guest_start_to_first_logits_bounds=[since+lower,min(since+upper,guest_total)])


def comparison(candidate, other):
    # A tie counts as break-even. Costs are complete per-token rdcycle windows
    # with the measured preparation charged once before the first token.
    gains=[b-a for a,b in zip(candidate["cycles"],other["cycles"])]
    debt=candidate["pack_cycles"]-other["pack_cycles"]
    cumulative=[sum(gains[:i])-debt for i in range(1,len(gains)+1)]
    from_start = [b-a for a,b in zip(candidate["first_since_anchor_plus_warm"],other["first_since_anchor_plus_warm"])]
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


def reference_retirements(path, method, count, extended=False):
    report = struct.unpack("<64Q", (path/"report.bin").read_bytes())
    if (report[2], report[3], report[8], report[20], report[23]) != (method, 0, 3691424, 1, expected_scale_bytes(method)):
        raise ValueError(f"Unexpected reference state in {path}")
    if extended:
        warm = list(struct.iter_unpack("<3Q", (path/"warm.bin").read_bytes()))
    else:
        if count > 3:
            raise ValueError("Frozen inline report supports at most three tokens")
        warm = [report[24+3*i:27+3*i] for i in range(count-1)]
    if len(warm) != count-1 or any(inst == 0 or flags != 1 for _, inst, flags in warm):
        raise ValueError("Incomplete independent per-position retirement or exception report")
    return [(report[18]-report[17]) & MASK, *[inst for _, inst, _ in warm]]


def measure(path, calibration):
    done = path/"run/result.json"
    if not done.is_file():
        raise SystemExit(f"Awaiting {done}")
    run = json.loads(done.read_text())
    stimulus = json.loads((path/"stimulus.json").read_text())
    build = json.loads((Path(stimulus["build"])/"build-result.json").read_text())
    reference = json.loads(Path(stimulus["reference"]).read_text())
    names = {v:k for k,v in {**METHODS,**W2_METHODS}.items()}
    count = run["tokens"]
    raw = (path/"run/stdout.log").read_bytes()
    if (run["status"] != "PASS" or run["method"] not in names or count < 2 or
            run["hardware_sha256"] != HASHES["f149"] or run["reference_sha256"] != HASHES["reference.so"] or
            run["flash_sha256"] != HASHES["boot.bin"] or stimulus["uart_image_sha256"] != run["image_sha256"] or
            reference["status"] != "PASS" or reference["negative"] or reference["tokens"] != count or
            reference["method"] != run["method"] or
            ("reference_sha256" in reference and reference["reference_sha256"] != run["reference_sha256"]) or
            sha256(raw).hexdigest() != run["stdout_sha256"] or "--seed=1" not in run["argv"] or
            "--ram-size=128MB" not in run["argv"] or any(arg.startswith("--load-snapshot") for arg in run["argv"]) or
            [v["position"] for v in run["warm"]] != list(range(1,count))):
        raise ValueError(f"Unqualified reuse experiment at {path}")
    identity = (build["elf"],build["common_bin"],run["hardware_sha256"],run["reference_sha256"],
                run["flash_sha256"],reference["state_sha256"],count)
    check_guest_counter_usage(Path(stimulus["build"])/"first-forward-w2np.elf",build["elf"])
    cycles = [run["cycles"],*[x["cycles"] for x in run["warm"]]]
    retired = [run["instret"], *[row["instret"] for row in run["warm"]]]
    ref_path = Path(stimulus["reference"]).parent
    if retired != reference_retirements(ref_path, run["method"], count, bool(build.get("reuse_tokens"))):
        raise ValueError(f"Hardware and independent per-position retired counts differ at {path}")
    pack = run["pack"][0]["cycles"] if run["pack"] else 0
    packed_bytes = run["pack"][0]["bytes"] if run["pack"] else 0
    if packed_bytes!=expected_scale_bytes(run["method"]) or (run["method"] in W2_METHODS.values() and not build.get("w2_scale_reuse")):
        raise ValueError("Incompatible scale storage or study build")
    start, finish = first_forward_timestamps(run)
    total, = re.findall(rb"Seed=1 Guest cycle spent: (\d+)",raw)
    timing = guest_epochs(start,finish,int(total),calibration)
    first = timing["first_logits_since_calibration_read"]
    return identity,dict(name=names[run["method"]],cycles=cycles,matched_reference_instret=retired,
                         reference_report=str(ref_path/"report.bin"),pack_cycles=pack,cold_first=pack+cycles[0],
                         **timing,first_since_anchor_plus_warm=[first+sum(cycles[1:n]) for n in range(1,count+1)],
                         total_by_token=[pack+sum(cycles[:n]) for n in range(1,count+1)],
                         added_scale_bytes=packed_bytes)


def compare_campaign(rows, packed_nq, packed_pq):
    rvv = ("pq", packed_pq)
    comparisons = [comparison(rows[a], rows[b]) for a,b in
                   ((packed_nq,"nq"), (packed_pq,"pq"), (packed_nq,"pq"), (packed_nq,packed_pq))]
    fastest = {}
    for basis in ("cycles", "total_by_token", "first_since_anchor_plus_warm"):
        windows = []
        for i, measured in enumerate(rows[packed_nq][basis]):
            best = min(rows[name][basis][i] for name in rvv)
            windows.append(dict(token_count=i+1, methods=[name for name in rvv if rows[name][basis][i]==best],
                                rvv_cycles=best, dot16_cycles=measured, dot16_saved=best-measured))
        fastest[basis] = windows
    return dict(comparisons=comparisons, fastest_rvv_by_basis=fastest,
                first_observed_break_even_vs_fastest_rvv=next(
                    (w["token_count"] for w in fastest["total_by_token"] if w["dot16_saved"]>=0),None),
                fastest_qualified_rvv_for_cumulative_token_counts_1_to_3=[
                    w["methods"][0] for w in fastest["total_by_token"]],
                fastest_rvv_including_cold_guest_preamble=[
                    w["methods"][0] for w in fastest["first_since_anchor_plus_warm"]],
                fastest_rvv_for_two_reuse_windows=min(rvv,key=lambda n:sum(rows[n]["cycles"][1:])))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--out",type=Path)
    campaign = parser.add_mutually_exclusive_group()
    campaign.add_argument("--w2-only", action="store_true", help="compare all four methods in the selective W2 build")
    campaign.add_argument("--pair", type=Path, nargs=2, metavar=("CANDIDATE","BASELINE"),
                        help="compare two completed run directories relative to run, at their measured horizon")
    args=parser.parse_args()
    clock_path = Path(__file__).with_name("receipts")/"f149-clock-origin01.json"
    calibration = json.loads(clock_path.read_text())
    rows={}
    identities=set()
    prefix = "w2-scale-target-01-" if args.w2_only else "reuse-target-02-"
    packed_nq, packed_pq = ("w2_packed_nq","w2_packed_pq") if args.w2_only else ("packed_nq","packed_pq")
    methods = ("nq", "pq", packed_nq, packed_pq)
    for directory in args.pair or [prefix+name for name in methods]:
        identity,row=measure(args.run/directory,calibration)
        if row["name"] in rows or (not args.pair and (identity[-1]!=3 or directory!=prefix+row["name"])):
            raise ValueError(f"Unexpected or duplicate method at {directory}")
        rows[row["name"]]=row
        identities.add(identity)
    if len(identities)!=1:raise ValueError("Mismatched application or target identity")
    identity=identities.pop()
    result=dict(identity=identity,tokens=[(1,7,19)[i%3] for i in range(identity[-1])],rows=rows,
                cold_first_definition="measured one-time preparation plus first forward after common model binding",
                guest_time_basis=dict(calibration=clock_path.name,anchor_rdcycle_hex=calibration["anchor_hex"],
                                      anchor_guest_tick_bounds=calibration["anchor_tick_bounds"],
                                      warm_windows_exclude_intertoken_harness=True))
    if args.pair:
        result["comparisons"]=[comparison(*rows.values())]
    else:
        result.update(compare_campaign(rows, packed_nq, packed_pq))
    content=json.dumps(result,indent=2)+"\n"
    if args.out:args.out.write_text(content)
    print(content)


if __name__=="__main__":main()
